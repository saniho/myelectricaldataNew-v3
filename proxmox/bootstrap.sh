#!/bin/bash
# Prépare le LXC : docker, clone du dépôt, build initial, timer de mise à jour.
# Exécuté à l'intérieur du LXC par install-med-lxc.sh (idempotent).
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
log() { echo "[bootstrap] $*"; }

log "Installation des paquets..."
apt-get update -y
apt-get install -y --no-install-recommends docker.io git curl jq ca-certificates python3
systemctl enable --now docker

log "Clone du dépôt..."
mkdir -p /opt/med
cd /opt/med
if [ -d repo/.git ]; then
  git -C repo pull --ff-only --quiet
else
  git clone --quiet https://github.com/saniho/myelectricaldataNew-v3.git repo
fi
cd repo

log "Installation du service de mise à jour..."
# La copie /opt/med/med-update.sh évite d'exécuter le script pendant que
# « git pull » réécrit le fichier. Elle est rafraîchie à chaque bootstrap.
install -m 0755 proxmox/med-update.sh /opt/med/med-update.sh
install -m 0644 proxmox/med-update.service proxmox/med-update.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now med-update.timer

log "Build initial et démarrage vérifié..."
systemctl start med-update.service

log "Terminé."
