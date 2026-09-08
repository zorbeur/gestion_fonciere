# models.py
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
import os

db = SQLAlchemy()

class Media(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    type = db.Column(db.String(10), nullable=False)  # 'image' ou 'video'
    url = db.Column(db.String(255), nullable=False)
    date_ajout = db.Column(db.DateTime, default=datetime.utcnow)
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
    role = db.Column(db.String(50), nullable=False, default='client')
    date_inscription = db.Column(db.DateTime, default=datetime.utcnow)
    biens = db.relationship('Bien', backref='proprietaire', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Utilisateur {self.nom}>"

    def get_id(self):
        return str(self.id)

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
    prix = db.Column(db.Float, nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    valide = db.Column(db.Boolean, default=False)
    titre_certifie = db.Column(db.Boolean, default=False)
    pays = db.Column(db.String(100), default='Sénégal')
    ville = db.Column(db.String(100), default='Dakar')
    regime_foncier = db.Column(db.String(50), default='titre_foncier')  # 'titre_foncier', 'acd', 'cpf', 'bail', 'coutumier_purge'
    superficie = db.Column(db.Float, default=500.0)
    numero_titre = db.Column(db.String(100), default='TF-10482/DK')
    score_securite = db.Column(db.Integer, default=95)
    audit_notaire = db.Column(db.String(150), default='Étude Notariale Agréée')
    audit_geometre = db.Column(db.String(150), default='Cabinet Géomètre-Expert Agréé')
    verification_bornage = db.Column(db.Boolean, default=True)
    certificat_non_litige = db.Column(db.Boolean, default=True)
    date_ajout = db.Column(db.DateTime, default=datetime.utcnow)
    date_modification = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('utilisateur.id', ondelete='CASCADE'), nullable=False)
    medias = db.relationship('Media', backref='bien', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<Bien {self.titre}>"

    @property
    def prix_formatted(self):
        return f"{self.prix:,.0f} FCFA"

    @property
    def regime_label(self):
        labels = {
            'titre_foncier': 'Titre Foncier (TF)',
            'acd': 'Arrêté de Concession Définitive (ACD)',
            'cpf': 'Certificat de Propriété Foncière (CPF)',
            'bail': 'Bail Emphytéotique de l\'État',
            'coutumier_purge': 'Droit Coutumier Approuvé & Purgé'
        }
        return labels.get(self.regime_foncier, 'Titre Foncier (TF)')

    @property
    def grade_securite(self):
        if self.score_securite >= 95:
            return 'A+ Inattaquable'
        elif self.score_securite >= 88:
            return 'A Sécurisé'
        elif self.score_securite >= 80:
            return 'B Régularisé'
        return 'C Audit Renforcé'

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
            'numero_titre': self.numero_titre or 'TF-10482',
            'score_securite': self.score_securite or 95,
            'grade_securite': self.grade_securite,
            'date_ajout': self.date_ajout.isoformat(),
            'proprietaire': self.proprietaire.nom,
            'medias': [{'type': m.type, 'url': m.url} for m in self.medias]
        }

class Favori(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilisateur.id', ondelete='CASCADE'), nullable=False)
    bien_id = db.Column(db.Integer, db.ForeignKey('bien.id', ondelete='CASCADE'), nullable=False)
    date_ajout = db.Column(db.DateTime, default=datetime.utcnow)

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
    date_creation = db.Column(db.DateTime, default=datetime.utcnow)

    bien = db.relationship('Bien', backref=db.backref('demandes_visite', lazy=True, cascade='all, delete-orphan'))

