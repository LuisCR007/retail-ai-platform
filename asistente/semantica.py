"""Enrutamiento y busqueda semanticos (fastembed, modelo local multilingue; sin llamadas de red ni pagadas).
- Enrutador: similitud coseno del mensaje contra ejemplos por intencion (intenciones.json; politicas = secciones y preguntas tipicas).
- Politicas: busqueda hibrida (vectores en memoria + texto completo de PostgreSQL) con fusion RRF y umbral de evidencia.
- Catalogo: descarta los productos poco parecidos al mensaje.
Los umbrales se eligieron con evaluacion.json (ver UMBRALES.md y calibrar.py)."""
import functools
import json
import pathlib
import re
import threading
import unicodedata
from collections import defaultdict

import numpy as np

import bd

MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
INTENCIONES = pathlib.Path(__file__).parent / "intenciones.json"
UMBRALES = {
    "ruta_min": 0.40,   # mejor puntaje de intencion bajo este valor -> fuera de alcance
    "ruta_alto": 0.60,  # un segundo agente solo se activa si tambien supera este valor
    "margen_fuera": 0.10,  # ventaja minima del mejor agente sobre "fuera de alcance"
    "margen": 0.08,    # ventaja minima de la intencion de una clausula sobre la siguiente para sumar un segundo agente
    "inyeccion": 0.62, # la clase semantica de inyeccion debe ganar y superar este valor
    "evidencia": 0.50,  # coseno minimo de una seccion para citarla como politica
    "producto": 0.35,   # coseno minimo mensaje-producto para mostrarlo
}
RRF_K = 60
AGENTES = {"catalogo": "catalogo", "canasta": "ofertas", "politicas": "politicas"}  # intencion -> agente del grafo
_MODELO, _CERROJO = None, threading.Lock()


def normalizar(texto):
    """Minusculas sin tildes (conserva la n): los ejemplos se escriben sin tildes y los clientes a veces tampoco las ponen."""
    t = unicodedata.normalize("NFD", texto.lower())
    return unicodedata.normalize("NFC", "".join(c for c in t if unicodedata.category(c) != "Mn" or c == "\u0303"))


def _modelo():
    """El candado solo protege la carga (una vez por proceso); embed corre sin candado y las peticiones no hacen cola."""
    global _MODELO
    if _MODELO is None:
        with _CERROJO:
            if _MODELO is None:
                from fastembed import TextEmbedding
                try:
                    _MODELO = TextEmbedding(MODELO, local_files_only=True)
                except Exception:
                    _MODELO = TextEmbedding(MODELO)
    return _MODELO


def vectorizar(textos):
    """Matriz (n, 384) normalizada. El modelo se carga una vez por proceso: primero de la cache local (la imagen lo trae), si no, lo descarga."""
    v = np.array(list(_modelo().embed([normalizar(t) for t in textos], batch_size=8)), dtype=np.float32)  # lotes chicos: con el de 256 el pico pasa de 1 GB
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def segmentos(mensaje):
    """El mensaje entero y sus clausulas (separadas por signos o 'y', 'ademas', 'pero'): 'precio del taladro y su garantia' lleva dos preguntas."""
    t = normalizar(mensaje)
    partes = [p.strip() for p in re.split(r"[,;?!¿¡.]|\by\b|\bademas\b|\btambien\b|\bpero\b", t) if len(p.split()) >= 2]
    return [t] + [p for p in partes if p != t][:3]


_CONOCIDOS = {}  # texto -> vector, solo para textos del repo (ejemplos, secciones, productos): recargar el indice no vuelve a pagar el modelo


def vectorizar_estable(textos):
    nuevos = [t for t in dict.fromkeys(textos) if t not in _CONOCIDOS]
    if nuevos:
        _CONOCIDOS.update(zip(nuevos, vectorizar(nuevos), strict=True))
    return np.array([_CONOCIDOS[t] for t in textos], dtype=np.float32).reshape(len(textos), -1)


@functools.lru_cache(maxsize=512)
def vectores_mensaje(mensaje):
    return vectorizar(segmentos(mensaje))


class Semantica:
    """shortcut: los vectores viven en memoria de cada replica (se recalculan al arrancar, ~35 secciones y ~100 ejemplos); con miles de
    secciones el siguiente paso es pgvector en la misma PostgreSQL (columna vector + indice HNSW) y dejar de cargarlos en el proceso."""

    def __init__(self, intenciones=INTENCIONES, umbrales=None):
        self.umbrales = {**UMBRALES, **(umbrales or {})}
        ejemplos = {k: v for k, v in json.loads(pathlib.Path(intenciones).read_text(encoding="utf-8")).items() if not k.startswith("_")}
        self.vec_intenciones = {k: vectorizar_estable(v) for k, v in ejemplos.items()}
        self.filas, self.vec_secciones, self.dueno = [], np.zeros((0, 384), np.float32), np.zeros(0, int)

    def cargar(self, con):
        """Lee las secciones de PostgreSQL y calcula sus vectores (texto + cada pregunta tipica apuntan a su seccion)."""
        filas = bd.secciones(con)
        textos = [(i, t) for i, (_, _, titulo, texto, preguntas) in enumerate(filas) for t in [f"{titulo}. {texto}", *preguntas.splitlines()]]
        vectores = vectorizar_estable([t for _, t in textos]) if textos else np.zeros((0, 384), np.float32)
        self.vec_secciones, self.dueno, self.filas = vectores, np.array([i for i, _ in textos], dtype=int), filas  # se publican juntos al final
        return len(filas)

    @property
    def n_secciones(self):
        return len(self.filas)

    # --- enrutador ---
    def puntajes(self, mensaje):
        """Un dict {intencion: puntaje} por segmento (el primero es el mensaje entero). Puntaje = promedio de las 2 mejores similitudes:
        una sola coincidencia (p. ej. el mismo producto nombrado) no decide sola. Las politicas compiten con todas sus secciones y preguntas."""
        salida = []
        for m in vectores_mensaje(mensaje):
            p = {k: float(np.sort(m @ v.T)[-2:].mean()) for k, v in self.vec_intenciones.items()}
            if len(self.vec_secciones):
                por_seccion = np.full(len(self.filas), -1.0)
                np.maximum.at(por_seccion, self.dueno, m @ self.vec_secciones.T)  # una seccion no cuenta dos veces por sus preguntas parecidas
                p["politicas"] = float(np.sort(por_seccion)[-2:].mean())
            salida.append(p)
        return salida

    def enrutar(self, mensaje):
        """(agentes, rechazo). rechazo: 'inyeccion' | 'fuera_de_alcance' | None."""
        return self.decidir(self.puntajes(mensaje))

    def decidir(self, segmentos):
        """Gana la intencion mas parecida al mensaje entero. Un segundo agente solo entra si una clausula suya lo gana con puntaje alto
        ('precio del taladro y su garantia': la clausula 'su garantia' es de politicas)."""
        u, (p, *clausulas) = self.umbrales, segmentos
        if p["inyeccion"] >= u["inyeccion"] and p["inyeccion"] == max(p.values()):
            return [], "inyeccion"
        p = {k: v for k, v in p.items() if k != "inyeccion"}
        ganador = max(p, key=p.get)
        mejor_agente = max(p[k] for k in AGENTES)
        # "fuera de alcance" gana tambien por poco: ante la duda no se muestra un producto ni una politica sin relacion
        if ganador == "fuera_de_alcance" or p[ganador] < u["ruta_min"] or mejor_agente - p["fuera_de_alcance"] < u["margen_fuera"]:
            return [], "fuera_de_alcance"
        elegidos = {AGENTES[ganador]}
        for c in clausulas:
            g = max(c, key=c.get)
            segundo = max(v for k, v in c.items() if k != g and k != "inyeccion")
            if g in AGENTES and c[g] >= u["ruta_alto"] and c[g] - segundo >= u["margen"]:  # sin margen, "oferta de canasta" tambien activaria politicas
                elegidos.add(AGENTES[g])
        if "ofertas" in elegidos:  # la canasta ya incluye el producto pedido
            elegidos.discard("catalogo")
        return [a for a in ("catalogo", "ofertas", "politicas") if a in elegidos], None

    # --- politicas ---
    def buscar(self, con, texto, k=3):
        """Busqueda hibrida con fusion RRF (1/(60+rango)) del ranking vectorial y el de texto completo. Cada resultado trae su coseno."""
        if not len(self.vec_secciones):
            return []
        m = vectores_mensaje(texto)
        cos_filas = np.full(len(self.filas), -1.0)
        np.maximum.at(cos_filas, self.dueno, (self.vec_secciones @ m.T).max(axis=1))  # cada seccion vale lo que su mejor vector
        indice = {(f[0], f[1]): i for i, f in enumerate(self.filas)}
        rrf = defaultdict(float)
        for rango, i in enumerate(np.argsort(-cos_filas)[:10]):
            rrf[int(i)] += 1 / (RRF_K + rango + 1)
        for rango, clave in enumerate(bd.buscar_texto(con, texto, 10)):
            if clave in indice:
                rrf[indice[clave]] += 1 / (RRF_K + rango + 1)
        orden = sorted(rrf, key=lambda i: (-rrf[i], i))[:k]
        return [{"archivo": self.filas[i][0], "titulo": self.filas[i][2], "texto": self.filas[i][3], "coseno": float(cos_filas[i])} for i in orden]

    def politicas(self, con, texto, k=2):
        """Las mejores secciones con evidencia (coseno sobre el umbral); vacio = 'no se'."""
        return [r for r in self.buscar(con, texto, k + 3) if r["coseno"] >= self.umbrales["evidencia"]][:k]

    # --- catalogo ---
    def productos_relevantes(self, mensaje, productos):
        """Descarta lo que el buscador devolvio por coincidencias sueltas de palabras. shortcut: la cache de vectores crece con el catalogo
        (un nombre por producto, unos KB cada uno); con un catalogo grande conviene guardar los vectores en PostgreSQL (pgvector)."""
        if not productos:
            return []
        vp = vectorizar_estable([p["nombre"] for p in productos])
        cos = (vectores_mensaje(mensaje) @ vp.T).max(axis=0)
        return [p for p, c in zip(productos, cos, strict=True) if float(c) >= self.umbrales["producto"]]
