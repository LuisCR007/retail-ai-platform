"""Entrena reglas item-item y las evalúa sobre compras reservadas."""
import json
import math
from collections import Counter
from itertools import combinations

if __package__:
    from .generar_canastas import CANASTAS, CATALOGO, DIRECTORIO
else:
    from generar_canastas import CANASTAS, CATALOGO, DIRECTORIO


def entrenar(canastas, skus, categorias=None):
    """categorias: {sku: categoria}; agrega el baseline justo 'más vendidos de su categoría'."""
    ventas = Counter()
    pares = Counter()
    prueba = []
    total = 0
    for i, canasta in enumerate(canastas):
        if i % 5 == 0:
            prueba.append(canasta)
            continue
        total += 1
        items = sorted(set(canasta))
        ventas.update(items)
        pares.update(combinations(items, 2))

    reglas = {sku: [] for sku in skus}
    for (a, b), frecuencia in pares.items():
        lift = frecuencia * total / (ventas[a] * ventas[b])
        if frecuencia >= 10 and lift > 1:
            for origen, destino in ((a, b), (b, a)):
                reglas[origen].append(dict(sku=destino, soporte=frecuencia / total,
                                           confianza=frecuencia / ventas[origen], lift=lift))
    for fila in reglas.values():
        fila.sort(key=lambda r: (-r["confianza"], -r["lift"], r["sku"]))
        del fila[5:]

    populares = sorted(ventas, key=lambda sku: (-ventas[sku], sku))[:6]
    modelo = {sku: [r["sku"] for r in fila] for sku, fila in reglas.items()}
    baseline = {sku: [p for p in populares if p != sku][:5] for sku in reglas}
    metricas = {"modelo": evaluar(modelo, prueba), "baseline": evaluar(baseline, prueba)}
    if categorias:
        ranking = sorted(ventas, key=lambda sku: (-ventas[sku], sku))
        por_categoria = {sku: [p for p in ranking if p != sku and categorias.get(p) == categorias.get(sku)][:5]
                         for sku in reglas}
        metricas["baseline_categoria"] = evaluar(por_categoria, prueba)
    return reglas, metricas


def evaluar(ranking, prueba):
    hits = ndcg = 0
    casos = 0
    for origen, *otros in prueba:
        relevantes = set(otros) - {origen}
        if not relevantes:
            continue
        casos += 1
        dcg = sum(1 / math.log2(i + 2) for i, sku in enumerate(ranking[origen])
                  if sku in relevantes)
        hits += dcg > 0
        ndcg += dcg / sum(1 / math.log2(i + 2) for i in range(min(5, len(relevantes))))
    return {"hit-rate@5": hits / casos, "NDCG@5": ndcg / casos}


if __name__ == "__main__":
    catalogo = json.loads(CATALOGO.read_text(encoding="utf-8"))
    with CANASTAS.open(encoding="utf-8") as archivo:
        reglas, metricas = entrenar(map(json.loads, archivo), [p["sku"] for p in catalogo],
                                    {p["sku"]: p["categoria"] for p in catalogo})
    print(json.dumps(metricas))
    # El gate compara contra ambos baselines; el de categoría es el exigente.
    if any(valor <= metricas[b][k] for b in ("baseline", "baseline_categoria") for k, valor in metricas["modelo"].items()):
        raise SystemExit(1)
    (DIRECTORIO / "recomendaciones.json").write_text(
        json.dumps(reglas, indent=2) + "\n", encoding="utf-8")
