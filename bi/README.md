# Power BI como código (PBIP)

`powerbi/Tienda.pbip` = modelo semántico en TMDL (`Tienda.SemanticModel/`) + informe PBIR (`Tienda.Report/`).

**Modelo** (estrella sobre las tablas de PostgreSQL): `tienda` (dimensión); `pedido`, `linea_pedido`, `nota_credito` y `stock` (hechos). Relaciones: `pedido→tienda`, `stock→tienda`, `linea_pedido→pedido`, `nota_credito→pedido`.

**Medidas DAX**: Ventas brutas, Devoluciones, Ventas netas, IGV neto, Margen, Ticket promedio, Devoluciones %, Rotacion de stock, Ventas por tienda %.

Supuestos: el esquema no guarda costo, así que `Margen` usa la medida `Costo supuesto %` (70 %, editable). `Rotacion de stock` = unidades vendidas ÷ stock disponible actual.

## Abrirlo sin base de datos (Power BI Desktop, gratis)
1. `python bi/muestra_csv.py` crea `bi/muestra/*.csv` (datos sintéticos, semilla fija).
2. Power BI Desktop → Opciones → Vista previa → activar «Almacenar el modelo semántico mediante el formato TMDL» (según la versión).
3. Archivo → Abrir → `bi/powerbi/Tienda.pbip`.
4. Transformar datos → Administrar parámetros → `RutaCsv` = ruta absoluta de `bi/muestra` → Actualizar.

Con PostgreSQL: parámetro `Origen` = `postgres`, y ajustar `Servidor` y `Base`; las credenciales las pide Power BI (no se guardan en el repo).

## Validez
Los archivos TMDL/PBIR se escribieron a mano y **no se abrieron en Power BI Desktop** en este entorno. Si Desktop rechaza algún archivo, el contrato que importa son las medidas DAX y el modelo descritos arriba (`tables/*.tmdl`, `relationships.tmdl`). La página del informe está vacía: se arman los visuales con las medidas.
