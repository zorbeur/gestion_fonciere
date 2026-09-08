# app.py
from flask import Flask, jsonify, request, render_template, redirect, url_for, flash, send_from_directory
from configs import Config
from models import db, Utilisateur, Bien, Media, Favori, DemandeVisite
from flask_jwt_extended import create_access_token, jwt_required, JWTManager, get_jwt_identity, verify_jwt_in_request, get_jwt
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from datetime import datetime
import os
import uuid
from werkzeug.utils import secure_filename
from PIL import Image, ImageOps
import json

app = Flask(__name__)
app.config.from_object(Config)

# Initialisation des extensions
db.init_app(app)
jwt = JWTManager(app)

# Configuration de Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Création du dossier uploads s'il n'existe pas
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

@login_manager.user_loader
def load_user(user_id):
    return Utilisateur.query.get(int(user_id))

def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role != role:
                flash('Accès non autorisé', 'danger')
                return redirect(url_for('login'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'mp4', 'webm'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_optimized_media(file_storage, upload_folder, max_dim=1600, quality=85):
    """Compresse et convertit les images en WebP avec Pillow pour un chargement rapide."""
    orig_filename = secure_filename(file_storage.filename)
    ext = orig_filename.rsplit('.', 1)[1].lower() if '.' in orig_filename else ''
    
    if ext in ('mp4', 'webm'):
        unique_name = f"{uuid.uuid4().hex}_{orig_filename}"
        dest_path = os.path.join(upload_folder, unique_name)
        file_storage.save(dest_path)
        return unique_name, 'video'
    
    unique_name = f"{uuid.uuid4().hex}.webp"
    dest_path = os.path.join(upload_folder, unique_name)
    try:
        img = Image.open(file_storage)
        img = ImageOps.exif_transpose(img)
        if img.mode in ('RGBA', 'P'):
            img = img.convert('RGBA')
        else:
            img = img.convert('RGB')
        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        img.save(dest_path, 'WEBP', quality=quality, optimize=True)
        return unique_name, 'image'
    except Exception:
        fallback_name = f"{uuid.uuid4().hex}_{orig_filename}"
        dest_path = os.path.join(upload_folder, fallback_name)
        file_storage.seek(0)
        file_storage.save(dest_path)
        return fallback_name, 'image'

@app.context_processor
def inject_global_vars():
    fav_count = 0
    if current_user.is_authenticated:
        fav_count = Favori.query.filter_by(user_id=current_user.id).count()
    return dict(
        favoris_count=fav_count,
        default_whatsapp=app.config.get('DEFAULT_WHATSAPP_NUMBER', '+221770000000')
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

    # Tous les biens filtrés pour le clustering de la carte (Leaflet)
    all_matching = query.all()
    all_biens_map = [b.to_dict() for b in all_matching]

    # Pagination ordonnée par date d'ajout décroissante
    pagination = query.order_by(Bien.date_ajout.desc()).paginate(page=page, per_page=per_page, error_out=False)
    biens_list = [b.to_dict() for b in pagination.items]

    # Liste des pays disponibles
    available_countries = ['Sénégal', 'Côte d\'Ivoire', 'Cameroun', 'Bénin', 'Rwanda', 'Togo']

    # Liste des IDs favoris de l'utilisateur connecté
    user_favoris_ids = []
    if current_user.is_authenticated:
        user_favoris_ids = [f.bien_id for f in current_user.favoris]

    return render_template(
        'index.html',
        biens=biens_list,
        all_biens_map=all_biens_map,
        pagination=pagination,
        user_favoris_ids=user_favoris_ids,
        available_countries=available_countries
    )


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        # Validation des champs requis
        if not all([email, password]):
            flash('Email et mot de passe sont requis', 'danger')
            return redirect(url_for('login'))
        
        user = Utilisateur.query.filter_by(email=email).first()
        
        if user and user.check_password(password):
            login_user(user)
            next_page = request.args.get('next')
            flash('Connexion réussie !', 'success')
            return redirect(next_page or url_for('index'))
        else:
            flash('Email ou mot de passe incorrect', 'danger')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        nom = request.form.get('nom')
        email = request.form.get('email')
        telephone = request.form.get('telephone', '').strip()
        password = request.form.get('password')
        role = request.form.get('role', 'client')
        
        # Validation des champs requis
        if not all([nom, email, password]):
            flash('Nom, email et mot de passe sont obligatoires', 'danger')
            return redirect(url_for('register'))
        
        # Validation de l'email
        if Utilisateur.query.filter_by(email=email).first():
            flash('Cet email est déjà utilisé', 'danger')
            return redirect(url_for('register'))
        
        # Validation du mot de passe
        if len(password) < 6:
            flash('Le mot de passe doit contenir au moins 6 caractères', 'danger')
            return redirect(url_for('register'))
        
        try:
            user = Utilisateur(nom=nom, email=email, telephone=telephone, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Inscription réussie ! Vous pouvez maintenant vous connecter.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash('Une erreur est survenue lors de l\'inscription', 'danger')
    
    return render_template('register.html')

@app.route('/admin/dashboard')
@login_required
@role_required('admin')
def admin_dashboard():
    biens = Bien.query.order_by(Bien.date_ajout.desc()).all()
    users = Utilisateur.query.all()
    demandes = DemandeVisite.query.all()

    # Filtre pays optionnel
    filter_pays = request.args.get('pays', '').strip()
    if filter_pays:
        stats_biens = [b for b in biens if b.pays == filter_pays]
    else:
        stats_biens = biens

    # 1. Métriques Macro & Financières
    total_biens = len(stats_biens)
    valides_count = sum(1 for b in stats_biens if b.valide)
    en_attente_count = total_biens - valides_count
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
        'Titre Foncier (TF)': sum(1 for b in stats_biens if b.regime_foncier == 'titre_foncier'),
        'ACD (Côte d\'Ivoire)': sum(1 for b in stats_biens if b.regime_foncier == 'acd'),
        'CPF (Bénin)': sum(1 for b in stats_biens if b.regime_foncier == 'cpf'),
        'Bail Emphytéotique': sum(1 for b in stats_biens if b.regime_foncier == 'bail'),
        'Coutumier Purifié': sum(1 for b in stats_biens if b.regime_foncier == 'coutumier_purge')
    }

    # Répartition par grade de sécurité
    grades_counts = {
        'Grade A+ (Inattaquable >= 95)': sum(1 for b in stats_biens if (b.score_securite or 0) >= 95),
        'Grade A (Sécurisé 88-94)': sum(1 for b in stats_biens if 88 <= (b.score_securite or 0) < 95),
        'Grade B (Régularisé 80-87)': sum(1 for b in stats_biens if 80 <= (b.score_securite or 0) < 88),
        'Grade C (Audit Renforcé < 80)': sum(1 for b in stats_biens if (b.score_securite or 0) < 80)
    }

    # 3. Répartition Panafricaine Géographique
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

    # 4. Historique Temporel sur 5+ ans (2021-2026)
    years = [2021, 2022, 2023, 2024, 2025, 2026]
    yearly_counts = {y: 0 for y in years}
    yearly_values = {y: 0 for y in years}
    for b in biens:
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

    return render_template('admin_dashboard.html', biens=stats_biens, users=users, stats=stats)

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
            query = query.filter_by(valide=False)

    # Exécuter la requête filtrée
    biens = query.order_by(Bien.date_ajout.desc()).all()

    # Récupérer les demandes de visite pour les biens de ce coopérateur
    demandes_visite = DemandeVisite.query.join(Bien).filter(Bien.user_id == current_user.id).order_by(DemandeVisite.date_creation.desc()).all()

    return render_template('cooperateur_dashboard.html', biens=biens, demandes_visite=demandes_visite)

@app.route('/client/dashboard')
@login_required
@role_required('client')
def client_dashboard():
    favoris = Favori.query.filter_by(user_id=current_user.id).order_by(Favori.date_ajout.desc()).all()
    demandes = DemandeVisite.query.filter_by(email=current_user.email).order_by(DemandeVisite.date_creation.desc()).all()
    return render_template('client_dashboard.html', favoris=favoris, demandes=demandes)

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
        try:
            bien = Bien(
                titre=request.form.get('titre'),
                description=request.form.get('description'),
                type_bien=request.form.get('type_bien'),
                statut=request.form.get('statut'),
                prix=float(request.form.get('prix')),
                latitude=float(request.form.get('latitude')),
                longitude=float(request.form.get('longitude')),
                user_id=current_user.id,
                valide=False
            )
            db.session.add(bien)
            db.session.flush() # Récupère l'ID du bien créé pour associer les médias

            # Gestion et compression automatique WebP des photos/vidéos téléversées
            uploaded_files = request.files.getlist('media')
            for file in uploaded_files:
                if file and file.filename != '' and allowed_file(file.filename):
                    filename, media_type = save_optimized_media(file, app.config['UPLOAD_FOLDER'])
                    media = Media(type=media_type, url=filename, bien_id=bien.id)
                    db.session.add(media)

            db.session.commit()
            flash('Bien ajouté avec succès et optimisé au format WebP ! En attente de validation.', 'success')
            return redirect(url_for('cooperateur_dashboard'))
        except Exception as e:
            db.session.rollback()
            flash(f'Une erreur est survenue lors de l\'ajout du bien: {str(e)}', 'danger')
    
    return render_template('ajouter_bien.html')


@app.route('/modifier_bien/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required('cooperateur')
def modifier_bien(id):
    bien = Bien.query.get_or_404(id)
    
    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        try:
            bien.titre = request.form.get('titre')
            bien.description = request.form.get('description')
            bien.type_bien = request.form.get('type_bien')
            bien.statut = request.form.get('statut')
            bien.prix = float(request.form.get('prix'))
            bien.latitude = float(request.form.get('latitude'))
            bien.longitude = float(request.form.get('longitude'))
            bien.valide = False  # Le bien doit être revalidé après modification
            
            db.session.commit()
            flash('Bien modifié avec succès ! En attente de validation.', 'success')
            return redirect(url_for('cooperateur_dashboard'))
        except Exception as e:
            db.session.rollback()
            flash('Une erreur est survenue lors de la modification du bien', 'danger')
    
    return render_template('modifier_bien.html', bien=bien)

@app.route('/supprimer_bien/<int:id>')
@login_required
@role_required('cooperateur')
def supprimer_bien(id):
    bien = Bien.query.get_or_404(id)
    
    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))
    
    try:
        db.session.delete(bien)
        db.session.commit()
        flash('Bien supprimé avec succès', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Une erreur est survenue lors de la suppression du bien', 'danger')
    
    return redirect(url_for('cooperateur_dashboard'))

@app.route('/valider_bien/<int:id>', methods=['POST'])
@login_required
@role_required('admin')
def valider_bien(id):
    bien = Bien.query.get_or_404(id)
    try:
        bien.valide = True
        db.session.commit()
        flash('Bien validé avec succès', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Une erreur est survenue lors de la validation du bien', 'danger')
    
    return redirect(url_for('admin_dashboard'))

@app.route('/voir_bien/<int:id>')
def voir_bien(id):
    bien = Bien.query.get_or_404(id)
    if not bien.valide and not (current_user.is_authenticated and 
                              (current_user.is_admin or 
                               (current_user.is_cooperateur and bien.user_id == current_user.id))):
        flash('Ce bien n\'est pas disponible', 'danger')
        return redirect(url_for('index'))
    
    is_favori = False
    if current_user.is_authenticated:
        is_favori = Favori.query.filter_by(user_id=current_user.id, bien_id=bien.id).first() is not None

    return render_template('voir_bien.html', bien=bien, is_favori=is_favori)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Vous avez été déconnecté.', 'info')
    return redirect(url_for('login'))

@app.route('/api/biens')
def api_biens():
    biens = Bien.query.filter_by(valide=True).all()
    return jsonify([bien.to_dict() for bien in biens])

@app.route('/create_admin', methods=['GET', 'POST'])
def create_admin():
    # Vérifier si un admin existe déjà
    if Utilisateur.query.filter_by(role='admin').first():
        flash('Un compte administrateur existe déjà. Veuillez vous connecter.', 'warning')
        return redirect(url_for('login'))

    if request.method == 'POST':
        nom = request.form.get('nom')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        # Validation des champs
        if not all([nom, email, password, confirm_password]):
            flash('Tous les champs sont requis', 'danger')
            return redirect(url_for('create_admin'))
        
        # Validation de l'email
        if not '@' in email or not '.' in email:
            flash('Veuillez entrer une adresse email valide', 'danger')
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
            admin = Utilisateur(nom=nom, email=email, role='admin')
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            flash('Compte administrateur créé avec succès ! Vous pouvez maintenant vous connecter.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash('Une erreur est survenue lors de la création du compte', 'danger')
    
    return render_template('create_admin.html')

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/ajouter_media/<int:bien_id>', methods=['POST'])
@login_required
@role_required('cooperateur')
def ajouter_media(bien_id):
    bien = Bien.query.get_or_404(bien_id)
    
    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))
    
    if 'media' not in request.files:
        flash('Aucun fichier sélectionné', 'danger')
        return redirect(url_for('modifier_bien', id=bien_id))
    
    file = request.files['media']
    if file.filename == '':
        flash('Aucun fichier sélectionné', 'danger')
        return redirect(url_for('modifier_bien', id=bien_id))
    
    if file and allowed_file(file.filename):
        filename, media_type = save_optimized_media(file, app.config['UPLOAD_FOLDER'])
        media = Media(type=media_type, url=filename, bien_id=bien_id)
        
        try:
            db.session.add(media)
            db.session.commit()
            flash('Média ajouté et optimisé avec succès', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Une erreur est survenue lors de l\'ajout du média', 'danger')
    
    return redirect(url_for('modifier_bien', id=bien_id))

@app.route('/api/favori/<int:bien_id>', methods=['POST'])
def toggle_favori(bien_id):
    if not current_user.is_authenticated:
        return jsonify({'success': False, 'message': 'Veuillez vous connecter pour enregistrer ce bien dans vos favoris.', 'login_required': True}), 401
    
    bien = Bien.query.get_or_404(bien_id)
    fav = Favori.query.filter_by(user_id=current_user.id, bien_id=bien_id).first()
    
    if fav:
        db.session.delete(fav)
        db.session.commit()
        is_favori = False
        message = 'Bien retiré de vos favoris'
    else:
        fav = Favori(user_id=current_user.id, bien_id=bien_id)
        db.session.add(fav)
        db.session.commit()
        is_favori = True
        message = 'Bien ajouté à vos favoris'
    
    total = Favori.query.filter_by(user_id=current_user.id).count()
    return jsonify({'success': True, 'is_favori': is_favori, 'count': total, 'message': message})

@app.route('/demande_visite/<int:bien_id>', methods=['POST'])
def planifier_visite(bien_id):
    bien = Bien.query.get_or_404(bien_id)
    nom = request.form.get('nom', '').strip()
    email = request.form.get('email', '').strip()
    telephone = request.form.get('telephone', '').strip()
    date_visite_str = request.form.get('date_visite', '').strip()
    message = request.form.get('message', '').strip()

    if not all([nom, email, telephone, date_visite_str]):
        flash('Veuillez renseigner tous les champs obligatoires.', 'danger')
        return redirect(url_for('voir_bien', id=bien_id))

    try:
        if 'T' in date_visite_str:
            date_visite = datetime.strptime(date_visite_str, '%Y-%m-%dT%H:%M')
        else:
            date_visite = datetime.strptime(date_visite_str, '%Y-%m-%d')
    except Exception:
        flash('Format de date invalide pour la visite.', 'danger')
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
        flash('Votre demande de visite a bien été transmise ! L\'agent ou propriétaire vous recontactera très vite.', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Erreur lors de l\'enregistrement de votre demande.', 'danger')

    return redirect(url_for('voir_bien', id=bien_id))

@app.route('/api/certifier_bien/<int:bien_id>', methods=['POST'])
@login_required
def certifier_bien(bien_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    
    bien = Bien.query.get_or_404(bien_id)
    bien.titre_certifie = not bien.titre_certifie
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
    demande = DemandeVisite.query.get_or_404(demande_id)
    bien = demande.bien
    
    if current_user.role != 'admin' and bien.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    
    data = request.get_json() or {}
    nouveau_statut = data.get('statut')
    if nouveau_statut in ('confirmee', 'annulee', 'en_attente'):
        demande.statut = nouveau_statut
        db.session.commit()
        return jsonify({'success': True, 'statut': demande.statut, 'message': 'Statut de visite mis à jour'})
    
    return jsonify({'success': False, 'message': 'Statut invalide'}), 400


@app.route('/supprimer_media/<int:media_id>')
@login_required
@role_required('cooperateur')
def supprimer_media(media_id):
    media = Media.query.get_or_404(media_id)
    bien = media.bien
    
    if bien.user_id != current_user.id:
        flash('Accès non autorisé', 'danger')
        return redirect(url_for('index'))
    
    try:
        # Supprimer le fichier physique
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], media.url)
        if os.path.exists(file_path):
            os.remove(file_path)
        
        db.session.delete(media)
        db.session.commit()
        flash('Média supprimé avec succès', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Une erreur est survenue lors de la suppression du média', 'danger')
    
    return redirect(url_for('modifier_bien', id=bien.id))

@app.route('/api/changer_role', methods=['POST'])
@login_required
def changer_role():
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    
    data = request.get_json()
    user_id = data.get('user_id')
    new_role = data.get('role')
    
    if not user_id or not new_role:
        return jsonify({'success': False, 'message': 'Données manquantes'}), 400
    
    if new_role not in ['admin', 'cooperateur', 'client']:
        return jsonify({'success': False, 'message': 'Rôle invalide'}), 400
    
    user = Utilisateur.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'Utilisateur non trouvé'}), 404
    
    try:
        user.role = new_role
        db.session.commit()
        return jsonify({'success': True, 'message': 'Rôle mis à jour avec succès'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/supprimer_utilisateur/<int:user_id>', methods=['DELETE'])
@login_required
def supprimer_utilisateur(user_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    
    user = Utilisateur.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'Utilisateur non trouvé'}), 404
    
    if user.id == current_user.id:
        return jsonify({'success': False, 'message': 'Vous ne pouvez pas supprimer votre propre compte'}), 400
    
    try:
        db.session.delete(user)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Utilisateur supprimé avec succès'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/supprimer_bien/<int:bien_id>', methods=['DELETE'])
@login_required
def supprimer_bien_api(bien_id):
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    
    bien = Bien.query.get(bien_id)
    if not bien:
        return jsonify({'success': False, 'message': 'Bien non trouvé'}), 404
    
    try:
        # Supprimer les médias associés
        for media in bien.medias:
            if media.url:
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], media.url))
                except:
                    pass
            db.session.delete(media)
        
        db.session.delete(bien)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Bien supprimé avec succès'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
