"""El generador debe ser reproducible y traer los problemas a propósito."""
from __future__ import annotations

import hashlib
from datetime import date

import duckdb

from conftest import generar


def _md5(ruta):
    """Hash del contenido descomprimido: el header gzip guarda la hora."""
    import gzip
    return hashlib.md5(gzip.open(ruta, "rb").read()).hexdigest()


def test_misma_semilla_mismo_dataset(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generar(a, semilla=11)
    generar(b, semilla=11)
    for tabla in ("ventas", "clientes", "productos", "devoluciones"):
        archivos_a = sorted((a / tabla).glob("*.csv.gz"))
        archivos_b = sorted((b / tabla).glob("*.csv.gz"))
        assert [x.name for x in archivos_a] == [x.name for x in archivos_b]
        assert [_md5(x) for x in archivos_a] == [_md5(x) for x in archivos_b], tabla


def test_semilla_distinta_cambia_datos(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generar(a, semilla=1)
    generar(b, semilla=2)
    assert _md5(next((a / "ventas").glob("*.csv.gz"))) != \
        _md5(next((b / "ventas").glob("*.csv.gz")))


def test_ventas_traen_problemas_reales(raw):
    con = duckdb.connect()
    patron = str(raw / "ventas" / "*.csv.gz")
    negativos, futuros, repetidas = con.execute(f"""
        SELECT count(*) FILTER (WHERE TRY_CAST(total AS DOUBLE) < 0),
               count(*) FILTER (WHERE TRY_CAST(fecha AS DATE) > current_date),
               (SELECT count(*) FROM (
                   SELECT venta_id, linea_id FROM read_csv_auto('{patron}', all_varchar=true)
                   GROUP BY ALL HAVING count(*) > 1))
        FROM read_csv_auto('{patron}', all_varchar=true)
    """).fetchone()
    assert negativos > 0, "faltan montos negativos"
    assert futuros > 0, "faltan fechas futuras"
    assert repetidas > 0, "faltan líneas repetidas"


def test_clientes_traen_nulos_y_duplicados(raw):
    con = duckdb.connect()
    sin_email, duplicados = con.execute(f"""
        SELECT count(*) FILTER (WHERE trim(coalesce(email, '')) = ''),
               (SELECT count(*) FROM (
                   SELECT cliente_id FROM read_csv_auto('{raw}/clientes/*.csv.gz', all_varchar=true)
                   GROUP BY 1 HAVING count(*) > 1))
        FROM read_csv_auto('{raw}/clientes/*.csv.gz', all_varchar=true)
    """).fetchone()
    assert sin_email > 0
    assert duplicados > 0


def test_categorias_llegan_sucias(raw):
    con = duckdb.connect()
    categorias = {c for (c,) in con.execute(
        f"SELECT DISTINCT categoria FROM read_csv_auto('{raw}/productos/*.csv.gz', all_varchar=true)"
    ).fetchall()}
    canonicas = {"Alimentos", "Bebidas", "Limpieza", "Cuidado Personal", "Hogar",
                 "Electrónica", "Ferretería", "Juguetería"}
    assert categorias - canonicas, "el maestro debería traer variantes mal escritas"


def test_rango_de_fechas_es_el_esperado(proyecto):
    con = duckdb.connect(str(proyecto["db"]), read_only=True)
    try:
        n_meses, desde, hasta = con.execute(
            "SELECT count(DISTINCT anio_mes), min(fecha), max(fecha) FROM gold.fct_ventas"
        ).fetchone()
    finally:
        con.close()
    assert n_meses == 4
    assert (hasta - desde).days > 90
    assert hasta < date.today()
