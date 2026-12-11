-- modelo: agg_margen_producto
-- capa: gold
-- depende: gold.fct_ventas, gold.dim_producto
-- grano: una fila por producto
-- proposito: rentabilidad acumulada por producto y categoría
CREATE OR REPLACE TABLE gold.agg_margen_producto AS
SELECT p.producto_id,
       p.categoria,
       sum(f.cantidad)                                 AS unidades,
       round(sum(f.total), 2)                          AS total,
       round(sum(f.margen), 2)                         AS margen,
       round(sum(f.margen) / nullif(sum(f.total), 0), 4) AS margen_pct
FROM gold.fct_ventas f
JOIN gold.dim_producto p USING (producto_id)
GROUP BY p.producto_id, p.categoria;
