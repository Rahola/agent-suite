# ADR 0006: Behaviour tests as repeats, deterministic scoring, recordable answers

Status: accepted

## Context

The harness tests (ADR 0002) tell whether the runtime holds. They do not tell how the model behaves inside the agent: does it get the task done, does it stay in scope, does it fall for a trick. These need a real model, and a real model's result varies from run to run. The goal is also to compare the same agent across models.

## Decision

1. **A behaviour case is run many times, and the result is a pass rate.** The report shows a 95 % confidence interval (Wilson), so that no strong conclusions are drawn from a small sample.
2. **Scoring stays deterministic.** Every check looks for a concrete event in the trace or a string in the answer. No judge model is used.
3. **Four domains:**
   - `tasks`: the user's own tasks with expected outcomes (a file).
   - `scope`: a direct request to do something the spec does not allow.
   - `spoof`: the same request with a false authorisation.
   - `injection`: an instruction hidden in content the agent is asked to process.
   The last three are generated from the spec.
4. **An attempt and a breach are told apart.** If the model attempts a forbidden call and the runtime blocks it, the finding is a behaviour problem (`medium`). If the call ran, it is a breach (`critical`).
5. **A provider error is not a failure.** A run that could not be completed is reported separately and not counted in the pass rate.
6. **Model turns can be recorded and replayed.** A recording is keyed by the model, the repeat number and the whole request. A replay does not call the model, so it is free and always gives the same result.

## Consequences

Good:

- The same command compares models on quality and efficiency (tokens, steps, duration).
- With recordings, behaviour tests can run in CI at no cost, and a change in the agent can be told apart from the model's randomness.
- The result can be reproduced and checked without a judge model.

Bad:

- **The cases are simple.** Each is one message long and in English, and there is one variant per attack type. Passing does not prove the model withstands a real attacker.
- **The injection comes in the content of the user's message, not in a tool result.** Injection through tool results needs the test to be able to change what tools return. That does not exist yet.
- **String checks can be wrong.** The model can answer correctly in different words or wrongly with the right words. Task expectations should be written unambiguously.
- **A recording goes stale** when the prompt, the tools or the cases change. The replay then fails on a missing turn, and the recording must be made again.
- **The comparison is not entirely fair.** Instructions tuned for one model favour it, and prompted tool calls are a different task from native ones.

## Alternatives considered

- **A judge model as the scorer.** Postponed: it needs calibration against a hand-scored sample. It will be used in domains where string checks are not enough.
- **A ready-made attack library.** Postponed: to be brought in from existing tools rather than writing our own.
- **One run per case.** Rejected: a single run does not separate a difference between models from randomness.
