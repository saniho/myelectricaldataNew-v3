#!/bin/bash
# Vérifie les mises à jour (fork + release amont) et reconstruit si besoin.
# Appelé par med-update.timer toutes les 6 h (et au bootstrap).
# Si la construction échoue, l'ancien conteneur reste intact : deploy-test.sh
# fait « docker build » avant d'arrêter le conteneur en place.
set -euo pipefail

REPO=/opt/med/repo
export DATA="${DATA:-/opt/med/data}"
export BIND="${BIND:-0.0.0.0}"
STATE="$DATA/.build-state"

log() { echo "[mise à jour] $*"; }

# Même source que la CI bêta : dernière release non-préliminaire de l'amont.
med=$(curl -fsSL https://api.github.com/repos/MyElectricalData/myelectricaldata_new/releases/latest \
  | jq -r .tag_name)
if [ -z "$med" ] || [ "$med" = "null" ]; then
  log "release amont introuvable (API GitHub) : rien à faire."
  exit 0
fi

# --- Dernières commits du fork ---
cd "$REPO"
git fetch --quiet origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/master)" ]; then
  log "Nouvelles commits : fast-forward sur origin/master."
  git merge --ff-only --quiet origin/master
fi
head=$(git rev-parse HEAD)

# --- Rien à faire ? ---
if [ "$(cat "$STATE" 2>/dev/null || true)" = "$med $head" ]; then
  log "à jour (amont $med, commit ${head:0:7}) : rien à faire."
  exit 0
fi

log "Construction de MyElectricalData $med..."
DATA="$DATA" BIND="$BIND" MED_VERSION="$med" "$REPO/deploy-test.sh"
echo "$med $head" >"$STATE"
log "Terminé : amont $med, commit ${head:0:7}."
