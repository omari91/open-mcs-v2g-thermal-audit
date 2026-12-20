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

.PHONY: setup test data-status hosting thermal replication sensitivity economics sysid dynamics blind-stiffness vpp-fusion plots mcp all clean

setup:
	$(UV) venv --python $(PYTHON_VERSION) .venv && $(UV) pip install --python $(VENV_PYTHON) -e ".[dev]"

test:
	PYTHONPATH=. $(PYTHON) -m unittest discover -s tests -p "test_*.py" -v

data-status:
	PYTHONPATH=. $(PYTHON) data/fetch_open_data.py --status

# 1. Grounded Z_bus EV/MCS hub split & Layer 1/2 Q(V) validation.
hosting:
	@echo "[hosting] Running Z_bus split and Layer 1/2 hosting validation..."
	PYTHONPATH=. $(PYTHON) -m pipeline.zbus_hosting_audit

# 2. 8,760 h DE IEC 60076-7 thermal, heatwave, FCA & PCC M&V audit.
thermal:
	@echo "[thermal] Running 8,760 h DE IEC 60076-7 thermal/FCA/M&V audit..."
	PYTHONPATH=. $(PYTHON) -m pipeline.thermal_fca_audit

# 3. AU (egrimod-nem/AEMO) vs. DE (SimBench) cross-grid replication.
replication:
	@echo "[replication] Running AU vs. DE cross-grid replication audit..."
	PYTHONPATH=. $(PYTHON) -m pipeline.cross_grid_nem_audit

# 4. Physics, cooling-failure, gradient, tropical-night & equal-K sensitivity suite (Q1-Q3, Q6-Q10, Q27).
sensitivity:
	@echo "[sensitivity] Running physics & thermal ablation suite (Q1-Q3, Q6-Q10, Q27)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.sensitivity_ablation_audit

# 5. Policy, foresight gap, LMCE carbon proxy & capped-life CRF economics (Q11, Q15, Q20, Q26, Q28).
economics:
	@echo "[economics] Running policy, carbon proxy & CRF economics suite (Q11, Q15, Q20, Q26, Q28)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.policy_carbon_economics

# 6. Three-phase unbalance, stochastic freight V2G & closed-loop IV-N4SID/OCPP control (Q5, Q19, Q21, Q22).
sysid:
	@echo "[sysid] Running 3-phase asymmetry, freight V2G & IV-N4SID/OCPP suite (Q5, Q19, Q21, Q22)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.unbalanced_mobility_sysid

# 7. Reduced-order positive-sequence DAE pre-HIL LVRT & MaDIoT 3.0 screening (Q4, Q23, Q24).
dynamics:
	@echo "[dynamics] Running pre-HIL DAE LVRT & MaDIoT 3.0 screening (Q4, Q23, Q24)..."
	PYTHONPATH=. $(PYTHON) -m pipeline.dae_dynamics_cyber_screen

# 8. Anchor Bet 2: Protocol-coupled blind [P, Q, V] stiffness estimator across ISO 15118-20 / OCPP 2.1.
blind-stiffness:
	@echo "[blind-stiffness] Running Anchor Bet 2 Zenodo/CIGRE/SimBench blind stiffness audit..."
	PYTHONPATH=. $(PYTHON) -m pipeline.protocol_blind_stiffness

# 9. Years 2-4 selective fusion: multi-site VPP herd-shock, MaDIoT 3.0, geospatial bridge & E3 HIL manifest.
vpp-fusion:
	@echo "[vpp-fusion] Running multi-site VPP herd-shock fusion & E3 HIL manifest..."
	PYTHONPATH=. $(PYTHON) -m pipeline.vpp_herd_shock_fusion

plots:
	@echo "[plots] Generating narrative publication charts in results/figures/..."
	PYTHONPATH=. $(PYTHON) scripts/plot_publication_figures.py

mcp:
	PYTHONPATH=. $(PYTHON) -m mcp_server.server

all: hosting thermal replication sensitivity economics sysid dynamics blind-stiffness vpp-fusion plots test

clean:
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	rm -rf .pytest_cache .mypy_cache .ruff_cache build dist *.egg-info results/*.tmp
