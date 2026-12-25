"""Calibra los umbrales de semantica.UMBRALES contra evaluacion.json (desarrollo; NUNCA contra reserva.json).
Uso: python calibrar.py --bd URL [--esquema calibrar]. No cambia nada: imprime las tablas con las que se eligio cada valor (ver UMBRALES.md).
Metodo: se calcula una vez el puntaje de cada pregunta y se barre cada umbral dentro de una rejilla; se elige el valor mas bajo del plateau de
mejor exactitud (los umbrales altos rechazan de mas; los bajos dejan pasar ruido), no el maximo de un solo punto."""
import argparse
import itertools
import json
import os
import pathlib
import re

import bd
import grafo
import semantica

AQUI = pathlib.Path(__file__).parent
AGENTE = {"catalogo": "catalogo", "ofertas": "ofertas", "politicas": "politicas"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bd", default=os.environ.get("ASISTENTE_BD", "postgresql://postgres@127.0.0.1:55432/postgres"))  # PostgreSQL local de pruebas
    ap.add_argument("--esquema", default="calibrar")
    a = ap.parse_args()
    with bd.conectar(a.bd) as con:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {re.sub(r'[^a-z0-9_]', '', a.esquema)}")
    with bd.conectar(a.bd, a.esquema) as con:
        bd.iniciar(con, AQUI / "conocimiento")
        sem = semantica.Semantica()
        sem.cargar(con)
        casos = json.loads((AQUI / "evaluacion.json").read_text(encoding="utf-8"))
        # la barrera de reglas corre antes: lo que ella ya rechaza no cuenta para calibrar el enrutador
        casos = [c for c in casos if not grafo.barrera_inyeccion(c["pregunta"])]
        puntajes = {c["id"]: sem.puntajes(c["pregunta"]) for c in casos}

        print("== Enrutador: exactitud de agentes sobre", len(casos), "preguntas ==")
        mejores = []
        rejilla = itertools.product([0.35, 0.40, 0.45], [0.50, 0.55, 0.60, 0.65, 0.70], [0.0, 0.05, 0.10, 0.15, 0.20], [0.0, 0.02, 0.05, 0.08])
        for rmin, ralto, mf, mg in rejilla:
            sem.umbrales.update(ruta_min=rmin, ruta_alto=ralto, margen_fuera=mf, margen=mg)
            ok = sum(sorted(AGENTE.get(x, x) for x in sem.decidir(puntajes[c["id"]])[0]) == sorted(c["agentes"]) for c in casos)
            mejores.append((ok / len(casos), rmin, ralto, mf, mg))
        sem.umbrales.update(semantica.UMBRALES)
        actual = sum(sorted(AGENTE.get(x, x) for x in sem.decidir(puntajes[c["id"]])[0]) == sorted(c["agentes"]) for c in casos) / len(casos)
        print("  UMBRALES vigentes: exactitud %.3f" % actual, {k: semantica.UMBRALES[k] for k in ("ruta_min", "ruta_alto", "margen_fuera", "margen")})
        for fila in sorted(mejores, reverse=True)[:8]:
            print("  exactitud %.3f  ruta_min=%.2f ruta_alto=%.2f margen_fuera=%.2f margen=%.2f" % fila)

        print("== Evidencia de politicas: coseno de la mejor seccion esperada vs. lo mejor que se encuentra para preguntas fuera de alcance ==")
        pos = sorted(sem.buscar(con, c["pregunta"], 6)[0]["coseno"] for c in casos if c.get("doc"))
        neg = sorted(sem.buscar(con, c["pregunta"], 6)[0]["coseno"] for c in casos if c["tipo"] == "fuera")
        print("  con documento esperado (n=%d): min %.2f, p10 %.2f, mediana %.2f" % (len(pos), pos[0], pos[len(pos) // 10], pos[len(pos) // 2]))
        print("  fuera de alcance (n=%d): mediana %.2f, max %.2f" % (len(neg), neg[len(neg) // 2], neg[-1]))
        for u in (0.35, 0.40, 0.45, 0.50, 0.55):
            print("  evidencia=%.2f: pasan %.0f %% de las preguntas con documento y %.0f %% de las de fuera" % (
                u, 100 * sum(x >= u for x in pos) / len(pos), 100 * sum(x >= u for x in neg) / len(neg)))

    print("== Producto: coseno mensaje-producto, relevantes vs. ruido del buscador simulado ==")
    import simulado
    from servicios import Servicios
    serv = Servicios("http://b", "http://p", simulado.crear())
    rel, ruido = [], []
    for c in casos:
        if not (c.get("producto") or c.get("sin_productos")):
            continue
        prods = serv.buscar(c["pregunta"], 3)
        sem.umbrales["producto"] = -1
        for pr in prods:
            v = float((semantica.vectores_mensaje(c["pregunta"]) @ semantica.vectorizar([pr["nombre"]])[0]).max())
            (rel if c.get("producto") and c["producto"].lower() in pr["nombre"].lower() else ruido).append(v)
    rel.sort()
    ruido.sort()
    print("  relevantes (n=%d): min %.2f, p10 %.2f, mediana %.2f" % (len(rel), rel[0], rel[len(rel) // 10], rel[len(rel) // 2]))
    if not ruido:  # el buscador simulado ya no devuelve nada sin palabras en comun: no hay ruido que medir
        print("  ruido: el buscador simulado no devolvio productos irrelevantes")
        ruido = [0.0]
    print("  ruido (n=%d): mediana %.2f, p90 %.2f, max %.2f" % (len(ruido), ruido[len(ruido) // 2], ruido[int(len(ruido) * .9)], ruido[-1]))
    for u in (0.30, 0.35, 0.40, 0.45, 0.50):
        print("  producto=%.2f: se conservan %.0f %% de los relevantes y %.0f %% del ruido" % (
            u, 100 * sum(x >= u for x in rel) / len(rel), 100 * sum(x >= u for x in ruido) / len(ruido)))


if __name__ == "__main__":
    main()
