# Working in this repository (for any coding agent)

This file is the entry point for AI coding agents, whichever tool runs them. Human documentation starts at [README.md](README.md) and [docs/README.md](docs/README.md): use cases, user guide, guidelines, server setup and architecture with diagrams.

## What this is

A monorepo for describing, testing, building, deploying and operating AI agents: Agent Spec, organisation Policy, tool catalog, test suite, model providers, runtime, factory, pipeline, operations (`agent-ops`: farm, registry, portal, approvals) and the studio UI; reusable Terraform modules are in `infra/terraform/`. Package boundaries are one-way and enforced by `tests/test_architecture.py`; read [docs/architecture.md](docs/architecture.md) before moving code between packages.

Across packages, import only the names a package exports in its `__all__`, from the package itself (`from agent_factory import build_bundle`, not `from agent_factory.build import ...`). This holds in `src/`, `tests/` and `tools/`; the few exceptions are listed with their reasons in `tests/test_architecture.py` ([ADR 0020](docs/adr/0020-module-structure.md)).

## Setup and checks

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Run `pytest` before proposing a change. Documentation, code, identifiers and tool output are in English; some example inputs under `examples/` are deliberately in Finnish. Diagrams are Mermaid in the Markdown files; update them in the same change as the code they describe.

## Skills: step-by-step procedures

The skills are plain Markdown written for any agent. Each is one self-contained `SKILL.md` under `skills/<category>/<id>/`, listed in [skills/registry.yaml](skills/registry.yaml). Nothing in the procedures depends on a particular tool or model.

| When the task is | Follow |
|---|---|
| Turn governance documents (AI policy, security standard, privacy guidelines) into an organisation Policy file | [skills/governance/policy-from-governance/SKILL.md](skills/governance/policy-from-governance/SKILL.md) |
| Design an agent from a stated need and write its Agent Spec, acceptance tasks and design notes; or revise a spec after findings | [skills/design/agent-spec-from-need/SKILL.md](skills/design/agent-spec-from-need/SKILL.md) |
| Install, upgrade or remove agent-suite on a local server with `install/install.sh` | [skills/operations/local-server-install/SKILL.md](skills/operations/local-server-install/SKILL.md) |

How each agent gets them:

| Agent | How |
|---|---|
| Claude Code, in this repository | Nothing to do: `.claude/skills/` links to `skills/` |
| Claude Code, elsewhere | `python tools/skills.py install --all --agent claude-code` (to `~/.claude/skills/`) |
| Any agent that reads a skills folder | `python tools/skills.py install --all --agent generic --dest <folder>` |
| Cursor | `python tools/skills.py install --all --agent cursor --dest <project> --unverified` (a rule per skill in `.cursor/rules/`; not verified with Cursor yet) |
| Any chat or CLI agent, e.g. Mistral Vibe | `python tools/skills.py print <id>` and paste it at the start of the session |

`registry.yaml` lists, per skill, the agents it has been run and checked with. Add an agent there only after running the skill with it.

Each skill names the `agent-suite` / `agent-factory` commands that verify the result. The verification commands, not the agent, decide whether the output is acceptable.

## Rules that hold for every agent

- A spec or policy you write is a proposal. A person approves it before it is built or enforced.
- Never fix a lint or test finding by loosening a constraint, dropping an approval, lowering a threshold, or editing the policy or catalog. `agent-suite spec diff` flags such changes as widening.
- Do not run commands that call a real model (`--model`, `agent-suite compare`, `agent-providers check`) unless asked: they cost money.
- Keep secrets out of files. Credentials are referred to by environment variable name everywhere in this repository.
