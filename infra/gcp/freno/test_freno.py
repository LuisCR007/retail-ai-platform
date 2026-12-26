"""Envia el evento tal como lo entrega Pub/Sub. Uso: pip install -r requirements.txt pytest && pytest"""
import base64
import json

import functions_framework
import main
import pytest


@pytest.mark.parametrize("gasto, frena", [(0.1, False), (4.99, False), (5.0, True), (7, True)])
def test_solo_frena_al_llegar_al_tope(monkeypatch, gasto, frena):
    monkeypatch.setenv("PROYECTO", "demo")
    pedidos = []

    class Respuesta:
        def read(self):
            return b'{"access_token": "x"}'

    monkeypatch.setattr(main.urllib.request, "urlopen", lambda p, timeout: pedidos.append(p) or Respuesta())
    datos = base64.b64encode(json.dumps({"costAmount": gasto, "budgetAmount": 5}).encode()).decode()
    cliente = functions_framework.create_app("frenar", main.__file__, "cloudevent").test_client()
    r = cliente.post("/", json={"message": {"data": datos}}, headers={
        "ce-id": "1", "ce-source": "//pubsub", "ce-specversion": "1.0", "ce-type": "google.cloud.pubsub.topic.v1.messagePublished"})
    assert r.status_code == 200
    puts = [p for p in pedidos if p.get_method() == "PUT"]
    assert len(puts) == (1 if frena else 0)
    if frena:
        assert puts[0].full_url.endswith("/projects/demo/billingInfo") and json.loads(puts[0].data) == {"billingAccountName": ""}
