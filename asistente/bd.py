"""PostgreSQL del asistente: esquema, reglas de descuento, secciones del conocimiento (texto completo) y trazas sin datos personales."""
import json
import pathlib

import psycopg

ESQUEMA = """
-- Una fila por seccion (bloque) de cada Markdown. `preguntas` (las "Preguntas tipicas") se indexa pero nunca se muestra.
CREATE TABLE IF NOT EXISTS seccion (
  archivo text NOT NULL, orden int NOT NULL, titulo text NOT NULL, texto text NOT NULL, preguntas text NOT NULL DEFAULT '',
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('spanish', titulo || ' ' || texto || ' ' || preguntas)) STORED,
  PRIMARY KEY (archivo, orden));
CREATE INDEX IF NOT EXISTS seccion_tsv ON seccion USING gin (tsv);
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
CLAVE_CARGA = 7_301_001  # candado consultivo: una sola replica a la vez crea el esquema y recarga el conocimiento
MARCA_PREGUNTAS = "Preguntas típicas:"


def conectar(url, esquema=None):
    """esquema: search_path propio (las pruebas usan uno temporal y lo borran)."""
    return psycopg.connect(url, autocommit=True, **({"options": f"-c search_path={esquema}"} if esquema else {}))


def secciones_de(archivo, texto):
    """Parte un Markdown en secciones: (archivo, orden, titulo, texto visible, preguntas tipicas).
    Cada bloque separado por una linea en blanco es una seccion; su linea 'Preguntas típicas: a | b' no es texto visible."""
    titulo, *bloques = [b.strip() for b in texto.strip().split("\n\n") if b.strip()]
    titulo = titulo.splitlines()[0].lstrip("# ").strip()
    salida = []
    for b in bloques:
        lineas = b.splitlines()
        visible = "\n".join(x for x in lineas if not x.startswith(MARCA_PREGUNTAS)).strip()
        preguntas = [q.strip() for x in lineas if x.startswith(MARCA_PREGUNTAS) for q in x[len(MARCA_PREGUNTAS):].split("|") if q.strip()]
        if visible:
            salida.append((archivo, len(salida), titulo, visible, "\n".join(preguntas)))
    return salida


def iniciar(con, carpeta):
    """Crea el esquema, siembra las reglas y recarga el conocimiento en UNA transaccion bajo un candado:
    quien consulte durante un despliegue ve el conocimiento anterior completo o el nuevo completo, nunca vacio,
    y dos replicas que arrancan juntas se turnan en vez de chocar. Una carpeta sin Markdown no borra nada."""
    filas = [s for f in sorted(pathlib.Path(carpeta).glob("*.md")) for s in secciones_de(f.name, f.read_text(encoding="utf-8"))]
    if not filas:
        raise RuntimeError(f"No hay documentos Markdown con contenido en {carpeta}: no se recarga el conocimiento.")
    with con.transaction():
        con.execute("SELECT pg_advisory_xact_lock(%s)", (CLAVE_CARGA,))
        con.execute(ESQUEMA)
        for minimo, pct in REGLAS:
            con.execute("INSERT INTO regla_descuento VALUES (%s, %s) ON CONFLICT DO NOTHING", (minimo, pct))
        con.execute("DELETE FROM seccion")  # DELETE (no TRUNCATE): no toma el candado exclusivo que frenaria las lecturas
        with con.cursor() as cur:
            cur.executemany("INSERT INTO seccion (archivo, orden, titulo, texto, preguntas) VALUES (%s, %s, %s, %s, %s)", filas)


def porcentaje_descuento(con, productos):
    fila = con.execute("SELECT max(pct) FROM regla_descuento WHERE min_productos <= %s", (productos,)).fetchone()
    return min(float(fila[0] or 0), 10.0)  # el tope tambien en codigo, por si alguien relaja el CHECK


def secciones(con):
    return con.execute("SELECT archivo, orden, titulo, texto, preguntas FROM seccion ORDER BY archivo, orden").fetchall()


def contar_secciones(con):
    return con.execute("SELECT count(*) FROM seccion").fetchone()[0]


def buscar_texto(con, texto, k=10):
    """Texto completo en espanol: terminos de la pregunta unidos con OR y ordenados por ts_rank_cd. Devuelve [(archivo, orden)]."""
    return con.execute(
        "WITH q AS (SELECT to_tsquery('spanish', nullif(replace(plainto_tsquery('spanish', %s)::text, '&', '|'), '')) AS t) "
        "SELECT archivo, orden FROM seccion, q WHERE tsv @@ q.t ORDER BY ts_rank_cd(tsv, q.t) DESC, archivo, orden LIMIT %s",
        (texto, k)).fetchall()


def registrar(con, traza_id, agentes, pasos, latencia_ms, escalo):
    """Solo metadatos de la conversacion: ni el mensaje ni el cliente se guardan."""
    con.execute("INSERT INTO conversacion VALUES (%s, now(), %s, %s, %s, %s)",
                (traza_id, agentes, json.dumps(pasos), latencia_ms, escalo))
