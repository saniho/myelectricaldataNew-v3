#!/bin/bash
# Crée un LXC Debian avec MyElectricalData (application autonome) : build, test et
# mise à jour automatique. Pas d'add-on Home Assistant, pas de PostgreSQL : un seul
# conteneur Docker avec SQLite.
#
# À exécuter sur l'hôte Proxmox VE, en root :
#   ./install-med-lxc.sh                     # CTID 200, IP via DHCP, stockage détecté
#   CTID=201 MEM=4096 ./install-med-lxc.sh   # paramètres surchargeables
#   IP=192.168.1.50/24,gw=192.168.1.1 ./install-med-lxc.sh   # IP statique
#
# Variables : CTID STORAGE BRIDGE DISK MEM CORES IP UNPRIVILEGED
#   UNPRIVILEGED=1 → LXC non privilégié (nesting+keyctl ; Docker y est moins fiable,
#   défaut privilégié recommandé pour un test).
set -euo pipefail

CTID="${CTID:-200}"
STORAGE="${STORAGE:-}"
BRIDGE="${BRIDGE:-vmbr0}"
DISK="${DISK:-8}"
MEM="${MEM:-4096}"
CORES="${CORES:-2}"
IP="${IP:-dhcp}"
CT_HOSTNAME="${CT_HOSTNAME:-med}"
UNPRIVILEGED="${UNPRIVILEGED:-0}"
REPO_RAW="https://raw.githubusercontent.com/saniho/myelectricaldataNew-v3/master"

command -v pct >/dev/null || { echo "ERREUR : pct introuvable — à exécuter sur le Proxmox VE." >&2; exit 1; }
[ "$(id -u)" = 0 ] || { echo "ERREUR : il faut être root sur l'hôte Proxmox." >&2; exit 1; }
if pct status "$CTID" >/dev/null 2>&1; then
  echo "ERREUR : le CTID $CTID existe déjà (pct status $CTID)." >&2
  exit 1
fi

# --- Stockage capable d'héberger le rootfs du conteneur ---
if [ -z "$STORAGE" ]; then
  STORAGE=$(pvesm status -content rootdir 2>/dev/null | awk 'NR > 1 && $3 == "active" {print $1; exit}')
fi
[ -n "$STORAGE" ] || { echo "ERREUR : aucun stockage rootdir actif (pvesm status -content rootdir)." >&2; exit 1; }

# --- Template Debian 12 (cherché sur tous les stockages vztmpl) ---
name=""
tmpl=""
for s in $(pvesm status -content vztmpl 2>/dev/null | awk 'NR > 1 && $3 == "active" {print $1}'); do
  name=$(pveam list "$s" 2>/dev/null | awk '/debian-12-standard/ {print $1; exit}' | xargs -r basename || true)
  if [ -n "$name" ]; then tmpl="$s:vztmpl/$name"; break; fi
done
if [ -z "$tmpl" ]; then
  echo "Téléchargement du template Debian 12 sur $STORAGE..."
  pveam update >/dev/null
  name=$(pveam available --section system | awk '/debian-12-standard/ {print $1}' | tail -1)
  [ -n "$name" ] || { echo "ERREUR : template debian-12 introuvable." >&2; exit 1; }
  pveam download "$STORAGE" "$name" >/dev/null
  tmpl="$STORAGE:vztmpl/$name"
fi

# --- Création du conteneur ---
features="nesting=1"
[ "$UNPRIVILEGED" = 1 ] && features="nesting=1,keyctl=1"
echo "Création du LXC $CTID ($tmpl, stockage $STORAGE, IP $IP)..."
pct create "$CTID" "$tmpl" \
  --hostname "$CT_HOSTNAME" \
  --ostype debian \
  --unprivileged "$UNPRIVILEGED" \
  --features "$features" \
  --rootfs "$STORAGE:$DISK" \
  --memory "$MEM" \
  --cores "$CORES" \
  --net0 "name=eth0,bridge=$BRIDGE,ip=$IP" \
  --onboot 1
pct start "$CTID"

# --- Attente du démarrage et du réseau ---
echo "Attente du démarrage du conteneur..."
ok=""
for _ in $(seq 1 60); do
  st=$(pct exec "$CTID" -- systemctl is-system-running 2>/dev/null || true)
  if [ "$st" = "running" ] || [ "$st" = "degraded" ]; then ok=1; break; fi
  sleep 2
done
[ -n "$ok" ] || { echo "ERREUR : le conteneur $CTID n'est pas monté." >&2; exit 1; }
ok=""
for _ in $(seq 1 30); do
  if pct exec "$CTID" -- getent hosts github.com >/dev/null 2>&1; then ok=1; break; fi
  sleep 2
done
[ -n "$ok" ] || { echo "ERREUR : pas de réseau/dns dans le conteneur (bridge $BRIDGE ?)." >&2; exit 1; }

# --- Bootstrap : docker, clone, build initial, timer de mise à jour ---
dir=$(cd "$(dirname "$0")" && pwd)
bootstrap="$dir/bootstrap.sh"
if [ ! -f "$bootstrap" ]; then
  echo "bootstrap.sh absent en local : récupération depuis GitHub."
  bootstrap=$(mktemp)
  curl -fsSL "$REPO_RAW/proxmox/bootstrap.sh" -o "$bootstrap"
fi
pct push "$CTID" "$bootstrap" /tmp/bootstrap.sh --perms 0755
pct exec "$CTID" -- /tmp/bootstrap.sh

ip=$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "Déployé : MyElectricalData dans le LXC $CTID."
echo "  Interface : http://$ip:8100"
echo "  Ping      : http://$ip:8100/api/ping"
echo "  Mises à jour : toutes les 6 h (journal : pct exec $CTID -- journalctl -u med-update)"
echo "  Logs      : pct exec $CTID -- docker logs -f med-test"
echo "  Identifiants Enedis : pct exec $CTID -- nano /opt/med/data/.env (puis relancer la MAJ)"
