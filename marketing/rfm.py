"""Segmentacion RFM desde PostgreSQL (tabla pedido + nota_credito). Misma regla que infra/snowflake/sql/03_rfm.sql.

Uso: DATABASE_URL=postgresql://... python marketing/rfm.py [--csv salida.csv] [--json segmentos.json]
Sin banderas imprime el CSV. La URL llega solo por variable de entorno (nunca en el codigo ni por argumento).
Clientes = codigos sinteticos (pedido.cliente); los pedidos sin cliente se ignoran.
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys

# valor neto = ventas - notas de credito del cliente (valor sin IGV)
SQL = """
SELECT p.cliente, max(p.creado) AS ultima, count(*) AS frecuencia,
       sum(p.valor_venta) - coalesce(max(d.devuelto), 0) AS monto
FROM pedido p
LEFT JOIN (SELECT p2.cliente, sum(n.valor_venta) AS devuelto
           FROM nota_credito n JOIN pedido p2 ON p2.id = n.pedido_id GROUP BY p2.cliente) d ON d.cliente = p.cliente
WHERE p.cliente IS NOT NULL
GROUP BY p.cliente
"""


def ntile(orden, n=5):
    """Equivale a NTILE(n) OVER (ORDER BY ...): devuelve {cliente: 1..n}; los grupos grandes van primero."""
    total = len(orden)
    q, extra = divmod(total, n)
    res, i = {}, 0
    for grupo in range(1, n + 1):
        for c in orden[i:i + q + (1 if grupo <= extra else 0)]:
            res[c] = grupo
        i += q + (1 if grupo <= extra else 0)
    return res


def segmento(r, f):
    if r >= 4 and f >= 4:
        return "campeon"
    if f >= 4:
        return "leal"
    if r >= 4:
        return "reciente"
    if r <= 2 and f >= 3:
        return "en_riesgo"
    if r <= 2:
        return "dormido"
    return "regular"


def calcular(filas, ahora):
    """filas: (cliente, ultima_compra, frecuencia, monto). Devuelve una fila por cliente con puntajes y segmento."""
    datos = {c: ((ahora - ult).days, int(fr), float(mo)) for c, ult, fr, mo in filas}
    por_r = ntile(sorted(datos, key=lambda c: (datos[c][0], c)))
    por_f = ntile(sorted(datos, key=lambda c: (datos[c][1], datos[c][2], c)))
    por_m = ntile(sorted(datos, key=lambda c: (datos[c][2], c)))
    salida = []
    for c in sorted(datos):
        r, f, m = 6 - por_r[c], por_f[c], por_m[c]   # menos dias desde la ultima compra = mejor
        rec, fre, mon = datos[c]
        salida.append({"cliente": c, "recencia_dias": rec, "frecuencia": fre, "monto": round(mon, 2),
                       "r": r, "f": f, "m": m, "segmento": segmento(r, f)})
    return salida


def leer(url):
    import psycopg
    with psycopg.connect(url) as con:
        return con.execute(SQL).fetchall()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv")
    ap.add_argument("--json", help="archivo {cliente: segmento} que lee el flujo n8n de postventa")
    a = ap.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta la variable DATABASE_URL.")
    filas = calcular(leer(url), dt.datetime.now(dt.timezone.utc))
    campos = ["cliente", "recencia_dias", "frecuencia", "monto", "r", "f", "m", "segmento"]
    for ruta in (a.csv, a.json):   # marketing/salida/ esta ignorado por git: no existe en un checkout limpio
        if ruta:
            os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    destino = open(a.csv, "w", newline="", encoding="utf-8") if a.csv else sys.stdout
    w = csv.DictWriter(destino, fieldnames=campos)
    w.writeheader()
    w.writerows(filas)
    if a.csv:
        destino.close()
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({x["cliente"]: x["segmento"] for x in filas}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
