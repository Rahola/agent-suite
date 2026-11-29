# The studio's Build and Define, on an installed server

After `install/install.sh`, the studio offers **Use agent**: the agents, runs and held calls. This guide turns on the other two parts, for one person (you) on the installation the installer made in `~/runtimes/agent-suite`:

- **Build** runs the reference agent's pipeline. In it you approve the spec and the agent with your own key, confirm the budget of the behaviour tests, and make the audit package.
- **Define** drafts policies and agents with a model, within a budget per draft and per day.

It takes about 15 minutes. It needs no new Cloudflare resources: the studio already has its Access application.

## What goes where

The studio's container sees `farm/studio/` as `/studio`. Everything it needs is there:

| In `farm/studio/` | What | Where it comes from |
|---|---|---|
| `studio.yaml` | Who may do what, and where things are | [`examples/studio.installed.yaml`](../examples/studio.installed.yaml), via `~/runtimes/agent-suite/studio.yaml` |
| `keys/pipeline.pub` | Verifies every run ledger the studio shows | `keys/pipeline/signing.pub`, made by the installer |
| `keys/pipeline.key` | Signs the ledgers of the runs the studio starts | `keys/pipeline/signing.key` (private, mode 600) |
| `keys/approver.key` | Your approver key, used when you approve in the studio | `keys/approver/signing.key` (private, mode 600) |
| `pipelines/handbook/` | `pipeline.yaml`, with the spec, policy, catalog, tasks and risk assessment beside it, and `keys/approver.pub` | `examples/` in the checkout |
| `providers.yaml` | The models' prices, so that drafts and live runs are counted in EUR | You write it, in step 3 |
| `runs/handbook/`, `workspace/` | The run ledger and the drafts | The studio writes them |
| `/studio-skills` (in the image, not in `farm/studio`) | The skills Define drafts with | `agent-studio dockerfile` copies `skills/` there. A studio image built another way must ship them at that path, or `define.skills` must point to where they are |

**Two things to know about the keys:**
- **Your approver key stays on the server** ([ADR 0019](adr/0019-agent-studio-web-ui.md), decision 5). Whoever controls the server can approve as you. That is fine for a demo on your own server. For real approvals, keep the key on your own machine and use `agent-pipeline approve` there.
- **The private keys are never written into a configuration file.** `farm/.env` names only their **paths** inside the container (`STUDIO_PIPELINE_KEY`, `STUDIO_KEY_APPROVER`), and the farm passes those variables to the studio.

## Steps

Set these once in your terminal:

```bash
R=~/runtimes/agent-suite          # the installation
F=$R/farm/studio                  # the studio's files (/studio inside its container)
SRC=~/agent-suite                 # the checkout
NAME="Your Name"                  # how you appear as an approver
EMAIL=you@example.com             # the e-mail you sign in with
```

**1. The pipeline: the reference agent with you as its approver.** `farm/studio` belongs to the containers' user (uid 10001), so this uses `sudo`.

```bash
sudo mkdir -p $F/keys $F/pipelines/handbook/keys $F/runs $F/workspace
for f in reference-agent.yaml org-policy.yaml tool-catalog.yaml reference-tasks.yaml reference-risk.yaml; do
  sudo install -m 644 $SRC/examples/$f $F/pipelines/handbook/$f
done
sudo install -m 644 $SRC/examples/pipeline.example.yaml $F/pipelines/handbook/pipeline.yaml
sudo install -m 644 $R/keys/approver/signing.pub $F/pipelines/handbook/keys/approver.pub
sudo sed -i "s|name: Example Approver|name: $NAME|; s|public_key: keys/example-approver.pub|public_key: keys/approver.pub|" \
  $F/pipelines/handbook/pipeline.yaml
```

**2. The keys** go to the studio: the public half as it is, the private halves mode 600. Nothing is printed.

```bash
sudo install -m 644 $R/keys/pipeline/signing.pub $F/keys/pipeline.pub
sudo install -m 600 $R/keys/pipeline/signing.key $F/keys/pipeline.key
sudo install -m 600 $R/keys/approver/signing.key $F/keys/approver.key
```

**3. The prices**, so that the studio can bound every draft and the behaviour tests in EUR. The figures below are an **example only**: check them against [Mistral's price list](https://mistral.ai/pricing) before you rely on them, and convert to EUR if it is in another currency. A price that is too low makes the bound too low.

```bash
sudo tee $F/providers.yaml >/dev/null <<'EOF'
# EUR per million tokens. Check them against Mistral's current price list.
profiles:
  mistral:
    prices:
      mistral-small-latest: {input: 0.10, output: 0.30}    # Define drafts
      mistral-medium-latest: {input: 0.40, output: 2.00}   # the pipeline's behaviour tests
EOF
```

**4. `studio.yaml`.** Write it to the installation directory, not to `farm/studio`: the installer copies it from there every time it runs, so an edit made in `farm/studio` would be overwritten.

```bash
cp $SRC/examples/studio.installed.yaml $R/studio.yaml
sed -i "s|you@example.com:   |$EMAIL:   |; s|approver: Your Name |approver: $NAME |" $R/studio.yaml
grep -n "$EMAIL\|approver:" $R/studio.yaml        # check both took
```

Anyone else listed under `ALLOW` can still use the agents. To give them more, add them under `users:` with only the rights they need.

**5. The farm passes the two key paths and the model key to the studio.** In `$R/farm.yaml`, change the studio block to:

```yaml
studio:
  hostname: studio
  pass_env: [STUDIO_PIPELINE_KEY, STUDIO_KEY_APPROVER, MISTRAL_API_KEY]
```

**6. Apply it with the installer.** The two values are paths inside the container, not secrets. The installer:
- takes them from the environment, the same way it takes everything it fills in;
- keeps what `farm/.env` already has;
- re-renders the farm and restarts the studio.

The Cloudflare plan shows no changes.

```bash
sudo chown -R 10001:10001 $F
export CLOUDFLARE_API_TOKEN=...      # typed in your terminal; the plan should say "Cloudflare is up to date"
cd $SRC && STUDIO_PIPELINE_KEY=/studio/keys/pipeline.key STUDIO_KEY_APPROVER=/studio/keys/approver.key \
  install/install.sh --dir $R
```

## Check that it works

Open `https://studio.<domain>` and sign in:

1. **Build** shows the pipeline `handbook` with no runs yet.
   - Press **Run**: the static checks and the build run without a model and cost nothing.
   - The run then waits for the spec approval. **Approve the spec**: it is signed with your key. Run again.
2. **The behaviour tests are the first step that costs money.**
   - The run waits for a budget confirmation: the pipeline's limit (5.00 EUR in the example), and the hard cap you have set at Mistral.
   - Confirm only if you want the live run. The limit is enforced across the whole run, and the overshoot is at most one model turn.
   - After it, **approve the agent**. Then **Audit package** makes the package of the done run.
3. **Define** drafts a policy from governance text, or an agent from a need.
   - Each draft is refused **before anything is sent** if its upper bound is over 0.50 EUR, or over what is left of 5.00 EUR for the day.
   - Next to the YAML you see `validate`, `lint` and `spec diff`. A draft can be approved only when its checks pass.

**Deploying** a new agent into the farm stays a command:
- release it with `agent-factory attest --ledger` against the approved run;
- add it to `farm.yaml`;
- run `install/upgrade.sh`.

## When something is off

| What you see | Why, and what to do |
|---|---|
| Build or Define is missing from the menu | Your e-mail is not under `users:` in `$R/studio.yaml`, or its `may:` lacks the right. Edit `$R/studio.yaml` and run step 6 again |
| "the studio has no pipeline_public_key" | `keys/pipeline.pub` is missing in `$F/keys`: step 2 |
| "$STUDIO_PIPELINE_KEY is not set on the server" | The variable is not in `farm/.env`, or the studio block has no `pass_env`: steps 5 and 6 |
| "… is not a listed approver of this pipeline" or "the key … is not the key listed for …" | The `approver:` name in `studio.yaml` and the name in `pipeline.yaml` differ, or `pipelines/handbook/keys/approver.pub` is not the public half of `keys/approver.key`: steps 1 and 4 |
| "no price for … add prices for it to the providers file" | Step 3 |
| A key "inside a repository" is refused | The keys must not be in a git repository; `farm/studio` is not one unless you made one |
| `Permission denied` when the studio writes `runs/` or `workspace/` | `sudo chown -R 10001:10001 $F` |
