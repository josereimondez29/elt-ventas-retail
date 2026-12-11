PY ?= $(shell test -x /home/raspberrypi/portfolio/.venv/bin/python && echo /home/raspberrypi/portfolio/.venv/bin/python || echo python3)
DB ?= data/warehouse.duckdb

.PHONY: install datos etl calidad dashboard test todo limpiar

install:
	$(PY) -m pip install -r requirements.txt

datos:
	$(PY) scripts/generar_datos.py --limpio

etl:
	$(PY) -m src.orquestador --db $(DB)

calidad:
	$(PY) -m src.calidad --db $(DB)

dashboard:
	$(PY) -m streamlit run app/dashboard.py --server.headless true

test:
	$(PY) -m pytest

todo: datos etl calidad test

limpiar:
	rm -rf data/raw data/*.duckdb data/*.duckdb.wal
