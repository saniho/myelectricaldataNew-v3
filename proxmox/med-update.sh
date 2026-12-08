#!/bin/bash
# Vérifie les mises à jour (commits du fork, version du Dockerfile) et reconstruit si besoin.
# Appelé par med-update.timer toutes les 6 h (et au bootstrap).
# Si la construction échoue, l'ancien conteneur reste intact : deploy-test.sh
# fait « docker build » avant d'arrêter le conteneur en place.
set -euo pipefail

REPO=/opt/med/repo
export DATA="${DATA:-/opt/med/data}"
export BIND="${BIND:-0.0.0.0}"
STATE="$DATA/.build-state"

log() { echo "[mise à jour] $*"; }

# --- Dernières commits du fork ---
cd "$REPO"
git fetch --quiet origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/master)" ]; then
  log "Nouvelles commits : fast-forward sur origin/master."
  git merge --ff-only --quiet origin/master
fi
head=$(git rev-parse HEAD)

# Version cible : celle épinglée dans le Dockerfile du fork (validée avec les
# patches), et non la dernière release amont : un patch qui ne s'applique plus
# sur une nouvelle release ne doit pas casser le déploiement local. La CI bêta
# et un commit sur le Dockerfile servent à monter de version.
med=$(sed -n 's/^ARG MED_VERSION=//p' myelectricaldata_new/Dockerfile)
if [ -z "$med" ]; then
  log "ARG MED_VERSION introuvable dans le Dockerfile : rien à faire."
  exit 0
fi

# --- Rien à faire ? (nouvelles commits, version changée, ou options.json modifié) ---
rebuild=0
if [ "$(cat "$STATE" 2>/dev/null || true)" != "$med $head" ]; then rebuild=1; fi
if [ "$DATA/options.json" -nt "$STATE" ]; then rebuild=1; fi
if [ "$rebuild" = 0 ]; then
  log "à jour (version $med, commit ${head:0:7}) : rien à faire."
  exit 0
fi

log "Construction de MyElectricalData $med..."
DATA="$DATA" BIND="$BIND" MED_VERSION="$med" "$REPO/deploy-test.sh"
echo "$med $head" >"$STATE"
log "Terminé : version $med, commit ${head:0:7}."
