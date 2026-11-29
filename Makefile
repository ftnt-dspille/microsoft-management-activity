# Test, seed and live targets for microsoft-management-activity-v2.
#   make test                                  offline pytest with a coverage gate (no tenant, no box)
#   make seed INSTANCE=<alias>                 read-only: time windows, a subscription check and one blob URI
#                                              into scratch/seed.json
#   make live INSTANCE=<alias>                 seed, then the live run on one box (instance is required)
# Credentials for the box configuration load from an envrun file (never printed):
#   make live INSTANCE=<alias> LIVE_ENV=~/path/to/.env.m365
# Setup: see README "Setting up a test environment".

VENV ?= .venv
PY ?= python3
PYTHON := $(VENV)/bin/python
PYFSR ?= pyfsr
COV_MIN ?= 80
INSTANCE ?=
LIVE_ENV ?=

ENVRUN := $(if $(LIVE_ENV),envrun $(LIVE_ENV) --,)

.PHONY: setup test seed live

setup: $(VENV)/.installed

$(VENV)/.installed: requirements-dev.txt
	$(PY) -m venv $(VENV)
	$(VENV)/bin/pip install -q -r requirements-dev.txt pytest-cov $(PYFSR)
	@touch $@

test: setup
	$(PYTHON) -m pytest -q --cov=. --cov-config=.coveragerc --cov-report=term --cov-fail-under=$(COV_MIN)

seed: setup
	@test -n "$(INSTANCE)" || { echo "usage: make seed INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(ENVRUN) env PYFSR_INSTANCE=$(INSTANCE) $(PYTHON) tools/seed_management_activity.py --instance $(INSTANCE)

live: setup
	@test -n "$(INSTANCE)" || { echo "usage: make live INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(MAKE) --no-print-directory seed INSTANCE=$(INSTANCE) LIVE_ENV="$(LIVE_ENV)"
	$(ENVRUN) env PYFSR_INSTANCE=$(INSTANCE) $(PYTHON) -m pyfsr.connector_live --instance $(INSTANCE)
