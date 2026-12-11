-- modelo: fct_devoluciones
-- capa: gold
-- depende: silver.devoluciones, gold.fct_ventas
-- grano: una devolución (devolucion_id)
-- proposito: devoluciones enriquecidas con tienda y producto de la venta origen;
--            el JOIN descarta devoluciones sin línea de venta (se ven en calidad)
CREATE OR REPLACE TABLE gold.fct_devoluciones AS
SELECT d.devolucion_id,
       d.venta_id,
       d.linea_id,
       d.fecha,
       f.tienda_id,
       f.producto_id,
       d.motivo,
       d.cantidad,
       round(d.monto, 2) AS monto
FROM silver.devoluciones d
JOIN gold.fct_ventas f USING (venta_id, linea_id);
