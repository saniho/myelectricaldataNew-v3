#!/bin/bash
# Construit et lance MyElectricalData new en local (LXC, VM, poste de test).
#
# Usage :
#   ./deploy-test.sh                      # identifiants factices, port 127.0.0.1:8100
#   MED_CLIENT_ID=xxx MED_CLIENT_SECRET=yyy ./deploy-test.sh
#   PORT=18100 ./deploy-test.sh
#   BIND=0.0.0.0 ./deploy-test.sh         # UI accessible depuis l'extérieur (LXC)
#   MED_VERSION=2.26.0 ./deploy-test.sh   # version amont (défaut : Dockerfile)
#
# Prérequis : docker. Arrêt : docker rm -f med-test.
set -euo pipefail

IMAGE="${IMAGE:-med-test}"
NAME="${NAME:-med-test}"
PORT="${PORT:-8100}"
BIND="${BIND:-127.0.0.1}"
MED_VERSION="${MED_VERSION:-}"
ADDON_DIR="$(cd "$(dirname "$0")" && pwd)/myelectricaldata_new"
DATA="${DATA:-/opt/med/data}"

[ -d "$ADDON_DIR" ] || { echo "ERREUR : $ADDON_DIR introuvable (lancer depuis le dépôt)." >&2; exit 1; }
command -v docker >/dev/null || { echo "ERREUR : docker absent (apt install docker.io)." >&2; exit 1; }

# --- Construction ---
echo "Construction de $IMAGE..."
# BuildKit fournit BUILDPLATFORM, utilisé par le Dockerfile (« FROM --platform=$BUILDPLATFORM »).
# Avec le builder legacy (docker 20.10 des LXC), BUILDPLATFORM est vide et le build échoue.
export DOCKER_BUILDKIT=1
build_args=(--pull)
[ -n "$MED_VERSION" ] && build_args+=(--build-arg "MED_VERSION=$MED_VERSION")
docker build "${build_args[@]}" -t "$IMAGE" "$ADDON_DIR"

# --- Options ---
mkdir -p "$DATA"
if [ ! -s "$DATA/options.json" ]; then
  cat > "$DATA/options.json" <<JSON
{"med_client_id":"${MED_CLIENT_ID:-cli_test}","med_client_secret":"${MED_CLIENT_SECRET:-secret_test}","med_api_url":"https://www.v2.myelectricaldata.fr/api","debug":${DEBUG:-false},"periode_analyse":"defaut","periode_debut":"1/9","grafana_password":""}
JSON
  echo "options.json créé dans $DATA (identifiants factices)."
fi
# Le conteneur écrit secret_key, pg_password et PostgreSQL dans /data :
# le répertoire hôte doit être traversable par le user postgres du conteneur.
chmod 777 "$DATA"

# --- Démarrage ---
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" -v "$DATA:/data" -p "$BIND:$PORT:8100" "$IMAGE" >/dev/null

echec() {
  echo "ERREUR : $1" >&2
  echo "--- logs du conteneur ---" >&2
  docker logs "$NAME" 2>&1 | tail -80 >&2
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  exit 1
}

reponse=""
for _ in $(seq 1 60); do
  [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = "true" ] \
    || echec "le conteneur s'est arrêté pendant le démarrage."
  reponse=$(curl -fsS --max-time 3 "http://127.0.0.1:$PORT/api/ping" 2>/dev/null || true)
  [ -n "$reponse" ] && break
  sleep 2
done
case "$reponse" in
  *'"ok"'*) ;;
  *) echec "backend ne répond pas sur /api/ping : $reponse" ;;
esac
curl -fsS --max-time 3 "http://127.0.0.1:$PORT/" | grep -q '<div id="root"' \
  || echec "interface web non servie sur le port 8100."

version=$(docker exec "$NAME" sh -c 'echo "${MED_VERSION:-inconnue}"' 2>/dev/null || echo inconnue)
echo "OK : MyElectricalData $version (démarrage réel vérifié)."
if [ "$BIND" = "127.0.0.1" ]; then
  echo "  UI      : http://127.0.0.1:$PORT (locale ; BIND=0.0.0.0 pour l'ouvrir)"
else
  echo "  UI      : http://IP:$PORT"
fi
echo "  Logs    : docker logs -f $NAME"
echo "  Arrêt   : docker rm -f $NAME"
echo "  Données : $DATA (identifiants réels : éditer options.json puis relancer)"
