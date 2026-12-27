#!/usr/bin/env bash
# Ensayo en EKS: publica las imagenes, despliega, compra como cliente, mide con carga retirando un nodo y ensaya una version mala.
# Uso (con la infraestructura creada): ORIGEN=<registro con las imagenes> VERSION=<etiqueta> bash infra/aws/probar.sh
# Al terminar: terraform -chdir=infra/aws destroy
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/probar.sh
: "${ORIGEN:?registro de origen, p. ej. us-central1-docker.pkg.dev/proyecto/apps}" "${VERSION:?etiqueta de las imagenes}"
export AWS_REGION="${AWS_REGION:-us-east-2}" AWS_PAGER="" MSYS_NO_PATHCONV=1
export KUBECONFIG="${KUBECONFIG:-$PWD/infra/aws/.terraform/kubeconfig}"
VUS="${VUS:-150}" DURACION="${DURACION:-3m}"
tf() { terraform -chdir=infra/aws output -raw "$1" | tr -d '\r'; }
registro=$(tf registro)

echo "== imagenes"
aws ecr get-login-password | crane auth login "$registro" -u AWS --password-stdin
for s in buscador pedidos web asistente; do
  crane manifest "$registro/tienda-$s:$VERSION" >/dev/null 2>&1 || crane copy --platform linux/amd64 "$ORIGEN/$s:$VERSION" "$registro/tienda-$s:$VERSION" 2>/dev/null &
done; wait

echo "== despliegue"
aws eks update-kubeconfig --name tienda >/dev/null
kubectl create namespace prod --dry-run=client -o yaml | kubectl apply -f -
# La clave va de Secrets Manager al Secret de Kubernetes sin pasar por la pantalla ni por disco.
clave=$(aws secretsmanager get-secret-value --secret-id "$(tf secreto_bd)" --query SecretString --output text | jq -r .password | tr -d '\r')
bd=$(tf bd); url=$(jq -rn --arg c "$clave" '$c|@uri'); net=${clave//\"/\"\"}
kubectl -n prod create secret generic pedidos-bd --dry-run=client -o yaml \
  --from-literal=conexion="Host=$bd;Database=tienda;Username=tienda;Password=\"$net\";SSL Mode=Require;Search Path=public" | kubectl apply -f - >/dev/null
kubectl -n prod create secret generic asistente-bd --dry-run=client -o yaml \
  --from-literal=conexion="postgresql://tienda:$url@$bd/tienda?sslmode=require" | kubectl apply -f - >/dev/null
unset clave url net
sed "s|image: tienda-\([a-z]*\):ci|image: $registro/tienda-\1:$VERSION|; s|imagePullPolicy: Never|imagePullPolicy: IfNotPresent|" k8s/apps.yaml | kubectl -n prod apply -f - >/dev/null
kubectl -n prod set env deploy/pedidos REDIS="$(tf cache):6379,ssl=true" >/dev/null
kubectl -n prod set env deploy --all APP_VERSION=estable >/dev/null
kubectl -n prod apply -f k8s/eks.yaml >/dev/null
# Al retirar un nodo, cada pod sigue atendiendo 10 s mas: el tiempo que tarda el cluster en dejar de enviarle clientes.
for s in buscador pedidos web asistente; do
  kubectl -n prod patch deploy/$s -p "{\"spec\":{\"template\":{\"spec\":{\"containers\":[{\"name\":\"$s\",\"lifecycle\":{\"preStop\":{\"sleep\":{\"seconds\":10}}}}]}}}}" >/dev/null
done
for s in buscador pedidos web asistente; do kubectl -n prod rollout status deploy/$s --timeout=300s; done

echo "== compra como cliente"
kubectl -n prod port-forward svc/web 18080:80 >/dev/null 2>&1 & pf=$!
trap 'kill $pf 2>/dev/null || true' EXIT
curl -s --retry 40 --retry-delay 1 --retry-connrefused http://127.0.0.1:18080/ >/dev/null   # el tunel tarda: EKS pide credenciales antes
probar_tienda http://127.0.0.1:18080/api; echo "OK compra"
kill $pf

echo "== carga: $VUS clientes, $DURACION, y a mitad de camino se retira un nodo"
kubectl -n prod create configmap k6 --from-file=carga/tienda.js --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n prod delete job k6 --ignore-not-found >/dev/null
kubectl -n prod apply -f - >/dev/null <<Y
apiVersion: batch/v1
kind: Job
metadata: {name: k6}
spec:
  backoffLimit: 0
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: k6
          image: grafana/k6:1.4.2
          args: [run, --quiet, -e, BASE=http://web, -e, VUS=$VUS, -e, DURACION=$DURACION, /k6/tienda.js]
          resources: {requests: {cpu: 300m, memory: 256Mi}}
          volumeMounts: [{name: k6, mountPath: /k6}]
      volumes: [{name: k6, configMap: {name: k6}}]
Y
kubectl -n prod wait --for=condition=ready pod -l job-name=k6 --timeout=90s >/dev/null
sleep 75; kubectl -n prod get hpa --no-headers
# el nodo que se retira no es el de k6, que mide desde afuera de la tienda
de_k6=$(kubectl -n prod get pod -l job-name=k6 -o jsonpath='{.items[0].spec.nodeName}')
nodo=$(kubectl get nodes -o name | grep -v "$de_k6" | head -1)
kubectl drain "$nodo" --ignore-daemonsets --delete-emptydir-data --timeout=120s | tail -1
kubectl -n prod wait --for=condition=complete job/k6 --timeout=300s >/dev/null || falla=1
kubectl -n prod get hpa --no-headers
kubectl -n prod logs job/k6 | grep -E "✓|✗|checks_|http_req_failed|http_reqs|p\(95\)" | head -40
[ -z "${falla:-}" ] || { echo "FALLO la carga"; exit 1; }
kubectl uncordon "$nodo" >/dev/null

echo "== version mala (IGV equivocado): debe volver atras sola"
if bash scripts/desplegar.sh prod candidata true; then echo "FALLO: publico una version que cobra mal"; exit 1; fi
[ "$(kubectl -n prod get deploy/pedidos -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="APP_VERSION")].value}')" = estable ]
echo "OK: ensayo completo"
