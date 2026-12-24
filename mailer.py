# mailer.py - Envoi d'emails transactionnels par SMTP
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from flask import current_app, url_for

# Envoi hors requête : la page répond vite et sa durée ne révèle pas si un compte existe
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='mail')


def lien_public(endpoint, **valeurs):
    """URL absolue bâtie sur PUBLIC_URL, jamais sur l'en-tête Host (falsifiable par le client)."""
    return current_app.config['PUBLIC_URL'] + url_for(endpoint, **valeurs)


def _transmettre(message, cfg):
    contexte = ssl.create_default_context()
    if cfg['SMTP_SECURITY'] == 'ssl':
        connexion = smtplib.SMTP_SSL(cfg['SMTP_HOST'], cfg['SMTP_PORT'], timeout=15, context=contexte)
    else:
        connexion = smtplib.SMTP(cfg['SMTP_HOST'], cfg['SMTP_PORT'], timeout=15)
    with connexion as smtp:
        if cfg['SMTP_SECURITY'] == 'starttls':
            smtp.starttls(context=contexte)
        if cfg['SMTP_USER']:
            smtp.login(cfg['SMTP_USER'], cfg['SMTP_PASSWORD'])
        smtp.send_message(message)


def envoyer_email(destinataire, sujet, corps):
    cfg = current_app.config
    logger = current_app.logger
    if not cfg['SMTP_HOST']:
        logger.error('SMTP_HOST non configuré : email « %s » non envoyé', sujet)
        if current_app.debug:
            logger.warning('Contenu (debug uniquement) :\n%s', corps)
        return

    sujet = ' '.join(sujet.split())  # un saut de ligne est interdit dans un en-tête
    message = EmailMessage()
    message['Subject'] = sujet
    message['From'] = cfg['MAIL_FROM']
    message['To'] = destinataire
    message['Date'] = formatdate()
    message['Message-ID'] = make_msgid(domain=cfg['MAIL_FROM'].rpartition('@')[2].strip('> ') or None)
    message.set_content(corps)

    parametres = {cle: cfg[cle] for cle in
                  ('SMTP_HOST', 'SMTP_PORT', 'SMTP_SECURITY', 'SMTP_USER', 'SMTP_PASSWORD')}

    def tache():
        try:
            _transmettre(message, parametres)
        except (OSError, smtplib.SMTPException):
            logger.exception("Échec d'envoi de l'email « %s »", sujet)

    if current_app.testing:
        tache()
    else:
        _pool.submit(tache)
