#!/bin/sh
# Tests, builds and tries the 32-bit command line. Runs in the container that build.yml starts.
set -e
apt-get update -q
apt-get install -qy binutils ca-certificates
python -m pip install --root-user-action=ignore -r requirements-build-cli.txt pytest
python -m pytest
python packaging/build.py
python packaging/check.py
