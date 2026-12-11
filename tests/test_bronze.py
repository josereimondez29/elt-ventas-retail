"""Bronze: la doble carga no duplica y un archivo cambiado se recarga entero."""
from __future__ import annotations

import shutil

import pandas as pd

from src import bronze
from src.db import conectar, filas, inicializar


def _conteos(con):
    return {t: filas(con, f"bronze.{t}") for t in
            ("tiendas", "productos", "clientes", "ventas", "inventario", "devoluciones")}


def test_doble_carga_no_duplica(proyecto, con):
    antes = _conteos(con)
    for tabla in ("ventas", "clientes", "productos"):
        res = bronze.cargar_tabla(con, tabla, "test-idempotencia", raw=proyecto["raw"])
        assert res["cargados"] == 0 and res["omitidos"] > 0
    assert _conteos(con) == antes


def test_tabla_de_control_sin_archivos_repetidos(con):
    total, distintos = con.execute(
        "SELECT count(*), count(DISTINCT archivo) FROM bronze.cargas").fetchone()
    assert total == distintos
    assert con.execute(
        "SELECT count(*) FROM bronze.cargas WHERE filas <= 0 OR md5 IS NULL").fetchone()[0] == 0


def test_archivo_modificado_se_recarga_sin_duplicar(tmp_path, raw):
    copia = tmp_path / "raw"
    shutil.copytree(raw, copia)
    archivo = sorted((copia / "ventas").glob("*.csv.gz"))[0]

    df = pd.read_csv(archivo, dtype=str)
    extra = pd.concat([df.tail(3)] * 2, ignore_index=True)
    pd.concat([df, extra], ignore_index=True).to_csv(
        archivo, index=False, compression="gzip")

    db = tmp_path / "b.duckdb"
    con = conectar(db)
    inicializar(con)
    esperado = sum(len(pd.read_csv(f, dtype=str))
                   for f in sorted((copia / "ventas").glob("*.csv.gz")))
    primera = bronze.cargar_tabla(con, "ventas", "run1", raw=copia)
    n1 = filas(con, "bronze.ventas")
    assert n1 == esperado

    segunda = bronze.cargar_tabla(con, "ventas", "run2", raw=copia)
    assert primera["cargados"] == 4 and segunda["cargados"] == 0
    assert filas(con, "bronze.ventas") == n1
    assert con.execute("SELECT filas FROM bronze.cargas WHERE archivo = ?",
                       [f"ventas/{archivo.name}"]).fetchone()[0] == len(df) + len(extra)
    con.close()


def test_columnas_de_linaje_presentes(con):
    nulos = con.execute("""
        SELECT count(*) FROM bronze.ventas
        WHERE _archivo IS NULL OR _cargado_en IS NULL OR _fila IS NULL
    """).fetchone()[0]
    assert nulos == 0
