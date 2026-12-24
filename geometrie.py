# geometrie.py - Contours de parcelles : lecture GeoJSON/KML, contrôle, surface, chevauchement
# Un contour est stocké comme géométrie GeoJSON (Polygon WGS84, [longitude, latitude]).
import json
import math

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring
from geographiclib.geodesic import Geodesic
from shapely import is_valid_reason
from shapely.geometry import Point, Polygon, mapping, shape
from shapely.geometry.polygon import orient

MAX_SOMMETS = 500
MAX_ETENDUE = 0.2  # degrés (environ 22 km) : la recherche de voisins de parcelles.py en dépend
DECIMALES = 7  # environ 1 cm


class ContourInvalide(ValueError):
    """Contour refusé, avec un message destiné à l'utilisateur."""


# --- Lecture ------------------------------------------------------------------------

def _polygones_geojson(objet):
    """Extrait les listes d'anneaux de tous les polygones d'un objet GeoJSON."""
    if not isinstance(objet, dict):
        raise ContourInvalide('Fichier GeoJSON invalide.')
    match objet.get('type'):
        case 'FeatureCollection':
            return [p for f in objet.get('features') or [] for p in _polygones_geojson(f)]
        case 'Feature':
            return _polygones_geojson(objet['geometry']) if objet.get('geometry') else []
        case 'GeometryCollection':
            return [p for g in objet.get('geometries') or [] for p in _polygones_geojson(g)]
        case 'Polygon':
            return [objet.get('coordinates')]
        case 'MultiPolygon':
            return list(objet.get('coordinates') or [])
    return []


def _polygones_kml(contenu):
    def descendants(noeud, nom):
        return [n for n in noeud.iter() if isinstance(n.tag, str) and n.tag.rpartition('}')[2] == nom]

    return [[[point.split(',') for point in (c.text or '').split()] for c in descendants(p, 'coordinates')]
            for p in descendants(fromstring(contenu), 'Polygon')]


def lire(contenu):
    """Lit un contour GeoJSON ou KML (str ou bytes) et renvoie sa géométrie normalisée."""
    if isinstance(contenu, str):
        contenu = contenu.encode()
    contenu = contenu.removeprefix(b'\xef\xbb\xbf').strip()
    if contenu.startswith(b'PK'):
        raise ContourInvalide('Les fichiers KMZ ne sont pas pris en charge : exportez la parcelle en KML.')
    try:
        polygones = _polygones_kml(contenu) if contenu.startswith(b'<') else _polygones_geojson(json.loads(contenu))
    except ContourInvalide:
        raise
    except (ParseError, DefusedXmlException, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        raise ContourInvalide('Fichier illisible : un GeoJSON ou un KML est attendu.') from None
    if len(polygones) != 1:
        raise ContourInvalide('Aucune parcelle trouvée dans le fichier.' if not polygones else
                              f'Le fichier contient {len(polygones)} parcelles : une seule est attendue.')
    return _normaliser(polygones[0])


def _normaliser(anneaux):
    """Contrôle les anneaux et renvoie un Polygon GeoJSON canonique (opération idempotente)."""
    if not isinstance(anneaux, (list, tuple)) or not anneaux:
        raise ContourInvalide('Contour vide.')
    if len(anneaux) > 1:
        raise ContourInvalide('Les contours avec enclave ne sont pas pris en charge.')
    try:
        points = [(round(float(p[0]), DECIMALES), round(float(p[1]), DECIMALES)) for p in anneaux[0]]
    except (TypeError, ValueError, IndexError, KeyError, OverflowError):
        raise ContourInvalide('Coordonnées illisibles dans le contour.') from None
    if not all(math.isfinite(x) and math.isfinite(y) and abs(x) <= 180 and abs(y) <= 90 for x, y in points):
        raise ContourInvalide('Coordonnées hors limites : exportez le contour en WGS84 '
                              '(degrés décimaux), pas en projection UTM.')

    points = [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3:
        raise ContourInvalide('Un contour compte au moins trois sommets.')
    if len(points) > MAX_SOMMETS:
        raise ContourInvalide(f'Contour trop détaillé : {MAX_SOMMETS} sommets maximum.')

    polygone = Polygon(points)
    if not polygone.is_valid:
        raise ContourInvalide('Le contour se croise : vérifiez l\'ordre des sommets.'
                              if 'Self-intersection' in is_valid_reason(polygone) else 'Contour incohérent.')
    ouest, sud, est, nord = polygone.bounds
    if est - ouest > MAX_ETENDUE or nord - sud > MAX_ETENDUE:
        raise ContourInvalide('Contour trop étendu pour une parcelle.')
    contour = {'type': 'Polygon', 'coordinates': [[list(p) for p in orient(polygone).exterior.coords]]}
    if surface(contour) < 1:
        raise ContourInvalide('Contour trop petit : moins de 1 m².')
    return contour


# --- Mesures ----------------------------------------------------------------------------

def _surface_anneau(coordonnees):
    calcul = Geodesic.WGS84.Polygon()
    for longitude, latitude in list(coordonnees)[:-1]:
        calcul.AddPoint(latitude, longitude)
    return abs(calcul.Compute()[2])


def surface(contour):
    """Surface en m² sur l'ellipsoïde WGS84."""
    return _surface_anneau(contour['coordinates'][0])


def centre(contour):
    """(latitude, longitude) d'un point toujours situé dans la parcelle."""
    polygone = shape(contour)
    point = polygone.centroid
    if not polygone.contains(point):
        point = polygone.representative_point()
    return round(point.y, 6), round(point.x, 6)


def forme(bien):
    """Géométrie Shapely du bien : son contour, à défaut son point."""
    return shape(bien.contour) if bien.contour else Point(bien.longitude, bien.latitude)


def intersection(a, b):
    """(contour commun en GeoJSON, surface en m²) de deux polygones, ou (None, 0)."""
    commun = a.intersection(b)
    parties = [p for p in getattr(commun, 'geoms', [commun]) if p.geom_type == 'Polygon' and not p.is_empty]
    if not parties:
        return None, 0
    return mapping(commun), sum(
        _surface_anneau(p.exterior.coords) - sum(_surface_anneau(t.coords) for t in p.interiors) for p in parties)
