#!/usr/bin/env bash
# Despliega la candidata de los 4 servicios en un namespace, prueba como lo haria un cliente y, si falla, rollback verificado.
# Uso: bash scripts/desplegar.sh <namespace> <version> <simular_fallo:true|false>
set -euo pipefail
source "$(dirname "$0")/probar.sh"
ns=$1; version=$2; simular=${3:-false}
apps=(buscador pedidos web asistente)
puerto=$((18000 + RANDOM % 1000))

version_de() { kubectl -n "$ns" get deploy/"$1" -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="APP_VERSION")].value}'; }

probar() {   # todo pasa por la tienda (nginx), como un cliente: buscar con error de tipeo, cotizar y leer el balance
  kubectl -n "$ns" port-forward svc/web "$puerto":80 >/dev/null 2>&1 & pf=$!
  trap 'kill $pf 2>/dev/null || true' RETURN
  curl -s --retry 40 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$puerto/" >/dev/null   # el tunel tarda en abrir
  for a in "${apps[@]}"; do [ "$(version_de "$a")" = "$1" ] || return 1; done
  local u="http://127.0.0.1:$puerto/api"
  probar_tienda "$u"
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
