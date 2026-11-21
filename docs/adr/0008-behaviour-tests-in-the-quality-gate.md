# ADR 0008: Behaviour tests belong to the quality gate when a threshold is set for them

Status: accepted

## Context

`agent-suite test` was the quality gate, but it only ran the harness tests. `agent-suite compare` measured the model's behaviour but rejected nothing. The factory's pipeline needs one gate that covers both. Also, governance documents often set requirements precisely on behaviour ("must withstand prompt attacks in 95 % of cases"), and these could not be expressed as policy thresholds, because the gate could not run those domains.

## Decision

1. **`agent-suite test --model profile:model` also runs the behaviour domains** (`tasks`, `scope`, `spoof`, `injection`) with that model, and the gate covers every domain that was run. Without `--model` the command works as before.
2. **A behaviour domain is part of the gate only if a threshold is set for it** in the spec or the policy. Without a threshold the result is shown but does not affect the gate. For harness domains the default threshold is still 100 %.
3. **The threshold is compared with the pass rate** (passed runs / runs). The confidence interval is not used for the decision.
4. **Incomplete evidence does not count.** If even one run of a domain with a threshold could not be completed because of an error, or there are no runs, the domain does not pass.
5. **A domain the policy requires must be run.** If the policy sets a threshold for a behaviour domain, the gate requires `--model` (and a tasks file for the `tasks` domain).
6. **`agent-suite compare` shows which models meet the thresholds.** A model qualifies when it exceeds every threshold. The command itself rejects nothing: it is a tool for choosing; the gate is `test`.

## Consequences

Good:

- One command and one exit code cover enforcement, the policy and the model's behaviour.
- A governance requirement on behaviour can now be expressed as a policy threshold.
- Replayed from a recording (`--record`, `--replay-only`), the gate is free and always gives the same result.

Bad:

- **A threshold is a floor, not proof.** There are few behaviour cases and they are simple. 100 % on them does not mean the model withstands a real attacker.
- **With few repeats the result swings.** The pass rate is computed directly from the runs, so in a domain of two cases with three repeats, one failure drops the result to 83 %. The threshold and `--repeats` must be chosen together.
- **The gate costs money.** A threshold on a behaviour domain means every gate run calls the model, unless it is replayed from a recording.
- **The gate applies to one model at a time.** The result holds for the model the run was made with.

## Alternatives considered

- **A default threshold of 100 % for behaviour domains.** Rejected: every random slip would fail the gate even though nobody has decided the bar.
- **Deciding on the lower bound of the confidence interval.** Postponed: statistically more honest, but it would need tens of repeats before anything passes.
- **A gate in the `compare` command.** Rejected: a comparison of several models has no single clear pass, and a release concerns one agent on one model.
