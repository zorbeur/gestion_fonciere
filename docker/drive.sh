#!/bin/sh
# Copie chiffrée des sauvegardes vers Google Drive (rclone).
# Contenu et noms sont chiffrés ici, avant l'envoi : Google ne reçoit rien de lisible.
set -eu
umask 077

LOCAL=/sauvegardes
ETAT=/config/rclone/derniere-copie
DATE='[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]'
JOURS=${DRIVE_JOURS:-30}
export RCLONE_CONFIG=/config/rclone/rclone.conf

dire() { echo "$(date -u '+%Y-%m-%d %H:%M:%S') $*"; }
echec() { dire "ERREUR : $*" >&2; exit 1; }

# Déclare le dépôt chiffré « coffre: » posé sur « gdrive:DOSSIER »
ouvrir_coffre() {
    [ "${#DRIVE_CLE}" -ge 32 ] || echec 'DRIVE_CLE absente ou trop courte dans .env (32 caractères minimum)'
    RCLONE_CONFIG_COFFRE_PASSWORD=$(printf '%s' "$DRIVE_CLE" | rclone obscure -)
    export RCLONE_CONFIG_COFFRE_PASSWORD RCLONE_CONFIG_COFFRE_TYPE=crypt
    export RCLONE_CONFIG_COFFRE_REMOTE="gdrive:$DRIVE_DOSSIER"
}

connecte() { [ -s "$RCLONE_CONFIG" ]; }

configurer() {
    [ -n "$GOOGLE_CLIENT_ID" ] && [ -n "$GOOGLE_CLIENT_SECRET" ] \
        || echec 'renseigner GOOGLE_CLIENT_ID et GOOGLE_CLIENT_SECRET dans .env (voir README)'
    final=$RCLONE_CONFIG
    export RCLONE_CONFIG="$final.nouveau"  # une connexion existante survit à un échec
    trap 'rm -f -- "$RCLONE_CONFIG"' EXIT
    : > "$RCLONE_CONFIG"

    # drive.file : accès aux seuls fichiers créés par cette application, pas au reste du Drive
    question=$(rclone config create gdrive drive scope=drive.file config_is_local=false \
        client_id="$GOOGLE_CLIENT_ID" client_secret="$GOOGLE_CLIENT_SECRET" --non-interactive)
    etape=$(printf '%s\n' "$question" | sed -n 's/^\t"State": "\(.*\)",$/\1/p')
    commande=$(printf '%s\n' "$question" | grep -o 'rclone authorize [^ ]* \\"[A-Za-z0-9_=-]*\\"' | sed 's/\\//g')
    [ -n "$etape" ] && [ -n "$commande" ] || echec 'réponse inattendue de rclone'

    printf '\nSur un ordinateur avec navigateur où rclone est installé, lancer :\n\n  %s\n\n' "$commande"
    printf 'Autoriser l'\''accès avec le compte Google voulu, puis coller ici le code affiché (une ligne) :\n> '
    IFS= read -r code
    [ -n "$code" ] || echec 'aucun code saisi'
    rclone config update gdrive --continue --state "$etape" --result "$code" --non-interactive > /dev/null
    grep -q '^token = .*refresh_token' "$RCLONE_CONFIG" || echec 'code refusé, recommencer'

    ouvrir_coffre
    rclone mkdir coffre: || echec 'connexion à Google Drive impossible'
    mv "$RCLONE_CONFIG" "$final"
    trap - EXIT
    dire "Connecté. Dossier Drive : $DRIVE_DOSSIER"
}

# Sauvegardes complètes du Drive : SHA256SUMS est envoyé en dernier et sert de témoin
distantes() {
    liste=$(rclone lsf coffre: --recursive --files-only --include '/*/SHA256SUMS')
    printf '%s\n' "$liste" | sed -n 's|/SHA256SUMS$||p' | sort
}

derniere_locale() {
    find "$LOCAL" -mindepth 1 -maxdepth 1 -type d -name "$DATE" | sort | tail -n 1
}

synchroniser() {
    ouvrir_coffre
    limite=$(date -u -d "@$(($(date +%s) - JOURS * 86400))" +%Y-%m-%d_%H%M%S)
    rclone mkdir coffre:
    presentes=$(distantes)

    # Toutes les manquantes, pas seulement la dernière : rattrape une coupure de plusieurs jours
    for chemin in $(find "$LOCAL" -mindepth 1 -maxdepth 1 -type d -name "$DATE" | sort); do
        nom=${chemin##*/}
        expr "$nom" '>' "$limite" > /dev/null || continue
        if printf '%s\n' "$presentes" | grep -qx "$nom"; then continue; fi
        rclone copy "$chemin" "coffre:$nom" --exclude SHA256SUMS
        rclone cryptcheck "$chemin" "coffre:$nom" --exclude SHA256SUMS --one-way --log-level ERROR
        rclone copy "$chemin/SHA256SUMS" "coffre:$nom"
        dire "Sauvegarde $nom copiée sur Drive et vérifiée"
    done

    presentes=$(distantes)
    derniere=$(printf '%s\n' "$presentes" | tail -n 1)
    [ -n "$derniere" ] || return 0
    printf '%s\n' "$derniere" > "$ETAT"

    # La plus récente est toujours gardée, même si les sauvegardes se sont arrêtées
    for nom in $presentes; do
        [ "$nom" != "$derniere" ] || continue
        if expr "$nom" '<' "$limite" > /dev/null; then
            rclone purge "coffre:$nom"
            dire "Copie $nom mise à la corbeille du Drive (plus de $JOURS jours)"
        fi
    done
}

planifier() {
    case $JOURS in '' | 0* | *[!0-9]*) echec "DRIVE_JOURS invalide : $JOURS" ;; esac
    until connecte; do
        dire 'Drive non connecté : docker compose run --rm drive-outils configurer' >&2
        sleep 60
    done
    dire "Copie chiffrée vers Google Drive, conservée $JOURS jours"
    while true; do
        vue=$(derniere_locale)
        # Sous-processus : « set -e » serait inactif dans une fonction appelée par « if »
        if sh "$0" synchroniser; then
            # Dès la prochaine sauvegarde, et au moins un contrôle du Drive par heure
            tours=0
            while [ "$tours" -lt 120 ] && [ "$(derniere_locale)" = "$vue" ]; do
                sleep 30
                tours=$((tours + 1))
            done
        else
            dire 'ERREUR : copie vers Drive échouée, nouvel essai dans 15 minutes' >&2
            sleep 900
        fi
    done
}

recuperer() {
    # shellcheck disable=SC2254  # motif volontaire
    case $1 in $DATE) ;; *) echec "nom invalide : « $1 ». Voir la commande lister." ;; esac
    [ ! -e "$LOCAL/$1" ] || echec "$1 est déjà dans le dossier des sauvegardes"
    ouvrir_coffre
    distantes | grep -qx "$1" || echec "$1 est absente du Drive (ou DRIVE_CLE a changé)"
    travail=$LOCAL/$1.recuperation.en-cours
    rclone copy "coffre:$1" "$travail"
    (cd "$travail" && sha256sum -c SHA256SUMS > /dev/null) || echec 'copie altérée'
    mv "$travail" "$LOCAL/$1"
    dire "Sauvegarde $1 récupérée. Restaurer : docker compose run --rm restauration $1"
}

# La sauvegarde quotidienne, plus six heures pour l'envoi
sante() {
    nom=$(cat "$ETAT")
    jour=${nom%_*}
    heure=${nom#*_}
    minutes=${heure#??}
    copie=$(date -u -d "$jour ${heure%????}:${minutes%??}:${heure#????}" +%s)
    [ $(($(date +%s) - copie)) -lt 108000 ]
}

case ${1:-} in
    configurer) configurer ;;
    planifier) planifier ;;
    synchroniser) synchroniser ;;
    lister) connecte || echec 'Drive non connecté'; ouvrir_coffre; distantes ;;
    recuperer) connecte || echec 'Drive non connecté'; recuperer "${2:-}" ;;
    sante) sante ;;
    *) echec 'usage : configurer | lister | recuperer NOM' ;;
esac
