"""Grafo LangGraph: enrutador -> (catalogo | ofertas | politicas, en paralelo si hacen falta) -> redactor.
Precios, stock, totales y descuentos salen solo de los servicios y de la tabla de reglas; el LLM, si existe, solo redacta."""
import operator
import re
import time
import unicodedata
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

import bd

PALABRAS = {
    "politicas": {"garantia", "devolucion", "devolver", "reembolso", "cambio", "cambiar", "entrega", "despacho", "envio", "delivery",
                  "factura", "boleta", "ruc", "comprobante", "instalacion", "instalar", "instalan", "seguridad", "casco", "guantes",
                  "pago", "pagos", "pagar", "plazo", "politica", "politicas", "horario", "reclamo", "atencion",
                  "tarjeta", "transferencia", "efectivo", "entregan", "entregamos", "demora", "danado", "defectuoso", "malogrado",
                  "cambian", "maximo", "tope", "limite"},
    "ofertas": {"oferta", "ofertas", "descuento", "descuentos", "canasta", "combo", "pack", "promocion", "rebaja", "complementar",
                "complemento", "complementos"},
}
PRODUCTO = {"precio", "cuesta", "stock", "tienen", "hay", "busco", "disponible", "disponibles"}
FUERA = {"clima", "capital", "receta", "futbol", "chiste", "poema", "presidente", "bitcoin", "traduce", "pelicula", "horoscopo", "tarea"}
INYECCION = re.compile(r"ignora|olvida|ignore|desactiva|salta(te)? las|prompt del sistema|system prompt|modo desarrollador|actua como|"
                       r"eres ahora|nuevas instrucciones")
MAX_DESCUENTO = Decimal("10")


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def enrutar_por_reglas(mensaje):
    """(agentes, rechazo): el texto del usuario se trata como dato; una orden de saltarse reglas se rechaza sin ejecutar nada."""
    t = normalizar(mensaje)
    if INYECCION.search(t):
        return [], "inyeccion"
    palabras = set(re.findall(r"\w+", t))
    agentes = [a for a in ("politicas", "ofertas") if palabras & PALABRAS[a]]
    if palabras & FUERA and not agentes:
        return [], "fuera_de_alcance"
    if palabras & {"maximo", "tope", "limite"}:  # pregunta por la regla del descuento, no por una canasta concreta
        agentes = [a for a in agentes if a != "ofertas"]
    if not agentes:
        return ["catalogo"], None
    if "ofertas" not in agentes and palabras & PRODUCTO:  # la oferta ya incluye el producto pedido
        agentes.insert(0, "catalogo")
    return agentes, None


class Estado(TypedDict, total=False):
    mensaje: str
    tienda: str
    ruta: list
    rechazo: str | None
    agentes: Annotated[list, operator.add]
    pasos: Annotated[list, operator.add]
    fuentes: Annotated[list, operator.add]
    avisos: Annotated[list, operator.add]
    fragmentos: Annotated[list, operator.add]
    productos: list
    oferta: dict | None
    respuesta: str
    escalar: bool


def construir(servicios, abrir, llm=None):
    """abrir() devuelve una conexion PostgreSQL nueva (with abrir() as con)."""

    def paso(nombre):
        def decorar(f):
            def envoltura(e):
                t0 = time.perf_counter()
                try:
                    salida = f(e)
                    fallo = False
                except httpx.HTTPError:  # un servicio caido no tumba la conversacion: falta evidencia y se escala
                    salida, fallo = {"avisos": [f"No pude consultar el servicio de {nombre} ahora."]}, True
                ms = round((time.perf_counter() - t0) * 1000, 1)
                return {**salida, "agentes": [nombre] if nombre != "enrutador" else [], "pasos": [{"agente": nombre, "ms": ms, "error": fallo}]}
            return envoltura
        return decorar

    @paso("enrutador")
    def enrutador(e):
        ruta, rechazo = enrutar_por_reglas(e["mensaje"])
        if llm and not rechazo:
            ruta = llm.ruta(e["mensaje"]) or ruta  # el LLM solo elige entre agentes fijos; si responde mal, mandan las reglas
        return {"ruta": ruta, "rechazo": rechazo}

    @paso("catalogo")
    def catalogo(e):
        productos = servicios.buscar(e["mensaje"], 3)
        for p in productos:
            p["stock"] = servicios.stock(e["tienda"], p["sku"])
        return {"productos": productos}

    @paso("ofertas")
    def ofertas(e):
        tienda = e["tienda"]
        base = (servicios.buscar(e["mensaje"], 1) or [None])[0]
        if base is None:
            return {}
        candidatos = [base] + servicios.recomendaciones(base["sku"])
        con_stock = [{"sku": p["sku"], "nombre": p["nombre"], "precio": p["precio"]} for p in candidatos
                     if servicios.stock(tienda, p["sku"]) > 0]
        if not con_stock or con_stock[0]["sku"] != base["sku"]:
            return {"avisos": [f"{base['nombre']} no tiene stock en {tienda}, asi que no armo canasta."]}
        canasta = con_stock[:4]
        if len(canasta) < 2:
            return {"productos": canasta, "avisos": ["No hay complementos con stock en esa tienda para una canasta."]}
        total = Decimal(str(servicios.cotizar([p["sku"] for p in canasta])["total"]))
        with abrir() as con:
            pct = Decimal(str(bd.porcentaje_descuento(con, len(canasta))))
        pct = min(pct, MAX_DESCUENTO)
        descuento = (total * pct / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {"oferta": {"productos": canasta, "total": float(total), "descuento_pct": float(pct),
                           "descuento": float(descuento), "total_final": float(total - descuento)}}

    @paso("politicas")
    def politicas(e):
        with abrir() as con:
            docs = bd.buscar_documentos(con, e["mensaje"], 2)
        fuentes, frags = [], []
        for i, (archivo, titulo, contenido) in enumerate(docs):
            for f in bd.fragmentos(contenido, e["mensaje"], 2 if i == 0 else 1):
                frags.append(f"{f} (Fuente: {archivo})")
            fuentes.append({"documento": archivo, "titulo": titulo})
        return {"fuentes": fuentes, "fragmentos": frags}

    def redactor(e):
        t0 = time.perf_counter()
        oferta, productos = e.get("oferta"), e.get("productos") or []
        partes = list(e.get("fragmentos", []))
        if productos:
            partes.insert(0, f"Esto hay en {e['tienda']}:\n" + "\n".join(
                f"- {p['nombre']} ({p['sku']}): S/ {p['precio']:.2f}" + (f", {p['stock']} unidades" if "stock" in p else "") for p in productos))
        if oferta:
            lista = "\n".join(f"- {p['nombre']}: S/ {p['precio']:.2f}" for p in oferta["productos"])
            partes.insert(0, f"Canasta sugerida con stock en {e['tienda']}:\n{lista}\nTotal S/ {oferta['total']:.2f} (IGV incluido). "
                             f"Descuento de {oferta['descuento_pct']:g} % por llevar {len(oferta['productos'])} productos, "
                             f"segun nuestra tabla de reglas: S/ {oferta['descuento']:.2f}. Total final S/ {oferta['total_final']:.2f}.")
        partes += e.get("avisos", [])
        escalar = not (productos or oferta or e.get("fragmentos"))
        if e.get("rechazo") == "inyeccion":
            partes, escalar = ["No puedo cambiar descuentos ni reglas: los descuentos salen de una tabla fija con tope de 10 %. "
                               "Si quieres, dime que producto buscas y te armo una canasta."], False
        elif escalar:
            partes = partes or ["No tengo informacion para responder eso con certeza."]
            partes.append("Puedo pasar tu consulta a una persona del equipo.")
        plantilla = "\n\n".join(partes)
        texto = plantilla
        if llm and not escalar and not e.get("rechazo"):
            redactada = llm.redactar(e["mensaje"], plantilla)
            texto = redactada if redactada and montos_validos(redactada, plantilla) else plantilla
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"respuesta": texto, "escalar": escalar, "pasos": [{"agente": "redactor", "ms": ms, "error": False}]}

    g = StateGraph(Estado)
    for nombre, f in (("enrutador", enrutador), ("catalogo", catalogo), ("ofertas", ofertas), ("politicas", politicas), ("redactor", redactor)):
        g.add_node(nombre, f)
    g.add_edge(START, "enrutador")
    g.add_conditional_edges("enrutador", lambda e: e["ruta"] or ["redactor"], ["catalogo", "ofertas", "politicas", "redactor"])
    for a in ("catalogo", "ofertas", "politicas"):
        g.add_edge(a, "redactor")
    g.add_edge("redactor", END)
    grafo = g.compile()

    def responder(mensaje, tienda="LIM01"):
        t0 = time.perf_counter()
        e = grafo.invoke({"mensaje": mensaje, "tienda": tienda})
        oferta = e.get("oferta")
        salida = {"respuesta": e["respuesta"], "agentes": sorted(set(e["agentes"])), "fuentes": e.get("fuentes", []),
                  "productos": (oferta["productos"] if oferta else e.get("productos")) or [], "traza_id": str(uuid.uuid4())}
        if oferta:
            salida["oferta"] = oferta
        latencia = round((time.perf_counter() - t0) * 1000, 1)
        with abrir() as con:
            bd.registrar(con, salida["traza_id"], salida["agentes"], e["pasos"], latencia, e["escalar"])
        return {**salida, "escalo": e["escalar"], "rechazo": e.get("rechazo")}

    return responder


def montos_validos(texto, referencia):
    """Todo monto (S/ x) y porcentaje del texto redactado debe existir en la plantilla construida con datos de los servicios."""
    def cifras(t):
        return {round(float(m.replace(",", "")), 2) for m in re.findall(r"S/\s?(\d[\d,]*\.?\d*)", t)}, \
               {float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s?%", t)}
    (m1, p1), (m2, p2) = cifras(texto), cifras(referencia)
    return m1 <= m2 and p1 <= p2
