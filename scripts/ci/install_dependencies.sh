#!/usr/bin/env bash
# Install only the locked CI packages; never resolve new remote dependencies.
set -euo pipefail
case "${1:-none}" in
  none) ;;
  pylint|coverage) ;;
  *) echo "::error::Unknown CI dependency group"; exit 1 ;;
esac
python -m pip install --only-binary=:all: --no-deps pip==26.3.1
python -m pip install --only-binary=:all: --no-deps -r .github/requirements-ci.txt
case "${1:-none}" in
  pylint) python -m pip install --only-binary=:all: --no-deps -r .github/requirements-ci-pylint.txt ;;
  coverage) python -m pip install --only-binary=:all: --no-deps -r .github/requirements-ci-coverage.txt ;;
esac
# Offline verification only: detect an application requirement that is not
# satisfied by the installed lock without downloading or installing anything.
python -m pip install --dry-run --no-index --only-binary=:all: -r requirements.txt
python -m pip check
