.PHONY: run migrate seed seed-prod reset-data clear-data test lint

run:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

migrate:
	alembic upgrade head

seed:
	python -m scripts.seed

seed-prod:
	python scripts/seed_production.py

reset-data:
	python -m scripts.reset_data --yes

clear-data:
	python scripts/clear_data.py --yes

test:
	pytest

lint:
	ruff check app tests scripts
