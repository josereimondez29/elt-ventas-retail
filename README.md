# ELT de ventas retail — DuckDB, arquitectura medallón

Pipeline completo para la operación de ventas de una cadena de tiendas en
Panamá: 3 años de historia, 12 sucursales, 250 productos y ~306 mil líneas de
venta. El objetivo no es mover datos, es que el dato que llega al dashboard
tenga linaje, reglas explícitas y pruebas.

Los datos de origen son sintéticos y reproducibles (semilla fija), pero traen
los problemas que trae un POS real: correos nulos, clientes reenviados,
categorías mal escritas, montos negativos y fechas futuras. El pipeline no los
esconde: los separa en una tabla de cuarentena con motivo.

## Arquitectura

```mermaid
flowchart LR
    subgraph RAW["data/raw (CSV gzip por lote mensual)"]
        R1[ventas_YYYY-MM]
        R2[clientes / productos / tiendas]
        R3[inventario / devoluciones]
    end

    subgraph BRONZE["bronze (fuente de la verdad, VARCHAR)"]
        B[(6 tablas + _archivo, _cargado_en, _fila<br/>control en bronze.cargas)]
    end

    subgraph SILVER["silver (tipado, deduplicado)"]
        S1[(tiendas, productos, clientes)]
        S2[(ventas, devoluciones, inventario)]
        S3[(rechazos: cuarentena con motivo)]
    end

    subgraph GOLD["gold (modelos de negocio)"]
        G1[(dim_tienda, dim_producto, dim_cliente)]
        G2[(fct_ventas, fct_devoluciones)]
        G3[(agg_ventas_mes, agg_margen_producto, kpi_cliente_rfm)]
        G4[(vista rechazos)]
    end

    DASH[app/dashboard.py<br/>5 vistas]

    R1 & R2 & R3 --> B
    B --> S1 & S2
    S2 --> S3
    S1 --> G1
    S2 --> G2
    G1 & G2 --> G3
    S3 --> G4
    G1 & G2 & G3 & G4 --> DASH

    ORQ[orquestador<br/>DAG topológico] -. ejecuta .-> BRONZE & SILVER & GOLD
    QC[45 chequeos YAML] -. valida .-> SILVER & GOLD
```

Cada capa se materializa como tablas en `data/warehouse.duckdb`:

- **bronze** es la copia fiel del origen. Todo entra como `VARCHAR` y con tres
  columnas de linaje. Una tabla de control (`bronze.cargas`) guarda el md5 de
  cada archivo: si no cambió, se omite; si cambió, se borran sus filas y se
  recargan.
- **silver** tipa, deduplica y normaliza. Las filas que no cumplen las reglas
  (fecha futura, monto negativo, cantidad inválida, clave incompleta) no se
  borran: pasan a `silver.rechazos` con el motivo y el archivo de origen.
- **gold** son los modelos de negocio. Solo esta capa consume el dashboard.

## Modelo de datos

Grano declarado en la cabecera de cada archivo SQL (`-- grano:`), que es la
misma cabecera de la que el orquestador lee las dependencias.

| Capa | Objeto | Grano | Depende de |
|---|---|---|---|
| bronze | `ventas` | una línea cruda del origen (varchar) | `data/raw/ventas/*.csv.gz` |
| bronze | `devoluciones` | una devolución cruda | `data/raw/devoluciones/*.csv.gz` |
| bronze | `inventario` | un producto/tienda en un corte | `data/raw/inventario/*.csv.gz` |
| bronze | `clientes` | una fila del maestro (con duplicados) | `data/raw/clientes/*.csv.gz` |
| bronze | `productos` | una fila del maestro | `data/raw/productos/*.csv.gz` |
| bronze | `tiendas` | una fila del maestro | `data/raw/tiendas/*.csv.gz` |
| silver | `tiendas` | una tienda | `bronze.tiendas` |
| silver | `productos` | un producto, categoría normalizada | `bronze.productos` |
| silver | `clientes` | un cliente, correo normalizado | `bronze.clientes` |
| silver | `stg_ventas` | una línea (última versión) + motivo de rechazo | `bronze.ventas` |
| silver | `ventas` | una línea válida | `silver.stg_ventas` |
| silver | `stg_devoluciones` | una devolución + motivo de rechazo | `bronze.devoluciones` |
| silver | `devoluciones` | una devolución válida | `silver.stg_devoluciones` |
| silver | `rechazos` | una fila rechazada por motivo | `stg_ventas`, `stg_devoluciones` |
| silver | `inventario` | corte + tienda + producto | `bronze.inventario` |
| gold | `dim_tienda` | una tienda | `silver.tiendas` |
| gold | `dim_producto` | un producto, con margen unitario | `silver.productos` |
| gold | `dim_cliente` | un cliente | `silver.clientes` |
| gold | `fct_ventas` | una línea de venta, con costo y margen | `silver.ventas`, 3 dims |
| gold | `fct_devoluciones` | una devolución, con tienda y producto | `silver.devoluciones`, `fct_ventas` |
| gold | `agg_ventas_mes` | mes + tienda | `fct_ventas` |
| gold | `agg_margen_producto` | producto | `fct_ventas`, `dim_producto` |
| gold | `kpi_cliente_rfm` | cliente con al menos una compra | `fct_ventas`, `dim_cliente` |
| gold | `rechazos` (vista) | fila rechazada por motivo | `silver.rechazos` |

Las dimensiones no se numeran con surrogate keys a propósito: las claves
naturales (`T001`, `P0042`, `C00001`) son estables, legibles y ya vienen del
origen. Agregar un hash no compraría nada en este volumen.

## Cómo correr

```bash
make install   # dependencias (duckdb, pandas, streamlit, plotly, pyyaml, pytest)
make datos     # genera data/raw: 36 lotes mensuales, ~307k líneas de venta
make etl       # bronze -> silver -> gold, ~20 s en frío
```

Opcionales:

```bash
make calidad     # 45 chequeos; sale con código 1 si alguno falla
make dashboard   # http://localhost:8501
make test        # 36 pruebas sobre una base temporal
make todo        # datos + etl + calidad + test
```

El Makefile detecta el intérprete con `PY` (por defecto
`/home/raspberrypi/portfolio/.venv/bin/python` si existe, si no `python3`);
se puede sobrescribir: `make etl PY=python3.12`.

### Orquestador

```bash
python -m src.orquestador                      # pipeline completo
python -m src.orquestador --desde silver       # silver + gold (bronze intacto)
python -m src.orquestador --solo gold.fct_ventas
python -m src.orquestador --backfill 2025-06   # recarga los lotes de ese mes y reconstruye
```

El DAG no está en un archivo aparte: se lee de la cabecera de cada modelo y de
`config/dag.yaml` para bronze. Si un modelo declara una dependencia que no
existe, o si hay un ciclo, el proceso corta con código 2 y dice cuál es el
problema, en vez de ejecutar en un orden arbitrario. Cada corrida queda en
`meta.ejecuciones` con nodo, capa, filas, duración y estado.

`--backfill` es el caso de uso real de una corrección: se fuerza la recarga de
los archivos de ese mes (`ventas`, `devoluciones`, `inventario`) y se
reconstruye silver/gold. Como silver y gold son deterministas, el resultado es
el mismo si se corre una o tres veces.

## Idempotencia, en concreto

- **Bronze**: la unidad de trabajo es el archivo. `bronze.cargas` guarda
  `archivo -> md5`. Si el md5 no cambió, se omite sin leerlo; si cambió, se
  borra lo cargado desde ese archivo y se reinserta. Reejecutar el pipeline no
  duplica nada, y corregir un archivo en el origen se propaga solo.
- **Silver y gold**: `CREATE OR REPLACE TABLE ... AS SELECT`. Se reconstruyen
  completos a partir de bronze, con reglas deterministas (deduplicación por
  `_cargado_en DESC, _fila DESC`). Dos corridas seguidas producen exactamente
  las mismas filas y las mismas sumas.

```text
$ make etl   # segunda corrida seguida
run 20261211T102759 ok en 7.0s | bronze: 434,936 filas | silver: 750,752 filas | gold: 334,336 filas
$ diff antes.txt despues.txt    # huella de las 9 tablas gold
IDENTICO: las filas y sumas de gold no cambian
```

La primera corrida tarda ~20 s porque parsea 36 lotes comprimidos; la segunda
tarda ~7 s porque bronze no se toca y solo se reconstruyen las capas
analíticas.

## Decisiones

**Por qué DuckDB y no Postgres o Spark.** El proyecto tiene que clonarse y
correr en una máquina sin servidor de base de datos. DuckDB es columnar,
lee CSV gzip y Parquet sin staging, y su SQL cubre ventanas, `TRY_CAST`,
`regexp_matches` y `ntile`, que es todo lo que necesitan los modelos. No hay
contenedor, ni usuario, ni puerto que explicar. Para este volumen (300k filas,
~80 MB) resolver el análisis en un archivo es más rápido que orquestar un
clúster.

**Por qué medallón.** Cada capa responde una pregunta distinta. Bronze: ¿qué
llegó, cuándo y desde qué archivo? Silver: ¿qué es válido y qué se rechazó, y
por qué? Gold: ¿cómo se calcula el margen y el RFM? Mezclar esas tres en una
sola capa hace que un cambio de regla de negocio obligue a tocar la carga, y
que un dato sucio rompa el dashboard sin dejar rastro. La separación también
permite reconstruir gold sin volver a leer el origen.

**Por qué idempotencia.** Un pipeline que solo se puede correr una vez no es
operable: cualquier reintento duplica ventas y el KPI miente. La regla acá es
simple y verificable: reejecutar produce el mismo resultado, y hay pruebas que
lo comprueban (bronze con doble carga, gold con doble corrida, backfill contra
la huella original).

**Por qué incremental en bronze y reconstrucción en silver/gold.** Bronze es
la capa que crece sin límite y donde el archivo es la unidad natural de carga.
Silver y gold son transformaciones puras: reconstruirlas es más barato y mucho
menos propenso a errores que mantener un merge manual, y a este volumen toma
menos de dos segundos. La limitación está anotada abajo.

**Por qué cuarentena en vez de descartar.** Un `WHERE fecha <= current_date`
silencioso esconde el problema y el negocio nunca se entera de que su POS tiene
relojes mal. `silver.rechazos` guarda motivo, clave, detalle y archivo; la
vista `gold.rechazos` la expone para que el dashboard muestre qué se está
cayendo.

**Por qué dependencias en la cabecera del SQL.** Una lista de dependencias en
un YAML separado se desincroniza en cuanto alguien renombra una tabla. Si la
cabecera del modelo es la fuente del DAG, no hay dos verdades: el modelo y su
lugar en el grafo se editan en el mismo archivo.

## Calidad de datos

45 chequeos declarativos en `config/calidad.yaml`. El runner traduce cada
entrada a una consulta que cuenta filas malas; si el conteo es mayor que cero,
el chequeo falla, imprime hasta tres filas de muestra y el proceso termina con
código 1. El reporte completo queda en `meta.calidad`.

| id | tabla | tipo | regla | severidad |
|---|---|---|---|---|
| B01 | `bronze.ventas` | no_vacio | con filas | critica |
| B02 | `bronze.clientes` | no_vacio | con filas | critica |
| B03 | `bronze.ventas` | no_nulos | sin nulos (venta_id, fecha, tienda_id, producto_id, cliente_id) | alta |
| B04 | `bronze.cargas` | unicidad | única (archivo) | critica |
| B05 | `bronze.cargas` | no_vacio | con filas | alta |
| S01 | `silver.clientes` | unicidad | única (cliente_id) | critica |
| S02 | `silver.productos` | unicidad | única (producto_id) | critica |
| S03 | `silver.tiendas` | unicidad | única (tienda_id) | critica |
| S04 | `silver.ventas` | unicidad | única (venta_id, linea_id) | critica |
| S05 | `silver.ventas` | no_nulos | sin nulos (venta_id, linea_id, fecha, tienda_id, producto_id, cliente_id, total) | critica |
| S06 | `silver.ventas` | rango | total >= 0 | alta |
| S07 | `silver.ventas` | rango | cantidad >= 1 | alta |
| S08 | `silver.productos` | aceptados | categoria en catálogo (8) | alta |
| S09 | `silver.ventas` | integridad | tienda_id → silver.tiendas.tienda_id | critica |
| S10 | `silver.ventas` | integridad | producto_id → silver.productos.producto_id | critica |
| S11 | `silver.ventas` | integridad | cliente_id → silver.clientes.cliente_id | critica |
| S12 | `silver.ventas` | fecha_no_futura | fecha <= hoy | alta |
| S13 | `silver.devoluciones` | fecha_no_futura | fecha <= hoy | alta |
| S14 | `silver.inventario` | unicidad | única (fecha_corte, tienda_id, producto_id) | alta |
| S15 | `silver.clientes` | no_nulos | sin nulos (cliente_id, nombre) | media |
| S16 | `silver.devoluciones` | aceptados | motivo en catálogo (5) | media |
| G01 | `gold.dim_tienda` | unicidad | única (tienda_id) | critica |
| G02 | `gold.dim_producto` | unicidad | única (producto_id) | critica |
| G03 | `gold.dim_cliente` | unicidad | única (cliente_id) | critica |
| G04 | `gold.fct_ventas` | unicidad | única (venta_id, linea_id) | critica |
| G05 | `gold.fct_ventas` | no_nulos | sin nulos (venta_id, fecha, tienda_id, producto_id, cliente_id, total, margen) | critica |
| G06 | `gold.fct_ventas` | rango | total >= 0 | alta |
| G07 | `gold.fct_ventas` | rango | cantidad >= 1 | alta |
| G08 | `gold.fct_ventas` | integridad | tienda_id → gold.dim_tienda.tienda_id | critica |
| G09 | `gold.fct_ventas` | integridad | producto_id → gold.dim_producto.producto_id | critica |
| G10 | `gold.fct_ventas` | integridad | cliente_id → gold.dim_cliente.cliente_id | critica |
| G11 | `gold.fct_devoluciones` | integridad | venta_id → gold.fct_ventas.venta_id | alta |
| G12 | `gold.fct_devoluciones` | integridad | tienda_id → gold.dim_tienda.tienda_id | alta |
| G13 | `gold.fct_ventas` | frescura | última fecha con <= 60 días | critica |
| G14 | `gold.fct_ventas` | volumen | variación mensual <= 60% y sin meses faltantes | alta |
| G15 | `gold.fct_ventas` | no_vacio | con filas | critica |
| G16 | `gold.kpi_cliente_rfm` | unicidad | única (cliente_id) | critica |
| G17 | `gold.kpi_cliente_rfm` | rango | monetario >= 0 | alta |
| G18 | `gold.kpi_cliente_rfm` | rango | r_score entre 1 y 5 | alta |
| G19 | `gold.kpi_cliente_rfm` | rango | f_score entre 1 y 5 | alta |
| G20 | `gold.kpi_cliente_rfm` | rango | m_score entre 1 y 5 | alta |
| G21 | `gold.kpi_cliente_rfm` | aceptados | segmento_rfm en catálogo (6) | media |
| G22 | `gold.agg_ventas_mes` | unicidad | única (anio_mes, tienda_id) | alta |
| G23 | `gold.agg_ventas_mes` | rango | total >= 0 | media |
| G24 | `gold.agg_margen_producto` | rango | margen_pct entre -1 y 1 | media |

## Pruebas

36 pruebas sobre una base temporal que se genera y carga desde cero
(`tests/conftest.py`, ~25 s en total). Cubren:

- generador determinista (misma semilla, mismos bytes), y que los problemas
  inyectados existen;
- bronze idempotente y recarga de un archivo modificado sin duplicar;
- deduplicación de clientes, normalización de categorías y cuarentena de
  fechas futuras y montos negativos con el conteo exacto contra el origen;
- orden topológico del DAG, detección de ciclo y de dependencia inexistente;
- idempotencia de gold y backfill contra la huella de las 9 tablas;
- calidad: base limpia pasa, y cada corrupción inyectada (nulo, duplicado,
  huérfano, caída de volumen, mes faltante) hace fallar el chequeo correcto.

```text
$ make test
36 passed in 24.53s
```

## Verificación (salida real)

```text
$ make datos
Generado en 17.5s -> /home/raspberrypi/portfolio/elt-ventas-retail/data/raw
  rango          : 2023-12 .. 2026-11 (36 meses)
  tiendas        : 12
  productos      : 250
  clientes       : 8,690 filas (incluye duplicados)
  ventas         : 307,251 lineas en 36 archivos
  inventario     : 108,000
  devoluciones   : 10,733

$ make etl
ELT ventas retail | run 20261211T102720 | modo: completo
modelo                             filas        ms  detalle
------------------------------------------------------------------------------
bronze.clientes                    8,690       365  2 archivos nuevos, 0 sin cambios
bronze.devoluciones               10,733      3551  36 archivos nuevos, 0 sin cambios
bronze.inventario                108,000      3647  36 archivos nuevos, 0 sin cambios
bronze.productos                     250        68  1 archivos nuevos, 0 sin cambios
bronze.tiendas                        12        52  1 archivos nuevos, 0 sin cambios
bronze.ventas                    307,251      7516  36 archivos nuevos, 0 sin cambios
silver.clientes                    8,326        56
silver.inventario                108,000       757
silver.productos                     250        24
silver.stg_devoluciones           10,733        61
silver.devoluciones               10,722        23
silver.stg_ventas                306,349      1356
silver.rechazos                      618        56
silver.tiendas                        12        26
silver.ventas                    305,742       760
gold.dim_cliente                   8,326        51
gold.dim_producto                    250        16
gold.dim_tienda                       12        12
gold.fct_ventas                  305,742      1026
gold.agg_margen_producto             250        41
gold.agg_ventas_mes                  432       176
gold.fct_devoluciones             10,706        98
gold.kpi_cliente_rfm               8,000       266
gold.rechazos                        618         7
------------------------------------------------------------------------------
run 20261211T102720 ok en 20.3s | bronze: 434,936 filas | silver: 750,752 filas | gold: 334,336 filas

$ make calidad
Calidad | run 20261211T102815 | 45 chequeos
...
45 OK / 0 FAIL  (reporte en meta.calidad)
```

Conteo por capa (el total de cada capa suma sus tablas, no es un conteo
único): bronze 434,936 filas; silver 750,752; gold 334,336. Las 305,742 líneas
de `gold.fct_ventas` salen de 307,251 crudas: 902 líneas repetidas que la
deduplicación resolvió y 607 que fueron a cuarentena (458 montos negativos y
149 fechas futuras).

## Limitaciones honestas

- **Silver y gold se reconstruyen completos.** A 300k filas es la decisión
  correcta (menos código, cero riesgo de merge inconsistente), pero no escala
  a cientos de millones sin particionar por mes y hacer `MERGE` incremental.
  El orquestador ya ejecuta por capas; agregar particiones es el siguiente
  paso natural.
- **Bronze guarda todo como `VARCHAR`.** Tolera cambios de esquema del origen
  sin romper la carga, pero se paga en cada lectura de silver. Con un contrato
  de datos estable convendría tipar en la carga.
- **Un solo escritor.** DuckDB permite múltiples lectores (`read_only`) pero
  un solo proceso de escritura. El dashboard abre en modo lectura y no bloquea
  al ETL, pero no hay concurrencia de escritores ni orquestación distribuida.
- **Sin scheduler.** El orquestador ejecuta, no programa. En producción lo
  llamaría un `systemd timer` o cron con `make etl`.
- **Backfill por lote, no por fila.** Un backfill reprocesa el mes completo.
  No hay CDC ni detección de cambios a nivel de registro.
- **Huérfanos en gold.** Una venta que apunte a un producto o cliente
  inexistente se cae en el `JOIN` de `fct_ventas`: no se pierde de vista porque
  los chequeos de integridad de silver la marcan como huérfana antes, pero no
  hay cuarentena específica de huérfanos en gold.
- **Datos sintéticos.** La distribución imita una cadena real (Pareto en
  productos, estacionalidad de diciembre, 10% de clientes sin correo), pero no
  es un benchmark de demanda. La semilla es fija para que el resultado sea
  reproducible.
- **Frescura atada al calendario.** El umbral de 60 días asume que el origen
  publica el mes cerrado. Con fuentes de distinta latencia hay que mover ese
  umbral a configuración por tabla.

## Estructura

```text
elt-ventas-retail/
├── app/dashboard.py           5 vistas, solo lee gold
├── config/
│   ├── dag.yaml               tablas de la capa bronze
│   └── calidad.yaml           45 chequeos declarativos
├── models/
│   ├── silver/*.sql           9 modelos (incluye staging y cuarentena)
│   └── gold/*.sql             8 modelos + 1 vista
├── scripts/generar_datos.py   generador determinista, lotes mensuales
├── src/
│   ├── db.py                  conexión, bootstrap de esquemas
│   ├── bronze.py              carga por archivo con control md5
│   ├── orquestador.py         DAG, orden topológico, CLI
│   └── calidad.py             runner de chequeos
├── tests/                     conftest + 5 módulos, 36 pruebas
├── data/                      data/raw (git-ignored) y warehouse.duckdb
├── Makefile
├── requirements.txt
└── pytest.ini
```

## Autor

Jose Reimondez — GB Automations (Panamá)
