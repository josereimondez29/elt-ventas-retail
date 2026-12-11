-- modelo: kpi_cliente_rfm
-- capa: gold
-- depende: gold.fct_ventas, gold.dim_cliente
-- grano: una fila por cliente con al menos una compra
-- proposito: recencia/frecuencia/monetario en quintiles y segmento RFM;
--            la recencia se mide contra la última venta del dataset, no contra hoy
CREATE OR REPLACE TABLE gold.kpi_cliente_rfm AS
WITH base AS (
    SELECT cliente_id,
           max(fecha)                 AS ultima_compra,
           count(DISTINCT venta_id)   AS frecuencia,
           round(sum(total), 2)       AS monetario
    FROM gold.fct_ventas
    GROUP BY cliente_id
),
corte AS (SELECT max(fecha) AS fecha_corte FROM gold.fct_ventas),
calc AS (
    SELECT b.*, date_diff('day', b.ultima_compra, c.fecha_corte) AS recencia_dias
    FROM base b CROSS JOIN corte c
),
scores AS (
    SELECT *,
           ntile(5) OVER (ORDER BY recencia_dias DESC, cliente_id) AS r_score,
           ntile(5) OVER (ORDER BY frecuencia, cliente_id)         AS f_score,
           ntile(5) OVER (ORDER BY monetario, cliente_id)          AS m_score
    FROM calc
)
SELECT s.cliente_id,
       c.nombre,
       s.ultima_compra,
       s.recencia_dias,
       s.frecuencia,
       s.monetario,
       s.r_score,
       s.f_score,
       s.m_score,
       s.r_score * 100 + s.f_score * 10 + s.m_score AS puntaje,
       CASE
           WHEN s.r_score >= 4 AND s.f_score >= 4 AND s.m_score >= 4 THEN 'Campeones'
           WHEN s.r_score <= 2 AND s.f_score >= 3                   THEN 'En riesgo'
           WHEN s.r_score <= 2                                      THEN 'Hibernando'
           WHEN s.f_score >= 3 AND s.r_score >= 3                   THEN 'Leales'
           WHEN s.r_score >= 4                                      THEN 'Prometedores'
           ELSE 'Ocasionales'
       END AS segmento_rfm
FROM scores s
JOIN gold.dim_cliente c USING (cliente_id);
