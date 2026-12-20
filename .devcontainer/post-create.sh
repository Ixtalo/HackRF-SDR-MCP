#!/usr/bin/env bash
set -euo pipefail

if [[ -x ./scripts/setup.sh ]]; then
    ./scripts/setup.sh --client all --skip-tests
elif [[ -f pyproject.toml && -f poetry.lock ]]; then
    poetry install --no-root  # dependencies: must succeed
    poetry install --only-root || echo "WARNING: root package not installed (see above)."
fi
