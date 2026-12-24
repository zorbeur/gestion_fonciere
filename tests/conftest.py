import os
import tempfile

# La configuration est lue à l'import de l'application : l'environnement doit être fixé avant.
os.environ.update(
    SECRET_KEY='test',
    DEBUG='false',
    DEMO_MODE='false',
    SESSION_COOKIE_SECURE='false',
    DATABASE_URL='sqlite://',
    RATELIMIT_STORAGE_URI='memory://',
    SMTP_HOST='smtp.test',
    PUBLIC_URL='https://foncier.test',
    DOCUMENTS_FOLDER=tempfile.mkdtemp(prefix='gf-pieces-'),
    UPLOAD_FOLDER=tempfile.mkdtemp(prefix='gf-uploads-'),
)

import pytest  # noqa: E402
from flask import g  # noqa: E402
from flask.testing import FlaskClient  # noqa: E402

from app import app as flask_app  # noqa: E402
import mailer  # noqa: E402
from comptes import limiter  # noqa: E402
from models import Bien, Utilisateur, db  # noqa: E402

PASSWORD = 'motdepasse'


class ClientIsole(FlaskClient):
    """Le contexte applicatif des fixtures partage `g` : on purge l'utilisateur mis en cache."""

    def open(self, *args, **kwargs):
        g.pop('_login_user', None)
        return super().open(*args, **kwargs)


@pytest.fixture
def app():
    flask_app.test_client_class = ClientIsole
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with flask_app.app_context():
        limiter.reset()
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def users(app):
    crees = {}
    for cle, role in (('admin', 'admin'), ('coop', 'cooperateur'), ('coop2', 'cooperateur'), ('client', 'client')):
        user = Utilisateur(nom=cle, email=f'{cle}@example.com', role=role, email_verifie=True)
        user.set_password(PASSWORD)
        db.session.add(user)
        crees[cle] = user
    db.session.commit()
    return {cle: user.id for cle, user in crees.items()}


@pytest.fixture
def login(app, users):
    """Renvoie un client HTTP authentifié sous l'identité demandée."""
    def _login(cle):
        client = app.test_client()
        r = client.post('/login', data={'email': f'{cle}@example.com', 'password': PASSWORD})
        assert r.status_code == 302
        return client
    return _login


@pytest.fixture
def boite(monkeypatch):
    """Capture les emails au lieu de contacter un serveur SMTP."""
    messages = []
    monkeypatch.setattr(mailer, '_transmettre', lambda message, cfg: messages.append(message))
    return messages


@pytest.fixture
def formulaire():
    return {
        'titre': 'Villa', 'description': 'Belle villa', 'type_bien': 'maison', 'statut': 'vente',
        'prix': '123456789', 'superficie': '400', 'pays': 'Togo', 'ville': 'Lomé',
        'regime_foncier': 'titre_foncier', 'numero_titre': '', 'latitude': '6.13', 'longitude': '1.21',
    }


@pytest.fixture
def bien(users):
    b = Bien(titre='Terrain', description='d', type_bien='terrain', statut='vente', prix=1e6,
             superficie=100, pays='Sénégal', ville='Dakar', latitude=14.7, longitude=-17.4,
             valide=True, titre_certifie=True, score_securite=95, user_id=users['coop'])
    db.session.add(b)
    db.session.commit()
    return b.id
