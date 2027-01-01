# Retail AI Platform: search, checkout and automatic accounting

[![cascada](https://github.com/LuisCR007/retail-ai-platform/actions/workflows/cascada.yml/badge.svg)](https://github.com/LuisCR007/retail-ai-platform/actions/workflows/cascada.yml)

**The problem.** In an online hardware store, customers who mistype a product find nothing and leave. Sales are copied into the accounting books by hand at month end, so errors show up weeks later. A chatbot could help, but nobody approves one that can invent a price.

**What this does.** It finds "taladro" (drill) when the customer types "talador". It books each sale, its VAT and its stock movement in one database transaction. Its sales assistant answers in plain language and never sets a price.

The business is fictitious and all data is synthetic. Code comments and detailed docs are in Spanish.

**[Try the store in your browser](https://luiscr007.github.io/tienda/?q=cordlss+drill#en)** (opens in a second, nothing to install) · [Full version on Google Cloud](https://tienda-mw5t276tlq-uc.a.run.app) (paused when the monthly budget runs out) · [Business case](https://luiscr007.github.io/en/proyectos/retail/) · [Live dashboard](https://luckyreindeer1697.grafana.net/public-dashboards/27f4e6c6f55b4508bb0138fee474a119) · [Guía en español](docs/GUIA.md)

## Architecture

```mermaid
flowchart LR
  C[Customer] --> W[web<br/>Angular + nginx]
  W -->|search| B[buscador<br/>Rust, BM25]
  W -->|quote, order, return| P[pedidos<br/>.NET 10]
  W -->|question| A[asistente<br/>FastAPI + LangGraph]
  A -->|products, recommendations| B
  A -->|price, stock, discount| P
  A -->|policies: vectors + full text| DB
  P -->|order + journal entry + stock<br/>one transaction| DB[(PostgreSQL)]
  P -.->|stock cache| R[(Redis)]
  DB -.->|change data capture| K[Debezium + Kafka]
  K -.->|not deployed| S[(Snowflake)]
```

Solid lines run in production on Google Cloud and are tested in CI on every push. Dotted lines are optional pieces you can start on your own machine, except Snowflake, which is only validated.

## Where to look first

| Question | Where |
|---|---|
| How is a double charge prevented? | Idempotency key in [`pedidos/Libro.cs`](pedidos/Libro.cs), test `Un_doble_clic_no_cobra_dos_veces` |
| How do the books always balance? | [`pedidos/Contabilidad.cs`](pedidos/Contabilidad.cs) builds each entry; `El_balance_cuadra_despues_de_vender` checks the balance in a real PostgreSQL |
| How is the AI kept from inventing prices? | [`asistente/grafo.py`](asistente/grafo.py): prices and discounts come only from `pedidos`; the LLM is optional and never writes offers |
| How is the assistant measured? | [`asistente/evaluar.py`](asistente/evaluar.py) blocks the build below a threshold; [`asistente/UMBRALES.md`](asistente/UMBRALES.md) explains each one |
| How is a bad release stopped? | [`scripts/nube.sh`](scripts/nube.sh): the candidate gets no traffic until it passes a customer test; [`scripts/desplegar.sh`](scripts/desplegar.sh) does the same with rollback in Kubernetes |
| What stops a surprise bill? | [`infra/gcp/entrega_y_gasto.tf`](infra/gcp/entrega_y_gasto.tf): one instance at most, a limit per visitor, and a function that disconnects billing at the budget |
| What could go wrong? | Threat model in [`docs/AMENAZAS.md`](docs/AMENAZAS.md), standards mapping in [`docs/NORMAS.md`](docs/NORMAS.md) |

## Measured results

| What | Result | How |
|---|---|---|
| Assistant on 24 questions never used for tuning | Correct amounts 100 %, right document found (recall@3) 100 %, routing 75 %, refusals 80 % | [`docs/GUIA.md`](docs/GUIA.md) |
| Five open models routing the same 24 questions (Ollama on a free Colab GPU) | Best: Gemma 4 12B with 21 of 24; the production router gets 18. A hint, not proof, with so few questions | [Notebook](https://colab.research.google.com/github/LuisCR007/retail-ai-platform/blob/main/asistente/modelos_abiertos.ipynb), [`docs/GUIA.md`](docs/GUIA.md) |
| 20 simultaneous customers for 30 s | 1,007 requests, 0 errors; p95 is 7 ms for search and 54 ms for checkout | [`carga/capacidad.md`](carga/capacidad.md) |
| Amazon EKS: 150 simultaneous customers for 3 minutes while a node is removed | 44,513 requests, 0 errors; p95 is 3 ms for search and 38 ms for checkout | [`infra/aws/probar.sh`](infra/aws/probar.sh) |
| Recommendations | Trained on 160,000 synthetic baskets; the script fails if it does not beat best sellers on 40,000 held-out ones | [`recomendador/entrenar.py`](recomendador/entrenar.py) |

## Delivery

Each push runs the Rust, .NET, Angular and Python tests, Playwright, Terraform validation, a critical-vulnerability scan and an SBOM per image. It then deploys to dev → test → prod on Kubernetes (kind), with a load test before prod. On `main`, the same images then go to Google Cloud.

**Production.** One Cloud Run service with four containers (only nginx receives traffic), PostgreSQL 17 on a private machine with a separate disk and daily snapshots, and passwords in Secret Manager. GitHub Actions signs in with a short-lived identity, so no cloud key is stored anywhere. Everything is Terraform in [`infra/gcp`](infra/gcp) and is sized for the free tier.

**AWS rehearsal.** [`infra/aws`](infra/aws) runs the same images on Amazon EKS with RDS PostgreSQL and ElastiCache. It was created, tested and destroyed on 27 December 2026. The first run lost 48 of 43,971 requests when a node was removed; pods now keep serving for 10 seconds while the cluster stops sending them customers, and the second run lost none.

**Without GitHub Actions.** [`ci-libre/correr.py`](ci-libre/correr.py) runs the same workflow files with [act](https://github.com/nektos/act) on Google Cloud Build. Each job gets its own machine, only committed code is uploaded, and nothing is published to a cloud. It is not free in practice: Google advertises 2,500 free minutes a month, yet it recorded 596 of mine at list price (about US$3.60) and my own budget brake shut the project down. The script now stops at 60 minutes a month.

To see a bad release stopped, run the workflow by hand with `simular_fallo_en=test` or `nube`. The candidate then charges 19 % VAT instead of 18 %: it starts and reports healthy, and only the quote test catches it.

## Browser demo

[`demo/`](demo) is the same Angular store with no server behind it. The search engine is the production Rust code compiled to WebAssembly. Orders are a JavaScript copy of the accounting rules, checked against 300 sales and returns calculated by the .NET code. The assistant there is a simple rule-based version; the LangGraph one runs only in the full version.

## Run it

```bash
cd buscador && cargo test
PRUEBAS_BD="Host=...;Database=...;Username=...;Password=..." dotnet test --project pedidos.tests   # throwaway database only
cd demo && node construir.js && node --test prueba.js   # browser demo, needs the wasm32-unknown-unknown Rust target
cd web && npm ci && npx ng build && npx playwright install chromium && npx playwright test --project=simulado
```

The assistant, the change data capture stack, n8n and BI are in [`docs/GUIA.md`](docs/GUIA.md).

## Known limits

- This is a portfolio project. It has never served real customers.
- The load test in the pipeline is a regression check with 20 customers on one CI machine. The EKS rehearsal reached 150. Neither measures maximum capacity.
- In Kubernetes, rollback restores configuration, not code, because all versions share one local image tag in CI. In Google Cloud each version has its own image, so code goes back too.
- Production has no high availability: one instance and one small database, to stay in the free tier. Budget data arrives hours late, so the spending cut-off is a safety net, not an exact limit.
- The store has no user login. The limit per visitor is by IP address.
- Snowflake is validated with `terraform validate` and never applied. Power BI files are checked by tests, not published. Debezium, Kafka and n8n run for real in the pipeline ([`integraciones/prueba.sh`](integraciones/prueba.sh): one purchase must reach Kafka and trigger the low-stock notice), but they are not part of production.
