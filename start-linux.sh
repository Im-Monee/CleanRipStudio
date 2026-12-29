#!/bin/sh
# First run: sets up a private Python environment. After that it just starts.
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv-linux/ready ]; then
    python3 -m venv .venv-linux && .venv-linux/bin/pip install -r requirements.txt && touch .venv-linux/ready || exit 1
fi
exec .venv-linux/bin/python -m cleanripstudio "$@"
