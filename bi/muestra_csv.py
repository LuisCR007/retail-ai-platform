"""Genera una muestra sintetica (semilla fija) con las mismas tablas y columnas que PostgreSQL, en bi/muestra/*.csv,
para abrir el modelo de Power BI sin base de datos. Las devoluciones respetan lo vendido; el IGV es 18 % incluido en el precio.
Uso: python bi/muestra_csv.py [carpeta_salida]"""
import csv
import json
import pathlib
import random
import sys
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

RAIZ = pathlib.Path(__file__).resolve().parent.parent
TIENDAS = [("LIM01", "Lima Centro"), ("LIM02", "Lima Norte"), ("ARE01", "Arequipa")]
D = lambda x: Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)  # noqa: E731


def partir(total):
    """Total con IGV incluido -> (valor_venta, igv) con valor_venta + igv == total."""
    vv = D(total / Decimal("1.18"))
    return vv, total - vv


def escribir(carpeta, nombre, columnas, filas):
    with open(carpeta / f"{nombre}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(columnas)
        w.writerows(filas)


DESCUENTO = {1: Decimal(0), 2: Decimal(3), 3: Decimal(5), 4: Decimal(8)}  # por productos distintos, igual que ReglasCanasta en pedidos/Contabilidad.cs


def generar(carpeta, pedidos=400):
    rnd = random.Random(7)
    catalogo = json.loads((RAIZ / "catalogo" / "catalogo.json").read_text(encoding="utf-8"))[:60]
    carpeta.mkdir(parents=True, exist_ok=True)
    ped, lin, nc, stock = [], [], [], {}
    for t, _ in TIENDAS:
        for p in catalogo:
            stock[(t, p["sku"])] = rnd.randint(20, 59)
    inicio = datetime(2026, 1, 1)
    for i in range(1, pedidos + 1):
        tienda = rnd.choice(TIENDAS)[0]
        fecha = inicio + timedelta(days=rnd.randrange(330), hours=rnd.randrange(8, 20))
        items = rnd.sample(catalogo, rnd.randint(1, 4))
        rebaja = 1 - DESCUENTO[len(items)] / 100
        total = Decimal(0)
        for n, p in enumerate(items, 1):
            cant, precio = rnd.randint(1, 5), (D(p["precio"]) * rebaja).quantize(Decimal("0.01"), ROUND_HALF_UP)
            lin.append((i, n, p["sku"], cant, precio, precio * cant))
            total += precio * cant
            stock[(tienda, p["sku"])] = max(0, stock[(tienda, p["sku"])] - cant)
        vv, igv = partir(total)
        ped.append((i, tienda, fecha.isoformat(), vv, igv, total))
        if rnd.random() < 0.06:  # 6 % de los pedidos tiene una devolucion de una linea
            _, _, _, cant, _, importe = lin[-1]
            v2, i2 = partir(importe)
            nc.append((len(nc) + 1, i, (fecha + timedelta(days=rnd.randint(1, 20))).isoformat(), v2, i2, importe))
    escribir(carpeta, "tienda", ["codigo", "nombre"], TIENDAS)
    escribir(carpeta, "pedido", ["id", "tienda", "creado", "valor_venta", "igv", "total"], ped)
    escribir(carpeta, "linea_pedido", ["pedido_id", "linea", "sku", "cantidad", "precio_unitario", "importe"], lin)
    escribir(carpeta, "nota_credito", ["id", "pedido_id", "creado", "valor_venta", "igv", "total"], nc)
    escribir(carpeta, "stock", ["tienda", "sku", "disponible"], [(t, s, n) for (t, s), n in stock.items()])
    return len(ped), len(lin), len(nc)


if __name__ == "__main__":
    destino = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "bi" / "muestra"
    print("pedidos, lineas, notas de credito:", generar(destino))
