# 🌍 GESTION FONCIÈRE AFRIQUE
### Plateforme Panafricaine de Conservation Cadastrale & Transactions Sécurisées

> **L'Art de la Terre & du Patrimoine Titré d'Exception en Afrique.**
> Conçue pour éradiquer l'insécurité foncière (double vente, empiètements de limites, litiges coutumiers non purgés) et valoriser le patrimoine foncier à l'échelle continentale.

---

## 🏛️ Vue d'ensemble

**Gestion Foncière Afrique** est une plateforme web immobilière et cadastrale de nouvelle génération, adaptée aux réalités juridiques et économiques du continent africain. Elle couvre les juridictions majeures d'Afrique de l'Ouest, Centrale et de l'Est :

* 🇸🇳 **Sénégal** : Titre Foncier (TF) & Baux d'État (Dakar, Almadies, Diamniadio, Petite Côte / Saly)
* 🇨🇮 **Côte d'Ivoire** : Arrêté de Concession Définitive (ACD) (Abidjan Cocody, Assinie, Grand-Bassam)
* 🇨🇲 **Cameroun** : Titre Foncier (TF) & Baux Emphytéotiques (Douala Bonanjo, Kribi, Yaoundé)
* 🇧🇯 **Bénin** : Certificat de Propriété Foncière (CPF) (Cotonou, Calavi, Ouidah)
* 🇷🇼 **Rwanda** : UPID / Cadastre Numérique Freehold (Kigali Innovation Hub)
* 🇹🇬 **Togo** : Titre Foncier (TF) & Droits Coutumiers Purifiés (Lomé Maritime)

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
  * 4 Visualisations interactives (Chart.js) : Répartition des régimes fonciers, valorisation par hubs pays, pyramide du risque foncier, croissance historique sur 5+ ans (2021-2026).
  * Filtre interactif par Hub Panafricain permettant d'isoler les métriques pour un pays spécifique.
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

### Option 1 : Avec Docker (Recommandé en Production)

```bash
# 1. Cloner le dépôt
git clone https://github.com/zorbeur/gestion_fonciere.git
cd gestion_fonciere

# 2. Configurer les variables d'environnement
cp .env.example .env

# 3. Lancer avec Docker Compose
docker-compose up -d --build
```
L'application sera accessible sur `http://localhost:5000`.

---

### Option 2 : Installation Locale (Python / Virtualenv)

#### Prérequis
* Python 3.10+
* MySQL 8.0+

```bash
# 1. Cloner le projet
git clone https://github.com/zorbeur/gestion_fonciere.git
cd gestion_fonciere

# 2. Créer et activer l'environnement virtuel
python -m venv venv
# Sur Windows :
.\venv\Scripts\activate
# Sur Linux / macOS :
source venv/bin/activate

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Configurer le fichier .env
cp .env.example .env
# Ajuster les paramètres MySQL dans .env (DB_USER, DB_PASSWORD, DB_NAME=mop)

# 5. Démarrer l'application
python app.py
```

---

## 🔑 Comptes de Démonstration

| Rôle | Email | Mot de passe |
| :--- | :--- | :--- |
| **Administrateur** (Supervision BI & Cadastre) | `admin@example.com` | `Passer123` |
| **Coopérateur Foncier** (Mandataire / Dépôt) | `cooperateur@gmail.com` | `Passer123` |
| **Client / Diaspora** (Sélection & Visites) | `dieynaba.coly695@gmail.com` | `Passer123` |

---

## 📄 Licence
Ce projet est sous licence MIT - voir le fichier [LICENSE](LICENSE) pour plus de détails.
