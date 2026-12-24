# models.py
import hashlib

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

TYPES_BIEN = {'terrain': 'Terrain', 'maison': 'Villa / Maison', 'appartement': 'Appartement'}
STATUTS = {'vente': 'À vendre', 'location': 'À louer'}
ROLES = {'client': 'Client / Investisseur', 'cooperateur': 'Coopérateur Foncier', 'admin': 'Administrateur'}
PAYS = {
    'Sénégal': '🇸🇳', "Côte d'Ivoire": '🇨🇮', 'Cameroun': '🇨🇲',
    'Bénin': '🇧🇯', 'Rwanda': '🇷🇼', 'Togo': '🇹🇬',
}
REGIMES = {
    'titre_foncier': 'Titre Foncier (TF)',
    'acd': 'Arrêté de Concession Définitive (ACD)',
    'cpf': 'Certificat de Propriété Foncière (CPF)',
    'upid': 'UPID / Freehold (Rwanda)',
    'bail': "Bail Emphytéotique de l'État",
    'coutumier_purge': 'Droit Coutumier Approuvé & Purgé',
}

REGIMES_COURTS = {
    'titre_foncier': 'Titre foncier', 'acd': 'ACD', 'cpf': 'CPF',
    'upid': 'UPID', 'bail': 'Bail emphytéotique', 'coutumier_purge': 'Droit coutumier',
}


def utcnow():
    """UTC naïf : MySQL DATETIME ne stocke pas de fuseau."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Media(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    type = db.Column(db.String(10), nullable=False)  # 'image' ou 'video'
    url = db.Column(db.String(255), nullable=False)
    date_ajout = db.Column(db.DateTime, default=utcnow)
    bien_id = db.Column(db.Integer, db.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False)

    def __repr__(self):
        return f"<Media {self.type} {self.url}>"

class Utilisateur(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    nom = db.Column(db.String(100), nullable=False)
    prenom = db.Column(db.String(100), nullable=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    telephone = db.Column(db.String(30), nullable=True)
    mot_de_passe = db.Column(db.String(512), nullable=False)
    email_verifie = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    role = db.Column(db.String(50), nullable=False, default='client')
    date_inscription = db.Column(db.DateTime, default=utcnow)
    biens = db.relationship('Bien', backref='proprietaire', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Utilisateur {self.nom}>"

    def get_id(self):
        # L'empreinte lie la session au mot de passe : le changer déconnecte tous les appareils
        return f'{self.id}:{self.empreinte_mot_de_passe}'

    @property
    def empreinte_mot_de_passe(self):
        return hashlib.sha256(self.mot_de_passe.encode()).hexdigest()[:24]

    def set_password(self, password):
        self.mot_de_passe = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.mot_de_passe, password)

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def is_cooperateur(self):
        return self.role == 'cooperateur'

class Bien(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    titre = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    type_bien = db.Column(db.String(50), nullable=False)
    statut = db.Column(db.String(50), nullable=False)
    prix = db.Column(db.Double, nullable=False)
    latitude = db.Column(db.Double, nullable=False)
    longitude = db.Column(db.Double, nullable=False)
    valide = db.Column(db.Boolean, default=False)
    titre_certifie = db.Column(db.Boolean, default=False)
    pays = db.Column(db.String(100), default='Sénégal')
    ville = db.Column(db.String(100), default='Dakar')
    regime_foncier = db.Column(db.String(50), default='titre_foncier')  # clé de REGIMES
    superficie = db.Column(db.Double, default=500.0)
    numero_titre = db.Column(db.String(100), nullable=True)
    # Passeport foncier : rien n'est acquis tant qu'un administrateur ne l'a pas renseigné
    score_securite = db.Column(db.Integer, default=0)
    audit_notaire = db.Column(db.String(150), nullable=True)
    audit_geometre = db.Column(db.String(150), nullable=True)
    verification_bornage = db.Column(db.Boolean, default=False)
    certificat_non_litige = db.Column(db.Boolean, default=False)
    date_ajout = db.Column(db.DateTime, default=utcnow)
    date_modification = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('utilisateur.id', ondelete='CASCADE'), nullable=False)
    medias = db.relationship('Media', backref='bien', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Bien {self.titre}>"

    @property
    def prix_formatted(self):
        return f"{self.prix:,.0f} FCFA"

    @property
    def regime_label(self):
        return REGIMES.get(self.regime_foncier, REGIMES['titre_foncier'])

    @property
    def grade_securite(self):
        score = self.score_securite or 0
        if score >= 95:
            return 'A+ Inattaquable'
        if score >= 88:
            return 'A Sécurisé'
        if score >= 80:
            return 'B Régularisé'
        return 'C Audit Renforcé'

    @property
    def passeport_complet(self):
        return bool(self.audit_notaire and self.audit_geometre
                    and self.verification_bornage and self.certificat_non_litige)

    def reinitialiser_audit(self):
        """Toute modification du dossier invalide l'audit : il doit repasser par l'administration."""
        self.valide = False
        self.titre_certifie = False
        self.verification_bornage = False
        self.certificat_non_litige = False
        self.audit_notaire = None
        self.audit_geometre = None
        self.score_securite = 0

    def to_map_dict(self):
        """Charge utile minimale pour les marqueurs Leaflet."""
        return {
            'id': self.id,
            'titre': self.titre,
            'type_bien': self.type_bien,
            'statut': self.statut,
            'prix': self.prix,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'titre_certifie': self.titre_certifie,
            'pays': self.pays,
            'ville': self.ville,
            'regime_label': self.regime_label,
        }

    def to_dict(self):
        return {
            'id': self.id,
            'titre': self.titre,
            'description': self.description,
            'type_bien': self.type_bien,
            'statut': self.statut,
            'prix': self.prix,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'valide': self.valide,
            'titre_certifie': self.titre_certifie,
            'pays': self.pays or 'Sénégal',
            'ville': self.ville or 'Dakar',
            'regime_foncier': self.regime_foncier or 'titre_foncier',
            'regime_label': self.regime_label,
            'superficie': self.superficie or 500,
            'numero_titre': self.numero_titre,
            'score_securite': self.score_securite or 0,
            'grade_securite': self.grade_securite,
            'date_ajout': self.date_ajout.isoformat(),
            'proprietaire': self.proprietaire.nom,
            'medias': [{'type': m.type, 'url': m.url} for m in self.medias]
        }

class Favori(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilisateur.id', ondelete='CASCADE'), nullable=False)
    bien_id = db.Column(db.Integer, db.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False)
    date_ajout = db.Column(db.DateTime, default=utcnow)

    utilisateur = db.relationship('Utilisateur', backref=db.backref('favoris', lazy=True, cascade='all, delete-orphan'))
    bien = db.relationship('Bien', backref=db.backref('favoris', lazy=True, cascade='all, delete-orphan'))

    __table_args__ = (db.UniqueConstraint('user_id', 'bien_id', name='_user_bien_uc'),)

class DemandeVisite(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    bien_id = db.Column(db.Integer, db.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False)
    nom = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    telephone = db.Column(db.String(30), nullable=False)
    date_visite = db.Column(db.DateTime, nullable=False)
    message = db.Column(db.Text, nullable=True)
    statut = db.Column(db.String(20), default='en_attente')  # 'en_attente', 'confirmee', 'annulee'
    date_creation = db.Column(db.DateTime, default=utcnow)

    bien = db.relationship('Bien', backref=db.backref('demandes_visite', lazy=True, cascade='all, delete-orphan'))

