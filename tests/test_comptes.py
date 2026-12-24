import re
from datetime import timedelta

import pytest
from itsdangerous import TimestampSigner

from models import DemandeVisite, Utilisateur, db, utcnow

NOUVEAU = 'nouveau-secret'


def lien(message):
    """Extrait le chemin du lien et vérifie qu'il pointe vers PUBLIC_URL."""
    url = re.search(r'https?://\S+', message.get_content()).group()
    assert url.startswith('https://foncier.test/')
    return url.removeprefix('https://foncier.test')


def inscrire(app, email='neuf@example.com'):
    client = app.test_client()
    client.post('/register', data={'nom': 'N', 'email': email, 'password': 'motdepasse'})
    return client


def connecter(client, email='neuf@example.com', password='motdepasse', **kwargs):
    return client.post('/login', data={'email': email, 'password': password}, **kwargs)


def demander_reset(app, email='client@example.com', **kwargs):
    return app.test_client().post('/mot_de_passe_oublie', data={'email': email}, **kwargs)


def poster_reset(app, chemin, password=NOUVEAU):
    return app.test_client().post(chemin, data={'password': password, 'confirm_password': password})


@pytest.fixture
def futur(monkeypatch):
    """Avance l'horloge des jetons."""
    def _avancer(secondes):
        reel = TimestampSigner.get_timestamp
        monkeypatch.setattr(TimestampSigner, 'get_timestamp', lambda self: reel(self) + secondes)
    return _avancer


# --- Vérification -------------------------------------------------------------

def test_visites_masquees_avant_verification(app, boite, bien):
    db.session.add(DemandeVisite(bien_id=bien, nom='A', email='neuf@example.com', telephone='1',
                                 message='SECRET-VISITE', date_visite=utcnow() + timedelta(days=1)))
    db.session.commit()
    client = inscrire(app)
    connecter(client)
    page = client.get('/client/dashboard').get_data(as_text=True)
    assert 'SECRET-VISITE' not in page and 'Renvoyer le lien' in page

    client.get(lien(boite[0]))
    page = client.get('/client/dashboard').get_data(as_text=True)
    assert 'SECRET-VISITE' in page and 'Renvoyer le lien' not in page


def test_lien_de_verification_exige_le_bon_compte(app, boite, login):
    inscrire(app)
    chemin = lien(boite[0])
    assert '/login' in app.test_client().get(chemin).headers['Location']
    login('client').get(chemin)
    assert not Utilisateur.query.filter_by(email='neuf@example.com').one().email_verifie


def test_lien_de_verification_expire(app, boite, futur):
    client = inscrire(app)
    connecter(client)
    futur(24 * 3600 + 5)
    client.get(lien(boite[0]))
    assert not Utilisateur.query.one().email_verifie


# --- Réinitialisation -----------------------------------------------------------

def test_reinitialisation_complete(app, boite, users, login):
    ancienne_session = login('client')
    demander_reset(app, headers={'Host': 'evil.example'})  # lien() vérifie que Host est ignoré
    chemin = lien(boite[0])
    assert poster_reset(app, chemin).headers['Location'] == '/login'

    assert ancienne_session.get('/client/dashboard').headers['Location'].startswith('/login')
    assert connecter(app.test_client(), 'client@example.com').status_code == 200
    assert connecter(app.test_client(), 'client@example.com', NOUVEAU).status_code == 302
    # Usage unique
    assert poster_reset(app, chemin, 'encore-un-autre').headers['Location'] == '/mot_de_passe_oublie'
    assert 'modifié' in boite[1]['Subject']


def test_reinitialisation_expiree_ou_falsifiee(app, boite, users, futur):
    demander_reset(app)
    chemin = lien(boite[0])
    assert poster_reset(app, chemin[:-2] + 'xx').headers['Location'] == '/mot_de_passe_oublie'
    futur(3605)
    assert poster_reset(app, chemin).headers['Location'] == '/mot_de_passe_oublie'


def test_jeton_de_verification_inutilisable_pour_reinitialiser(app, boite):
    inscrire(app)
    jeton = lien(boite[0]).rsplit('/', 1)[1]
    r = poster_reset(app, f'/reinitialiser_mot_de_passe/{jeton}')
    assert r.headers['Location'] == '/mot_de_passe_oublie'


def test_email_inconnu_non_revele(app, boite, users):
    connu, inconnu = demander_reset(app), demander_reset(app, 'inconnu@example.com')
    assert (connu.status_code, connu.data) == (inconnu.status_code, inconnu.data)
    assert [m['To'] for m in boite] == ['client@example.com']


# --- Limitation -------------------------------------------------------------------

def test_force_brute_bloquee(app, users):
    client = app.test_client()
    assert [connecter(client, 'client@example.com', 'faux').status_code for _ in range(6)] == [200] * 5 + [429]
    # Même le bon mot de passe est refusé, mais ni les autres comptes ni les autres IP ne sont touchés
    assert connecter(client, 'client@example.com').status_code == 429
    assert connecter(app.test_client(), 'coop@example.com').status_code == 302
    assert connecter(app.test_client(), 'client@example.com',
                     environ_base={'REMOTE_ADDR': '10.0.0.9'}).status_code == 302


def test_connexions_reussies_non_decomptees(app, users):
    assert all(connecter(app.test_client(), 'client@example.com').status_code == 302 for _ in range(8))


def test_x_forwarded_for_ignore_sans_proxy(app, users):
    codes = [connecter(app.test_client(), 'client@example.com', 'faux',
                       headers={'X-Forwarded-For': f'1.2.3.{i}'}).status_code for i in range(6)]
    assert codes[-1] == 429


def test_demandes_de_reinitialisation_limitees(app, boite, users):
    assert [demander_reset(app).status_code for _ in range(4)] == [302, 302, 302, 429]
    assert len(boite) == 3
