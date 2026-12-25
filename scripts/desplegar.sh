#!/usr/bin/env bash
# Despliega la candidata de los 4 servicios en un namespace, prueba como lo haria un cliente y, si falla, rollback verificado.
# Uso: bash scripts/desplegar.sh <namespace> <version> <simular_fallo:true|false>
set -euo pipefail
ns=$1; version=$2; simular=${3:-false}
apps=(buscador pedidos web asistente)
puerto=$((18000 + RANDOM % 1000))

version_de() { kubectl -n "$ns" get deploy/"$1" -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="APP_VERSION")].value}'; }

probar() {   # todo pasa por la tienda (nginx), como un cliente: buscar con error de tipeo, cotizar y leer el balance
  kubectl -n "$ns" port-forward svc/web "$puerto":80 >/dev/null 2>&1 & pf=$!
  trap 'kill $pf 2>/dev/null || true' RETURN
  sleep 3
  for a in "${apps[@]}"; do [ "$(version_de "$a")" = "$1" ] || return 1; done
  local u="http://127.0.0.1:$puerto/api"
  curl -fs "$u/buscar?q=talador%20percutor&n=3" -o b.json || return 1
  jq -c '{corregida, primero: .resultados[0].nombre, ms: (.ms * 100 | round / 100)}' b.json
  jq -e '.corregida == "taladro percutor" and (.resultados[0].nombre | startswith("Taladro percutor"))' b.json >/dev/null || return 1
  # 1 x S/ 117.90 con IGV incluido: valor de venta 99.92 + IGV 17.98, asiento cuadrado. Cotizar no ensucia el libro.
  curl -fs -H 'Content-Type: application/json' -d '{"items":[{"sku":"FER-00001","cantidad":1}]}' "$u/cotizaciones" -o c.json || return 1
  jq -c '{total, valorVenta, igv}' c.json
  jq -e '.total == 117.9 and .valorVenta == 99.92 and .igv == 17.98 and ([.asiento[].debe] | add) == ([.asiento[].haber] | add)' c.json >/dev/null || return 1
  curl -fs "$u/balance" | jq -e '.cuadra' >/dev/null || return 1   # lee PostgreSQL: la base del ambiente responde y el libro cuadra
  # Asistente (sin LLM: plantillas): una pregunta de politicas con cita y una de canasta con el descuento que calcula pedidos (tope 10 %)
  curl -fs -H 'Content-Type: application/json' -d '{"mensaje":"¿Cuántos meses de garantía tiene un taladro?"}' "$u/asistente" -o a.json || return 1
  jq -e '.fuentes[0].documento == "garantia.md" and (.respuesta | contains("24 meses"))' a.json >/dev/null || return 1
  curl -fs -H 'Content-Type: application/json' -d '{"mensaje":"Quiero un taladro percutor, ¿qué oferta de canasta tienen?"}' "$u/asistente" -o o.json || return 1
  jq -c '.oferta | {total_lista, descuento_pct, total_final}' o.json
  jq -e '.oferta | (.productos | length) >= 2 and .descuento_pct > 0 and .descuento_pct <= 10 and ((.total_lista - .descuento - .total_final) | fabs) < 0.011 and .total_final < .total_lista' o.json >/dev/null
}

kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
if ! kubectl -n "$ns" get deploy/web >/dev/null 2>&1; then
  clave=$(kubectl -n infra get secret postgres -o jsonpath='{.data.password}' | base64 -d)
  kubectl -n infra exec deploy/postgres -- psql -U postgres -qc "CREATE DATABASE pedidos_$ns" -c "CREATE DATABASE asistente_$ns"
  kubectl -n "$ns" create secret generic asistente-bd \
    --from-literal=conexion="postgresql://postgres:$clave@postgres.infra.svc.cluster.local/asistente_$ns"
  kubectl -n "$ns" create secret generic pedidos-bd \
    --from-literal=conexion="Host=postgres.infra.svc.cluster.local;Database=pedidos_$ns;Username=postgres;Password=$clave"
  kubectl -n "$ns" apply -f k8s/apps.yaml
  for a in "${apps[@]}"; do kubectl -n "$ns" set env deploy/"$a" APP_VERSION=estable; done
  for a in "${apps[@]}"; do kubectl -n "$ns" rollout status deploy/"$a" --timeout=240s; done
fi
previa=$(version_de web)
echo "[$ns] version previa: $previa -> candidata: $version"

# Falla simulada: la candidata de pedidos aplica una tasa de IGV equivocada. Arranca y su /health responde:
# solo la prueba funcional (la cotizacion) lo detecta.
for a in "${apps[@]}"; do
  extra=(); [ "$simular" = "true" ] && [ "$a" = pedidos ] && extra=(IGV_TASA=0.19)
  kubectl -n "$ns" set env deploy/"$a" APP_VERSION="$version" "${extra[@]}"
done

ok=true
for a in "${apps[@]}"; do kubectl -n "$ns" rollout status deploy/"$a" --timeout=240s || ok=false; done
if $ok && probar "$version"; then echo "[$ns] OK: $version en servicio"; exit 0; fi

echo "::error::[$ns] la version $version fallo; rollback automatico de los 4 servicios a $previa"
# diagnostico: si la API de Kubernetes tropieza un momento, no debe impedir el rollback (set -e + pipefail)
kubectl -n "$ns" get pods || true; kubectl -n "$ns" get events --sort-by=.lastTimestamp | tail -6 || true
# Limite: todas las versiones usan la misma imagen local tienda-*:ci (imagePullPolicy: Never), asi que "rollout undo" restaura la
# configuracion de la plantilla (APP_VERSION, IGV_TASA...) pero NO el codigo: una imagen rota seguiria rota. Para revertir codigo haria falta
# etiquetar cada imagen con su version y usar "kubectl set image" (no se hizo: no se pudo probar con kind).
for a in "${apps[@]}"; do kubectl -n "$ns" rollout undo deploy/"$a"; done
for a in "${apps[@]}"; do kubectl -n "$ns" rollout status deploy/"$a" --timeout=240s; done
probar "$previa" && echo "[$ns] rollback verificado: responde $previa, cobra bien y el libro cuadra"
exit 1
