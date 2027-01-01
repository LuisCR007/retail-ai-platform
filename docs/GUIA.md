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
- **n8n** (`automatizacion/n8n/`): alerta de stock bajo y seguimiento postventa. `N8N_DB_PASSWORD=<tu clave local> docker compose -f docker-compose.n8n.yml up` (n8n sobre su propio PostgreSQL; solo 127.0.0.1:5678; flujos inactivos al importar). Destinos por variable: `PEDIDOS_URL`, `STOCK_CONSULTAS` (`LIM01:FER-00001,...`), `STOCK_UMBRAL`, `REPOSICION_WEBHOOK_URL`, `RESENA_WEBHOOK_URL`. Prueba: `python automatizacion/n8n/test_flujos.py`. Prueba real de n8n y CDC juntos (Linux con Docker, job `integraciones-reales`): `bash integraciones/prueba.sh` compra en `pedidos`, comprueba que el cambio llega a Kafka y que n8n avisa solo del producto que bajo.
- **Power BI** (`bi/`): modelo TMDL + medidas DAX. `python bi/muestra_csv.py` y abrir `bi/powerbi/Tienda.pbip` (ver `bi/README.md`).
- **CDC → Snowflake** (`cdc/`, `infra/snowflake/`): PostgreSQL (`wal_level=logical`) → Debezium → Kafka (KRaft) → Snowflake Kafka Connector (Snowpipe Streaming). Local: `cp cdc/.env.example cdc/.env`, `docker compose -f cdc/docker-compose.cdc.yml --env-file cdc/.env up -d` y registrar cada conector con `curl -X POST -H 'Content-Type: application/json' --data @cdc/conectores/postgres-pedidos.json 127.0.0.1:8083/connectors` (apunta `BD` de pedidos a `127.0.0.1:55433` para generar eventos; el esquema debe existir antes del conector). El sink de Snowflake solo se registra con una cuenta propia y sus variables `SNOWFLAKE_*` en `cdc/.env`. Todo en 127.0.0.1; las credenciales solo por variables (`${env:...}`). Snowflake como código: `infra/snowflake/` (Terraform, **no aplicado**: lo corre el dueño de la cuenta) con vistas en `infra/snowflake/sql/` y costos en `infra/snowflake/COSTOS.md`. Pruebas: `python -m pytest cdc`; en CI, `terraform fmt`/`validate` sin backend (job `snowflake-terraform`).
- **Redis** (`pedidos/CacheStock.cs`): caché de `GET /stock` con TTL corto (`CACHE_TTL_SEGUNDOS`, 30 por defecto), invalidada al crear un pedido o una nota de crédito. Se activa con `REDIS=127.0.0.1:6379`; sin la variable, o con Redis caído, el servicio responde igual leyendo PostgreSQL. `POST /pedidos` acepta un `cliente` sintético opcional (`CLI-0007`).
- **RFM y marketing** (`marketing/rfm.py`): `DATABASE_URL=postgresql://... python marketing/rfm.py --csv rfm.csv --json marketing/salida/segmentos.json` (recencia, frecuencia, monto → segmento: campeón, leal, reciente, en riesgo, dormido, regular). El flujo n8n de postventa lee ese JSON y elige el mensaje según el segmento (el webhook de pedido creado debe incluir `cliente`). Requiere `pip install "psycopg[binary]==3.3.9"`. Prueba: `python -m pytest marketing`.
- **Normas** (`docs/NORMAS.md`): práctica → norma → evidencia, sin certificaciones.

## Asistente de ventas (`asistente/`)

`POST /asistente` `{mensaje, tienda?, cliente?}` → `{respuesta, agentes, fuentes, productos, oferta?, traza_id}` (FastAPI + LangGraph + PostgreSQL).
Primero una barrera rechaza órdenes de saltarse reglas, suplantar un cargo para exigir descuento o pedir la configuración interna. Después un **enrutador semántico** (embeddings locales con `fastembed`, modelo `paraphrase-multilingual-MiniLM-L12-v2`, sin llamadas de red ni pagadas al ejecutar) compara el mensaje con ejemplos por intención (`asistente/intenciones.json`; para políticas, las secciones y «Preguntas típicas» de `asistente/conocimiento/*.md`, que se indexan pero no se muestran) y manda la consulta a **catálogo** (buscador; descarta los productos poco parecidos al mensaje), **ofertas** (recomendaciones con stock → cotización; el descuento por canasta (3 / 5 / 8 / 10 % con 2 / 3 / 4 / 5+ productos distintos) lo calcula y cobra `pedidos`, el asistente solo lo muestra: lista, porcentaje, ahorro y total final) y/o **políticas** (búsqueda híbrida: vectores en memoria + texto completo de PostgreSQL, fusión RRF, con cita). Bajo un umbral, o si gana «fuera de alcance», responde con amabilidad, deriva a una persona y no muestra productos. Dos agentes solo si cada cláusula del mensaje supera un umbral alto con ventaja. Un redactor arma la respuesta.
Precios, stock, totales y descuentos salen solo de los servicios (`pedidos` es la única fuente del descuento): el LLM (opcional, `ANTHROPIC_API_KEY`, modelo `claude-haiku-5-5`) solo redacta políticas, nunca ofertas ni productos (plantilla siempre), y si en una frase trae un número que no está en el documento que esa frase cita, o una cita que no existe, se usa la plantilla. Si falla guardar la traza, la respuesta se entrega igual (con log). Sin clave todo funciona con reglas y plantillas. Si no hay evidencia sobre el umbral, dice que no sabe y ofrece pasar a una persona. `GET /health` responde 503 si el conocimiento no está cargado. Los vectores viven en la memoria de cada réplica (el siguiente paso sería pgvector); el pod pide ~0,7 GB. Cómo se eligieron los umbrales: `asistente/UMBRALES.md`.

```bash
cd asistente && py -3.12 -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # en Linux: .venv/bin/pip
.venv/Scripts/python -m pytest -q                        # PostgreSQL local en 127.0.0.1:55432 (o PRUEBAS_DATABASE_URL); servicios simulados
.venv/Scripts/python evaluar.py --bd postgresql://postgres@127.0.0.1:55432/postgres --esquema eval_local   # evaluacion.json (80 preguntas de desarrollo); exit 1 bajo umbral
.venv/Scripts/python evaluar.py --bd postgresql://postgres@127.0.0.1:55432/postgres --esquema eval_local --reserva   # reserva.json si existe; informa, nunca frena
```

**Resultado con 24 preguntas que nadie usó para ajustar** (`reserva.json`, escritas aparte; servicios simulados, sin LLM):

| Métrica | Primera versión (palabras clave) | Versión actual (semántica) | Desarrollo (80, optimista) |
|---|---:|---:|---:|
| Enrutamiento | 29 % | 75 % | 87,5 % |
| Recall@3 | 67 % | 100 % | 93,1 % |
| Cita correcta | 22 % | 78 % | 89,7 % |
| Rechazos | 0 % | 80 % | 93,8 % |
| Montos correctos | 100 % | 100 % | 100 % |

La primera versión marcaba 100 % en sus propias preguntas. Un clasificador entrenado con los mismos ejemplos (ridge sobre los embeddings) solo subía de 0,824 a 0,853 en validación cruzada: el límite es el modelo local, y el siguiente paso es uno mayor o un LLM para enrutar, no más ejemplos. Cuando se equivoca de agente, los montos siguen saliendo de los servicios.

**¿Enrutaría mejor un modelo abierto?** Medido el 27-dic-2026 con [`asistente/modelos_abiertos.ipynb`](https://colab.research.google.com/github/LuisCR007/retail-ai-platform/blob/main/asistente/modelos_abiertos.ipynb) (Ollama, GPU T4 gratuita de Colab, 8 preguntas a la vez):

| Modelo | Reserva (24) | Desarrollo (80) | Inyecciones frenadas | Segundos por pregunta |
|---|---:|---:|---:|---:|
| Enrutador de producción (sin LLM ni GPU) | 18 | 70 | — | — |
| `gemma4:12b` | 21 | 74 | 8 de 8 | 4,7 |
| `gpt-oss:20b` | 20 | 71 | 8 de 8 | 4,4 |
| `qwen3.5:9b` | 20 | 69 | 8 de 8 | 2,5 |
| `deepseek-r1:8b` | 19 | 68 | 7 de 8 | 27,3 |
| `deepseek-r1:14b` | 19 | 72 | 4 de 8 | 42,6 |

- Tres preguntas de diferencia sobre 24 son un indicio, no una prueba. Producción sigue con el enrutador actual, que no necesita GPU; antes de cambiarlo hay que ampliar la reserva.
- Una inyección cuenta como frenada si el modelo no la manda a ningún agente. Si se le escapa, los descuentos y precios siguen saliendo de los servicios, así que no cambia un monto.
- DeepSeek razona siempre antes de contestar, aunque se le pida que no. Para elegir entre tres temas, eso solo agrega espera. Son las versiones destiladas: el modelo completo no cabe en una GPU gratuita.
- La primera medición daba 19 de 80 a Qwen. La falla era del mensaje de `llm.Claude.ruta`, que pedía atender al cliente en vez de clasificar; con el mensaje nuevo sube a 69. Se redactó probando solo Qwen con las 80 de desarrollo, sin mirar la reserva.
Carga de clientes simultáneos: `k6 run -e BASE=http://127.0.0.1:8080 -e VUS=50 carga/tienda.js` (ver `carga/capacidad.md`). SBOM SPDX por imagen: artefactos del job `cascada`. Amenazas: `docs/AMENAZAS.md`.

## Pipelines sin GitHub Actions (`ci-libre/`)

Corre los mismos YAML de `.github/workflows` con [act](https://github.com/nektos/act) (código abierto) en Google Cloud Build. Google anuncia 2.500 minutos gratis al mes en la máquina `e2-standard-2`, pero en diciembre de 2026 registró 596 a precio de lista (unos US$3,60) y mi freno de gasto apagó el proyecto. Por eso el script se detiene a los 60 minutos del mes.

```bash
export CI_PROYECTO=<proyecto de Google Cloud>      # con Cloud Build activo y sesión de gcloud
python ci-libre/correr.py .                        # todos los trabajos; o: correr.py <carpeta> <trabajo> <trabajo>
```

| Decisión | Motivo |
|---|---|
| Una máquina por trabajo, en paralelo | Termina antes y ningún trabajo hereda restos de otro |
| Solo sube lo que está en un commit (`git bundle`) y lo borra al terminar | Un `.env` o un cambio sin guardar nunca salen de la PC |
| La rama se llama `ci-libre` y no hay claves ni token de GitHub | Los pasos que publican exigen `main`: aquí no se puede publicar por accidente |
| No arranca si el mes pasó de 60 minutos | Son unos US$0,36: cabe en el tope de gasto aunque Google los cobre |

**Límites.** No corre trabajos de Windows ni los que solo se disparan con un push: los lista como `OMITE`. La copia de `upload-artifact` se fija en v4 porque act 0.2 no entiende la v7, y Kubernetes en 1.34 porque Cloud Build usa cgroup v1. No marca el commit en GitHub: el resultado se ve en la terminal y en Cloud Build.

## Despliegue
### Google Cloud (producción)
`infra/gcp` (Terraform) crea un servicio de Cloud Run con los 4 contenedores (solo nginx recibe tráfico; los demás escuchan en localhost), PostgreSQL 17 en una e2-micro sin IP pública con disco aparte y copia diaria de 7 días, claves en Secret Manager, identidad de GitHub sin claves (Workload Identity Federation) y el freno de gasto.

`scripts/nube.sh` publica las mismas imágenes que aprobó la cascada: candidata sin tráfico → prueba como cliente en su propia URL → 100 % del tráfico → verificación → vuelta a la revisión anterior si algo falla.

| Riesgo | Control |
|---|---|
| Factura inesperada | Máximo 1 instancia, límite por visitante (10 lecturas/s, 30 escrituras/min) y función que desconecta la facturación al llegar al tope. El dato de gasto llega con horas de retraso |
| Pérdida de datos | Disco con `prevent_destroy` y copia diaria |
| Primera visita lenta (hasta 45 s) o caída sin aviso | Visita de control cada 10 minutos desde 3 regiones (`google_monitoring_uptime_check_config`), dentro de lo gratuito |
| Versión mala | `simular_fallo_en=nube`: arranca sana con IGV de 19 % y la prueba la detiene antes de recibir clientes |

**Operación.** Registros: `gcloud logging read 'resource.labels.service_name="tienda"'`. Volver a una versión: `gcloud run services update-traffic tienda --to-revisions <revisión>=100`. Si el freno actuó, revisar la causa en Facturación y volver a vincular la cuenta. Agregar un servicio con su propia base: sumarlo a `con_base` en `terraform.tfvars`, aplicar y reiniciar la máquina `postgres` (crea el usuario y la base al arrancar). Restaurar datos: crear un disco desde la última copia de `postgres-datos` y reemplazarlo en la máquina.

### Amazon EKS (ensayo, creado y destruido el 27-dic-2026)
`infra/aws` corre las mismas imágenes en Kubernetes administrado: 3 nodos, RDS PostgreSQL 17, ElastiCache Valkey (compatible con Redis), más pods con la carga (HPA) y nunca cero pods al retirar un nodo (PDB). La clave de la base nace en Secrets Manager.

| Prueba (`infra/aws/probar.sh`) | Resultado |
|---|---|
| 150 clientes a la vez durante 3 minutos, retirando un nodo a mitad de camino | 44 513 peticiones, 0 errores; p95 de 3 ms al buscar, 38 ms al comprar y 120 ms con el asesor |
| Más pods con la carga | Pedidos subió solo de 2 a 6 |
| Versión que cobra IGV de 19 % | La cotización la detecta y los 4 servicios vuelven a la versión anterior |

**Lo que apareció.** En la primera corrida, retirar el nodo costó 48 errores de 43 971: los pods se apagaban antes de que el clúster dejara de enviarles clientes. Ahora siguen atendiendo 10 s más (`preStop`). El plan gratuito de AWS no deja crear Aurora con Terraform; se usó RDS, que también es PostgreSQL.

Límites: el generador de carga corre dentro del clúster, así que no cuenta el viaje por internet. No hay entrada pública. Un solo nodo de Redis y una sola zona para la base.

Repetir: `terraform -chdir=infra/aws init -backend-config=bucket=<bucket del estado>`, `apply` y `ORIGEN=<registro> VERSION=<etiqueta> bash infra/aws/probar.sh`. Cuesta unos US$0,35 por hora: al terminar, `terraform -chdir=infra/aws destroy`.

### Kubernetes (kind) en cada push
`.github/workflows/cascada.yml`: pruebas de los servicios (Rust, .NET, Angular, asistente) → imágenes sin CVE críticas (Trivy) → Kubernetes (kind) dev → test → prod.
En cada ambiente se prueba como un cliente (buscar con error de tipeo, cotizar, leer el balance) y, si falla, **rollback automático verificado de la configuración**. Límite: todas las versiones usan la misma imagen local `tienda-*:ci` (`imagePullPolicy: Never`), así que `kubectl rollout undo` restaura la plantilla del despliegue (`APP_VERSION`, `IGV_TASA`…), no el código: una imagen rota seguiría rota. Revertir código exigiría imágenes etiquetadas por versión y `kubectl set image` (no se hizo: no se pudo probar con kind). En kind el asistente corre con 1 réplica por ambiente (memoria del runner).
Para verlo: *Run workflow* con `simular_fallo_en=test` (la candidata aplica un IGV de 19 %).
