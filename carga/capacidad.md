# Capacidad: qué se midió y qué es extrapolación

## Medido: la tienda completa en CI (2026-12-25)

k6 contra el ambiente `test` (web, buscador, pedidos, asistente y PostgreSQL en kind, dentro de un runner de GitHub), 20 clientes simultáneos durante 30 s, sin LLM. Corrida 51726352568 de `cascada`.

| Operación | p95 | Umbral |
|---|---:|---:|
| Buscar | 7 ms | 500 ms |
| Recomendaciones | 5 ms | 500 ms |
| Stock | 36 ms | 500 ms |
| Cotizar | 12 ms | 500 ms |
| Comprar | 54 ms | 500 ms |
| Asistente | 132 ms | 3 000 ms |

En total, 1 007 peticiones (33 por segundo) y 0 errores. Es una prueba de regresión: no busca el máximo que aguanta la tienda, y kind en un solo servidor no representa producción.

`carga/tienda.js` (k6) simula clientes simultáneos: 65 % buscar, 15 % recomendaciones/stock, 10 % cotizar, 5 % comprar (con `Idempotency-Key`; un 409 por falta de stock cuenta aparte y no como error), 5 % consultas al asistente. Variables: `BASE`, `VUS` (por defecto 20), `DURACION` (30 s), `P95_MS` (500), `P95_ASISTENTE_MS` (3000). Umbrales (por tag `tipo`): p95 < 500 ms en buscador/pedidos, p95 < 3 s en el asistente, errores HTTP < 1 %, checks > 99 %. En CI corre contra el ambiente `test` (kind) antes de `prod`.

## Medido: el asistente aislado (PC de desarrollo, 2026-12-24)

| Qué | Cómo | Resultado |
|---|---|---|
| Latencia del grafo del asistente | 180 consultas del set de evaluación, una tras otra, en un solo proceso, PostgreSQL 17 local, buscador y pedidos **simulados** en memoria, sin LLM | p50 199 ms, p95 703 ms, máx 1010 ms (160 consultas, con el enrutador y la búsqueda semánticos). Antes de ellos: p50 47 ms, p95 253 ms |
| Un mensaje a vectores (MiniLM multilingüe ONNX, CPU) | 20 mensajes, uno por uno | ~50-65 ms cada uno; el grafo hace 1-4 (mensaje y cláusulas) |
| Memoria del proceso del asistente | Working set de Windows tras cargar el modelo y el índice (lotes de 8; con el lote por defecto de 256 pasaba de 1 GB) | ~680 MB; de ahí `requests 768Mi / limits 1Gi` en `k8s/apps.yaml` (no se midió RSS en Linux) |

Límites de esa medición: es un solo hilo, el PC tenía poca RAM libre, cada consulta abre conexiones nuevas a PostgreSQL (hay 2 por consulta; en esta máquina una conexión llegó a tardar segundos cuando había carga, así que estas latencias tienen ruido) y los servicios simulados no tienen la latencia de red ni el costo real del buscador de Rust ni de pedidos. **No es una medición de capacidad del sistema.**

## No medido

- El máximo de clientes que aguanta la tienda: solo se probó con 20.
- Latencia con el LLM activo: depende del proveedor y no se probó (las pruebas nunca hacen llamadas pagadas).

## Extrapolado (hipótesis, no resultado)

Con 2 réplicas del asistente y suponiendo que cada una atiende de forma concurrente lo mismo que un hilo medido (~5 consultas/s, 1 / 0.2 s), el asistente sostendría del orden de 10 consultas/s antes de saturar CPU. Es una cuenta de servilleta: ignora que FastAPI atiende en un pool de hilos, que la conexión nueva por consulta cuesta más con carga y que los servicios reales tienen su propia latencia. Para dimensionar de verdad: correr `carga/tienda.js` con `VUS` creciente (10, 20, 50, 100) y tomar el mayor `VUS` cuyo p95 siga bajo el umbral. Mejoras previsibles si hiciera falta: un pool de conexiones (hoy no hay `psycopg_pool`), caché de las consultas de políticas y más réplicas.
