.PHONY: setup test lint format snapshot measurements transform publish site dbt

setup:
	uv sync

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .

snapshot:
	uv run python -m aqcourt.ingest.forecast

measurements:
	uv run --env-file .env python -m aqcourt.ingest.measurements

transform:
	uv run python -m aqcourt.transform.run

publish:
	uv run python -m aqcourt.publish.court

site:
	uv run python -m http.server 8000 --directory web

dbt:
	uv run --group dbt dbt build --project-dir dbt --profiles-dir dbt