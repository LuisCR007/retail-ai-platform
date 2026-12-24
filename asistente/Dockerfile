# Contexto: raiz del repo (docker build -f asistente/Dockerfile .)
FROM python:3.12.15-slim-bookworm
WORKDIR /app
COPY asistente/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY asistente/bd.py asistente/grafo.py asistente/llm.py asistente/main.py asistente/servicios.py ./
COPY asistente/conocimiento/ conocimiento/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
