# Lore — developer tasks. Every target works from the repository root.
# On Windows the virtualenv lives in .venv/Scripts (python.exe); POSIX uses .venv/bin/python.
PY := $(firstword $(wildcard .venv/bin/python .venv/Scripts/python.exe) python)

.PHONY: install lint types test check demo assets smoke clean

install:
	-$(PY) -m pip install -e ".[dev,collect]"
	-@if [ ! -f ".venv/bin/python" ] && [ ! -f ".venv/Scripts/python.exe" ]; then $(PY) -m pip install -e ".[dev]"; fi

lint:
	$(PY) -m ruff check src tests tools
	$(PY) -m ruff format --check src tests tools

types:
	$(PY) -m mypy src/lore

test:
	$(PY) -m pytest --cov=lore --cov-report=term-missing

check: lint types test

demo:
	$(PY) -m lore demo --days 120 --seed 7 --out ./demo-data

assets:
	$(PY) tools/make_assets.py

smoke:
	$(PY) tools/platform_smoke.py

clean:
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
	find src tests -name "__pycache__" -type d -prune -exec rm -rf {} +
