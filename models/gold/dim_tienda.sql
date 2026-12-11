-- modelo: dim_tienda
-- capa: gold
-- depende: silver.tiendas
-- grano: una fila por tienda
-- proposito: dimensión de red de tiendas con antigüedad para comparar sucursales
CREATE OR REPLACE TABLE gold.dim_tienda AS
SELECT tienda_id,
       nombre,
       provincia,
       tipo,
       apertura,
       activa,
       date_diff('year', apertura, current_date) AS antiguedad_anios
FROM silver.tiendas;
