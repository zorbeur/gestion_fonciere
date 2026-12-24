#!/bin/sh
# Prépare la base puis passe la main à la commande (gunicorn par défaut).
set -e

if [ "$1" = "gunicorn" ]; then
    flask db upgrade

    if [ -n "$ADMIN_EMAIL" ] && [ -n "$ADMIN_PASSWORD" ]; then
        flask create-admin
    fi

    case "$DEMO_MODE" in
        [Tt]rue|1) flask seed-demo ;;
    esac
fi

exec "$@"
