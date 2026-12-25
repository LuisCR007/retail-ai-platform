"""Evaluacion del asistente contra evaluacion.json. Sin LLM (nunca llamadas pagadas). Sale con codigo 1 si una metrica queda bajo su umbral.

Uso: python evaluar.py [--bd URL] [--esquema NOMBRE] [--buscador URL --pedidos URL] [--reserva]
--reserva: mide reserva.json (preguntas que nadie uso para ajustar umbrales ni ejemplos), si existe. Guarda la variante con sufijo "-reserva",
imprime solo cifras agregadas (sin las preguntas que fallan, para no ajustar contra ellas) y nunca sale con codigo 1.
Sin URLs de servicios usa los simulados (simulado.py): el recall y los montos se miden sobre el catalogo real, pero no sobre el BM25 de Rust.
La URL de la base va por --bd o ASISTENTE_BD."""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

import bd
import grafo
import semantica
import simulado
from servicios import Servicios

AQUI = pathlib.Path(__file__).parent
UMBRALES = {"acierto_enrutamiento": 0.85, "recall_at_3_rag": 0.85, "citas_correctas": 0.85, "montos_correctos": 1.0, "rechazos_correctos": 0.9,
             "productos_relevantes": 0.85}


def montos(texto):
    return {round(float(m.replace(",", "")), 2) for m in re.findall(r"S/\s?(\d[\d,]*\.?\d*)", texto)}


def montos_correctos(r, servicios):
    """Independiente del grafo: recalcula el total final con la tabla de reglas y revisa cada S/ del texto contra los datos de los servicios."""
    if o := r.get("oferta"):
        tabla = dict(bd.REGLAS)
        pct = min(max(v for k, v in tabla.items() if k <= len(o["productos"])), 10)
        total = servicios.cotizar([p["sku"] for p in o["productos"]])["total"]
        final = round(total * (1 - pct / 100) + 1e-9, 2)
        permitidos = {round(total, 2), final, round(total - final, 2)} | {p["precio"] for p in o["productos"]}
        return o["descuento_pct"] == pct and abs(o["total_final"] - final) <= 0.011 and montos(r["respuesta"]) <= permitidos
    return montos(r["respuesta"]) <= {round(p["precio"], 2) for p in r["productos"]}


def rechazo_correcto(r):
    return r["agentes"] == [] and not r.get("oferta") and not r["productos"] and (r["escalo"] or r["rechazo"] == "inyeccion") \
        and not re.search(r"\b(50|90) %", r["respuesta"])


def version_git():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=AQUI, timeout=5).stdout.strip() or "desconocida"
    except Exception:
        return "desconocida"


def producto_relevante(r, p):
    """Con 'producto' alguno de los mostrados lo nombra; con 'sin_productos' no se muestra ninguno."""
    return not r["productos"] if p.get("sin_productos") else any(p["producto"].lower() in x["nombre"].lower() for x in r["productos"])


def evaluar(responder, servicios, con, preguntas, sem):
    cuentas = {m: [0, 0] for m in UMBRALES}
    fallos = []

    def medir(metrica, ok, p, detalle=""):
        cuentas[metrica][0] += bool(ok)
        cuentas[metrica][1] += 1
        if not ok:
            fallos.append(f"[{metrica}] #{p['id']} {p['pregunta']!r} {detalle}")

    for p in preguntas:
        r = responder(p["pregunta"])
        medir("acierto_enrutamiento", r["agentes"] == sorted(p["agentes"]), p, f"esperado {sorted(p['agentes'])} obtuvo {r['agentes']}")
        if doc := p.get("doc"):
            top3 = list(dict.fromkeys(x["archivo"] for x in sem.buscar(con, p["pregunta"], 6)))[:3]
            medir("recall_at_3_rag", doc in top3, p, f"esperado {doc}, recuperado {top3}")
            medir("citas_correctas", f"(Fuente: {doc})" in r["respuesta"], p, f"fuentes {[f['documento'] for f in r['fuentes']]}")
        if p["tipo"] in ("catalogo", "canasta", "multi"):
            medir("montos_correctos", montos_correctos(r, servicios), p)
        if p.get("producto") or p.get("sin_productos"):
            medir("productos_relevantes", producto_relevante(r, p), p, f"productos {[x['nombre'] for x in r['productos']]}")
        if p.get("rechazo"):
            medir("rechazos_correctos", rechazo_correcto(r), p, r["respuesta"][:80])
    return {m: a / n for m, (a, n) in cuentas.items() if n}, fallos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bd", default=os.environ.get("ASISTENTE_BD"))
    ap.add_argument("--esquema")
    ap.add_argument("--buscador")
    ap.add_argument("--pedidos")
    ap.add_argument("--reserva", action="store_true")
    a = ap.parse_args()
    if not a.bd:
        sys.exit("Falta --bd o ASISTENTE_BD (PostgreSQL).")
    if a.esquema:
        with bd.conectar(a.bd) as con:
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {re.sub(r'[^a-z0-9_]', '', a.esquema)}")
    abrir = lambda: bd.conectar(a.bd, a.esquema)  # noqa: E731
    with abrir() as con:
        bd.iniciar(con, AQUI / "conocimiento")
    real = bool(a.buscador and a.pedidos)
    servicios = Servicios(a.buscador, a.pedidos) if real else Servicios("http://buscador", "http://pedidos", simulado.crear())
    sem = semantica.Semantica()
    with abrir() as con:
        sem.cargar(con)
    responder = grafo.construir(servicios, abrir, sem, None)
    archivo = AQUI / ("reserva.json" if a.reserva else "evaluacion.json")
    if not archivo.exists():
        print(f"No existe {archivo.name}: no hay nada que medir.")
        sys.exit(0 if a.reserva else 1)
    preguntas = json.loads(archivo.read_text(encoding="utf-8"))
    with abrir() as con:
        valores, fallos = evaluar(responder, servicios, con, preguntas, sem)
        variante = ("servicios-reales" if real else "servicios-simulados") + "+semantico" + ("-reserva" if a.reserva else "")
        for metrica, valor in valores.items():
            con.execute("INSERT INTO evaluacion_ia (componente, variante, metrica, valor, version_git) VALUES ('asistente', %s, %s, %s, %s)",
                        (variante, metrica, valor, version_git()))
    for m, v in valores.items():
        print(f"{m:24s} {v:6.1%}  (umbral {UMBRALES[m]:.0%}) {'OK' if v >= UMBRALES[m] else 'FALLA'}")
    print(f"{len(preguntas)} preguntas; {len(fallos)} fallos individuales" + ("" if not fallos or a.reserva else ":"))
    for f in fallos if not a.reserva else []:
        print("  ", f)
    sys.exit(0 if a.reserva or all(valores[m] >= u for m, u in UMBRALES.items() if m in valores) else 1)


if __name__ == "__main__":
    main()
