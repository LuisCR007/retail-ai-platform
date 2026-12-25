"""Genera compras ficticias sin repetir SKU dentro de una canasta."""
import json
import random
from pathlib import Path

DIRECTORIO = Path(__file__).resolve().parent
CATALOGO = DIRECTORIO.parent / "catalogo" / "catalogo.json"
CANASTAS = DIRECTORIO / "canastas.jsonl"


def generar(productos, cantidad=200_000):
    azar = random.Random(17)
    skus = [p["sku"] for p in productos]
    opciones = {}
    for p in productos:
        nombre = p["nombre"]
        if nombre.startswith(("Pintura ", "Esmalte ")):
            familias = ("Rodillo ", "Brocha ", "Imprimante ")
        elif nombre.startswith("Tubo PVC "):
            medida = nombre.split()[2]
            familias = (f"Codo PVC {medida} ", "Cinta teflon ")
        else:
            familias = ()
        grupos = [[q for q in productos if q["nombre"].startswith(f)] for f in familias]
        if not grupos:
            grupos = [[q for q in productos if q["categoria"] == p["categoria"]
                       and q["nombre"].split()[0] != nombre.split()[0]]]
        opciones[p["sku"]] = [
            ([q["sku"] for q in grupo if q["marca"] == p["marca"]]
             or [q["sku"] for q in grupo])
            for grupo in grupos if grupo
        ]

    for _ in range(cantidad):
        origen = azar.choice(skus)
        compra = [origen]
        grupos = opciones[origen]
        if grupos:
            compra.append(azar.choice(azar.choice(grupos)))
        if len(compra) == 1 or azar.random() < 0.3:
            extra = azar.choice(skus)
            if extra not in compra:
                compra.append(extra)
        yield compra


if __name__ == "__main__":
    productos = json.loads(CATALOGO.read_text(encoding="utf-8"))
    with CANASTAS.open("w", encoding="utf-8") as salida:
        for canasta in generar(productos):
            print(json.dumps(canasta), file=salida)
