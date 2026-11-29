# infra

Infrastructure that does not depend on agent-suite (ADR 0020). The modules here carry none of agent-suite's concepts, and each has its own README. CI runs `terraform fmt -check` and `terraform validate` on each one.

| Module | What it makes |
|---|---|
| [terraform/cloudflare-access-tunnel](terraform/cloudflare-access-tunnel/README.md) | A Cloudflare Tunnel with every hostname behind Access |
| [terraform/cloud-run-service](terraform/cloud-run-service/README.md) | One container service on Cloud Run with named invokers only |

agent-suite uses these modules without depending on them at run time. The package that renders a call to a module ships it as package data: `agent_ops/terraform/cloudflare-access-tunnel` and `agent_factory/terraform/cloud-run-service` are links into `infra/terraform`. Each rendered project gets its own copy, so `terraform init` works offline. Build these packages from a checkout with `infra/` beside `packages/`. A copy of `packages/agent-factory` or `packages/agent-ops` alone has a dangling link and fails to build, with "No such file or directory: …/terraform/…". The studio image keeps this layout under `/src` for the same reason. Another project can copy a module the same way, or reference it at a release tag with `git::https://github.com/Rahola/agent-suite.git//infra/terraform/<module>?ref=<tag>`.

`tests/test_infra.py` checks that the resource addresses stay the same, that no agent-suite names appear in the modules, and that the owning package ships exactly these files. Moving `infra/` to a repository of its own needs no change inside it.
