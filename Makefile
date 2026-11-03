.PHONY: eval-gate test lint run help

help:
	@echo "Available commands:"
	@echo "  make eval-gate   Run evaluation quality gate (fails if thresholds regress)"
	@echo "  make test        Run pytest unit and integration test suite"
	@echo "  make lint        Run flake8 lint checks"
	@echo "  make run         Start FastAPI application on port 8000"

eval-gate:
	python evaluation/run_eval.py --gate

test:
	pytest tests/

lint:
	flake8 app tests --count --select=E9,F63,F7,F82 --show-source --statistics

run:
	python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
