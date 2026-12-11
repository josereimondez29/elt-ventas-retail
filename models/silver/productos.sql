-- modelo: productos
-- capa: silver
-- depende: bronze.productos
-- grano: una fila por producto
-- proposito: tipar precios/costos y normalizar categorías (el maestro llega
--            con mayúsculas, espacios y tildes inconsistentes)
CREATE OR REPLACE TABLE silver.productos AS
WITH rn AS (
    SELECT *,
           row_number() OVER (PARTITION BY trim(producto_id)
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM bronze.productos
    WHERE trim(coalesce(producto_id, '')) <> ''
)
SELECT trim(producto_id) AS producto_id,
       trim(nombre)      AS nombre,
       CASE
           WHEN lower(trim(categoria)) LIKE 'aliment%'   THEN 'Alimentos'
           WHEN lower(trim(categoria)) LIKE 'bebida%'    THEN 'Bebidas'
           WHEN lower(trim(categoria)) LIKE 'limpieza%'  THEN 'Limpieza'
           WHEN lower(trim(categoria)) LIKE 'cuidado%'   THEN 'Cuidado Personal'
           WHEN lower(trim(categoria)) LIKE 'hogar%'     THEN 'Hogar'
           WHEN lower(trim(categoria)) LIKE 'electr%'    THEN 'Electrónica'
           WHEN lower(trim(categoria)) LIKE 'ferreter%'  THEN 'Ferretería'
           WHEN lower(trim(categoria)) LIKE 'jugueter%'  THEN 'Juguetería'
           ELSE 'Otros'
       END AS categoria,
       trim(subcategoria) AS subcategoria,
       trim(proveedor)    AS proveedor,
       TRY_CAST(costo AS DOUBLE)  AS costo,
       TRY_CAST(precio AS DOUBLE) AS precio
FROM rn
WHERE _rn = 1;
