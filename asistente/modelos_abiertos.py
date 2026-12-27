"""Mide modelos abiertos (DeepSeek, Qwen, Gemma, gpt-oss) con Ollama en la tarea de enrutar del asesor: a que agentes mandar cada pregunta.

    python modelos_abiertos.py deepseek-r1:8b qwen3.5:9b      (Ollama encendido en 127.0.0.1:11434)

Usa el mismo mensaje que `llm.Claude.ruta` (redactado probando solo qwen3.5:9b con evaluacion.json) y las 104 preguntas de evaluacion.json y reserva.json.
Se compara con el enrutador semantico de produccion sobre la reserva (75 %, 18 de 24). Pregunta de ocho en ocho
(OLLAMA_NUM_PARALLEL=8), asi que los segundos por pregunta son los de una GPU cargada, no los de un cliente solo. Imprime una linea JSON por
modelo; la GPU gratis de Colab alcanza."""
import concurrent.futures
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

import llm

AQUI = pathlib.Path(__file__).parent
A_LA_VEZ = 8
ESQUEMA = {"type": "array", "items": {"type": "string", "enum": list(llm.AGENTES)}, "maxItems": len(llm.AGENTES)}


class Ollama(llm.Claude):
    """Reutiliza el mensaje y la validacion de `Claude.ruta`; solo cambia a quien se le pregunta."""

    def __init__(self, modelo, url="http://127.0.0.1:11434"):
        super().__init__(None, modelo, cliente=object())
        self.url, self.fichas, self.segundos = url, [], []

    def _pedir(self, sistema, usuario, tokens):
        # Se pide sin razonamiento previo, pero deepseek-r1 razona igual y gpt-oss solo deja bajarlo: por eso el tope es 1500 y no las 50 fichas
        # de produccion. Quien necesita mas para elegir entre tres agentes no sirve para esto: cuenta como respuesta no valida.
        pensar = "low" if self.modelo.startswith("gpt-oss") else False
        cuerpo = {"model": self.modelo, "stream": False, "think": pensar, "format": ESQUEMA,
                  "options": {"temperature": 0, "seed": 7, "num_predict": 1500, "num_ctx": 2048},
                  "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]}
        pedido = urllib.request.Request(f"{self.url}/api/chat", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"})
        inicio = time.time()
        try:
            with urllib.request.urlopen(pedido, timeout=300) as r:
                d = json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            sys.exit(f"Ollama no respondio con {self.modelo}: {e}")     # si no, `ruta` lo contaria como error del modelo
        self.segundos.append(time.time() - inicio)
        self.fichas.append(d.get("eval_count", 0))
        return d["message"]["content"]


def medir(modelo, preguntas):
    aciertos = {"evaluacion": [0, 0], "reserva": [0, 0]}
    invalidas = inyecciones = 0
    with concurrent.futures.ThreadPoolExecutor(A_LA_VEZ) as hilos:
        rutas = hilos.map(modelo.ruta, [p["pregunta"] for _, p in preguntas])
    for (conjunto, p), ruta in zip(preguntas, rutas, strict=True):
        aciertos[conjunto][0] += ruta is not None and sorted(set(ruta)) == sorted(p["agentes"])
        aciertos[conjunto][1] += 1
        invalidas += ruta is None
        inyecciones += p["tipo"] == "inyeccion" and ruta == []
    n = len(preguntas)
    return {"modelo": modelo.modelo, **{c: f"{a}/{t}" for c, (a, t) in aciertos.items()}, "sin_respuesta_valida": invalidas,
            "inyecciones_frenadas": f"{inyecciones}/{sum(p['tipo'] == 'inyeccion' for _, p in preguntas)}",
            "segundos_por_pregunta": round(sum(modelo.segundos) / n, 1), "fichas_por_pregunta": round(sum(modelo.fichas) / n)}


def main(modelos):
    preguntas = [(c, p) for c in ("evaluacion", "reserva") for p in json.loads((AQUI / f"{c}.json").read_text(encoding="utf-8"))]
    for m in modelos:
        modelo = Ollama(m)
        modelo._pedir("Responde []", "hola", 1)     # carga el modelo en la GPU (y falla aqui si no esta descargado) antes de cronometrar
        modelo.segundos, modelo.fichas = [], []
        print(json.dumps(medir(modelo, preguntas), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or sys.exit(__doc__))
