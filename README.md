# 🌍 GESTION FONCIÈRE AFRIQUE DE L'OUEST
### Plateforme de Conservation Cadastrale & Transactions Sécurisées

> **L'Art de la Terre & du Patrimoine Titré d'Exception en Afrique de l'Ouest.**
> Conçue pour éradiquer l'insécurité foncière (double vente, empiètements de limites, litiges coutumiers non purgés) et valoriser le patrimoine foncier.

---

## 🏛️ Vue d'ensemble

**Gestion Foncière Afrique de l'Ouest** est une plateforme web immobilière et cadastrale. Le dépôt de biens est ouvert dans huit pays :

* 🇸🇳 **Sénégal** : Titre Foncier (TF) et baux d'État (Dakar, Diamniadio, Saly)
* 🇨🇮 **Côte d'Ivoire** : Arrêté de Concession Définitive (ACD) (Abidjan, Assinie)
* 🇧🇯 **Bénin** : Certificat de Propriété Foncière (CPF) (Cotonou, Calavi, Ouidah)
* 🇹🇬 **Togo** : Titre Foncier (TF) et droits coutumiers purgés (Lomé, Aného)
* 🇬🇭 **Ghana** : Land Title Certificate ; pas d'estimation des frais, le barème de la fiche ne s'y applique pas
* 🇧🇫 **Burkina Faso**, 🇲🇱 **Mali**, 🇬🇳 **Guinée** : Titre Foncier (TF)

Tous les prix se saisissent en FCFA, y compris au Ghana (cedi) et en Guinée (franc guinéen).

### Zone couverte

Les cartes sont bornées à l'Afrique de l'Ouest continentale et le reste du monde est masqué. Au dépôt et à la modification, le serveur refuse une position située hors du pays déclaré, avec environ 5 km de tolérance : les frontières utilisées (`data/afrique_ouest.geojson`, Natural Earth 1:10m, domaine public) sont généralisées et n'ont aucune valeur juridique.

Pour ouvrir un pays, l'ajouter à `PAYS` dans `models.py` : ses frontières sont déjà dans le fichier de données (15 pays).

Les annonces antérieures situées ailleurs restent en base et au catalogue, mais n'apparaissent plus sur la carte générale et ne peuvent plus être modifiées sans changer de pays.

---

## 🛡️ Architecture Anti-Litige & Sécurité Foncière

Chaque parcelle ou domaine répertorié dispose d'un **Passeport Foncier Sécurisé** articulé autour de 4 piliers inattaquables :

1. **Livre Foncier & Conservation Foncière** : Inscription officielle, état des droits réels délivré, zéro prénotation judiciaire ni hypothèque occulte.
2. **Bornage Contradictoire Topographique** : Implantation géodésique WGS84 et procès-verbal contradictoire signé par tous les riverains limitrophes (zéro empiètement).
3. **Chambre des Notaires & Compte Séquestre** : Traçabilité de la chaîne des actes antérieurs, authentification notariale et sécurisation des flux financiers.
4. **Purge Coutumière & Absence de Litige** : Certificat d'inexistence de litige délivré par le greffe, attestant l'absence de revendications successorales ou lignagères.

### Indice de Vigilance & Notation
* **Grade A+ (95-100)** : Titre inattaquable, bornage contradictoire conforme, notaire certifié.
* **Grade A (88-94)** : Titre définitif, bornes scellées, quitus fiscal apuré.
* **Grade B (80-87)** : Bail emphytéotique ou concession en phase finale de purge.
* **Grade C (<80)** : En cours d'instruction cadastrale (transaction directe gelée).

---

## ✨ Fonctionnalités Clés

* 📈 **Tableau de Bord Exécutif BI (Administration)** :
  * 6 Macro-KPIs financiers (Valeur globale en Milliards FCFA, superficies en hectares, prix moyen au m², indice de confiance moyen).
  * 4 Visualisations interactives (Chart.js) : Répartition des régimes fonciers, valorisation par pays, pyramide du risque foncier, croissance historique sur 5+ ans (2021-2026).
  * Filtre par pays permettant d'isoler les métriques pour un pays spécifique.
* 💱 **Moteur Multi-Devises Réactif** :
  * Bascule instantanée entre **FCFA (XOF/XAF)**, **€ EUR** (parité fixe) et **$ USD** pour les acheteurs locaux et la diaspora africaine.
* 🧮 **Simulateur de Frais d'Acquisition Notariée** :
  * Ventilation transparente selon le barème officiel OHADA / CGI (droits de mutation 5%, publicité foncière 1%, émoluments notariés dégressifs).
* 🗺️ **Cartographie Interactive & Clustered** :
  * Visualisation géospatiale des biens avec Leaflet et regroupement par grappes régionales.
* 💬 **Conciergerie & Visites Privées** :
  * Bouton d'échange direct WhatsApp avec normalisation automatique des indicatifs internationaux (+221, +225, etc.).
  * Module de réservation de visites privées avec gestion des créneaux dans les tableaux de bord client et coopérateur.
* 🎨 **Direction Artistique "Sahel Modernist"** :
  * Identité visuelle haut de gamme aux teintes Basalte Volcanique (`#0e1318`), Or Sahélien (`#c59b53`) et Émeraude Royale (`#0b4f44`).
  * Typographie d'auteur avec Syne (titres sculpturaux) et DM Sans.

---

## 🚀 Démarrage Rapide

### Option 1 : Docker (recommandé)

```bash
git clone https://github.com/zorbeur/gestion_fonciere.git
cd gestion_fonciere
cp .env.example .env     # renseigner SECRET_KEY, MYSQL_PASSWORD, ADMIN_EMAIL, ADMIN_PASSWORD
docker compose up -d --build
```

L'application est servie sur `http://localhost:5000` (port modifiable via `PORT`). Au démarrage, le conteneur `web` attend MySQL, applique les migrations, crée l'administrateur puis lance Gunicorn.

| Service | Image | Persistance |
| :--- | :--- | :--- |
| `web` | Python 3.13 / Gunicorn, utilisateur non-root | volumes `uploads_data` (photos) et `documents_data` (pièces privées) |
| `redis` | Redis 8, compteurs anti-force brute | aucune |
| `db` | MySQL 8.4 LTS, non exposé sur l'hôte | volume `db_data` |
| `sauvegarde` | copie quotidienne de la base et des fichiers | dossier `./sauvegardes` de l'hôte |
| `drive` | copie chiffrée vers Google Drive, facultative | volume `drive_config` (accès Google) |
| `caddy` | HTTPS, en production seulement | volume `caddy_data` (certificats) |

```bash
docker compose logs -f web                      # journaux
docker compose exec web flask create-admin      # ajouter un administrateur
docker compose exec db sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"'
docker compose down                             # arrêt (ajouter -v EFFACE les données, sauf ./sauvegardes)
```

`MYSQL_PASSWORD` n'est pris en compte qu'à la création du volume `db_data` : le modifier ensuite dans `.env` ne change pas le mot de passe en base.

L'image contient tout le nécessaire : code, frontières et bibliothèques d'interface (Bootstrap, Leaflet, Chart.js, icônes, polices), installées par une étape Node du `Dockerfile`. Aucun CDN n'est appelé. Seules les tuiles du fond de carte viennent d'OpenStreetMap.

#### Emails

Renseigner les variables `SMTP_*`, `MAIL_FROM` et `PUBLIC_URL` dans `.env`. En développement, Mailpit capture tous les messages sur `http://localhost:8025` :

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
```

Les liens de confirmation durent 24 h, ceux de réinitialisation 1 h et ne servent qu'une fois. Changer de mot de passe ferme toutes les sessions.

#### Limitation des tentatives

| Action | Limites |
| :--- | :--- |
| Connexion (échecs seulement) | 5 / 15 min par email et IP, 60 / h par IP, 100 / jour par email |
| Mot de passe oublié | 3 / h par email, 20 / h par IP |
| Inscription | 20 / h par IP |
| Renvoi du lien de confirmation | 3 / h par compte |
| Demande de visite | 20 / h par IP |
| Demande d'accès à un dossier | 20 / h par compte |

#### Mise en production (HTTPS)

1. Faire pointer le domaine (enregistrement DNS `A`, et `AAAA` si le serveur a une IPv6) vers le serveur, et ouvrir les ports 80 et 443.
2. Dans `.env`, décommenter `COMPOSE_FILE`, `COMPOSE_PATH_SEPARATOR` et `DOMAINE`, et laisser `DEMO_MODE=false`.
3. `docker compose up -d --build`

Caddy obtient le certificat Let's Encrypt, le renouvelle et redirige HTTP vers HTTPS. Le port 5000 n'est plus publié, les cookies sont réservés au HTTPS et les liens des emails utilisent le domaine. En cas de problème de certificat : `docker compose logs caddy`. Avec `DOMAINE=localhost`, un certificat local (non reconnu par le navigateur) permet un essai.

Derrière un autre reverse proxy TLS, ne pas activer ces lignes : régler soi-même `SESSION_COOKIE_SECURE=true`, `PUBLIC_URL=https://…` et `TRUSTED_PROXIES=1` (le proxy doit transmettre `X-Forwarded-For`, `X-Forwarded-Proto` et `X-Forwarded-Host`), et restreindre le port 5000 au proxy.

#### Sauvegardes

Le service `sauvegarde` copie chaque jour la base, les photos et les pièces privées dans `./sauvegardes` (`SAUVEGARDE_DIR`), et garde 14 jours. Une échéance manquée est rattrapée au démarrage. `docker compose ps` affiche `unhealthy` si la dernière sauvegarde a plus de 26 heures.

```bash
docker compose exec sauvegarde bash /sauvegarde.sh sauvegarder   # sauvegarde immédiate
docker compose exec sauvegarde bash /sauvegarde.sh lister

# Restaurer : remplace TOUTES les données actuelles, mises de côté dans « …_avant-restauration »
docker compose stop web sauvegarde
docker compose run --rm restauration 2026-01-31_030000
docker compose start web sauvegarde
```

* **Copier ce dossier hors du serveur** : une panne de disque emporterait sinon les données et leurs sauvegardes. Voir la copie vers Google Drive ci-dessous.
* Il contient des données personnelles en clair : il n'est lisible que par `root`.
* `.env` n'y figure pas : le conserver séparément.
* Sur un nouveau serveur : copier `.env` et `sauvegardes/`, lancer `docker compose up -d --build`, puis restaurer.

#### Copie chiffrée vers Google Drive

Chaque nouvelle sauvegarde est chiffrée sur le serveur (contenu et noms, avec rclone), envoyée, puis vérifiée. Les copies sont gardées 30 jours (`DRIVE_JOURS`), puis mises à la corbeille du Drive. Prévoir un espace d'environ 30 fois la taille d'une sauvegarde, plus la corbeille : un compte gratuit offre 15 Go.

**1. Créer l'accès Google** (une fois, sur [console.cloud.google.com](https://console.cloud.google.com)) :

* créer un projet et y activer **Google Drive API** ;
* configurer l'écran de consentement OAuth : type « Externe », portée `.../auth/drive.file` seulement ;
* **publier l'application** (« En production ») *avant* l'étape 3 : en mode « Test », l'accès expire au bout de 7 jours. Google peut demander l'adresse d'une page d'accueil et d'une politique de confidentialité ;
* créer un identifiant client OAuth de type « Application de bureau ».

**2. Renseigner `.env`** : décommenter `COMPOSE_PROFILES=drive`, remplir `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` et `DRIVE_CLE`.

**3. Connecter le compte** : la commande affiche une ligne à lancer sur un ordinateur avec navigateur où [rclone](https://rclone.org/downloads/) est installé, puis attend le code obtenu.

```bash
docker compose run --rm drive-outils configurer
docker compose up -d
docker compose logs -f drive                   # « copiée sur Drive et vérifiée »
docker compose run --rm drive-outils lister
```

`docker compose ps` affiche `drive` en `unhealthy` si la dernière copie a plus de 30 heures. La plateforme n'accède qu'aux fichiers qu'elle a créés, pas au reste du Drive.

> **Conserver `.env` hors du serveur et hors de ce Drive** (gestionnaire de mots de passe). Sans `DRIVE_CLE`, les copies sont définitivement illisibles, et sans le même projet Google elles ne sont plus visibles par l'application.

**Restaurer depuis Drive**, y compris sur un nouveau serveur : remettre `.env`, lancer `docker compose up -d --build`, refaire l'étape 3, puis :

```bash
docker compose stop web sauvegarde
docker compose run --rm drive-outils recuperer 2026-01-31_030000
docker compose run --rm restauration 2026-01-31_030000
docker compose start web sauvegarde
```

#### Pièces justificatives et historique

Les pièces (PDF, JPG, PNG) sont stockées hors de `static/`, dans `DOCUMENTS_FOLDER`, et servies après contrôle d'accès : administration, propriétaire, puis personnes qu'il autorise tant que l'annonce est en ligne.

Chaque dépôt, modification, audit, validation, refus, certification, décision d'accès et consultation par un tiers est consigné dans la table `evenement`, conservée après la suppression du bien (`/admin/journal`). Elle contient des noms et des emails : prévoir une durée de conservation conforme à la loi applicable.

#### Contours et doublons

Le coopérateur trace la parcelle sur la carte ou importe le fichier du géomètre : GeoJSON ou KML, **en WGS84** (degrés décimaux, pas d'UTM), une seule parcelle, 500 sommets et 1 Mo maximum. La surface est calculée sur l'ellipsoïde.

L'administration est alertée dans quatre cas :

| Alerte | Condition |
| :--- | :--- |
| Titre déjà déposé | même numéro dans le même pays (casse, ponctuation, « n° » et préfixe TF/ACD/CPF/UPID ignorés) |
| Chevauchement | plus de 2 % de la plus petite parcelle en commun |
| Position commune | bien sans contour situé dans la parcelle d'un autre |
| Écart de superficie | terrain dont le contour diffère de plus de 5 % de la superficie déclarée |

Un bien ne peut être ni validé ni certifié tant que ses alertes n'ont pas été examinées, avec une conclusion consignée au journal. Modifier un bien annule ses examens. La détection ne porte que sur les biens déposés ici : elle ne remplace pas une vérification à la conservation foncière.

### Option 2 : Installation locale (Python 3.11+, MySQL 8+)

```bash
python -m venv venv && source venv/bin/activate   # Windows : .\venv\Scripts\activate
pip install -r requirements-dev.txt
npm ci --ignore-scripts && npm run vendor         # bibliothèques d'interface (Node 20+)
cp .env.example .env                              # DEBUG=true en développement
flask db upgrade
flask create-admin
flask run --debug
```

### Base existante

Si les tables ont été créées par une version antérieure (`db.create_all()`), faire une sauvegarde puis rattacher la base aux migrations :

```bash
flask db stamp 5ce0759d58bf && flask db upgrade
```

### Tests

```bash
pytest      # SQLite en mémoire, aucun service requis
```

---

## 🔑 Comptes de Démonstration

Avec `DEMO_MODE=true`, 12 biens **fictifs** et 3 comptes sont chargés (ou via `flask seed-demo`). Les mots de passe étant publics, ne jamais activer ce mode en production.

| Rôle | Email | Mot de passe |
| :--- | :--- | :--- |
| **Administrateur** | `admin@example.com` | `Passer123` |
| **Coopérateur Foncier** | `cooperateur@example.com` | `Passer123` |
| **Client / Diaspora** | `client@example.com` | `Passer123` |

---

## 📄 Licence
Ce projet est sous licence MIT - voir le fichier [LICENSE](LICENSE) pour plus de détails.
