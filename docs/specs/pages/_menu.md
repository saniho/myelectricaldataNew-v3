# Ordre du menu latéral

Ce document définit l'ordre d'affichage des éléments dans le menu de navigation gauche.

Le menu est **regroupé en sections** (titres en petites capitales) pour rester lisible :
chaque section porte un titre, sauf la première (« Données »), qui suit directement le logo.

## Structure du menu

### Section Données (tous les modes)

| #   | Route               | Label           | Icône        | Mode    |
| --- | ------------------- | --------------- | ------------ | ------- |
| 1   | `/dashboard`        | Tableau de bord | `Home`       | Tous    |
| 2   | `/consumption_*`    | Consommation    | `TrendingUp` | Tous    |
| 2.1 | `/consumption_kwh`  | → En kWh        | `TrendingUp` | Tous    |
| 2.2 | `/consumption_euro` | → En €          | `Euro`       | Tous    |
| 3   | `/production`       | Production      | `Sun`        | Tous    |
| 4   | `/balance`          | Bilan           | `Scale`      | Tous    |

### Section Outils (Mode Serveur uniquement)

| #   | Route          | Label       | Icône        | Mode                     |
| --- | -------------- | ----------- | ------------ | ------------------------ |
| 5   | `/simulator`   | Simulateur  | `Calculator` | Serveur                  |
| 6   | `/contribute`  | Contribuer  | `Users`      | Serveur (badge compteur) |

### Section Offres (tous les modes)

| #   | Route        | Label   | Icône        |
| --- | ------------ | ------- | ------------ |
| 7   | `/catalogue` | Catalogue | `BookOpen`  |
| 8   | `/tempo`     | Tempo   | `Calendar`   |
| 9   | `/zen-flex`  | Zen Flex| `CalendarDays`|
| 10  | `/ecowatt`   | EcoWatt | `Zap`        |
| 11  | `/france`    | France  | `Activity`   |

### Section Administration (Mode Serveur, Admin uniquement)

| #    | Route                  | Label             | Notes               |
| ---- | ---------------------- | ----------------- | ------------------- |
| 12   | `/admin`               | Administration    | `Shield`            |
| 12.1 | `/admin`               | → Tableau de bord |                     |
| 12.2 | `/admin/users`         | → Utilisateurs    |                     |
| 12.3 | `/admin/rte`           | → API RTE         |                     |
| 12.4 | `/admin/tempo`         | → Tempo           |                     |
| 12.5 | `/admin/ecowatt`       | → EcoWatt         |                     |
| 12.6 | `/admin/contributions` | → Contributions   | Badge avec compteur |
| 12.7 | `/admin/offers`        | → Offres          |                     |
| 12.8 | `/admin/roles`         | → Rôles           |                     |
| 12.9 | `/admin/logs`          | → Logs            |                     |
| 13   | -                      | Vider le cache    | `Trash2` (rouge)    |

### Section Exports (Mode Client uniquement)

| #   | Route              | Label           | Icône      |
| --- | ------------------ | --------------- | ---------- |
| 14  | `/home-assistant`  | Home Assistant  | `Home`     |
| 15  | `/mqtt`            | MQTT            | `Radio`    |
| 16  | `/victoriametrics` | VictoriaMetrics | `Database` |

### Section Système (Mode Client uniquement)

Réglages et diagnostic, auparavant dispersés dans les actions du bas.

| #   | Route          | Label           | Icône              |
| --- | -------------- | --------------- | ------------------ |
| 17  | `/preferences` | Préférences     | `SlidersHorizontal`|
| 18  | `/sante`       | Santé           | `Activity`         |
| 19  | `/api-test`    | Test API        | `FlaskConical`     |
| 20  | `/diagnostic`  | Diagnostic      | `ShieldCheck`      |
| 21  | `/logs`        | Logs            | `FileText`         |

### Section Bas de page

Actions fixes, sous la navigation (elles ne défilent pas avec elle).

| #   | Route       | Label             | Icône            | Mode    |
| --- | ----------- | ----------------- | ---------------- | ------- |
| -   | -           | Faire un don      | `Heart` (rose)   | Serveur |
| -   | `/faq`      | Aide              | `HelpCircle`     | Tous    |
| -   | -           | Passerelle (lien externe vers `www.v2.myelectricaldata.fr/dashboard`) | `ExternalLink` | Client |
| -   | `/settings` | Mon compte        | `UserCircle`     | Serveur |
| -   | -           | Déconnexion       | `LogOut` (rouge) | Serveur |

### Entrée Aide

Une seule entrée « Aide » regroupe l'aide : elle ouvre `/faq` et reste active sur `/faq` et `/api-docs*` (porte `data-tour="nav-api-docs"` sur le menu desktop). Ces pages affichent la barre d'onglets `HelpTabs` sous l'en-tête : FAQ Enedis (`/faq`), Documentation API (`/api-docs`), Authentification (`/api-docs/auth`), puis Docs Serveur ou Docs Client (lien externe vers la documentation du mode courant, nouvel onglet). Les URL des pages ne changent pas.

Le thème (clair, sombre, système) ne se règle plus dans la barre : carte « Thème » (`ThemeSettings`) dans Mon compte (`/settings`, mode serveur) et dans Préférences (`/preferences`, mode client).

## Fichier source

Le menu est implémenté dans [Layout.tsx](../../apps/web/src/components/Layout.tsx)
(composant `SectionTitle` + tableaux `dataItems`, `serviceItems`, `offerItems`,
`exportItems`, `systemItems`).

## Règles de modification

1. **Ordre figé** : L'ordre défini ici doit être respecté dans `Layout.tsx`
2. **Sections** : chaque groupe porte un titre (`SectionTitle`) dans la barre dépliée et le menu mobile ; en barre réduite (w-16) le titre est remplacé par un séparateur (`aria-hidden`) pour ne pas tronquer de libellé
3. **Icônes** : Toutes les icônes viennent de `lucide-react`
4. **Mode** : Vérifier `isServerMode` ou `isClientMode` pour les éléments conditionnels
5. **Sous-menus** (Consommation, Admin) :
   - **Menu déplié et menu mobile** : le libellé est un bouton (`aria-expanded`) qui bascule le sous-menu sans naviguer. Le sous-menu est ouvert d'office sur une page enfant (`/consumption_*`, `/admin*`). Consommation se referme en quittant ses pages, Administration reste comme avant (ouverture automatique seulement).
   - **Menu réduit (desktop)** : aucun sous-menu ni flyout (un flyout absolu dans la `nav` en `overflow-y: auto` provoque un défilement horizontal et se fait rogner). Consommation est remplacée par ses deux entrées « En kWh » et « En € » (`title` et `aria-label`, état actif sur le lien) ; Administration devient une seule icône vers la première page que l'utilisateur a le droit de voir (`/admin`, `/admin/users`, `/admin/contributions`, `/admin/offers`, `/admin/roles`, repli `/admin/tempo`), la navigation interne passant par les onglets de la section Admin.
6. **Badges** : Les compteurs (contributions) sont mis à jour toutes les 30 secondes

## Séparateurs visuels

| Position           | Contexte                                                     |
| ------------------ | ------------------------------------------------------------ |
| Entre sections     | Titre de section (barre dépliée) ou séparateur (barre réduite) |
| Avant Aide         | Mode serveur : sépare le bouton de don de l'aide             |
| Avant Mon compte   | Sépare l'aide des actions utilisateur                        |
