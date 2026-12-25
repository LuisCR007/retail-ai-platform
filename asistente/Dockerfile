# Contexto: raiz del repo (docker build -f asistente/Dockerfile .)
FROM python:3.12.15-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70
WORKDIR /app
COPY asistente/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# El modelo semantico se descarga AL CONSTRUIR (la imagen no necesita internet al ejecutarse) y queda en /opt/modelos, legible para el usuario 10001.
ENV FASTEMBED_CACHE_PATH=/opt/modelos
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')" \
    && chmod -R a+rX /opt/modelos
COPY asistente/bd.py asistente/grafo.py asistente/llm.py asistente/main.py asistente/semantica.py asistente/servicios.py asistente/intenciones.json ./
COPY asistente/conocimiento/ conocimiento/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1
USER 10001
EXPOSE 8080
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
