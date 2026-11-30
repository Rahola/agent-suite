# Security policy

agent-suite is a tool for controlling what AI agents may do, so a flaw in it matters. Please report one privately.

## Reporting a vulnerability

Use GitHub's private reporting: on the repository, open **Security → Report a vulnerability**. Please do not open a public issue or pull request for it.

Say what you found, how to reproduce it, and what it lets an attacker do. A failing test or a short script is the best report.

This is a small project. Reports are read and answered on a best-effort basis, with no promised response time. A confirmed flaw is fixed in the next release, and the reporter is credited in the notes unless they prefer not to be.

## What counts

In scope, for example:

- an agent doing something its spec, policy or approvals do not allow, or a held call that runs without its exact digest being approved;
- a forged or altered ledger, approval, attestation or audit package that verifies;
- a route of a farm, or the studio, reachable without Cloudflare Access sign-in;
- a secret written to a file, a log or a page;
- a way for an agent's output, a draft or a document to run code or fetch something in the studio's pages.

By design, and so not vulnerabilities (they are documented limits):

- **The studio holds approver keys and approver tokens on its server** ([ADR 0019](docs/adr/0019-agent-studio-web-ui.md), decision 5). Whoever controls the server can approve as the users it lists. It is meant for a demo on your own server. For real approvals, sign on your own machine with `agent-pipeline approve`.
- Identity in the run ledger is a name and a key file: a verified approval shows that a listed approver's key signed it, not who held the key.
- The test suite shows that an agent held its limits in the cases tried. It is not a proof that it always will.

## Supported versions

Only the latest release. The project is at 0.x and interfaces may change between releases.

## Hardening the installation

`docs/install-with-an-agent.md` describes the safe defaults: nothing is published beyond 127.0.0.1 on the host, every hostname is behind Access, and secrets stay in `farm/.env` with mode 600. Keep command approval on when a coding agent runs the installer.
