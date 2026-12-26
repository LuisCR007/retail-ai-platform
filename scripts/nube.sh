#!/usr/bin/env bash
# Publica en Cloud Run las imagenes que ya aprobo la cascada: candidata sin trafico -> prueba funcional -> 100 % -> verificacion -> vuelta atras.
# Uso: bash scripts/nube.sh <etiqueta de imagen> <simular_fallo:true|false>   (PROYECTO y REGION en el entorno)
set -euo pipefail
source "$(dirname "$0")/probar.sh"
etiqueta=$1; simular=${2:-false}
registro="$REGION-docker.pkg.dev/$PROYECTO/apps"
run() { local orden=$1 servicio=$2; shift 2; gcloud run services "$orden" "$servicio" --project "$PROYECTO" --region "$REGION" --quiet "$@"; } # antes de --container: despues, gcloud las rechaza
estado() { run describe tienda --format=json; }

previa=$(estado | jq -r '.status.traffic[] | select(.percent == 100).revisionName')
url=$(estado | jq -r .status.url)
# La falla simulada es la misma de Kubernetes: un IGV equivocado que /health no detecta y la cotizacion si.
igv=0.18; [ "$simular" = true ] && igv=0.19
args=()
for s in web buscador pedidos asistente; do
  args+=(--container "$s" --image "$registro/$s:$etiqueta")
  [ "$s" = pedidos ] && args+=(--update-env-vars "IGV_TASA=$igv")
done
run update tienda --no-traffic --tag candidata "${args[@]}"
nueva=$(estado | jq -r .status.latestCreatedRevisionName)
candidata=$(estado | jq -r '.status.traffic[] | select(.tag == "candidata").url')
echo "[nube] en servicio: $previa -> candidata: $nueva"

if ! probar_tienda "$candidata/api"; then
  echo "::error::[nube] la candidata $nueva fallo su prueba; los clientes siguen en $previa"
  exit 1
fi
run update-traffic tienda --to-revisions "$nueva=100" >/dev/null
if probar_tienda "$url/api"; then echo "[nube] OK: $nueva en servicio en $url"; exit 0; fi

echo "::error::[nube] $nueva fallo con trafico real; se vuelve a $previa"
run update-traffic tienda --to-revisions "$previa=100" >/dev/null
probar_tienda "$url/api" && echo "[nube] vuelta atras verificada: responde $previa"
exit 1
