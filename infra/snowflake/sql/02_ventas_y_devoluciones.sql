USE DATABASE TIENDA;
USE SCHEMA ANALITICA;

-- Ventas netas (sin IGV) por dia y tienda: ventas menos notas de credito.
-- Debezium entrega timestamptz en UTC; se convierte a hora de Lima para el dia comercial.
CREATE OR REPLACE VIEW VENTAS_NETAS_DIA_TIENDA AS
WITH ventas AS (
  SELECT tienda, CONVERT_TIMEZONE('America/Lima', creado)::DATE AS dia,
         valor_venta AS bruto, 0 AS devuelto
  FROM PEDIDO_ACTUAL
), devoluciones AS (
  SELECT p.tienda, CONVERT_TIMEZONE('America/Lima', n.creado)::DATE AS dia,
         0 AS bruto, n.valor_venta AS devuelto
  FROM NOTA_CREDITO_ACTUAL n JOIN PEDIDO_ACTUAL p ON p.id = n.pedido_id
)
SELECT tienda, dia,
       SUM(bruto)                AS ventas_brutas,
       SUM(devuelto)             AS devoluciones,
       SUM(bruto) - SUM(devuelto) AS ventas_netas
FROM (SELECT * FROM ventas UNION ALL SELECT * FROM devoluciones)
GROUP BY tienda, dia;

-- Porcentaje devuelto por tienda y mes (0 si no hubo ventas).
CREATE OR REPLACE VIEW DEVOLUCIONES_PCT_MES_TIENDA AS
SELECT tienda, DATE_TRUNC('month', dia) AS mes,
       SUM(ventas_brutas) AS ventas_brutas,
       SUM(devoluciones)  AS devoluciones,
       IFF(SUM(ventas_brutas) = 0, 0, ROUND(100 * SUM(devoluciones) / SUM(ventas_brutas), 2)) AS devoluciones_pct
FROM VENTAS_NETAS_DIA_TIENDA
GROUP BY tienda, DATE_TRUNC('month', dia);
