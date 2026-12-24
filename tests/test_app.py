import io
import os
from datetime import timedelta

import pytest
from PIL import Image

from models import Bien, DemandeVisite, Favori, Media, Utilisateur, db, utcnow


def png(couleur='red'):
    buffer = io.BytesIO()
    Image.new('RGB', (2000, 1000), couleur).save(buffer, 'PNG')
    buffer.seek(0)
    return buffer


def get_bien(bien_id):
    db.session.expire_all()
    return db.session.get(Bien, bien_id)


# --- Authentification et sécurité ------------------------------------------

def test_inscription_admin_refusee(app, boite):
    donnees = {'nom': 'X', 'email': 'x@example.com', 'password': 'motdepasse', 'role': 'admin'}
    app.test_client().post('/register', data=donnees)
    assert Utilisateur.query.count() == 0
    app.test_client().post('/register', data=donnees | {'role': 'cooperateur'})
    assert Utilisateur.query.one().role == 'cooperateur'


@pytest.mark.parametrize('cible, attendu', [
    ('/client/dashboard', '/client/dashboard'),
    ('https://evil.example', '/'),
    ('//evil.example', '/'),
    ('/\\evil.example', '/'),
])
def test_redirection_apres_connexion(app, users, cible, attendu):
    r = app.test_client().post('/login', query_string={'next': cible},
                               data={'email': 'client@example.com', 'password': 'motdepasse'})
    assert r.headers['Location'] == attendu


def test_csrf_exige(app, login, bien):
    client = login('client')
    app.config['WTF_CSRF_ENABLED'] = True
    r = client.post(f'/api/favori/{bien}')
    assert r.status_code == 400 and r.json['success'] is False


def test_create_admin_web_ferme_en_production(app):
    assert app.test_client().get('/create_admin').status_code == 404


def test_suppressions_refusees_en_get(login, bien):
    assert login('coop').get(f'/supprimer_bien/{bien}').status_code == 405
    assert get_bien(bien)


def test_admin_ne_modifie_pas_son_role(login, users):
    r = login('admin').post('/api/changer_role', json={'user_id': users['admin'], 'role': 'client'})
    assert r.status_code == 400


@pytest.mark.parametrize('chemin', ['/admin/dashboard', '/ajouter_bien', '/cooperateur/dashboard'])
def test_pages_reservees(login, chemin):
    assert login('client').get(chemin).headers['Location'] == '/login'


# --- Cycle de vie d'un bien --------------------------------------------------

def test_depot_audit_validation_modification(login, formulaire):
    coop, admin = login('coop'), login('admin')
    r = coop.post('/ajouter_bien', data=formulaire | {'media': (png(), 'photo.png')})
    assert r.headers['Location'] == '/cooperateur/dashboard'

    bien = Bien.query.one()
    bien_id = bien.id
    assert (bien.pays, bien.ville, bien.prix) == ('Togo', 'Lomé', 123456789)
    # Aucune garantie n'est affichée tant que l'audit n'a pas eu lieu
    assert not bien.valide and not bien.passeport_complet and bien.score_securite == 0
    page = admin.get(f'/voir_bien/{bien_id}').get_data(as_text=True)
    assert page.count('Vérification non réalisée') == 4

    media = bien.medias[0]
    image = coop.get(f'/uploads/{media.url}')
    assert Image.open(io.BytesIO(image.data)).size == (1600, 800)

    admin.post(f'/auditer_bien/{bien_id}', data={
        'audit_notaire': 'Me A', 'audit_geometre': 'Cabinet B', 'verification_bornage': 'on',
        'certificat_non_litige': 'on', 'score_securite': '96'})
    admin.post(f'/valider_bien/{bien_id}')
    bien = get_bien(bien_id)
    assert bien.valide and bien.passeport_complet and bien.score_securite == 96

    coop.post(f'/modifier_bien/{bien_id}', data=formulaire | {'titre': 'Villa 2'})
    bien = get_bien(bien_id)
    assert bien.titre == 'Villa 2'
    assert not bien.valide and not bien.passeport_complet and bien.score_securite == 0


@pytest.mark.parametrize('champ, valeur', [
    ('prix', 'nan'), ('prix', '-5'), ('latitude', '91'), ('statut', 'x'), ('pays', 'Atlantide'),
    ('titre', ''), ('titre', 'a' * 101),
])
def test_formulaire_invalide(login, formulaire, champ, valeur):
    r = login('coop').post('/ajouter_bien', data=formulaire | {champ: valeur})
    assert r.status_code == 200 and Bien.query.count() == 0
    assert 'Belle villa' in r.get_data(as_text=True)  # la saisie est conservée


def test_fausse_image_rejetee(app, login, formulaire):
    avant = set(os.listdir(app.config['UPLOAD_FOLDER']))
    r = login('coop').post('/ajouter_bien', data=formulaire | {
        'media': [(png(), 'ok.png'), (io.BytesIO(b'<script>'), 'faux.png')]})
    assert 'Image illisible' in r.get_data(as_text=True)
    assert Bien.query.count() == Media.query.count() == 0
    assert set(os.listdir(app.config['UPLOAD_FOLDER'])) == avant  # pas de fichier orphelin


def test_isolation_entre_cooperateurs(login, bien, formulaire):
    intrus = login('coop2')
    intrus.post(f'/modifier_bien/{bien}', data=formulaire)
    intrus.post(f'/supprimer_bien/{bien}')
    assert get_bien(bien).titre == 'Terrain'


def test_suppression_utilisateur_en_cascade(app, login, users, formulaire):
    login('coop').post('/ajouter_bien', data=formulaire | {'media': (png(), 'a.png')})
    chemin = os.path.join(app.config['UPLOAD_FOLDER'], Media.query.one().url)
    assert os.path.exists(chemin)
    r = login('admin').delete(f"/api/supprimer_utilisateur/{users['coop']}")
    assert r.json['success']
    assert Bien.query.count() == Media.query.count() == 0
    assert not os.path.exists(chemin)


# --- Catalogue, favoris, visites --------------------------------------------

def test_filtre_regime(app, bien):
    c = app.test_client()
    assert 'Aucune propriété' not in c.get('/?regime=titre_foncier').get_data(as_text=True)
    assert 'Aucune propriété' in c.get('/?regime=acd').get_data(as_text=True)


def test_titre_malveillant_neutralise(app, bien):
    b = get_bien(bien)
    b.titre = '\\u003cimg src=x onerror=alert(1)\\u003e'
    db.session.commit()
    page = app.test_client().get(f'/voir_bien/{bien}').get_data(as_text=True)
    assert 'escapeHtml("\\\\u003cimg' in page


def test_favori_bascule(login, bien):
    c = login('client')
    assert c.post(f'/api/favori/{bien}').json['is_favori'] is True
    assert c.post(f'/api/favori/{bien}').json['is_favori'] is False
    assert Favori.query.count() == 0


def test_visite(app, login, bien):
    donnees = {'nom': 'A', 'email': 'client@example.com', 'telephone': '77'}
    visiteur = app.test_client()
    passe = (utcnow() - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
    futur = (utcnow() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
    visiteur.post(f'/demande_visite/{bien}', data=donnees | {'date_visite': passe})
    assert DemandeVisite.query.count() == 0
    visiteur.post(f'/demande_visite/{bien}', data=donnees | {'date_visite': futur})
    demande = DemandeVisite.query.one().id

    url = f'/api/demande_visite/{demande}/statut'
    assert login('coop2').post(url, json={'statut': 'confirmee'}).status_code == 403
    assert login('coop').post(url, json={'statut': 'confirmee'}).json['success']
    assert 'Visite Confirmée' in login('client').get('/client/dashboard').get_data(as_text=True)


# --- Exploitation -------------------------------------------------------------

def test_healthz(app):
    assert app.test_client().get('/healthz').json == {'status': 'ok'}


def test_cli_idempotent(app):
    runner = app.test_cli_runner()
    args = ['create-admin', '--email', 'Root@example.com', '--password', 'motdepasse']
    assert 'créé' in runner.invoke(args=args).output
    assert 'déjà présent' in runner.invoke(args=args).output
    assert 'Démo chargée' in runner.invoke(args=['seed-demo']).output
    assert 'déjà présentes' in runner.invoke(args=['seed-demo']).output
    assert Bien.query.count() == 12
