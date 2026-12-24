# zone.py - Zone couverte par la plateforme : l'Afrique de l'Ouest continentale
import json
import os
from functools import cache

from shapely import prepare, unary_union
from shapely.geometry import Point, box, mapping, shape

from models import PAYS

_FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'afrique_ouest.geojson')

# Les frontières sont généralisées (1:10 000 000) : tolérance d'environ 5 km pour ne pas
# refuser une parcelle côtière ou proche d'une frontière, comme à Lomé
TOLERANCE = 0.05
MARGE_CARTE = 0.15


@cache
def _frontieres():
    with open(_FICHIER, encoding='utf-8') as f:
        return {p['properties']['nom']: shape(p['geometry']) for p in json.load(f)['features']}


@cache
def _territoire(pays):
    territoire = _frontieres()[pays].buffer(TOLERANCE)
    prepare(territoire)
    return territoire


def est_dans(pays, latitude, longitude):
    """Vrai si la position se trouve dans le pays, à la tolérance près."""
    return pays in PAYS and _territoire(pays).covers(Point(longitude, latitude))


def pays_de(latitude, longitude):
    """Pays ouvert au dépôt où se trouve la position, ou None. L'intérieur strict prime sur la tolérance."""
    point = Point(longitude, latitude)
    return (next((p for p in PAYS if _frontieres()[p].covers(point)), None)
            or next((p for p in PAYS if _territoire(p).covers(point)), None))


def _limites(geometrie):
    ouest, sud, est, nord = geometrie.bounds
    return [[round(sud, 3), round(ouest, 3)], [round(nord, 3), round(est, 3)]]


@cache
def description():
    """Limites (format Leaflet) et masque couvrant tout ce qui est hors de la zone."""
    region = unary_union(list(_frontieres().values())).buffer(MARGE_CARTE).simplify(0.02)
    return {
        'limites': _limites(region),
        'pays': {nom: _limites(_frontieres()[nom]) for nom in PAYS},
        'masque': mapping(box(-180, -85, 180, 85).difference(region)),
    }
