-- modelo: ventas
-- capa: silver
-- depende: silver.stg_ventas
-- grano: una línea de venta válida
-- proposito: líneas tipadas y deduplicadas, sin las filas que van a cuarentena
CREATE OR REPLACE TABLE silver.ventas AS
SELECT venta_id, linea_id, fecha, tienda_id, producto_id, cliente_id,
       cantidad, precio_unitario, descuento_pct, total, canal, metodo_pago
FROM silver.stg_ventas
WHERE motivo_rechazo IS NULL;
