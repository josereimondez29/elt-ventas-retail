"""Orquestador: DAG, orden topológico, idempotencia de gold y backfill."""
from __future__ import annotations

import pytest

from src import orquestador
from src.db import conectar


def test_dependencias_antes_que_dependientes(dag):
    orden = orquestador.orden_topologico(dag)
    posicion = {n: i for i, n in enumerate(orden)}
    for nombre, nodo in dag.items():
        for dep in nodo.depende:
            assert posicion[dep] < posicion[nombre], f"{dep} debe ir antes de {nombre}"


def test_orden_es_estable_y_por_capas(dag):
    primero = orquestador.orden_topologico(dag)
    segundo = orquestador.orden_topologico(dag)
    assert primero == segundo
    capas = [dag[n].capa for n in primero]
    assert capas == sorted(capas, key=["bronze", "silver", "gold"].index)


def test_dag_declara_todos_los_modelos(dag):
    gold = [n for n, nodo in dag.items() if nodo.capa == "gold"]
    assert len(gold) == 9                      # 8 modelos + vista de rechazos
    assert "gold.fct_ventas" in gold and "gold.kpi_cliente_rfm" in gold
    for nombre, nodo in dag.items():
        if nodo.capa == "gold":
            assert nodo.meta.get("grano"), f"{nombre} sin grano declarado"


def test_dag_detecta_ciclo(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "dag.yaml").write_text("bronze: []\n")
    silver = tmp_path / "models" / "silver"
    silver.mkdir(parents=True)
    (silver / "a.sql").write_text(
        "-- modelo: a\n-- capa: silver\n-- depende: silver.b\nSELECT 1;\n")
    (silver / "b.sql").write_text(
        "-- modelo: b\n-- capa: silver\n-- depende: silver.a\nSELECT 1;\n")
    with pytest.raises(ValueError, match="Ciclo"):
        orquestador.orden_topologico(orquestador.leer_dag(tmp_path))


def test_dag_detecta_dependencia_inexistente(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "dag.yaml").write_text("bronze: []\n")
    (tmp_path / "models" / "gold").mkdir(parents=True)
    (tmp_path / "models" / "gold" / "x.sql").write_text(
        "-- modelo: x\n-- capa: gold\n-- depende: gold.no_existe\nSELECT 1;\n")
    with pytest.raises(ValueError, match="Dependencias inexistentes"):
        orquestador.leer_dag(tmp_path)


def test_ancestros_incluyen_la_cadena_completa(dag):
    cadena = orquestador.ancestros("gold.kpi_cliente_rfm", dag)
    assert {"gold.kpi_cliente_rfm", "gold.fct_ventas", "silver.ventas",
            "silver.stg_ventas", "bronze.ventas"} <= cadena
    assert "gold.dim_producto" in cadena


def _huella_gold(db):
    con = conectar(db, read_only=True)
    try:
        return con.execute("""
            SELECT (SELECT count(*) FROM gold.dim_tienda),
                   (SELECT count(*) FROM gold.dim_producto),
                   (SELECT count(*) FROM gold.dim_cliente),
                   (SELECT count(*) FROM gold.fct_ventas),
                   (SELECT round(sum(total), 2) FROM gold.fct_ventas),
                   (SELECT round(sum(margen), 2) FROM gold.fct_ventas),
                   (SELECT count(*) FROM gold.agg_ventas_mes),
                   (SELECT count(*) FROM gold.fct_devoluciones),
                   (SELECT round(sum(monetario), 2) FROM gold.kpi_cliente_rfm)
        """).fetchone()
    finally:
        con.close()


def test_gold_idempotente(proyecto):
    antes = _huella_gold(proyecto["db"])
    assert orquestador.main(["--db", str(proyecto["db"]),
                             "--raw", str(proyecto["raw"]), "--desde", "gold"]) == 0
    assert _huella_gold(proyecto["db"]) == antes


def test_backfill_reproduce_el_mismo_resultado(proyecto):
    con = conectar(proyecto["db"], read_only=True)
    mes = con.execute("SELECT max(anio_mes) FROM gold.fct_ventas").fetchone()[0]
    con.close()
    antes = _huella_gold(proyecto["db"])
    assert orquestador.main(["--db", str(proyecto["db"]), "--raw", str(proyecto["raw"]),
                             "--backfill", mes]) == 0
    assert _huella_gold(proyecto["db"]) == antes


def test_meta_ejecuciones_registra_cada_nodo(proyecto, con):
    nodos = con.execute("""
        SELECT count(DISTINCT nodo) FROM meta.ejecuciones WHERE estado = 'ok'
    """).fetchone()[0]
    assert nodos >= 16
    assert con.execute(
        "SELECT count(*) FROM meta.ejecuciones WHERE duracion_ms < 0").fetchone()[0] == 0
