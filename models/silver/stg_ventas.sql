-- modelo: stg_ventas
-- capa: silver
-- depende: bronze.ventas
-- grano: una línea de venta (venta_id, linea_id)
-- proposito: tipar las líneas crudas, quedarse con la última versión de cada
--            línea y marcar el motivo de rechazo (no descarta nada aquí)
CREATE OR REPLACE TABLE silver.stg_ventas AS
WITH tipado AS (
    SELECT trim(venta_id)                       AS venta_id,
           TRY_CAST(linea_id AS INTEGER)        AS linea_id,
           TRY_CAST(fecha AS DATE)              AS fecha,
           trim(tienda_id)                      AS tienda_id,
           trim(producto_id)                    AS producto_id,
           trim(cliente_id)                     AS cliente_id,
           TRY_CAST(cantidad AS INTEGER)        AS cantidad,
           TRY_CAST(precio_unitario AS DOUBLE)  AS precio_unitario,
           TRY_CAST(descuento_pct AS DOUBLE)    AS descuento_pct,
           TRY_CAST(total AS DOUBLE)            AS total,
           trim(canal)                          AS canal,
           trim(metodo_pago)                    AS metodo_pago,
           _archivo, _cargado_en, _fila
    FROM bronze.ventas
),
dedup AS (
    SELECT *,
           row_number() OVER (PARTITION BY venta_id, linea_id
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM tipado
    WHERE trim(coalesce(venta_id, '')) <> ''
      AND linea_id IS NOT NULL
)
SELECT venta_id, linea_id, fecha, tienda_id, producto_id, cliente_id,
       cantidad, precio_unitario, descuento_pct, total, canal, metodo_pago,
       _archivo, _cargado_en, _fila,
       CASE
           WHEN fecha IS NULL THEN 'fecha_invalida'
           WHEN fecha > current_date THEN 'fecha_futura'
           WHEN total IS NULL OR total < 0 THEN 'monto_negativo'
           WHEN cantidad IS NULL OR cantidad <= 0 THEN 'cantidad_invalida'
           WHEN trim(coalesce(tienda_id, '')) = ''
             OR trim(coalesce(producto_id, '')) = ''
             OR trim(coalesce(cliente_id, '')) = '' THEN 'clave_incompleta'
           ELSE NULL
       END AS motivo_rechazo
FROM dedup
WHERE _rn = 1;
