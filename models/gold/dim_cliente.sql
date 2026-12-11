-- modelo: dim_cliente
-- capa: gold
-- depende: silver.clientes
-- grano: una fila por cliente
-- proposito: maestro de clientes limpio y usable para segmentación
CREATE OR REPLACE TABLE gold.dim_cliente AS
SELECT cliente_id,
       nombre,
       email,
       email_valido,
       telefono,
       ciudad,
       segmento,
       fecha_alta,
       date_diff('day', fecha_alta, current_date) AS antiguedad_dias
FROM silver.clientes;
