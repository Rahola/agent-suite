# Contributing

Thanks for your interest. agent-suite is licensed under the [Apache License 2.0](LICENSE); contributions are accepted under the same licence.

## Before you start

- Read [AGENTS.md](AGENTS.md) (it applies to people as well as coding agents) and [docs/architecture.md](docs/architecture.md). Package boundaries are one-way and are enforced by `tests/test_architecture.py`; across packages, import only what a package exports in its `__all__`.
- For anything beyond a small fix, open an issue first, so that the direction can be agreed before you spend time on it.
- Never fix a finding by loosening a constraint, dropping an approval, lowering a threshold, or editing the policy or the catalog. `agent-suite spec diff` shows such a change as widening, and a change like that needs a stated reason.
- Do not add anything that calls a real model by default, or that costs money without being asked for.
- Keep secrets out of the repository. Credentials are referred to by environment variable name.

## Setting up and checking

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

`pytest` must pass. It includes `shellcheck` on the installer scripts when `shellcheck` is installed, and it checks that the printable guides in `docs/guides/` name only commands and options that exist. Documentation, code and identifiers are in English. Diagrams are Mermaid in the Markdown files, and change in the same pull request as the code they describe.

## Sign-off

Sign every commit with `git commit -s`. That adds a `Signed-off-by:` line and states that you wrote the change, or have the right to submit it, under this project's licence ([Developer Certificate of Origin 1.1](https://developercertificate.org/)). This is not checked automatically yet.

## Changes made with an AI assistant

Parts of this project were written by AI coding agents, under human direction and review, and contributions made that way are welcome. You are responsible for what you submit: you have read it, run it, and can explain it. Say in the pull request when an assistant wrote a substantial part.

## Reporting a vulnerability

Not here: see [SECURITY.md](SECURITY.md).
