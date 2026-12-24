"""PostgreSQL del asistente: esquema, reglas de descuento, busqueda de texto completo (RAG) y trazas sin datos personales."""
import json
import pathlib
import re

import psycopg

ESQUEMA = """
CREATE TABLE IF NOT EXISTS documento (
  archivo text PRIMARY KEY, titulo text NOT NULL, contenido text NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('spanish', titulo || ' ' || contenido)) STORED);
CREATE INDEX IF NOT EXISTS documento_tsv ON documento USING gin (tsv);
-- El descuento sale de aqui y nunca del LLM; el CHECK es el tope de 10 %.
CREATE TABLE IF NOT EXISTS regla_descuento (
  min_productos int PRIMARY KEY CHECK (min_productos >= 2),
  pct numeric(4,1) NOT NULL CHECK (pct > 0 AND pct <= 10));
CREATE TABLE IF NOT EXISTS conversacion (
  traza_id uuid PRIMARY KEY, creado timestamptz NOT NULL DEFAULT now(),
  agentes text[] NOT NULL, pasos jsonb NOT NULL, latencia_ms numeric NOT NULL, escalo boolean NOT NULL);
CREATE TABLE IF NOT EXISTS evaluacion_ia (
  id bigserial PRIMARY KEY, fecha timestamptz NOT NULL DEFAULT now(), componente text NOT NULL,
  variante text NOT NULL, metrica text NOT NULL, valor double precision NOT NULL, version_git text NOT NULL);
"""
REGLAS = [(2, 3), (3, 5), (4, 8), (5, 10)]  # productos distintos en la canasta -> % de descuento


def conectar(url, esquema=None):
    """esquema: search_path propio (las pruebas usan uno temporal y lo borran)."""
    return psycopg.connect(url, autocommit=True, **({"options": f"-c search_path={esquema}"} if esquema else {}))


def iniciar(con, carpeta):
    """Crea el esquema, siembra las reglas y carga los documentos Markdown (idempotente)."""
    con.execute(ESQUEMA)
    for minimo, pct in REGLAS:
        con.execute("INSERT INTO regla_descuento VALUES (%s, %s) ON CONFLICT DO NOTHING", (minimo, pct))
    for f in sorted(pathlib.Path(carpeta).glob("*.md")):
        texto = f.read_text(encoding="utf-8")
        titulo = texto.splitlines()[0].lstrip("# ").strip()
        con.execute("INSERT INTO documento (archivo, titulo, contenido) VALUES (%s, %s, %s) "
                    "ON CONFLICT (archivo) DO UPDATE SET titulo = excluded.titulo, contenido = excluded.contenido",
                    (f.name, titulo, texto))


def porcentaje_descuento(con, productos):
    fila = con.execute("SELECT max(pct) FROM regla_descuento WHERE min_productos <= %s", (productos,)).fetchone()
    return min(float(fila[0] or 0), 10.0)  # el tope tambien en codigo, por si alguien relaja el CHECK


def buscar_documentos(con, texto, k=3):
    """Texto completo en espanol: terminos de la pregunta unidos con OR y ordenados por ts_rank_cd."""
    return con.execute(
        "WITH q AS (SELECT to_tsquery('spanish', nullif(replace(plainto_tsquery('spanish', %s)::text, '&', '|'), '')) AS t) "
        "SELECT archivo, titulo, contenido FROM documento, q WHERE tsv @@ q.t ORDER BY ts_rank_cd(tsv, q.t) DESC, archivo LIMIT %s",
        (texto, k)).fetchall()


def fragmentos(contenido, texto, n=2):
    """Los n parrafos del documento que mas terminos comparten con la pregunta."""
    pregunta = set(re.findall(r"\w{4,}", texto.lower()))
    parrafos = [p.strip() for p in contenido.split("\n\n")[1:] if p.strip()]
    puntaje = lambda p: len(pregunta & set(re.findall(r"\w{4,}", p.lower())))  # noqa: E731
    return [p for p in sorted(parrafos, key=puntaje, reverse=True)[:n] if puntaje(p) > 0] or parrafos[:1]


def registrar(con, traza_id, agentes, pasos, latencia_ms, escalo):
    """Solo metadatos de la conversacion: ni el mensaje ni el cliente se guardan."""
    con.execute("INSERT INTO conversacion VALUES (%s, now(), %s, %s, %s, %s)",
                (traza_id, agentes, json.dumps(pasos), latencia_ms, escalo))
