import io
import os
from datetime import timedelta

import pytest
from PIL import Image

from models import AccesDossier, Bien, DemandeVisite, Document, Evenement, Utilisateur, db, utcnow

PDF = b'%PDF-1.4\ncontenu'


def fichier(contenu=PDF, nom='titre.pdf'):
    return io.BytesIO(contenu), nom


def deposer(client, bien, type_document='titre', **kwargs):
    return client.post(f'/biens/{bien}/documents', follow_redirects=True,
                       data={'type': type_document, 'document': fichier(**kwargs)})


def actions(bien):
    return [e.action for e in Evenement.query.filter_by(bien_id=bien).order_by(Evenement.id)]


def sur_disque(app):
    return os.listdir(app.config['DOCUMENTS_FOLDER'])


@pytest.fixture(autouse=True)
def dossier_vide(app):
    yield
    for nom in sur_disque(app):
        os.remove(os.path.join(app.config['DOCUMENTS_FOLDER'], nom))


@pytest.fixture
def piece(login, bien):
    deposer(login('coop'), bien)
    return Document.query.one().id


# --- Visites -----------------------------------------------------------------------

def demander_visite(app, bien, **extra):
    date = (utcnow() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
    app.test_client().post(f'/demande_visite/{bien}', data={
        'nom': 'Awa', 'email': 'awa@example.com', 'telephone': '770001122', 'date_visite': date,
        'message': 'texte libre'} | extra)
    return DemandeVisite.query.one().id


def test_visite_notifiee_dans_les_deux_sens(app, login, bien, boite):
    demande = demander_visite(app, bien)
    recu, = boite
    assert recu['To'] == 'coop@example.com' and '770001122' in recu.get_content()

    coop, url = login('coop'), f'/api/demande_visite/{demande}/statut'
    coop.post(url, json={'statut': 'confirmee'})
    coop.post(url, json={'statut': 'confirmee'})  # sans changement : pas de second email
    assert [m['To'] for m in boite[1:]] == ['awa@example.com']
    assert 'confirmée' in boite[1]['Subject'] and 'texte libre' not in boite[1].get_content()

    coop.post(url, json={'statut': 'annulee'})
    assert 'annulée' in boite[2]['Subject']


def test_adresse_non_confirmee_non_notifiee(app, users, bien, boite):
    db.session.get(Utilisateur, users['coop']).email_verifie = False
    db.session.commit()
    demander_visite(app, bien)
    assert boite == []


def test_titre_multiligne_ne_casse_pas_l_en_tete(app, login, bien, boite):
    db.session.get(Bien, bien).titre = 'Terrain\nBcc: x@example.com'
    db.session.commit()
    demander_visite(app, bien)
    assert boite[0]['Bcc'] is None


# --- Pièces ---------------------------------------------------------------------------

def test_piece_privee(app, login, bien, piece):
    url = f'/documents/{piece}'
    assert '/login' in app.test_client().get(url).headers['Location']
    assert login('client').get(url).status_code == 404
    assert login('coop2').get(url).status_code == 404
    for role in ('coop', 'admin'):
        r = login(role).get(url)
        assert r.data == PDF and r.mimetype == 'application/pdf'
        assert 'no-store' in r.headers['Cache-Control'] and r.headers['X-Content-Type-Options'] == 'nosniff'
    # Le nom du fichier peut révéler l'identité du titulaire
    assert 'titre.pdf' not in app.test_client().get(f'/voir_bien/{bien}').get_data(as_text=True)
    stocke = db.session.get(Document, piece).fichier
    assert app.test_client().get(f'/uploads/{stocke}').status_code == 404


@pytest.mark.parametrize('contenu, nom', [
    (b'<script>', 'titre.pdf'), (b'pas une image', 'plan.png'), (PDF, 'titre.html'), (PDF, 'plan.jpg'),
])
def test_piece_falsifiee_rejetee(app, login, bien, contenu, nom):
    deposer(login('coop'), bien, contenu=contenu, nom=nom)
    assert Document.query.count() == 0 and sur_disque(app) == []


def test_nom_de_fichier_assaini(login, bien):
    image = io.BytesIO()
    Image.new('RGB', (5, 5)).save(image, 'PNG')
    deposer(login('coop'), bien, contenu=image.getvalue(), nom='../../x/' + 'é' * 300 + '.PNG')
    document = Document.query.one()
    assert '/' not in document.nom and len(document.nom) <= 150 and document.fichier.endswith('.png')


def test_depot_reserve_au_proprietaire(login, bien):
    assert deposer(login('coop2'), bien).status_code == 404
    deposer(login('client'), bien)
    deposer(login('admin'), bien)
    assert Document.query.count() == 0


def test_piece_d_une_annonce_en_ligne_non_supprimable(app, login, bien, piece):
    coop = login('coop')
    coop.post(f'/documents/{piece}/supprimer')
    assert Document.query.count() == 1

    b = db.session.get(Bien, bien)
    b.valide = False
    db.session.commit()
    assert login('coop2').post(f'/documents/{piece}/supprimer').status_code == 404
    coop.post(f'/documents/{piece}/supprimer')
    assert Document.query.count() == 0 and sur_disque(app) == []
    assert db.session.get(Bien, bien).score_securite == 0  # la vérification reposait sur la pièce


def test_pieces_au_depot(app, login, formulaire):
    coop = login('coop')
    coop.post('/ajouter_bien', data=formulaire | {'document_titre': fichier(), 'document_bornage': fichier(b'x')})
    assert Bien.query.count() == 0 and sur_disque(app) == []  # tout ou rien
    coop.post('/ajouter_bien', data=formulaire | {'document_titre': fichier()})
    assert [d.type for d in Bien.query.one().documents] == ['titre']
    assert actions(Bien.query.one().id) == ['depot', 'document_ajoute']


# --- Accès au dossier ---------------------------------------------------------------------

def test_cycle_acces(login, bien, piece, boite):
    client, coop, url = login('client'), login('coop'), f'/documents/{piece}'
    client.post(f'/biens/{bien}/acces')
    client.post(f'/biens/{bien}/acces')  # doublon ignoré
    acces = AccesDossier.query.one().id
    assert [m['To'] for m in boite] == ['coop@example.com']
    assert client.get(url).status_code == 404

    decision = f'/acces/{acces}'
    assert login('coop2').post(decision, data={'decision': 'accorde'}).status_code == 404
    client.post(decision, data={'decision': 'accorde'})
    assert client.get(url).status_code == 404

    coop.post(decision, data={'decision': 'accorde'})
    assert boite[-1]['To'] == 'client@example.com'
    assert client.get(url).status_code == 200
    assert actions(bien)[-3:] == ['acces_demande', 'acces_accorde', 'document_consulte']

    coop.post(decision, data={'decision': 'refuse'})
    assert client.get(url).status_code == 404


def test_acces_suspendu_hors_ligne(login, users, bien, piece):
    db.session.add(AccesDossier(bien_id=bien, user_id=users['client'], statut='accorde'))
    db.session.commit()
    client = login('client')
    assert client.get(f'/documents/{piece}').status_code == 200
    db.session.get(Bien, bien).valide = False
    db.session.commit()
    assert client.get(f'/documents/{piece}').status_code == 404


def test_acces_exige_un_email_confirme(login, users, bien, piece):
    db.session.get(Utilisateur, users['client']).email_verifie = False
    db.session.commit()
    login('client').post(f'/biens/{bien}/acces')
    assert AccesDossier.query.count() == 0


# --- Historique et refus ---------------------------------------------------------------------

def test_refus_motive_puis_renvoi(login, bien, boite):
    admin, coop = login('admin'), login('coop')
    admin.post(f'/biens/{bien}/refuser', data={'motif': '  '})
    assert db.session.get(Bien, bien).valide

    coop.post(f'/biens/{bien}/refuser', data={'motif': 'x'})
    assert db.session.get(Bien, bien).valide

    admin.post(f'/biens/{bien}/refuser', data={'motif': 'PV de bornage manquant'})
    assert db.session.get(Bien, bien).etat == 'refuse'
    assert 'PV de bornage manquant' in boite[-1].get_content()
    assert 'PV de bornage manquant' in coop.get(f'/modifier_bien/{bien}').get_data(as_text=True)
    assert 'Aucune annonce' in coop.get('/cooperateur/dashboard?validation=en_attente').get_data(as_text=True)

    coop.post(f'/biens/{bien}/renvoyer')
    assert db.session.get(Bien, bien).etat == 'en_attente'
    admin.post(f'/valider_bien/{bien}')
    assert db.session.get(Bien, bien).etat == 'en_ligne' and 'en ligne' in boite[-1]['Subject']
    assert actions(bien) == ['refus', 'renvoi', 'validation']


def test_modification_apres_refus(login, bien, formulaire):
    login('admin').post(f'/biens/{bien}/refuser', data={'motif': 'x'})
    login('coop').post(f'/modifier_bien/{bien}', data=formulaire)
    assert db.session.get(Bien, bien).etat == 'en_attente'


def test_historique_detaille_et_reserve(app, login, users, bien, formulaire):
    login('admin').post(f'/auditer_bien/{bien}', data={'audit_notaire': 'Me Diop', 'score_securite': '90'})
    audit = Evenement.query.one()
    assert 'Notaire : vide → Me Diop' in audit.details and 'Indice : 95 → 90' in audit.details
    assert audit.auteur_id == users['admin']

    login('coop').post(f'/modifier_bien/{bien}', data=formulaire)
    assert 'Prix : 1000000 → 123456789' in Evenement.query.filter_by(action='modification').one().details

    db.session.get(Bien, bien).valide = True
    db.session.commit()
    for role, visible in (('coop', True), ('admin', True), ('client', False), ('coop2', False)):
        page = login(role).get(f'/voir_bien/{bien}').get_data(as_text=True)
        assert ('Historique du dossier' in page) is visible
    assert login('coop').get('/admin/journal').status_code == 302


def test_la_trace_survit_aux_suppressions(app, login, users, bien, piece):
    r = login('admin').delete(f"/api/supprimer_utilisateur/{users['coop']}")
    assert r.json['success']
    assert Bien.query.count() == Document.query.count() == 0 and sur_disque(app) == []
    assert actions(bien) == ['document_ajoute', 'suppression']
    assert 'Annonce supprimée' in login('admin').get(f'/admin/journal?bien={bien}').get_data(as_text=True)
