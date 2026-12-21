import csv
import pathlib
import sys
import tempfile
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from muestra_csv import generar  # noqa: E402


def leer(c, n):
    return list(csv.DictReader(open(c / f"{n}.csv", encoding="utf-8")))


def test_la_muestra_cuadra_como_la_base():
    with tempfile.TemporaryDirectory() as t:
        c = pathlib.Path(t)
        assert generar(c, 100)[0] == 100
        for p in leer(c, "pedido"):
            assert Decimal(p["valor_venta"]) + Decimal(p["igv"]) == Decimal(p["total"])
        lineas = {}
        for l in leer(c, "linea_pedido"):
            assert Decimal(l["precio_unitario"]) * int(l["cantidad"]) == Decimal(l["importe"])
            lineas[l["pedido_id"]] = lineas.get(l["pedido_id"], Decimal(0)) + Decimal(l["importe"])
        for p in leer(c, "pedido"):
            assert lineas[p["id"]] == Decimal(p["total"])
        for n in leer(c, "nota_credito"):
            assert Decimal(n["total"]) <= Decimal(next(p["total"] for p in leer(c, "pedido") if p["id"] == n["pedido_id"]))


if __name__ == "__main__":
    test_la_muestra_cuadra_como_la_base()
    print("muestra ok")
