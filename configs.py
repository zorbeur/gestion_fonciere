# configs.py
import os
import secrets
from datetime import timedelta

from dotenv import load_dotenv
from sqlalchemy import URL

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def env_bool(name, default=False):
    value = os.environ.get(name, '').strip().lower()
    return value in ('1', 'true', 't', 'yes', 'on') if value else default


def _secret_key(debug):
    """Exige une vraie clé hors debug ; en debug, une clé éphémère suffit."""
    key = os.environ.get('SECRET_KEY', '').strip()
    if key:
        return key
    if debug:
        return secrets.token_hex(32)
    raise RuntimeError(
        "SECRET_KEY est obligatoire quand DEBUG est désactivé. Générez-en une avec : "
        "python -c 'import secrets; print(secrets.token_hex(32))'"
    )


def _database_uri():
    """DATABASE_URL est prioritaire ; sinon l'URL est composée (et échappée) depuis MYSQL_*."""
    explicit = os.environ.get('DATABASE_URL', '').strip()
    if explicit:
        return explicit
    return URL.create(
        'mysql+pymysql',
        username=os.environ.get('MYSQL_USER', 'foncier'),
        password=os.environ.get('MYSQL_PASSWORD') or None,
        host=os.environ.get('MYSQL_HOST', 'localhost'),
        port=int(os.environ.get('MYSQL_PORT') or 3306),
        database=os.environ.get('MYSQL_DB', 'mop'),
        query={'charset': 'utf8mb4'},
    )


def _smtp_security():
    mode = (os.environ.get('SMTP_SECURITY') or 'starttls').strip().lower()
    if mode not in ('starttls', 'ssl', 'none'):
        raise RuntimeError('SMTP_SECURITY doit valoir starttls, ssl ou none.')
    return mode


class Config:
    DEBUG = env_bool('DEBUG')
    SECRET_KEY = _secret_key(DEBUG)

    # Base de données
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'pool_recycle': 280}

    # Sessions : SESSION_COOKIE_SECURE doit être activé dès que le site est servi en HTTPS
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = env_bool('SESSION_COOKIE_SECURE')
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    WTF_CSRF_TIME_LIMIT = None  # jeton valable le temps de la session

    # Téléversements
    UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER') or os.path.join(BASE_DIR, 'static', 'uploads')
    # Pièces justificatives : hors de static/, servies uniquement après contrôle d'accès
    DOCUMENTS_FOLDER = os.environ.get('DOCUMENTS_FOLDER') or os.path.join(BASE_DIR, 'documents')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 Mo par requête

    # Emails : sans SMTP_HOST, rien n'est envoyé (contenu journalisé en debug)
    PUBLIC_URL = (os.environ.get('PUBLIC_URL') or 'http://localhost:5000').rstrip('/')
    SMTP_HOST = os.environ.get('SMTP_HOST', '')
    SMTP_PORT = int(os.environ.get('SMTP_PORT') or 587)
    SMTP_SECURITY = _smtp_security()
    SMTP_USER = os.environ.get('SMTP_USER', '')
    SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', '')
    MAIL_FROM = os.environ.get('MAIL_FROM') or 'Gestion Foncière <no-reply@localhost>'

    # Limitation des tentatives : Redis partage les compteurs entre workers ;
    # s'il tombe, chaque worker compte en mémoire plutôt que de bloquer le site
    RATELIMIT_STORAGE_URI = os.environ.get('RATELIMIT_STORAGE_URI') or 'memory://'
    RATELIMIT_IN_MEMORY_FALLBACK_ENABLED = True

    # Nombre de reverse proxies de confiance devant l'application (X-Forwarded-*)
    TRUSTED_PROXIES = int(os.environ.get('TRUSTED_PROXIES') or 0)

    # Application
    DEFAULT_WHATSAPP_NUMBER = os.environ.get('DEFAULT_WHATSAPP_NUMBER', '+221770000000')
    DEMO_MODE = env_bool('DEMO_MODE')
