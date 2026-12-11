-- modelo: inventario
-- capa: silver
-- depende: bronze.inventario
-- grano: una fila por corte, tienda y producto
-- proposito: snapshot mensual de stock tipado y deduplicado
CREATE OR REPLACE TABLE silver.inventario AS
WITH rn AS (
    SELECT *,
           row_number() OVER (PARTITION BY trim(fecha_corte), trim(tienda_id), trim(producto_id)
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM bronze.inventario
    WHERE trim(coalesce(tienda_id, '')) <> ''
      AND trim(coalesce(producto_id, '')) <> ''
)
SELECT TRY_CAST(fecha_corte AS DATE)     AS fecha_corte,
       trim(tienda_id)                   AS tienda_id,
       trim(producto_id)                 AS producto_id,
       TRY_CAST(stock AS INTEGER)        AS stock,
       TRY_CAST(stock_minimo AS INTEGER) AS stock_minimo
FROM rn
WHERE _rn = 1;
