"""Fixtures: un esquema PostgreSQL temporal por sesion (nombre unico, se borra al final) y servicios simulados.
Con PRUEBAS_DATABASE_URL definida (CI) nunca se omite; el valor por defecto local se omite si no responde."""
import os
import pathlib
import sys
import uuid

import psycopg
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import bd  # noqa: E402
import semantica  # noqa: E402
import simulado  # noqa: E402
from servicios import Servicios  # noqa: E402

os.environ.setdefault("ASISTENTE_CONNECT_TIMEOUT", "20")  # en produccion son 3 s; un PC cargado con Docker tarda mas en conectar
BD = os.environ.get("PRUEBAS_DATABASE_URL", "postgresql://postgres@127.0.0.1:55432/postgres")
CONOCIMIENTO = pathlib.Path(__file__).resolve().parent.parent / "conocimiento"


@pytest.fixture(scope="session")
def abrir():
    try:
        psycopg.connect(BD, connect_timeout=2).close()
    except Exception as e:
        if "PRUEBAS_DATABASE_URL" in os.environ:
            raise
        pytest.skip(f"sin PostgreSQL local: {e!r}")
    esquema = "asistente_prueba_" + uuid.uuid4().hex[:8]
    with psycopg.connect(BD, autocommit=True) as con:
        con.execute(f"CREATE SCHEMA {esquema}")
    try:
        with bd.conectar(BD, esquema) as con:
            bd.iniciar(con, CONOCIMIENTO)
        yield lambda: bd.conectar(BD, esquema)
    finally:
        with psycopg.connect(BD, autocommit=True) as con:
            con.execute(f"DROP SCHEMA {esquema} CASCADE")


@pytest.fixture
def servicios():
    return Servicios("http://buscador", "http://pedidos", simulado.crear())


@pytest.fixture(scope="session")
def sem(abrir):
    """Un solo indice semantico para toda la sesion (cargar el modelo cuesta segundos)."""
    s = semantica.Semantica()
    with abrir() as con:
        s.cargar(con)
    return s
