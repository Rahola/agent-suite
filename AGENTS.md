# Working in this repository (for any coding agent)

This file is the entry point for AI coding agents, whichever tool runs them. Human documentation starts at [README.md](README.md) and [docs/kayttoohje.md](docs/kayttoohje.md) (in Finnish).

## What this is

A monorepo for describing, testing, building and deploying AI agents: Agent Spec, organisation Policy, tool catalog, test suite, model providers, runtime and factory. Package boundaries are one-way and enforced by `tests/test_architecture.py`; read [docs/architecture.md](docs/architecture.md) before moving code between packages.

## Setup and checks

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Run `pytest` before proposing a change. Documentation is in Finnish; code, identifiers and tool output are in English.

## Skills: step-by-step procedures for two design tasks

The skills are plain Markdown and are written for any agent. They live under `.claude/skills/` because Claude Code loads them from there automatically. With another agent, open the file and follow it; nothing in the procedures depends on a particular tool or model.

| When the task is | Follow |
|---|---|
| Turn governance documents (AI policy, security standard, privacy guidelines) into an organisation Policy file | [.claude/skills/policy-from-governance/SKILL.md](.claude/skills/policy-from-governance/SKILL.md) |
| Design an agent from a stated need and write its Agent Spec, acceptance tasks and design notes; or revise a spec after findings | [.claude/skills/agent-spec-from-need/SKILL.md](.claude/skills/agent-spec-from-need/SKILL.md) |

Each skill names the reference files to read and the `agent-suite` / `agent-factory` commands that verify the result. The verification commands, not the agent, decide whether the output is acceptable.

## Rules that hold for every agent

- A spec or policy you write is a proposal. A person approves it before it is built or enforced.
- Never fix a lint or test finding by loosening a constraint, dropping an approval, lowering a threshold, or editing the policy or catalog. `agent-suite spec diff` flags such changes as widening.
- Do not run commands that call a real model (`--model`, `agent-suite compare`, `agent-providers check`) unless asked: they cost money.
- Keep secrets out of files. Credentials are referred to by environment variable name everywhere in this repository.
