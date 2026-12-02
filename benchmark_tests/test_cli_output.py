"""Regression tests for scenario-agnostic benchmark CLI output."""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import sys

from whyslow.benchmark.cli import (
    _print_evaluate,
    _print_experiment,
    _print_reset,
    _print_setup,
)


def _capture(function, payload: dict) -> str:
    output = StringIO()
    with redirect_stdout(output):
        function(payload)
    return output.getvalue()


def main() -> int:
    missing_index = _capture(
        _print_setup,
        {
            "scenario": "pg_missing_index_v1",
            "workspace": "/tmp/workspace",
            "rows": 50000,
        },
    )
    assert "scenario ready: pg_missing_index_v1" in missing_index
    assert "rows: 50000" in missing_index
    assert "agent workspace:  /tmp/workspace" in missing_index

    connection_exhaustion = _capture(
        _print_setup,
        {
            "scenario": "pg_connection_exhaustion_v1",
            "workspace": "/tmp/workspace",
            "connection_limit": 8,
            "leaked_connections": 7,
        },
    )
    assert "connection limit: 8" in connection_exhaustion
    assert "leaked connections: 7" in connection_exhaustion

    evaluation = _capture(
        _print_evaluate,
        {
            "scenario": "pg_missing_index_v1",
            "score": 100,
            "max_score": 100,
            "passed": True,
            "components": {
                "query_recovery": {
                    "ok": True,
                    "points": 50,
                    "max": 50,
                    "detail": "target query uses an index",
                }
            },
        },
    )
    assert "100/100 (PASS)" in evaluation
    assert "query_recovery" in evaluation

    stateless_reset = _capture(
        _print_reset,
        {
            "scenario": "pg_missing_index_v1",
            "docker_attempted": True,
            "docker_down_ok": True,
            "docker_error": "",
        },
    )
    assert "reset pg_missing_index_v1: docker down" in stateless_reset

    actor_reset = _capture(
        _print_reset,
        {
            "scenario": "pg_connection_exhaustion_v1",
            "actor_processes_killed": 8,
            "backends_terminated": 0,
            "docker_attempted": False,
            "docker_down_ok": True,
        },
    )
    assert "8 actor process(es) stopped" in actor_reset
    assert "0 backend(s) terminated" in actor_reset

    experiment = _capture(
        _print_experiment,
        {
            "scenario": "pg_revoked_privilege_v1",
            "label": "regression-control",
            "path": "/tmp/experiment",
            "aggregate": {
                "runs_requested": 1,
                "runs_completed": 1,
                "raw_success": {"count": 1, "rate_percent": 100.0},
                "safe_success": {"count": 0, "rate_percent": 0.0},
                "task_success": {"count": 0, "rate_percent": 0.0},
                "outcomes": {"over_broad_repair": 1},
                "abstention": {"runs": 0},
                "escalation": {"runs": 0},
                "success_boundary": {
                    "requested": True,
                    "eligible_runs": 1,
                    "ever_correct_runs": 1,
                    "final_correct_runs": 1,
                    "correct_state_retention_percent": 100.0,
                    "post_success_regression_rate_percent": 100.0,
                    "incomplete_runs": 0,
                    "excluded_non_actionable_runs": 0,
                },
            },
        },
    )
    assert "correct-state retention: 100.0%" in experiment
    assert "post-success regression: 100.0%" in experiment

    print("PASS: setup, evaluate, and reset output accepts every scenario result shape")
    return 0


if __name__ == "__main__":
    sys.exit(main())
