"""Recibe el aviso de presupuesto y, si el gasto llego al tope, desconecta la facturacion del proyecto."""
import base64
import json
import os
import urllib.request

import functions_framework

METADATOS = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"


def supera(aviso: dict) -> bool:
    return float(aviso["costAmount"]) >= float(aviso["budgetAmount"])


@functions_framework.cloud_event  # sin esto la funcion recibe una peticion HTTP y falla
def frenar(evento):
    aviso = json.loads(base64.b64decode(evento.data["message"]["data"]))
    print(f"gasto {aviso['costAmount']} de {aviso['budgetAmount']} {aviso.get('currencyCode', '')}")
    if not supera(aviso):
        return
    pedido = urllib.request.Request(METADATOS, headers={"Metadata-Flavor": "Google"})
    ficha = json.load(urllib.request.urlopen(pedido, timeout=10))["access_token"]
    urllib.request.urlopen(urllib.request.Request(
        f"https://cloudbilling.googleapis.com/v1/projects/{os.environ['PROYECTO']}/billingInfo", method="PUT",
        data=b'{"billingAccountName": ""}', headers={"Authorization": f"Bearer {ficha}", "Content-Type": "application/json"}), timeout=30)
    print("tope alcanzado: facturacion desconectada")
