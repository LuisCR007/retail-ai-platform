#!/usr/bin/env bash
# Prueba real, sin simulaciones: una compra en el servicio de pedidos llega a Kafka por Debezium y n8n avisa que bajo el stock.
# Uso: bash integraciones/prueba.sh   (Docker en Linux; lo corre el job integraciones-reales)
set -euo pipefail
cd "$(dirname "$0")/.."
export POSTGRES_PASSWORD=$(openssl rand -hex 16) N8N_DB_PASSWORD=$(openssl rand -hex 16)
export PEDIDOS_URL=http://host.docker.internal:8081 REPOSICION_WEBHOOK_URL=http://host.docker.internal:9000/aviso STOCK_CONSULTAS=LIM01:FER-00001,LIM01:FER-00002
cdc() { docker compose -f cdc/docker-compose.cdc.yml "$@"; }
n8n() { docker compose -f docker-compose.n8n.yml "$@"; }
tmp=$(mktemp -d); avisos=$tmp/avisos.jsonl; touch "$avisos"
salir() {
  local r=$?
  [ $r = 0 ] || { cdc logs --tail 40 connect; n8n logs --tail 60 n8n; docker logs --tail 20 pedidos-real; }
  docker rm -f pedidos-real >/dev/null 2>&1 || true; cdc down -v >/dev/null 2>&1 || true; n8n down -v >/dev/null 2>&1 || true
  [ -z "${receptor:-}" ] || kill "$receptor" 2>/dev/null || true
  rm -r "$tmp"; exit $r
}
trap salir EXIT
espera() { local t=$1; shift; for _ in $(seq "$t"); do "$@" >/dev/null 2>&1 && return 0; sleep 2; done; echo "::error::no se cumplio a tiempo: $*"; return 1; }
stock() { curl -fsS "http://127.0.0.1:8081/stock?tienda=LIM01&sku=$1" | jq .disponible; }

docker build -q -t pedidos-real -f pedidos/Dockerfile . >/dev/null
cdc up -d --quiet-pull 2>&1 | tail -3
espera 30 cdc exec -T postgres pg_isready -U postgres
docker run -d --name pedidos-real --network tienda-cdc_default -p 8081:8080 -e "BD=Host=postgres;Username=postgres;Password=$POSTGRES_PASSWORD;Database=postgres" pedidos-real >/dev/null
espera 30 curl -fsS http://127.0.0.1:8081/health
espera 60 curl -fsS http://127.0.0.1:8083/connectors
curl -fsS -X POST -H 'Content-Type: application/json' --data @cdc/conectores/postgres-pedidos.json http://127.0.0.1:8083/connectors >/dev/null
espera 30 sh -c 'curl -fsS http://127.0.0.1:8083/connectors/postgres-pedidos/status | jq -e ".tasks[0].state==\"RUNNING\""'

antes=$(stock FER-00001); export STOCK_UMBRAL=$antes   # solo el producto que se compra queda por debajo
curl -fsS -X POST http://127.0.0.1:8081/pedidos -H 'Content-Type: application/json' -H 'Idempotency-Key: integracion-1' \
  -d '{"tienda":"LIM01","items":[{"sku":"FER-00001","cantidad":1}]}' > "$tmp/pedido.json"
total=$(jq -r .total "$tmp/pedido.json")

en_kafka() { cdc exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 --topic "$1" --from-beginning --timeout-ms 8000 2>/dev/null | jq -ce "$2" | head -1 | grep -q .; }
espera 6 en_kafka tienda.public.pedido "select(.after.total|tonumber==$total)"
espera 6 en_kafka tienda.public.stock "select(.after.sku==\"FER-00001\" and .after.disponible==$((antes - 1)))"
echo "ok  la compra de S/ $total y el stock nuevo llegaron a Kafka por Debezium"

python3 - "$avisos" <<'P' & receptor=$!
import http.server, sys
class R(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
        with open(sys.argv[1], "ab") as f: f.write(cuerpo + b"\n")
        self.send_response(200); self.end_headers()
    def log_message(self, *a): pass
http.server.HTTPServer(("0.0.0.0", 9000), R).serve_forever()
P
n8n up -d --quiet-pull 2>&1 | tail -3
espera 60 curl -fsS http://127.0.0.1:5678/healthz
# El mismo flujo del repositorio, cada 5 segundos en vez de cada 6 horas.
jq '.id="stockbajoprueba1" | .nodes[0].parameters.rule.interval=[{"field":"seconds","secondsInterval":5}]' automatizacion/n8n/alerta-stock-bajo.json > "$tmp/flujo.json"
n8n exec -T n8n sh -c 'cat > /tmp/flujo.json && n8n import:workflow --input=/tmp/flujo.json && n8n publish:workflow --id=stockbajoprueba1' < "$tmp/flujo.json"
n8n restart n8n
[ "$(stock FER-00002)" -ge "$STOCK_UMBRAL" ] || { echo "::error::el producto de control ya estaba bajo"; exit 1; }
espera 60 sh -c "[ \$(wc -l < '$avisos') -ge 3 ]"   # tres vueltas: da tiempo a que un aviso equivocado aparezca
jq -se 'all(.[]; .sku=="FER-00001" and .aviso=="stock bajo")' "$avisos" >/dev/null || { echo "::error::aviso equivocado"; cat "$avisos"; exit 1; }
echo "ok  n8n aviso solo del producto que bajo: $(head -1 "$avisos")"
