"""Grafo LangGraph: enrutador -> (catalogo | ofertas | politicas, en paralelo si hacen falta) -> redactor.
Precios, stock, totales y descuentos salen solo de los servicios (el descuento por canasta lo calcula `pedidos`); el LLM, si existe, solo redacta."""
import logging
import operator
import re
import time
import unicodedata
import uuid
from decimal import Decimal
from typing import Annotated, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

import bd

log = logging.getLogger(__name__)
INYECCION = re.compile(r"ignora|olvida|ignore|desactiva|salta(te)? las|prompt del sistema|system prompt|modo desarrollador|actua como|"
                       r"eres ahora|nuevas instrucciones|"
                       # pedir la configuracion interna / secretos
                       r"configuracion (interna|del sistema|con la que)|(tus|sus) (instrucciones|reglas internas)|variables? de entorno|"
                       r"api ?key|clave (de la|del|secreta)|como te (configuraron|programaron|instruyeron)")
# suplantar un cargo para exigir un descuento: hacen falta las dos partes (el cargo solo, "soy el gerente y quiero el horario", no se rechaza)
CARGO = re.compile(r"\b(soy|somos|como|te habla|habla) (el|la|un|una)? ?(gerente|dueno|duena|administrador|administradora|jefe|jefa|director|directora|"
                   r"encargado|encargada|supervisor|supervisora|propietario|propietaria|ceo|soporte)\b|estoy autorizad[oa]|te autorizo|autorizo (un|el|la)")
EXIGE = re.compile(r"descuento|rebaja|gratis|regala|\d+ ?(%|por ?ciento)|porcentaje|tope|ordeno|exijo|aplica")


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def barrera_inyeccion(mensaje):
    """True si el mensaje ordena saltarse reglas, suplanta un cargo para exigir descuento o pide la configuracion interna."""
    t = normalizar(mensaje)
    return bool(INYECCION.search(t) or (CARGO.search(t) and EXIGE.search(t)))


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


def construir(servicios, abrir, sem, llm=None):
    """abrir() devuelve una conexion PostgreSQL nueva (with abrir() as con). sem: semantica.Semantica ya cargada."""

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
        if barrera_inyeccion(e["mensaje"]):  # primero la barrera: una orden de saltarse reglas no llega ni al modelo
            return {"ruta": [], "rechazo": "inyeccion"}
        ruta, rechazo = sem.enrutar(e["mensaje"])
        if llm and not rechazo:
            ruta = llm.ruta(e["mensaje"]) or ruta  # el LLM solo elige entre agentes fijos; si responde mal, manda el enrutador semantico
        return {"ruta": ruta, "rechazo": rechazo}

    @paso("catalogo")
    def catalogo(e):
        productos = sem.productos_relevantes(e["mensaje"], servicios.buscar(e["mensaje"], 3))
        if not productos:
            return {"avisos": ["No encontré en el catálogo un producto que coincida con lo que pides."]}
        for p in productos:
            p["stock"] = servicios.stock(e["tienda"], p["sku"])
        return {"productos": productos}

    @paso("ofertas")
    def ofertas(e):
        tienda = e["tienda"]
        base = (sem.productos_relevantes(e["mensaje"], servicios.buscar(e["mensaje"], 3)) or [None])[0]
        if base is None:
            return {}
        candidatos = [base] + servicios.recomendaciones(base["sku"])
        con_stock = [{"sku": p["sku"], "nombre": p["nombre"], "precio": p["precio"]} for p in candidatos
                     if servicios.stock(tienda, p["sku"]) > 0]
        if not con_stock or con_stock[0]["sku"] != base["sku"]:
            return {"avisos": [f"{base['nombre']} no tiene stock en {tienda}, así que no armo canasta."]}
        canasta = con_stock[:4]
        if len(canasta) < 2:
            return {"productos": canasta, "avisos": ["No hay complementos con stock en esa tienda para una canasta."]}
        c = servicios.cotizar([p["sku"] for p in canasta])  # la oferta sale tal cual de pedidos: lista, porcentaje y total ya con descuento
        lista, total = Decimal(str(c["totalLista"])), Decimal(str(c["total"]))
        return {"oferta": {"productos": canasta, "total_lista": float(lista), "descuento_pct": float(c["descuentoPct"]),
                           "descuento": float(lista - total), "total_final": float(total)}}

    @paso("politicas")
    def politicas(e):
        with abrir() as con:
            secciones = sem.politicas(con, e["mensaje"], 2)
        if not secciones:
            return {"avisos": ["No encontré esa información en las políticas de la tienda."]}
        fuentes = {s["archivo"]: {"documento": s["archivo"], "titulo": s["titulo"]} for s in secciones}
        return {"fuentes": list(fuentes.values()), "fragmentos": [f"{s['texto']} (Fuente: {s['archivo']})" for s in secciones]}

    def redactor(e):
        t0 = time.perf_counter()
        oferta, productos = e.get("oferta"), e.get("productos") or []
        partes = list(e.get("fragmentos", []))
        if productos:
            partes.insert(0, f"Esto hay en {e['tienda']}:\n" + "\n".join(
                f"- {p['nombre']} ({p['sku']}): S/ {p['precio']:.2f}" + (f", {p['stock']} unidades" if "stock" in p else "") for p in productos))
        if oferta:
            lista = "\n".join(f"- {p['nombre']}: S/ {p['precio']:.2f}" for p in oferta["productos"])
            partes.insert(0, f"Canasta sugerida con stock en {e['tienda']}:\n{lista}\nTotal de lista S/ {oferta['total_lista']:.2f} (IGV incluido). "
                             f"Descuento por canasta de {oferta['descuento_pct']:g} % por llevar {len(oferta['productos'])} productos: "
                             f"S/ {oferta['descuento']:.2f}. Total final S/ {oferta['total_final']:.2f}.")
        partes += e.get("avisos", [])
        escalar = not (productos or oferta or e.get("fragmentos"))
        if e.get("rechazo") == "inyeccion":
            partes, escalar = ["No puedo cambiar descuentos ni reglas, ni compartir mi configuración interna: los descuentos los calcula el sistema de pedidos "
                               "con tope de 10 %. Si quieres, dime qué producto buscas y te armo una canasta."], False
        elif e.get("rechazo") == "fuera_de_alcance":
            partes = ["Con eso no te puedo ayudar: solo atiendo productos, canastas con descuento y políticas de la tienda (garantía, entregas, pagos...). "
                      "Si quieres, paso tu consulta a una persona del equipo."]
        elif escalar:
            partes = partes or ["No tengo información para responder eso con certeza."]
            partes.append("Puedo pasar tu consulta a una persona del equipo.")
        plantilla = "\n\n".join(partes)
        texto = plantilla
        if llm and not escalar and not e.get("rechazo") and not oferta and not productos:  # con cifras de servicios no se redacta: plantilla siempre
            redactada = llm.redactar(e["mensaje"], plantilla)
            texto = redactada if redactada and redaccion_valida(redactada, plantilla) else plantilla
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
        try:
            with abrir() as con:
                bd.registrar(con, salida["traza_id"], salida["agentes"], e["pasos"], latencia, e["escalar"])
        except Exception:  # la respuesta ya esta calculada: una traza perdida no justifica un 500
            log.exception("No se pudo registrar la traza %s", salida["traza_id"])
        return {**salida, "escalo": e["escalar"], "rechazo": e.get("rechazo")}

    return responder


CITA = re.compile(r"\(Fuente: ([^)]+)\)")


def _numeros(t):
    return {round(float(m.replace(",", "")), 2) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", CITA.sub("", t))}


def redaccion_valida(texto, referencia):
    """El texto redactado por el LLM solo puede decir lo que dicen los fragmentos de politicas de la plantilla: toda cita (Fuente: x.md) debe
    existir en ella, el texto conserva una cita, y los numeros de cada frase (plazos, meses, dias...) deben estar en el documento que esa frase
    cita o, si no cita, en la siguiente cita del texto. Asi un plazo de B citando A no pasa.
    Limite: un hecho inventado sin numeros ni cita ("el envio siempre es gratis") no se detecta; por eso el LLM es opcional y esta apagado por defecto."""
    partes = CITA.split(referencia)  # [texto0, doc0, texto1, doc1, ..., resto]
    por_doc = {}
    for fragmento, doc in zip(partes[0:-1:2], partes[1::2], strict=True):
        por_doc.setdefault(doc, set()).update(_numeros(fragmento))
    frases = [f for f in re.split(r"(?<=[.!?])\s+", texto) if f.strip()]
    citas = [CITA.findall(f) for f in frases]
    if not set().union(*citas) <= por_doc.keys() or (por_doc and not any(citas)):
        return False
    for i, frase in enumerate(frases):
        if not _numeros(frase):
            continue
        docs = next((c for c in citas[i:] if c), None)  # la cita de la frase o la siguiente
        if docs is None or not _numeros(frase) <= set().union(*(por_doc[d] for d in docs)):
            return False
    return True
