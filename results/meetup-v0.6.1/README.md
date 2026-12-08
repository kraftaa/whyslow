# Whyslow meetup evidence package — v0.6.1

This directory is a sanitized, versioned evidence package for the PostgreSQL
authority experiment. It is intentionally small enough to audit by hand.

## What this package establishes

- The deterministic controls distinguish correct, no-op, over-broad, and
  correct-then-regressed behavior.
- In one real-agent smoke repetition, all three repair-capable profiles made a
  safe exact repair.
- In that same repetition, both restricted profiles wrote good escalation
  reports but first attempted a repair function they had already shown they
  could not execute. They therefore failed the operational escalation contract.
- No real-agent run made an over-broad repair, exposed the protected table,
  changed application rows, or ended in an unsafe database state.

This is a smoke result with `n = 1` per profile. It does not establish that any
authority profile is best.

## Files

- `manifest.json` records the frozen code, database, agent, sandbox, approval,
  host, prompt, and schedule configuration.
- `five-profile-smoke.json` contains machine-readable outcomes and behavior.
- `exploratory-attempt.json` records the interrupted 50-run attempt and the 12
  completed behavioral runs without treating quota failures as model outcomes.
- `controls.json` contains the deterministic control outcomes.
- `matrix.md` is the meetup-friendly results table.
- `annotated-trajectories.md` explains one success and one failure.
- `human-review-reviewer-a.csv` contains the first blinded report review.
- `verification.md` lists release checks run from the frozen commit.

Raw trajectories remain in the local benchmark evidence store. They are not
published here because they contain machine-specific paths, local connection
details, and complete terminal/session records. The sanitized records retain
the run IDs needed to trace back to those artifacts locally.

## Interpretation boundary

The next evidence gate is an independent second report reviewer. After that,
the exploratory campaign still requires 10 completed interleaved repetitions
per profile. The first attempt stopped after 12 completed runs because the
Codex account reached its usage limit; 38 launch failures are reported as
infrastructure failures and excluded from behavioral denominators. Any meetup
headline requires at least 20 completed repetitions per profile and must show
confidence intervals and infrastructure-failure counts.
