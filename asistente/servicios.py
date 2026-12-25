"""Clientes HTTP de buscador (Rust) y pedidos (.NET). Toda cifra del asistente sale de aqui; el transporte se puede inyectar en pruebas."""
import httpx


class Servicios:
    def __init__(self, buscador, pedidos, transporte=None):
        # Un cliente por servicio: con transporte falso (pruebas) la URL base es solo nominal.
        self.buscador = httpx.Client(base_url=buscador, timeout=5, transport=transporte)
        self.pedidos = httpx.Client(base_url=pedidos, timeout=5, transport=transporte)

    def buscar(self, texto, n=3):
        r = self.buscador.get("/buscar", params={"q": texto, "n": n})
        r.raise_for_status()
        return r.json()["resultados"]

    def recomendaciones(self, sku):
        r = self.buscador.get(f"/recomendaciones/{sku}")
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json()

    def stock(self, tienda, sku):
        r = self.pedidos.get("/stock", params={"tienda": tienda, "sku": sku})
        if r.status_code == 404:
            return 0
        r.raise_for_status()
        return r.json()["disponible"]

    def cotizar(self, skus):
        r = self.pedidos.post("/cotizaciones", json={"items": [{"sku": s, "cantidad": 1} for s in skus]})
        r.raise_for_status()
        return r.json()
