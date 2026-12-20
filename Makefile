UV ?= uv
PYTHON_VERSION ?= 3.12
VENV_PYTHON := .venv/bin/python
UV_PYTHON_312 := $(HOME)/.local/share/uv/python/cpython-3.12.13-macos-aarch64-none/bin/python3.12

ifneq ($(wildcard $(VENV_PYTHON)),)
PYTHON := $(VENV_PYTHON)
else ifneq ($(wildcard $(UV_PYTHON_312)),)
PYTHON := $(UV_PYTHON_312)
else
PYTHON := python3
endif

.PHONY: setup test data-status audit plots clean

setup:
	$(UV) venv --python $(PYTHON_VERSION) .venv && $(UV) pip install --python $(VENV_PYTHON) -e ".[dev]"

test:
	PYTHONPATH=. $(PYTHON) -m unittest discover -s tests -p "test_*.py" -v

data-status:
	PYTHONPATH=. $(PYTHON) data/fetch_open_data.py --status

# Note: Full AC Z_bus split and IEC 60076-7 / FCA thermal solvers land in Weeks 2-3.
audit:
	@echo "[audit] Full AC and thermal solvers are scheduled for Weeks 2-3."
	PYTHONPATH=. $(PYTHON) -m pipeline.ev_hub_split_audit
	PYTHONPATH=. $(PYTHON) -m pipeline.ev_trafo_thermal_fca_audit

plots:
	@echo "[plots] Publication plotting scripts in scripts/ are scheduled for Week 4."

clean:
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	rm -rf .pytest_cache .mypy_cache .ruff_cache build dist *.egg-info results/*.tmp
