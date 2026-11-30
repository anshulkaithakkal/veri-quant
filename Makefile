PYTHON ?= python3.11
VENV := .venv
BIN := $(VENV)/bin

.PHONY: install data test

$(BIN)/python:
	$(PYTHON) -m venv $(VENV)

install: $(BIN)/python
	$(BIN)/python -m pip install -e '.[dev]'

data:
	$(BIN)/python -m veriquant.data download

test:
	$(BIN)/python -m pytest
