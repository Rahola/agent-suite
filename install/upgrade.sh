#!/usr/bin/env bash
# Upgrade an installation to this checkout: packages, images, the rendered farm, then the checks (issue #59).
# Update the checkout first yourself (git pull); this script does not fetch anything from the network but
# packages and images. Cloudflare changes, if the new render has any, are applied only after you confirm.
set -euo pipefail
# shellcheck source=install/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() {
  cat <<EOF
usage: install/upgrade.sh [--dir DIR] [--dry-run] [--yes]

  --dir DIR   the installation (default: \$AGENT_SUITE_DIR or ~/runtimes/agent-suite)
  --dry-run   show what would be done; change nothing
  --yes       answer yes to local questions (restarting the farm). Never applies Cloudflare changes.
EOF
}
while [ $# -gt 0 ]; do
  case $1 in
    --dir) DIR=$2; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --yes) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done
DIR=$(realpath -m "$DIR")
FARM="$DIR/farm"
[ -f "$DIR/farm.yaml" ] || die "no installation at $DIR (no farm.yaml); install with install/install.sh"

step "1/5 Packages from $SRC ($(git -C "$SRC" describe --always --dirty 2>/dev/null || echo 'not a git checkout'))"
(cd "$SRC" && run "$(venv_python)" -m pip install -q packages/agent-spec packages/agent-providers "packages/agent-runtime[mcp]" \
  packages/agent-testsuite "packages/agent-factory[sign]" packages/agent-pipeline packages/agent-ops packages/agent-studio)

step "2/5 Images"
run mkdir -p "$DIR/.build"
if [ "$DRY_RUN" = 0 ]; then "$(tool agent-factory)" runtime-dockerfile > "$DIR/.build/Dockerfile.runtime"; fi
docker_build -f "$DIR/.build/Dockerfile.runtime" -t agentsuite-runtime:0.1.0 "$SRC"
run "$(tool agent-factory)" image "$DIR/bundles/handbook" --out "$DIR/bundles/handbook-image"
docker_build -t handbook-assistant:0.1.0 "$DIR/bundles/handbook-image"
if grep -q '^studio:' "$DIR/farm.yaml"; then
  if [ "$DRY_RUN" = 0 ]; then "$(tool agent-studio)" dockerfile > "$DIR/.build/Dockerfile.studio"; fi
  docker_build -f "$DIR/.build/Dockerfile.studio" -t agentsuite-studio:0.1.0 "$SRC"
fi

step "3/5 Re-render the farm (.env and the Terraform state stay)"
run "$(tool agent-ops)" farm render "$DIR/farm.yaml" --out "$FARM"
if [ -f "$DIR/studio.yaml" ]; then run cp "$DIR/studio.yaml" "$FARM/studio/studio.yaml"; fi
missing=$(grep -E '^[A-Z][A-Z0-9_]*=$' "$FARM/.env.example" | cut -d= -f1 | while read -r name; do
  grep -q "^$name=." "$FARM/.env" 2>/dev/null || printf '%s ' "$name"; done)
[ -z "$missing" ] || die "the new render needs values that .env does not have: $missing; run install/install.sh --dir $DIR to fill them"

step "4/5 Cloudflare: only if the new render changes it"
if [ -n "${CLOUDFLARE_API_TOKEN:-}" ] && command -v terraform >/dev/null; then
  run terraform -chdir="$FARM/cloudflare" init -input=false
  set +e
  run terraform -chdir="$FARM/cloudflare" plan -input=false -detailed-exitcode -out=tfplan
  code=$?
  set -e
  if [ "$code" = 2 ] && [ "$DRY_RUN" = 0 ]; then
    if [ "$INTERACTIVE" = 1 ]; then
      read -r -p "    The plan above changes Cloudflare. Type 'apply' to apply it: " answer
      if [ "$answer" = apply ]; then run terraform -chdir="$FARM/cloudflare" apply -input=false tfplan; else info "not applied"; fi
    else info "not applied: terraform -chdir=$FARM/cloudflare apply tfplan"; fi
  elif [ "$code" = 0 ]; then ok "no Cloudflare changes"
  elif [ "$code" = 1 ]; then die "terraform plan failed"; fi
else
  info "skipped: export CLOUDFLARE_API_TOKEN to compare the Cloudflare side with the new render"
fi

step "5/5 Restart and check"
if confirm "Recreate the farm's containers with the new images?"; then
  (cd "$FARM" && run docker compose up -d --remove-orphans)
  if [ "$DRY_RUN" = 0 ]; then
    sleep 5
    farm_check "$FARM" || die "an agent is not verified after the upgrade; see: cd $FARM && docker compose logs"
  fi
else
  info "not restarted: cd $FARM && docker compose up -d"
fi
if user_systemd && [ -d "$(units_dir)" ]; then
  run cp "$FARM"/systemd/* "$(units_dir)/"
  run systemctl --user daemon-reload
fi
ok "upgraded"
