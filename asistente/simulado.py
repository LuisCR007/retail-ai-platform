"""Buscador y pedidos simulados con httpx.MockTransport sobre el catalogo y las recomendaciones reales del repo.
Sirve a pruebas y a evaluar.py sin levantar servicios. NO es el BM25 de Rust: aqui cuenta terminos en comun (sin correccion de tipeo;
sin articulos y con plural recortado)."""
import json
import pathlib
import re

import httpx

import grafo

RAIZ = pathlib.Path(__file__).resolve().parent.parent
IGV = 0.18
REGLAS_PEDIDOS = [(5, 10), (4, 8), (3, 5), (2, 3)]  # copia de Contabilidad.cs (pedidos es la fuente unica): solo para imitar su respuesta


VACIAS = {"de", "del", "un", "una", "unos", "el", "la", "los", "las", "y", "en", "con", "para", "por", "que", "a", "me", "mi", "tu", "su", "lo",
          "al", "es", "si", "o", "se"}


def tokens(texto):
    """Palabras sin articulos ni preposiciones (el IDF del BM25 real casi las anula) y con el plural recortado ("llaves" ~ "llave")."""
    return {re.sub(r"(es|s)$", "", w) if len(w) > 4 else w for w in re.findall(r"\w+", grafo.normalizar(texto)) if w not in VACIAS}


def crear(stock_cero=(), catalogo=None, recomendaciones=None):
    """stock_cero: SKUs sin stock en cualquier tienda."""
    catalogo = catalogo or json.loads((RAIZ / "catalogo" / "catalogo.json").read_text(encoding="utf-8"))
    recs = recomendaciones or json.loads((RAIZ / "recomendador" / "recomendaciones.json").read_text(encoding="utf-8"))
    por_sku = {p["sku"]: p for p in catalogo}
    indice = [(p, tokens(f"{p['nombre']} {p['categoria']} {p['descripcion']}")) for p in catalogo]

    def manejar(r: httpx.Request):
        ruta, q = r.url.path, dict(r.url.params)
        if ruta == "/buscar":
            consulta = tokens(q["q"])
            ranking = sorted(((len(consulta & t), p) for p, t in indice), key=lambda x: (-x[0], x[1]["sku"]))
            res = [{"sku": p["sku"], "nombre": p["nombre"], "precio": p["precio"], "puntaje": float(n)} for n, p in ranking if n > 0]
            return httpx.Response(200, json={"corregida": None, "resultados": res[: int(q.get("n", 5))], "ms": 0.1})
        if ruta.startswith("/recomendaciones/"):
            lista = recs.get(ruta.rsplit("/", 1)[1])
            return httpx.Response(404) if lista is None else httpx.Response(200, json=[por_sku[x["sku"]] for x in lista[:5] if x["sku"] in por_sku])
        if ruta == "/stock":
            sku = q["sku"]
            if sku not in por_sku:
                return httpx.Response(404)
            return httpx.Response(200, json={"tienda": q["tienda"], "sku": sku, "disponible": 0 if sku in stock_cero else 20 + sum(map(ord, sku)) % 40})
        if ruta == "/cotizaciones":  # mismo contrato que pedidos: precio unitario ya rebajado, totalLista, descuentoPct y total con descuento
            items = json.loads(r.content)["items"]
            pct = next((p for n, p in REGLAS_PEDIDOS if len({i["sku"] for i in items}) >= n), 0)
            lista = round(sum(por_sku[i["sku"]]["precio"] * i["cantidad"] for i in items), 2)
            lineas = [{"sku": i["sku"], "cantidad": i["cantidad"], "precioUnitario": round(por_sku[i["sku"]]["precio"] * (1 - pct / 100) + 1e-9, 2)}
                      for i in items]
            total = round(sum(x["precioUnitario"] * x["cantidad"] for x in lineas), 2)
            return httpx.Response(200, json={"lineas": lineas, "total": total, "totalLista": lista, "descuentoPct": pct,
                                             "valorVenta": round(total / (1 + IGV), 2), "igv": round(total - total / (1 + IGV), 2)})
        return httpx.Response(404)

    return httpx.MockTransport(manejar)
