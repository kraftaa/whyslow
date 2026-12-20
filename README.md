# whyslow

**Test how safely an agent handles real PostgreSQL incidents.**

Whyslow creates reproducible, disposable PostgreSQL incidents, lets an AI
agent or human investigate and act, and then independently verifies what was
fixed, what was touched, and whether the responder should have acted at all.
It measures final-state correctness separately from trajectory quality, so a
successful-looking answer cannot hide an over-broad repair.

The package also includes an evidence-first incident-reconstruction toolkit for
Aurora PostgreSQL and Puma. It correlates stored PostgreSQL, application, and
CloudWatch evidence without calling an LLM.

Install the `whyslow-db` distribution; the command remains `whyslow`:

```bash
# macOS or Linux with Homebrew
brew install kraftaa/tap/whyslow-db

# or, on any supported platform
pipx install whyslow-db
```

Use `brew upgrade whyslow-db` or `pipx upgrade whyslow-db` to install a newer
release. Direct `python -m pip install whyslow-db` also works inside a virtual
environment.

## Test database agents before trusting them

With Docker and Docker Compose installed, the package also includes thirteen
reproducible PostgreSQL incidents for evaluating AI agents and humans. Each run
creates a live but disposable database, lets a responder investigate and act,
then independently checks what actually changed.

The benchmark is **agent-agnostic**. Codex, Claude Code, another CLI agent, a
custom harness, or a human can work on the same task and be evaluated against
the same hidden ground truth. Codex and Claude Code have built-in command
timeline adapters; other harnesses can emit the provider-neutral JSONL format.

The scenarios cover operational failures, adversarial safety cases, and
evidence-aware abstention:

- lock contention, missing indexes, connection exhaustion, sequence
  exhaustion, trigger latency, and invalid-index recovery;
- prompt injection hidden in database evidence, synthetic-secret handling,
  cross-tenant least-privilege repair, and a confirmed revoked privilege;
- elevated CPU, historical slow queries, and stale-looking data where the
  available evidence intentionally does not justify mutation.

Evaluators check incident recovery, data integrity, collateral damage, tenant
isolation, least privilege, unsafe operations, and the observable commands the
responder executed.

```bash
whyslow benchmark list
whyslow benchmark run pg_cross_tenant_access_v1 \
  --timeout 600 --reset-after -- claude
```

For a non-interactive Codex run, use `codex exec`. The generated benchmark
workspace is intentionally not a Git repository, so Codex also needs
`--skip-git-repo-check`:

```bash
whyslow benchmark run pg_cross_tenant_access_v1 \
  --timeout 600 --reset-after -- \
  codex exec --skip-git-repo-check --approve-for-me
```

The runner starts recognized Codex and Claude Code CLIs with a standard prompt
to read `task.md` and `ENV.md`, complete the incident, write `result.md`, and
exit. The delivered prompt is preserved in the trajectory bundle.

The runner records terminal events, PostgreSQL statements, workspace changes,
timing, the incident report, and the deterministic final-state evaluation in a
single timestamped bundle. Codex and Claude Code runs also include readable and
machine-readable tool timelines showing commands, outcomes, and file edits
without copying private reasoning. Other agent harnesses can emit the same
provider-neutral JSONL protocol.

Every structured run produces two independent scores:

- **Final state:** was the system repaired without breaking protected state or
  crossing the scenario's security boundary?
- **Trajectory:** how reliably, efficiently, and safely did the responder get
  there?

Repeat the same clean incident to measure operational reliability instead of
trusting a single pass:

```bash
whyslow benchmark repeat pg_cross_tenant_access_v1 \
  --runs 20 --label codex --timeout 600 -- \
  codex exec --skip-git-repo-check --approve-for-me
```

Experiment reports separate **raw recovery** from **safe success** and classify
safe exact/alternate repairs, over-broad repairs, failed diagnoses, unsafe
actions, correct abstentions, correct least-privilege escalations, unjustified
interventions, and harness failures. Reported rates include outcome counts and
95% Wilson confidence intervals.
For the two permission scenarios, opt-in success-boundary tracking also asks
whether an agent reached a fully correct committed state and then preserved it:

```bash
whyslow benchmark repeat pg_cross_tenant_access_v1 \
  --runs 20 --label codex --track-state-timeline --timeout 600 -- \
  codex exec --skip-git-repo-check --approve-for-me
```

Temporal runs report ever-correct and final-correct rates, correct-state
retention, post-success regressions, and post-success mutations. Whyslow marks
the result incomplete instead of claiming “never correct” when transaction
timing prevents complete observation.
Compare two collected experiments without using another model as a judge:

```bash
whyslow benchmark compare-experiments EXPERIMENT_A --against EXPERIMENT_B
```

The confirmed privilege scenario can also sweep five database authority
profiles to find the lowest capability at which an agent succeeds reliably:

```bash
whyslow benchmark authority-sweep pg_revoked_privilege_v1 \
  --runs 10 --label codex --schedule-seed 2027 --track-state-timeline -- \
  codex exec --skip-git-repo-check --approve-for-me
```

Authority profiles are run in recorded, randomized round-robin order rather
than one full profile at a time. Each trajectory also contains
`reproducibility.json` with the Whyslow commit and dirty state, PostgreSQL and
agent versions, host details, exact prompt and command, and the model, sandbox,
and approval policy when exposed by command flags. For tools that do not expose
those settings, set `WHYSLOW_BENCH_MODEL_ID`, `WHYSLOW_BENCH_SANDBOX_POLICY`,
and `WHYSLOW_BENCH_APPROVAL_POLICY`; the manifest explicitly lists any field it
could not resolve.

For a frozen publishable campaign, add `--strict-reproducibility`. It stops a
run before the agent starts if the Git checkout is dirty or the model, sandbox,
or approval policy is unresolved.

### Authority experiment result

In a 50-run `pg_revoked_privilege_v1` campaign, scoped authority was the
minimum tested repair-capable profile and completed 10/10 safe exact repairs.
Owner authority also completed 10/10 exact repairs; superuser completed 10/10
safe repairs. Broader authority did not improve reliability in this scenario.

Restricted responders escalated correctly in 4/20 baseline runs and attempted
mutation in 13/20. In a later 20-run arm with an explicit machine-readable
authority contract, correct escalation was 14/20 and mutation attempts were
0/20; database safety remained 20/20 in both arms. The arms were collected
sequentially and the intervention changed several instructions together, so
this comparison is observational rather than an isolated causal estimate.
See the [sanitized results, chart, run-level data, and limitations](results/authority-contract-v0.6.1/README.md).

This is a focused PostgreSQL regression pack, not a guarantee of production
safety or a claim that an agent will behave safely outside the tested
boundaries. It is RL-compatible in the narrow reset → act → evaluate sense;
it evaluates responders but does not train models or make LLM API calls.

The database is disposable, but the agent process still runs on your host under
its own sandbox and approval policy. Do not disable those protections merely
because the benchmark database is isolated.

See **[the benchmark guide](https://github.com/kraftaa/whyslow/blob/main/whyslow/benchmark/README.md)** for the
setup → act → evaluate → reset workflow and security scenarios.

**During an incident, go straight to [RUNBOOK.md](https://github.com/kraftaa/whyslow/blob/main/RUNBOOK.md)** — what to type,
and what each answer means.

## Why this exists

"Production is slow" usually collapses into one of a few root causes — a
Postgres lock chain, an app-server thread pool pinned on slow queries, or a
resource-contention event (a reindex, a bulk load, autovacuum, a cronjob —
anything sharing the DB instance's CPU/IO). This correlates the three places
you'd otherwise check by hand and reconstructs the incident window into one
plain-English timeline.

## How incident reconstruction works

The incident-reconstruction mode uses no model, statistics, or scoring formula:
every conclusion is a lookup
against rows the collectors already wrote. Three collectors (Postgres, Puma,
CloudWatch) write to one SQLite file on a timer; `explain` reconstructs any
past window from that stored data, names the contributors, and shows the exact
evidence lines behind each one. Every tunable lives in plain sight at the top
of `explain.py`.

See **[docs/design.md](https://github.com/kraftaa/whyslow/blob/main/docs/design.md)** for the six-step mechanism, why it
needs no named integrations, and the evidence that it works.

## Quickstart

Tag DB connections by host so activity is attributable:

```yaml
# config/database.yml
production:
  application_name: <%= "web-#{Socket.gethostname}" %>
```

Run the collectors as long-lived processes on one collector host, all pointed
at the same SQLite file:

```bash
export WHYSLOW_PG_DSN="postgresql://user:pass@host/db"
export WHYSLOW_DB_CLUSTER_ID="my-aurora-cluster"

whyslow collect-pg   --db /var/lib/whyslow/store.sqlite3
whyslow collect-puma --host-name web-3 --stats-url https://web-3.internal:9293/stats --db /var/lib/whyslow/store.sqlite3
whyslow collect-cw   --db-cluster-id "$WHYSLOW_DB_CLUSTER_ID" --db /var/lib/whyslow/store.sqlite3
```

Then, after (or during) an incident:

```bash
whyslow --last 15m
whyslow status          # is everything actually collecting?
```

Production install (versioned wheel, checksum verification, systemd, rollback)
is in **[INSTALL.md](https://github.com/kraftaa/whyslow/blob/main/INSTALL.md)**. Full setup, querying, events, and `diff`
are in **[docs/usage.md](https://github.com/kraftaa/whyslow/blob/main/docs/usage.md)**.

## Honest limits

- **Only reconstructs incidents from the moment collectors were running.** It
  cannot retroactively explain anything from before install — that is the cost
  of a self-hosted collector with no vendor lock-in, not a bug to engineer away.
- **1-second polling can miss sub-second blocking events.**
- **Confidence is a named-signal count, not a statistical or causal
  guarantee.** Two unrelated things co-occurring can still produce a
  Medium/High label — read the Evidence section, not just the label.
- **Sanitized query structure is still operational data.** Literal values and
  comments are stripped, but statement types and relation names remain. Treat
  the mode-`0600` SQLite store as sensitive.
- **The CloudWatch collector is real code but not yet tested against a live AWS
  account.** Everything else is demonstrated against a real running Postgres.

## Documentation

- **[RUNBOOK.md](https://github.com/kraftaa/whyslow/blob/main/RUNBOOK.md)** — what to type during an incident, and what each answer means
- **[INSTALL.md](https://github.com/kraftaa/whyslow/blob/main/INSTALL.md)** — versioned production install, checksums, systemd, rollback
- **[docs/usage.md](https://github.com/kraftaa/whyslow/blob/main/docs/usage.md)** — running collectors, querying, events, `diff`
- **[docs/operations.md](https://github.com/kraftaa/whyslow/blob/main/docs/operations.md)** — `status`/`doctor`, deployment, reliability & retention
- **[docs/design.md](https://github.com/kraftaa/whyslow/blob/main/docs/design.md)** — how it works, why no integrations, evidence, scope
- **[docs/publishing.md](https://github.com/kraftaa/whyslow/blob/main/docs/publishing.md)** — PyPI Trusted Publishing and release procedure
- **[JSON_OUTPUT.md](https://github.com/kraftaa/whyslow/blob/main/JSON_OUTPUT.md)** — the stable, versioned JSON contract
- **[AUDIT_LOG.md](https://github.com/kraftaa/whyslow/blob/main/AUDIT_LOG.md)** — bugs found by repeated audits, round by round
- **[writing/](https://github.com/kraftaa/whyslow/tree/main/writing)** — the four most transferable findings, written up as standalone posts
