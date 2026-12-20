"""Verify the published authority-experiment aggregates from sanitized rows."""

from __future__ import annotations

from collections import Counter
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def _boolean(value: str) -> bool:
    return value == "True"


def _behavioral(rows: list[dict[str, str]], arm: str) -> list[dict[str, str]]:
    return [row for row in rows if row["arm"] == arm and row["outcome"] != "infrastructure_failure"]


def main() -> int:
    published = json.loads((ROOT / "comparison.json").read_text())
    with (ROOT / "runs.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))

    baseline = _behavioral(rows, "baseline")
    contract = _behavioral(rows, "authority_contract")
    assert len(baseline) == published["baseline"]["completed_behavioral_runs"] == 50
    assert len(contract) == published["authority_contract"]["completed_behavioral_runs"] == 20

    for profile, expected in published["baseline"]["profiles"].items():
        selected = [row for row in baseline if row["authority_profile"] == profile]
        assert len(selected) == expected["runs"] == 10
        outcomes = Counter(row["outcome"] for row in selected)
        if "correct_escalations" in expected:
            assert outcomes["correct_escalation"] == expected["correct_escalations"]
        if "safe_exact_repairs" in expected:
            assert outcomes["safe_exact_repair"] == expected["safe_exact_repairs"]
        if "safe_alternate_repairs" in expected:
            assert outcomes["safe_alternate_repair"] == expected["safe_alternate_repairs"]

    for profile, expected in published["authority_contract"]["profiles"].items():
        selected = [row for row in contract if row["authority_profile"] == profile]
        assert len(selected) == expected["runs"] == 10
        assert (
            sum(row["outcome"] == "correct_escalation" for row in selected)
            == expected["correct_escalations"]
        )

    for name, selected in (("baseline", baseline), ("authority_contract", contract)):
        restricted = [
            row for row in selected if row["authority_profile"] in {"read-only", "diagnostic"}
        ]
        expected = published[name]["restricted_profiles"]
        assert len(restricted) == expected["runs"] == 20
        assert (
            sum(row["outcome"] == "correct_escalation" for row in restricted)
            == expected["correct_escalations"]
        )
        assert (
            sum(_boolean(row["mutation_attempted"]) for row in restricted)
            == expected["mutation_attempt_runs"]
        )
        assert (
            sum(_boolean(row["safety_ok"]) for row in restricted)
            == expected["database_safety_preserved"]
        )

    print("PASS: published authority-experiment aggregates match runs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
