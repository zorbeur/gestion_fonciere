# services.py - Validation des formulaires et gestion des médias
import math
import os
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

import geometrie
import zone
from models import PAYS, REGIMES, STATUTS, TYPES_BIEN, Media, db

IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
VIDEO_EXTENSIONS = {'mp4', 'webm'}


class FormulaireInvalide(ValueError):
    """Erreur de saisie dont le message peut être montré à l'utilisateur."""


# --- Biens -----------------------------------------------------------------

def _texte(form, champ, label, max_len=None, requis=True):
    valeur = (form.get(champ) or '').strip()
    if requis and not valeur:
        raise FormulaireInvalide(f'Le champ « {label} » est obligatoire.')
    if max_len and len(valeur) > max_len:
        raise FormulaireInvalide(f'Le champ « {label} » est limité à {max_len} caractères.')
    return valeur or None


def _nombre(form, champ, label, mini, maxi):
    try:
        valeur = float(form.get(champ, ''))
    except ValueError:
        raise FormulaireInvalide(f'Le champ « {label} » doit être un nombre.') from None
    if not math.isfinite(valeur) or not mini <= valeur <= maxi:
        raise FormulaireInvalide(f'Le champ « {label} » doit être compris entre {mini:g} et {maxi:g}.')
    return valeur


def _choix(form, champ, label, autorises):
    valeur = form.get(champ)
    if valeur not in autorises:
        raise FormulaireInvalide(f'Valeur invalide pour « {label} ».')
    return valeur


def lire_formulaire_bien(form):
    """Valide le formulaire de dépôt/modification et renvoie les attributs du Bien."""
    valeurs = {
        'titre': _texte(form, 'titre', 'Titre', 100),
        'description': _texte(form, 'description', 'Description', 10_000),
        'type_bien': _choix(form, 'type_bien', 'Type de bien', TYPES_BIEN),
        'statut': _choix(form, 'statut', 'Statut', STATUTS),
        'prix': _nombre(form, 'prix', 'Prix', 1, 1e13),
        'superficie': _nombre(form, 'superficie', 'Superficie', 1, 1e9),
        'pays': _choix(form, 'pays', 'Pays', PAYS),
        'ville': _texte(form, 'ville', 'Ville', 100),
        'regime_foncier': _choix(form, 'regime_foncier', 'Régime foncier', REGIMES),
        'numero_titre': _texte(form, 'numero_titre', 'N° de titre', 100, requis=False),
        'latitude': _nombre(form, 'latitude', 'Latitude', -90, 90),
        'longitude': _nombre(form, 'longitude', 'Longitude', -180, 180),
        'contour': None,
    }
    if (form.get('contour') or '').strip():
        try:
            valeurs['contour'] = geometrie.lire(form['contour'])
        except geometrie.ContourInvalide as e:
            raise FormulaireInvalide(str(e)) from None
        # Le contour fait foi : la position en est déduite
        valeurs['latitude'], valeurs['longitude'] = geometrie.centre(valeurs['contour'])
    if not zone.est_dans(valeurs['pays'], valeurs['latitude'], valeurs['longitude']):
        raise FormulaireInvalide(f"La position indiquée n'est pas dans le pays choisi ({valeurs['pays']}). "
                                 'Corrigez le pays ou déplacez le bien sur la carte.')
    return valeurs


def lire_formulaire_audit(form):
    """Valide la saisie du passeport foncier (administrateur)."""
    return {
        'audit_notaire': _texte(form, 'audit_notaire', 'Notaire', 150, requis=False),
        'audit_geometre': _texte(form, 'audit_geometre', 'Géomètre', 150, requis=False),
        'verification_bornage': 'verification_bornage' in form,
        'certificat_non_litige': 'certificat_non_litige' in form,
        'score_securite': int(_nombre(form, 'score_securite', 'Score de sécurité', 0, 100)),
    }


def lire_motif(form, label='Motif du refus'):
    return _texte(form, 'motif', label, 1000)


# --- Médias ----------------------------------------------------------------

def _chemin(nom_fichier):
    return os.path.join(current_app.config['UPLOAD_FOLDER'], nom_fichier)


def enregistrer_media(fichier, max_dim=1600, quality=85):
    """Enregistre un téléversement (images converties en WebP) et renvoie (nom, type)."""
    ext = os.path.splitext(fichier.filename or '')[1].lstrip('.').lower()

    if ext in VIDEO_EXTENSIONS:
        nom = f'{uuid.uuid4().hex}.{ext}'
        fichier.save(_chemin(nom))
        return nom, 'video'
    if ext not in IMAGE_EXTENSIONS:
        raise FormulaireInvalide(f'Format non pris en charge : {fichier.filename}')

    nom = f'{uuid.uuid4().hex}.webp'
    try:
        with Image.open(fichier) as source:
            img = ImageOps.exif_transpose(source)
            img = img.convert('RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB')
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise FormulaireInvalide(f'Image illisible ou corrompue : {fichier.filename}') from None
    img.save(_chemin(nom), 'WEBP', quality=quality)
    return nom, 'image'


def supprimer_fichiers(noms):
    """Supprime du disque les fichiers qui ne sont plus référencés. À appeler après le commit."""
    for nom in set(noms):
        if db.session.query(Media.id).filter_by(url=nom).first():
            continue
        try:
            os.remove(_chemin(nom))
        except FileNotFoundError:
            pass
        except OSError:
            current_app.logger.exception('Suppression impossible du média %s', nom)
