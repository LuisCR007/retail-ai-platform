// Carga de clientes simultaneos sobre la tienda (nginx: /api/buscar, /api/recomendaciones, /api/stock, /api/cotizaciones, /api/pedidos).
// Mezcla: 70 % buscar, 15 % recomendaciones/stock, 10 % cotizar, 5 % comprar (con Idempotency-Key).
// Uso: k6 run -e BASE=http://127.0.0.1:8080 -e VUS=50 -e DURACION=1m carga/tienda.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter } from 'k6/metrics';

const BASE = __ENV.BASE || 'http://127.0.0.1:8080';
const SKUS = 272; // tamano del catalogo sintetico (catalogo/catalogo.json)
const TERMINOS = ['taladro percutor', 'martillo', 'pintura latex', 'lijadora orbital', 'cinta teflon', 'rotomartillo', 'wincha', 'foco led',
  'sierra circular', 'amoladora angular', 'cable electrico', 'llave francesa', 'tubo pvc', 'brocha', 'talador percutor' /* error de tipeo */];
const sinStock = new Counter('compras_sin_stock');

export const options = {
  scenarios: { clientes: { executor: 'constant-vus', vus: Number(__ENV.VUS || 20), duration: __ENV.DURACION || '30s' } },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: [`p(95)<${__ENV.P95_MS || 500}`],
    checks: ['rate>0.99'],
  },
};

const sku = () => `FER-${String(1 + Math.floor(Math.random() * SKUS)).padStart(5, '0')}`;
const JSON_H = { 'Content-Type': 'application/json' };

export default function () {
  const dado = Math.random();
  if (dado < 0.70) {
    const q = TERMINOS[Math.floor(Math.random() * TERMINOS.length)];
    const r = http.get(`${BASE}/api/buscar?q=${encodeURIComponent(q)}&n=8`, { tags: { tipo: 'buscar' } });
    check(r, { 'buscar 200 con resultados': (x) => x.status === 200 && x.json('resultados').length > 0 });
  } else if (dado < 0.775) {
    const r = http.get(`${BASE}/api/recomendaciones/${sku()}`, { tags: { tipo: 'recomendaciones' } });
    check(r, { 'recomendaciones 200': (x) => x.status === 200 });
  } else if (dado < 0.85) {
    const r = http.get(`${BASE}/api/stock?tienda=LIM01&sku=${sku()}`, { tags: { tipo: 'stock' } });
    check(r, { 'stock 200': (x) => x.status === 200 });
  } else if (dado < 0.95) {
    const r = http.post(`${BASE}/api/cotizaciones`, JSON.stringify({ items: [{ sku: sku(), cantidad: 1 + Math.floor(Math.random() * 3) }] }),
      { headers: JSON_H, tags: { tipo: 'cotizar' } });
    check(r, { 'cotizar 200': (x) => x.status === 200 });
  } else {
    // Compra: 409 (sin stock) es una respuesta valida del negocio, no un error del sistema; se cuenta aparte.
    const r = http.post(`${BASE}/api/pedidos`, JSON.stringify({ items: [{ sku: sku(), cantidad: 1 }] }), {
      headers: { ...JSON_H, 'Idempotency-Key': `k6-${__VU}-${__ITER}-${Date.now()}` },
      tags: { tipo: 'comprar' }, responseCallback: http.expectedStatuses(201, 409),
    });
    if (r.status === 409) sinStock.add(1);
    check(r, { 'comprar 201 o 409': (x) => x.status === 201 || x.status === 409 });
  }
  sleep(0.2 + Math.random() * 0.8); // tiempo de lectura del cliente
}
