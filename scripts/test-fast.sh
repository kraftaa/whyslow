#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3}"

"$PYTHON_BIN" -m benchmark_tests.test_experiment
"$PYTHON_BIN" -m benchmark_tests.test_trajectory_score
"$PYTHON_BIN" -m benchmark_tests.test_cli_output
"$PYTHON_BIN" -m unittest \
  benchmark_tests.test_state_timeline.StatementClassificationTests \
  benchmark_tests.test_state_timeline.TimelineAnalysisTests

echo "PASS: fast benchmark tests (no Docker or PostgreSQL required)"
