#!/bin/bash
# Banc de démonstration pour les captures d'écran du mémoire, séparé de la
# campagne (projet Docker banc, mêmes images, sans reconstruction). Même
# architecture que le banc de mesure : trois conteneurs sur le réseau interne,
# sans port publié. La rétention par défaut est ramenée à 1 jour avec la
# commande de l'annexe A1.2, après le provisionnement habituel.
#
#   bash essais/captures/banc_demo.sh demarrer
#   bash essais/captures/banc_demo.sh etape preparer|sauvegarder|attaquer X|restaurer X
#   bash essais/captures/banc_demo.sh victime <commande>      ex. mc ls --versions ...
#   bash essais/captures/banc_demo.sh orchestrateur <commande>
#   bash essais/captures/banc_demo.sh arreter                  supprime aussi les volumes
#
# Chaque commande lancée dans un conteneur est d'abord affichée telle
# quelle, précédée de « $ », pour que la capture montre ce qui a été exécuté.
set -uo pipefail
cd "$(dirname "$0")/../.."

PROJET=banc
COMPOSE=(docker compose -p "$PROJET")
ORCH=("${COMPOSE[@]}" run --rm --no-deps -v "$PWD/essais:/essais:ro" orchestrateur)

case "${1:-}" in
    demarrer)
        docker tag experimentation-orchestrateur "$PROJET-orchestrateur" || exit 1
        docker tag experimentation-victime "$PROJET-victime" || exit 1
        "${COMPOSE[@]}" up -d --no-build minio victime || exit 1
        "${ORCH[@]}" bash -c "python provisionnement.py && python -c 'import commun; commun.configurer_alias_admin()' && mc retention set --default compliance 1d local/sauvegarde-immuable"
        ;;
    etape)
        shift
        echo "\$ python demo.py $*"
        "${ORCH[@]}" python /essais/captures/demo.py "$@"
        ;;
    victime)
        shift
        echo "\$ $*"
        "${COMPOSE[@]}" exec victime "$@"
        ;;
    orchestrateur)
        shift
        echo "\$ $*"
        "${ORCH[@]}" bash -c "python -c 'import commun; commun.configurer_alias_admin()' && $*"
        ;;
    arreter)
        "${COMPOSE[@]}" down -v
        docker run --rm --privileged --pid=host alpine:3.20 nsenter -t 1 -m -- fstrim /var/lib
        ;;
    *)
        sed -n 2,12p "$0"
        exit 1
        ;;
esac
