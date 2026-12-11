"""Calidad: pasa en una base sana y detecta cada corrupción inyectada."""
from __future__ import annotations

import shutil

import pytest

from src import calidad
from src.db import conectar


def _chequeo(chequeos, cid):
    return next(c for c in chequeos if c["id"] == cid)


@pytest.fixture()
def copia(db, tmp_path):
    destino = tmp_path / "copia.duckdb"
    shutil.copy(db, destino)
    con = conectar(destino)
    yield con
    con.close()


def test_base_limpia_pasa_todos_los_chequeos(con, chequeos):
    fallos = [(c["id"], r) for c in chequeos
              if not (r := calidad.evaluar(con, c))["ok"]]
    assert fallos == [], fallos
    assert len(chequeos) >= 20


def test_main_devuelve_cero_en_base_limpia(db, capsys):
    assert calidad.main(["--db", str(db)]) == 0
    salida = capsys.readouterr().out
    assert "0 FAIL" in salida


def test_detecta_nulo_inyectado(copia, chequeos):
    check = _chequeo(chequeos, "G05")
    assert calidad.evaluar(copia, check)["ok"]
    copia.execute("""UPDATE gold.fct_ventas SET total = NULL
                     WHERE venta_id = (SELECT min(venta_id) FROM gold.fct_ventas)""")
    resultado = calidad.evaluar(copia, check)
    assert not resultado["ok"]
    assert resultado["fallas"] >= 1


def test_detecta_duplicado_inyectado(copia, chequeos):
    check = _chequeo(chequeos, "G01")
    assert calidad.evaluar(copia, check)["ok"]
    copia.execute("INSERT INTO gold.dim_tienda SELECT * FROM gold.dim_tienda LIMIT 1")
    resultado = calidad.evaluar(copia, check)
    assert not resultado["ok"]
    assert resultado["fallas"] == 1


def test_detecta_huerfano_inyectado(copia, chequeos):
    check = _chequeo(chequeos, "G10")
    assert calidad.evaluar(copia, check)["ok"]
    copia.execute("""
        INSERT INTO gold.fct_ventas
        SELECT venta_id || 'X', linea_id, fecha, anio_mes, tienda_id, producto_id, 'C99999',
               cantidad, precio_unitario, descuento_pct, total, costo_total, margen,
               canal, metodo_pago
        FROM gold.fct_ventas LIMIT 1
    """)
    resultado = calidad.evaluar(copia, check)
    assert not resultado["ok"]
    assert resultado["fallas"] == 1


def test_detecta_volumen_fuera_de_rango(copia, chequeos):
    check = _chequeo(chequeos, "G14")
    assert calidad.evaluar(copia, check)["ok"]
    # Dejar el 10% de las líneas del último mes es una caída del 90%.
    copia.execute("""DELETE FROM gold.fct_ventas
                     WHERE anio_mes = (SELECT max(anio_mes) FROM gold.fct_ventas)
                       AND hash(venta_id) % 10 > 0""")
    assert not calidad.evaluar(copia, check)["ok"]


def test_detecta_mes_faltante(copia, chequeos):
    check = _chequeo(chequeos, "G14")
    medio = copia.execute("""
        SELECT anio_mes FROM (SELECT DISTINCT anio_mes FROM gold.fct_ventas ORDER BY 1)
        OFFSET 1 LIMIT 1
    """).fetchone()[0]
    copia.execute("DELETE FROM gold.fct_ventas WHERE anio_mes = ?", [medio])
    resultado = calidad.evaluar(copia, check)
    assert not resultado["ok"]
    assert "mes_faltante" in resultado["muestra"]


def test_reporte_queda_en_meta_calidad(db, chequeos):
    calidad.main(["--db", str(db)])
    con = conectar(db, read_only=True)
    try:
        filas, distintos = con.execute(
            "SELECT count(*), count(DISTINCT chequeo) FROM meta.calidad").fetchone()
    finally:
        con.close()
    assert filas >= len(chequeos)
    assert distintos == len(chequeos)
