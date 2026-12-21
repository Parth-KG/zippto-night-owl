PY = .venv/bin/python

.PHONY: setup data clean answers test

setup:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt

data:
	$(PY) src/fetch_data.py

clean:
	$(PY) src/clean.py

answers:
	$(PY) src/answers.py

test:
	$(PY) -m pytest -q tests
