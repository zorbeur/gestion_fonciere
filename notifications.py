# notifications.py - Emails liés aux visites et aux dossiers
# Seules les adresses confirmées sont notifiées : on n'écrit pas à un tiers dont l'email
# aurait été saisi par un autre. Exception : la réponse à une demande de visite, déclenchée
# par le propriétaire, sans reprendre de texte saisi dans le formulaire public.
from mailer import envoyer_email, lien_public

SIGNATURE = 'Gestion Foncière'


def _notifier(user, sujet, corps):
    if user.email_verifie:
        envoyer_email(user.email, f'{sujet} - {SIGNATURE}', corps)


def visite_demandee(demande):
    bien = demande.bien
    _notifier(bien.proprietaire, 'Nouvelle demande de visite', f"""Bonjour,

Une visite est demandée pour « {bien.titre} » ({bien.ville}).

Date souhaitée : {demande.date_visite:%d/%m/%Y à %H:%M}
Visiteur : {demande.nom}
Téléphone : {demande.telephone}
Email : {demande.email}
Message : {demande.message or '(aucun)'}

Confirmez ou déclinez la demande depuis votre espace :
{lien_public('cooperateur_dashboard', _anchor='tab-visites')}
""")


def visite_traitee(demande):
    bien = demande.bien
    proprietaire = bien.proprietaire
    contact = f'{proprietaire.nom}, {proprietaire.telephone}' if proprietaire.telephone else proprietaire.nom
    if demande.statut == 'confirmee':
        sujet, corps = 'Visite confirmée', f"""Votre visite de « {bien.titre} » ({bien.ville}, {bien.pays}) est confirmée
pour le {demande.date_visite:%d/%m/%Y à %H:%M}.

Votre contact : {contact}

Ne versez aucun acompte avant que votre propre notaire ait contrôlé le titre."""
    else:
        sujet, corps = 'Visite annulée', f"""La visite de « {bien.titre} » prévue le {demande.date_visite:%d/%m/%Y à %H:%M}
n'aura pas lieu. Vous pouvez proposer une autre date depuis la fiche du bien."""
    envoyer_email(demande.email, f'{sujet} - {SIGNATURE}', f"""Bonjour,

{corps}

{lien_public('voir_bien', id=bien.id)}
""")


def bien_valide(bien):
    _notifier(bien.proprietaire, 'Annonce en ligne', f"""Bonjour,

Votre annonce « {bien.titre} » est validée et visible par tous :
{lien_public('voir_bien', id=bien.id)}
""")


def bien_refuse(bien):
    _notifier(bien.proprietaire, 'Annonce à corriger', f"""Bonjour,

Votre annonce « {bien.titre} » n'est pas publiée. Motif indiqué par l'administration :

{bien.motif_refus}

Corrigez-la ou complétez les pièces, puis renvoyez-la pour validation :
{lien_public('modifier_bien', id=bien.id)}
""")


def acces_demande(acces):
    demandeur = acces.utilisateur
    _notifier(acces.bien.proprietaire, "Demande d'accès à un dossier", f"""Bonjour,

{demandeur.nom} ({demandeur.email}) demande à consulter les pièces de « {acces.bien.titre} ».

Acceptez ou refusez depuis votre espace :
{lien_public('cooperateur_dashboard', _anchor='tab-acces')}
""")


def acces_decide(acces):
    accorde = acces.statut == 'accorde'
    resultat = ("Le propriétaire vous a ouvert l'accès aux pièces de" if accorde
                else "Le propriétaire ne vous donne pas accès aux pièces de")
    _notifier(acces.utilisateur, 'Accès au dossier accordé' if accorde else 'Accès au dossier refusé',
              f"""Bonjour,

{resultat} « {acces.bien.titre} ».

{lien_public('voir_bien', id=acces.bien_id)}
""")
