# cli.py - Commandes d'administration : `flask create-admin`, `flask seed-demo`
import io
import json
import math
import os
import random
from datetime import datetime, timedelta

import click
from flask import current_app
from PIL import Image, ImageDraw
from werkzeug.datastructures import FileStorage

import geometrie
from dossiers import enregistrer_document
from models import AccesDossier, Bien, DemandeVisite, Favori, Media, Utilisateur, db, utcnow

DEMO_PASSWORD = 'Passer123'
DEMO_IMAGES = [
    '0e34f681-642a-400a-9507-475f4b5cb261.jpeg',
    '1e7f0c49-52c3-472d-b513-55359ed013c2.jpeg',
    '55ca252e-cc88-4d4d-9fca-2381dc7e9404.jpeg',
    'A_duplex_house_is_a_two-unit_residential_building....jpeg',
    'Villa_a_vendre_-_Sipres_Senegal___Dakarvente.jpeg',
    'jpeg',
    'modern_villa_designing.jpeg',
]

# (titre, type, statut, prix, superficie, pays, ville, régime, n° titre, lat, lng, score, date, validé)
DEMO_BIENS = [
    ('Villa contemporaine aux Almadies', 'maison', 'vente', 850e6, 620, 'Sénégal', 'Dakar', 'titre_foncier', 'DEMO-TF-001', 14.7453, -17.5130, 97, '2021-04-12', True),
    ('Terrain viabilisé à Diamniadio', 'terrain', 'vente', 95e6, 1200, 'Sénégal', 'Diamniadio', 'bail', 'DEMO-BAIL-002', 14.7206, -17.1840, 84, '2022-02-03', True),
    ('Résidence balnéaire à Saly', 'maison', 'location', 1.8e6, 450, 'Sénégal', 'Saly', 'titre_foncier', 'DEMO-TF-003', 14.4430, -17.0070, 92, '2023-06-21', True),
    ('Villa de standing à Cocody', 'maison', 'vente', 620e6, 540, "Côte d'Ivoire", 'Abidjan', 'acd', 'DEMO-ACD-004', 5.3599, -3.9810, 96, '2021-10-08', True),
    ('Domaine lagunaire à Assinie', 'terrain', 'vente', 310e6, 3500, "Côte d'Ivoire", 'Assinie', 'acd', 'DEMO-ACD-005', 5.1290, -3.2800, 89, '2024-01-17', True),
    ('Appartement à Bonanjo', 'appartement', 'location', 950e3, 160, 'Cameroun', 'Douala', 'titre_foncier', 'DEMO-TF-006', 4.0430, 9.6880, 90, '2022-09-30', True),
    ('Terrain côtier à Kribi', 'terrain', 'vente', 140e6, 5000, 'Cameroun', 'Kribi', 'bail', 'DEMO-BAIL-007', 2.9400, 9.9100, 82, '2025-03-11', True),
    ('Duplex à Cotonou', 'appartement', 'vente', 175e6, 280, 'Bénin', 'Cotonou', 'cpf', 'DEMO-CPF-008', 6.3560, 2.4030, 95, '2023-11-05', True),
    ('Parcelle à Ouidah', 'terrain', 'vente', 38e6, 900, 'Bénin', 'Ouidah', 'coutumier_purge', 'DEMO-DC-009', 6.3630, 2.0850, 80, '2024-08-19', True),
    ('Villa à Kigali Heights', 'maison', 'vente', 430e6, 700, 'Rwanda', 'Kigali', 'upid', 'DEMO-UPID-010', -1.9530, 30.0930, 98, '2025-07-02', True),
    ('Résidence à Lomé', 'maison', 'vente', 210e6, 480, 'Togo', 'Lomé', 'titre_foncier', 'DEMO-TF-011', 6.1375, 1.2120, 88, '2026-02-14', True),
    ('Terrain en cours d\'instruction à Calavi', 'terrain', 'vente', 24e6, 600, 'Bénin', 'Abomey-Calavi', 'cpf', 'demo dc/009', 6.4480, 2.3550, 0, '2026-06-01', False),
]


def _creer_utilisateur(nom, email, role, password, telephone=None):
    user = Utilisateur.query.filter_by(email=email).first()
    if user is None:
        user = Utilisateur(nom=nom, email=email, role=role, telephone=telephone,
                           email_verifie=True)
        user.set_password(password)
        db.session.add(user)
    return user


def _copier_image(nom_source, nom_cible):
    """Copie WebP dédiée à la démo : supprimer un bien ne touche pas l'image d'origine."""
    dossier = current_app.config['UPLOAD_FOLDER']
    source = os.path.join(dossier, nom_source)
    if not os.path.exists(source):
        return None
    with Image.open(source) as img:
        img.convert('RGB').save(os.path.join(dossier, nom_cible), 'WEBP', quality=85)
    return nom_cible


def _contour_carre(lat, lng, superficie):
    """Carré de la superficie voulue, centré sur le point (approximation suffisante pour la démo)."""
    dy = math.sqrt(superficie) / 2 / 110_600
    dx = dy * 110_600 / (111_320 * math.cos(math.radians(lat)))
    return geometrie.lire(json.dumps({'type': 'Polygon', 'coordinates': [[
        [lng - dx, lat - dy], [lng + dx, lat - dy], [lng + dx, lat + dy], [lng - dx, lat + dy]]]}))


def _piece_fictive(intitule):
    """PDF d'une page, barré de la mention « fictif » : il ne doit jamais passer pour un vrai titre."""
    page = Image.new('RGB', (1240, 1754), 'white')
    dessin = ImageDraw.Draw(page)
    dessin.text((120, 160), 'DOCUMENT FICTIF DE DEMONSTRATION', fill='#b42318', font_size=48)
    dessin.text((120, 260), intitule, fill='#11161d', font_size=40)
    dessin.text((120, 340), 'Sans aucune valeur juridique.', fill='#5f6b78', font_size=32)
    contenu = io.BytesIO()
    page.save(contenu, 'PDF')
    contenu.seek(0)
    return FileStorage(contenu, filename='piece-demo.pdf')


def register_cli(app):
    @app.cli.command('create-admin')
    @click.option('--nom', envvar='ADMIN_NOM', default='Administrateur', show_default=True)
    @click.option('--email', envvar='ADMIN_EMAIL', prompt=True)
    @click.option('--password', envvar='ADMIN_PASSWORD', prompt=True, hide_input=True,
                  confirmation_prompt=True)
    def create_admin_command(nom, email, password):
        """Crée un administrateur (sans effet si l'email existe déjà)."""
        email = email.strip().lower()
        if '@' not in email:
            raise click.ClickException('Email administrateur invalide.')
        if len(password) < 8:
            raise click.ClickException('Le mot de passe doit contenir au moins 8 caractères.')
        existant = Utilisateur.query.filter_by(email=email).first()
        if existant:
            click.echo(f'Compte {email} déjà présent (rôle : {existant.role}), aucune modification.')
            return
        _creer_utilisateur(nom, email, 'admin', password)
        db.session.commit()
        click.echo(f'Administrateur {email} créé.')

    @app.cli.command('seed-demo')
    def seed_demo_command():
        """Charge des comptes et biens FICTIFS de démonstration (idempotent)."""
        if Utilisateur.query.filter_by(email='cooperateur@example.com').first():
            click.echo('Données de démonstration déjà présentes.')
            return

        _creer_utilisateur('Admin Démo', 'admin@example.com', 'admin', DEMO_PASSWORD)
        coop = _creer_utilisateur('Coopérative Démo', 'cooperateur@example.com', 'cooperateur', DEMO_PASSWORD)
        client = _creer_utilisateur('Client Démo', 'client@example.com', 'client', DEMO_PASSWORD)
        db.session.flush()

        biens = []
        for i, (titre, type_bien, statut, prix, superficie, pays, ville, regime, numero,
                lat, lng, score, date, valide) in enumerate(DEMO_BIENS):
            bien = Bien(
                titre=titre,
                description=f'Bien fictif de démonstration situé à {ville} ({pays}), {superficie} m².',
                type_bien=type_bien, statut=statut, prix=prix, superficie=superficie,
                pays=pays, ville=ville, regime_foncier=regime, numero_titre=numero,
                latitude=lat, longitude=lng,
                contour=_contour_carre(lat, lng, superficie) if type_bien == 'terrain' else None,
                valide=valide, score_securite=score,
                titre_certifie=score >= 88,
                audit_notaire='Étude notariale (démo)' if score else None,
                audit_geometre='Cabinet géomètre (démo)' if score else None,
                verification_bornage=score >= 80, certificat_non_litige=score >= 88,
                date_ajout=datetime.fromisoformat(date), user_id=coop.id,
            )
            if type_bien != 'terrain':
                image = _copier_image(DEMO_IMAGES[len(biens) % len(DEMO_IMAGES)], f'demo-{i + 1:02d}.webp')
                if image:
                    bien.medias.append(Media(type='image', url=image))
            db.session.add(bien)
            biens.append(bien)
        db.session.flush()

        rng = random.Random(42)
        for bien, statut in zip(rng.sample(biens[:11], 5),
                                ['confirmee', 'en_attente', 'en_attente', 'annulee', 'confirmee']):
            db.session.add(DemandeVisite(
                bien_id=bien.id, nom=client.nom, email=client.email, telephone='+221770000001',
                date_visite=utcnow() + timedelta(days=rng.randint(2, 20)), statut=statut,
                message='Demande fictive de démonstration.',
            ))
        for bien in biens[:4]:
            enregistrer_document(bien, _piece_fictive('Titre de propriete'), 'titre')
            enregistrer_document(bien, _piece_fictive('Proces-verbal de bornage'), 'bornage')
        for bien, statut in zip(biens, ('accorde', 'en_attente')):
            db.session.add(AccesDossier(bien_id=bien.id, user_id=client.id, statut=statut))
        for bien in biens[:3]:
            db.session.add(Favori(user_id=client.id, bien_id=bien.id))
        db.session.commit()
        click.echo(f'Démo chargée : 3 comptes (mot de passe {DEMO_PASSWORD}), {len(biens)} biens.')
