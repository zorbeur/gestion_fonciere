import json
import re
from pathlib import Path

import pytest
from shapely.geometry import Point, shape

import zone
from cli import DEMO_BIENS
from models import PAYS, Bien, db

RACINE = Path(__file__).parent.parent
LOME, DAKAR, ACCRA, DOUALA = (6.13, 1.21), (14.70, -17.45), (5.56, -0.20), (4.05, 9.70)
OUAGADOUGOU, BAMAKO, CONAKRY, LAGOS = (12.37, -1.52), (12.64, -8.00), (9.54, -13.68), (6.52, 3.38)


def test_chaque_pays_a_ses_frontieres():
    assert set(zone.description()['pays']) == set(PAYS)


@pytest.mark.parametrize('pays, position, attendu', [
    ('Togo', LOME, True), ('Sénégal', DAKAR, True), ('Togo', DAKAR, False),
    ('Togo', ACCRA, False), ('Cameroun', DOUALA, False), ('Ghana', ACCRA, True),
    ('Burkina Faso', OUAGADOUGOU, True), ('Mali', BAMAKO, True), ('Guinée', CONAKRY, True), ('Nigeria', LAGOS, False),
])
def test_appartenance(pays, position, attendu):
    assert zone.est_dans(pays, *position) is attendu


@pytest.mark.parametrize('position, attendu', [(LOME, 'Togo'), (DAKAR, 'Sénégal'), (DOUALA, None), (LAGOS, None),
                                                (ACCRA, 'Ghana'), (OUAGADOUGOU, 'Burkina Faso'), (BAMAKO, 'Mali'),
                                                (CONAKRY, 'Guinée')])
def test_pays_de(position, attendu):
    assert zone.pays_de(*position) == attendu


def test_demo_dans_la_zone():
    assert all(zone.est_dans(b[5], b[9], b[10]) for b in DEMO_BIENS)


def test_masque(app):
    r = app.test_client().get('/zone.json')
    masque = shape(r.json)
    assert r.headers['Cache-Control'] == 'public, max-age=86400'
    assert not any(masque.covers(Point(lng, lat)) for lat, lng in (LOME, DAKAR, ACCRA))
    assert masque.covers(Point(DOUALA[1], DOUALA[0])) and masque.covers(Point(2.35, 48.85))


def test_depot_hors_du_pays_refuse(login, formulaire):
    coop = login('coop')
    r = coop.post('/ajouter_bien', data=formulaire | {'pays': 'Sénégal'})  # position à Lomé
    assert Bien.query.count() == 0 and 'pas dans le pays choisi' in r.get_data(as_text=True)
    coop.post('/ajouter_bien', data=formulaire | {'pays': 'Cameroun', 'latitude': '4.05', 'longitude': '9.7'})
    assert Bien.query.count() == 0


def test_depot_au_ghana(app, login, formulaire):
    login('coop').post('/ajouter_bien', data=formulaire | {
        'pays': 'Ghana', 'ville': 'Accra', 'latitude': '5.56', 'longitude': '-0.2',
        'regime_foncier': 'land_title', 'numero_titre': 'Land Title Certificate GA 1234'})
    b = Bien.query.one()
    assert b.statut == 'vente'
    assert (b.pays, b.regime_label, b.numero_normalise) == ('Ghana', 'Land Title Certificate (Ghana)', 'ga1234')
    fiche = login('admin').get(f'/voir_bien/{b.id}').get_data(as_text=True)
    assert "Budget d'acquisition" not in fiche


def test_api_contour_hors_zone(login):
    x, y = DOUALA[1], DOUALA[0]
    contour = {'type': 'Polygon', 'coordinates': [[[x, y], [x + .001, y], [x + .001, y + .001]]]}
    r = login('coop').post('/api/contour', data={'contour': json.dumps(contour)})
    assert r.status_code == 400 and 'hors de la zone' in r.json['message']


def test_ancienne_annonce_conservee(app, bien):
    b = db.session.get(Bien, bien)
    b.pays, b.regime_foncier, b.titre, b.latitude, b.longitude = 'Rwanda', 'upid', 'Villa Kigali', -1.95, 30.09
    db.session.commit()
    client = app.test_client()
    accueil = client.get('/').get_data(as_text=True)
    assert 'Villa Kigali' in accueil and 'allBiensMap = []' in accueil
    fiche = client.get(f'/voir_bien/{bien}').get_data(as_text=True)
    assert 'UPID' in fiche and 'libre: true' in fiche


def test_aucune_ressource_externe():
    """Tout est servi par l'image, hormis les tuiles et les liens WhatsApp."""
    sources = [*RACINE.glob('templates/*.html'), *RACINE.glob('static/js/*.js'), *RACINE.glob('static/css/*.css')]
    externes = {u for f in sources for u in re.findall(r'https?://([^/"\'\s]+)', f.read_text(encoding='utf-8'))}
    assert externes <= {'wa.me', '{s}.tile.openstreetmap.org'}
