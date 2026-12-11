#!/usr/bin/env python
"""Genera el dataset sintético de la cadena de tiendas (Panamá).

Determinista: la misma semilla produce exactamente los mismos archivos.
Escribe lotes mensuales en data/raw/ para simular cargas incrementales.

Problemas inyectados a propósito (los mismos que llegan de un POS real):
  - emails nulos y con mayúsculas/espacios
  - clientes duplicados (reenvío del maestro con datos corregidos)
  - fechas futuras en ventas y devoluciones
  - montos negativos
  - categorías mal escritas / con espacios / sin tildes
  - líneas de venta repetidas entre lotes
"""
from __future__ import annotations

import argparse
import calendar
import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"

CATEGORIAS = ["Alimentos", "Bebidas", "Limpieza", "Cuidado Personal",
              "Hogar", "Electrónica", "Ferretería", "Juguetería"]
# Variantes tal como las escribe el proveedor en el maestro.
VARIANTES = ["alimentos", "ALIMENTOS", "Bebida", "bebidas ", "limpieza",
             "Limpieza ", "CUIDADO PERSONAL", "cuidado personal", "Hogar ",
             "hogar", "electronica", "Electronica", "ELECTRÓNICA",
             "ferreteria", "Ferreteria ", "jugueteria", "Juguetería"]

PROVINCIAS = ["Panamá", "Panamá Oeste", "Colón", "Chiriquí", "Veraguas", "Coclé"]
TIPOS_TIENDA = ["Supermercado", "Express", "Mayorista"]
CANALES = ["Tienda", "Web", "App"]
PAGOS = ["Efectivo", "Tarjeta", "Yappy", "Clave"]
MOTIVOS_DEV = ["Producto defectuoso", "Talla incorrecta", "No era lo esperado",
               "Cambio de opinión", "Error de cobro"]
SEGMENTOS = ["Nuevo", "Ocasional", "Frecuente", "VIP"]
MESES_ESTACIONALIDAD = {1: 0.88, 2: 0.92, 3: 0.97, 4: 0.98, 5: 1.02, 6: 1.00,
                        7: 1.03, 8: 1.00, 9: 0.99, 10: 1.00, 11: 1.06, 12: 1.30}


def meses_hasta(fin: date, n: int) -> list[date]:
    """Los n primeros días de mes que terminan en el mes de `fin`."""
    meses = [date(fin.year, fin.month, 1)]
    for _ in range(n - 1):
        y, m = (meses[0].year, meses[0].month - 1)
        if m == 0:
            y, m = y - 1, 12
        meses.insert(0, date(y, m, 1))
    return meses


def ultimo_mes_completo(hoy: date) -> date:
    return (date(hoy.year, hoy.month, 1) - timedelta(days=1)).replace(day=1)


def maestro_tiendas(rng: np.random.Generator, n: int) -> pd.DataFrame:
    filas = []
    for i in range(n):
        apertura = date(2014, 1, 1) + timedelta(days=int(rng.integers(0, 3000)))
        filas.append({
            "tienda_id": f"T{i + 1:03d}",
            "nombre": f"Tienda {PROVINCIAS[i % len(PROVINCIAS)]} {i + 1:02d}",
            "provincia": PROVINCIAS[i % len(PROVINCIAS)],
            "tipo": TIPOS_TIENDA[i % len(TIPOS_TIENDA)],
            "apertura": apertura.isoformat(),
            "activa": 1 if rng.random() > 0.08 else 0,
        })
    return pd.DataFrame(filas)


def maestro_productos(rng: np.random.Generator, n: int) -> pd.DataFrame:
    filas = []
    for i in range(n):
        categoria = CATEGORIAS[i % len(CATEGORIAS)]
        # ~15% del maestro llega con la categoría mal escrita.
        cat_sucia = str(rng.choice(VARIANTES)) if rng.random() < 0.15 else categoria
        costo = round(float(rng.uniform(1.5, 180.0)), 2)
        margen = float(rng.uniform(1.18, 1.65))
        filas.append({
            "producto_id": f"P{i + 1:04d}",
            "nombre": f"Producto {categoria[:4].upper()}-{i + 1:04d}",
            "categoria": cat_sucia,
            "subcategoria": f"Sub-{(i % 12) + 1:02d}",
            "proveedor": f"Proveedor {chr(65 + i % 20)}",
            "costo": costo,
            "precio": round(costo * margen, 2),
        })
    return pd.DataFrame(filas)


def maestro_clientes(rng: np.random.Generator, n: int) -> pd.DataFrame:
    nombres = ["Ana", "Luis", "María", "Jorge", "Carmen", "Ricardo", "Elena",
               "Mario", "Sofía", "Diego", "Lucía", "Andrés", "Rosa", "Iván"]
    apellidos = ["Pérez", "Gómez", "Rodríguez", "Batista", "Castillo", "Vargas",
                 "Mendoza", "Arosemena", "Quintero", "De León", "Chen", "Singh"]
    filas = []
    for i in range(n):
        email = f"{nombres[i % len(nombres)].lower()}.{apellidos[i % len(apellidos)].lower().replace(' ', '')}{i}@correo.com"
        if rng.random() < 0.08:
            email = ""                      # nulo real del CRM
        elif rng.random() < 0.12:
            email = " " + email.upper() + " "  # mayúsculas y espacios
        alta = date(2020, 1, 1) + timedelta(days=int(rng.integers(0, 2400)))
        filas.append({
            "cliente_id": f"C{i + 1:05d}",
            "nombre": f"{nombres[i % len(nombres)]} {apellidos[i % len(apellidos)]}",
            "email": email,
            "telefono": f"6{int(rng.integers(1000000, 9999999))}",
            "ciudad": PROVINCIAS[i % len(PROVINCIAS)],
            "fecha_alta": alta.isoformat(),
            "segmento": SEGMENTOS[int(rng.integers(0, 4))],
        })
    df = pd.DataFrame(filas)
    # Reenvío del maestro: ~2% de clientes repetidos (el origen reexporta filas).
    repetidos = df.sample(n=max(1, n // 50), random_state=7).copy()
    return pd.concat([df, repetidos], ignore_index=True)


def _tickets(rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Agrupa n líneas en tickets de 1 a 4 líneas."""
    tamanos = []
    restante = n
    while restante > 0:
        k = int(min(rng.integers(1, 5), restante))
        tamanos.append(k)
        restante -= k
    ticket = np.repeat(np.arange(len(tamanos)), tamanos)
    linea = np.concatenate([np.arange(1, k + 1) for k in tamanos])
    return ticket, linea


def ventas_del_mes(rng, mes: date, tiendas, productos, n_clientes, n_lineas) -> pd.DataFrame:
    dias = calendar.monthrange(mes.year, mes.month)[1]
    n = max(5, int(n_lineas * MESES_ESTACIONALIDAD[mes.month] * rng.uniform(0.92, 1.08)))
    fechas = [mes + timedelta(days=int(d)) for d in rng.integers(0, dias, n)]
    pesos_tienda = np.linspace(1.4, 0.6, len(tiendas)) ** 2
    tienda_idx = rng.choice(len(tiendas), n, p=pesos_tienda / pesos_tienda.sum())
    # Popularidad tipo Pareto: pocos productos concentran la venta.
    pesos_prod = 1.0 / np.arange(1, len(productos) + 1) ** 0.7
    pesos_prod = pesos_prod / pesos_prod.sum()
    prod_idx = rng.choice(len(productos), n, p=pesos_prod)
    cantidad = rng.choice([1, 2, 3, 4, 5], n, p=[0.46, 0.25, 0.15, 0.09, 0.05])
    precio = np.round(productos["precio"].to_numpy()[prod_idx] * rng.uniform(0.95, 1.05, n), 2)
    descuento = rng.choice([0.0, 0.05, 0.10, 0.15, 0.20], n, p=[0.55, 0.18, 0.14, 0.09, 0.04])
    total = np.round(cantidad * precio * (1 - descuento), 2)
    ticket, linea = _tickets(rng, n)

    df = pd.DataFrame({
        "venta_id": [f"V{mes:%Y%m}{t + 1:06d}" for t in ticket],
        "linea_id": linea,
        "fecha": [f.isoformat() for f in fechas],
        "tienda_id": tiendas["tienda_id"].to_numpy()[tienda_idx],
        "producto_id": productos["producto_id"].to_numpy()[prod_idx],
        "cliente_id": [f"C{i + 1:05d}" for i in rng.integers(0, n_clientes, n)],
        "cantidad": cantidad,
        "precio_unitario": precio,
        "descuento_pct": descuento,
        "total": total,
        "canal": rng.choice(CANALES, n, p=[0.72, 0.18, 0.10]),
        "metodo_pago": rng.choice(PAGOS, n, p=[0.34, 0.36, 0.20, 0.10]),
    })

    # --- problemas inyectados (al menos 1 de cada tipo por lote) ---
    neg = rng.choice(n, max(1, int(round(n * 0.0015))), replace=False)
    df.loc[neg, "total"] = -df.loc[neg, "total"].abs()

    fut = rng.choice(n, max(1, int(round(n * 0.0005))), replace=False)
    # Fechas futuras de verdad: relativas a hoy, no al lote (si no, un lote
    # viejo + 40 días puede caer en el mes en curso y pasar el filtro).
    hoy = date.today()
    df.loc[fut, "fecha"] = [
        (hoy + timedelta(days=int(d))).isoformat()
        for d in rng.integers(30, 120, len(fut))
    ]

    # Líneas repetidas: el mismo ticket/linea reaparece con otro importe.
    dup = df.sample(n=max(1, int(n * 0.003)), random_state=int(mes.month))
    dup = dup.copy()
    dup["total"] = (dup["total"] * 0.9).round(2)
    df = pd.concat([df, dup], ignore_index=True)
    return df.sample(frac=1.0, random_state=int(mes.month)).reset_index(drop=True)


def inventario_del_mes(rng, mes: date, tiendas, productos) -> pd.DataFrame:
    corte = mes.replace(day=calendar.monthrange(mes.year, mes.month)[1])
    idx = [(t, p) for t in tiendas["tienda_id"] for p in productos["producto_id"]]
    n = len(idx)
    return pd.DataFrame({
        "fecha_corte": corte.isoformat(),
        "tienda_id": [t for t, _ in idx],
        "producto_id": [p for _, p in idx],
        "stock": rng.integers(0, 260, n),
        "stock_minimo": rng.integers(10, 60, n),
    })


def devoluciones_del_mes(rng, mes: date, ventas: pd.DataFrame) -> pd.DataFrame:
    n = max(1, int(len(ventas) * 0.035))
    sel = ventas.sample(n=n, random_state=int(mes.month) + 11).reset_index(drop=True)
    fecha = [(date.fromisoformat(f) + timedelta(days=int(d))).isoformat()
             for f, d in zip(sel["fecha"], rng.integers(0, 8, n))]
    fut = rng.random(n) < 0.002
    if not fut.any():
        fut[rng.integers(0, n)] = True
    fecha = [(date.fromisoformat(f) + timedelta(days=200)).isoformat() if f_ else f
             for f, f_ in zip(fecha, fut)]
    return pd.DataFrame({
        "devolucion_id": [f"D{mes:%Y%m}{i + 1:05d}" for i in range(n)],
        "venta_id": sel["venta_id"],
        "linea_id": sel["linea_id"],
        "fecha": fecha,
        "motivo": rng.choice(MOTIVOS_DEV, n, p=[0.35, 0.20, 0.20, 0.15, 0.10]),
        "cantidad": rng.integers(1, 3, n),
        "monto": np.round(sel["total"].abs() * rng.uniform(0.3, 1.0, n), 2),
    })


def escribir(df: pd.DataFrame, ruta: Path) -> int:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(ruta, index=False, compression="gzip")
    return len(df)


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera lotes mensuales sintéticos")
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--meses", type=int, default=36)
    ap.add_argument("--tiendas", type=int, default=12)
    ap.add_argument("--productos", type=int, default=250)
    ap.add_argument("--clientes", type=int, default=8000)
    ap.add_argument("--ventas-mensual", type=int, default=8300,
                    help="líneas de venta por mes (antes de estacionalidad)")
    ap.add_argument("--hasta", default=None, help="YYYY-MM, último mes a generar")
    ap.add_argument("--salida", default=str(RAW))
    ap.add_argument("--limpio", action="store_true", help="borra data/raw antes de generar")
    args = ap.parse_args()

    salida = Path(args.salida)
    if args.limpio and salida.exists():
        shutil.rmtree(salida)
    rng = np.random.default_rng(args.semilla)

    t0 = pd.Timestamp.now()
    hasta = (date.fromisoformat(args.hasta + "-01") if args.hasta
             else ultimo_mes_completo(date.today()))
    meses = meses_hasta(hasta, args.meses)

    tiendas = maestro_tiendas(rng, args.tiendas)
    productos = maestro_productos(rng, args.productos)
    clientes = maestro_clientes(rng, args.clientes)

    totales = {
        "tiendas": escribir(tiendas, salida / "tiendas" / "tiendas.csv.gz"),
        "productos": escribir(productos, salida / "productos" / "productos.csv.gz"),
        "clientes": escribir(clientes, salida / "clientes" / "clientes.csv.gz"),
        "ventas": 0, "inventario": 0, "devoluciones": 0,
        "ventas_archivos": 0,
    }

    # Reenvío del maestro a mitad del histórico: altas + filas corregidas.
    mitad = meses[len(meses) // 2]
    nuevas = maestro_clientes(np.random.default_rng(args.semilla + 1), max(10, args.clientes // 25))
    nuevas["cliente_id"] = [f"C{int(args.clientes) + i + 1:05d}" for i in range(len(nuevas))]
    corregidas = clientes.sample(n=max(1, len(clientes) // 40), random_state=3).copy()
    corregidas["email"] = corregidas["email"].str.strip().str.lower()
    corregidas["segmento"] = "VIP"
    altas = pd.concat([nuevas, corregidas], ignore_index=True)
    totales["clientes"] += escribir(
        altas, salida / "clientes" / f"clientes_altas_{mitad:%Y-%m}.csv.gz")

    for mes in meses:
        ventas = ventas_del_mes(rng, mes, tiendas, productos, args.clientes, args.ventas_mensual)
        totales["ventas"] += escribir(ventas, salida / "ventas" / f"ventas_{mes:%Y-%m}.csv.gz")
        totales["ventas_archivos"] += 1
        inv = inventario_del_mes(rng, mes, tiendas, productos)
        totales["inventario"] += escribir(inv, salida / "inventario" / f"inventario_{mes:%Y-%m}.csv.gz")
        dev = devoluciones_del_mes(rng, mes, ventas)
        totales["devoluciones"] += escribir(dev, salida / "devoluciones" / f"devoluciones_{mes:%Y-%m}.csv.gz")

    seg = (pd.Timestamp.now() - t0).total_seconds()
    print(f"Generado en {seg:.1f}s -> {salida}")
    print(f"  rango          : {meses[0]:%Y-%m} .. {meses[-1]:%Y-%m} ({len(meses)} meses)")
    print(f"  tiendas        : {totales['tiendas']:,}")
    print(f"  productos      : {totales['productos']:,}")
    print(f"  clientes       : {totales['clientes']:,} filas (incluye duplicados)")
    print(f"  ventas         : {totales['ventas']:,} lineas en {totales['ventas_archivos']} archivos")
    print(f"  inventario     : {totales['inventario']:,}")
    print(f"  devoluciones   : {totales['devoluciones']:,}")


if __name__ == "__main__":
    main()
