-- modelo: rechazos
-- capa: gold
-- tipo: vista
-- depende: silver.rechazos
-- grano: una fila rechazada por motivo
-- proposito: exponer la cuarentena de silver como vista de gold para que el
--            dashboard consuma una sola capa y la auditoría sea consultable
CREATE OR REPLACE VIEW gold.rechazos AS
SELECT tabla_origen,
       motivo,
       clave,
       detalle,
       _archivo,
       detectado_en
FROM silver.rechazos;
