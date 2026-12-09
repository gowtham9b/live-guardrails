#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/experiments"
export MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mpl}"
PY="${PYTHON:-python}"
"$PY" calibrate.py
"$PY" run_main.py
"$PY" run_checker_eval.py > /dev/null
"$PY" run_multiagent.py
"$PY" run_sweeps.py
"$PY" run_exploratory_inflight.py
"$PY" analyze.py > /dev/null
echo "done: see results/SUMMARY.md"
