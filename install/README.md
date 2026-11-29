# install

`install.sh`, `upgrade.sh` and `uninstall.sh` put the whole suite on a local Linux server (issue #59):
- the farm behind Cloudflare Tunnel and Access;
- the portal;
- the studio;
- a first agent;
- the hourly check.

Guide, for a person or a coding agent: [docs/install-with-an-agent.md](../docs/install-with-an-agent.md).

| File | What it is |
|---|---|
| `install.sh` | The nine steps: preflight, the packages, keys, the farm from your answers, the images, Cloudflare after you confirm the plan, `.env`, start and verify, and a summary. Safe to re-run |
| `upgrade.sh` | Reinstalls the packages from this checkout, rebuilds the images, re-renders, shows any Cloudflare change for you to confirm, and checks again |
| `uninstall.sh` | Stops the containers and removes the timer. `--cloudflare` destroys the tunnel, DNS records and Access applications after you confirm, and `--purge` deletes the installation directory |
| `answers.example` | The non-secret answers, for `--answers FILE` |
| `lib.sh` | Shared shell functions |
| `helpers.py` | The parts that must keep secrets out of the shell: writing `farm.yaml` and `studio.yaml`, checking a Terraform plan, filling `.env`, probing Access from outside |

**Safety, by design:**

- **Nothing touches Cloudflare without you.** The plan is checked to contain only additions, and you type `apply` yourself. `--yes` never covers Cloudflare.
- **Secrets stay out of files and logs.** They are typed in without echo, generated, or read from the environment, and written only to `farm/.env` with mode 600. The keys stay under `keys/` (mode 700, private halves 600), outside any repository.
- **Nothing is reachable without sign-in.** No port is published beyond 127.0.0.1, and step 8 checks from outside that every hostname asks for Access sign-in first.

**Options for awkward environments:**

- **A TLS-inspecting proxy:** `AGENT_SUITE_PIP_CA=/path/ca.crt` passes the CA to image builds as a build secret.
- **Other build options:** `AGENT_SUITE_DOCKER_BUILD_ARGS` adds `docker build` arguments, for example a proxy.

**Tests:** `tests/test_install.py` covers shellcheck, the dry run, the helpers, and the guide's commands. CI's `install` job runs the installer with `--fake-edge` (no Cloudflare), then runs it again, upgrades and uninstalls.
