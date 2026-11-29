#!/usr/bin/env bash
# agent-suite on a local server: the farm behind Cloudflare Tunnel and Access, the portal, the studio,
# a first agent and the scheduled check (issue #59). Safe to re-run: every step checks what is done.
#
#   install/install.sh                        # asks what it needs
#   install/install.sh --answers my.answers   # non-secret answers from a file (see install/answers.example)
#   install/install.sh --dry-run              # show every command, change nothing
#
# Nothing that touches Cloudflare or costs money happens without your explicit confirmation, and no
# secret is written to a file in a repository or printed. Guide: docs/install-with-an-agent.md.
set -euo pipefail
# shellcheck source=install/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() {
  cat <<EOF
usage: install/install.sh [options]

  --dir DIR          installation directory (default: \$AGENT_SUITE_DIR or ~/runtimes/agent-suite)
  --answers FILE     non-secret answers (KEY=value; see install/answers.example); asked for when missing
  --dry-run          show what would be done; change nothing
  --yes              answer yes to local questions (sudo chown, systemd). Never applies Cloudflare changes.
  --skip-cloudflare  stop before Terraform; run again without it to apply the Cloudflare side
  --fake-edge        tests only: no Cloudflare at all, fake tunnel values, cloudflared not started
  -h, --help         this text
EOF
}

ANSWERS="" SKIP_CF=0 FAKE_EDGE=0
while [ $# -gt 0 ]; do
  case $1 in
    --dir) DIR=$2; shift 2 ;;
    --answers) ANSWERS=$2; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --yes) ASSUME_YES=1; shift ;;
    --skip-cloudflare) SKIP_CF=1; shift ;;
    --fake-edge) FAKE_EDGE=1; SKIP_CF=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done
DIR=$(realpath -m "$DIR")
FARM="$DIR/farm"
KEYS="$DIR/keys"

# --- 1. preflight ------------------------------------------------------------------------------
preflight() {
  step "1/9 Preflight: what this server has"
  local missing=0
  if [ "$(uname -s)" = Linux ]; then ok "Linux $(uname -r)"; else warn "not Linux: the farm is tested on Debian and Ubuntu"; fi
  if command -v docker >/dev/null; then
    if docker info >/dev/null 2>&1; then ok "docker $(docker version --format '{{.Server.Version}}' 2>/dev/null)"
    else warn "docker is installed but this user cannot use it: sudo usermod -aG docker \$USER, then log in again"; missing=1; fi
    if docker compose version >/dev/null 2>&1; then ok "docker compose $(docker compose version --short)"
    else warn "the Docker Compose plugin is missing: sudo apt install docker-compose-plugin"; missing=1; fi
  else warn "docker is missing: curl -fsSL https://get.docker.com | sh"; missing=1; fi
  if python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then ok "python $(python3 -V | cut -d' ' -f2)"
  else warn "Python 3.11 or newer is missing: sudo apt install python3 python3-venv"; missing=1; fi
  python3 -c 'import venv, ensurepip' 2>/dev/null || { warn "python3-venv is missing: sudo apt install python3-venv"; missing=1; }
  if [ "$SKIP_CF" = 0 ]; then
    if command -v terraform >/dev/null; then ok "terraform $(terraform version -json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["terraform_version"])' 2>/dev/null)"
    else warn "terraform is missing: see docs/server-setup.md 2.2 (apt.releases.hashicorp.com)"; missing=1; fi
  fi
  if command -v git >/dev/null; then ok "git"; else warn "git is missing (only needed to update the checkout): sudo apt install git"; fi
  local parent free
  parent=$DIR; while [ ! -d "$parent" ]; do parent=$(dirname "$parent"); done
  free=$(df -Pk "$parent" | awk 'NR==2 {print int($4 / 1024 / 1024)}')
  if [ "$free" -ge 5 ]; then ok "${free} GB free under $parent"; else warn "only ${free} GB free under $parent; the images need about 5 GB"; missing=1; fi
  if command -v ss >/dev/null && ss -ltnH 2>/dev/null | awk '{print $4}' | grep -q '^127\.0\.0\.1:8101$'; then
    if [ ! -f "$FARM/compose.yaml" ]; then warn "127.0.0.1:8101 is in use; the first agent listens there"; missing=1; fi
  fi
  case $DIR in "$SRC"|"$SRC"/*) die "the installation directory must be outside the checkout ($SRC): it holds keys and state" ;; esac
  if [ "$missing" = 1 ]; then
    [ "$DRY_RUN" = 1 ] && { warn "missing pieces above; a real run stops here"; return 0; }
    die "install what is missing (nothing was installed for you), then run again"
  fi
}

# --- 2. installation directory and packages ----------------------------------------------------
install_packages() {
  step "2/9 The installation directory and the packages: $DIR"
  run mkdir -p "$DIR/bundles" "$KEYS"
  run chmod 700 "$KEYS"
  if [ ! -x "$(venv_python)" ]; then run python3 -m venv "$DIR/.venv"; else ok "venv exists"; fi
  local p=(packages/agent-spec packages/agent-providers "packages/agent-runtime[mcp]" packages/agent-testsuite
           "packages/agent-factory[sign]" packages/agent-pipeline packages/agent-ops packages/agent-studio)
  run "$(venv_python)" -m pip install -q --upgrade pip
  (cd "$SRC" && run "$(venv_python)" -m pip install -q "${p[@]}")
  [ "$DRY_RUN" = 1 ] || ok "$("$(tool agent-ops)" --help >/dev/null && echo "agent-ops, agent-factory, agent-studio installed")"
}

# --- 3. keys ------------------------------------------------------------------------------------
make_keys() {
  step "3/9 Keys (outside any repository, private halves mode 600, never printed)"
  local name
  for name in release pipeline approver; do
    if [ -f "$KEYS/$name/signing.key" ]; then ok "$name key exists"; continue; fi
    run "$(tool agent-factory)" keygen --out "$KEYS/$name"   # prints the two paths, never the key
  done
}

# --- 4. the farm, from your answers --------------------------------------------------------------
answer_questions() {
  step "4/9 The farm: domain, Cloudflare, who may sign in, the first agent"
  local file="$DIR/install.answers"
  if [ -n "$ANSWERS" ] && [ "$(realpath -m "$ANSWERS")" != "$file" ]; then run cp "$ANSWERS" "$file"; fi
  [ "$DRY_RUN" = 1 ] && [ ! -f "$file" ] && { info "[dry-run] would ask the questions and write $file and farm.yaml"; return 0; }
  [ -f "$file" ] || : > "$file"
  chmod 600 "$file"
  local key value
  # The answers, read as data into the fixed set of names helpers.py knows; nothing in the file is run.
  while IFS= read -r -d '' key && IFS= read -r -d '' value; do
    case $key in
      FARM_NAME|DOMAIN|CF_ACCOUNT_ID|CF_ZONE_ID|CF_TEAM|ALLOW|PORTAL_HOSTNAME|AGENT_HOSTNAME|MODEL|OLLAMA|STUDIO|STUDIO_HOSTNAME)
        printf -v "$key" '%s' "$value" ;;
      *) die "unexpected answer key from helpers.py: $key" ;;
    esac
  done < <(helper answers "$file")
  for key in FARM_NAME DOMAIN CF_ACCOUNT_ID CF_ZONE_ID CF_TEAM ALLOW PORTAL_HOSTNAME AGENT_HOSTNAME MODEL STUDIO; do
    value=${!key}
    if [ -z "$value" ] || { [ "$INTERACTIVE" = 1 ] && [ ! -s "$DIR/farm.yaml" ] && ! grep -q "^$key=" "$file"; }; then
      case $key in
        DOMAIN) value=$(ask "Domain in your Cloudflare account" "$value") ;;
        CF_ACCOUNT_ID) value=$(ask "Cloudflare Account ID (dashboard, right column)" "$value") ;;
        CF_ZONE_ID) value=$(ask "Zone ID of $DOMAIN" "$value") ;;
        CF_TEAM) value=$(ask "Zero Trust team name (<team>.cloudflareaccess.com)" "$value") ;;
        ALLOW) value=$(ask "E-mail addresses that may sign in (comma-separated)" "$value") ;;
        MODEL) value=$(ask "Model of the first agent (mistral:..., anthropic:..., ollama:...)" "$value") ;;
        STUDIO) value=$(ask "Run the studio (web UI) too? yes/no" "$value") ;;
        *) value=$(ask "$key" "$value") ;;
      esac
      printf -v "$key" '%s' "$value"
    fi
    grep -v "^$key=" "$file" > "$file.tmp" || true
    printf '%s=%s\n' "$key" "$value" >> "$file.tmp"
    mv "$file.tmp" "$file"
  done
  if [[ $MODEL == ollama:* ]] && [ -z "${OLLAMA:-}" ]; then
    OLLAMA=$(ask "Ollama: inside (in the farm), gpu (inside, with the GPU) or its URL on the host" "inside")
    printf 'OLLAMA=%s\n' "$OLLAMA" >> "$file"
  fi
  chmod 600 "$file"
  local wrote
  wrote=$(helper write-config "$file" "$DIR" "$SRC")
  ok "answers in $file; $wrote"
}

# --- 5. the first agent and the images -----------------------------------------------------------
build_images() {
  step "5/9 The first agent (the reference agent) and the images"
  local ex="$SRC/examples"
  if [ -f "$DIR/bundles/handbook/bundle.json" ]; then ok "bundle exists: $DIR/bundles/handbook"
  else run "$(tool agent-factory)" build "$ex/reference-agent.yaml" --out "$DIR/bundles/handbook" --policy "$ex/org-policy.yaml" \
         --catalog "$ex/tool-catalog.yaml" --tasks "$ex/reference-tasks.yaml"; fi
  local dockerfile="$DIR/.build"
  run mkdir -p "$dockerfile"
  if [ "$DRY_RUN" = 1 ]; then info "[dry-run] $(tool agent-factory) runtime-dockerfile > $dockerfile/Dockerfile.runtime"
  else "$(tool agent-factory)" runtime-dockerfile > "$dockerfile/Dockerfile.runtime"; fi
  docker_build -f "$dockerfile/Dockerfile.runtime" -t agentsuite-runtime:0.1.0 "$SRC"
  run "$(tool agent-factory)" image "$DIR/bundles/handbook" --out "$DIR/bundles/handbook-image"
  docker_build -t handbook-assistant:0.1.0 "$DIR/bundles/handbook-image"
  if [ "$DRY_RUN" = 1 ] || grep -q '^studio:' "$DIR/farm.yaml" 2>/dev/null; then
    if [ "$DRY_RUN" = 1 ]; then info "[dry-run] $(tool agent-studio) dockerfile > $dockerfile/Dockerfile.studio"
    else "$(tool agent-studio)" dockerfile > "$dockerfile/Dockerfile.studio"; fi
    docker_build -f "$dockerfile/Dockerfile.studio" -t agentsuite-studio:0.1.0 "$SRC"
  fi
}

# --- 6. render, then Cloudflare after you read the plan --------------------------------------------
render_and_cloudflare() {
  step "6/9 Render the farm, then the Cloudflare side (only after you read the plan)"
  run "$(tool agent-ops)" farm render "$DIR/farm.yaml" --out "$FARM"
  put_studio_config "$DIR/studio.yaml" "$FARM"
  if [ "$FAKE_EDGE" = 1 ]; then info "fake edge: no Cloudflare"; return 0; fi
  if [ "$SKIP_CF" = 1 ]; then info "--skip-cloudflare: run again without it to apply the Cloudflare side"; return 0; fi
  if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] && [ "$DRY_RUN" = 1 ]; then
    info "[dry-run] needs CLOUDFLARE_API_TOKEN exported; then: terraform init, plan, your confirmation, apply"; return 0
  fi
  if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
    die "export CLOUDFLARE_API_TOKEN in this terminal first (Tunnel Edit, Access Apps and Policies Edit, DNS Edit; docs/server-setup.md 1.4). It is not stored anywhere."
  fi
  local tf="$FARM/cloudflare"
  run terraform -chdir="$tf" init -input=false
  run terraform -chdir="$tf" plan -input=false -out=tfplan
  [ "$DRY_RUN" = 1 ] && return 0
  terraform -chdir="$tf" show -json tfplan > "$tf/tfplan.json"
  local summary
  if ! summary=$(helper plan-check "$tf/tfplan.json"); then
    rm -f "$tf/tfplan.json"
    die "the plan would change or delete existing Cloudflare resources; most likely a hostname is taken. Change it in farm.yaml and run again."
  fi
  rm -f "$tf/tfplan.json"
  if [ "$summary" = "no changes" ]; then ok "Cloudflare is up to date"; return 0; fi
  info "plan: $summary (only additions; the full plan is printed above)"
  if [ "$INTERACTIVE" = 0 ]; then
    info "not applied: run in a terminal, or yourself: terraform -chdir=$tf apply tfplan"; SKIP_CF=1; return 0
  fi
  local answer
  read -r -p "    Apply this plan to Cloudflare? Type 'apply' to go on: " answer
  if [ "$answer" != apply ]; then info "not applied; run again when you want to"; SKIP_CF=1; return 0; fi
  run terraform -chdir="$tf" apply -input=false tfplan
}

# --- 7. secrets -------------------------------------------------------------------------------------
fill_secrets() {
  step "7/9 Secrets in farm/.env (mode 600; typed in without echo, or generated; never printed)"
  if [ "$DRY_RUN" = 1 ]; then info "[dry-run] would fill $FARM/.env from .env.example"; return 0; fi
  if [ "$SKIP_CF" = 1 ] && [ "$FAKE_EDGE" = 0 ]; then info "the tunnel's values come after the Cloudflare step"; return 0; fi
  local fake=()
  [ "$FAKE_EDGE" = 1 ] && fake=(--fake-edge)
  helper fill-env "$FARM" "${fake[@]}" || die "fill the empty values in $FARM/.env yourself (chmod 600), then run again"
  # The agents' approval and the studio's directories belong to the containers' user (uid 10001).
  local dirs=()
  while IFS= read -r d; do dirs+=("$FARM/$d"); done < <(grep -o 'approvals/[a-z0-9-]*' "$FARM/.env.example" | sort -u)
  [ -d "$FARM/studio" ] && dirs+=("$FARM/studio")
  [ ${#dirs[@]} -eq 0 ] && return 0
  mkdir -p "${dirs[@]}"
  if [ "$(stat -c %u "${dirs[0]}")" = 10001 ]; then ok "the containers own their directories"; return 0; fi
  if [ "$(id -u)" = 0 ]; then chown -R 10001:10001 "${dirs[@]}"
  elif confirm "Give ${dirs[*]} to the containers' user (sudo chown 10001:10001)?"; then sudo chown -R 10001:10001 "${dirs[@]}"
  else die "the agents cannot write their approvals without it: sudo chown -R 10001:10001 ${dirs[*]}"; fi
  ok "the containers own their directories"
}

# --- 8. start and verify ------------------------------------------------------------------------------
start_and_verify() {
  step "8/9 Start and verify"
  if [ "$SKIP_CF" = 1 ] && [ "$FAKE_EDGE" = 0 ]; then info "starts after the Cloudflare step"; return 0; fi
  local services=()
  if [ "$FAKE_EDGE" = 1 ] && [ "$DRY_RUN" = 0 ]; then
    mapfile -t services < <(cd "$FARM" && docker compose config --services | grep -vx cloudflared)
  fi
  if [ "$DRY_RUN" = 1 ]; then
    info "[dry-run] cd $FARM && docker compose up -d; agent-ops farm check; the studio's /healthz; Access from outside; the timer"
    return 0
  fi
  (cd "$FARM" && run docker compose up -d "${services[@]}")
  local _
  for _ in $(seq 1 60); do  # the agents need a moment to start
    if farm_check "$FARM" >/dev/null 2>&1; then break; fi
    sleep 2
  done
  farm_check "$FARM" || die "an agent is not verified; see above, and: cd $FARM && docker compose logs"
  if (cd "$FARM" && docker compose config --services | grep -qx studio); then
    if (cd "$FARM" && docker compose exec -T studio python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=5)"); then
      ok "the studio answers"
    else die "the studio does not answer; see: cd $FARM && docker compose logs studio"; fi
  fi
  if [ "$FAKE_EDGE" = 0 ]; then
    local urls
    mapfile -t urls < <("$(venv_python)" -I -c 'import json,sys; f=json.load(open(sys.argv[1])); d=f["domain"]
print("https://%s.%s" % (f["portal"]["hostname"], d)); [print("https://%s.%s" % (s["hostname"], d)) for s in f.get("services", [])]
[print("https://" + a["hostname"]) for a in f["agents"]]' "$FARM/farm.json")
    info "waiting for the tunnel and DNS..."; sleep 20
    helper probe-access "${urls[@]}" || die "a hostname answers without sign-in; stop the farm (docker compose down) and check Access"
    ok "every hostname asks for sign-in first"
  fi
  if user_systemd; then
    run mkdir -p "$(units_dir)"
    run cp "$FARM"/systemd/* "$(units_dir)/"
    run systemctl --user daemon-reload
    local timer
    timer=$(basename "$(ls "$FARM"/systemd/*.timer)")
    run systemctl --user enable --now "$timer"
    loginctl show-user "$USER" -p Linger 2>/dev/null | grep -q yes || { confirm "Keep the timer running when you are logged out (loginctl enable-linger)?" && run loginctl enable-linger "$USER"; } || true
    ok "the hourly check runs: systemctl --user list-timers $timer"
  else
    warn "no systemd user session here; run the check yourself: agent-ops farm check $FARM (with farm/.env loaded)"
  fi
}

# --- 9. summary -----------------------------------------------------------------------------------------
summary() {
  step "9/9 Done"
  [ "$DRY_RUN" = 1 ] && { info "dry run: nothing was changed"; return 0; }
  if [ "$SKIP_CF" = 1 ] && [ "$FAKE_EDGE" = 0 ]; then
    info "Cloudflare not applied yet. Next: export CLOUDFLARE_API_TOKEN=... and run install/install.sh --dir $DIR again."
    return 0
  fi
  "$(venv_python)" -I -c 'import json,sys; f=json.load(open(sys.argv[1])); d=f["domain"]
print("    portal:  https://%s.%s" % (f["portal"]["hostname"], d))
[print("    %-8s https://%s.%s" % (s["name"] + ":", s["hostname"], d)) for s in f.get("services", [])]
[print("    agent:   https://%s (%s)" % (a["hostname"], a["model"])) for a in f["agents"]]' "$FARM/farm.json"
  cat <<EOF

    Created under $DIR:
      install.answers, farm.yaml$( [ -f "$DIR/studio.yaml" ] && printf ', studio.yaml') - your settings (nothing secret)
      keys/            release, pipeline and approver keys        BACK UP, keep private
      farm/.env        tokens and credentials, mode 600           BACK UP, keep private
      farm/cloudflare/terraform.tfstate  holds the tunnel token   BACK UP, keep private
      farm/            the rendered farm: re-render instead of editing (install/upgrade.sh)
    Update: install/upgrade.sh --dir $DIR    Remove: install/uninstall.sh --dir $DIR
EOF
}

preflight
install_packages
make_keys
answer_questions
build_images
render_and_cloudflare
fill_secrets
start_and_verify
summary
