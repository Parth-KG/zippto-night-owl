PY = .venv/bin/python

.PHONY: setup data clean economics experiment dashboard-data dashboard answers memo report test

setup:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt

data:
	$(PY) src/fetch_data.py

clean:
	$(PY) src/clean.py

economics:
	$(PY) src/economics.py

experiment:
	$(PY) src/experiment.py

dashboard-data:
	$(PY) src/dashboard_data.py

dashboard:
	$(PY) -m streamlit run app/streamlit_app.py

answers:
	$(PY) src/answers.py

memo:
	$(PY) src/memo.py

report:
	$(PY) src/report.py

test:
	$(PY) -m pytest -q tests
