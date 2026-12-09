#!/bin/bash
# Vérifie les mises à jour (commits du dépôt) et reconstruit si besoin.
# Appelé par med-update.timer toutes les 6 h (et au bootstrap).
# Si la construction échoue, l'ancien conteneur reste intact : deploy-test.sh
# fait « docker build » avant d'arrêter le conteneur en place.
set -euo pipefail

REPO=/opt/med/repo
export DATA="${DATA:-/opt/med/data}"
export BIND="${BIND:-0.0.0.0}"
STATE="$DATA/.build-state"

log() { echo "[mise à jour] $*"; }

# --- Dernières commits du dépôt ---
cd "$REPO"
git fetch --quiet origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/master)" ]; then
  log "Nouvelles commits : fast-forward sur origin/master."
  git merge --ff-only --quiet origin/master
fi
head=$(git rev-parse HEAD)

# --- Rien à faire ? (nouvelles commits ou configuration modifiée) ---
rebuild=0
if [ "$(cat "$STATE" 2>/dev/null || true)" != "$head" ]; then rebuild=1; fi
if [ "$DATA/.env" -nt "$STATE" ]; then rebuild=1; fi
if [ "$rebuild" = 0 ]; then
  log "à jour (commit ${head:0:7}) : rien à faire."
  exit 0
fi

log "Construction de MyElectricalData (commit ${head:0:7})..."
DATA="$DATA" BIND="$BIND" "$REPO/deploy-test.sh"
echo "$head" >"$STATE"
log "Terminé : commit ${head:0:7}."
