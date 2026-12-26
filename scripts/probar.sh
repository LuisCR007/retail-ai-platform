# Prueba funcional por la puerta del cliente. La usan Kubernetes (desplegar.sh) y la nube (nube.sh): probar_tienda <url>/api
probar_tienda() {
  local u=$1
  curl -fs "$u/buscar?q=talador%20percutor&n=3" -o b.json || return 1
  jq -c '{corregida, primero: .resultados[0].nombre, ms: (.ms * 100 | round / 100)}' b.json
  jq -e '.corregida == "taladro percutor" and (.resultados[0].nombre | startswith("Taladro percutor"))' b.json >/dev/null || return 1
  # 1 x S/ 117.90 con IGV incluido: valor de venta 99.92 + IGV 17.98, asiento cuadrado. Cotizar no ensucia el libro.
  curl -fs -H 'Content-Type: application/json' -d '{"items":[{"sku":"FER-00001","cantidad":1}]}' "$u/cotizaciones" -o c.json || return 1
  jq -c '{total, valorVenta, igv}' c.json
  jq -e '.total == 117.9 and .valorVenta == 99.92 and .igv == 17.98 and ([.asiento[].debe] | add) == ([.asiento[].haber] | add)' c.json >/dev/null || return 1
  curl -fs "$u/balance" | jq -e '.cuadra' >/dev/null || return 1   # lee PostgreSQL: la base del ambiente responde y el libro cuadra
  # Asistente (sin LLM: plantillas): una pregunta de politicas con cita y una de canasta con el descuento que calcula pedidos (tope 10 %)
  curl -fs -H 'Content-Type: application/json' -d '{"mensaje":"\u00bfCu\u00e1ntos meses de garant\u00eda tiene un taladro?"}' "$u/asistente" -o a.json || return 1
  jq -e '.fuentes[0].documento == "garantia.md" and (.respuesta | contains("24 meses"))' a.json >/dev/null || return 1
  curl -fs -H 'Content-Type: application/json' -d '{"mensaje":"Quiero un taladro percutor, \u00bfqu\u00e9 oferta de canasta tienen?"}' "$u/asistente" -o o.json || return 1
  jq -c '.oferta | {total_lista, descuento_pct, total_final}' o.json
  jq -e '.oferta | (.productos | length) >= 2 and .descuento_pct > 0 and .descuento_pct <= 10 and ((.total_lista - .descuento - .total_final) | fabs) < 0.011 and .total_final < .total_lista' o.json >/dev/null
}
