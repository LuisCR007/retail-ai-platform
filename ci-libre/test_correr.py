"""python3 ci-libre/test_correr.py"""
import correr

flujo = {True: {"push": {}}, "jobs": {
    "a": {"runs-on": "ubuntu-latest", "services": {"pg": {"image": "postgres"}}, "steps": [{"run": "x"}]},
    "b": {"runs-on": "ubuntu-latest", "needs": "a", "steps": [{"run": "x"}]},
    "c": {"runs-on": "ubuntu-latest", "needs": ["b"], "steps": [{"uses": "actions/download-artifact@v8"}]}}}


def copia():
    return {k: ({n: dict(t) for n, t in v.items()} if k == "jobs" else v) for k, v in flujo.items()}


f, s = correr.preparar(copia(), "a")
assert f["on"] == {"push": {}} and list(f["jobs"]) == ["a"] and list(s) == ["pg"] and "services" not in f["jobs"]["a"]
f, s = correr.preparar(copia(), "b")             # no recibe archivos: corre solo, sin esperar a nadie
assert list(f["jobs"]) == ["b"] and "needs" not in f["jobs"]["b"] and not s
f, s = correr.preparar(copia(), "c")             # recibe archivos: trae toda su cadena, y los servicios de ella
assert set(f["jobs"]) == {"a", "b", "c"} and f["jobs"]["c"]["needs"] == ["b"] and list(s) == ["pg"]
assert f["jobs"]["c"]["steps"][0]["uses"] == "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093"
t = {"x": {"steps": [{"uses": "aquasecurity/trivy-action@abc", "with": {"image-ref": "i"}}]}}
assert correr.preparar({"jobs": t}, "x")[0]["jobs"]["x"]["steps"][0]["with"] == {"image-ref": "i", "skip-setup-trivy": "true"}
assert [bool(correr.omitido(j)) for j in ({"runs-on": "windows-latest"}, {"runs-on": "u", "if": "${{ github.event_name == 'push' }}"},
                                          {"runs-on": "u", "if": "github.event_name != 'pull_request'"})] == [True, True, False]
assert correr.minutos({"startTime": "2026-12-27T10:00:00Z", "finishTime": "2026-12-27T10:03:30Z"}) == 3.5 and correr.minutos({}) == 0
print("ok")
