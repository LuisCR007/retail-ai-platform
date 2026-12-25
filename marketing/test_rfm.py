"""Pruebas de RFM: reglas puras y una corrida contra PostgreSQL local (PRUEBAS_DATABASE_URL, por defecto el 55432; se omite si
no responde; con PRUEBAS_DATABASE_URL definida nunca se omite). Usa un esquema de nombre unico y borra solo ese. Uso: python -m pytest marketing"""
import datetime as dt
import json
import os
import pathlib
import sys
import uuid

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import rfm  # noqa: E402

AHORA = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
BD = os.environ.get("PRUEBAS_DATABASE_URL", "postgresql://postgres@127.0.0.1:55432/postgres")


def _hay_bd():
    # Con URL explicita (CI) no se omite nunca: si la conexion falla, la prueba falla. Solo el valor por defecto local se omite.
    if "PRUEBAS_DATABASE_URL" in os.environ:
        return True
    try:
        import psycopg
        psycopg.connect(BD, connect_timeout=2).close()
        return True
    except Exception:
        return False


def test_crea_el_directorio_de_salida(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    monkeypatch.setattr(rfm, "leer", lambda url: [("CLI-01", AHORA, 2, 10)])
    destino = tmp_path / "nuevo" / "salida"
    rfm.main(["--csv", str(destino / "s.csv"), "--json", str(destino / "s.json")])
    assert json.loads((destino / "s.json").read_text(encoding="utf-8")).keys() == {"CLI-01"}


def test_sql_y_python_usan_el_mismo_desempate_y_dias_completos():
    sql = (pathlib.Path(__file__).parents[1] / "infra/snowflake/sql/03_rfm.sql").read_text(encoding="utf-8")
    for orden in ("recencia_dias, cliente)", "frecuencia, monto, cliente)", "monto, cliente)"):
        assert f"OVER (ORDER BY {orden}" in sql
    assert "DATEDIFF('day'" not in sql and "/ 86400" in sql   # dias completos, como (ahora - ultima).days


def test_ntile_reparte_como_sql():
    assert list(rfm.ntile(list("abcdefg")).values()) == [1, 1, 2, 2, 3, 4, 5]   # 7 filas: los dos primeros grupos llevan 2


def test_segmentos_por_comportamiento():
    filas = [(f"C{i:02d}", AHORA - dt.timedelta(days=i), 1 + i % 7, 100 + i) for i in range(1, 21)]
    filas.append(("CAMPEON", AHORA - dt.timedelta(days=0), 50, 99999))
    filas.append(("DORMIDO", AHORA - dt.timedelta(days=900), 1, 1))
    por = {x["cliente"]: x for x in rfm.calcular(filas, AHORA)}
    assert por["CAMPEON"]["segmento"] == "campeon" and (por["CAMPEON"]["r"], por["CAMPEON"]["f"]) == (5, 5)
    assert por["DORMIDO"]["segmento"] == "dormido" and por["DORMIDO"]["r"] == 1
    assert all(1 <= x[k] <= 5 for x in por.values() for k in "rfm")


@pytest.mark.skipif(not _hay_bd(), reason="Sin PostgreSQL de prueba (PRUEBAS_DATABASE_URL o 127.0.0.1:55432)")
def test_contra_postgresql_local(tmp_path, monkeypatch):
    import psycopg
    esquema = "prueba_rfm_" + uuid.uuid4().hex[:12]   # unico por corrida; solo se borra el que esta prueba creo
    with psycopg.connect(BD, autocommit=True) as con:
        con.execute(f"CREATE SCHEMA {esquema}")
        con.execute(f"SET search_path TO {esquema}")
        con.execute("CREATE TABLE pedido (id BIGINT PRIMARY KEY, creado TIMESTAMPTZ, valor_venta NUMERIC(12,2), cliente TEXT)")
        con.execute("CREATE TABLE nota_credito (id BIGINT PRIMARY KEY, pedido_id BIGINT, valor_venta NUMERIC(12,2))")
        for i in range(1, 11):   # 10 clientes sinteticos; CLI-01 compra mucho y reciente, CLI-10 una vez y hace mucho
            for j in range(11 - i):
                con.execute("INSERT INTO pedido VALUES (%s, now() - make_interval(days => %s), %s, %s)",
                            (i * 100 + j, (i - 1) * 40 + j, 50 * (11 - i), f"CLI-{i:02d}"))
        con.execute("INSERT INTO pedido VALUES (9999, now(), 10, NULL)")   # sin cliente: se ignora
        con.execute("INSERT INTO nota_credito VALUES (1, 100, 50)")
    try:
        monkeypatch.setenv("DATABASE_URL", BD + ("&" if "?" in BD else "?") + "options=-csearch_path%3D" + esquema)
        salida = tmp_path / "s.json"
        rfm.main(["--csv", str(tmp_path / "s.csv"), "--json", str(salida)])
        seg = json.loads(salida.read_text(encoding="utf-8"))
        assert len(seg) == 10 and "None" not in seg
        assert seg["CLI-01"] == "campeon" and seg["CLI-10"] == "dormido"
        fila = next(x for x in (tmp_path / "s.csv").read_text().splitlines() if x.startswith("CLI-01"))
        assert float(fila.split(",")[3]) == 10 * 500 - 50   # monto neto de la devolucion
    finally:
        with psycopg.connect(BD, autocommit=True) as con:
            con.execute(f"DROP SCHEMA {esquema} CASCADE")
