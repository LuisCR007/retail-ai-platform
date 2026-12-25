"""API del asistente. Uso: ASISTENTE_BD=postgresql://... uvicorn main:app --port 8080 (desde asistente/)."""
import os
import pathlib
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

import bd
import grafo
import llm
import semantica
from servicios import Servicios

AQUI = pathlib.Path(__file__).parent
VERSION = os.environ.get("APP_VERSION", "local")
METRICAS = {"solicitudes": 0, "escalamientos": 0}
CERROJO = threading.Lock()


class Consulta(BaseModel):
    mensaje: str = Field(min_length=1, max_length=1000)
    tienda: str = Field("LIM01", pattern=r"^[A-Z0-9-]{1,10}$")
    cliente: str | None = Field(None, pattern=r"^[A-Z0-9-]{1,40}$")  # se valida y no se guarda: la traza no lleva datos personales


def crear_app(servicios=None, abrir=None, modelo=None, sem=None):
    """Sin argumentos toma todo del entorno; las pruebas inyectan servicios falsos y su propio esquema."""
    abrir = abrir or (lambda: bd.conectar(os.environ["ASISTENTE_BD"]))
    servicios = servicios or Servicios(os.environ.get("BUSCADOR_URL", "http://buscador"), os.environ.get("PEDIDOS_URL", "http://pedidos"))

    sem = sem or semantica.Semantica()

    @asynccontextmanager
    async def vida(_):
        with abrir() as con:
            bd.iniciar(con, os.environ.get("CONOCIMIENTO", AQUI / "conocimiento"))
            sem.cargar(con)
        yield

    app = FastAPI(title="Asistente de ventas", lifespan=vida)
    responder = grafo.construir(servicios, abrir, sem, modelo if modelo is not None else llm.desde_entorno())

    @app.post("/asistente")
    def asistente(c: Consulta):  # def (no async): el grafo es bloqueante y corre en el pool de hilos
        r = responder(c.mensaje, c.tienda)
        with CERROJO:
            METRICAS["solicitudes"] += 1
            METRICAS["escalamientos"] += r["escalo"]
        return {k: r[k] for k in ("respuesta", "agentes", "fuentes", "productos", "oferta", "traza_id") if k in r}

    @app.get("/health")
    def health():
        with abrir() as con:
            en_bd = bd.contar_secciones(con)
        if en_bd == 0 or sem.n_secciones == 0:  # sin conocimiento el asistente solo diria "no se": que no reciba trafico
            raise HTTPException(503, f"Sin conocimiento: {en_bd} secciones en la base, {sem.n_secciones} en el indice.")
        return {"ok": True, "version": VERSION, "secciones": en_bd}

    @app.get("/metrics")
    def metrics():
        with CERROJO:
            m = dict(METRICAS)
        return Response("".join(f"asistente_{k} {v}\n" for k, v in m.items()), media_type="text/plain; version=0.0.4")

    return app


app = crear_app() if "ASISTENTE_BD" in os.environ else None  # uvicorn main:app
