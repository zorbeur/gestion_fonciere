import io
import json
import re

import pytest

import geometrie
from models import Bien, Evenement, db, normaliser_numero
from parcelles import alertes_de, compter_alertes


def carre(x=1.21, y=6.13, cote=0.001):
    return {'type': 'Polygon', 'coordinates': [[[x, y], [x + cote, y], [x + cote, y + cote], [x, y + cote], [x, y]]]}


def kml(*polygones):
    corps = ''.join(
        '<Placemark><Polygon><outerBoundaryIs><LinearRing><coordinates>'
        + ' '.join(f'{x},{y},0' for x, y in p['coordinates'][0])
        + '</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>' for p in polygones)
    return f'<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>{corps}</Document></kml>'


@pytest.fixture
def creer(users):
    def _creer(proprietaire='coop', **valeurs):
        contour = valeurs.pop('contour', None)
        valeurs = {'titre': 'Parcelle', 'description': 'd', 'type_bien': 'terrain', 'statut': 'vente', 'prix': 1e6,
                   'superficie': geometrie.surface(contour) if contour else 100, 'pays': 'Togo', 'ville': 'Lomé',
                   'latitude': 0, 'longitude': 0} | valeurs
        if contour:
            valeurs['latitude'], valeurs['longitude'] = geometrie.centre(contour)
        bien = Bien(user_id=users[proprietaire], contour=contour, **valeurs)
        db.session.add(bien)
        db.session.commit()
        return bien
    return _creer


def types(bien):
    return [a.type for a in alertes_de(bien) if not a.examinee]


# --- Géométrie -------------------------------------------------------------------------

def test_surface_de_reference():
    # 0,001° à l'équateur : 111,3195 m d'est en ouest, 110,5743 m du sud au nord (WGS84)
    assert geometrie.surface(carre(0, 0)) == pytest.approx(111.3195 * 110.5743, rel=1e-4)


@pytest.mark.parametrize('source', [
    json.dumps(carre()),
    '\ufeff' + json.dumps({'type': 'Feature', 'geometry': carre()}),
    json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [1, 6]}},
        {'type': 'Feature', 'geometry': {'type': 'MultiPolygon', 'coordinates': [carre()['coordinates']]}}]}),
    json.dumps({'type': 'Polygon', 'coordinates': [carre()['coordinates'][0][::-1]]}),  # sens inverse
    kml(carre()),
])
def test_lecture_des_formats(source):
    contour = geometrie.lire(source)
    assert geometrie.surface(contour) == pytest.approx(geometrie.surface(carre()))
    assert geometrie.lire(json.dumps(contour)) == contour  # normalisation stable


@pytest.mark.parametrize('source, message', [
    ('n\'importe quoi', 'illisible'),
    ('[' * 200_000, 'illisible'),
    ('{"type": "Polygon"}', 'vide'),
    ('{"type": "Polygon", "coordinates": [[[1, 6], ["a", 6], [1, 7]]]}', 'illisibles'),
    ('{"type": "Polygon", "coordinates": [[[1, 6], [NaN, 6], [1, 7]]]}', 'hors limites'),
    ('{"type": "Polygon", "coordinates": [[[307000, 677000], [307100, 677000], [307100, 677100]]]}', 'UTM'),
    ('{"type": "Polygon", "coordinates": [[[1, 6], [1.001, 6.001], [1.001, 6], [1, 6.001]]]}', 'se croise'),
    ('{"type": "Polygon", "coordinates": [[[1, 6], [2, 6], [2, 7]]]}', 'trop étendu'),
    ('{"type": "Point", "coordinates": [1, 6]}', 'Aucune parcelle'),
    (kml(carre(), carre(1.3)), '2 parcelles'),
    ('<!DOCTYPE k [<!ENTITY a SYSTEM "file:///etc/passwd">]><kml>&a;</kml>', 'illisible'),
    ('PK\x03\x04', 'KMZ'),
])
def test_contours_refuses(source, message):
    with pytest.raises(geometrie.ContourInvalide, match=message):
        geometrie.lire(source)


def test_api_contour(login):
    coop = login('coop')
    r = coop.post('/api/contour', data={'fichier': (io.BytesIO(kml(carre()).encode()), 'p.kml')})
    assert r.json['surface'] == round(geometrie.surface(carre())) and r.json['contour']['type'] == 'Polygon'
    r = coop.post('/api/contour', data={'contour': 'x'})
    assert r.status_code == 400 and 'illisible' in r.json['message']
    assert login('client').post('/api/contour', data={'contour': 'x'}).status_code == 403


# --- Formulaire ---------------------------------------------------------------------------

def test_contour_enregistre_et_position_deduite(login, formulaire):
    coop = login('coop')
    coop.post('/ajouter_bien', data=formulaire | {'contour': json.dumps(carre()), 'latitude': '50'})
    bien = Bien.query.one()
    assert (bien.latitude, bien.longitude) == (6.1305, 1.2105)

    # Le formulaire de modification renvoie le contour à l'identique
    page = coop.get(f'/modifier_bien/{bien.id}').get_data(as_text=True)
    champ = re.search(r'name="contour" value="([^"]*)"', page).group(1).replace('&#34;', '"')
    assert json.loads(champ) == bien.contour
    coop.post(f'/modifier_bien/{bien.id}', data=formulaire | {'contour': champ})
    details = Evenement.query.filter_by(action='modification').one().details or ''
    assert 'Contour' not in details

    coop.post(f'/modifier_bien/{bien.id}', data=formulaire | {'contour': ''})
    db.session.expire_all()
    assert Bien.query.one().contour is None
    assert '→ vide' in Evenement.query.order_by(Evenement.id.desc()).first().details


def test_contour_invalide_bloque_le_depot(login, formulaire):
    r = login('coop').post('/ajouter_bien', data=formulaire | {'contour': '{"type": "Polygon"}'})
    assert Bien.query.count() == 0 and 'Belle villa' in r.get_data(as_text=True)


# --- Détection --------------------------------------------------------------------------------

@pytest.mark.parametrize('numero', [
    'TF n° 1024/DK', 'tf-n°1024-dk', 'TF Nº 1024 DK', 'TF no. 1024 DK', 'TF1024DK', '1024 DK',
    'Titre foncier numéro 1024/DK', 'ＴＦ１０２４ＤＫ'])
def test_numeros_equivalents(numero):
    assert normaliser_numero(numero) == '1024dk'


@pytest.mark.parametrize('a, b', [('TF 1024', 'TF 1025'), ('TF 1024/DK', 'TF 1024/TH'), ('BAIL 7', 'TF 7')])
def test_numeros_distincts(a, b):
    assert normaliser_numero(a) != normaliser_numero(b)


@pytest.mark.parametrize('numero', [None, '', 'en cours', 'néant', '-', 'TF'])
def test_numeros_non_comparables(numero):
    assert normaliser_numero(numero) is None


def test_titre_en_double(creer):
    a = creer(numero_titre='TF 1024/LM')
    b = creer('coop2', numero_titre='tf-1024-lm', latitude=3)
    creer(numero_titre='TF 1024 LM', pays='Bénin', latitude=6)
    assert types(a) == types(b) == ['titre']
    assert alertes_de(a)[0].autre == b


def test_chevauchement(creer):
    a = creer(contour=carre())
    b = creer('coop2', contour=carre(1.2105))
    alerte, = alertes_de(a)
    assert alerte.type == 'chevauchement' and alerte.autre == b and '50 %' in alerte.message
    assert geometrie.surface({'coordinates': [list(alerte.zone['coordinates'][0])]}) == pytest.approx(
        geometrie.surface(carre()) / 2, rel=1e-3)


def test_parcelles_mitoyennes_toleres(creer):
    a = creer(contour=carre())
    creer('coop2', contour=carre(1.211))  # limite commune
    creer('coop2', contour=carre(1.20901))  # 1 % de recouvrement
    assert types(a) == []


def test_position_dans_un_contour(creer):
    a = creer(contour=carre())
    b = creer('coop2', latitude=6.1305, longitude=1.2105)
    assert types(a) == types(b) == ['position']


def test_ecart_de_superficie(creer):
    assert types(creer(contour=carre(), superficie=5000)) == ['surface']
    assert types(creer(contour=carre(2), superficie=150, type_bien='appartement')) == []


def test_comptage_global_identique_au_detail(creer):
    creer(contour=carre(), numero_titre='TF 77')
    creer('coop2', contour=carre(1.2105), numero_titre='tf77')
    creer(latitude=6.1305, longitude=1.2102)
    creer(contour=carre(3), superficie=10)
    creer(latitude=40)
    biens = Bien.query.all()
    assert compter_alertes(biens) == {b.id: len(alertes_de(b)) for b in biens}
    assert compter_alertes([]) == {}


# --- Examen ----------------------------------------------------------------------------------------

def test_examen_obligatoire_avant_validation(login, creer):
    a = creer(contour=carre())
    b = creer('coop2', titre='Dossier voisin', contour=carre(1.2105)).id
    a = a.id
    admin, coop = login('admin'), login('coop')
    recharger = lambda i: (db.session.expire_all(), db.session.get(Bien, i))[1]  # noqa: E731

    assert f'/voir_bien/{a}#alertes' in admin.post(f'/valider_bien/{a}').headers['Location']
    assert not recharger(a).valide
    assert admin.post(f'/api/certifier_bien/{a}').status_code == 409

    url, cle = f'/biens/{a}/alertes', f'chevauchement:{b}'
    coop.post(url, data={'motif': 'x', 'alerte': cle})
    admin.post(url, data={'motif': '', 'alerte': cle})
    admin.post(url, data={'motif': 'x'})  # aucune alerte vue : aucune levée
    assert len(types(recharger(a))) == 1

    admin.post(url, data={'motif': 'Deux lots du même géomètre', 'alerte': cle})
    assert types(recharger(a)) == types(recharger(b)) == []
    admin.post(f'/valider_bien/{a}')
    assert recharger(a).valide

    # Le propriétaire ne doit rien apprendre du dossier d'autrui
    page = coop.get(f'/voir_bien/{a}').get_data(as_text=True)
    assert 'Alertes' not in page and 'Dossier voisin' not in page
    assert 'Deux lots du même géomètre' in admin.get('/admin/journal').get_data(as_text=True)


def test_modification_annule_l_examen(login, creer, formulaire):
    a = creer(numero_titre='TF 88')
    b = creer('coop2', numero_titre='TF 88', latitude=3)
    login('admin').post(f'/biens/{a.id}/alertes', data={'motif': 'ok', 'alerte': f'titre:{b.id}'})
    assert types(a) == []
    login('coop').post(f'/modifier_bien/{a.id}', data=formulaire | {'numero_titre': 'TF-88'})
    db.session.expire_all()
    assert types(a) == ['titre']


def test_tableau_admin(login, creer):
    creer(titre='Isolé', latitude=40)
    creer(titre='Double A', numero_titre='TF 99')
    creer(titre='Double B', numero_titre='TF 99', latitude=3)
    page = login('admin').get('/admin/dashboard?alertes=1').get_data(as_text=True)
    assert 'Double A' in page and 'Double B' in page and 'Isolé' not in page
