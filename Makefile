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

.PHONY: setup test data-status audit defense sprint3 sprint4 track-d plots mcp all clean

setup:
	$(UV) venv --python $(PYTHON_VERSION) .venv && $(UV) pip install --python $(VENV_PYTHON) -e ".[dev]"

test:
	PYTHONPATH=. $(PYTHON) -m unittest discover -s tests -p "test_*.py" -v

data-status:
	PYTHONPATH=. $(PYTHON) data/fetch_open_data.py --status

# Runs grounded Z_bus EV hub split, 8,760 h DE thermal/FCA audit, and AU vs. DE cross-grid check.
audit:
	@echo "[audit] Running Z_bus split, 8,760 h DE thermal/FCA, and AU vs. DE cross-grid audits..."
	PYTHONPATH=. $(PYTHON) -m pipeline.ev_hub_split_audit
	PYTHONPATH=. $(PYTHON) -m pipeline.ev_trafo_thermal_fca_audit
	PYTHONPATH=. $(PYTHON) -m pipeline.cross_grid_replication_audit

defense:
	@echo "[defense] Running Reviewer-Defense Sprints 1 & 2 (Q1-Q3, Q6-Q10, Q27)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.reviewer_defense_sprints12

sprint3:
	@echo "[sprint3] Running Sprint 3 Policy, Carbon & Economic Sensitivity (Q11, Q15, Q20, Q26, Q28)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.sprint3_policy_carbon_foresight

sprint4:
	@echo "[sprint4] Running Sprint 4 3-Phase Asymmetry, Freight Mobility & IV-N4SID (Q5, Q19, Q21, Q22)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.sprint4_unbalanced_mobility_n4sid

track-d:
	@echo "[track-d] Running Track D Pre-HIL LVRT & MaDIoT 3.0 Time-Domain DAE (Q4, Q23, Q24)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.track_d_dynamic_emt_cyber_audit

plots:
	@echo "[plots] Generating narrative publication charts in results/figures/..."
	PYTHONPATH=. $(PYTHON) scripts/plot_publication_figures.py

mcp:
	PYTHONPATH=. $(PYTHON) -m mcp_server.server

all: audit defense sprint3 sprint4 track-d plots test

clean:
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	rm -rf .pytest_cache .mypy_cache .ruff_cache build dist *.egg-info results/*.tmp
