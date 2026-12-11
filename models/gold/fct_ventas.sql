-- modelo: fct_ventas
-- capa: gold
-- depende: silver.ventas, gold.dim_tienda, gold.dim_producto, gold.dim_cliente
-- grano: una línea de venta (venta_id, linea_id)
-- proposito: tabla de hechos de ventas con costo y margen; los JOIN a las
--            dimensiones garantizan integridad referencial en la capa gold
CREATE OR REPLACE TABLE gold.fct_ventas AS
SELECT v.venta_id,
       v.linea_id,
       v.fecha,
       strftime(v.fecha, '%Y-%m')      AS anio_mes,
       v.tienda_id,
       v.producto_id,
       v.cliente_id,
       v.cantidad,
       v.precio_unitario,
       v.descuento_pct,
       round(v.total, 2)               AS total,
       round(v.cantidad * p.costo, 2)  AS costo_total,
       round(v.total - v.cantidad * p.costo, 2) AS margen,
       v.canal,
       v.metodo_pago
FROM silver.ventas v
JOIN gold.dim_tienda t   USING (tienda_id)
JOIN gold.dim_producto p USING (producto_id)
JOIN gold.dim_cliente c  USING (cliente_id);
