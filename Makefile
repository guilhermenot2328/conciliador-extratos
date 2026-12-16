.PHONY: install demo app test data

install:
	python -m pip install -r requirements.txt

data:
	python scripts/generate_sample_data.py

demo:
	rm -f conciliacao.db
	python -m conciliador --extrato data/sample/extrato_novembro_2026.csv \
	  --faturas data/sample/faturas.csv --saft data/sample/saft_vendas_2026-11.xml \
	  --cliente "Pastelaria Aurora, Lda." --periodo "novembro 2026" --db conciliacao.db

app: demo
	streamlit run app.py -- --db conciliacao.db

test:
	python -m pytest -q
