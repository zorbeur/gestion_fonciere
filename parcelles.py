# parcelles.py - Import de contours et détection des doublons
#
# Une alerte n'est pas une preuve de fraude (plusieurs appartements partagent un titre, un bien
# peut être à vendre et à louer) : elle impose un examen motivé avant validation ou certification.
from collections import defaultdict
from dataclasses import dataclass

from flask import Blueprint, flash, jsonify, redirect, request, url_for
from flask_login import current_user, login_required
from shapely import STRtree
from sqlalchemy import and_, or_
from sqlalchemy.orm import joinedload

import geometrie
import zone
from comptes import role_required
from dossiers import journaliser
from models import PAYS, Bien, db
from services import FormulaireInvalide, lire_motif

bp = Blueprint('parcelles', __name__)

# En deçà, l'écart vient de l'imprécision des relevés entre parcelles mitoyennes
SEUIL_CHEVAUCHEMENT = 0.02
SEUIL_SURFACE = 0.05
TAILLE_MAX_IMPORT = 1_000_000


@dataclass(frozen=True)
class Alerte:
    type: str  # titre, chevauchement, position, surface
    message: str
    autre: Bien | None = None
    zone: dict | None = None  # partie commune, en GeoJSON
    examinee: bool = False

    @property
    def cle(self):
        return f'{self.type}:{self.autre.id if self.autre else 0}'


def _m2(valeur):
    return f'{valeur:,.0f} m²'.replace(',', ' ')


def _comparer(bien, autre, forme, autre_forme):
    """Alertes (type, message, zone) entre deux biens."""
    meme_titre = (bien.numero_normalise and bien.numero_normalise == autre.numero_normalise
                  and bien.pays == autre.pays)
    if meme_titre:
        yield 'titre', f'Même numéro de titre ({autre.numero_titre}) que', None

    if bien.contour and autre.contour:
        zone, commune = geometrie.intersection(forme, autre_forme)
        part = commune / min(geometrie.surface(bien.contour), geometrie.surface(autre.contour))
        if part >= SEUIL_CHEVAUCHEMENT:
            yield ('chevauchement',
                   f'{_m2(commune)} en commun ({part * 100:.0f} % de la plus petite parcelle) avec', zone)
    elif (bien.contour or autre.contour) and not meme_titre and forme.intersects(autre_forme):
        yield ('position', 'Le contour contient la position de' if bien.contour else
               'Position située dans le contour de', None)


def _alertes(bien, voisins, formes):
    trouvees = [Alerte(type_alerte, message, autre, zone)
                for autre in voisins
                for type_alerte, message, zone in _comparer(bien, autre, formes[bien.id], formes[autre.id])]
    # Pour un bâti, la superficie déclarée peut être celle du logement : la comparaison n'a pas de sens
    if bien.type_bien == 'terrain' and bien.contour and bien.superficie:
        mesuree = geometrie.surface(bien.contour)
        if abs(mesuree - bien.superficie) > SEUIL_SURFACE * bien.superficie:
            trouvees.append(Alerte('surface', f'Superficie déclarée de {_m2(bien.superficie)}, '
                                              f'contour de {_m2(mesuree)}'))
    levees = set(bien.alertes_levees or ())
    return [Alerte(a.type, a.message, a.autre, a.zone, a.cle in levees) for a in trouvees]


def alertes_de(bien):
    """Alertes d'un bien, en ne chargeant que les voisins et les titres identiques."""
    e = 2 * geometrie.MAX_ETENDUE
    critere = and_(Bien.latitude.between(bien.latitude - e, bien.latitude + e),
                   Bien.longitude.between(bien.longitude - e, bien.longitude + e))
    if bien.numero_normalise:
        critere = or_(critere, and_(Bien.pays == bien.pays, Bien.numero_normalise == bien.numero_normalise))
    candidats = (Bien.query.options(joinedload(Bien.proprietaire))
                 .filter(Bien.id != bien.id, critere).order_by(Bien.id).all())
    return _alertes(bien, candidats, {b.id: geometrie.forme(b) for b in (bien, *candidats)})


def alertes_actives(bien):
    return [a for a in alertes_de(bien) if not a.examinee]


def compter_alertes(biens):
    """{id: nombre d'alertes à examiner} pour tout le registre, via un index spatial."""
    formes = {b.id: geometrie.forme(b) for b in biens}
    arbre = STRtree(list(formes.values()))
    par_titre = defaultdict(list)
    for b in biens:
        if b.numero_normalise:
            par_titre[b.pays, b.numero_normalise].append(b)

    compte = {}
    for bien in biens:
        voisins = {biens[i].id: biens[i] for i in arbre.query(formes[bien.id], predicate='intersects')}
        voisins |= {b.id: b for b in par_titre.get((bien.pays, bien.numero_normalise), ())}
        voisins.pop(bien.id, None)
        compte[bien.id] = sum(not a.examinee for a in _alertes(bien, voisins.values(), formes))
    return compte


# --- Routes ------------------------------------------------------------------------------

@bp.route('/zone.json')
def masque_zone():
    """Masque GeoJSON de tout ce qui se trouve hors de l'Afrique de l'Ouest."""
    reponse = jsonify(zone.description()['masque'])
    reponse.headers['Cache-Control'] = 'public, max-age=86400'
    return reponse


@bp.route('/api/contour', methods=['POST'])
@login_required
def analyser_contour():
    """Contrôle un contour dessiné ou importé, et le renvoie normalisé avec sa surface."""
    if not current_user.is_cooperateur:
        return jsonify({'success': False, 'message': 'Accès non autorisé'}), 403
    fichier = request.files.get('fichier')
    contenu = fichier.read(TAILLE_MAX_IMPORT + 1) if fichier else request.form.get('contour', '').encode()
    try:
        if len(contenu) > TAILLE_MAX_IMPORT:
            raise geometrie.ContourInvalide('Fichier trop volumineux : 1 Mo maximum.')
        contour = geometrie.lire(contenu)
        latitude, longitude = geometrie.centre(contour)
        pays = zone.pays_de(latitude, longitude)
        if pays is None:
            raise geometrie.ContourInvalide(f"Parcelle hors de la zone couverte ({', '.join(PAYS)}).")
    except geometrie.ContourInvalide as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    return jsonify({'success': True, 'contour': contour, 'surface': round(geometrie.surface(contour)),
                    'latitude': latitude, 'longitude': longitude, 'pays': pays})


@bp.route('/biens/<int:bien_id>/alertes', methods=['POST'])
@login_required
@role_required('admin')
def examiner(bien_id):
    """Lève les alertes que l'administrateur a eues sous les yeux, avec une justification."""
    bien = db.get_or_404(Bien, bien_id)
    retour = redirect(url_for('voir_bien', id=bien_id, _anchor='alertes'))
    vues = set(request.form.getlist('alerte'))
    # Une alerte apparue depuis l'affichage de la page reste à examiner
    levees = [a for a in alertes_actives(bien) if a.cle in vues]
    try:
        motif = lire_motif(request.form, 'Conclusion')
    except FormulaireInvalide as e:
        flash(str(e), 'danger')
        return retour
    if not levees:
        flash('Aucune alerte à examiner.', 'info')
        return retour

    bien.alertes_levees = sorted(set(bien.alertes_levees or ()) | {a.cle for a in levees})
    resume = []
    for a in levees:
        resume.append(a.message + (f' « {a.autre.titre} » (n° {a.autre.id})' if a.autre else ''))
        if a.autre:  # l'examen porte sur la paire : inutile de le refaire depuis l'autre bien
            a.autre.alertes_levees = sorted(set(a.autre.alertes_levees or ()) | {f'{a.type}:{bien.id}'})
    journaliser(bien, 'alertes_examinees', '\n'.join([*resume, f'Conclusion : {motif}']))
    db.session.commit()
    flash('Alertes examinées', 'success')
    return retour
