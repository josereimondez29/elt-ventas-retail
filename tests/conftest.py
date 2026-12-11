"""Fixtures compartidas: un proyecto generado y cargado en una base temporal."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from src import orquestador  # noqa: E402
from src.db import conectar  # noqa: E402


def generar(destino: Path, semilla: int = 7, meses: int = 4, ventas: int = 150,
            clientes: int = 200, productos: int = 30, tiendas: int = 4) -> None:
    subprocess.run([
        sys.executable, str(RAIZ / "scripts" / "generar_datos.py"),
        "--salida", str(destino), "--limpio", "--semilla", str(semilla),
        "--meses", str(meses), "--ventas-mensual", str(ventas),
        "--clientes", str(clientes), "--productos", str(productos),
        "--tiendas", str(tiendas),
    ], check=True, capture_output=True)


@pytest.fixture(scope="session")
def proyecto(tmp_path_factory):
    base = tmp_path_factory.mktemp("elt")
    raw, db = base / "raw", base / "warehouse.duckdb"
    generar(raw)
    assert orquestador.main(["--db", str(db), "--raw", str(raw)]) == 0
    return {"base": base, "raw": raw, "db": db}


@pytest.fixture()
def db(proyecto) -> Path:
    return proyecto["db"]


@pytest.fixture()
def raw(proyecto) -> Path:
    return proyecto["raw"]


@pytest.fixture()
def con(db):
    conexion = conectar(db)
    yield conexion
    conexion.close()


@pytest.fixture(scope="session")
def chequeos():
    return yaml.safe_load((RAIZ / "config" / "calidad.yaml").read_text())


@pytest.fixture(scope="session")
def dag():
    return orquestador.leer_dag(RAIZ)
