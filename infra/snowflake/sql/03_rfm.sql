USE DATABASE TIENDA;
USE SCHEMA ANALITICA;

-- RFM por cliente sintetico (codigo, sin datos personales). Misma regla que marketing/rfm.py:
-- recencia = dias desde la ultima compra, frecuencia = pedidos, monto = valor de venta neto de devoluciones.
-- Puntajes 1-5 por quintil (5 = mejor; en recencia, menos dias = mejor).
CREATE OR REPLACE VIEW RFM_CLIENTE AS
WITH base AS (
  SELECT p.cliente,
         FLOOR(DATEDIFF('second', MAX(p.creado), CURRENT_TIMESTAMP()) / 86400) AS recencia_dias,
         COUNT(*)                                                       AS frecuencia,
         SUM(p.valor_venta) - COALESCE(MAX(d.devuelto), 0)              AS monto
  FROM PEDIDO_ACTUAL p
  LEFT JOIN (SELECT p2.cliente, SUM(n.valor_venta) AS devuelto
             FROM NOTA_CREDITO_ACTUAL n JOIN PEDIDO_ACTUAL p2 ON p2.id = n.pedido_id
             GROUP BY p2.cliente) d ON d.cliente = p.cliente
  WHERE p.cliente IS NOT NULL
  GROUP BY p.cliente
), puntos AS (
  SELECT *,
         6 - NTILE(5) OVER (ORDER BY recencia_dias, cliente)  AS r,
         NTILE(5) OVER (ORDER BY frecuencia, monto, cliente)  AS f,
         NTILE(5) OVER (ORDER BY monto, cliente)            AS m
  FROM base
)
SELECT cliente, recencia_dias, frecuencia, monto, r, f, m,
       CASE WHEN r >= 4 AND f >= 4 THEN 'campeon'
            WHEN f >= 4                 THEN 'leal'
            WHEN r >= 4                 THEN 'reciente'
            WHEN r <= 2 AND f >= 3      THEN 'en_riesgo'
            WHEN r <= 2                 THEN 'dormido'
            ELSE 'regular' END AS segmento
FROM puntos;
