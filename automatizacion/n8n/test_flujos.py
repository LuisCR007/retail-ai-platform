"""Valida la estructura de los flujos n8n: nodos con id unico, conexiones a nodos existentes, sin secretos.
Uso: python automatizacion/n8n/test_flujos.py  (tambien lo recoge pytest)"""
import json
import pathlib
import re
import shutil
import subprocess

AQUI = pathlib.Path(__file__).parent
FLUJOS = sorted(AQUI.glob("*.json"))
DISPARADOR = re.compile(r"trigger|webhook", re.I)
SECRETO = re.compile(r"api[_-]?key|password|passwd|secret|token|bearer\s+\S+|hooks\.slack|\w+:\w+@", re.I)


def test_hay_dos_flujos():
    assert len(FLUJOS) == 2


def test_estructura_y_conexiones():
    for f in FLUJOS:
        d = json.loads(f.read_text(encoding="utf-8"))
        nodos = {n["name"]: n for n in d["nodes"]}
        assert len(nodos) == len(d["nodes"]), f"{f.name}: nombres repetidos"
        assert len({n["id"] for n in d["nodes"]}) == len(d["nodes"]), f"{f.name}: ids repetidos"
        assert d.get("active") is False
        assert any(DISPARADOR.search(n["type"]) for n in nodos.values()), f"{f.name}: sin disparador"
        destinos = set()
        for origen, salidas in d["connections"].items():
            assert origen in nodos, f"{f.name}: origen {origen} no existe"
            for rama in salidas["main"]:
                for c in rama:
                    assert c["node"] in nodos, f"{f.name}: destino {c['node']} no existe"
                    destinos.add(c["node"])
        for n in nodos.values():
            if not DISPARADOR.search(n["type"]):
                assert n["name"] in destinos, f"{f.name}: {n['name']} queda huerfano"


def test_sin_secretos_ni_credenciales():
    for f in FLUJOS:
        texto = f.read_text(encoding="utf-8")
        assert '"credentials"' not in texto, f"{f.name}: lleva credenciales"
        assert not SECRETO.search(texto), f"{f.name}: parece contener un secreto"
        assert "$env." in texto, f"{f.name}: los destinos deben venir de variables"


def test_postventa_decide_el_mensaje_por_segmento_rfm():
    d = json.loads((AQUI / "seguimiento-postventa.json").read_text(encoding="utf-8"))
    codigo = next(n for n in d["nodes"] if n["type"] == "n8n-nodes-base.code")["parameters"]["jsCode"]
    segmentos = {"campeon", "leal", "reciente", "en_riesgo", "dormido", "regular"}   # los de marketing/rfm.py
    assert all(s + ":" in codigo for s in segmentos)
    envio = next(n for n in d["nodes"] if n["name"] == "Solicitar reseña")["parameters"]["jsonBody"]
    assert "$json.segmento" in envio and "$json.mensaje" in envio


def _elegir(codigo, segmentos, pedido):
    """Ejecuta el nodo Code con node y stubs de $ / $input; devuelve el json de salida."""
    js = ("const [codigo, seg, ped] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
          "const f = new Function('$', '$input', codigo);"
          "const r = f(() => ({first: () => ({json: {body: ped}})}), {first: () => ({json: {data: seg}})});"
          "console.log(JSON.stringify(r[0].json));")
    r = subprocess.run(["node", "-e", js], input=json.dumps([codigo, segmentos, pedido]), capture_output=True,
                       text=True, encoding="utf-8", check=True)
    return json.loads(r.stdout)


def test_postventa_asigna_el_mensaje_correcto_por_cliente():
    assert shutil.which("node"), "Hace falta node (ya viene en los runners de CI)"
    d = json.loads((AQUI / "seguimiento-postventa.json").read_text(encoding="utf-8"))
    codigo = next(n for n in d["nodes"] if n["type"] == "n8n-nodes-base.code")["parameters"]["jsCode"]
    seg = {"CLI-01": "campeon", "CLI-02": "dormido"}
    campeon = _elegir(codigo, seg, {"id": 1, "cliente": "CLI-01"})
    dormido = _elegir(codigo, seg, {"id": 2, "cliente": "CLI-02"})
    sin = _elegir(codigo, seg, {"id": 3, "cliente": "CLI-99"})
    assert (campeon["segmento"], dormido["segmento"], sin["segmento"]) == ("campeon", "dormido", "regular")
    assert len({campeon["mensaje"], dormido["mensaje"], sin["mensaje"]}) == 3
    assert "mejores clientes" in campeon["mensaje"]


def test_compose_n8n_usa_postgres_y_autoriza_la_ruta_de_segmentos():
    t = (AQUI.parents[1] / "docker-compose.n8n.yml").read_text(encoding="utf-8")
    assert "DB_TYPE: postgresdb" in t and "N8N_RESTRICT_FILE_ACCESS_TO: /segmentos" in t
    assert "N8N_DB_PASSWORD:?" in t   # la clave viene del entorno y es obligatoria


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_"):
            fn()
    print("flujos n8n ok")
