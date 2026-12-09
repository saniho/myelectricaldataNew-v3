#!/bin/bash
# Construit et lance MyElectricalData (application autonome, mode client) en local.
# Un seul conteneur : front + API + SQLite. Pas d'add-on, pas de PostgreSQL.
#
# Usage :
#   ./deploy-test.sh                      # identifiants factices, port 127.0.0.1:8100
#   MED_CLIENT_ID=xxx MED_CLIENT_SECRET=yyy ./deploy-test.sh
#   PORT=18100 ./deploy-test.sh
#   BIND=0.0.0.0 ./deploy-test.sh         # UI accessible depuis l'extérieur (LXC)
#
# Prérequis : docker. Arrêt : docker rm -f med-test.
set -euo pipefail

IMAGE="${IMAGE:-myelectricaldata-client:local}"
NAME="${NAME:-med-test}"
PORT="${PORT:-8100}"
BIND="${BIND:-127.0.0.1}"
DATA="${DATA:-/opt/med/data}"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"

[ -f "$REPO_DIR/Dockerfile" ] || { echo "ERREUR : Dockerfile introuvable dans $REPO_DIR." >&2; exit 1; }
command -v docker >/dev/null || { echo "ERREUR : docker absent (apt install docker.io)." >&2; exit 1; }

# --- Construction ---
echo "Construction de $IMAGE..."
docker build --pull -t "$IMAGE" "$REPO_DIR"

# --- Configuration / données ---
mkdir -p "$DATA"
ENV_FILE="$DATA/.env"
if [ ! -s "$ENV_FILE" ]; then
  SECRET_KEY="${SECRET_KEY:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')}"
  cat > "$ENV_FILE" <<EOF
MED_CLIENT_ID=${MED_CLIENT_ID:-cli_test}
MED_CLIENT_SECRET=${MED_CLIENT_SECRET:-secret_test}
MED_API_URL=${MED_API_URL:-https://www.v2.myelectricaldata.fr/api}
SECRET_KEY=${SECRET_KEY}
TZ=${TZ:-Europe/Paris}
DEBUG=${DEBUG:-false}
EOF
  chmod 600 "$ENV_FILE"
  echo "$ENV_FILE créé (identifiants factices si non fournis)."
fi

# --- Démarrage ---
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --env-file "$ENV_FILE" -v "$DATA:/app/data" -p "$BIND:$PORT:80" "$IMAGE" >/dev/null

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
  || echec "interface web non servie sur le port $PORT."

echo "OK : MyElectricalData (application autonome, démarrage réel vérifié)."
if [ "$BIND" = "127.0.0.1" ]; then
  echo "  UI      : http://127.0.0.1:$PORT (locale ; BIND=0.0.0.0 pour l'ouvrir)"
else
  echo "  UI      : http://IP:$PORT"
fi
echo "  Logs    : docker logs -f $NAME"
echo "  Arrêt   : docker rm -f $NAME"
echo "  Données : $DATA (SQLite + $ENV_FILE ; identifiants réels : éditer .env puis relancer)"
