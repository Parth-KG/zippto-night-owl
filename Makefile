PY = .venv/bin/python

.PHONY: setup data clean economics answers test

setup:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt

data:
	$(PY) src/fetch_data.py

clean:
	$(PY) src/clean.py

economics:
	$(PY) src/economics.py

answers:
	$(PY) src/answers.py

test:
	$(PY) -m pytest -q tests
