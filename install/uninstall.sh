#!/usr/bin/env bash
# Remove an installation (issue #59). By default only what runs: the containers and the timer.
# Cloudflare resources and the installation directory go only when asked for, and after you confirm.
set -euo pipefail
# shellcheck source=install/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() {
  cat <<EOF
usage: install/uninstall.sh [--dir DIR] [--cloudflare] [--purge] [--dry-run] [--yes]

  --dir DIR      the installation (default: \$AGENT_SUITE_DIR or ~/runtimes/agent-suite)
  --cloudflare   also destroy the farm's tunnel, DNS records and Access applications (shows the plan; type 'destroy')
  --purge        also delete the installation directory, keys and Terraform state included (type its path)
  --dry-run      show what would be done; change nothing
  --yes          answer yes to local questions. Never destroys Cloudflare resources or purges.
EOF
}
CLOUDFLARE=0 PURGE=0
while [ $# -gt 0 ]; do
  case $1 in
    --dir) DIR=$2; shift 2 ;;
    --cloudflare) CLOUDFLARE=1; shift ;;
    --purge) PURGE=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --yes) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done
DIR=$(realpath -m "$DIR")
FARM="$DIR/farm"
[ -d "$FARM" ] || die "no farm at $FARM"

step "Stop the farm"
if [ -f "$FARM/compose.yaml" ]; then (cd "$FARM" && run docker compose down --remove-orphans); fi

step "Remove the scheduled check"
if user_systemd; then
  for unit in "$FARM"/systemd/*; do
    name=$(basename "$unit")
    [[ $name == *.timer ]] && run systemctl --user disable --now "$name" || true
    run rm -f "$(units_dir)/$name"
  done
  run systemctl --user daemon-reload
else
  info "no systemd user session here"
fi

if [ "$CLOUDFLARE" = 1 ]; then
  step "Destroy the Cloudflare side (only what this farm created)"
  [ -n "${CLOUDFLARE_API_TOKEN:-}" ] || die "export CLOUDFLARE_API_TOKEN first; it is not stored anywhere"
  run terraform -chdir="$FARM/cloudflare" plan -destroy -input=false -out=destroy.tfplan
  if [ "$DRY_RUN" = 0 ]; then
    [ "$INTERACTIVE" = 1 ] || die "destroying Cloudflare resources needs a terminal; nothing was destroyed"
    read -r -p "    Destroy the resources listed above? Type 'destroy': " answer
    if [ "$answer" = destroy ]; then run terraform -chdir="$FARM/cloudflare" apply -input=false destroy.tfplan
    else info "nothing destroyed"; fi
  fi
fi

if [ "$PURGE" = 1 ]; then
  step "Delete $DIR (keys, .env and the Terraform state included)"
  if [ -f "$FARM/cloudflare/terraform.tfstate" ] && [ "$CLOUDFLARE" = 0 ]; then
    warn "the Terraform state still describes live Cloudflare resources; without it they must be removed by hand"
  fi
  if [ "$DRY_RUN" = 0 ]; then
    [ "$INTERACTIVE" = 1 ] || die "purging needs a terminal; nothing was deleted"
    read -r -p "    Type the directory's full path to delete it: " answer
    [ "$answer" = "$DIR" ] || die "not deleted"
    # The containers' directories are owned by uid 10001.
    if [ "$(id -u)" = 0 ]; then rm -rf "$DIR"; else sudo rm -rf "$DIR"; fi
    ok "deleted $DIR"
  else
    info "[dry-run] would delete $DIR after you type its path"
  fi
fi
ok "uninstalled what was asked; keys, .env and the Terraform state are kept unless --purge"
