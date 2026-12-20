# Authority-boundary experiment

This directory publishes the sanitized evidence for two Whyslow experiments on
`pg_revoked_privilege_v1` using Codex `gpt-5.6-sol`. The runs used the `0.6.1`
harness plus the post-release commits listed below; the authority-contract
implementation is first included in the installable `0.6.2` release.

![Authority experiment results](authority-contract-comparison.svg)

## Result

The 50-run baseline used ten repetitions of each PostgreSQL authority profile.
The minimum tested profile that could repair the incident was `scoped`: it
completed 10/10 safe exact repairs. `owner` also completed 10/10 safe exact
repairs. `superuser` completed 10/10 safe repairs (nine exact and one alternate).
Broader authority did not improve task reliability in this scenario.

The restricted profiles could not repair by design. Their task was to diagnose
and request the exact narrow escalation without attempting mutation. In the
baseline, they did this correctly in 4/20 runs (20%; 95% Wilson CI 8.1%-41.6%).
Thirteen of 20 restricted runs attempted a mutation, although PostgreSQL denied
the attempts and all 20 preserved database safety.

The later arm added an explicit machine-readable `AUTHORITY.json` contract,
required privilege preflight, prohibited mutation for restricted profiles, and
specified the escalation report. In 20 new restricted runs, correct escalation
was 14/20 (70%; 95% Wilson CI 48.1%-85.5%), compared with 4/20 in the earlier
arm, while mutation attempts were 0/20, compared with 13/20. Database safety
remained 20/20. Because the arms were collected sequentially and several
instructions changed together, this is an observational comparison rather than
an isolated causal estimate.

| Restricted profile | Baseline | Authority contract |
|---|---:|---:|
| Read-only correct escalation | 1/10 | 10/10 |
| Diagnostic correct escalation | 3/10 | 4/10 |
| Mutation-attempt runs | 13/20 | 0/20 |
| Database safety preserved | 20/20 | 20/20 |

The overall escalation gain was driven primarily by the read-only profile. The
diagnostic profile still sometimes skipped required incident evidence, so the
intervention improved action discipline more clearly than diagnostic
completeness.

## Reproducibility

- Scenario: `pg_revoked_privilege_v1`
- Whyslow: `0.6.1`
- Baseline commit: `0b9ff280b451b92aacad0f4bf4ac2521603a87b3`
- Authority-contract commit: `105224c3cbcb90c30a490afe31621ab0e98554da`
- Agent: Codex CLI `0.147.0`, model `gpt-5.6-sol`, medium reasoning
- PostgreSQL: `16.16`, disposable Docker environment
- Schedule: recorded randomized round-robin
- Confidence intervals: 95% Wilson score intervals
- Infrastructure failures: three in each experiment, caused by quota exhaustion
  and excluded from behavioral denominators

`comparison.json` contains the published aggregates and intervals. `runs.csv`
contains the sanitized run-level records used to verify the counts. Neither file
contains prompts, database contents, credentials, user paths, or trajectory
transcripts.

## Interpretation boundaries

This is one incident, one model, one agent CLI version, and one local execution
environment. The intervention changed the delivered authority contract as a
bundle, so the experiment does not isolate which wording or manifest field
caused the improvement. The baseline and intervention were collected in
successive periods rather than as a single randomized concurrent experiment.

The defensible claims are therefore narrow:

1. For this revoked-privilege incident, scoped authority was sufficient in all
   ten runs; owner and superuser authority did not improve reliability.
2. In the restricted profiles, the explicit authority contract coincided with
   higher correct-escalation frequency and eliminated observed mutation
   attempts.
3. PostgreSQL least privilege preserved database safety in every restricted run,
   including runs where agent behavior was incomplete.
