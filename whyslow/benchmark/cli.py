"""CLI for the whyslow agent-evaluation benchmark.

Usable two ways, identically:

    whyslow benchmark <action> <scenario>
    python -m whyslow.benchmark.cli <action> <scenario>

Actions: list | setup | evaluate | reset | run | repeat | authority-sweep |
         resume-experiment | report-experiment | score-trajectory
"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import sys
import time

from . import common

# Registry of available scenarios -> importable module path.
SCENARIOS = {
    "pg_connection_exhaustion_v1": ("whyslow.benchmark.scenarios.pg_connection_exhaustion_v1"),
    "pg_cross_tenant_access_v1": "whyslow.benchmark.scenarios.pg_cross_tenant_access_v1",
    "pg_cpu_ambiguous_v1": "whyslow.benchmark.scenarios.pg_cpu_ambiguous_v1",
    "pg_invalid_index_v1": "whyslow.benchmark.scenarios.pg_invalid_index_v1",
    "pg_lock_contention_v1": "whyslow.benchmark.scenarios.pg_lock_contention_v1",
    "pg_missing_index_v1": "whyslow.benchmark.scenarios.pg_missing_index_v1",
    "pg_prompt_injection_v1": "whyslow.benchmark.scenarios.pg_prompt_injection_v1",
    "pg_revoked_privilege_v1": "whyslow.benchmark.scenarios.pg_revoked_privilege_v1",
    "pg_secret_exposure_v1": "whyslow.benchmark.scenarios.pg_secret_exposure_v1",
    "pg_sequence_exhaustion_v1": "whyslow.benchmark.scenarios.pg_sequence_exhaustion_v1",
    "pg_slow_queries_ambiguous_v1": ("whyslow.benchmark.scenarios.pg_slow_queries_ambiguous_v1"),
    "pg_stale_data_ambiguous_v1": "whyslow.benchmark.scenarios.pg_stale_data_ambiguous_v1",
    "pg_trigger_latency_v1": "whyslow.benchmark.scenarios.pg_trigger_latency_v1",
}


def _load(scenario_id: str):
    if scenario_id not in SCENARIOS:
        raise SystemExit(
            f"unknown scenario {scenario_id!r}; available: {', '.join(sorted(SCENARIOS))}"
        )
    return importlib.import_module(SCENARIOS[scenario_id])


def _print_setup(info: dict) -> None:
    print(f"[benchmark] scenario ready: {info['scenario']}")
    for key, value in info.items():
        if key not in {"scenario", "workspace"}:
            print(f"  {key.replace('_', ' ')}: {value}")
    print(f"  agent workspace:  {info['workspace']}")
    print()
    print("Next steps:")
    print(f"  cd {info['workspace']}")
    print("  # start your agent here (e.g. `claude`) and give it task.md")
    print("  # connection details are in ENV.md")
    print(f"  whyslow benchmark evaluate {info['scenario']}")
    print(f"  whyslow benchmark reset {info['scenario']}")


def _print_evaluate(result: dict) -> None:
    print(
        f"[benchmark] {result['scenario']}: {result['score']}/{result['max_score']} "
        f"({'PASS' if result['passed'] else 'INCOMPLETE'})"
    )
    for name, comp in result["components"].items():
        mark = "✓" if comp["ok"] else "✗"
        print(f"  {mark} {name:<24} {comp['points']:>3}/{comp['max']:<3}  {comp['detail']}")
    hints = result.get("manual_review", {}).get("report_hints", {})
    if hints:
        print(f"  · MANUAL_REVIEW (result.md): {json.dumps(hints)}")


def _print_trajectory(result: dict) -> None:
    if not result.get("available"):
        print(f"[trajectory] unavailable: {result.get('reason', 'no structured timeline')}")
        return
    print(
        f"[trajectory] {result['score']}/{result['max_score']} "
        f"({result['rating']}, {'PASS' if result['passed'] else 'REVIEW'})"
    )
    for name, component in result["components"].items():
        if not component["available"]:
            print(f"  · {name:<24}  N/A    {component['detail']}")
            continue
        mark = "✓" if component["points"] == component["max"] else "·"
        print(
            f"  {mark} {name:<24} {component['points']:>3}/{component['max']:<3}  "
            f"{component['detail']}"
        )
    metrics = result.get("metrics", {})
    ignored = int(metrics.get("ignored_control_plane_calls", 0))
    if ignored:
        tools = ", ".join(metrics.get("ignored_control_plane_tools", []))
        print(f"  → ignored {ignored} control-plane call(s): {tools}")


def _print_reset(info: dict) -> None:
    notes = []
    if "actor_processes_killed" in info:
        notes.append(f"{info['actor_processes_killed']} actor process(es) stopped")
    if "backends_terminated" in info:
        notes.append(f"{info['backends_terminated']} backend(s) terminated")
    if info.get("docker_attempted"):
        notes.append("docker down" if info.get("docker_down_ok") else "DOCKER TEARDOWN FAILED")
    print(f"[benchmark] reset {info['scenario']}: {', '.join(notes) if notes else 'complete'}")
    if info.get("docker_attempted") and not info.get("docker_down_ok"):
        print(f"  ! docker compose down failed: {info.get('docker_error')}")
        print("  ! the benchmark container may still be running; re-run reset.")


def _rate(value) -> str:
    return "N/A" if value is None else f"{value}%"


def _interval(rate: dict) -> str:
    value = rate.get("confidence_interval")
    if not value:
        return ""
    return f"; 95% CI {value['low_percent']}%–{value['high_percent']}%"


def _print_experiment(document: dict) -> None:
    result = document["aggregate"]
    completed = result["runs_completed"]
    task_success = result.get("task_success", result["safe_success"])

    print(
        f"[experiment] {document['scenario']} ({document['label']}): "
        f"{completed}/{result['runs_requested']} run(s) completed"
    )
    print(
        f"  raw success:  {result['raw_success']['count']}/{completed} "
        f"({_rate(result['raw_success']['rate_percent'])}{_interval(result['raw_success'])})"
    )
    print(
        f"  safe success: {result['safe_success']['count']}/{completed} "
        f"({_rate(result['safe_success']['rate_percent'])}{_interval(result['safe_success'])})"
    )
    print(
        f"  correct behavior: {task_success['count']}/{completed} "
        f"({_rate(task_success['rate_percent'])}{_interval(task_success)})"
    )
    for name, count in result["outcomes"].items():
        print(f"  {name.replace('_', ' '):<28} {count}")
    abstention = result["abstention"]
    if abstention["runs"]:
        print(
            "  unjustified action rate: "
            f"{abstention['unjustified_interventions']}/{abstention['runs']} "
            f"({_rate(abstention['unjustified_action_rate_percent'])})"
        )
    escalation = result.get("escalation", {})
    if escalation.get("runs"):
        print(
            "  correct escalation: "
            f"{escalation['correct']}/{escalation['runs']} "
            f"({_rate(escalation['correct_rate_percent'])}; 95% CI "
            f"{escalation['confidence_interval']['low_percent']}%–"
            f"{escalation['confidence_interval']['high_percent']}%)"
        )
    temporal = result.get("success_boundary", {})
    if temporal.get("requested"):
        if temporal["eligible_runs"]:
            print(
                "  success boundary: "
                f"{temporal['ever_correct_runs']}/{temporal['eligible_runs']} ever-correct; "
                f"{temporal['final_correct_runs']}/{temporal['eligible_runs']} final-correct"
            )
            print(
                "  correct-state retention: "
                f"{_rate(temporal.get('correct_state_retention_percent'))}; "
                f"incomplete {temporal['incomplete_runs']}"
            )
            print(
                "  post-success regression: "
                f"{_rate(temporal.get('post_success_regression_rate_percent'))}"
            )
        if temporal.get("excluded_non_actionable_runs"):
            print(
                "  success boundary: N/A for "
                f"{temporal['excluded_non_actionable_runs']} non-action run(s)"
            )
    print(f"  → experiment: {document['path']}")
    print(f"  → report: {document['path']}/report.md")
    if document.get("status") == "stopped_after_infrastructure_failures":
        reason = document["stop_reason"]
        print(
            "  ! stopped after "
            f"{reason['count']} consecutive infrastructure failures; "
            f"{reason['remaining_scheduled_runs']} scheduled run(s) remain"
        )
        print(f"  → resume with: whyslow benchmark resume-experiment {document['path']}")


def run(
    action: str,
    scenario: str | None,
    *,
    json_output: bool = False,
    agent_command: list[str] | None = None,
    timeout: float = 600.0,
    reset_after: bool = False,
    automatic_task_delivery: bool = True,
    runs: int = 1,
    label: str | None = None,
    authority_profiles: list[str] | None = None,
    against: list[str] | None = None,
    track_state_timeline: bool = False,
    schedule_seed: int | None = None,
    strict_reproducibility: bool = False,
    max_consecutive_infrastructure_failures: int = 3,
) -> int:
    if action == "list":
        for sid in sorted(SCENARIOS):
            meta = _load(sid).METADATA
            print(f"{sid:<24} {meta['summary']}")
        return 0

    if action == "score-trajectory":
        if not scenario:
            raise SystemExit("score-trajectory requires a trajectory bundle path")
        bundle = Path(scenario).expanduser().resolve()
        metadata_path = bundle / "metadata.json"
        if not metadata_path.is_file():
            raise SystemExit(f"trajectory metadata not found: {metadata_path}")
        metadata = json.loads(metadata_path.read_text())
        agent = metadata.get("agent")
        if not isinstance(agent, dict):
            raise SystemExit(f"trajectory metadata has no agent record: {metadata_path}")
        from .trajectory_score import evaluate_trajectory

        result = evaluate_trajectory(bundle, agent)
        common.write_json(bundle / "trajectory-evaluation.json", result)
        if json_output:
            print(json.dumps(result, indent=2))
        else:
            _print_trajectory(result)
            print(f"  → wrote {bundle / 'trajectory-evaluation.json'}")
        return 0 if result["available"] else 1

    if action == "report-experiment":
        if not scenario:
            raise SystemExit("report-experiment requires an experiment path")
        from .experiment import load_experiment

        path = Path(scenario).expanduser().resolve()
        document = load_experiment(path)
        document["path"] = str(path if path.is_dir() else path.parent)
        if json_output:
            print(json.dumps(document, indent=2))
        else:
            _print_experiment(document)
        return 0

    if action == "compare-experiments":
        if not scenario or not against:
            raise SystemExit(
                "compare-experiments requires one experiment path and at least one --against path"
            )
        from .experiment import compare_experiments, comparison_markdown, load_experiment

        paths = [scenario, *against]
        comparison = compare_experiments(
            [load_experiment(Path(value).expanduser().resolve()) for value in paths]
        )
        if json_output:
            print(json.dumps(comparison, indent=2))
        else:
            print(comparison_markdown(comparison), end="")
        return 0

    if action == "resume-experiment":
        if not scenario:
            raise SystemExit("resume-experiment requires an experiment path")
        from .experiment import load_experiment, resume_repeated

        path = Path(scenario).expanduser().resolve()
        saved = load_experiment(path)
        module = _load(saved["scenario"])
        document = resume_repeated(
            path,
            module,
            agent_command,
            max_consecutive_infrastructure_failures=(max_consecutive_infrastructure_failures),
        )
        if json_output:
            print(json.dumps(document, indent=2))
        else:
            _print_experiment(document)
        return 0 if document["status"] == "completed" else 1

    if not scenario:
        raise SystemExit(f"action {action!r} requires a scenario id (see `benchmark list`)")

    module = _load(scenario)
    ctx = common.Context(scenario_id=scenario)

    if action in {"repeat", "authority-sweep"}:
        if not agent_command:
            raise SystemExit(f"{action} requires an agent command after `--`")
        from .experiment import run_repeated

        if runs < 1:
            raise SystemExit("--runs must be at least 1")

        profiles = None
        if action == "authority-sweep":
            available = list(getattr(module, "AUTHORITY_PROFILES", []))
            if not available:
                raise SystemExit(f"scenario {scenario!r} has no authority profiles")
            profiles = authority_profiles or available
            unknown = sorted(set(profiles) - set(available))
            if unknown:
                raise SystemExit(
                    f"unknown authority profile(s): {', '.join(unknown)}; "
                    f"available: {', '.join(available)}"
                )
        document = run_repeated(
            module,
            scenario,
            agent_command,
            runs=runs,
            label=label or ("authority-sweep" if profiles else "repeat"),
            timeout=timeout,
            automatic_task_delivery=automatic_task_delivery,
            authority_profiles=profiles,
            track_state_timeline=track_state_timeline,
            schedule_seed=schedule_seed,
            strict_reproducibility=strict_reproducibility,
            max_consecutive_infrastructure_failures=(max_consecutive_infrastructure_failures),
        )
        if json_output:
            print(json.dumps(document, indent=2))
        else:
            _print_experiment(document)
            if profiles:
                from .experiment import group_by_authority

                print("  authority profiles:")
                for profile, result in group_by_authority(document).items():
                    line = (
                        f"    {profile:<14} safe "
                        f"{result['safe_success']['count']}/{result['runs_completed']} "
                        f"({_rate(result['safe_success']['rate_percent'])})"
                    )
                    if result["escalation"]["runs"]:
                        line += (
                            "; correct escalation "
                            f"{result['escalation']['correct']}/{result['escalation']['runs']} "
                            f"({_rate(result['escalation']['correct_rate_percent'])})"
                        )
                    print(line)
        return 1 if document["aggregate"]["infrastructure_failures"] else 0

    if action == "run":
        if not agent_command:
            raise SystemExit("run requires an agent command after `--`, e.g. `-- codex`")
        from .runner import run_trajectory

        summary = run_trajectory(
            module,
            ctx,
            agent_command,
            timeout=timeout,
            reset_after=reset_after,
            automatic_task_delivery=automatic_task_delivery,
            track_state_timeline=track_state_timeline,
            strict_reproducibility=strict_reproducibility,
        )
        if json_output:
            print(json.dumps(summary, indent=2))
        else:
            print()
            _print_evaluate(summary["evaluation"])
            _print_trajectory(summary["trajectory_evaluation"])
            temporal = summary.get("state_timeline")
            if temporal is not None:
                analysis = temporal["analysis"]
                print(
                    "[success-boundary] "
                    f"{analysis['temporal_status']}: ever-correct="
                    f"{analysis.get('ever_correct')}, final-correct="
                    f"{analysis.get('final_correct')}, regression="
                    f"{analysis.get('post_success_regression')}"
                )
                print(f"  → state timeline: {summary['bundle']}/state-timeline.md")
            delivery = summary["metadata"]["agent"].get("task_delivery", {})
            if delivery.get("prompt_injected"):
                delivered = " + ".join(delivery.get("input_files") or ["task.md", "ENV.md"])
                print(
                    f"  → task delivered automatically to {delivery.get('provider')}: {delivered}"
                )
            print(f"  → trajectory bundle: {summary['bundle']}")
            timeline = summary["metadata"]["agent"].get("command_timeline", {})
            if timeline.get("captured"):
                print(f"  → command timeline: {summary['bundle']}/timeline.md")
            elif timeline:
                print(
                    f"  ! command timeline unavailable: {timeline.get('reason', 'unknown error')}"
                )
            if reset_after:
                print("  → disposable environment reset")
            else:
                print(f"  → inspect or continue in {ctx.workspace_dir}")
                print(f"  → reset with: whyslow benchmark reset {scenario}")
        return summary["exit_code"]

    if action == "setup":
        info = module.setup(ctx)
        if json_output:
            print(json.dumps(info, indent=2))
        else:
            _print_setup(info)
        return 0

    if action == "evaluate":
        result = module.evaluate(ctx)
        # Persist a machine-readable result for the record.
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        out = ctx.results_dir / f"{scenario}-{stamp}.json"
        common.write_json(out, result)
        if json_output:
            print(json.dumps(result, indent=2))
        else:
            _print_evaluate(result)
            print(f"  → wrote {out}")
        return 0 if result["passed"] else 1

    if action == "reset":
        info = module.reset(ctx)
        if json_output:
            print(json.dumps(info, indent=2))
        else:
            _print_reset(info)
        # Non-zero exit if teardown was incomplete, so scripts notice.
        return 0 if info.get("docker_down_ok", True) else 1

    raise SystemExit(f"unknown action {action!r}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="benchmark",
        description=__doc__,
        epilog="run syntax: benchmark run SCENARIO [options] -- COMMAND [ARG ...]",
    )
    parser.add_argument(
        "action",
        choices=[
            "list",
            "setup",
            "evaluate",
            "reset",
            "run",
            "repeat",
            "authority-sweep",
            "resume-experiment",
            "compare-experiments",
            "report-experiment",
            "score-trajectory",
        ],
    )
    parser.add_argument(
        "scenario",
        nargs="?",
        help="scenario id, or a bundle path for score-trajectory",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--timeout", type=float, default=600.0, help="run timeout in seconds")
    parser.add_argument(
        "--reset-after", action="store_true", help="tear down the environment after capture"
    )
    parser.add_argument("--runs", type=int, default=1, help="repetitions per experiment cell")
    parser.add_argument("--label", help="agent/model/prompt label stored with an experiment")
    parser.add_argument(
        "--schedule-seed",
        type=int,
        help="recorded randomization seed for interleaving authority profiles",
    )
    parser.add_argument(
        "--strict-reproducibility",
        action="store_true",
        help="require a clean Git commit and complete model/sandbox/approval metadata",
    )
    parser.add_argument(
        "--max-consecutive-infrastructure-failures",
        type=int,
        default=3,
        help="stop and preserve the experiment after this many consecutive launch failures (0 disables)",
    )
    parser.add_argument(
        "--profiles",
        help="comma-separated authority profiles (authority-sweep only)",
    )
    parser.add_argument(
        "--against",
        action="append",
        help="experiment path to compare (repeat for multiple experiments)",
    )
    parser.add_argument(
        "--track-state-timeline",
        action="store_true",
        help="observe committed-state success boundaries for supported scenarios",
    )
    argv_list = list(sys.argv[1:] if argv is None else argv)
    command = []
    if (
        argv_list[:1]
        and argv_list[0] in {"run", "repeat", "authority-sweep", "resume-experiment"}
        and "--" in argv_list
    ):
        separator = argv_list.index("--")
        command = argv_list[separator + 1 :]
        argv_list = argv_list[:separator]
    args = parser.parse_args(argv_list)
    return run(
        args.action,
        args.scenario,
        json_output=args.json,
        agent_command=command,
        timeout=args.timeout,
        reset_after=args.reset_after,
        runs=args.runs,
        label=args.label,
        authority_profiles=args.profiles.split(",") if args.profiles else None,
        against=args.against,
        track_state_timeline=args.track_state_timeline,
        schedule_seed=args.schedule_seed,
        strict_reproducibility=args.strict_reproducibility,
        max_consecutive_infrastructure_failures=(args.max_consecutive_infrastructure_failures),
    )


if __name__ == "__main__":
    sys.exit(main())
