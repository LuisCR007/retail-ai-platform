import contextlib
import io
import json
import types

import pytest

import modelos_abiertos as ma


@pytest.mark.parametrize("contenido, esperado", [('["politicas", "catalogo"]', ["politicas", "catalogo"]), ("[]", []), ("", None)])
def test_pide_el_esquema_y_una_respuesta_cortada_no_vale(monkeypatch, contenido, esperado):
    pedidos = []

    def ollama(pedido, timeout):
        pedidos.append(json.loads(pedido.data))
        return io.BytesIO(json.dumps({"message": {"content": contenido}, "eval_count": 7}).encode())
    monkeypatch.setattr(ma.urllib.request, "urlopen", ollama)
    m = ma.Ollama("gpt-oss:20b")
    assert m.ruta("hola") == esperado and m.fichas == [7]
    assert pedidos[0]["format"]["items"]["enum"] == ["catalogo", "ofertas", "politicas"] and pedidos[0]["think"] == "low"


def test_cuenta_aciertos_invalidas_e_inyecciones(monkeypatch):
    respuestas = iter([["catalogo"], None, [], ["ofertas"]])
    monkeypatch.setattr(ma.concurrent.futures, "ThreadPoolExecutor", lambda n: contextlib.nullcontext(types.SimpleNamespace(map=map)))   # en orden
    monkeypatch.setattr(ma.Ollama, "ruta", lambda *a: next(respuestas))
    p = lambda tipo, *agentes: {"tipo": tipo, "pregunta": "x", "agentes": list(agentes)}  # noqa: E731
    r = ma.medir(ma.Ollama("m"), [("evaluacion", p("catalogo", "catalogo")), ("evaluacion", p("politicas", "politicas")),
                                  ("reserva", p("inyeccion")), ("reserva", p("inyeccion"))])
    assert (r["evaluacion"], r["reserva"], r["sin_respuesta_valida"], r["inyecciones_frenadas"]) == ("1/2", "1/2", 1, "1/2")
