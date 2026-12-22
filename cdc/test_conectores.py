"""Valida los conectores CDC: JSON valido, tablas correctas, secretos solo por ${env:...}, compose solo en localhost.
Uso: python cdc/test_conectores.py  (tambien lo recoge pytest)"""
import json
import pathlib
import re

AQUI = pathlib.Path(__file__).parent
TABLAS = {"pedido", "linea_pedido", "nota_credito", "stock"}
ENV = re.compile(r"^\$\{env:[A-Z_]+\}$")
CLAVE_SECRETA = re.compile(r"password|passphrase|private\.key|secret|token", re.I)


def cargar(nombre):
    return json.loads((AQUI / "conectores" / nombre).read_text(encoding="utf-8"))["config"]


def test_origen_captura_las_cuatro_tablas_con_slot_y_publicacion_propios():
    c = cargar("postgres-pedidos.json")
    assert {t.split(".")[1] for t in c["table.include.list"].split(",")} == TABLAS
    assert c["snapshot.mode"] == "initial"
    assert c["plugin.name"] == "pgoutput"
    assert c["slot.name"].startswith("tienda_") and c["publication.name"].startswith("tienda_")


def test_destino_lee_los_topicos_del_origen_y_no_lleva_secretos():
    o, s = cargar("postgres-pedidos.json"), cargar("snowflake-sink.json")
    esperados = {f"{o['topic.prefix']}.public.{t}" for t in TABLAS}
    assert set(s["topics"].split(",")) == esperados
    assert {m.split(":")[0] for m in s["snowflake.topic2table.map"].split(",")} == esperados
    assert s["snowflake.ingestion.method"] == "SNOWPIPE_STREAMING"


def test_ningun_secreto_en_los_json():
    for f in (AQUI / "conectores").glob("*.json"):
        for k, v in json.loads(f.read_text(encoding="utf-8"))["config"].items():
            if CLAVE_SECRETA.search(k) or k in ("snowflake.url.name", "snowflake.user.name"):
                assert ENV.match(v), f"{f.name}: {k} debe ser ${{env:VARIABLE}}"
        assert "-----BEGIN" not in f.read_text(encoding="utf-8")


def test_compose_solo_en_localhost_y_con_wal_logical():
    texto = (AQUI / "docker-compose.cdc.yml").read_text(encoding="utf-8")
    assert "wal_level=logical" in texto
    puertos = re.findall(r'ports:\s*\["([^"]+)"\]', texto)
    assert puertos and all(p.startswith("127.0.0.1:") for p in puertos)
    assert not re.search(r"^\s*\w*PASSWORD:\s*[^$\s]", texto, re.M), "contrasena escrita en el compose"
    for img in re.findall(r"image:\s*(\S+)", texto):
        assert not img.endswith(":latest") and ":" in img, f"imagen sin version fija: {img}"


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_"):
            fn()
    print("conectores cdc ok")


def test_vistas_actuales_toman_la_clave_del_borrado_y_ordenan_por_offset():
    import pathlib
    sql = (pathlib.Path(__file__).parents[1] / "infra/snowflake/sql/01_estado_actual.sql").read_text(encoding="utf-8")
    codigo = "\n".join(l for l in sql.splitlines() if not l.startswith("--"))
    assert "ts_ms" not in codigo      # ts_ms puede empatar: se ordena por offset de Kafka
    assert sql.count("RECORD_METADATA:offset::NUMBER DESC") == 4
    for particion in sql.split("PARTITION BY")[1:]:
        clave = particion.split("ORDER BY")[0]
        assert "after:" not in clave.replace("COALESCE(r.RECORD_CONTENT:after:", "")   # todo after va dentro de COALESCE con before
        assert clave.count("COALESCE(") == clave.count(":before:")
