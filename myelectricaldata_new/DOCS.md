# Documentation

## Configuration

| Option | Défaut | Description |
|---|---|---|
| `med_client_id` | vide | Client ID (format `cli_...`), dans Paramètres > API sur www.v2.myelectricaldata.fr |
| `med_client_secret` | vide | Client Secret associé |
| `med_api_url` | `https://www.v2.myelectricaldata.fr/api` | URL de la passerelle. Ne la modifiez que pour un serveur auto-hébergé |
| `debug` | `false` | Logs détaillés du backend |
| `periode_analyse` | `defaut` | Période des statistiques annuelles : `defaut`, `tempo`, `glissante`, `calendaire` ou `personnalisee`. Voir [Période d'analyse](#période-danalyse) |
| `periode_debut` | `1/9` | Date de début de la période, au format `jj/mm` (par exemple `13/10`). Utilisée pour la période personnalisée |
| `grafana_password` | vide | Mot de passe de l'utilisateur PostgreSQL en lecture seule. Voir [Accès Grafana](#accès-grafana-optionnel) |

## Interface web

Bouton **Ouvrir l'interface utilisateur web**, ou la barre latérale de Home Assistant. La connexion est automatique (utilisateur local).

### Accès direct (désactivé par défaut)

L'accès direct par le port 8100 est désactivé par défaut : il n'a **pas de mot de passe**, et l'API qu'il donne renvoie aussi les réglages des exports, dont le **jeton Home Assistant** et le **mot de passe MQTT**. Tout appareil du réseau local pourrait les lire.

- Pour l'activer malgré tout : section **Réseau** de l'add-on, renseignez un port pour `8100/tcp` (par exemple `8100`), puis redémarrez. L'interface répond alors sur `http://<ip-de-home-assistant>:<port>`. Réservez-le à un réseau de confiance, et ne l'exposez jamais sur Internet : utilisez un VPN.
- Si vous avez déjà enregistré la section **Réseau** (par exemple pour Grafana), Home Assistant conserve vos ports : videz vous-même celui de `8100/tcp`, puis redémarrez.
- Si le port a été accessible depuis Internet ou à des appareils inconnus, remplacez le jeton Home Assistant et le mot de passe MQTT.

### Heures creuses saisonnières (bêta)

Avec la réforme des heures creuses, les plages peuvent différer entre l'**hiver** (1er novembre → 31 mars) et l'**été** (1er avril → 31 octobre). Sur le tableau de bord, dans la carte du PDL, sous **Heures creuses** :

1. cochez **Heures creuses saisonnières** ;
2. indiquez la date du changement (**À partir du**) et les plages de chaque saison (celles données par votre fournisseur) ;
3. cliquez sur **Enregistrer**.

Avant cette date, et pour une saison sans plage, les heures creuses habituelles s'appliquent : l'historique n'est pas recalculé avec les nouvelles plages. Les pages Consommation (kWh et €) et l'export Home Assistant (HC, HP et coûts de la carte Linky) suivent la saison du jour. Sans effet avec une offre **Tempo** : ses heures creuses restent de 22h à 6h toute l'année (hors réforme). La synchronisation avec la passerelle ne les efface pas.

## Export vers Home Assistant

Dans l'interface web, onglet **Export > Home Assistant** :
- URL : `http://homeassistant:8123`
- Token : un jeton d'accès longue durée (Profil > Sécurité dans Home Assistant)

Cet export alimente notamment la [carte Lovelace](https://github.com/Marlboro62/content-card-linky-new).

## Accès Grafana (optionnel)

L'add-on peut ouvrir sa base PostgreSQL en **lecture seule** pour Grafana.

1. Dans l'onglet **Configuration**, définissez `grafana_password` (choisissez un mot de passe solide), puis redémarrez l'add-on.
2. Dans la section **Réseau** de l'add-on, renseignez un port pour `5432/tcp` (par exemple `5432`). Par défaut, il n'est pas exposé.
3. Dans Grafana (version 11 ou plus récente), ajoutez une source de données **PostgreSQL** :
   - Host : `<ip-de-home-assistant>:5432`
   - Database : `myelectricaldata_client`
   - User : `grafana_ro`
   - Password : la valeur de `grafana_password`
   - TLS/SSL Mode : `disable`
4. Importez les [dashboards prêts à l'emploi](https://github.com/Marlboro62/myelectricaldata-new-grafana).

⚠️ La connexion PostgreSQL n'est **pas chiffrée** (pas de SSL). Comme pour le port 8100, n'exposez jamais le port 5432 sur Internet : réservez-le à votre réseau local, ou limitez-le à l'adresse de votre serveur Grafana avec votre pare-feu.

## Synchronisation

Les données sont synchronisées toutes les 30 minutes. Les périodes manquantes sont récupérées automatiquement.

## Sauvegarde

La base PostgreSQL et les secrets sont dans le dossier `/data` de l'add-on, inclus dans les sauvegardes Home Assistant.

## Dépannage

- La première ligne du **Journal** indique la version amont utilisée.
- Activez l'option `debug` pour plus de détails.
- Les problèmes liés à l'add-on se signalent sur [ce dépôt](https://github.com/saniho/myelectricaldataNew-v3/issues).
- Les problèmes liés à MyElectricalData lui-même se signalent sur [myelectricaldata_new](https://github.com/MyElectricalData/myelectricaldata_new/issues).

## Connexion MyElectricalData

La page **Préférences** contient la carte **Connexion MyElectricalData** : URL de la passerelle, `client_id` et `client_secret`. Les valeurs y sont enregistrées en base et appliquées immédiatement, sans redémarrer l'add-on ; elles remplacent les options `med_api_url`, `med_client_id` et `med_client_secret`. Le secret n'est jamais réaffiché : laissez le champ vide pour conserver celui déjà enregistré.

## Période d'analyse

La page **Préférences** (menu en bas à gauche de l'interface) permet de choisir la période des statistiques annuelles : année Tempo, glissante, calendaire ou date personnalisée (par exemple le 13 octobre pour une facture annuelle du 13/10 au 12/10). L'option « Période d'analyse » de l'onglet Configuration permet aussi de l'imposer à tous les navigateurs ; laissez-la sur « defaut » si vous préférez régler depuis l'interface.
