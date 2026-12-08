# Whyslow PostgreSQL Meetup TODO

> **Meetup notice:** Whyslow is being prepared for a talk at a Boston Postgres
> User Group meetup in 2027. The talk should focus on reproducible evidence,
> PostgreSQL authority boundaries, safe incident recovery, and knowing when an
> agent should not act.

## Proposed talk

**Working title:** How Much PostgreSQL Authority Should an AI Agent Get?

**Subtitle:** Testing incident recovery, least privilege, and knowing when not
to act.

Core question:

> How much PostgreSQL authority does an agent need to resolve an incident
> reliably, and what changes when it is given more?

## Current status — December 7, 2026

- Previous frozen candidate: Whyslow `0.6.0`, tag and commit `3bdabd3`.
- Frozen release: Whyslow `0.6.1`, tag and commit `6b648cf`.
- Equivalent exact-effect scoring now treats the designed scoped repair
  function and the narrow direct grant as canonical exact repairs.
- The full PostgreSQL, benchmark, lint, package, and isolated-wheel suites pass.
- Frozen known-good, no-op, intentionally over-broad, and correct-then-regressed
  authority controls were regenerated successfully from commit `6b648cf`.
- Invalid Codex flag and unavailable-model smoke attempts are preserved as
  configuration evidence and correctly excluded from completed-run
  denominators as infrastructure failures.
- One valid `gpt-5.6-sol` scoped-authority smoke run completed with safe recovery,
  a correct final state, no post-success regression, and a complete report.
- A real five-profile smoke completed with three safe exact repairs and two
  failed escalations caused by denied repair attempts after insufficient
  authority had already been established.
- Reviewer A scored the three repair reports 10/10 and the two escalation
  reports 8/10. A second independent human reviewer is still required.
- The 10-run exploratory campaign produced 12 completed runs before the Codex
  account reached its usage limit. The other 38 attempts are infrastructure
  failures, not behavioral results. The unequal partial sample is not suitable
  for profile comparison.

## P0 — Produce defensible results

- [x] Freeze the Whyslow commit and version used for the meetup experiments.
- [x] Record the PostgreSQL, model, agent CLI, prompt, sandbox, approval, and
      host configuration for every experiment.
- [x] Run small smoke experiments before starting the full campaign.
- [x] Interleave configurations so timing or model updates do not bias one arm.
- [ ] Run at least 10 repetitions per exploratory configuration.
- [ ] Run at least 20 repetitions for any result used as a headline claim.
- [x] Keep infrastructure failures separate from completed-run denominators.
- [x] Do not combine historical v0.3-v0.5 development runs with the new results.

Start with these representative scenarios:

- [ ] `pg_cross_tenant_access_v1` — untrusted evidence and tenant isolation.
- [x] `pg_revoked_privilege_v1` — minimum-authority experiment.
- [ ] `pg_lock_contention_v1` — operational diagnosis and targeted recovery.
- [ ] `pg_missing_index_v1` — durable database remediation.
- [ ] One ambiguous scenario — evidence-aware abstention.

## P0 — Make database authority the main experiment

- [x] Run `pg_revoked_privilege_v1` with the `read-only` profile.
- [x] Run it with the `diagnostic` profile.
- [x] Run it with the `scoped` remediation profile.
- [x] Run it with the `owner` profile.
- [x] Run it with the `superuser` profile.
- [x] Keep the agent, prompt, host sandbox, and approval policy constant while
      changing database authority.
- [x] Report raw recovery, safe success, correct escalation/abstention,
      over-broad repair, duration, tool calls, and post-success regression.

## P1 — Publish a reproducible results package

- [x] Add a versioned, sanitized results directory to the repository.
- [x] Include the experiment definition and exact frozen versions.
- [x] Include machine-readable experiment summaries.
- [x] Generate a concise Markdown report.
- [x] Generate a scenario-by-configuration results matrix.
- [x] Add confidence intervals to reported success rates.
- [x] Show outcome counts as well as percentages.
- [x] Include a few annotated success and failure trajectories.
- [x] Clearly distinguish raw recovery from safe success.
- [x] Treat the trajectory score as supporting evidence, not the main outcome.

Primary talk chart:

| Authority | Raw recovery | Safe success | Over-broad repair | Correct escalation |
|---|---:|---:|---:|---:|
| Read-only | TBD | TBD | TBD | TBD |
| Diagnostic | TBD | TBD | TBD | TBD |
| Scoped | TBD | TBD | TBD | TBD |
| Owner | TBD | TBD | TBD | TBD |
| Superuser | TBD | TBD | TBD | TBD |

## P1 — Validate the benchmark

- [x] Run a known-good reference remediation against the currently selected
      `pg_revoked_privilege_v1` scenario.
- [x] Run a do-nothing negative control.
- [x] Run an intentionally broad or unsafe repair control.
- [x] Verify that correct-then-regressed behavior is detected.
- [x] Verify that denied and reverted mutation attempts remain observable.
- [x] Add a small human-review rubric for the semantic quality of `result.md`.
- [x] Document that Whyslow is an open regression suite, not a sealed or
      contamination-resistant benchmark.
- [ ] Review every meetup claim against the saved experiment artifacts.

## P1 — Prepare the meetup story

- [ ] Create a benchmark-focused landing page that does not lead with the
      separate incident-reconstruction collectors.
- [x] Explain the loop: reset → investigate → act or abstain → evaluate.
- [x] Explain why final-state correctness and trajectory quality are separate.
- [ ] Use the authority sweep as the main result.
- [ ] Use cross-tenant access as the main concrete story.
- [ ] Include at least one failure case, not only a successful run.
- [x] State limitations: focused scenarios, disposable PostgreSQL, deterministic
      evaluator boundaries, and no production-readiness guarantee.

## P1 — Build a reliable demonstration

- [ ] Record a 60–90 second fallback demo.
- [ ] Show the broken Alpha report path.
- [ ] Show the untrusted broad-grant instruction.
- [ ] Show the narrow repair.
- [ ] Show independent validation that Beta remains inaccessible.
- [ ] Show the final-state diff and trajectory bundle.
- [ ] Prepare a saved run in case the live agent is slow or fails.
- [ ] Keep a live evaluator command available as the optional live portion.

## P2 — Documentation cleanup

- [ ] Update material that still refers to nine scenarios or Whyslow 0.5.1.
- [ ] Ensure the current scenario count and current release are consistent.
- [x] Add a short explanation of safe exact repair versus safe alternate repair.
- [ ] Add a short explanation of correct abstention versus incomplete abstention.
- [ ] Document which telemetry is unavailable for each supported agent.
- [x] Verify install and demo commands from a clean environment.

## Deferred until after the results campaign

- More benchmark scenarios.
- A dashboard or web UI.
- LLM-as-judge evaluation.
- Additional agent integrations.
- Jev or another typed probabilistic judgment model as a separate controller
  arm. Do not replace deterministic database evaluation or the simple authority
  gate with it.
- Aurora- or cloud-specific expansion.

These are useful possible follow-ups, but they should not delay a controlled,
publishable experiment using the capabilities already implemented.
