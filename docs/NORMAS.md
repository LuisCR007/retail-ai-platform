# Prácticas, normas y evidencia en el repositorio

Mapa práctico: qué práctica del proyecto se parece a qué norma y dónde se ve. **No es una certificación ni una afirmación de cumplimiento**: son buenas prácticas inspiradas en cada marco, sobre datos 100 % sintéticos.

| Norma / marco | Práctica | Evidencia en el repo |
|---|---|---|
| ITIL 4: gestión de cambios | Cada cambio pasa por dev → test → prod, con rollback automático verificado si falla | `.github/workflows/cascada.yml` (job `cascada`), `scripts/desplegar.sh` (`kubectl rollout undo` y prueba de la versión previa) |
| ITIL 4: gestión de incidentes | Fallo simulable a voluntad para ensayar la respuesta (IGV equivocado en un ambiente) | `cascada.yml` (input `simular_fallo_en`), paso «Diagnóstico si algo falló» |
| ITIL 4: gestión de niveles de servicio | Comprobaciones de salud y prueba como cliente en cada ambiente; límites de recursos; alerta de stock bajo | `k8s/apps.yaml` (`readinessProbe`, `resources`), `scripts/desplegar.sh`, `automatizacion/n8n/alerta-stock-bajo.json` |
| ISO 9001: proceso de pedido | Precio fijado por el catálogo, IGV separado una vez, doble clic sin doble cobro, sin stock no se vende | `pedidos/Contabilidad.cs`, `pedidos/Libro.cs`, `pedidos.tests/PruebasPedidos.cs` (job `pedidos-dotnet`) |
| ISO 9001: devoluciones | Notas de crédito con extorno contable y reposición de stock; no se devuelve más de lo vendido | `pedidos/Program.cs` (`/pedidos/{id}/notas-credito`), `pedidos.tests/PruebasPedidos.cs` |
| ISO 9001: seguimiento al cliente | Solicitud de reseña tras la venta (flujo exportable, inactivo por defecto) | `automatizacion/n8n/seguimiento-postventa.json` |
| ISO/IEC 25010: adecuación funcional y fiabilidad | Pruebas del buscador, de las reglas contables y de la API contra PostgreSQL real | jobs `buscador-rust` y `pedidos-dotnet`; `buscador/tests/`, `pedidos.tests/` |
| ISO/IEC 25010: usabilidad y accesibilidad | Prueba E2E de flujo de compra y de roles/etiquetas | `web/e2e/compra.spec.ts`, job `web-e2e` |
| ISO/IEC 25010: eficiencia de desempeño | El buscador mide su tiempo de respuesta en cada ambiente; límites de memoria por servicio | `scripts/desplegar.sh`, `k8s/apps.yaml` (no hay prueba de carga) |
| ISO/IEC 27001: control de secretos | La conexión a la base viene de un `Secret`; `.env` fuera del repo; los flujos n8n solo leen variables de entorno | `k8s/apps.yaml`, `.gitignore`, `.env.example`, `automatizacion/n8n/test_flujos.py` |
| ISO/IEC 27001: vulnerabilidades y cadena de suministro | Imágenes de los tres servicios (buscador, pedidos, web) sin CVE críticas con parche (Trivy, `ignore-unfixed`; n8n y CDC no se analizan), `cargo audit`, `npm audit`, paquetes NuGet vulnerables, acciones fijadas por SHA | `cascada.yml` (pasos Trivy, RustSec, `npm audit`, `dotnet list package --vulnerable`) |
| ISO/IEC 27001: exposición mínima | n8n escucha solo en 127.0.0.1 | `docker-compose.n8n.yml` |
| PMBOK 7: entregables | Entregables versionados y verificables: servicios, pruebas, pipeline, automatización, modelo BI y esta tabla | `README.md`, `RESUMEN_AGENTE.md`, `bi/powerbi/`, `automatizacion/n8n/` |
| SUNAT: comprobante electrónico | Boleta en UBL 2.1 que suma exactamente el total del pedido (sin firma: la firma y el envío corresponden a un OSE) | `pedidos/Comprobante.cs`, prueba `La_boleta_electronica_cuadra_con_el_pedido` |
| DAMA-DMBOK: linaje y calidad de datos | Linaje CDC de punta a punta: tabla de PostgreSQL → tópico Debezium → tabla `RAW` → vista `ANALITICA`; el evento conserva operación y marca de tiempo; las vistas toman el último estado por clave | `cdc/conectores/*.json`, `infra/snowflake/sql/`, `cdc/test_conectores.py` |
| ISO/IEC 27001: credenciales fuera del código | Los conectores citan `${env:VARIABLE}`; Terraform no lleva credenciales (el provider las lee del entorno); estado y `.tfvars` ignorados; todo en 127.0.0.1 | `cdc/test_conectores.py` (falla si hay un secreto en los JSON), `infra/snowflake/.gitignore`, `cdc/docker-compose.cdc.yml` |
| ISO/IEC 27001: mínimo privilegio | Rol de ingesta solo escribe en `RAW`; rol de BI solo lee vistas de `ANALITICA` | `infra/snowflake/main.tf` |
| FinOps: control de gasto | Warehouse XSMALL con `auto_suspend` de 60 s y resource monitor con cuota baja y suspensión; costos y forma de destruir documentados | `infra/snowflake/main.tf`, `infra/snowflake/COSTOS.md` |
| ISO/IEC 25010: eficiencia y tolerancia a fallos | Caché Redis opcional con TTL corto e invalidación; si Redis cae, el servicio sigue leyendo PostgreSQL | `pedidos/CacheStock.cs`, clase `CacheDeStock` en `pedidos.tests/PruebasPedidos.cs` |
| ISO 9001: segmentación de clientes | RFM reproducible (misma regla en Python y en SQL) que decide el mensaje postventa | `marketing/rfm.py`, `marketing/test_rfm.py`, `automatizacion/n8n/seguimiento-postventa.json` |
