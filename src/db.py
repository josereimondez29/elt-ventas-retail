"""Conexión DuckDB, rutas del proyecto y bootstrap de esquemas."""
from __future__ import annotations

import os
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("ELT_RAW", RAIZ / "data" / "raw"))
DB = Path(os.environ.get("ELT_DB", RAIZ / "data" / "warehouse.duckdb"))
CAPAS = ("bronze", "silver", "gold")

DDL = """
CREATE TABLE IF NOT EXISTS bronze.cargas (
    archivo     VARCHAR PRIMARY KEY,
    tabla       VARCHAR,
    filas       BIGINT,
    md5         VARCHAR,
    cargado_en  TIMESTAMP,
    run_id      VARCHAR
);
CREATE TABLE IF NOT EXISTS meta.ejecuciones (
    run_id      VARCHAR,
    nodo        VARCHAR,
    capa        VARCHAR,
    estado      VARCHAR,
    filas       BIGINT,
    duracion_ms BIGINT,
    inicio      TIMESTAMP,
    fin         TIMESTAMP,
    detalle     VARCHAR
);
CREATE TABLE IF NOT EXISTS meta.calidad (
    run_id      VARCHAR,
    chequeo     VARCHAR,
    tipo        VARCHAR,
    tabla       VARCHAR,
    columna     VARCHAR,
    severidad   VARCHAR,
    fallas      BIGINT,
    ok          BOOLEAN,
    ejecutado_en TIMESTAMP
);
"""


def conectar(ruta: Path | str | None = None, read_only: bool = False, hilos: int = 4):
    ruta = Path(ruta or DB)
    if read_only and not ruta.exists():
        raise FileNotFoundError(f"No existe la base: {ruta}. Corre `make etl` primero.")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(ruta), read_only=read_only)
    if not read_only:
        con.execute(f"SET threads={hilos}")
    return con


def inicializar(con) -> None:
    for capa in (*CAPAS, "meta"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {capa}")
    for sentencia in filter(None, (s.strip() for s in DDL.split(";"))):
        con.execute(sentencia)


def filas(con, tabla: str) -> int:
    return con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]
