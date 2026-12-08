# Add-ons Home Assistant (fork de Marlboro62/hassio-addons)

[![MyElectricalData new](https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsaniho%2FmyelectricaldataNew-v3%2Fmaster%2Fmyelectricaldata_new%2Fconfig.yaml&query=%24.version&label=MyElectricalData%20new&color=41BDF5)](https://github.com/saniho/myelectricaldataNew-v3/tree/master/myelectricaldata_new)
[![Bêta](https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fsaniho%2FmyelectricaldataNew-v3%2Ftest-myelectricaldata-new%2Fmyelectricaldata_new%2Fconfig.yaml&query=%24.version&label=b%C3%AAta&color=orange)](https://github.com/saniho/myelectricaldataNew-v3/tree/test-myelectricaldata-new/myelectricaldata_new)
[![Add-on Home Assistant](https://img.shields.io/badge/Home%20Assistant-add--on-41BDF5.svg)](https://www.home-assistant.io/addons/)
[![Architectures](https://img.shields.io/badge/arch-amd64%20%7C%20aarch64-41BDF5.svg)](https://github.com/saniho/myelectricaldataNew-v3/blob/master/myelectricaldata_new/config.yaml)
[![Licence](https://img.shields.io/github/license/saniho/myelectricaldataNew-v3)](LICENSE)
[![Build bêta](https://img.shields.io/github/actions/workflow/status/saniho/myelectricaldataNew-v3/myelectricaldata-new-beta.yml?branch=master&label=build%20b%C3%AAta)](https://github.com/saniho/myelectricaldataNew-v3/actions/workflows/myelectricaldata-new-beta.yml)

Ce dépôt est un fork de [Marlboro62/hassio-addons](https://github.com/Marlboro62/hassio-addons), repris après l'arrêt du développement public annoncé par Marlboro62 le 07/12/2026. Il reste attaché au projet amont [MyElectricalData new](https://github.com/MyElectricalData/myelectricaldata_new), dont il suit les releases.

Ce qui change par rapport à l'original :

- l'add-on v1 (`enedisgateway2mqtt`) et l'import de son historique (`import_v1`) ont été retirés ;
- les correctifs locaux sont renumérotés (`01-` à `07-`) et rejoués sur MyElectricalData **2.28.0** ;
- la CI construit les images amd64/aarch64 et **démarre réellement le conteneur** (PostgreSQL, migrations, backend, nginx) à chaque exécution ; la publication sur Docker Hub est désactivée en attendant le secret `DOCKERHUB_TOKEN`.

| Add-on | Description |
| --- | --- |
| [MyElectricalData new](myelectricaldata_new) | Mode client de [MyElectricalData new](https://github.com/MyElectricalData/myelectricaldata_new) : interface web, synchro Linky/Tempo, PostgreSQL intégré. |

## 🧩 Fait partie de l'écosystème MyElectricalData new

Ces projets sont **non officiels**, sans lien avec l'équipe MyElectricalData. Ils s'appuient sur le [mode client de MyElectricalData new](https://github.com/MyElectricalData/myelectricaldata_new), relié à la passerelle [www.v2.myelectricaldata.fr](https://www.v2.myelectricaldata.fr). Ils restent ceux de Marlboro62, non repris par ce fork.

| Projet | Rôle |
| --- | --- |
| **Add-on Home Assistant (ce dépôt)** | Installe le mode client dans Home Assistant (interface web, synchro Linky/Tempo, PostgreSQL intégré) |
| [Script Proxmox (LXC)](https://github.com/Marlboro62/myelectricaldata-proxmox) | Déploie le mode client dans un conteneur LXC Proxmox, sans Docker |
| [Carte Lovelace](https://github.com/Marlboro62/content-card-linky-new) | Affiche conso, Tempo, coût et puissance max dans un tableau de bord Home Assistant |
| [Carte Linky Appareils](https://github.com/Marlboro62/linky-appareils-card) | Coûts par circuit et par appareil (jour, mois, cycle), au tarif en cours |
| [Carte Linky Solaire](https://github.com/Marlboro62/linky-solaire-card) | Produit, importé et exporté jour par jour, autoconsommation |
| [Dashboards Grafana](https://github.com/Marlboro62/myelectricaldata-new-grafana) | Analyse la base PostgreSQL de l'add-on (Linky, Tempo, coûts) |
| [Thème Home Assistant](https://github.com/Marlboro62/hassio-addons/tree/master/themes) | Couleurs de la carte Linky en clair et sombre, et les 6 couleurs Tempo dans le tableau Énergie ([démo](https://marlboro62.github.io/hassio-addons/theme/)) |

## Installation

En un clic : ouvre Home Assistant et propose d'ajouter le dépôt.

[![Ajouter le dépôt stable à Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fsaniho%2FmyelectricaldataNew-v3) version stable

[![Ajouter le dépôt bêta à Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fsaniho%2FmyelectricaldataNew-v3%23test-myelectricaldata-new) version bêta (facultatif)

Ou à la main, dans Home Assistant : **Paramètres → Applications → Boutique → ⋮ → Dépôts**, puis ajouter :

- `https://github.com/saniho/myelectricaldataNew-v3` : version stable, add-on « MyElectricalData new » ;
- `https://github.com/saniho/myelectricaldataNew-v3#test-myelectricaldata-new` (facultatif) : version bêta, add-on « MyElectricalData New Beta ».

> **Publication des images** : la CI construit et vérifie les images sans les envoyer sur Docker Hub. Tant que le secret `DOCKERHUB_TOKEN` n'est pas configuré, la boutique ne peut donc pas télécharger l'add-on ; dans ce cas, construisez l'image localement (`docker build myelectricaldata_new`).

## Quelle version installer ?

Si vous ajoutez les deux dépôts, la boutique affiche deux sections : la stable et la branche de test (MyElectricalData New Beta).

| | MyElectricalData new | MyElectricalData New Beta |
| --- | --- | --- |
| Statut | Stable | Expérimental, pour tester les nouveautés |
| Matériel | PC (amd64) et Raspberry Pi 4 ou 5 | PC (amd64) et Raspberry Pi 4 ou 5 (aarch64, HAOS 64 bits, 2 Go de RAM minimum) |
| Interface web | Ingress (accès direct désactivé par défaut) | Ingress (accès direct désactivé par défaut) |
| Données | base propre à l'add-on | base séparée |

Les deux peuvent être installés côte à côte, mais **évitez de les faire tourner en même temps en continu** : ils utilisent le même compte et se partagent le quota journalier de la passerelle. Pour la plupart des utilisateurs, la version stable suffit.

## Tester dans un LXC Proxmox

Le dépôt fournit un déploiement autonome dans un conteneur LXC (test hors Home Assistant, avec Docker) :

```bash
# sur l'hôte Proxmox, en root
git clone https://github.com/saniho/myelectricaldataNew-v3.git
cd myelectricaldataNew-v3
./proxmox/install-med-lxc.sh          # CTID 200, IP DHCP, stockage détecté
```

Le script crée le LXC Debian, installe Docker, construit l'image, vérifie le démarrage réel (PostgreSQL, `/api/ping`, interface) puis active un **timer systemd qui vérifie les mises à jour toutes les 6 h** : nouvelles commits du fork et dernière release amont → reconstruction et redémarrage automatiques (les données de `/opt/med/data` sont conservées, l'ancien conteneur reste en place si la construction échoue).

- Interface : `http://IP-du-LXC:8100`
- Journal des mises à jour : `pct exec 200 -- journalctl -u med-update`
- Vrais identifiants Enedis : éditer `/opt/med/data/options.json` dans le LXC
- Sans Proxmox : `./deploy-test.sh` fait la même chose sur n'importe quelle machine avec Docker
