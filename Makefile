.PHONY: install data api web test lint demo reset

ifeq ($(OS),Windows_NT)
	VENV_BIN := backend/.venv/Scripts
	PYTHON := $(VENV_BIN)/python.exe
	PIP := $(VENV_BIN)/pip.exe
	UVICORN := $(VENV_BIN)/uvicorn.exe
	PYTEST := $(VENV_BIN)/pytest.exe
	RUFF := $(VENV_BIN)/ruff.exe
else
	VENV_BIN := backend/.venv/bin
	PYTHON := $(VENV_BIN)/python
	PIP := $(VENV_BIN)/pip
	UVICORN := $(VENV_BIN)/uvicorn
	PYTEST := $(VENV_BIN)/pytest
	RUFF := $(VENV_BIN)/ruff
endif

SYS_PYTHON ?= python

install:
	@if [ ! -d backend/.venv ]; then $(SYS_PYTHON) -m venv backend/.venv; fi
	$(PIP) install -r backend/requirements.txt
	@if [ -f frontend/package.json ]; then cd frontend && npm install; fi

data:
	$(PYTHON) backend/scripts/generate_mock_data.py

api:
	cd backend && $(abspath $(UVICORN)) main:app --reload --port 8000

web:
	cd frontend && npm run dev

test:
	@$(PYTEST) backend/tests -q; rc=$$?; if [ $$rc -eq 5 ]; then exit 0; else exit $$rc; fi

lint:
	$(RUFF) check --select E,F,I,UP,B,SIM,RUF --line-length 100 backend
	@if [ -f frontend/tsconfig.json ]; then cd frontend && npx tsc --noEmit; fi

demo:
	@if [ ! -f data/cur/cur_export.parquet ]; then $(PYTHON) backend/scripts/generate_mock_data.py; fi
	@echo "Starting API on http://localhost:8000 and Web on http://localhost:3000"
	@(cd backend && $(abspath $(UVICORN)) main:app --port 8000) & \
		API_PID=$$!; \
		sleep 2; \
		curl -s -X POST http://localhost:8000/api/v1/ingest/run > /dev/null || true; \
		if [ -f backend/scripts/seed_decisions.py ]; then $(PYTHON) backend/scripts/seed_decisions.py; fi; \
		(cd frontend && npm run dev) & \
		WEB_PID=$$!; \
		echo "API: http://localhost:8000/docs"; \
		echo "Web: http://localhost:3000"; \
		wait $$API_PID $$WEB_PID

reset:
	@test "$(CONFIRM)" = "1" || (echo "Refusing to reset without CONFIRM=1"; exit 1)
	rm -rf data state/*.db state/*.db-journal
