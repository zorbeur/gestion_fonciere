# comptes.py - Jetons signés, emails de compte et limitation des tentatives
import hashlib
from functools import wraps

from flask import current_app, flash, redirect, request, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import current_user
from itsdangerous import BadData, URLSafeTimedSerializer

from mailer import envoyer_email, lien_public
from models import Utilisateur, db

DUREE_VERIFICATION = 24 * 3600
DUREE_REINITIALISATION = 3600

limiter = Limiter(key_func=get_remote_address)


# --- Clés de limitation ------------------------------------------------------

def cle_email():
    """Email visé, haché : pas d'adresse en clair ni de clé démesurée dans Redis."""
    email = (request.form.get('email') or '').strip().lower()
    return 'email:' + hashlib.sha256(email.encode()).hexdigest()


def cle_email_ip():
    return f'{cle_email()}:{get_remote_address()}'


def cle_utilisateur():
    return f'utilisateur:{current_user.id}' if current_user.is_authenticated else get_remote_address()


# --- Contrôle des rôles ---------------------------------------------------------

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


# --- Jetons -------------------------------------------------------------------

def _serializer(usage):
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt=f'compte-{usage}')


def _creer_jeton(usage, *donnees):
    return _serializer(usage).dumps(donnees)


def _lire_jeton(usage, jeton, duree):
    """Renvoie (utilisateur, preuve), ou (None, None) si le jeton est invalide ou expiré."""
    try:
        user_id, preuve = _serializer(usage).loads(jeton, max_age=duree)
    except (BadData, TypeError, ValueError):
        return None, None
    return db.session.get(Utilisateur, user_id), preuve


def utilisateur_verification(jeton):
    user, email = _lire_jeton('verification', jeton, DUREE_VERIFICATION)
    return user if user and user.email == email else None


def utilisateur_reinitialisation(jeton):
    """L'empreinte change avec le mot de passe : le lien ne sert donc qu'une fois."""
    user, empreinte = _lire_jeton('reinitialisation', jeton, DUREE_REINITIALISATION)
    return user if user and user.empreinte_mot_de_passe == empreinte else None


# --- Emails -------------------------------------------------------------------
# Le nom saisi à l'inscription n'est pas repris : il servirait à glisser du texte
# arbitraire dans un message envoyé à un tiers.

def envoyer_verification(user):
    lien = lien_public('verifier_email', jeton=_creer_jeton('verification', user.id, user.email))
    envoyer_email(user.email, 'Confirmez votre adresse email - Gestion Foncière', f"""Bonjour,

Un compte Gestion Foncière a été créé avec cette adresse. Pour la confirmer,
ouvrez ce lien (valable 24 heures) puis connectez-vous si nécessaire :

{lien}

Si vous n'êtes pas à l'origine de cette inscription, ignorez ce message.
""")


def envoyer_reinitialisation(user):
    lien = lien_public('reinitialiser_mot_de_passe',
                       jeton=_creer_jeton('reinitialisation', user.id, user.empreinte_mot_de_passe))
    envoyer_email(user.email, 'Réinitialisation de votre mot de passe - Gestion Foncière', f"""Bonjour,

Pour choisir un nouveau mot de passe, ouvrez ce lien (valable 1 heure, utilisable une fois) :

{lien}

Si vous n'avez rien demandé, ignorez ce message : votre mot de passe reste inchangé.
""")


def envoyer_confirmation_changement(user):
    envoyer_email(user.email, 'Votre mot de passe a été modifié - Gestion Foncière', f"""Bonjour,

Le mot de passe de votre compte vient d'être modifié et toutes les sessions ont été fermées.

Si ce n'est pas vous, réinitialisez-le sans attendre :
{lien_public('mot_de_passe_oublie')}
""")
