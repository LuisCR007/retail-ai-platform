# Tienda ferretera: buscador, pedidos y contabilidad automática

Caso de portafolio con datos 100 % sintéticos (cadena ferretera ficticia, marcas inventadas).

| Servicio | Lenguaje | Qué resuelve |
|---|---|---|
| `buscador/` | Rust (axum) | Búsqueda BM25 que tolera tildes, plurales y errores de tipeo ("talador" → "taladro"). |
| `pedidos/` | .NET 10 (C#) + PostgreSQL | Cotiza y registra pedidos; el IGV se separa del precio y cada venta genera su asiento de partida doble (PCGE 1212 / 40111 / 70121) y descuenta stock de su tienda en la misma transacción. Notas de crédito con extorno y reposición de stock. Boleta electrónica en UBL 2.1 (sin firma: la firma y el envío los hace un OSE). |
| `web/` | Angular 22 + nginx | Tienda: buscar, carrito, cotización y compra protegida contra doble clic (Idempotency-Key). |

## Reglas que el código garantiza (y la prueba que lo comprueba)
- El precio lo pone el catálogo, nunca el cliente: `El_precio_lo_pone_el_catalogo_no_el_cliente`.
- El IGV incluido se separa una sola vez sobre el total: `Separa_el_IGV_incluido_y_el_asiento_cuadra`.
- Un doble clic no cobra dos veces: `Un_doble_clic_no_cobra_dos_veces`.
- El balance de comprobación cuadra en PostgreSQL: `El_balance_cuadra_despues_de_vender` y `CHECK` en el esquema.
- No se devuelve más de lo vendido y devolver repone stock: `Devolver_repone_stock_y_el_libro_sigue_cuadrando`.
- Sin stock no se vende ni se toca nada: `Sin_stock_no_se_vende_ni_se_toca_nada`.
- La boleta UBL suma exactamente el total: `La_boleta_electronica_cuadra_con_el_pedido`.
- Errores de tipeo corregidos: `corrige_errores_de_tipeo_y_tildes`.

## Correr en local
```bash
cd buscador && cargo test                      # Rust
PRUEBAS_BD="Host=...;Database=...;Username=...;Password=..." dotnet test --project pedidos.tests   # base de prueba, nunca productiva
cd web && npm ci && npx ng build
```

## Recomendaciones de canasta

El generador crea 200 000 compras sintéticas con semilla fija. Por ejemplo, combina pintura con accesorios y tubos PVC con codos de la misma medida o cinta de teflón. El modelo cuenta pares de SKU en 160 000 compras. Conserva los que aparecen juntos al menos diez veces y tienen lift mayor que 1 (coinciden más de lo esperado por azar). Para cada SKU devuelve hasta cinco productos ordenados por confianza, la proporción de sus compras que incluye al otro producto.

En las 40 000 compras reservadas, el primer SKU es la consulta y los demás son relevantes. Hit-rate@5 mide la fracción de consultas con algún acierto y NDCG@5 premia los aciertos en los primeros puestos. El script imprime ambas métricas en JSON y termina con código 1 si alguna no supera a los más vendidos del entrenamiento.

Desde la raíz, en PowerShell:

```powershell
python recomendador/generar_canastas.py
python recomendador/entrenar.py
$env:CATALOGO = "catalogo/catalogo.json"
$env:RECOMENDACIONES = "recomendador/recomendaciones.json"
cargo run --manifest-path buscador/Cargo.toml
```

Consulta `GET http://127.0.0.1:8080/recomendaciones/FER-00001`. El buscador carga el archivo al arrancar (por defecto, `recomendaciones.json` en el directorio de ejecución). Devuelve un arreglo de productos, vacío si el SKU carece de reglas, o HTTP 404 si el SKU no existe.

## Pruebas E2E, automatización, BI y normas

- **Playwright** (`web/e2e/`): flujo de compra completo y accesibilidad básica con las APIs simuladas (`page.route`), sin backend. `cd web && npm ci && npx ng build && npx playwright install chromium && npx playwright test --project=simulado`. Contra un despliegue real (solo lectura): `BASE_URL=http://host npx playwright test --project=real`. En CI: job `web-e2e`.
- **n8n** (`automatizacion/n8n/`): alerta de stock bajo y seguimiento postventa. `docker compose -f docker-compose.n8n.yml up` (solo 127.0.0.1:5678; flujos inactivos al importar). Destinos por variable: `PEDIDOS_URL`, `STOCK_CONSULTAS` (`LIM01:FER-00001,...`), `STOCK_UMBRAL`, `REPOSICION_WEBHOOK_URL`, `RESENA_WEBHOOK_URL`. Prueba: `python automatizacion/n8n/test_flujos.py`.
- **Power BI** (`bi/`): modelo TMDL + medidas DAX. `python bi/muestra_csv.py` y abrir `bi/powerbi/Tienda.pbip` (ver `bi/README.md`).
- **Normas** (`docs/NORMAS.md`): práctica → norma → evidencia, sin certificaciones.

## Despliegue
`.github/workflows/cascada.yml`: pruebas de los 3 servicios → imágenes sin CVE críticas (Trivy) → Kubernetes (kind) dev → test → prod.
En cada ambiente se prueba como un cliente (buscar con error de tipeo, cotizar, leer el balance) y, si falla, **rollback automático verificado**.
Para verlo: *Run workflow* con `simular_fallo_en=test` (la candidata aplica un IGV de 19 %).
