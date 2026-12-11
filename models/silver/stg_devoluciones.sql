-- modelo: stg_devoluciones
-- capa: silver
-- depende: bronze.devoluciones
-- grano: una devolución (devolucion_id)
-- proposito: tipar devoluciones, deduplicar por id y marcar rechazos
CREATE OR REPLACE TABLE silver.stg_devoluciones AS
WITH tipado AS (
    SELECT trim(devolucion_id)             AS devolucion_id,
           trim(venta_id)                   AS venta_id,
           TRY_CAST(linea_id AS INTEGER)    AS linea_id,
           TRY_CAST(fecha AS DATE)          AS fecha,
           trim(motivo)                     AS motivo,
           TRY_CAST(cantidad AS INTEGER)    AS cantidad,
           TRY_CAST(monto AS DOUBLE)        AS monto,
           _archivo, _cargado_en, _fila
    FROM bronze.devoluciones
),
dedup AS (
    SELECT *,
           row_number() OVER (PARTITION BY devolucion_id
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM tipado
    WHERE trim(coalesce(devolucion_id, '')) <> ''
)
SELECT devolucion_id, venta_id, linea_id, fecha, motivo, cantidad, monto,
       _archivo, _cargado_en,
       CASE
           WHEN fecha IS NULL THEN 'fecha_invalida'
           WHEN fecha > current_date THEN 'fecha_futura'
           WHEN monto IS NULL OR monto < 0 THEN 'monto_negativo'
           WHEN trim(coalesce(venta_id, '')) = '' THEN 'clave_incompleta'
           ELSE NULL
       END AS motivo_rechazo
FROM dedup
WHERE _rn = 1;
