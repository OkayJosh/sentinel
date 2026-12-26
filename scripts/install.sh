#!/usr/bin/env bash
# Sentinel Local Installer — macOS, Linux (Ubuntu/Debian/Arch), and Fedora/RHEL
# Usage:
#   curl -fsSL https://sentinel.etentlabs.com/install.sh | bash
#   bash scripts/install.sh [--dry-run] [--skip-start] [--no-sudo] [--dir PATH] [--repo URL]

set -euo pipefail

REPO_URL="${SENTINEL_REPO_URL:-https://github.com/OkayJosh/sentinel.git}"
INSTALL_DIR="${SENTINEL_HOME:-$HOME/.sentinel/app}"
PORT="${SENTINEL_PORT:-8091}"
DRY_RUN=0
SKIP_START=0
NO_SUDO=0

for arg in "$@"; do
  case "$arg" in
    --dry-run|--check-only) DRY_RUN=1 ;;
    --skip-start) SKIP_START=1 ;;
    --no-sudo) NO_SUDO=1 ;;
    --dir=*) INSTALL_DIR="${arg#*=}" ;;
    --repo=*) REPO_URL="${arg#*=}" ;;
    -h|--help)
      echo "Sentinel Local Installer (macOS / Linux / Fedora)"
      echo "Options: --dry-run, --skip-start, --no-sudo, --dir=PATH, --repo=URL"
      exit 0
      ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

log() { printf '[sentinel] %s\n' "$*"; }
err() { printf '[sentinel] ERROR: %s\n' "$*" >&2; }

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

sudo_cmd() {
  if [[ "$NO_SUDO" -eq 1 || "${EUID:-$(id -u)}" -eq 0 ]]; then
    run_cmd "$@"
  elif command -v sudo >/dev/null 2>&1; then
    run_cmd sudo "$@"
  else
    err "sudo is required to install system packages (re-run as root or install manually)."
    exit 1
  fi
}

detect_os() {
  local uname_s
  uname_s="$(uname -s)"
  case "$uname_s" in
    Darwin)
      OS="macos"
      DISTRO="macos"
      ;;
    Linux)
      OS="linux"
      if [[ -r /etc/os-release ]]; then
        # shellcheck disable=SC1091
        source /etc/os-release
        DISTRO="${ID:-linux}"
        DISTRO_LIKE="${ID_LIKE:-}"
      else
        DISTRO="linux"
        DISTRO_LIKE=""
      fi
      ;;
    *)
      err "Unsupported OS '$uname_s'. On Windows, run: irm https://sentinel.etentlabs.com/install.ps1 | iex"
      exit 1
      ;;
  esac
}

install_macos_deps() {
  log "Detected macOS."
  if ! command -v brew >/dev/null 2>&1; then
    log "Homebrew not found — installing Homebrew..."
    run_cmd /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    if [[ "$DRY_RUN" -eq 0 ]]; then
      if [[ -x /opt/homebrew/bin/brew ]]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
      elif [[ -x /usr/local/bin/brew ]]; then
        eval "$(/usr/local/bin/brew shellenv)"
      fi
    fi
  fi
  if ! command -v git >/dev/null 2>&1; then
    log "Installing git via Homebrew..."
    run_cmd brew install git
  fi
  if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker Desktop via Homebrew..."
    run_cmd brew install --cask docker
  fi
  if [[ "$DRY_RUN" -eq 0 ]] && ! docker info >/dev/null 2>&1; then
    log "Launching Docker Desktop..."
    open -a Docker || true
  fi
}

install_fedora_deps() {
  log "Detected Fedora/RHEL-family distro ($DISTRO)."
  sudo_cmd dnf -y install dnf-plugins-core git curl ca-certificates
  if ! command -v docker >/dev/null 2>&1; then
    log "Adding official Docker CE repository for Fedora..."
    if [[ "$DISTRO" == "fedora" ]]; then
      sudo_cmd dnf-3 config-manager --add-repo https://download.docker.com/linux/fedora/docker-ce.repo 2>/dev/null \
        || sudo_cmd dnf config-manager addrepo --from-repofile=https://download.docker.com/linux/fedora/docker-ce.repo \
        || sudo_cmd dnf config-manager --add-repo https://download.docker.com/linux/fedora/docker-ce.repo
    else
      sudo_cmd dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
    fi
    log "Installing Docker Engine, Buildx, and Compose plugin..."
    sudo_cmd dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  elif ! docker compose version >/dev/null 2>&1; then
    log "Installing docker-compose-plugin..."
    sudo_cmd dnf -y install docker-compose-plugin
  fi
  if command -v systemctl >/dev/null 2>&1; then
    sudo_cmd systemctl enable --now docker
  fi
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    sudo_cmd usermod -aG docker "${USER:-$(id -un)}" || true
    log "Note: if Docker permission is denied later, log out & back in (or run 'newgrp docker')."
  fi
}

install_debian_deps() {
  log "Detected Debian/Ubuntu-family distro ($DISTRO)."
  sudo_cmd apt-get update -y
  sudo_cmd apt-get install -y ca-certificates curl git gnupg
  if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker Engine via official get.docker.com script..."
    if [[ "$DRY_RUN" -eq 1 ]]; then
      printf '[dry-run] curl -fsSL https://get.docker.com | sh\n'
    elif [[ "$NO_SUDO" -eq 1 || "${EUID:-$(id -u)}" -eq 0 ]]; then
      curl -fsSL https://get.docker.com | sh
    else
      curl -fsSL https://get.docker.com | sudo sh
    fi
  elif ! docker compose version >/dev/null 2>&1; then
    sudo_cmd apt-get install -y docker-compose-plugin
  fi
  if command -v systemctl >/dev/null 2>&1; then
    sudo_cmd systemctl enable --now docker
  fi
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    sudo_cmd usermod -aG docker "${USER:-$(id -un)}" || true
  fi
}

install_arch_deps() {
  log "Detected Arch-family distro ($DISTRO)."
  sudo_cmd pacman -Sy --noconfirm git curl docker docker-compose
  if command -v systemctl >/dev/null 2>&1; then
    sudo_cmd systemctl enable --now docker
  fi
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    sudo_cmd usermod -aG docker "${USER:-$(id -un)}" || true
  fi
}

install_dependencies() {
  if [[ "$OS" == "macos" ]]; then
    install_macos_deps
    return
  fi
  case "$DISTRO" in
    fedora|rhel|centos|rocky|almalinux|nobara|bazzite)
      install_fedora_deps
      ;;
    ubuntu|debian|pop|linuxmint|elementary|kali)
      install_debian_deps
      ;;
    arch|manjaro|endeavouros)
      install_arch_deps
      ;;
    *)
      if [[ "${DISTRO_LIKE:-}" == *fedora* || "${DISTRO_LIKE:-}" == *rhel* ]]; then
        install_fedora_deps
      elif [[ "${DISTRO_LIKE:-}" == *debian* || "${DISTRO_LIKE:-}" == *ubuntu* ]]; then
        install_debian_deps
      elif [[ "${DISTRO_LIKE:-}" == *arch* ]]; then
        install_arch_deps
      else
        err "Unsupported Linux distribution '$DISTRO'. Install Docker Engine + docker compose plugin manually, then re-run."
        exit 1
      fi
      ;;
  esac
}

wait_for_docker() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] wait for docker daemon\n'
    return 0
  fi
  local retries=30
  until docker info >/dev/null 2>&1; do
    retries=$((retries - 1))
    if [[ "$retries" -le 0 ]]; then
      err "Docker daemon is not responding. Start Docker and re-run this script."
      exit 1
    fi
    sleep 2
  done
}

sync_repo() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] clone/update %s -> %s\n' "$REPO_URL" "$INSTALL_DIR"
    return 0
  fi
  mkdir -p "$(dirname "$INSTALL_DIR")"
  if [[ -d "$INSTALL_DIR/.git" ]]; then
    log "Updating Sentinel in $INSTALL_DIR..."
    git -C "$INSTALL_DIR" pull --ff-only
  else
    log "Cloning Sentinel into $INSTALL_DIR..."
    git clone "$REPO_URL" "$INSTALL_DIR"
  fi
}

setup_env() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] ensure %s/.env exists from .env.sample\n' "$INSTALL_DIR"
    return 0
  fi
  if [[ ! -f "$INSTALL_DIR/.env" ]]; then
    if [[ -f "$INSTALL_DIR/.env.sample" ]]; then
      cp "$INSTALL_DIR/.env.sample" "$INSTALL_DIR/.env"
    else
      touch "$INSTALL_DIR/.env"
    fi
    log "Created default .env at $INSTALL_DIR/.env"
  fi
}

start_stack() {
  if [[ "$SKIP_START" -eq 1 ]]; then
    log "Skipping container startup (--skip-start)."
    return 0
  fi
  local compose_file="docker-compose.local.yaml"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] docker compose -f %s/%s up --build -d\n' "$INSTALL_DIR" "$compose_file"
    return 0
  fi
  if [[ ! -f "$INSTALL_DIR/$compose_file" ]]; then
    compose_file="docker-compose-dev.yaml"
  fi
  log "Starting Sentinel stack (Postgres 16 + API + Worker)..."
  docker compose -f "$INSTALL_DIR/$compose_file" up --build -d

  log "Waiting for http://127.0.0.1:${PORT}/healthz ..."
  local tries=45
  until curl -sf "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; do
    tries=$((tries - 1))
    if [[ "$tries" -le 0 ]]; then
      err "Sentinel API did not become healthy in time. Check logs: docker compose -f $INSTALL_DIR/$compose_file logs"
      exit 1
    fi
    sleep 2
  done
}

main() {
  detect_os
  log "Sentinel installer starting (os=$OS, distro=$DISTRO, dry_run=$DRY_RUN)."
  install_dependencies
  if [[ "$SKIP_START" -eq 0 ]]; then
    wait_for_docker
  fi
  sync_repo
  setup_env
  start_stack
  log "Ready!"
  log "  Live Dashboard: http://127.0.0.1:${PORT}/ui"
  log "  API Docs:       http://127.0.0.1:${PORT}/docs"
  log "  Landing:        http://127.0.0.1:${PORT}/"
}

main "$@"
