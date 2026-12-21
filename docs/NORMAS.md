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
| ISO/IEC 27001: vulnerabilidades y cadena de suministro | Imágenes sin CVE críticas, `cargo audit`, `npm audit`, paquetes NuGet vulnerables, acciones fijadas por SHA | `cascada.yml` (pasos Trivy, RustSec, `npm audit`, `dotnet list package --vulnerable`) |
| ISO/IEC 27001: exposición mínima | n8n escucha solo en 127.0.0.1 | `docker-compose.n8n.yml` |
| PMBOK 7: entregables | Entregables versionados y verificables: servicios, pruebas, pipeline, automatización, modelo BI y esta tabla | `README.md`, `RESUMEN_AGENTE.md`, `bi/powerbi/`, `automatizacion/n8n/` |
| SUNAT: comprobante electrónico | Boleta en UBL 2.1 que suma exactamente el total del pedido (sin firma: la firma y el envío corresponden a un OSE) | `pedidos/Comprobante.cs`, prueba `La_boleta_electronica_cuadra_con_el_pedido` |
