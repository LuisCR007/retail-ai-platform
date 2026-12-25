import json

import pytest

from recomendador.entrenar import entrenar
from recomendador.generar_canastas import CATALOGO, generar


@pytest.fixture(scope="module")
def resultado():
    productos = json.loads(CATALOGO.read_text(encoding="utf-8"))
    nombres = {p["sku"]: p["nombre"] for p in productos}
    reglas, metricas = entrenar(generar(productos), nombres, {p["sku"]: p["categoria"] for p in productos})
    return nombres, reglas, metricas


def test_pintura_recomienda_rodillo(resultado):
    nombres, reglas, _ = resultado
    pinturas = [sku for sku in nombres if nombres[sku].startswith("Pintura ")]
    assert pinturas
    for sku in pinturas:
        assert any(nombres[r["sku"]].startswith("Rodillo ") for r in reglas[sku][:5])


def test_supera_mas_vendidos(resultado):
    _, _, metricas = resultado
    for b in ("baseline", "baseline_categoria"):
        for k in ("hit-rate@5", "NDCG@5"):
            assert metricas["modelo"][k] > metricas[b][k]
