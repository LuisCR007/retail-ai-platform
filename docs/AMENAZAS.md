# Amenazas del asistente (STRIDE, breve)

Alcance: `asistente/` y su ruta `/api/asistente` en nginx. Datos 100 % sintéticos. Es un análisis de diseño, no una auditoría ni una prueba de penetración.

| STRIDE | Amenaza | Control que existe | Riesgo que queda |
|---|---|---|---|
| **S**poofing | Quien llama dice ser otro cliente o tienda | `cliente` y `tienda` se validan por patrón y no dan privilegios: el asistente solo lee catálogo, stock y cotizaciones | No hay autenticación: cualquiera que llegue a la tienda puede preguntar |
| **T**ampering | Inyección de prompt en el mensaje o en un documento para cambiar descuentos o precios | Texto tratado como dato; órdenes de saltarse reglas se rechazan; el descuento sale de `regla_descuento` con `CHECK` ≤ 10 %; los montos del LLM se validan contra los datos | Un documento de `conocimiento/` malicioso (quien edita el repo) cambiaría las respuestas de políticas |
| **R**epudiation | «Yo no pregunté eso» / no se sabe qué agentes respondieron | `traza_id` con agentes, latencia por paso y escalamiento en `conversacion` | La traza no guarda el texto (a propósito, por privacidad): no permite reconstruir la conversación |
| **I**nformation disclosure | El modelo o los registros filtran datos personales o secretos | Sin datos personales en la traza; `ANTHROPIC_API_KEY` y la base llegan por variable/`Secret`; el prompt no lleva secretos | Si se activa el LLM, el mensaje del cliente se envía al proveedor del modelo |
| **D**enial of service | Ráfagas o mensajes enormes; servicio dependiente caído | Límite de 1000 caracteres (422), tiempos de espera, `max_tokens`, límites de memoria, prueba de carga k6; si un servicio cae se responde «no sé» y se escala | Sin límite de tasa por cliente; el costo del LLM crece con el tráfico |
| **E**levation of privilege | El modelo ejecuta acciones no previstas | El modelo no tiene herramientas ni escribe en pedidos: solo elige entre tres agentes y redacta | El enrutador por reglas es una lista de palabras: puede enrutar mal (se mide en `evaluar.py`) |
