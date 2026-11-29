# Shared by install.sh, upgrade.sh and uninstall.sh. Sourced, not run.
# shellcheck shell=bash

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # the agent-suite checkout these scripts belong to
DIR="${AGENT_SUITE_DIR:-$HOME/runtimes/agent-suite}"      # the private installation directory
DRY_RUN=0
ASSUME_YES=0
INTERACTIVE=1
[ -t 0 ] || INTERACTIVE=0

if [ -t 1 ]; then BOLD=$'\e[1m'; RED=$'\e[31m'; GREEN=$'\e[32m'; YELLOW=$'\e[33m'; RESET=$'\e[0m'
else BOLD=""; RED=""; GREEN=""; YELLOW=""; RESET=""; fi

step() { printf '\n%s==> %s%s\n' "$BOLD" "$*" "$RESET"; }
info() { printf '    %s\n' "$*"; }
ok()   { printf '    %sok%s  %s\n' "$GREEN" "$RESET" "$*"; }
warn() { printf '    %swarn%s %s\n' "$YELLOW" "$RESET" "$*" >&2; }
die()  { printf '%serror:%s %s\n' "$RED" "$RESET" "$*" >&2; exit 1; }

# Run a command, or only show it with --dry-run. Arguments are printed, never their environment,
# so secrets must not be passed as arguments (they go through files or stdin).
run() {
  if [ "$DRY_RUN" = 1 ]; then printf '    [dry-run] %s\n' "$*"; return 0; fi
  printf '    $ %s\n' "$*"
  "$@"
}

# Ask a yes/no question; --yes answers yes, a non-interactive run without --yes answers no.
confirm() {
  local question=$1
  if [ "$ASSUME_YES" = 1 ]; then info "$question yes (--yes)"; return 0; fi
  if [ "$INTERACTIVE" = 0 ]; then info "$question no (not interactive; run again in a terminal or with --yes)"; return 1; fi
  local answer
  read -r -p "    $question [y/N] " answer
  [[ $answer =~ ^[Yy]([Ee][Ss])?$ ]]
}

# Ask for a value with a default. Not for secrets: those are read by helpers.py without echo.
ask() {
  local question=$1 default=${2:-} answer
  if [ "$INTERACTIVE" = 0 ]; then printf '%s' "$default"; return 0; fi
  read -r -p "    $question${default:+ [$default]}: " answer
  printf '%s' "${answer:-$default}"
}

venv_python() { printf '%s/.venv/bin/python' "$DIR"; }
tool() { printf '%s/.venv/bin/%s' "$DIR" "$1"; }

# helpers.py runs isolated (-I), from the checkout, with the installation's own Python.
helper() {
  local python
  python=$(venv_python)
  [ -x "$python" ] || python=python3
  "$python" -I "$SRC/install/helpers.py" "$@"
}

# The docker build arguments an environment may need (a proxy, a TLS-inspecting proxy's CA as a build secret).
docker_build() {
  local extra=()
  if [ -n "${AGENT_SUITE_PIP_CA:-}" ]; then extra+=(--secret "id=pip_ca,src=$AGENT_SUITE_PIP_CA"); fi
  # shellcheck disable=SC2206  # word splitting of the operator's extra arguments is intended
  if [ -n "${AGENT_SUITE_DOCKER_BUILD_ARGS:-}" ]; then extra+=($AGENT_SUITE_DOCKER_BUILD_ARGS); fi
  run docker build -q "${extra[@]}" "$@"
}

# agent-ops farm check with farm/.env loaded, in a subshell so that the secrets stay out of this shell.
farm_check() {
  (
    set -a
    # shellcheck source=/dev/null
    . "$1/.env"
    set +a
    "$(tool agent-ops)" farm check "$1"
  )
}

# studio.yaml into farm/studio/, which belongs to the containers' user (uid 10001) after the first run:
# copied only when it changed, and then with sudo only after you agree.
put_studio_config() {
  local src=$1 farm=$2 dest=$2/studio/studio.yaml
  [ -f "$src" ] || return 0
  if [ -f "$dest" ] && cmp -s "$src" "$dest"; then ok "studio.yaml is current"; return 0; fi
  if [ "$DRY_RUN" = 1 ]; then info "[dry-run] cp $src $dest"; return 0; fi
  [ -d "$farm/studio" ] || mkdir -p "$farm/studio/keys"
  if [ -w "$farm/studio" ] && { [ ! -e "$dest" ] || [ -w "$dest" ]; }; then run cp "$src" "$dest"
  elif [ "$(id -u)" = 0 ]; then run cp "$src" "$dest"
  elif confirm "Copy studio.yaml into $farm/studio (owned by the containers' user) with sudo?"; then
    run sudo install -m 644 "$src" "$dest"
  else die "copy it yourself: sudo install -m 644 $src $dest"; fi
}

# Systemd user units of the rendered farm, if this host has a user session manager.
user_systemd() { command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; }
units_dir() { printf '%s/systemd/user' "${XDG_CONFIG_HOME:-$HOME/.config}"; }
