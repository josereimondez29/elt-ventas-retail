-- modelo: rechazos
-- capa: silver
-- depende: silver.stg_ventas, silver.stg_devoluciones
-- grano: una fila rechazada por motivo
-- proposito: cuarentena auditable; nada se descarta en silencio
CREATE OR REPLACE TABLE silver.rechazos AS
SELECT 'ventas'                          AS tabla_origen,
       motivo_rechazo                   AS motivo,
       venta_id || '-' || CAST(linea_id AS VARCHAR) AS clave,
       'fecha=' || coalesce(CAST(fecha AS VARCHAR), 'nula')
           || ' total=' || coalesce(CAST(round(total, 2) AS VARCHAR), 'nulo') AS detalle,
       _archivo,
       _cargado_en AS detectado_en
FROM silver.stg_ventas
WHERE motivo_rechazo IS NOT NULL
UNION ALL
SELECT 'devoluciones',
       motivo_rechazo,
       devolucion_id,
       'fecha=' || coalesce(CAST(fecha AS VARCHAR), 'nula')
           || ' monto=' || coalesce(CAST(round(monto, 2) AS VARCHAR), 'nulo'),
       _archivo,
       _cargado_en
FROM silver.stg_devoluciones
WHERE motivo_rechazo IS NOT NULL;
