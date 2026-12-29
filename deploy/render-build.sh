#!/usr/bin/env bash
# Build step on Render: install, build the web app and train the models once, so that each start is quick.
set -euo pipefail
command -v uv >/dev/null || pip install --quiet uv
uv sync --no-dev --frozen
npm --prefix web ci --silent
npm --prefix web run build
.venv/bin/python -m nivas.trained
.venv/bin/python -c "import nivas.server"      # makes the sign-in key now, so a restart does not sign visitors out
