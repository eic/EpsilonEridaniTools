#!/usr/bin/env python3
"""Compatibility entrypoint; implementation is pinned through EpsilonEridaniTools."""
import sys
from epsiloneridani_tools.templates import import_shared, run_script

if __name__ == "__main__":
    raise SystemExit(run_script('cancel_bors_candidate.py', sys.argv[1:]))
else:
    implementation = import_shared('cancel_bors_candidate.py', __name__)
    globals().update(vars(implementation))
    sys.modules[__name__] = implementation
