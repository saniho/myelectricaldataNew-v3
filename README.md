# MyElectricalData new — application autonome (mode client)

Interface web et API MyElectricalData new, réunies dans **un seul conteneur**, à
installer sur un LXC Debian (Proxmox) ou n'importe quelle machine avec Docker.

- **Aucun add-on Home Assistant** : ce dépôt n'est plus un dépôt d'add-ons.
- **Aucun patch appliqué à la construction** : le code de l'application est ici,
  tel quel, dans `apps/` (front `apps/web`, API `apps/api`).
- **SQLite intégré** : un fichier dans le volume `/app/data`, pas de PostgreSQL.

Ce dépôt est un fork de [MyElectricalData new](https://github.com/MyElectricalData/myelectricaldata_new)
(2.28.0) avec les fonctionnalités locales suivantes intégrées au code :

- écran **Logs** : état des connexions aux APIs et dernier code de réponse HTTP
  par type d'appel (consommation, production, puissance, Tempo, EcoWatt, Zen Flex,
  exports Home Assistant / MQTT / VictoriaMetrics) ;
- **heures creuses saisonnières** ;
- **offres week-end** ;
- synchro de l'**offre choisie** ;
- préfixe des **statistiques Home Assistant** ;
- réglages de **connexion MyElectricalData** éditables dans Préférences ;
- prise en charge d'un déploiement sous **sous-chemin** (reverse proxy).

## Démarrage rapide

```bash
cp .env.local-client.example .env    # renseigner MED_CLIENT_ID et MED_CLIENT_SECRET
docker compose -f docker-compose.client.yml up -d --build
```

Interface : <http://localhost:8100>

Les identifiants se créent sur <https://www.v2.myelectricaldata.fr> → Paramètres → API.

## Déploiement sur un LXC Proxmox

Sur l'hôte Proxmox, en root :

```bash
git clone https://github.com/saniho/myelectricaldataNew-v3.git
cd myelectricaldataNew-v3
./proxmox/install-med-lxc.sh          # CTID 200, IP DHCP, stockage détecté
```

Le script crée le LXC Debian, installe Docker, construit l'image, vérifie le
démarrage réel (`/api/ping` et l'interface), puis active un **timer systemd qui
vérifie les mises à jour toutes les 6 h** : nouvelles commits du dépôt →
reconstruction et redémarrage automatiques (les données de `/opt/med/data` sont
conservées, l'ancien conteneur reste en place si la construction échoue).

- Interface : `http://IP-du-LXC:8100`
- Journal des mises à jour : `pct exec 200 -- journalctl -u med-update`
- Identifiants : éditer `/opt/med/data/.env` puis `systemctl restart med-update`
  (ou `pct exec 200 -- systemctl start med-update`)

## Sans Proxmox (LXC, VM, poste de test)

```bash
./deploy-test.sh                      # identifiants factices, 127.0.0.1:8100
MED_CLIENT_ID=xxx MED_CLIENT_SECRET=yyy ./deploy-test.sh
BIND=0.0.0.0 ./deploy-test.sh         # UI accessible depuis le réseau
PORT=18100 ./deploy-test.sh
```

Données et configuration : `/opt/med/data` (`myelectricaldata.db` + `.env`).
Arrêt : `docker rm -f med-test`.

## Développement

```bash
make dev          # front + API en mode développement
make test         # tests
make lint
```

Voir `CLAUDE.md` et `docs/` pour l'architecture du projet amont.
