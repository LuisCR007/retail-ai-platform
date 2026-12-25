-- Estado actual de cada tabla a partir de los eventos CDC de RAW (envoltorio Debezium: op, ts_ms, after).
-- Se queda con el ultimo evento por clave y descarta las filas borradas (op = 'd'). La clave sale de after o, en un borrado
-- (after nulo), de before. El orden es el offset de Kafka: todos los eventos de una clave van a la misma particion y ts_ms puede empatar.
USE ROLE ACCOUNTADMIN;  -- o un rol con CREATE VIEW en ANALITICA
USE DATABASE TIENDA;
USE SCHEMA ANALITICA;

CREATE OR REPLACE VIEW PEDIDO_ACTUAL AS
SELECT r.RECORD_CONTENT:after:id::NUMBER                 AS id,
       r.RECORD_CONTENT:after:tienda::STRING             AS tienda,
       r.RECORD_CONTENT:after:cliente::STRING            AS cliente,
       r.RECORD_CONTENT:after:creado::TIMESTAMP_TZ       AS creado,
       r.RECORD_CONTENT:after:valor_venta::NUMBER(12,2)  AS valor_venta,
       r.RECORD_CONTENT:after:igv::NUMBER(12,2)          AS igv,
       r.RECORD_CONTENT:after:total::NUMBER(12,2)        AS total
FROM RAW.PEDIDO r
QUALIFY ROW_NUMBER() OVER (PARTITION BY COALESCE(r.RECORD_CONTENT:after:id, r.RECORD_CONTENT:before:id)
                           ORDER BY r.RECORD_METADATA:offset::NUMBER DESC) = 1
   AND r.RECORD_CONTENT:op::STRING <> 'd';

CREATE OR REPLACE VIEW NOTA_CREDITO_ACTUAL AS
SELECT r.RECORD_CONTENT:after:id::NUMBER                 AS id,
       r.RECORD_CONTENT:after:pedido_id::NUMBER          AS pedido_id,
       r.RECORD_CONTENT:after:creado::TIMESTAMP_TZ       AS creado,
       r.RECORD_CONTENT:after:valor_venta::NUMBER(12,2)  AS valor_venta,
       r.RECORD_CONTENT:after:igv::NUMBER(12,2)          AS igv,
       r.RECORD_CONTENT:after:total::NUMBER(12,2)        AS total
FROM RAW.NOTA_CREDITO r
QUALIFY ROW_NUMBER() OVER (PARTITION BY COALESCE(r.RECORD_CONTENT:after:id, r.RECORD_CONTENT:before:id)
                           ORDER BY r.RECORD_METADATA:offset::NUMBER DESC) = 1
   AND r.RECORD_CONTENT:op::STRING <> 'd';

CREATE OR REPLACE VIEW LINEA_PEDIDO_ACTUAL AS
SELECT r.RECORD_CONTENT:after:pedido_id::NUMBER          AS pedido_id,
       r.RECORD_CONTENT:after:linea::NUMBER              AS linea,
       r.RECORD_CONTENT:after:sku::STRING                AS sku,
       r.RECORD_CONTENT:after:cantidad::NUMBER           AS cantidad,
       r.RECORD_CONTENT:after:importe::NUMBER(12,2)      AS importe
FROM RAW.LINEA_PEDIDO r
QUALIFY ROW_NUMBER() OVER (PARTITION BY COALESCE(r.RECORD_CONTENT:after:pedido_id, r.RECORD_CONTENT:before:pedido_id), COALESCE(r.RECORD_CONTENT:after:linea, r.RECORD_CONTENT:before:linea)
                           ORDER BY r.RECORD_METADATA:offset::NUMBER DESC) = 1
   AND r.RECORD_CONTENT:op::STRING <> 'd';

CREATE OR REPLACE VIEW STOCK_ACTUAL AS
SELECT r.RECORD_CONTENT:after:tienda::STRING             AS tienda,
       r.RECORD_CONTENT:after:sku::STRING                AS sku,
       r.RECORD_CONTENT:after:disponible::NUMBER         AS disponible
FROM RAW.STOCK r
QUALIFY ROW_NUMBER() OVER (PARTITION BY COALESCE(r.RECORD_CONTENT:after:tienda, r.RECORD_CONTENT:before:tienda), COALESCE(r.RECORD_CONTENT:after:sku, r.RECORD_CONTENT:before:sku)
                           ORDER BY r.RECORD_METADATA:offset::NUMBER DESC) = 1
   AND r.RECORD_CONTENT:op::STRING <> 'd';
