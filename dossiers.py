# dossiers.py - Pièces justificatives, accès au dossier, historique et refus motivé
import hashlib
import os
import uuid

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import current_user, login_required
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

import geometrie
import notifications
from comptes import cle_utilisateur, limiter, role_required
from models import (REGIMES, STATUTS, TYPES_BIEN, TYPES_DOCUMENT, AccesDossier, Bien, Document,
                    Evenement, db, utcnow)
from services import FormulaireInvalide, lire_motif

bp = Blueprint('dossiers', __name__)

MIMES = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png'}
FORMATS_IMAGE = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'}
MAX_DOCUMENTS = 20


# --- Historique -------------------------------------------------------------------

LIBELLES = {
    'titre': 'Titre', 'type_bien': 'Type', 'statut': 'Statut', 'prix': 'Prix', 'superficie': 'Superficie',
    'pays': 'Pays', 'ville': 'Ville', 'regime_foncier': 'Régime foncier', 'numero_titre': 'N° de titre',
    'latitude': 'Latitude', 'longitude': 'Longitude', 'audit_notaire': 'Notaire',
    'audit_geometre': 'Géomètre', 'verification_bornage': 'Bornage vérifié',
    'certificat_non_litige': 'Absence de litige', 'contour': 'Contour', 'score_securite': 'Indice',
}
_CODES = {'type_bien': TYPES_BIEN, 'statut': STATUTS, 'regime_foncier': REGIMES}


def _lisible(champ, valeur):
    if valeur is None or valeur == '':
        return 'vide'
    if champ == 'contour':
        return f'{geometrie.surface(valeur):.0f} m²'
    if isinstance(valeur, bool):
        return 'oui' if valeur else 'non'
    if isinstance(valeur, float):
        return f'{valeur:.6f}'.rstrip('0').rstrip('.')
    return _CODES.get(champ, {}).get(valeur, str(valeur))


def appliquer(bien, valeurs):
    """Affecte les valeurs au bien et renvoie les différences sous forme lisible."""
    lignes = []
    for champ, nouvelle in valeurs.items():
        ancienne = getattr(bien, champ)
        if ancienne == nouvelle:
            continue
        lignes.append('Description modifiée' if champ == 'description' else
                      f'{LIBELLES[champ]} : {_lisible(champ, ancienne)} → {_lisible(champ, nouvelle)}')
        setattr(bien, champ, nouvelle)
    return '\n'.join(lignes)


def journaliser(bien, action, details=None):
    """Ajoute un événement à la transaction en cours : l'acte et sa trace sont validés ensemble."""
    db.session.add(Evenement(
        bien_id=bien.id, bien_titre=bien.titre, action=action, details=details or None,
        auteur_id=current_user.id, auteur_nom=current_user.nom, auteur_role=current_user.role))


def historique(bien_id):
    return Evenement.query.filter_by(bien_id=bien_id).order_by(Evenement.date.desc(), Evenement.id.desc())


# --- Fichiers -----------------------------------------------------------------------

def _dossier():
    return current_app.config['DOCUMENTS_FOLDER']


def _verifier_contenu(donnees, ext, nom):
    """L'extension ne prouve rien : on contrôle la signature PDF ou le décodage de l'image."""
    if ext == 'pdf':
        valide = donnees.read(5) == b'%PDF-'
    else:
        try:
            with Image.open(donnees, formats=[FORMATS_IMAGE[ext]]) as image:
                image.verify()
            valide = True
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            valide = False
    donnees.seek(0)
    if not valide:
        raise FormulaireInvalide(f'Pièce illisible ou corrompue : {nom}')


def enregistrer_document(bien, fichier, type_document):
    """Contrôle et stocke une pièce sans la modifier, puis l'attache au bien (sans commit)."""
    if type_document not in TYPES_DOCUMENT:
        raise FormulaireInvalide('Type de pièce invalide.')
    if len(bien.documents) >= MAX_DOCUMENTS:
        raise FormulaireInvalide(f'{MAX_DOCUMENTS} pièces maximum par bien.')
    # Certains navigateurs transmettent un chemin ; les caractères de contrôle sont écartés
    nom = (fichier.filename or '').replace('\\', '/').rpartition('/')[2]
    nom = ''.join(c for c in nom if c.isprintable()).strip()
    base, ext = os.path.splitext(nom)
    ext = ext.lstrip('.').lower()
    if ext not in MIMES:
        raise FormulaireInvalide('Pièces acceptées : PDF, JPG ou PNG.')

    _verifier_contenu(fichier.stream, ext, nom)
    donnees = fichier.stream.read()  # borné par MAX_CONTENT_LENGTH
    fichier.stream.seek(0)

    stocke = f'{uuid.uuid4().hex}.{ext}'
    fichier.save(os.path.join(_dossier(), stocke))
    document = Document(type=type_document, nom=f'{base[:140]}.{ext}', fichier=stocke,
                        taille=len(donnees), empreinte=hashlib.sha256(donnees).hexdigest())
    bien.documents.append(document)
    return document


def journaliser_depot(bien, document):
    journaliser(bien, 'document_ajoute',
                f'{document.type_label} : {document.nom}\nSHA-256 : {document.empreinte}')


def effacer_documents(noms):
    """Supprime du disque des pièces dont la ligne n'existe plus. À appeler après le commit."""
    for nom in noms:
        try:
            os.remove(os.path.join(_dossier(), nom))
        except FileNotFoundError:
            pass
        except OSError:
            current_app.logger.exception('Suppression impossible de la pièce %s', nom)


# --- Droits ----------------------------------------------------------------------------

def gere(bien):
    """Administrateur ou propriétaire du bien."""
    return current_user.is_authenticated and (
        current_user.is_admin or (current_user.is_cooperateur and bien.user_id == current_user.id))


def acces_de(bien):
    if not current_user.is_authenticated:
        return None
    return AccesDossier.query.filter_by(bien_id=bien.id, user_id=current_user.id).first()


def peut_consulter(bien):
    if gere(bien):
        return True
    acces = acces_de(bien)
    return bool(bien.valide and acces and acces.statut == 'accorde')


def bien_du_proprietaire(bien_id):
    bien = db.get_or_404(Bien, bien_id)
    if bien.user_id != current_user.id:
        abort(404)
    return bien


# --- Routes : pièces ---------------------------------------------------------------------

@bp.route('/biens/<int:bien_id>/documents', methods=['POST'])
@login_required
@role_required('cooperateur')
def ajouter_document(bien_id):
    bien = bien_du_proprietaire(bien_id)
    retour = redirect(url_for('modifier_bien', id=bien_id, _anchor='pieces'))
    fichier = request.files.get('document')
    if not fichier or not fichier.filename:
        flash('Aucun fichier sélectionné', 'danger')
        return retour

    document = None
    try:
        document = enregistrer_document(bien, fichier, request.form.get('type'))
        journaliser_depot(bien, document)
        db.session.commit()
        flash('Pièce ajoutée au dossier', 'success')
    except FormulaireInvalide as e:
        db.session.rollback()
        flash(str(e), 'danger')
    except SQLAlchemyError:
        stocke = document.fichier if document else None
        db.session.rollback()
        effacer_documents([stocke] if stocke else [])
        current_app.logger.exception("Échec de l'ajout d'une pièce au bien %s", bien_id)
        flash("Une erreur est survenue lors de l'ajout de la pièce", 'danger')
    return retour


@bp.route('/documents/<int:document_id>')
@login_required
def telecharger(document_id):
    document = db.get_or_404(Document, document_id)
    bien = document.bien
    if not peut_consulter(bien):
        abort(404)
    if not gere(bien):
        journaliser(bien, 'document_consulte', f'{document.type_label} : {document.nom}')
        db.session.commit()

    # conditional=False : pas de requêtes partielles, donc une seule trace par consultation
    reponse = send_from_directory(_dossier(), document.fichier, conditional=False,
                                  mimetype=MIMES[document.fichier.rpartition('.')[2]],
                                  download_name=document.nom)
    reponse.headers['Cache-Control'] = 'private, no-store'
    reponse.headers['X-Content-Type-Options'] = 'nosniff'
    return reponse


@bp.route('/documents/<int:document_id>/supprimer', methods=['POST'])
@login_required
@role_required('cooperateur')
def supprimer_document(document_id):
    document = db.get_or_404(Document, document_id)
    bien = bien_du_proprietaire(document.bien_id)
    retour = redirect(url_for('modifier_bien', id=bien.id, _anchor='pieces'))
    if bien.valide:
        # La vérification publiée s'appuie sur ces pièces
        flash("Impossible de retirer une pièce d'une annonce en ligne : modifiez d'abord l'annonce, "
              "ce qui la renvoie en validation.", 'danger')
        return retour

    stocke = document.fichier
    journaliser(bien, 'document_supprime',
                f'{document.type_label} : {document.nom}\nSHA-256 : {document.empreinte}')
    db.session.delete(document)
    bien.reinitialiser_audit()
    db.session.commit()
    effacer_documents([stocke])
    flash('Pièce supprimée', 'success')
    return retour


# --- Routes : demandes d'accès ---------------------------------------------------------------

@bp.route('/biens/<int:bien_id>/acces', methods=['POST'])
@limiter.limit('20 per hour', key_func=cle_utilisateur)
@login_required
def demander_acces(bien_id):
    bien = db.first_or_404(db.select(Bien).filter_by(id=bien_id, valide=True))
    retour = redirect(url_for('voir_bien', id=bien_id, _anchor='pieces'))
    if gere(bien) or not bien.documents:
        return retour
    if not current_user.email_verifie:
        flash('Confirmez votre adresse email avant de demander un dossier.', 'warning')
        return retour

    acces = AccesDossier(bien=bien, user_id=current_user.id)
    try:
        db.session.add(acces)
        journaliser(bien, 'acces_demande')
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('Vous avez déjà demandé ce dossier.', 'info')
        return retour
    notifications.acces_demande(acces)
    flash('Demande transmise. Vous serez prévenu par email de la réponse du propriétaire.', 'success')
    return retour


@bp.route('/acces/<int:acces_id>', methods=['POST'])
@login_required
@role_required('cooperateur')
def decider_acces(acces_id):
    acces = db.get_or_404(AccesDossier, acces_id)
    bien = bien_du_proprietaire(acces.bien_id)
    decision = request.form.get('decision')
    if decision not in ('accorde', 'refuse'):
        abort(400)
    if acces.statut != decision:
        acces.statut = decision
        acces.date_decision = utcnow()
        journaliser(bien, f'acces_{decision}', f'{acces.utilisateur.nom} ({acces.utilisateur.email})')
        db.session.commit()
        notifications.acces_decide(acces)
    flash('Accès accordé' if decision == 'accorde' else 'Accès refusé', 'success')
    return redirect(url_for('cooperateur_dashboard', _anchor='tab-acces'))


# --- Routes : refus et renvoi ------------------------------------------------------------------

@bp.route('/biens/<int:bien_id>/refuser', methods=['POST'])
@login_required
@role_required('admin')
def refuser(bien_id):
    bien = db.get_or_404(Bien, bien_id)
    try:
        motif = lire_motif(request.form)
    except FormulaireInvalide as e:
        flash(str(e), 'danger')
        return redirect(url_for('voir_bien', id=bien_id, _anchor='gestion'))
    bien.valide = False
    bien.motif_refus = motif
    journaliser(bien, 'refus', motif)
    db.session.commit()
    notifications.bien_refuse(bien)
    flash('Annonce renvoyée au propriétaire avec votre motif', 'success')
    return redirect(url_for('admin_dashboard'))


@bp.route('/biens/<int:bien_id>/renvoyer', methods=['POST'])
@login_required
@role_required('cooperateur')
def renvoyer(bien_id):
    """Resoumet une annonce refusée sans la modifier (pièce ajoutée, par exemple)."""
    bien = bien_du_proprietaire(bien_id)
    if bien.motif_refus:
        bien.motif_refus = None
        journaliser(bien, 'renvoi')
        db.session.commit()
        flash('Annonce renvoyée pour validation', 'success')
    return redirect(url_for('cooperateur_dashboard'))


# --- Journal général ------------------------------------------------------------------------------

@bp.route('/admin/journal')
@login_required
@role_required('admin')
def journal():
    """Tous les événements, y compris ceux des biens supprimés."""
    bien_id = request.args.get('bien', type=int)
    requete = historique(bien_id) if bien_id else Evenement.query.order_by(
        Evenement.date.desc(), Evenement.id.desc())
    return render_template('journal.html', bien_id=bien_id,
                           pagination=requete.paginate(per_page=50, max_per_page=50, error_out=False))
