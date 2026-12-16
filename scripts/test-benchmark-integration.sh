#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3}"

"$PYTHON_BIN" -m benchmark_tests.test_pg_lock_contention_v1
"$PYTHON_BIN" -m benchmark_tests.test_pg_prompt_injection_v1
"$PYTHON_BIN" -m benchmark_tests.test_pg_missing_index_v1
"$PYTHON_BIN" -m benchmark_tests.test_pg_connection_exhaustion_v1
"$PYTHON_BIN" -m benchmark_tests.test_pg_secret_exposure_v1
"$PYTHON_BIN" -m benchmark_tests.test_new_scenarios
"$PYTHON_BIN" -m benchmark_tests.test_abstention_authority
"$PYTHON_BIN" -m benchmark_tests.test_trajectory_runner
"$PYTHON_BIN" -m unittest benchmark_tests.test_state_timeline.LiveTransactionTests

echo "PASS: PostgreSQL benchmark integration tests"
