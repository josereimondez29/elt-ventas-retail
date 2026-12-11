-- modelo: devoluciones
-- capa: silver
-- depende: silver.stg_devoluciones
-- grano: una devolución válida
-- proposito: devoluciones limpias para el modelo de hechos
CREATE OR REPLACE TABLE silver.devoluciones AS
SELECT devolucion_id, venta_id, linea_id, fecha, motivo, cantidad, monto
FROM silver.stg_devoluciones
WHERE motivo_rechazo IS NULL;
