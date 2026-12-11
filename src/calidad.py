"""Chequeos de calidad declarativos (config/calidad.yaml).

Cada chequeo cuenta filas que incumplen una regla. fallas > 0 => FAIL y el
proceso sale con código 1, para que el pipeline se detenga en CI o en `make`.
El reporte completo queda en meta.calidad.

Uso: python -m src.calidad [--db ruta] [--config config/calidad.yaml]
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

from .db import DB, RAIZ, conectar, inicializar


def _cita(valor) -> str:
    if isinstance(valor, (int, float)):
        return str(valor)
    return "'" + str(valor).replace("'", "''") + "'"


def _subconsulta(chk: dict) -> str | None:
    """Consulta que devuelve las filas malas (o None si no hay muestra)."""
    tipo, tabla = chk["tipo"], chk["tabla"]
    if tipo == "no_vacio":
        # Una fila ficticia si la tabla está vacía.
        return f"SELECT 1 AS vacio FROM {tabla} HAVING count(*) = 0"
    if tipo == "unicidad":
        cols = ", ".join(chk["columnas"])
        return f"SELECT {cols}, count(*) AS repeticiones FROM {tabla} GROUP BY ALL HAVING count(*) > 1"
    if tipo == "no_nulos":
        cond = " OR ".join(
            f"{c} IS NULL OR trim(CAST({c} AS VARCHAR)) = ''" for c in chk["columnas"])
        return f"SELECT * FROM {tabla} WHERE {cond}"
    if tipo == "rango":
        cond = []
        if "min" in chk:
            cond.append(f"{chk['columna']} < {_cita(chk['min'])}")
        if "max" in chk:
            cond.append(f"{chk['columna']} > {_cita(chk['max'])}")
        return f"SELECT * FROM {tabla} WHERE {' OR '.join(cond)}"
    if tipo == "aceptados":
        valores = ", ".join(_cita(v) for v in chk["valores"])
        return f"SELECT * FROM {tabla} WHERE {chk['columna']} NOT IN ({valores})"
    if tipo == "integridad":
        ref_tabla, ref_col = chk["referencia"].rsplit(".", 1)
        return (f"SELECT * FROM {tabla} WHERE {chk['columna']} NOT IN "
                f"(SELECT {ref_col} FROM {ref_tabla})")
    if tipo == "fecha_no_futura":
        return f"SELECT * FROM {tabla} WHERE {chk['columna']} > current_date"
    if tipo == "frescura":
        col, dias = chk["columna"], int(chk["max_dias"])
        return (f"SELECT 1 AS vencido FROM {tabla} "
                f"HAVING max({col}) IS NULL "
                f"OR date_diff('day', max({col}), current_date) > {dias}")
    if tipo == "volumen":
        agregado = f"sum({chk['columna']})" if chk.get("columna") else "count(*)"
        pct = chk["variacion_max_pct"]
        # Dos formas de romper el volumen: caída/brinco contra el mes anterior
        # o un mes que desaparece del calendario.
        return (
            f"WITH m AS (SELECT anio_mes AS periodo, {agregado} AS v FROM {tabla} GROUP BY 1), "
            f"c AS (SELECT *, lag(v) OVER (ORDER BY periodo) AS prev FROM m), "
            f"saltos AS (SELECT date_diff('month', lag(p) OVER (ORDER BY p), p) AS salto "
            f"            FROM (SELECT strptime(periodo, '%Y-%m')::DATE AS p FROM m)) "
            f"SELECT periodo, 'variacion' AS motivo FROM c "
            f"WHERE prev IS NOT NULL AND prev > 0 "
            f"  AND abs(v - prev) * 100.0 / prev > {pct} "
            f"UNION ALL "
            f"SELECT NULL, 'mes_faltante' FROM saltos WHERE salto > 1"
        )
    raise ValueError(f"tipo de chequeo desconocido: {tipo}")


def evaluar(con, chk: dict) -> dict:
    """Ejecuta un chequeo y devuelve {id, ok, fallas, muestra}."""
    consulta = _subconsulta(chk)
    try:
        fallas = con.execute(f"SELECT count(*) FROM ({consulta})").fetchone()[0]
    except Exception as exc:                      # tabla inexistente, SQL roto
        return {"id": chk["id"], "ok": False, "fallas": -1,
                "muestra": f"error: {str(exc).splitlines()[0][:120]}"}
    muestra = ""
    if fallas:
        filas = con.execute(f"SELECT * FROM ({consulta}) LIMIT 3").fetchall()
        muestra = "; ".join(str(f) for f in filas)[:200]
    return {"id": chk["id"], "ok": fallas == 0, "fallas": fallas, "muestra": muestra}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Chequeos de calidad de datos")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--config", default=str(RAIZ / "config" / "calidad.yaml"))
    ap.add_argument("--minimo", type=int, default=20,
                    help="exige al menos N chequeos declarados (falla si hay menos)")
    args = ap.parse_args(argv)

    chequeos = yaml.safe_load(Path(args.config).read_text())
    ids = [c["id"] for c in chequeos]
    duplicados = {i for i in ids if ids.count(i) > 1}
    if duplicados:
        print(f"IDs duplicados en el YAML: {sorted(duplicados)}", file=sys.stderr)
        return 2

    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    con = conectar(args.db)
    inicializar(con)

    print(f"Calidad | run {run_id} | {len(chequeos)} chequeos")
    print(f"{'id':<6}{'tipo':<16}{'tabla':<26}{'estado':<8}{'fallas':>10}  muestra")
    print("-" * 96)

    fallidos = 0
    for chk in chequeos:
        r = evaluar(con, chk)
        estado = "OK" if r["ok"] else "FAIL"
        fallidos += 0 if r["ok"] else 1
        print(f"{r['id']:<6}{chk['tipo']:<16}{chk['tabla']:<26}{estado:<8}"
              f"{r['fallas']:>10}  {r['muestra']}")
        con.execute("INSERT INTO meta.calidad VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [run_id, chk["id"], chk["tipo"], chk["tabla"],
                     ",".join(chk.get("columnas", [chk.get("columna", "")])),
                     chk.get("severidad", "media"), r["fallas"], r["ok"], datetime.now()])

    print("-" * 96)
    print(f"{len(chequeos) - fallidos} OK / {fallidos} FAIL  (reporte en meta.calidad)")
    con.close()

    if len(chequeos) < args.minimo:
        print(f"FAIL: solo {len(chequeos)} chequeos, se exigen {args.minimo}",
              file=sys.stderr)
        return 1
    return 1 if fallidos else 0


if __name__ == "__main__":
    raise SystemExit(main())
