"""Orquestador del pipeline: DAG, orden topológico, ejecución por capas.

El DAG se declara junto al código: los modelos SQL llevan su cabecera
(-- modelo / -- capa / -- depende) y las tablas bronze salen de
config/dag.yaml. No hay lista paralela de dependencias que se desincronice.

Uso:
    python -m src.orquestador                  # pipeline completo
    python -m src.orquestador --desde silver   # silver + gold
    python -m src.orquestador --solo gold.agg_ventas_mes
    python -m src.orquestador --backfill 2026-03
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from . import bronze
from .db import CAPAS, DB, RAIZ, conectar, filas, inicializar

CABECERA = re.compile(
    r"^--\s*(modelo|capa|depende|grano|proposito)\s*:\s*(.+?)\s*$", re.M)


@dataclass
class Nodo:
    nombre: str
    capa: str
    tipo: str                              # "bronze" o "sql"
    depende: tuple[str, ...] = ()
    sql: str = ""
    meta: dict = field(default_factory=dict)


def leer_cabecera(texto: str) -> dict[str, str]:
    return {k.lower(): v for k, v in CABECERA.findall(texto)}


def leer_dag(raiz: Path = RAIZ) -> dict[str, Nodo]:
    """Construye el DAG completo. Falla si una dependencia no existe."""
    cfg = yaml.safe_load((raiz / "config" / "dag.yaml").read_text())
    nodos: dict[str, Nodo] = {}
    for item in cfg["bronze"]:
        tabla = item["tabla"]
        nodos[f"bronze.{tabla}"] = Nodo(f"bronze.{tabla}", "bronze", "bronze")

    for capa in ("silver", "gold"):
        for ruta in sorted((raiz / "models" / capa).glob("*.sql")):
            texto = ruta.read_text()
            cab = leer_cabecera(texto)
            nombre = f"{capa}.{cab.get('modelo', ruta.stem)}"
            if cab.get("capa", capa) != capa:
                raise ValueError(f"{ruta.name}: capa declarada '{cab.get('capa')}' "
                                 f"no coincide con la carpeta '{capa}'")
            deps = tuple(d.strip() for d in cab.get("depende", "").split(",") if d.strip())
            nodos[nombre] = Nodo(nombre, capa, "sql", deps,
                                 texto.strip().rstrip(";"), cab)

    faltantes = {d for n in nodos.values() for d in n.depende if d not in nodos}
    if faltantes:
        raise ValueError(f"Dependencias inexistentes en el DAG: {sorted(faltantes)}")
    return nodos


def orden_topologico(nodos: dict[str, Nodo]) -> list[str]:
    """Kahn con prioridad de capa: bronze completo antes de empezar silver.

    Dentro de cada capa el desempate es por nombre, así la ejecución es
    reproducible y la consola se lee por capas.
    """
    prioridad = {capa: i for i, capa in enumerate(CAPAS)}
    pendientes = {n: set(nodo.depende) for n, nodo in nodos.items()}
    orden: list[str] = []
    while pendientes:
        libres = sorted((n for n, deps in pendientes.items() if not deps),
                        key=lambda n: (prioridad.get(nodos[n].capa, 9), n))
        if not libres:
            raise ValueError("Ciclo en el DAG: " + ", ".join(sorted(pendientes)))
        # Solo se libera la primera: garantiza capa por capa, no nivel por nivel.
        elegido = libres[0]
        orden.append(elegido)
        del pendientes[elegido]
        for deps in pendientes.values():
            deps.discard(elegido)
    return orden


def ancestros(nombre: str, nodos: dict[str, Nodo]) -> set[str]:
    vistos: set[str] = set()
    pila = [nombre]
    while pila:
        actual = pila.pop()
        if actual in vistos:
            continue
        vistos.add(actual)
        pila.extend(nodos[actual].depende)
    return vistos


def _registrar(con, run_id, nodo, estado, n, ms, inicio, fin, detalle) -> None:
    con.execute("INSERT INTO meta.ejecuciones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [run_id, nodo.nombre, nodo.capa, estado, n, ms, inicio, fin, detalle])


def ejecutar(con, nodos: dict[str, Nodo], orden: list[str], run_id: str,
             raw: Path, backfill: bool = False) -> dict[str, int]:
    print(f"{'modelo':<28}{'filas':>12}{'ms':>10}  detalle")
    print("-" * 78)
    totales: dict[str, int] = {}
    for nombre in orden:
        nodo = nodos[nombre]
        inicio = datetime.now()
        t0 = time.perf_counter()
        detalle = ""
        try:
            if nodo.tipo == "bronze":
                res = bronze.cargar_tabla(con, nombre.split(".", 1)[1], run_id, raw=raw)
                detalle = f"{res['cargados']} archivos nuevos, {res['omitidos']} sin cambios"
                n = filas(con, nombre)
            else:
                con.execute(nodo.sql)
                n = filas(con, nombre)
            estado = "ok"
            totales[nodo.capa] = totales.get(nodo.capa, 0) + n
        except Exception as exc:                       # se registra y se corta
            ms = int((time.perf_counter() - t0) * 1000)
            _registrar(con, run_id, nodo, "error", -1, ms, inicio, datetime.now(), str(exc)[:500])
            print(f"{nombre:<28}{'ERROR':>12}{ms:>10}  {exc}")
            raise
        ms = int((time.perf_counter() - t0) * 1000)
        _registrar(con, run_id, nodo, estado, n, ms, inicio, datetime.now(), detalle)
        print(f"{nombre:<28}{n:>12,}{ms:>10}  {detalle}")
    return totales


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Orquestador ELT ventas retail")
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument("--desde", choices=CAPAS, help="ejecuta desde esa capa")
    grupo.add_argument("--solo", help="un modelo y sus dependencias (ej: gold.fct_ventas)")
    grupo.add_argument("--backfill", metavar="YYYY-MM",
                       help="recarga los lotes de ese mes y reconstruye silver/gold")
    ap.add_argument("--db", default=str(DB), help="ruta del archivo DuckDB")
    ap.add_argument("--raw", default=str(RAIZ / "data" / "raw"), help="carpeta de lotes")
    ap.add_argument("--modelos", default=str(RAIZ), help="raíz con models/ y config/")
    args = ap.parse_args(argv)

    raiz = Path(args.modelos)
    raw = Path(args.raw)
    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")

    try:
        nodos = leer_dag(raiz)
        orden = orden_topologico(nodos)
    except ValueError as exc:
        print(f"DAG inválido: {exc}", file=sys.stderr)
        return 2

    if args.solo:
        objetivo = args.solo if args.solo in nodos else f"gold.{args.solo}"
        if objetivo not in nodos:
            print(f"No existe el modelo '{args.solo}'. Opciones: "
                  f"{', '.join(n for n in orden if n.startswith('gold.'))}", file=sys.stderr)
            return 2
        seleccion = ancestros(objetivo, nodos)
        modo = f"solo {objetivo}"
    elif args.desde:
        capas = CAPAS[CAPAS.index(args.desde):]
        seleccion = {n for n in orden if nodos[n].capa in capas}
        modo = f"desde {args.desde}"
    else:
        seleccion = set(orden)
        modo = "completo"

    if args.backfill:
        try:
            datetime.strptime(args.backfill, "%Y-%m")
        except ValueError:
            print("--backfill espera YYYY-MM", file=sys.stderr)
            return 2
        modo = f"backfill {args.backfill}"

    print(f"ELT ventas retail | run {run_id} | modo: {modo}")
    print(f"base: {args.db}")

    con = conectar(args.db)
    inicializar(con)

    if args.backfill:
        tablas = [t for t in ("ventas", "inventario", "devoluciones")
                  if (raw / t).exists()]
        reloj = time.perf_counter()
        for tabla in tablas:
            res = bronze.cargar_tabla(con, tabla, run_id, forzar=True,
                                      filtro_mes=args.backfill, raw=raw)
            print(f"backfill bronze.{tabla}: {res['cargados']}/{res['archivos']} "
                  f"archivos recargados")
        print(f"backfill de lotes: {time.perf_counter() - reloj:.1f}s\n")
        seleccion = {n for n in orden if nodos[n].capa in ("silver", "gold")}

    t0 = time.perf_counter()
    totales = ejecutar(con, nodos, [n for n in orden if n in seleccion], run_id, raw)
    duracion = time.perf_counter() - t0

    print("-" * 78)
    print(f"run {run_id} ok en {duracion:.1f}s | "
          + " | ".join(f"{capa}: {totales.get(capa, 0):,} filas" for capa in CAPAS))
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
