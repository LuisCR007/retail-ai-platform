"""Corre los workflows de GitHub Actions de un repo SIN GitHub Actions: act (codigo abierto) dentro de Google Cloud Build.

    python ci-libre/correr.py <carpeta-del-repo> [trabajo ...]

Cada trabajo va en su propia maquina, en paralelo, con el mismo YAML que usa GitHub. Solo sube lo que esta en un commit (git bundle) y
borra la copia al terminar. La rama se llama `ci-libre`, asi que los pasos que publican en la nube (solo desde main) no corren.
Freno: no arranca si el mes ya paso de MINUTOS_MAX. Google anuncia 2.500 minutos gratis al mes, pero en diciembre de 2026 registro 596 a precio
de lista (US$0,006 por minuto): cuenta con pagarlos hasta ver el credito en tu factura. Necesita gcloud con sesion y PyYAML."""
import datetime
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request

PROYECTO = os.environ.get("CI_PROYECTO", "")
MINUTOS_MAX = 60   # unos US$0,36 al mes
API = "https://cloudbuild.googleapis.com/v1/projects/"
# act 0.2 no entiende upload-artifact v7 ni download-artifact v8 (github.com/nektos/act/issues/6114): aqui se cambian por la v4.
ARTEFACTOS = {"actions/upload-artifact@": "ea165f8d65b6e75b540449e92b4886f43607fa02", "actions/download-artifact@": "d3f86a106a0bac45b974a628896c90dbdf5c8093"}

ENTRADAS = {
    # Piden un token de GitHub, que aqui no existe a proposito: Trivy ya viene en la imagen (misma version) y el SBOM se genera sin subirlo.
    "aquasecurity/trivy-action@": {"skip-setup-trivy": "true"}, "anchore/sbom-action@": {"upload-artifact": "false", "github-token": "ninguno"},
    # Cloud Build usa cgroup v1 y Kubernetes 1.35 o mayor ya no arranca ahi.
    "helm/kind-action@": {"node_image": "kindest/node:v1.34.3@sha256:08497ee19eace7b4b5348db5c6a1591d7752b164530a36f855cb0f2bdcbadd48"}}


def preparar(flujo, trabajo):
    """Deja un solo trabajo en el workflow y devuelve sus servicios. act no publica los `services` en 127.0.0.1 como GitHub: se levantan aparte."""
    flujo = {("on" if k is True else k): v for k, v in flujo.items()}   # YAML 1.1 lee la clave `on` como verdadero
    necesita = [trabajo]
    if any("download-artifact" in p.get("uses", "") for p in flujo["jobs"][trabajo]["steps"]):
        for t in necesita:                                              # solo quien recibe archivos de otro trabajo lo espera
            n = flujo["jobs"][t].get("needs", [])
            necesita += [x for x in ([n] if isinstance(n, str) else n) if x not in necesita]
    flujo["jobs"] = {t: flujo["jobs"][t] for t in necesita}
    servicios = {}
    for t in flujo["jobs"].values():
        if len(necesita) == 1:
            t.pop("needs", None)
        if "container" not in t:                                        # con `container` GitHub tambien usa una red propia: act ya lo hace igual
            servicios.update(t.pop("services", {}))
        if "strategy" in t:
            t["strategy"]["max-parallel"] = 1                           # las variantes comparten maquina: juntas se pisan al instalar Python
        for p in t["steps"]:
            for accion, v4 in ARTEFACTOS.items():
                if p.get("uses", "").startswith(accion):
                    p["uses"] = accion + v4
            for accion, valores in ENTRADAS.items():
                if p.get("uses", "").startswith(accion):
                    p["with"] = {**p.get("with", {}), **valores}
    return flujo, servicios


def omitido(t):
    """Motivo por el que un trabajo no corre aqui: act no tiene Windows, y los que publican solo se disparan con un push."""
    return "Windows" if "windows" in str(t["runs-on"]) else "solo con push" if "event_name == 'push'" in str(t.get("if", "")) else ""


def trabajos(repo):
    import yaml
    for f in sorted((pathlib.Path(repo) / ".github/workflows").glob("*.yml")):
        for nombre, t in yaml.safe_load(f.read_text(encoding="utf-8"))["jobs"].items():
            yield f.name, nombre, t


def dentro(archivo, trabajo):
    """Dentro de la maquina de Cloud Build."""
    import shlex

    import yaml
    ruta = pathlib.Path(".github/workflows") / archivo
    flujo, servicios = preparar(yaml.safe_load(ruta.read_text(encoding="utf-8")), trabajo)
    ruta.write_text(yaml.safe_dump(flujo, allow_unicode=True, sort_keys=False), encoding="utf-8")
    for nombre, s in servicios.items():
        subprocess.run(["docker", "run", "-d", "--name", f"servicio-{nombre}", *[x for p in s.get("ports", []) for x in ("-p", str(p))],
                        *[x for k, v in s.get("env", {}).items() for x in ("-e", f"{k}={v}")], *shlex.split(s.get("options", "")), s["image"]], check=True)
    for nombre, s in servicios.items():
        while "health" in s.get("options", "") and subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", f"servicio-{nombre}"],
                                                                 check=False, capture_output=True, text=True).stdout.strip() != "healthy":
            time.sleep(1)                                               # el limite lo pone el timeout de Cloud Build
    # --bind: sin esto, un `docker run -v $PWD/...` del workflow no ve lo que el propio trabajo acaba de compilar
    sys.exit(subprocess.run(["act", "workflow_dispatch", "-W", str(ruta), "-j", trabajo, "-P", "ubuntu-latest=ci-libre", "-P", "ubuntu-24.04=ci-libre",
                             "--pull=false", "--bind", "--concurrent-jobs", "1", "--artifact-server-path", "/tmp/artefactos"], check=False).returncode)


class Google:
    def __init__(self):
        self.entrar()

    def entrar(self):
        gcloud = shutil.which("gcloud") or sys.exit("Falta gcloud en el PATH.")
        self.token = subprocess.run([gcloud, "auth", "print-access-token"], capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout.strip()

    def pedir(self, url, cuerpo=None, metodo=None):
        crudo = isinstance(cuerpo, bytes)
        for intento in range(4):
            r = urllib.request.Request(url, cuerpo if crudo or cuerpo is None else json.dumps(cuerpo).encode(), method=metodo,
                                       headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/octet-stream" if crudo else "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=60) as x:
                    return json.loads(x.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code == 401 and intento < 3:                       # el token dura una hora y una corrida puede durar mas
                    self.entrar()
                    continue
                if e.code not in (429, 500, 502, 503) or intento == 3:
                    sys.exit(f"Google respondio {e.code}: {e.read()[:400].decode(errors='replace')}")
            except (urllib.error.URLError, TimeoutError):
                if intento == 3 or metodo == "POST":                    # repetir un POST podria lanzar dos veces la misma maquina
                    raise
            time.sleep(5 * (intento + 1))


def minutos(b):
    f = lambda s: datetime.datetime.fromisoformat(s[:19])
    return (f(b["finishTime"]) - f(b["startTime"])).total_seconds() / 60 if b.get("finishTime") and b.get("startTime") else 0


def minutos_del_mes(g):
    desde, total, pagina = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-01T00:00:00Z"), 0, ""
    while True:
        r = g.pedir(f"{API}{PROYECTO}/builds?pageSize=100&filter={urllib.parse.quote(f'create_time>=\"{desde}\"')}&pageToken={pagina}")
        total += sum(map(minutos, r.get("builds", [])))
        if not (pagina := r.get("nextPageToken", "")):
            return total


def main(repo, pedidos):
    if not PROYECTO:
        sys.exit("Falta CI_PROYECTO (proyecto de Google Cloud).")
    todos = [(a, n, omitido(t)) for a, n, t in trabajos(repo) if not pedidos or n in pedidos]
    lista = [(a, n) for a, n, motivo in todos if not motivo]
    if falta := set(pedidos) - {n for _, n in lista}:
        sys.exit(f"No existen o no corren aqui: {', '.join(falta)}")
    g, aqui = Google(), pathlib.Path(__file__).parent
    if (usados := minutos_del_mes(g)) > MINUTOS_MAX:
        sys.exit(f"Van {usados:.0f} minutos este mes: no arranco, el tope es {MINUTOS_MAX} para no gastar de mas.")
    commit = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    bundle = subprocess.run(["git", "-C", repo, "bundle", "create", "-q", "-", "HEAD"], capture_output=True, check=True).stdout
    paquete = io.BytesIO()
    with tarfile.open(fileobj=paquete, mode="w:gz") as t:
        for nombre, datos in (("repo.bundle", bundle), ("Dockerfile", (aqui / "Dockerfile").read_bytes()), ("correr.py", pathlib.Path(__file__).read_bytes())):
            i = tarfile.TarInfo(nombre)
            i.size = len(datos)
            t.addfile(i, io.BytesIO(datos))
    balde, objeto = f"{PROYECTO}_cloudbuild", f"ci-libre/{commit}-{int(time.time())}.tgz"
    g.pedir(f"https://storage.googleapis.com/upload/storage/v1/b/{balde}/o?uploadType=media&name={urllib.parse.quote(objeto, safe='')}", paquete.getvalue(), "POST")
    docker = "gcr.io/cloud-builders/docker"
    corridas = {}
    for archivo, n in lista:
        b = g.pedir(f"{API}{PROYECTO}/builds", {
            "source": {"storageSource": {"bucket": balde, "object": objeto}}, "timeout": "6000s", "tags": ["ci-libre"],
            "options": {"logging": "CLOUD_LOGGING_ONLY", "machineType": "E2_STANDARD_2"},
            "steps": [{"name": docker, "entrypoint": "bash", "args": ["-c", "docker build -q -t ci-libre - < Dockerfile"]},
                      {"name": docker, "args": ["run", "--rm", "--network", "host", "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", "/workspace:/workspace",
                                                "-w", "/workspace", "ci-libre", "bash", "-c", ("git init -q repo && cd repo && git fetch -q ../repo.bundle HEAD && "
                                                'git checkout -q -b ci-libre FETCH_HEAD && python3 ../correr.py --dentro "$0" "$1"'), archivo, n]}]}, "POST")
        corridas[n] = b["metadata"]["build"]["id"]
    print(f"{pathlib.Path(repo).resolve().name} {commit[:7]}: {len(corridas)} trabajos; {usados:.0f} min usados en el mes", flush=True)
    print("".join(f"  OMITE {n:24s} {motivo}\n" for _, n, motivo in todos if motivo), end="", flush=True)
    malos, pendientes, gastados = [], dict(corridas), 0
    while pendientes:
        time.sleep(15)
        for n, i in list(pendientes.items()):
            b = g.pedir(f"{API}{PROYECTO}/builds/{i}")
            if b["status"] not in ("QUEUED", "PENDING", "WORKING"):
                del pendientes[n]
                gastados += minutos(b)
                malos += [n] if b["status"] != "SUCCESS" else []
                print(f"  {'OK   ' if b['status'] == 'SUCCESS' else 'FALLA'} {n:24s} {minutos(b):5.1f} min  {i}", flush=True)
    g.pedir(f"https://storage.googleapis.com/storage/v1/b/{balde}/o/{urllib.parse.quote(objeto, safe='')}", metodo="DELETE")
    print(f"{len(corridas) - len(malos)} de {len(corridas)} en verde, {gastados:.0f} minutos")
    for n in malos:
        r = g.pedir("https://logging.googleapis.com/v2/entries:list", {"resourceNames": [f"projects/{PROYECTO}"], "orderBy": "timestamp desc", "pageSize": 60,
                    "filter": f'resource.type="build" AND resource.labels.build_id="{corridas[n]}"'}, "POST")
        print(f"--- {n}\n" + "\n".join(re.sub(r"\x1b\[[0-9;]*m", "", e.get("textPayload", ""))[:240] for e in reversed(r.get("entries", []))))
    return 1 if malos else 0


if __name__ == "__main__":
    dentro(*sys.argv[2:]) if sys.argv[1:2] == ["--dentro"] else sys.exit(main(sys.argv[1], sys.argv[2:]) if sys.argv[1:] else __doc__)
