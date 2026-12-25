# Costos de Snowflake (cuenta de prueba de 30 días)

Estimación de órdenes de magnitud con datos sintéticos; confirma tarifas y créditos de prueba en tu cuenta.

| Concepto | Supuesto | Créditos |
|---|---|---|
| Warehouse `TIENDA_WH` XSMALL | 1 crédito por hora activa; `auto_suspend = 60` s; 10 consultas de BI al día, cada una con el mínimo facturable de 60 s por reanudación → ~10 min/día | ~0,17 /día → ~5 /mes |
| Ingesta Snowpipe Streaming | Facturación por cómputo serverless y por conexión de cliente; con unos cientos de eventos al día es marginal | < 1 /mes |
| Almacenamiento | Unos MB sintéticos | despreciable |

**Tope duro:** el resource monitor `TIENDA_MONITOR` (variable `cuota_creditos`, 5 por defecto, máximo 20 por validación) avisa al 75 % y 90 %, suspende al 100 % tras terminar las consultas y al 110 % cancela las que sigan. Con 5 créditos el warehouse XSMALL queda **limitado a unas 5 h activas al mes**, justo lo estimado arriba: si lo usas más, se suspenderá antes de fin de mes. Sube la cuota solo con intención.

## Suspender o destruir
- Pausar cómputo ya: `ALTER WAREHOUSE TIENDA_WH SUSPEND;` (se reanuda solo al consultar; para impedirlo, `SET AUTO_RESUME = FALSE`).
- Parar la ingesta: `curl -X PUT 127.0.0.1:8083/connectors/snowflake-sink/pause` (o borrar el conector).
- Destruir todo lo creado por este código: `cd infra/snowflake && terraform destroy`. Las vistas de `sql/` y las tablas que crea el conector viven dentro de la base `TIENDA` y se van con ella.
- Antes del día 30 de la prueba, destruye: pasada la prueba la cuenta se factura o se bloquea según tu plan.
