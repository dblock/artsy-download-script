.PHONY: env download test lint

env:
	python3 -m venv env
	env/bin/pip install -r requirements-dev.txt

download:
	env/bin/python download.py $(URL)

test:
	env/bin/pytest

lint:
	env/bin/ruff check .
	env/bin/ruff format --check .
