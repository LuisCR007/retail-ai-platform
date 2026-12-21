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

## Despliegue
`.github/workflows/cascada.yml`: pruebas de los 3 servicios → imágenes sin CVE críticas (Trivy) → Kubernetes (kind) dev → test → prod.
En cada ambiente se prueba como un cliente (buscar con error de tipeo, cotizar, leer el balance) y, si falla, **rollback automático verificado**.
Para verlo: *Run workflow* con `simular_fallo_en=test` (la candidata aplica un IGV de 19 %).
