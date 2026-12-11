-- modelo: clientes
-- capa: silver
-- depende: bronze.clientes
-- grano: una fila por cliente
-- proposito: deduplicar el maestro (llega reenviado), normalizar el correo y
--            marcar si el email es utilizable
CREATE OR REPLACE TABLE silver.clientes AS
WITH rn AS (
    SELECT *,
           row_number() OVER (PARTITION BY trim(cliente_id)
                              ORDER BY _cargado_en DESC, _fila DESC) AS _rn
    FROM bronze.clientes
    WHERE trim(coalesce(cliente_id, '')) <> ''
)
SELECT trim(cliente_id)                  AS cliente_id,
       trim(nombre)                      AS nombre,
       nullif(lower(trim(email)), '')    AS email,
       trim(telefono)                    AS telefono,
       trim(ciudad)                      AS ciudad,
       TRY_CAST(fecha_alta AS DATE)      AS fecha_alta,
       trim(segmento)                    AS segmento,
       coalesce(regexp_matches(lower(trim(email)),
                '^[^@\s]+@[^@\s]+\.[a-z]{2,}$'), FALSE) AS email_valido
FROM rn
WHERE _rn = 1;
