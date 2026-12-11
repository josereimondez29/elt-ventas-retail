-- modelo: dim_producto
-- capa: gold
-- depende: silver.productos
-- grano: una fila por producto
-- proposito: catálogo con margen unitario y porcentual ya calculado
CREATE OR REPLACE TABLE gold.dim_producto AS
SELECT producto_id,
       nombre,
       categoria,
       subcategoria,
       proveedor,
       costo,
       precio,
       round(precio - costo, 2)                          AS margen_unitario,
       round((precio - costo) / nullif(precio, 0), 4)    AS margen_pct
FROM silver.productos;
