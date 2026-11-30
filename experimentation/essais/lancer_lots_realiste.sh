#!/bin/bash
# Enchaîne les lots de la campagne sur jeu de données réaliste
# (essais/campagne_realiste.py), sur le modèle de lancer_lots.sh.
#
# Les images sont celles de la campagne finale (experimentation-orchestrateur
# et experimentation-victime), réétiquetées pour ce projet Docker et
# utilisées sans reconstruction, pour mesurer avec exactement le même banc.
#
# Chaque répétition verrouille environ 11,1 Gio dans le compartiment
# immuable (rétention Compliance), que l'API ne permet pas d'effacer.
# Entre deux lots, les volumes du projet sont donc supprimés au niveau de
# Docker, hors API (données de test uniquement), puis l'espace libéré est
# rendu au poste hôte (fstrim).
#
# Usage : bash essais/lancer_lots_realiste.sh 10 10 10   (une valeur par lot)
# Reprise après interruption : PREMIER_LOT=4 GRAINE_DEPART=2056 bash ... 10 10
set -uo pipefail
cd "$(dirname "$0")/.."

PROJET=campagne-realiste
DOSSIER=resultats/campagne_realiste
mkdir -p "$DOSSIER"
JOURNAL="$DOSSIER/lots_$(date +%Y%m%d_%H%M%S).log"
GIO_PAR_REPETITION=12
MARGE_GIO=30
lot=$(( ${PREMIER_LOT:-1} - 1 ))
graine=${GRAINE_DEPART:-2026}

log() { echo "[$(date '+%d/%m/%Y %H:%M:%S')] $*" | tee -a "$JOURNAL"; }
libre_gio() { df -g /System/Volumes/Data | awk 'NR == 2 { print $4 }'; }

# Empêche la mise en veille du Mac tant que ce script tourne (sans modifier les réglages).
caffeinate -is -w $$ &

docker tag experimentation-orchestrateur "$PROJET-orchestrateur" || exit 1
docker tag experimentation-victime "$PROJET-victime" || exit 1

for repetitions in "$@"; do
    lot=$((lot + 1))
    libre=$(libre_gio)
    besoin=$((repetitions * GIO_PAR_REPETITION + MARGE_GIO))
    if [ "$libre" -lt "$besoin" ]; then
        log "lot $lot annulé : $libre Gio libres pour $besoin Gio nécessaires"
        exit 1
    fi
    log "lot $lot : $repetitions répétitions, graines $graine à $((graine + repetitions - 1)), $libre Gio libres"

    docker compose -p "$PROJET" up -d --no-build minio victime >> "$JOURNAL" 2>&1
    docker compose -p "$PROJET" run --rm --no-deps -T \
        -v "$PWD/essais:/essais:ro" \
        -e REPETITIONS="$repetitions" -e GRAINE_DEPART="$graine" -e LOT="$lot" \
        orchestrateur bash -c "python provisionnement.py && python /essais/campagne_realiste.py" \
        >> "$JOURNAL" 2>&1
    code=$?
    log "lot $lot terminé (code $code), $(libre_gio) Gio libres avant nettoyage"

    docker compose -p "$PROJET" down -v >> "$JOURNAL" 2>&1
    docker run --rm --privileged --pid=host alpine:3.20 nsenter -t 1 -m -- fstrim /var/lib >> "$JOURNAL" 2>&1
    log "volumes supprimés, $(libre_gio) Gio libres"

    if [ "$code" != "0" ]; then
        log "arrêt : le lot $lot a échoué"
        exit 1
    fi
    graine=$((graine + repetitions))
done
log "tous les lots sont terminés"
