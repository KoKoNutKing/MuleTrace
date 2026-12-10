.PHONY: install demo build test test-all eval lint fmt type cov

install:
	uv sync --extra llm

demo:
	uv run streamlit run app/streamlit_app.py

build:
	uv run python scripts/build.py

test:
	uv run pytest -m "not integration and not eval"

test-all:
	uv run pytest -m "not eval"

eval:
	uv run pytest -m eval -v
	uv run python -m muletrace.eval.run

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff check --fix .
	uv run ruff format .

type:
	uv run mypy

cov:
	uv run pytest -m "not eval" --cov --cov-report=term-missing
