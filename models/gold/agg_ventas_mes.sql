-- modelo: agg_ventas_mes
-- capa: gold
-- depende: gold.fct_ventas
-- grano: una fila por mes y tienda
-- proposito: serie mensual lista para el dashboard y el chequeo de volumen
CREATE OR REPLACE TABLE gold.agg_ventas_mes AS
SELECT anio_mes,
       tienda_id,
       count(*)                        AS lineas,
       count(DISTINCT venta_id)        AS tickets,
       sum(cantidad)                   AS unidades,
       round(sum(total), 2)            AS total,
       round(sum(total) / count(DISTINCT venta_id), 2) AS ticket_promedio,
       round(sum(margen), 2)           AS margen
FROM gold.fct_ventas
GROUP BY anio_mes, tienda_id;
