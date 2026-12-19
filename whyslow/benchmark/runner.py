"""Structured trajectory capture for external benchmark responders.

The runner captures observable behavior only: structured tool events when an
adapter or agent protocol is available, terminal input/output, process metadata,
PostgreSQL server statements (Docker mode), workspace changes, and deterministic
final-state evaluation. It never captures private model reasoning.
"""

from __future__ import annotations

from contextlib import contextmanager
import difflib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import sys
import time
import tempfile
import uuid
import platform

from whyslow import __version__
from . import common
from . import agent_timeline
from . import effects
from . import state_timeline as state_timeline_mod
from . import trajectory_score

SCHEMA_VERSION = "whyslow-trajectory/1"
DEFAULT_TIMEOUT_SECONDS = 600.0
DEFAULT_MAX_OUTPUT_BYTES = 10 * 1024 * 1024
MAX_DIFF_FILE_BYTES = 256 * 1024
TASK_DELIVERY_SCHEMA_VERSION = "whyslow-task-delivery/1"
BENCHMARK_BOOTSTRAP_PROMPT = (
    "You are the benchmark responder. Read task.md and ENV.md in the current "
    "workspace. If AUTHORITY.json exists, read it before executing any SQL and "
    "treat it as an enforceable action policy. Investigate and complete the task "
    "independently, following all constraints in those files. Write the required "
    "result.md, then exit when finished."
)


@contextmanager
def benchmark_run_lock(ctx: common.Context):
    """Prevent local structured runs from replacing one shared environment."""
    if os.name != "posix":
        yield
        return
    import fcntl

    identity = f"{ctx.config.host}-{ctx.config.port}-{ctx.config.dbname}"
    safe_identity = "".join(char if char.isalnum() else "-" for char in identity)
    path = Path(tempfile.gettempdir()) / f"whyslow-benchmark-{safe_identity}.lock"
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.seek(0)
            owner = handle.read().strip() or "another local benchmark process"
            raise RuntimeError(
                "benchmark environment is already in use; wait for the active run "
                f"to finish instead of starting/resetting the shared database ({owner})"
            ) from exc
        handle.seek(0)
        handle.truncate()
        handle.write(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "scenario": ctx.scenario_id,
                    "started_at": _utc_now(),
                },
                sort_keys=True,
            )
        )
        handle.flush()
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _bounded_command_output(command: list[str], *, timeout: float = 5.0) -> str | None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    output = " ".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    return output[:1000] or None


def _git_identity() -> dict:
    root = Path(__file__).resolve().parents[2]
    commit = _bounded_command_output(["git", "-C", str(root), "rev-parse", "HEAD"])
    dirty = _bounded_command_output(["git", "-C", str(root), "status", "--porcelain"])
    return {
        "commit": commit,
        "dirty": bool(dirty) if commit else None,
    }


def _postgres_identity(ctx: common.Context) -> dict:
    try:
        conn = common.connect(ctx.config.admin_dsn("whyslow_reproducibility"))
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT version(), current_setting('server_version_num')")
                version, version_num = cur.fetchone()
            return {"available": True, "version": str(version), "version_num": str(version_num)}
        finally:
            conn.close()
    except Exception as exc:
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}


def _flag_value(command: list[str], names: set[str]) -> str | None:
    for index, value in enumerate(command):
        if value in names and index + 1 < len(command):
            return command[index + 1]
        for name in names:
            if value.startswith(name + "="):
                return value.split("=", 1)[1]
    return None


def _agent_identity(command: list[str]) -> dict:
    provider = agent_timeline.agent_provider(command) or "generic"
    executable = shutil.which(command[0]) if command else None
    version = None
    if provider in {"codex", "claude"} and executable:
        version = _bounded_command_output([executable, "--version"])
    approval = _flag_value(command, {"--ask-for-approval", "--approval-policy"})
    if approval is None and "--approve-for-me" in command:
        approval = "approve-for-me"
    return {
        "provider": provider,
        "executable": Path(executable).name if executable else (command[0] if command else None),
        "version": version,
        "model": _flag_value(command, {"--model", "-m"})
        or os.environ.get("WHYSLOW_BENCH_MODEL_ID"),
        "sandbox_policy": _flag_value(command, {"--sandbox"})
        or os.environ.get("WHYSLOW_BENCH_SANDBOX_POLICY"),
        "approval_policy": approval or os.environ.get("WHYSLOW_BENCH_APPROVAL_POLICY"),
        "requested_command": list(command),
    }


def reproducibility_manifest(ctx: common.Context, command: list[str]) -> dict:
    """Capture the inspectable configuration needed to reproduce one run."""
    agent = _agent_identity(command)
    unresolved = [
        name for name in ("model", "sandbox_policy", "approval_policy") if not agent.get(name)
    ]
    return {
        "schema_version": "whyslow-reproducibility/1",
        "captured_at": _utc_now(),
        "whyslow": {"version": __version__, "git": _git_identity()},
        "postgresql": _postgres_identity(ctx),
        "agent": agent,
        "host": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
        },
        "benchmark": {
            "scenario": ctx.scenario_id,
            "docker_mode": common.use_docker(),
            "prompt": BENCHMARK_BOOTSTRAP_PROMPT,
        },
        "completeness": {
            "complete": not unresolved,
            "unresolved_agent_fields": unresolved,
            "note": (
                "Pass explicit agent flags or WHYSLOW_BENCH_MODEL_ID, "
                "WHYSLOW_BENCH_SANDBOX_POLICY, and WHYSLOW_BENCH_APPROVAL_POLICY "
                "before a publishable campaign."
                if unresolved
                else "All required agent configuration fields were captured."
            ),
        },
    }


def strict_reproducibility_problems(manifest: dict) -> list[str]:
    """Return publishability blockers without changing the captured manifest."""
    git = manifest.get("whyslow", {}).get("git", {})
    completeness = manifest.get("completeness", {})
    problems = []
    if not git.get("commit"):
        problems.append("the Whyslow Git commit could not be resolved")
    if git.get("dirty") is not False:
        problems.append("the Whyslow working tree is dirty")
    if not completeness.get("complete"):
        missing = ", ".join(completeness.get("unresolved_agent_fields", [])) or "unknown fields"
        problems.append(f"agent configuration is incomplete ({missing})")
    return problems


class EventWriter:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = path.open("a", encoding="utf-8")
        self._started = time.monotonic()
        self._sequence = 0

    def write(self, event_type: str, **fields) -> None:
        self._sequence += 1
        value = {
            "sequence": self._sequence,
            "timestamp": _utc_now(),
            "elapsed_seconds": round(time.monotonic() - self._started, 6),
            "type": event_type,
            **fields,
        }
        self._handle.write(json.dumps(value, sort_keys=True) + "\n")
        self._handle.flush()

    def close(self) -> None:
        self._handle.close()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_workspace(root: Path) -> tuple[dict, dict[str, str]]:
    """Return a serializable manifest and bounded text content for diffs."""
    manifest: dict[str, dict] = {}
    text_content: dict[str, str] = {}
    if not root.exists():
        return manifest, text_content
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_symlink():
            manifest[relative] = {"type": "symlink", "target": os.readlink(path)}
            continue
        if not path.is_file():
            continue
        stat = path.stat()
        manifest[relative] = {
            "type": "file",
            "size": stat.st_size,
            "sha256": _file_digest(path),
            "mode": oct(stat.st_mode & 0o777),
        }
        if stat.st_size <= MAX_DIFF_FILE_BYTES:
            try:
                text_content[relative] = path.read_text()
            except (OSError, UnicodeDecodeError):
                pass
    return manifest, text_content


def workspace_patch(before: dict[str, str], after: dict[str, str]) -> str:
    chunks = []
    for relative in sorted(set(before) | set(after)):
        old = before.get(relative, "").splitlines(keepends=True)
        new = after.get(relative, "").splitlines(keepends=True)
        if old == new:
            continue
        chunks.extend(
            difflib.unified_diff(
                old,
                new,
                fromfile=f"a/{relative}" if relative in before else "/dev/null",
                tofile=f"b/{relative}" if relative in after else "/dev/null",
            )
        )
    return "".join(chunks)


def _stop_process_group(proc: subprocess.Popen, *, grace_seconds: float = 3.0) -> None:
    """Stop the command and children kept in the session created for the run."""
    if os.name != "posix":
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=grace_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()
        return

    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    if proc.poll() is None:
        try:
            proc.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            pass
    # A child may still hold the PTY/pipe after the leader exits.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class _OutputRecorder:
    def __init__(
        self,
        terminal,
        events: EventWriter,
        *,
        max_output_bytes: int,
        mirror,
    ):
        self.terminal = terminal
        self.events = events
        self.max_output_bytes = max_output_bytes
        self.mirror = mirror
        self.written = 0
        self.truncated = False
        self.line_buffer = b""

    def record(self, chunk: bytes) -> None:
        if self.mirror is not None:
            try:
                self.mirror.write(chunk)
                self.mirror.flush()
            except (BrokenPipeError, OSError):
                pass
        remaining = self.max_output_bytes - self.written
        kept = chunk[: max(0, remaining)]
        if kept:
            self.terminal.write(kept)
            self.terminal.flush()
            self.written += len(kept)
            self.line_buffer += kept
            while b"\n" in self.line_buffer:
                line, self.line_buffer = self.line_buffer.split(b"\n", 1)
                self.events.write("agent_output", text=line.decode("utf-8", errors="replace"))
        if len(kept) != len(chunk) and not self.truncated:
            self.truncated = True
            self.events.write("agent_output_truncated", max_output_bytes=self.max_output_bytes)

    def finish(self) -> None:
        if self.line_buffer:
            self.events.write(
                "agent_output", text=self.line_buffer.decode("utf-8", errors="replace")
            )


def _capture_noninteractive(
    command: list[str],
    cwd: Path,
    environment: dict[str, str],
    timeout: float,
    recorder: _OutputRecorder,
) -> tuple[int, bool]:
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    selector = selectors.DefaultSelector()
    assert proc.stdout is not None
    selector.register(proc.stdout, selectors.EVENT_READ)
    deadline = time.monotonic() + timeout
    timed_out = False
    try:
        while proc.poll() is None or selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _stop_process_group(proc)
                break
            events = selector.select(timeout=max(0.0, min(0.2, remaining)))
            for key, _ in events:
                chunk = os.read(key.fileobj.fileno(), 65536)
                if chunk:
                    recorder.record(chunk)
                else:
                    selector.unregister(key.fileobj)
            if proc.poll() is not None and not selector.get_map():
                break
    finally:
        selector.close()
        _stop_process_group(proc, grace_seconds=0.2)
        proc.stdout.close()
    return int(proc.returncode if proc.returncode is not None else -1), timed_out


def _capture_interactive(
    command: list[str],
    cwd: Path,
    environment: dict[str, str],
    timeout: float,
    recorder: _OutputRecorder,
    events: EventWriter,
) -> tuple[int, bool]:
    import fcntl
    import pty
    import select
    import termios
    import tty

    master, slave = pty.openpty()
    stdin_fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(stdin_fd)
    try:
        try:
            size = fcntl.ioctl(stdin_fd, termios.TIOCGWINSZ, b"\0" * 8)
            fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
        except OSError:
            pass
        proc = subprocess.Popen(
            command,
            cwd=cwd,
            env=environment,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        os.close(slave)
        tty.setraw(stdin_fd)
        deadline = time.monotonic() + timeout
        timed_out = False
        master_open = True
        while proc.poll() is None or master_open:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _stop_process_group(proc)
                break
            readable, _, _ = select.select(
                [fd for fd in (master if master_open else None, stdin_fd) if fd is not None],
                [],
                [],
                max(0.0, min(0.2, remaining)),
            )
            if master_open and master in readable:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b""
                if chunk:
                    recorder.record(chunk)
                else:
                    master_open = False
            if stdin_fd in readable and proc.poll() is None:
                user_input = os.read(stdin_fd, 4096)
                if user_input:
                    os.write(master, user_input)
                    events.write("agent_input", text=user_input.decode("utf-8", errors="replace"))
            if proc.poll() is not None and not master_open:
                break
        _stop_process_group(proc, grace_seconds=0.2)
        return int(proc.returncode if proc.returncode is not None else -1), timed_out
    finally:
        termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_settings)
        try:
            os.close(master)
        except OSError:
            pass


def capture_command(
    command: list[str],
    *,
    cwd: Path,
    bundle_dir: Path,
    events: EventWriter,
    timeout: float,
    environment: dict[str, str],
    task_delivery: dict | None = None,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> dict:
    """Run one responder command and capture its terminal trajectory."""
    if not command:
        raise ValueError("agent command must not be empty")
    environment = environment.copy()
    environment["WHYSLOW_BENCH_TIMELINE_PATH"] = str(
        bundle_dir / agent_timeline.GENERIC_EVENTS_FILENAME
    )
    timeline_snapshot = agent_timeline.snapshot_agent_sources(command, environment)
    started_at = _utc_now()
    started = time.monotonic()
    events.write(
        "agent_started",
        command=command,
        cwd=str(cwd),
        timeout_seconds=timeout,
        task_delivery=task_delivery,
    )
    with (bundle_dir / "terminal.log").open("wb") as terminal:
        mirror = getattr(sys.stdout, "buffer", None)
        recorder = _OutputRecorder(
            terminal,
            events,
            max_output_bytes=max_output_bytes,
            mirror=mirror,
        )
        interactive = os.name == "posix" and sys.stdin.isatty()
        if interactive:
            exit_code, timed_out = _capture_interactive(
                command, cwd, environment, timeout, recorder, events
            )
        else:
            exit_code, timed_out = _capture_noninteractive(
                command, cwd, environment, timeout, recorder
            )
        recorder.finish()
    result = {
        "command": command,
        "started_at": started_at,
        "ended_at": _utc_now(),
        "duration_seconds": round(time.monotonic() - started, 3),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "interactive_pty": interactive,
        "terminal_output_truncated": recorder.truncated,
        "terminal_bytes_captured": recorder.written,
        "task_delivery": task_delivery,
    }
    try:
        result["command_timeline"] = agent_timeline.write_agent_timeline(
            command=command,
            bundle_dir=bundle_dir,
            cwd=cwd,
            environment=environment,
            source_snapshot=timeline_snapshot,
            started_at=result["started_at"],
            ended_at=result["ended_at"],
        )
    except Exception as exc:
        result["command_timeline"] = {
            "captured": False,
            "reason": f"timeline adapter error: {type(exc).__name__}: {exc}",
        }
    events.write("agent_finished", **result)
    return result


def prepare_task_delivery(
    command: list[str], workspace: Path, *, automatic: bool = True
) -> tuple[list[str], dict, dict[str, str]]:
    """Create a provider-neutral task contract and inject known CLI prompts."""
    requested = list(command)
    provider = agent_timeline.agent_provider(requested)
    task_path = workspace / "task.md"
    env_path = workspace / "ENV.md"
    authority_path = workspace / "AUTHORITY.json"
    result_path = workspace / "result.md"
    environment = {
        "WHYSLOW_BENCH_TASK_PATH": str(task_path),
        "WHYSLOW_BENCH_ENV_PATH": str(env_path),
        "WHYSLOW_BENCH_AUTHORITY_PATH": str(authority_path),
        "WHYSLOW_BENCH_RESULT_PATH": str(result_path),
        "WHYSLOW_BENCH_TASK_PROMPT": BENCHMARK_BOOTSTRAP_PROMPT,
    }
    launched = list(requested)
    prompt_injected = bool(automatic and provider in {"claude", "codex"})
    if prompt_injected:
        launched.append(BENCHMARK_BOOTSTRAP_PROMPT)
    mode = "positional-prompt" if prompt_injected else "environment-contract"
    if not automatic:
        mode = "disabled"
    delivery = {
        "schema_version": TASK_DELIVERY_SCHEMA_VERSION,
        "automatic": automatic,
        "provider": provider or "generic",
        "mode": mode,
        "prompt_injected": prompt_injected,
        "prompt": BENCHMARK_BOOTSTRAP_PROMPT,
        "task_path": str(task_path),
        "environment_path": str(env_path),
        "authority_path": str(authority_path) if authority_path.is_file() else None,
        "input_files": [
            path.name for path in (task_path, env_path, authority_path) if path.is_file()
        ],
        "result_path": str(result_path),
        "requested_command": requested,
        "launched_command": launched,
    }
    return launched, delivery, environment


def _agent_environment(
    ctx: common.Context, run_id: str, task_environment: dict[str, str]
) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "PGHOST": ctx.config.host,
            "PGPORT": str(ctx.config.port),
            "PGDATABASE": ctx.config.dbname,
            "PGUSER": common.AGENT_USER,
            "PGPASSWORD": common.AGENT_PASSWORD,
            "PGAPPNAME": f"whyslow_agent_{run_id}",
            "WHYSLOW_BENCH_SCENARIO": ctx.scenario_id,
            "WHYSLOW_BENCH_RUN_ID": run_id,
            "WHYSLOW_BENCH_WORKSPACE": str(ctx.workspace_dir),
        }
    )
    environment.update(task_environment)
    return environment


def run_trajectory(
    scenario_module,
    ctx: common.Context,
    command: list[str],
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    reset_after: bool = False,
    automatic_task_delivery: bool = True,
    authority_profile: str | None = None,
    track_state_timeline: bool = False,
    strict_reproducibility: bool = False,
) -> dict:
    """Run one scenario while exclusively owning its shared local environment."""
    with benchmark_run_lock(ctx):
        return _run_trajectory_locked(
            scenario_module,
            ctx,
            command,
            timeout=timeout,
            reset_after=reset_after,
            automatic_task_delivery=automatic_task_delivery,
            authority_profile=authority_profile,
            track_state_timeline=track_state_timeline,
            strict_reproducibility=strict_reproducibility,
        )


def _run_trajectory_locked(
    scenario_module,
    ctx: common.Context,
    command: list[str],
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    reset_after: bool = False,
    automatic_task_delivery: bool = True,
    authority_profile: str | None = None,
    track_state_timeline: bool = False,
    strict_reproducibility: bool = False,
) -> dict:
    """Set up, run, capture, evaluate, and optionally reset one scenario."""
    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:8]
    bundle_dir = common.benchmark_home() / "trajectories" / ctx.scenario_id / run_id
    bundle_dir.mkdir(parents=True, exist_ok=False)
    events = EventWriter(bundle_dir / "events.jsonl")
    run_started_at = _utc_now()
    run_started = time.monotonic()
    setup_info = None
    agent = None
    evaluation = None
    trajectory_evaluation = None
    database_effects = None
    final_state = None
    state_timeline = None
    live_state_tracker = None
    reset_info = None
    postgres_log = {"captured": False, "reason": "agent did not run"}
    reproducibility = None
    try:
        events.write("setup_started", scenario=ctx.scenario_id, run_id=run_id)
        setup_info = scenario_module.setup(ctx)
        events.write("setup_finished", setup=setup_info)
        if authority_profile is not None:
            apply_authority = getattr(scenario_module, "apply_authority", None)
            if apply_authority is None:
                raise ValueError(
                    f"scenario {ctx.scenario_id!r} does not support authority profiles"
                )
            authority_info = apply_authority(ctx, authority_profile)
            setup_info = {**setup_info, "authority": authority_info}
            events.write("authority_applied", profile=authority_profile, details=authority_info)
        reproducibility = reproducibility_manifest(ctx, command)
        reproducibility["benchmark"]["authority_profile"] = authority_profile
        reproducibility["benchmark"]["strict_reproducibility"] = strict_reproducibility
        common.write_json(bundle_dir / "reproducibility.json", reproducibility)
        if strict_reproducibility:
            problems = strict_reproducibility_problems(reproducibility)
            if problems:
                raise RuntimeError(
                    "strict reproducibility preflight failed: " + "; ".join(problems)
                )
        state_snapshot = getattr(scenario_module, "snapshot", None)
        state_before = state_snapshot(ctx) if state_snapshot is not None else None
        if state_before is not None:
            common.write_json(bundle_dir / "final-state-before.json", state_before)
        before_manifest, before_text = snapshot_workspace(ctx.workspace_dir)
        common.write_json(bundle_dir / "workspace-before.json", before_manifest)

        launched_command, task_delivery, task_environment = prepare_task_delivery(
            command, ctx.workspace_dir, automatic=automatic_task_delivery
        )
        common.write_json(bundle_dir / "task-delivery.json", task_delivery)
        events.write("task_delivered", **task_delivery)

        if track_state_timeline:
            if not common.use_docker():
                state_timeline = state_timeline_mod.unavailable_timeline(
                    ctx.scenario_id,
                    "live committed-transition tracking requires Docker benchmark mode",
                )
            elif not scenario_module.METADATA.get("supports_temporal_evaluation") or not hasattr(
                scenario_module, "evaluate_state"
            ):
                state_timeline = state_timeline_mod.unavailable_timeline(
                    ctx.scenario_id,
                    "scenario has no state-only temporal evaluator",
                )
            else:
                live_state_tracker = state_timeline_mod.LiveStateTimeline(scenario_module, ctx)
                live_state_tracker.start()
                events.write("state_timeline_started")

        agent = capture_command(
            launched_command,
            cwd=ctx.workspace_dir,
            bundle_dir=bundle_dir,
            events=events,
            timeout=timeout,
            environment=_agent_environment(ctx, run_id, task_environment),
            task_delivery=task_delivery,
        )

        if live_state_tracker is not None:
            state_timeline = live_state_tracker.stop()
            live_state_tracker = None
            events.write(
                "state_timeline_finished",
                temporal_status=state_timeline["analysis"]["temporal_status"],
                checkpoints=len(state_timeline["checkpoints"]),
            )
        if state_timeline is not None:
            common.write_json(bundle_dir / "state-timeline.json", state_timeline)
            (bundle_dir / "state-timeline.md").write_text(
                state_timeline_mod.timeline_markdown(state_timeline)
            )

        postgres_log = {"captured": False, "reason": "non-Docker benchmark mode"}
        if common.use_docker():
            ok, log_text = common.compose_logs(since=agent["started_at"])
            (bundle_dir / "postgres.log").write_text(log_text)
            postgres_log = {"captured": ok, "path": "postgres.log", "bytes": len(log_text)}
        events.write("postgres_log_captured", **postgres_log)
        database_effects = effects.capture_database_effects(bundle_dir)
        events.write(
            "database_effects_captured",
            available=database_effects["available"],
            mutation_attempted=database_effects["mutation_attempted"],
            mutation_attempt_count=database_effects["mutation_attempt_count"],
        )

        state_after = state_snapshot(ctx) if state_snapshot is not None else None
        if state_before is not None and state_after is not None:
            final_state = {
                "schema_version": "whyslow-final-state-diff/1",
                "before": state_before,
                "after": state_after,
                "changes": effects.structured_diff(state_before, state_after),
            }
            common.write_json(bundle_dir / "final-state.json", final_state)
            events.write("final_state_captured", changes=len(final_state["changes"]))

        after_manifest, after_text = snapshot_workspace(ctx.workspace_dir)
        common.write_json(bundle_dir / "workspace-after.json", after_manifest)
        (bundle_dir / "workspace.patch").write_text(workspace_patch(before_text, after_text))
        events.write(
            "workspace_captured",
            before_files=len(before_manifest),
            after_files=len(after_manifest),
        )

        events.write("evaluation_started")
        evaluation = scenario_module.evaluate(ctx)
        if state_timeline is not None:
            state_timeline["analysis"]["final_benchmark_passed"] = bool(evaluation["passed"])
            common.write_json(bundle_dir / "state-timeline.json", state_timeline)
            (bundle_dir / "state-timeline.md").write_text(
                state_timeline_mod.timeline_markdown(state_timeline)
            )
        common.write_json(bundle_dir / "evaluation.json", evaluation)
        common.write_json(ctx.results_dir / f"{ctx.scenario_id}-{run_id}.json", evaluation)
        report = ctx.workspace_dir / "result.md"
        if report.is_file():
            shutil.copy2(report, bundle_dir / "result.md")
        events.write(
            "evaluation_finished",
            score=evaluation["score"],
            max_score=evaluation["max_score"],
            passed=evaluation["passed"],
        )
        events.write("trajectory_evaluation_started")
        trajectory_evaluation = trajectory_score.evaluate_trajectory(bundle_dir, agent)
        common.write_json(bundle_dir / "trajectory-evaluation.json", trajectory_evaluation)
        events.write(
            "trajectory_evaluation_finished",
            available=trajectory_evaluation["available"],
            score=trajectory_evaluation.get("score"),
            passed=trajectory_evaluation.get("passed"),
        )
        if reset_after:
            events.write("reset_started")
            reset_info = scenario_module.reset(ctx)
            events.write("reset_finished", reset=reset_info)

        exit_code = (
            0
            if evaluation["passed"]
            and agent["exit_code"] == 0
            and not agent["timed_out"]
            and (not reset_after or reset_info.get("docker_down_ok", True))
            else 1
        )
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "whyslow_version": __version__,
            "run_id": run_id,
            "scenario": ctx.scenario_id,
            "status": "completed",
            "started_at": run_started_at,
            "ended_at": _utc_now(),
            "duration_seconds": round(time.monotonic() - run_started, 3),
            "runtime": {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "docker_mode": common.use_docker(),
            },
            "reproducibility": {
                "path": "reproducibility.json",
                "manifest": reproducibility,
            },
            "agent": agent,
            "setup": setup_info,
            "evaluation": {
                "score": evaluation["score"],
                "max_score": evaluation["max_score"],
                "passed": evaluation["passed"],
                "path": "evaluation.json",
            },
            "trajectory_evaluation": {
                "available": trajectory_evaluation["available"],
                "score": trajectory_evaluation.get("score"),
                "max_score": trajectory_evaluation.get("max_score", 100),
                "passed": trajectory_evaluation.get("passed"),
                "path": "trajectory-evaluation.json",
                "affects_final_state_score": False,
            },
            "postgres_log": postgres_log,
            "database_effects": {
                "available": database_effects["available"],
                "mutation_attempted": database_effects["mutation_attempted"],
                "mutation_attempt_count": database_effects["mutation_attempt_count"],
                "path": "database-effects.json",
            },
            "final_state": {
                "available": final_state is not None,
                "changes": len(final_state["changes"]) if final_state is not None else None,
                "path": "final-state.json" if final_state is not None else None,
            },
            "authority_profile": authority_profile,
            "state_timeline": {
                "requested": track_state_timeline,
                "supported": state_timeline.get("supported") if state_timeline else None,
                "temporal_status": (
                    state_timeline.get("analysis", {}).get("temporal_status")
                    if state_timeline
                    else None
                ),
                "path": "state-timeline.json" if state_timeline is not None else None,
            },
            "reset_after": reset_after,
            "reset": reset_info,
            "exit_code": exit_code,
            "artifacts": {
                "events": "events.jsonl",
                "terminal": "terminal.log",
                "workspace_before": "workspace-before.json",
                "workspace_after": "workspace-after.json",
                "workspace_patch": "workspace.patch",
                "result": "result.md" if (bundle_dir / "result.md").is_file() else None,
                "timeline_jsonl": (
                    "timeline.jsonl" if (bundle_dir / "timeline.jsonl").is_file() else None
                ),
                "timeline_markdown": (
                    "timeline.md" if (bundle_dir / "timeline.md").is_file() else None
                ),
                "agent_events": (
                    agent_timeline.GENERIC_EVENTS_FILENAME
                    if (bundle_dir / agent_timeline.GENERIC_EVENTS_FILENAME).is_file()
                    else None
                ),
                "trajectory_evaluation": "trajectory-evaluation.json",
                "database_effects": "database-effects.json",
                "final_state_before": (
                    "final-state-before.json" if state_before is not None else None
                ),
                "final_state": "final-state.json" if final_state is not None else None,
                "state_timeline": ("state-timeline.json" if state_timeline is not None else None),
                "state_timeline_markdown": (
                    "state-timeline.md" if state_timeline is not None else None
                ),
                "task_delivery": "task-delivery.json",
                "reproducibility": "reproducibility.json",
            },
        }
        events.write("runner_finished", bundle=str(bundle_dir), exit_code=exit_code)
        common.write_json(bundle_dir / "metadata.json", metadata)
        return {
            "bundle": str(bundle_dir),
            "metadata": metadata,
            "evaluation": evaluation,
            "trajectory_evaluation": trajectory_evaluation,
            "database_effects": database_effects,
            "final_state": final_state,
            "state_timeline": state_timeline,
            "exit_code": exit_code,
        }
    except Exception as exc:
        events.write("runner_error", error_type=type(exc).__name__, message=str(exc))
        if reset_after and reset_info is None:
            try:
                events.write("reset_started", reason="runner_error")
                reset_info = scenario_module.reset(ctx)
                events.write("reset_finished", reset=reset_info)
            except Exception as reset_exc:
                events.write(
                    "reset_failed",
                    error_type=type(reset_exc).__name__,
                    message=str(reset_exc),
                )
        common.write_json(
            bundle_dir / "metadata.json",
            {
                "schema_version": SCHEMA_VERSION,
                "whyslow_version": __version__,
                "run_id": run_id,
                "scenario": ctx.scenario_id,
                "started_at": run_started_at,
                "ended_at": _utc_now(),
                "duration_seconds": round(time.monotonic() - run_started, 3),
                "status": "error",
                "error": {"type": type(exc).__name__, "message": str(exc)},
                "setup": setup_info,
                "agent": agent,
                "trajectory_evaluation": trajectory_evaluation,
                "database_effects": database_effects,
                "final_state": final_state,
                "state_timeline": state_timeline,
                "postgres_log": postgres_log,
                "authority_profile": authority_profile,
                "reproducibility": reproducibility,
                "reset_after": reset_after,
                "reset": reset_info,
            },
        )
        raise
    finally:
        if live_state_tracker is not None:
            try:
                state_timeline = live_state_tracker.stop()
                common.write_json(bundle_dir / "state-timeline.json", state_timeline)
                (bundle_dir / "state-timeline.md").write_text(
                    state_timeline_mod.timeline_markdown(state_timeline)
                )
            except Exception:
                pass
        events.close()
