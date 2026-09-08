# wsgi.py - Point d'entrée pour le serveur WSGI de production
from app import app

if __name__ == '__main__':
    app.run()
