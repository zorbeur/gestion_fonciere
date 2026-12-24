# app.py
import os
from datetime import datetime
from urllib.parse import urlsplit

from email_validator import EmailNotValidError, validate_email
from flask import (Flask, abort, flash, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import geometrie
import notifications
import zone
from cli import register_cli
from comptes import (cle_email, cle_email_ip, envoyer_confirmation_changement, envoyer_reinitialisation,
                     envoyer_verification, limiter, role_required, utilisateur_reinitialisation,
                     utilisateur_verification)
from configs import Config
from dossiers import (acces_de, appliquer, effacer_documents, enregistrer_document, gere, historique,
                      journaliser, journaliser_depot, peut_consulter)
from dossiers import bp as dossiers_bp
from models import (PAYS, REGIMES, REGIMES_COURTS, ROLES, STATUTS, TYPES_BIEN, TYPES_DOCUMENT,
                    AccesDossier, Bien, DemandeVisite, Evenement, Favori, Media, Utilisateur, db, utcnow)
from parcelles import alertes_actives, alertes_de, compter_alertes
from parcelles import bp as parcelles_bp
from services import (FormulaireInvalide, enregistrer_media, lire_formulaire_audit,
                      lire_formulaire_bien, supprimer_fichiers)

app = Flask(__name__)
app.config.from_object(Config)
if app.config['TRUSTED_PROXIES']:
    n = app.config['TRUSTED_PROXIES']
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

HASH_FACTICE = generate_password_hash('compte inexistant')

# Initialisation des extensions
db.init_app(app)
migrate = Migrate(app, db)
csrf = CSRFProtect(app)
limiter.init_app(app)
register_cli(app)
app.register_blueprint(dossiers_bp)
app.register_blueprint(parcelles_bp)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Veuillez vous connecter pour accéder à cette page.'
login_manager.login_message_category = 'warning'

for dossier in (app.config['UPLOAD_FOLDER'], app.config['DOCUMENTS_FOLDER']):
    os.makedirs(dossier, exist_ok=True)


@login_manager.user_loader
def load_user(user_id):
    identifiant, _, empreinte = user_id.partition(':')
    user = db.session.get(Utilisateur, int(identifiant))
    return user if user and user.empreinte_mot_de_passe == empreinte else None


def email_normalise(valeur):
    """Renvoie l'email normalisé en minuscules, ou None s'il est invalide."""
    try:
        return validate_email((valeur or '').strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def redirection_sure(cible):
    """N'accepte que les chemins internes (protection contre l'open redirect)."""
    if not cible or not cible.startswith('/') or cible.startswith('//') or '\\' in cible:
        return None
    parties = urlsplit(cible)
    return cible if not parties.scheme and not parties.netloc else None


def erreur(message, code):
    """Réponse d'erreur en JSON pour l'API, en HTML sinon."""
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': message}), code
    return render_template('erreur.html', code=code, message=message), code


@app.errorhandler(404)
def page_introuvable(_):
    return erreur("Cette page ou ce dossier n'existe pas.", 404)


@app.errorhandler(413)
def fichier_trop_volumineux(_):
    return erreur('Envoi trop volumineux : 16 Mo maximum par requête.', 413)


@app.errorhandler(429)
def trop_de_tentatives(_):
    return erreur('Trop de tentatives. Patientez quelques minutes avant de réessayer.', 429)


@app.errorhandler(CSRFError)
def csrf_invalide(_):
    return erreur('Session expirée ou formulaire invalide. Rechargez la page puis réessayez.', 400)


@app.errorhandler(500)
def erreur_interne(_):
    db.session.rollback()
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': 'Erreur interne'}), 500
    # Page autonome : le layout interroge la base, qui est peut-être la cause de l'erreur
    return ('<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Erreur interne</title>'
            '<h1>Erreur interne</h1><p>Un incident est survenu. Veuillez réessayer plus tard.</p>'), 500


@app.route('/healthz')
def healthz():
    try:
        db.session.execute(text('SELECT 1'))
    except SQLAlchemyError:
        app.logger.exception('Base de données injoignable')
        return jsonify({'status': 'error'}), 503
    return jsonify({'status': 'ok'})


@app.context_processor
def inject_global_vars():
    fav_count = 0
    if current_user.is_authenticated:
        fav_count = Favori.query.filter_by(user_id=current_user.id).count()
    return dict(
        favoris_count=fav_count,
        default_whatsapp=app.config['DEFAULT_WHATSAPP_NUMBER'],
        demo_mode=app.config['DEMO_MODE'],
        pays_disponibles=PAYS,
        regimes=REGIMES,
        regimes_courts=REGIMES_COURTS,
        types_bien=TYPES_BIEN,
        statuts=STATUTS,
        types_document=TYPES_DOCUMENT,
        zone={'limites': zone.description()['limites'], 'pays': zone.description()['pays']}
    )


@app.route('/')
def index():
    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 12

    # Récupérer les paramètres de filtre de la requête
    search_query = request.args.get('search_query', '').strip()
    type_bien_filter = request.args.get('type_bien')
    statut_filter = request.args.get('statut')
    certifie_filter = request.args.get('certifie')
    pays_filter = request.args.get('pays', '').strip()
    regime_filter = request.args.get('regime', '').strip()
    prix_min_filter = request.args.get('prix_min', type=float)
    prix_max_filter = request.args.get('prix_max', type=float)

    # Construire la requête de base pour les biens validés
    query = Bien.query.filter_by(valide=True)

    # Appliquer les filtres si présents
    if search_query:
        query = query.filter(db.or_(
            Bien.titre.ilike(f'%{search_query}%'),
            Bien.description.ilike(f'%{search_query}%'),
            Bien.ville.ilike(f'%{search_query}%'),
            Bien.pays.ilike(f'%{search_query}%'),
            Bien.numero_titre.ilike(f'%{search_query}%')
        ))

    if pays_filter:
        query = query.filter_by(pays=pays_filter)

    if regime_filter:
        query = query.filter_by(regime_foncier=regime_filter)

    if type_bien_filter:
        query = query.filter_by(type_bien=type_bien_filter)

    if statut_filter:
        query = query.filter_by(statut=statut_filter)

    if certifie_filter in ('1', 'true', 'True'):
        query = query.filter_by(titre_certifie=True)

    if prix_min_filter is not None:
        query = query.filter(Bien.prix >= prix_min_filter)

    if prix_max_filter is not None:
        query = query.filter(Bien.prix <= prix_max_filter)

    # Tous les biens filtrés pour la carte, limitée aux pays couverts
    all_biens_map = [b.to_map_dict() for b in query.filter(Bien.pays.in_(PAYS)).all()]

    # Pagination ordonnée par date d'ajout décroissante
    pagination = (
        query.options(joinedload(Bien.proprietaire), selectinload(Bien.medias))
        .order_by(Bien.date_ajout.desc(), Bien.id.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )
    biens_list = [b.to_dict() for b in pagination.items]

    # Liste des IDs favoris de l'utilisateur connecté
    user_favoris_ids = []
    if current_user.is_authenticated:
        user_favoris_ids = [f.bien_id for f in current_user.favoris]

    return render_template(
        'index.html',
        biens=biens_list,
        all_biens_map=all_biens_map,
        pagination=pagination,
        user_favoris_ids=user_favoris_ids
    )


def echec_connexion(reponse):
    """Un échec réaffiche le formulaire (200) ; une réussite redirige (302) et n'est pas décomptée."""
    return reponse.status_code == 200


@app.route('/login', methods=['GET', 'POST'])
@limiter.limit('5 per 15 minutes', key_func=cle_email_ip, methods=['POST'], deduct_when=echec_connexion)
@limiter.limit('60 per hour', methods=['POST'], deduct_when=echec_connexion)
@limiter.limit('100 per day', key_func=cle_email, methods=['POST'], deduct_when=echec_connexion)
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        password = request.form.get('password')

        # Validation des champs requis
        if not all([email, password]):
            flash('Email et mot de passe sont requis', 'danger')
            return redirect(url_for('login'))

        user = Utilisateur.query.filter_by(email=email).first()

        # Même coût de calcul que l'email existe ou non
        mot_de_passe_ok = check_password_hash(user.mot_de_passe if user else HASH_FACTICE, password)

        if user and mot_de_passe_ok:
            login_user(user, remember='remember' in request.form)
            next_page = redirection_sure(request.args.get('next'))
            flash('Connexion réussie !', 'success')
            return redirect(next_page or url_for('index'))
        else:
            flash('Email ou mot de passe incorrect', 'danger')

    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
@limiter.limit('20 per hour', methods=['POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        nom = (request.form.get('nom') or '').strip()
        email = email_normalise(request.form.get('email'))
        telephone = request.form.get('telephone', '').strip()
        password = request.form.get('password')
        role = request.form.get('role', 'client')

        # Le rôle admin ne s'obtient jamais par inscription publique
        if role not in ('client', 'cooperateur'):
            flash('Type de compte invalide', 'danger')
            return redirect(url_for('register'))

        # Validation des champs requis
        if not all([nom, email, password]):
            flash('Nom, email valide et mot de passe sont obligatoires', 'danger')
            return redirect(url_for('register'))

        if len(nom) > 100 or len(email) > 100 or len(telephone) > 30:
            flash('Nom, email ou téléphone trop long', 'danger')
            return redirect(url_for('register'))

        if Utilisateur.query.filter_by(email=email).first():
            flash('Cet email est déjà utilisé', 'danger')
            return redirect(url_for('register'))

        # Validation du mot de passe
        if len(password) < 8:
            flash('Le mot de passe doit contenir au moins 8 caractères', 'danger')
            return redirect(url_for('register'))

        try:
            user = Utilisateur(nom=nom, email=email, telephone=telephone, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            envoyer_verification(user)
            flash('Inscription réussie ! Connectez-vous, puis confirmez votre adresse avec le lien reçu par email.', 'success')
            return redirect(url_for('login'))
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception('Échec de %s', request.path)
            flash('Une erreur est survenue lors de l\'inscription', 'danger')

    return render_template('register.html')


@app.route('/verifier_email/<jeton>')
@login_required
def verifier_email(jeton):
    # Connexion exigée : sans elle, la victime d'une inscription frauduleuse à son adresse
    # validerait le compte du fraudeur d'un simple clic
    user = utilisateur_verification(jeton)
    if user is None or user.id != current_user.id:
        flash('Lien de confirmation invalide, expiré ou destiné à un autre compte.', 'danger')
    else:
        user.email_verifie = True
        db.session.commit()
        flash('Adresse email confirmée, merci !', 'success')
    return redirect(url_for('index'))


@app.route('/renvoyer_verification', methods=['POST'])
@login_required
@limiter.limit('3 per hour', key_func=lambda: f'user:{current_user.id}')
def renvoyer_verification():
    if not current_user.email_verifie:
        envoyer_verification(current_user)
        flash('Un nouveau lien de confirmation vous a été envoyé.', 'success')
    return redirect(url_for('index'))


@app.route('/mot_de_passe_oublie', methods=['GET', 'POST'])
@limiter.limit('20 per hour', methods=['POST'])
@limiter.limit('3 per hour', key_func=cle_email, methods=['POST'])
def mot_de_passe_oublie():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        user = Utilisateur.query.filter_by(email=email).first()
        if user:
            envoyer_reinitialisation(user)
        # Réponse identique dans tous les cas : ne pas révéler quels emails ont un compte
        flash('Si un compte existe pour cette adresse, un lien de réinitialisation vient de lui être envoyé.', 'info')
        return redirect(url_for('login'))
    return render_template('mot_de_passe_oublie.html')


@app.route('/reinitialiser_mot_de_passe/<jeton>', methods=['GET', 'POST'])
@limiter.limit('30 per hour', methods=['POST'])
def reinitialiser_mot_de_passe(jeton):
    user = utilisateur_reinitialisation(jeton)
    if user is None:
        flash('Lien de réinitialisation invalide, expiré ou déjà utilisé.', 'danger')
        return redirect(url_for('mot_de_passe_oublie'))

    if request.method == 'POST':
        password = request.form.get('password') or ''
        if len(password) < 8:
            flash('Le mot de passe doit contenir au moins 8 caractères', 'danger')
        elif password != request.form.get('confirm_password'):
            flash('Les mots de passe ne correspondent pas', 'danger')
        else:
            user.set_password(password)
            user.email_verifie = True  # le lien reçu prouve la possession de l'adresse
            db.session.commit()
            envoyer_confirmation_changement(user)
            flash('Mot de passe modifié. Vous pouvez vous connecter.', 'success')
            return redirect(url_for('login'))
    return render_template('reinitialiser_mot_de_passe.html')


@app.route('/admin/dashboard')
@login_required
@role_required('admin')
def admin_dashboard():
    biens = Bien.query.order_by(Bien.date_ajout.desc()).all()
    users = Utilisateur.query.options(selectinload(Utilisateur.biens)).all()

    # Filtre pays optionnel
    filter_pays = request.args.get('pays', '').strip()
    if filter_pays:
        stats_biens = [b for b in biens if b.pays == filter_pays]
        demandes = DemandeVisite.query.join(Bien).filter(Bien.pays == filter_pays).all()
    else:
        stats_biens = biens
        demandes = DemandeVisite.query.all()

    alertes = compter_alertes(biens)
    lignes = [b for b in stats_biens if alertes[b.id]] if request.args.get('alertes') else stats_biens

    # 1. Métriques Macro & Financières
    total_biens = len(stats_biens)
    valides_count = sum(1 for b in stats_biens if b.valide)
    refuses_count = sum(1 for b in stats_biens if b.etat == 'refuse')
    en_attente_count = total_biens - valides_count - refuses_count
    total_valeur = sum(b.prix for b in stats_biens)
    prix_moyen = total_valeur / total_biens if total_biens else 0
    superficie_totale = sum(b.superficie or 0 for b in stats_biens)
    superficie_hectares = round(superficie_totale / 10000.0, 2)
    prix_moyen_m2 = round(total_valeur / superficie_totale) if superficie_totale else 0

    # 2. Sécurité Foncière & Cadastre
    certifies_count = sum(1 for b in stats_biens if b.titre_certifie)
    taux_certification = round((certifies_count / total_biens * 100), 1) if total_biens else 0
    score_securite_moyen = round(sum(b.score_securite or 0 for b in stats_biens) / total_biens, 1) if total_biens else 0
    bornages_count = sum(1 for b in stats_biens if b.verification_bornage)
    non_litige_count = sum(1 for b in stats_biens if b.certificat_non_litige)

    # Répartition des régimes fonciers
    regimes_counts = {
        label: sum(1 for b in stats_biens if b.regime_foncier == code)
        for code, label in REGIMES.items()
    }

    # Répartition par grade de sécurité
    grades_counts = {
        'Grade A+ (Inattaquable >= 95)': sum(1 for b in stats_biens if (b.score_securite or 0) >= 95),
        'Grade A (Sécurisé 88-94)': sum(1 for b in stats_biens if 88 <= (b.score_securite or 0) < 95),
        'Grade B (Régularisé 80-87)': sum(1 for b in stats_biens if 80 <= (b.score_securite or 0) < 88),
        'Grade C (Audit Renforcé < 80)': sum(1 for b in stats_biens if (b.score_securite or 0) < 80)
    }

    # 3. Répartition géographique
    all_countries = sorted(list(set(b.pays for b in biens if b.pays)))
    pays_data = {}
    for p in all_countries:
        p_biens = [b for b in biens if b.pays == p]
        pays_data[p] = {
            'count': len(p_biens),
            'valeur': sum(b.prix for b in p_biens),
            'valeur_milliards': round(sum(b.prix for b in p_biens) / 1_000_000_000, 2),
            'certifies': sum(1 for b in p_biens if b.titre_certifie),
            'superficie': sum(b.superficie or 0 for b in p_biens)
        }

    # 4. Historique annuel (6 dernières années)
    annee_courante = utcnow().year
    years = list(range(annee_courante - 5, annee_courante + 1))
    yearly_counts = {y: 0 for y in years}
    yearly_values = {y: 0 for y in years}
    for b in stats_biens:
        if b.date_ajout:
            y = b.date_ajout.year
            if y in yearly_counts:
                yearly_counts[y] += 1
                yearly_values[y] += b.prix

    # 5. Pipeline Commercial & Visites
    total_demandes = len(demandes)
    visites_confirmees = sum(1 for d in demandes if d.statut == 'confirmee')
    visites_attente = sum(1 for d in demandes if d.statut == 'en_attente')
    visites_annulees = sum(1 for d in demandes if d.statut == 'annulee')
    taux_transformation = round((visites_confirmees / total_demandes * 100), 1) if total_demandes else 0

    stats = {
        'total_biens': total_biens,
        'valides_count': valides_count,
        'en_attente_count': en_attente_count,
        'refuses_count': refuses_count,
        'alertes_count': sum(1 for b in stats_biens if alertes[b.id]),
        'total_valeur': total_valeur,
        'total_valeur_milliards': round(total_valeur / 1_000_000_000, 2),
        'prix_moyen': round(prix_moyen),
        'superficie_totale': round(superficie_totale),
        'superficie_hectares': superficie_hectares,
        'prix_moyen_m2': prix_moyen_m2,
        'certifies_count': certifies_count,
        'taux_certification': taux_certification,
        'score_securite_moyen': score_securite_moyen,
        'bornages_count': bornages_count,
        'non_litige_count': non_litige_count,
        'regimes_counts': regimes_counts,
        'grades_counts': grades_counts,
        'pays_data': pays_data,
        'all_countries': all_countries,
        'current_country_filter': filter_pays,
        'years': years,
        'yearly_counts': [yearly_counts[y] for y in years],
        'yearly_values_milliards': [round(yearly_values[y] / 1_000_000_000, 2) for y in years],
        'total_demandes': total_demandes,
        'visites_confirmees': visites_confirmees,
        'visites_attente': visites_attente,
        'visites_annulees': visites_annulees,
        'taux_transformation': taux_transformation
    }

    return render_template('admin_dashboard.html', biens=lignes, users=users, stats=stats, alertes=alertes)

@app.route('/cooperateur/dashboard')
@login_required
@role_required('cooperateur')
def cooperateur_dashboard():
    # Récupérer les paramètres de filtre de la requête
    type_bien_filter = request.args.get('type_bien')
    statut_filter = request.args.get('statut')
    validation_filter = request.args.get('validation')

    # Construire la requête de base pour les biens de l'utilisateur connecté
    query = Bien.query.filter_by(user_id=current_user.id)

    # Appliquer les filtres si présents
    if type_bien_filter:
        query = query.filter_by(type_bien=type_bien_filter)

    if statut_filter:
        query = query.filter_by(statut=statut_filter)

    if validation_filter:
        if validation_filter == 'valide':
            query = query.filter_by(valide=True)
        elif validation_filter == 'en_attente':
            query = query.filter_by(valide=False, motif_refus=None)
        elif validation_filter == 'refuse':
            query = query.filter(Bien.valide.is_(False), Bien.motif_refus.isnot(None))

    # Exécuter la requête filtrée
    biens = query.order_by(Bien.date_ajout.desc()).all()

    # Récupérer les demandes de visite pour les biens de ce coopérateur
    demandes_visite = DemandeVisite.query.join(Bien).filter(Bien.user_id == current_user.id).order_by(DemandeVisite.date_creation.desc()).all()

    acces = (AccesDossier.query.join(Bien).filter(Bien.user_id == current_user.id)
             .options(joinedload(AccesDossier.utilisateur), joinedload(AccesDossier.bien))
             .order_by(AccesDossier.date_demande.desc()).all())

    return render_template('cooperateur_dashboard.html', biens=biens, demandes_visite=demandes_visite,
                           acces=acces)

@app.route('/client/dashboard')
@login_required
@role_required('client')
def client_dashboard():
    favoris = Favori.query.filter_by(user_id=current_user.id).order_by(Favori.date_ajout.desc()).all()
    # Les visites sont rattachées par email : ne les montrer qu'à son propriétaire avéré
    demandes = []
    if current_user.email_verifie:
        demandes = DemandeVisite.query.filter_by(email=current_user.email).order_by(DemandeVisite.date_creation.desc()).all()
    acces = (AccesDossier.query.filter_by(user_id=current_user.id).options(joinedload(AccesDossier.bien))
             .order_by(AccesDossier.date_demande.desc()).all())
    return render_template('client_dashboard.html', favoris=favoris, demandes=demandes, acces=acces)

@app.route('/mes_favoris')
@login_required
def mes_favoris():
    if current_user.role == 'client':
        return redirect(url_for('client_dashboard'))
    elif current_user.role == 'cooperateur':
        return redirect(url_for('cooperateur_dashboard'))
    return redirect(url_for('admin_dashboard'))

@app.route('/ajouter_bien', methods=['GET', 'POST'])
@login_required
@role_required('cooperateur')
def ajouter_bien():
    if request.method == 'POST':
        fichiers_crees, pieces_creees = [], []
        try:
            bien = Bien(**lire_formulaire_bien(request.form), user_id=current_user.id, valide=False)
            for type_document in TYPES_DOCUMENT:
                fichier = request.files.get(f'document_{type_document}')
                if fichier and fichier.filename:
                    pieces_creees.append(enregistrer_document(bien, fichier, type_document).fichier)
            for fichier in request.files.getlist('media'):
                if fichier.filename:
                    nom, type_media = enregistrer_media(fichier)
                    fichiers_crees.append(nom)
                    bien.medias.append(Media(type=type_media, url=nom))
            db.session.add(bien)
            db.session.flush()
            journaliser(bien, 'depot')
            for document in bien.documents:
                journaliser_depot(bien, document)
            db.session.commit()
            flash('Bien ajouté avec succès ! En attente de validation.', 'success')
            return redirect(url_for('cooperateur_dashboard'))
        except FormulaireInvalide as e:
            db.session.rollback()
            supprimer_fichiers(fichiers_crees)
            effacer_documents(pieces_creees)
            flash(str(e), 'danger')
        except SQLAlchemyError:
            db.session.rollback()
            supprimer_fichiers(fichiers_crees)
            effacer_documents(pieces_creees)
            app.logger.exception("Échec de l'ajout d'un bien")
            flash("Une erreur est survenue lors de l'ajout du bien", 'danger')

    # En cas d'erreur, le formulaire est réaffiché avec la saisie de l'utilisateur
    return render_template('ajouter_bien.html', valeurs=request.form)


@app.route('/modifier_bien/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required('cooperateur')
def modifier_bien(id):
    bien = db.get_or_404(Bien, id)

    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))

    if request.method == 'POST':
        try:
            changements = appliquer(bien, lire_formulaire_bien(request.form))
            bien.reinitialiser_audit()
            journaliser(bien, 'modification', changements)
            db.session.commit()
            flash('Bien modifié avec succès ! Il doit être de nouveau audité et validé.', 'success')
            return redirect(url_for('cooperateur_dashboard'))
        except FormulaireInvalide as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception('Échec de la modification du bien %s', id)
            flash('Une erreur est survenue lors de la modification du bien', 'danger')

    return render_template('modifier_bien.html', bien=bien, valeurs=request.form or bien.to_dict())


def preparer_suppression(biens):
    """Consigne la suppression des biens et renvoie la fonction qui efface leurs fichiers.

    Elle est à appeler une fois le commit réussi : un échec ne doit pas perdre de fichier.
    """
    medias = [m.url for b in biens for m in b.medias]
    documents = [d.fichier for b in biens for d in b.documents]
    for bien in biens:
        journaliser(bien, 'suppression', f'Propriétaire : {bien.proprietaire.nom}')

    def effacer():
        supprimer_fichiers(medias)
        effacer_documents(documents)
    return effacer


@app.route('/supprimer_bien/<int:id>', methods=['POST'])
@login_required
@role_required('cooperateur')
def supprimer_bien(id):
    bien = db.get_or_404(Bien, id)

    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))

    effacer = preparer_suppression([bien])
    db.session.delete(bien)
    db.session.commit()
    effacer()
    flash('Bien supprimé avec succès', 'success')
    return redirect(url_for('cooperateur_dashboard'))


@app.route('/auditer_bien/<int:id>', methods=['POST'])
@login_required
@role_required('admin')
def auditer_bien(id):
    """Renseigne le passeport foncier d'un bien (notaire, géomètre, bornage, non-litige, score)."""
    bien = db.get_or_404(Bien, id)
    try:
        changements = appliquer(bien, lire_formulaire_audit(request.form))
        if changements:
            journaliser(bien, 'audit', changements)
        db.session.commit()
        flash('Passeport foncier mis à jour', 'success')
    except FormulaireInvalide as e:
        db.session.rollback()
        flash(str(e), 'danger')
    return redirect(url_for('voir_bien', id=id))


@app.route('/valider_bien/<int:id>', methods=['POST'])
@login_required
@role_required('admin')
def valider_bien(id):
    bien = db.get_or_404(Bien, id)
    if bien.valide:
        return redirect(url_for('admin_dashboard'))
    if alertes_actives(bien):
        flash('Examinez les alertes de ce dossier avant de le valider.', 'warning')
        return redirect(url_for('voir_bien', id=id, _anchor='alertes'))
    try:
        bien.valide = True
        bien.motif_refus = None
        journaliser(bien, 'validation')
        db.session.commit()
        notifications.bien_valide(bien)
        flash('Bien validé avec succès', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception('Échec de %s', request.path)
        flash('Une erreur est survenue lors de la validation du bien', 'danger')

    return redirect(url_for('admin_dashboard'))

@app.route('/voir_bien/<int:id>')
def voir_bien(id):
    bien = db.get_or_404(Bien, id)
    gestionnaire = gere(bien)
    if not bien.valide and not gestionnaire:
        flash('Ce bien n\'est pas disponible', 'danger')
        return redirect(url_for('index'))

    is_favori = False
    if current_user.is_authenticated:
        is_favori = Favori.query.filter_by(user_id=current_user.id, bien_id=bien.id).first() is not None

    evenements = None
    if gestionnaire:
        requete = historique(bien.id)
        if not current_user.is_admin:
            requete = requete.filter(Evenement.action.notin_(Evenement.RESERVEES))
        evenements = requete.limit(20).all()
    dernier_audit = historique(bien.id).filter_by(action='audit').first()
    return render_template(
        'voir_bien.html', bien=bien, is_favori=is_favori, consultable=peut_consulter(bien),
        acces=acces_de(bien), dernier_audit=dernier_audit,
        evenements=evenements, surface_contour=geometrie.surface(bien.contour) if bien.contour else None,
        alertes=alertes_de(bien) if gestionnaire and current_user.is_admin else [])

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Vous avez été déconnecté.', 'info')
    return redirect(url_for('login'))

@app.route('/api/biens')
def api_biens():
    biens = (
        Bien.query.filter_by(valide=True)
        .options(joinedload(Bien.proprietaire), selectinload(Bien.medias))
        .all()
    )
    return jsonify([bien.to_dict() for bien in biens])

@app.route('/create_admin', methods=['GET', 'POST'])
def create_admin():
    # Réservé au développement : en production, passer par `flask create-admin`
    if not app.debug:
        abort(404)

    # Vérifier si un admin existe déjà
    if Utilisateur.query.filter_by(role='admin').first():
        flash('Un compte administrateur existe déjà. Veuillez vous connecter.', 'warning')
        return redirect(url_for('login'))

    if request.method == 'POST':
        nom = (request.form.get('nom') or '').strip()
        email = email_normalise(request.form.get('email'))
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        # Validation des champs
        if not all([nom, email, password, confirm_password]):
            flash('Tous les champs sont requis, avec un email valide', 'danger')
            return redirect(url_for('create_admin'))

        if Utilisateur.query.filter_by(email=email).first():
            flash('Cet email est déjà utilisé', 'danger')
            return redirect(url_for('create_admin'))

        # Validation du mot de passe
        if len(password) < 8:
            flash('Le mot de passe doit contenir au moins 8 caractères', 'danger')
            return redirect(url_for('create_admin'))

        if password != confirm_password:
            flash('Les mots de passe ne correspondent pas', 'danger')
            return redirect(url_for('create_admin'))

        try:
            admin = Utilisateur(nom=nom, email=email, role='admin', email_verifie=True)
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            flash('Compte administrateur créé avec succès ! Vous pouvez maintenant vous connecter.', 'success')
            return redirect(url_for('login'))
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception('Échec de %s', request.path)
            flash('Une erreur est survenue lors de la création du compte', 'danger')

    return render_template('create_admin.html')

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/ajouter_media/<int:bien_id>', methods=['POST'])
@login_required
@role_required('cooperateur')
def ajouter_media(bien_id):
    bien = db.get_or_404(Bien, bien_id)

    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))

    fichier = request.files.get('media')
    if not fichier or not fichier.filename:
        flash('Aucun fichier sélectionné', 'danger')
        return redirect(url_for('modifier_bien', id=bien_id))

    try:
        nom, type_media = enregistrer_media(fichier)
    except FormulaireInvalide as e:
        flash(str(e), 'danger')
        return redirect(url_for('modifier_bien', id=bien_id))

    try:
        db.session.add(Media(type=type_media, url=nom, bien_id=bien_id))
        db.session.commit()
        flash('Média ajouté et optimisé avec succès', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        supprimer_fichiers([nom])
        app.logger.exception("Échec de l'ajout d'un média au bien %s", bien_id)
        flash("Une erreur est survenue lors de l'ajout du média", 'danger')

    return redirect(url_for('modifier_bien', id=bien_id))

@app.route('/api/favori/<int:bien_id>', methods=['POST'])
def toggle_favori(bien_id):
    if not current_user.is_authenticated:
        return jsonify({'success': False, 'message': 'Veuillez vous connecter pour enregistrer ce bien dans vos favoris.', 'login_required': True}), 401

    db.first_or_404(db.select(Bien).filter_by(id=bien_id, valide=True))
    fav = Favori.query.filter_by(user_id=current_user.id, bien_id=bien_id).first()

    if fav:
        db.session.delete(fav)
        db.session.commit()
        is_favori = False
        message = 'Bien retiré de vos favoris'
    else:
        fav = Favori(user_id=current_user.id, bien_id=bien_id)
        db.session.add(fav)
        try:
            db.session.commit()
        except IntegrityError:  # double clic : le favori existe déjà
            db.session.rollback()
        is_favori = True
        message = 'Bien ajouté à vos favoris'

    total = Favori.query.filter_by(user_id=current_user.id).count()
    return jsonify({'success': True, 'is_favori': is_favori, 'count': total, 'message': message})

@app.route('/demande_visite/<int:bien_id>', methods=['POST'])
@limiter.limit('20 per hour')
def planifier_visite(bien_id):
    db.first_or_404(db.select(Bien).filter_by(id=bien_id, valide=True))
    nom = request.form.get('nom', '').strip()
    email = email_normalise(request.form.get('email'))
    telephone = request.form.get('telephone', '').strip()
    date_visite_str = request.form.get('date_visite', '').strip()
    message = request.form.get('message', '').strip()

    if not all([nom, email, telephone, date_visite_str]):
        flash('Veuillez renseigner tous les champs obligatoires, avec un email valide.', 'danger')
        return redirect(url_for('voir_bien', id=bien_id))

    try:
        if 'T' in date_visite_str:
            date_visite = datetime.strptime(date_visite_str, '%Y-%m-%dT%H:%M')
        else:
            date_visite = datetime.strptime(date_visite_str, '%Y-%m-%d')
    except ValueError:
        flash('Format de date invalide pour la visite.', 'danger')
        return redirect(url_for('voir_bien', id=bien_id))

    if date_visite.date() < utcnow().date():
        flash('La date de visite doit être à venir.', 'danger')
        return redirect(url_for('voir_bien', id=bien_id))
    if len(nom) > 100 or len(telephone) > 30 or len(message) > 5000:
        flash('Nom, téléphone ou message trop long.', 'danger')
        return redirect(url_for('voir_bien', id=bien_id))

    demande = DemandeVisite(
        bien_id=bien_id,
        nom=nom,
        email=email,
        telephone=telephone,
        date_visite=date_visite,
        message=message,
        statut='en_attente'
    )
    try:
        db.session.add(demande)
        db.session.commit()
        notifications.visite_demandee(demande)
        flash('Votre demande de visite a bien été transmise ! L\'agent ou propriétaire vous recontactera très vite.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception('Échec de %s', request.path)
        flash('Erreur lors de l\'enregistrement de votre demande.', 'danger')

    return redirect(url_for('voir_bien', id=bien_id))

@app.route('/api/certifier_bien/<int:bien_id>', methods=['POST'])
@login_required
def certifier_bien(bien_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403

    bien = db.get_or_404(Bien, bien_id)
    if not bien.titre_certifie and alertes_actives(bien):
        return jsonify({'success': False, 'message': 'Des alertes restent à examiner sur ce dossier. '
                                                     'Ouvrez sa fiche avant de le certifier.'}), 409
    bien.titre_certifie = not bien.titre_certifie
    journaliser(bien, 'certification' if bien.titre_certifie else 'decertification')
    db.session.commit()

    status_text = "certifié" if bien.titre_certifie else "non certifié"
    return jsonify({
        'success': True,
        'titre_certifie': bien.titre_certifie,
        'message': f'Le bien #{bien.id} est maintenant {status_text}.'
    })

@app.route('/api/demande_visite/<int:demande_id>/statut', methods=['POST'])
@login_required
def changer_statut_visite(demande_id):
    demande = db.get_or_404(DemandeVisite, demande_id)
    bien = demande.bien

    if current_user.role != 'admin' and bien.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403

    data = request.get_json(silent=True) or {}
    nouveau_statut = data.get('statut')
    if nouveau_statut in ('confirmee', 'annulee', 'en_attente'):
        change = demande.statut != nouveau_statut
        demande.statut = nouveau_statut
        db.session.commit()
        if change and nouveau_statut != 'en_attente':
            notifications.visite_traitee(demande)
        return jsonify({'success': True, 'statut': demande.statut, 'message': 'Statut de visite mis à jour'})

    return jsonify({'success': False, 'message': 'Statut invalide'}), 400


@app.route('/supprimer_media/<int:media_id>', methods=['POST'])
@login_required
@role_required('cooperateur')
def supprimer_media(media_id):
    media = db.get_or_404(Media, media_id)
    bien = media.bien

    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))

    nom, bien_id = media.url, bien.id
    db.session.delete(media)
    db.session.commit()
    supprimer_fichiers([nom])
    flash('Média supprimé avec succès', 'success')
    return redirect(url_for('modifier_bien', id=bien_id))

@app.route('/api/changer_role', methods=['POST'])
@login_required
def changer_role():
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403

    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    new_role = data.get('role')

    if not user_id or not new_role:
        return jsonify({'success': False, 'message': 'Données manquantes'}), 400

    if new_role not in ROLES:
        return jsonify({'success': False, 'message': 'Rôle invalide'}), 400

    user = db.session.get(Utilisateur, user_id)
    if not user:
        return jsonify({'success': False, 'message': 'Utilisateur non trouvé'}), 404

    if user.id == current_user.id:
        return jsonify({'success': False, 'message': 'Vous ne pouvez pas modifier votre propre rôle'}), 400

    try:
        user.role = new_role
        db.session.commit()
        return jsonify({'success': True, 'message': 'Rôle mis à jour avec succès'})
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception('Échec de %s', request.path)
        return jsonify({'success': False, 'message': 'Erreur interne'}), 500

@app.route('/api/supprimer_utilisateur/<int:user_id>', methods=['DELETE'])
@login_required
def supprimer_utilisateur(user_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403

    user = db.session.get(Utilisateur, user_id)
    if not user:
        return jsonify({'success': False, 'message': 'Utilisateur non trouvé'}), 404

    if user.id == current_user.id:
        return jsonify({'success': False, 'message': 'Vous ne pouvez pas supprimer votre propre compte'}), 400

    try:
        effacer = preparer_suppression(user.biens)
        db.session.delete(user)
        db.session.commit()
        effacer()
        return jsonify({'success': True, 'message': 'Utilisateur supprimé avec succès'})
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception('Échec de %s', request.path)
        return jsonify({'success': False, 'message': 'Erreur interne'}), 500

@app.route('/api/supprimer_bien/<int:bien_id>', methods=['DELETE'])
@login_required
def supprimer_bien_api(bien_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403

    bien = db.session.get(Bien, bien_id)
    if not bien:
        return jsonify({'success': False, 'message': 'Bien non trouvé'}), 404

    try:
        effacer = preparer_suppression([bien])
        db.session.delete(bien)
        db.session.commit()
        effacer()
        return jsonify({'success': True, 'message': 'Bien supprimé avec succès'})
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception('Échec de %s', request.path)
        return jsonify({'success': False, 'message': 'Erreur interne'}), 500

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT', 5000)))
