#!/usr/bin/env bash
# Installs the DocChase on one Linux or macOS machine (single business, local models).
#   ./deploy/installer/install.sh              # office install
#   ./deploy/installer/install.sh --demo       # simulator demo, no real accounts needed
# Needs: Docker Engine 24+ with Compose v2. Checks the machine first and stops with a clear message.
set -euo pipefail
cd "$(dirname "$0")/../.."

DEMO=false
[[ "${1:-}" == "--demo" ]] && DEMO=true

say()  { printf '\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

say "Checking this machine"
command -v docker >/dev/null || fail "Docker is not installed. Install Docker Engine or Docker Desktop first."
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is missing (docker compose version)."
docker info >/dev/null 2>&1 || fail "Docker is installed but not running, or this user cannot use it."

if [[ "$(uname)" == "Darwin" ]]; then
  mem_gb=$(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 ))
  free_gb=$(df -g . | awk 'NR==2 {print $4}')
  fdesetup status 2>/dev/null | grep -q "On" || warn "FileVault disk encryption is off. Turn it on: documents are stored on this disk."
else
  mem_gb=$(( $(awk '/MemTotal/ {print $2}' /proc/meminfo) / 1024 / 1024 ))
  free_gb=$(df -BG --output=avail . | tail -1 | tr -dc '0-9')
  lsblk -o TYPE 2>/dev/null | grep -q crypt || warn "No encrypted disk found. Use full-disk encryption: documents are stored on this disk."
fi
cpus=$(getconf _NPROCESSORS_ONLN)
echo "    memory ${mem_gb} GB, CPUs ${cpus}, free disk ${free_gb} GB"

set -a; source versions.env; set +a
if $DEMO; then
  TEXT_MODEL=$CI_TEXT_MODEL; VISION_MODEL=$CI_VISION_MODEL; need_mem=8; need_disk=15
else
  TEXT_MODEL=$OFFICE_TEXT_MODEL; VISION_MODEL=$OFFICE_VISION_MODEL; need_mem=16; need_disk=40
fi
(( mem_gb >= need_mem )) || fail "Needs at least ${need_mem} GB of memory for ${TEXT_MODEL} and ${VISION_MODEL}."
(( free_gb >= need_disk )) || fail "Needs at least ${need_disk} GB of free disk."

if $DEMO; then
  say "Demo mode: using deploy/compose/demo.env (simulated WhatsApp and Tally)"
  cp deploy/compose/demo.env .env
  profiles=(--profile demo)
else
  if [[ ! -f .env ]]; then
    say "Creating .env with random secrets"
    cp .env.example .env
    rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }
    sed -i.bak -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 32)|" \
               -e "s|^DOCCHASE_SESSION_SECRET=.*|DOCCHASE_SESSION_SECRET=$(rand 48)|" \
               -e "s|^DOCCHASE_OWNER_PASSWORD=.*|DOCCHASE_OWNER_PASSWORD=$(rand 16)|" .env && rm .env.bak
    chmod 600 .env
    echo "    Fill in the WhatsApp and Tally settings in .env, then run this script again."
    echo "    The first owner password is in .env (DOCCHASE_OWNER_PASSWORD); change it after signing in."
    exit 0
  fi
  profiles=()
fi
sed -i.bak -e '/^DOCCHASE_TEXT_MODEL=/d' -e '/^DOCCHASE_VISION_MODEL=/d' .env && rm .env.bak
{ echo "DOCCHASE_TEXT_MODEL=${TEXT_MODEL}"; echo "DOCCHASE_VISION_MODEL=${VISION_MODEL}"; } >> .env

compose=(docker compose --env-file versions.env --env-file .env -f deploy/compose/compose.yaml "${profiles[@]}")
say "Building and starting"
"${compose[@]}" up -d --build postgres ollama
say "Downloading the local models (first time only; several GB)"
"${compose[@]}" run --rm models
"${compose[@]}" up -d --build
if $DEMO; then
  "${compose[@]}" exec -T app python -m app.seed scenario simulator/scenarios/ca-firm.yaml
fi
say "Ready: open http://localhost:8000"
$DEMO && echo "    Counterparty phones: http://localhost:8090   (sign in as owner / demo-owner-password)"
