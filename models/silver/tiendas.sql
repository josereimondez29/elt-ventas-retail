-- modelo: tiendas
-- capa: silver
-- depende: bronze.tiendas
-- grano: una fila por tienda
-- proposito: tipar el maestro de tiendas y quedarse con la última versión cargada
CREATE OR REPLACE TABLE silver.tiendas AS
WITH rn AS (
    SELECT *,
           row_number() OVER (PARTITION BY trim(tienda_id)
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM bronze.tiendas
    WHERE trim(coalesce(tienda_id, '')) <> ''
)
SELECT trim(tienda_id)              AS tienda_id,
       trim(nombre)                 AS nombre,
       trim(provincia)              AS provincia,
       trim(tipo)                   AS tipo,
       TRY_CAST(apertura AS DATE)   AS apertura,
       coalesce(TRY_CAST(activa AS BOOLEAN), TRUE) AS activa
FROM rn
WHERE _rn = 1;
