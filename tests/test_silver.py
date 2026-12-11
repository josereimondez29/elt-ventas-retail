"""Silver: deduplicación, normalización y cuarentena con motivo."""
from __future__ import annotations

import duckdb

CATEGORIAS = {"Alimentos", "Bebidas", "Limpieza", "Cuidado Personal", "Hogar",
              "Electrónica", "Ferretería", "Juguetería", "Otros"}


def test_clientes_deduplicados(con):
    total, distintos = con.execute(
        "SELECT count(*), count(DISTINCT cliente_id) FROM silver.clientes").fetchone()
    assert total == distintos


def test_gana_la_version_mas_reciente(con, raw):
    cliente = con.execute(f"""
        SELECT cliente_id FROM read_csv_auto('{raw}/clientes/*.csv.gz', all_varchar=true)
        GROUP BY 1
        HAVING count(*) > 1 AND max(segmento) = 'VIP' AND min(segmento) <> 'VIP'
        LIMIT 1
    """).fetchone()[0]
    segmento = con.execute(
        "SELECT segmento FROM silver.clientes WHERE cliente_id = ?", [cliente]).fetchone()[0]
    assert segmento == "VIP", "debería quedar la fila del archivo más reciente"


def test_categorias_normalizadas(con):
    categorias = {c for (c,) in con.execute(
        "SELECT DISTINCT categoria FROM silver.productos").fetchall()}
    assert categorias <= CATEGORIAS
    assert len(categorias) > 1


def test_fechas_futuras_van_a_cuarentena(con, raw):
    futuras_raw = con.execute(f"""
        SELECT count(*) FROM (
            SELECT DISTINCT venta_id, linea_id
            FROM read_csv_auto('{raw}/ventas/*.csv.gz', all_varchar=true)
            WHERE TRY_CAST(fecha AS DATE) > current_date)
    """).fetchone()[0]
    rechazadas = con.execute("""
        SELECT count(*) FROM silver.rechazos
        WHERE tabla_origen = 'ventas' AND motivo = 'fecha_futura'
    """).fetchone()[0]
    en_silver = con.execute(
        "SELECT count(*) FROM silver.ventas WHERE fecha > current_date").fetchone()[0]
    assert futuras_raw > 0
    assert rechazadas == futuras_raw
    assert en_silver == 0


def test_montos_negativos_van_a_cuarentena(con):
    en_silver = con.execute(
        "SELECT count(*) FROM silver.ventas WHERE total < 0").fetchone()[0]
    rechazadas = con.execute("""
        SELECT count(*) FROM silver.rechazos
        WHERE tabla_origen = 'ventas' AND motivo = 'monto_negativo'
    """).fetchone()[0]
    assert en_silver == 0
    assert rechazadas > 0


def test_ventas_sin_duplicados(con):
    total, distintas = con.execute("""
        SELECT (SELECT count(*) FROM silver.ventas),
               (SELECT count(*) FROM (SELECT DISTINCT venta_id, linea_id FROM silver.ventas))
    """).fetchone()
    assert total == distintas


def test_rechazos_registran_motivo_y_origen(con):
    filas, sin_motivo = con.execute("""
        SELECT count(*), count(*) FILTER (WHERE motivo IS NULL OR clave IS NULL)
        FROM silver.rechazos
    """).fetchone()
    assert filas > 0
    assert sin_motivo == 0
    motivos = {m for (m,) in con.execute(
        "SELECT DISTINCT motivo FROM silver.rechazos").fetchall()}
    assert {"fecha_futura", "monto_negativo"} <= motivos


def test_inventario_un_snapshot_por_clave(con):
    total, distintas = con.execute("""
        SELECT (SELECT count(*) FROM silver.inventario),
               (SELECT count(*) FROM (SELECT DISTINCT fecha_corte, tienda_id, producto_id
                                      FROM silver.inventario))
    """).fetchone()
    assert total == distintas


def test_integridad_referencial_en_silver(con):
    huerfanos = con.execute("""
        SELECT
          (SELECT count(*) FROM silver.ventas v
             LEFT JOIN silver.productos p USING (producto_id)
             WHERE p.producto_id IS NULL) +
          (SELECT count(*) FROM silver.ventas v
             LEFT JOIN silver.tiendas t USING (tienda_id)
             WHERE t.tienda_id IS NULL) +
          (SELECT count(*) FROM silver.ventas v
             LEFT JOIN silver.clientes c USING (cliente_id)
             WHERE c.cliente_id IS NULL)
    """).fetchone()[0]
    assert huerfanos == 0
