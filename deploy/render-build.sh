#!/usr/bin/env bash
# Build step on Render: install, build the web app and train the models once, so that each start is quick.
set -euo pipefail
command -v uv >/dev/null || pip install --quiet uv
uv sync --no-dev --frozen
npm --prefix web ci --silent
npm --prefix web run build
.venv/bin/python -m nivas.trained
# Make the sign-in and alert keys now, so a restart does not sign visitors out or stop their alerts
.venv/bin/python -c "import nivas.server; from nivas.push import Push; Push(None)"
