#!/bin/bash
# Sauvegarde et restauration de la base, des photos et des pièces privées.
# Une sauvegarde = un dossier AAAA-MM-JJ_HHMMSS (UTC) : base.sql.gz, fichiers.tar.gz, SHA256SUMS.
set -euo pipefail
umask 077

DEST=/sauvegardes
DONNEES=/donnees  # uploads/ et documents/
DATE='[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]'
JOURS=${SAUVEGARDE_JOURS:-14}
HEURE=${SAUVEGARDE_HEURE:-03:00}
export MYSQL_PWD=$MYSQL_PASSWORD
CONNEXION=(--host=db --user="$MYSQL_USER")

dire() { echo "$(date -u '+%F %T') $*"; }
echec() { dire "ERREUR : $*" >&2; exit 1; }

# Instant (epoch) de la dernière sauvegarde complète, 0 s'il n'y en a pas
derniere() {
    local nom
    nom=$(find "$DEST" -mindepth 1 -maxdepth 1 -type d -name "$DATE" -printf '%f\n' | sort | tail -n 1)
    [ -n "$nom" ] || { echo 0; return; }
    date -u -d "${nom:0:10} ${nom:11:2}:${nom:13:2}:${nom:15:2}" +%s
}

sauvegarder() {  # [suffixe]
    local nom travail code=0
    nom=$(date -u +%F_%H%M%S)${1:-}
    travail=$DEST/$nom.en-cours
    mkdir "$travail"
    # shellcheck disable=SC2064  # valeur figée volontairement
    trap "rm -rf -- '$travail'" EXIT

    # Base d'abord : un fichier ajouté entre-temps est seulement en trop, jamais manquant
    mysqldump "${CONNEXION[@]}" --single-transaction --quick --no-tablespaces --set-gtid-purged=OFF \
        "$MYSQL_DB" | gzip > "$travail/base.sql.gz"
    # Recherche sur la fin seulement : mysqldump n'écrit cette ligne qu'après un export complet
    [[ $(gzip -dc "$travail/base.sql.gz" | tail -n 1) == '-- Dump completed'* ]] || echec 'export de la base incomplet'

    # Code 1 : un fichier a changé pendant la lecture, sans gravité ; au-delà, échec
    tar -czf "$travail/fichiers.tar.gz" -C "$DONNEES" uploads documents || code=$?
    [ "$code" -le 1 ] || echec "archive des fichiers (tar : $code)"
    gzip -t "$travail/fichiers.tar.gz"

    (cd "$travail" && sha256sum base.sql.gz fichiers.tar.gz > SHA256SUMS)
    sync
    mv "$travail" "$DEST/$nom"  # le nom définitif n'apparaît qu'une fois la sauvegarde complète
    trap - EXIT
    dire "Sauvegarde $nom terminée ($(du -sh "$DEST/$nom" | cut -f1))"
}

# Appelé seulement après une sauvegarde réussie : une panne prolongée n'efface jamais les anciennes
purger() {
    local limite chemin nom
    limite=$(date -u -d "$JOURS days ago" +%F_%H%M%S)
    while IFS= read -r chemin; do
        nom=${chemin##*/}
        if [[ ${nom:0:17} < $limite ]]; then
            rm -rf -- "$chemin"
            dire "Sauvegarde $nom supprimée (plus de $JOURS jours)"
        fi
    done < <(find "$DEST" -mindepth 1 -maxdepth 1 -type d \
        \( -name "$DATE" -o -name "${DATE}_avant-restauration" -o -name "$DATE*.en-cours" \))
}

planifier() {
    local prochaine
    date -u -d "today $HEURE" > /dev/null || echec "SAUVEGARDE_HEURE invalide : $HEURE"
    [[ $JOURS =~ ^[1-9][0-9]*$ ]] || echec "SAUVEGARDE_JOURS invalide : $JOURS"
    dire "Sauvegarde quotidienne à $HEURE UTC, conservée $JOURS jours"
    while true; do
        prochaine=$(date -u -d "today $HEURE" +%s)
        [ "$prochaine" -le "$(date +%s)" ] || prochaine=$((prochaine - 86400))
        # Échéance passée sans sauvegarde depuis : couvre le premier démarrage et un serveur éteint la nuit.
        # Sous-processus : « set -e » serait inactif dans une fonction appelée par « if ».
        if [ "$(derniere)" -lt "$prochaine" ]; then
            if ! bash "$0" sauvegarder; then
                dire 'ERREUR : sauvegarde échouée, nouvel essai dans 15 minutes' >&2
                sleep 900
                continue
            fi
        fi
        sleep 60
    done
}

restaurer() {
    local source=$DEST/${1:-}
    [[ ${1:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}(_avant-restauration)?$ && -d $source ]] \
        || echec "sauvegarde inconnue : « ${1:-} ». Voir la commande lister."
    # Tout est contrôlé avant de toucher aux données
    (cd "$source" && sha256sum --quiet --strict -c SHA256SUMS) || echec 'sauvegarde altérée, rien n'\''a été modifié'
    if (exec 3<> /dev/tcp/web/5000) 2> /dev/null; then
        echec "l'application tourne encore : docker compose stop web"
    fi

    dire "État actuel mis de côté avant la restauration"
    bash "$0" sauvegarder _avant-restauration

    dire "Restauration de $1"
    # Base recréée : aucune table plus récente que la sauvegarde ne subsiste
    mysql "${CONNEXION[@]}" -e "DROP DATABASE IF EXISTS \`$MYSQL_DB\`; CREATE DATABASE \`$MYSQL_DB\`"
    gzip -dc "$source/base.sql.gz" | mysql "${CONNEXION[@]}" "$MYSQL_DB"
    find "$DONNEES/uploads" "$DONNEES/documents" -mindepth 1 -delete
    tar -xzpf "$source/fichiers.tar.gz" --numeric-owner -C "$DONNEES"
    dire 'Restauration terminée. Relancer : docker compose start web'
}

case ${1:-} in
    planifier) planifier ;;
    sauvegarder)
        sauvegarder "${2:-}"
        # Jamais pendant une restauration : la purge pourrait effacer la sauvegarde à restaurer
        [ -n "${2:-}" ] || purger
        ;;
    restaurer) restaurer "${2:-}" ;;
    lister) find "$DEST" -mindepth 2 -maxdepth 2 -name SHA256SUMS -printf '%h\n' | sort | xargs -r du -sh ;;
    # Une journée manquée, plus deux heures de marge
    sante) [ $(($(date +%s) - $(derniere))) -lt 93600 ] ;;
    *) echec 'usage : planifier | sauvegarder | lister | restaurer NOM' ;;
esac
