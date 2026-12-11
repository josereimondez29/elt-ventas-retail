"""Carga de la capa bronze: archivo -> tabla, con control de cargas.

Idempotente por archivo: se guarda el md5 de cada CSV en bronze.cargas.
Si el archivo no cambió se omite; si cambió se borran sus filas y se
recargan, así reintentar nunca duplica. Todo entra como VARCHAR y con
columnas de linaje (_archivo, _cargado_en, _fila).
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from .db import RAW


def _existe(con, tabla: str) -> bool:
    return con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema='bronze' AND table_name=?",
        [tabla],
    ).fetchone()[0] > 0


def _crear(con, tabla: str, archivo: Path) -> None:
    con.execute(f"""
        CREATE TABLE IF NOT EXISTS bronze.{tabla} AS
        SELECT *, ''::VARCHAR AS _archivo, now()::TIMESTAMP AS _cargado_en,
               0::BIGINT AS _fila
        FROM read_csv_auto(?, all_varchar=true, header=true) LIMIT 0
    """, [str(archivo)])


def cargar_tabla(con, tabla: str, run_id: str, forzar: bool = False,
                 filtro_mes: str | None = None, raw: Path | None = None) -> dict:
    """Carga (o recarga) los lotes de `tabla`. Devuelve conteo de archivos."""
    raw = Path(raw or RAW)
    archivos = sorted((raw / tabla).glob("*.csv.gz"))
    if filtro_mes:
        archivos = [a for a in archivos if filtro_mes in a.name]
    if not archivos:
        raise FileNotFoundError(f"Sin archivos para bronze.{tabla} en {raw / tabla}")

    if not _existe(con, tabla):
        _crear(con, tabla, archivos[0])

    cargados = omitidos = 0
    for archivo in archivos:
        nombre = f"{tabla}/{archivo.name}"
        md5 = hashlib.md5(archivo.read_bytes()).hexdigest()
        previo = con.execute(
            "SELECT md5 FROM bronze.cargas WHERE archivo=?", [nombre]).fetchone()
        if previo and previo[0] == md5 and not forzar:
            omitidos += 1
            continue

        con.execute(f"DELETE FROM bronze.{tabla} WHERE _archivo=?", [nombre])
        con.execute(f"""
            INSERT INTO bronze.{tabla} BY NAME
            SELECT *, ? AS _archivo, ? AS _cargado_en, row_number() OVER () AS _fila
            FROM read_csv_auto(?, all_varchar=true, header=true)
        """, [nombre, datetime.now(), str(archivo)])
        nuevas = con.execute(
            f"SELECT count(*) FROM bronze.{tabla} WHERE _archivo=?", [nombre]).fetchone()[0]
        con.execute("""
            INSERT OR REPLACE INTO bronze.cargas VALUES (?, ?, ?, ?, ?, ?)
        """, [nombre, tabla, nuevas, md5, datetime.now(), run_id])
        cargados += 1

    return {"tabla": tabla, "archivos": len(archivos), "cargados": cargados,
            "omitidos": omitidos}
