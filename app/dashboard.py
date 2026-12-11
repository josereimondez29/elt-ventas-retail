"""Dashboard analítico. Lee exclusivamente de la capa gold.

Cinco vistas: resumen ejecutivo, ventas por mes y tienda, margen por categoría,
cohortes RFM y rechazos por motivo. DuckDB se abre en modo lectura: el
dashboard nunca escribe ni compite con el ETL.

Arranque: streamlit run app/dashboard.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from src.db import DB, conectar  # noqa: E402

st.set_page_config(page_title="Ventas retail Panamá", page_icon="📦", layout="wide")


@st.cache_data(ttl=300, show_spinner=False)
def consultar(sql: str) -> pd.DataFrame:
    con = conectar(DB, read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def miles(valor: float) -> str:
    return f"{valor:,.0f}"


try:
    kpis = consultar("""
        SELECT count(*)                          AS lineas,
               count(DISTINCT venta_id)          AS tickets,
               round(sum(total), 2)              AS ventas,
               round(sum(margen), 2)             AS margen,
               round(sum(margen) / nullif(sum(total), 0) * 100, 2) AS margen_pct,
               round(sum(total) / nullif(count(DISTINCT venta_id), 0), 2) AS ticket_promedio,
               count(DISTINCT cliente_id)        AS clientes,
               min(fecha)                        AS desde,
               max(fecha)                        AS hasta
        FROM gold.fct_ventas
    """).iloc[0]
    devoluciones = consultar("""
        SELECT count(*) AS casos, round(sum(monto), 2) AS monto,
               round(sum(monto) / nullif((SELECT sum(total) FROM gold.fct_ventas), 0) * 100, 2) AS pct_venta
        FROM gold.fct_devoluciones
    """).iloc[0]
except Exception as exc:                                  # base ausente o vacía
    st.error(f"No pude leer la capa gold ({type(exc).__name__}). "
             "Corre `make datos && make etl` primero.")
    st.stop()

st.title("Ventas retail — Panamá")
st.caption(f"gold · {kpis['desde']} a {kpis['hasta']} · "
           f"{miles(kpis['lineas'])} líneas de venta · {miles(kpis['clientes'])} clientes")

resumen, mensual, margen, rfm, rechazos = st.tabs(
    ["Resumen ejecutivo", "Ventas por mes y tienda", "Margen por categoría",
     "Cohortes RFM", "Rechazos por motivo"])

with resumen:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ventas netas", f"${kpis['ventas']:,.0f}")
    c2.metric("Margen bruto", f"${kpis['margen']:,.0f}", f"{kpis['margen_pct']}%")
    c3.metric("Tickets", miles(kpis["tickets"]), f"${kpis['ticket_promedio']:,.2f} promedio")
    c4.metric("Devoluciones", f"${devoluciones['monto']:,.0f}",
              f"{devoluciones['pct_venta']}% de la venta")

    por_canal = consultar("""
        SELECT canal, count(DISTINCT venta_id) AS tickets, round(sum(total), 2) AS total
        FROM gold.fct_ventas GROUP BY canal ORDER BY total DESC
    """)
    izq, der = st.columns(2)
    izq.plotly_chart(px.pie(por_canal, names="canal", values="total", hole=0.45,
                            title="Venta por canal"))
    der.plotly_chart(px.bar(por_canal, x="canal", y="tickets", title="Tickets por canal",
                            text_auto=True))

with mensual:
    serie = consultar("""
        SELECT anio_mes, round(sum(total), 2) AS total, round(sum(margen), 2) AS margen,
               sum(tickets) AS tickets
        FROM gold.agg_ventas_mes GROUP BY anio_mes ORDER BY anio_mes
    """)
    st.plotly_chart(px.line(serie, x="anio_mes", y=["total", "margen"], markers=True,
                            title="Venta y margen por mes"))
    tiendas = consultar("""
        SELECT t.nombre, t.provincia, round(sum(a.total), 2) AS total,
               sum(a.tickets) AS tickets, round(sum(a.margen), 2) AS margen
        FROM gold.agg_ventas_mes a JOIN gold.dim_tienda t USING (tienda_id)
        GROUP BY 1, 2 ORDER BY total DESC
    """)
    st.plotly_chart(px.bar(tiendas, x="total", y="nombre", color="provincia",
                            orientation="h", title="Venta por tienda"))
    st.dataframe(tiendas, hide_index=True)

with margen:
    categorias = consultar("""
        SELECT categoria, round(sum(total), 2) AS total, round(sum(margen), 2) AS margen,
               round(sum(margen) / nullif(sum(total), 0) * 100, 2) AS margen_pct,
               sum(unidades) AS unidades
        FROM gold.agg_margen_producto GROUP BY categoria ORDER BY margen DESC
    """)
    st.plotly_chart(px.bar(categorias.sort_values("margen_pct"), x="margen_pct",
                            y="categoria", orientation="h", text_auto=".1f",
                            title="Margen porcentual por categoría"))
    top = consultar("""
        SELECT p.nombre, p.categoria, m.unidades, m.total, m.margen,
               round(m.margen_pct * 100, 1) AS margen_pct
        FROM gold.agg_margen_producto m JOIN gold.dim_producto p USING (producto_id)
        ORDER BY m.margen DESC LIMIT 20
    """)
    st.dataframe(categorias, hide_index=True)
    st.plotly_chart(px.bar(top, x="margen", y="nombre", orientation="h",
                            color="categoria", title="Top 20 productos por margen"))

with rfm:
    segmentos = consultar("""
        SELECT segmento_rfm, count(*) AS clientes, round(sum(monetario), 2) AS monetario,
               round(avg(recencia_dias), 0) AS recencia_promedio
        FROM gold.kpi_cliente_rfm GROUP BY segmento_rfm ORDER BY monetario DESC
    """)
    izq, der = st.columns(2)
    izq.plotly_chart(px.bar(segmentos, x="segmento_rfm", y="clientes", color="segmento_rfm",
                            text_auto=True, title="Clientes por segmento RFM"))
    der.plotly_chart(px.bar(segmentos, x="segmento_rfm", y="monetario", color="segmento_rfm",
                            text_auto=",.0f", title="Monetario por segmento"))
    matriz = consultar("""
        SELECT r_score, f_score, count(*) AS clientes
        FROM gold.kpi_cliente_rfm GROUP BY 1, 2
    """).pivot(index="r_score", columns="f_score", values="clientes").fillna(0)
    st.plotly_chart(px.imshow(matriz, text_auto=True, aspect="auto",
                              labels={"x": "Frecuencia", "y": "Recencia", "color": "clientes"},
                              title="Recencia (5 = más reciente) x Frecuencia (5 = más frecuente)"))
    st.dataframe(segmentos, hide_index=True)

with rechazos:
    por_motivo = consultar("""
        SELECT tabla_origen, motivo, count(*) AS filas
        FROM gold.rechazos GROUP BY 1, 2 ORDER BY filas DESC
    """)
    if por_motivo.empty:
        st.info("Sin rechazos registrados en esta carga.")
    else:
        st.plotly_chart(px.bar(por_motivo, x="filas", y="motivo", color="tabla_origen",
                                orientation="h", text_auto=True,
                                title="Filas rechazadas por motivo"))
        st.dataframe(por_motivo, hide_index=True)
        st.dataframe(consultar("""
            SELECT tabla_origen, motivo, clave, detalle, _archivo
            FROM gold.rechazos ORDER BY detectado_en DESC LIMIT 100
        """), hide_index=True)

st.caption("Fuente: gold (DuckDB). Los rechazos son la cuarentena de silver "
           "expuesta como vista, para no sacar al dashboard de la capa gold.")
