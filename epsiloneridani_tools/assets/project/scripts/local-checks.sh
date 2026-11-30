#!/usr/bin/env bash
# Workers already provide the pinned Tools interpreter; standalone checkouts use uvx.
set -euo pipefail
if [ -n "${EPSILONERIDANI_VERIFY_PYTHON:-}" ]; then
  exec "$EPSILONERIDANI_VERIFY_PYTHON" -m epsiloneridani_tools script local_checks.py "$@"
else
  exec uvx --from git+https://github.com/eic/EpsilonEridaniTools@__TOOLS_REF__ epsiloneridani-tools script local_checks.py "$@"
fi
