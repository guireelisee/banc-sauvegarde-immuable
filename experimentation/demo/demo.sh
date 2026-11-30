#!/bin/bash
# Démonstration guidée du banc d'essai, étape par étape, sur 20 fichiers
# de 1 Mio. Elle reprend les conteneurs, le réseau isolé, les deux
# compartiments et le script d'attaque (victime/attaque.sh) de la campagne
# de mesure ; seules changent la taille du jeu de données, choisie pour que
# tout reste lisible à l'écran, et les pauses entre les étapes.
#
# Les fichiers contiennent du texte lisible, et non des octets aléatoires
# comme dans la campagne, pour que le chiffrement se voie.
#
# Différence avec la campagne : l'attaque est lancée directement dans le
# conteneur victime (docker compose exec), sans passer par le fichier
# signal ; les durées affichées ne sont donc pas des mesures de RTO.
#
# Chaque lancement repart de volumes vierges : le projet Docker « banc-demo »
# (distinct de celui de la campagne) est supprimé avec ses volumes, puis
# recréé. Les compartiments ne contiennent donc que les données de la
# démonstration en cours.
#
# Usage, depuis le dossier experimentation :
#   bash demo/demo.sh             pause après chaque étape (touche Entrée)
#   bash demo/demo.sh --auto      enchaîne seul, pour enregistrer une vidéo
#   bash demo/demo.sh --arreter   arrête le banc et supprime ses volumes
set -euo pipefail

cd "$(dirname "$0")/.."
AUTO=0
[ "${1:-}" = "--auto" ] && AUTO=1
PREFIXE="demo"
NB_FICHIERS=20
STANDARD="sauvegarde-standard"
IMMUABLE="sauvegarde-immuable"

banc() { docker compose -p banc-demo -f docker-compose.yml -f demo/docker-compose.demo.yml "$@"; }
orchestrateur() { banc exec -T orchestrateur sh -c "$1"; }
victime() { banc exec -T victime bash -c "$1"; }
maintenant() { python3 -c 'import time; print(time.time())'; }
duree() { python3 -c "print(f'{$2 - $1:.2f}'.replace('.', ','))"; }

titre() { printf '\n\033[1;36m━━ %s ━━\033[0m\n\n' "$1"; }
texte() { printf '%s\n' "$1"; }
bien() { printf '\033[1;32m✔ %s\033[0m\n' "$1"; }
mal() { printf '\033[1;31m✘ %s\033[0m\n' "$1"; }
pause() {
    if [ "$AUTO" = 1 ]; then
        sleep 4
    else
        printf '\n\033[2m[Entrée pour continuer]\033[0m'
        read -r _
    fi
}

# ─────────────────────────────────────────────────────────────────────
if [ "${1:-}" = "--arreter" ]; then
    banc down -v > /dev/null 2>&1
    echo "Banc de démonstration arrêté, volumes supprimés."
    exit 0
fi

titre "Le banc d'essai : trois conteneurs sur un réseau isolé"
texte "Remise à zéro : conteneurs et volumes de démonstration recréés..."
banc down -v > /dev/null 2>&1 || true
banc up -d > /dev/null 2>&1
echo
orchestrateur 'until mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null 2>&1; do sleep 1; done'
orchestrateur 'python provisionnement.py' > /dev/null
banc ps --format 'table {{.Service}}\t{{.Status}}'
echo
texte "victime       : données de production et identifiants du service de sauvegarde"
texte "minio         : le stockage cloud, avec les deux compartiments comparés"
texte "orchestrateur : sauvegarde, déclenche l'attaque, restaure et vérifie"
pause

# ─────────────────────────────────────────────────────────────────────
titre "Les deux compartiments"
texte "Compartiment standard :"
orchestrateur "mc version info local/$STANDARD; mc retention info --default local/$STANDARD 2>&1 || true"
echo
texte "Compartiment immuable :"
orchestrateur "mc version info local/$IMMUABLE; mc retention info --default local/$IMMUABLE"
pause

# ─────────────────────────────────────────────────────────────────────
titre "1. Sauvegarde : $NB_FICHIERS fichiers de 1 Mio dans chaque compartiment"
orchestrateur "rm -rf /data/production/* && cd /data/production \
    && for i in \$(seq -w 1 $NB_FICHIERS); do \
         yes \"Document \$i : données de production de l'organisation\" | head -c 1048576 > document_\$i.txt; \
       done \
    && sha256sum * > /tmp/reference.sha256"
texte "Données de production (machine victime) :"
victime "ls /data/production | head -3; echo '...'; echo; head -n 1 /data/production/document_01.txt"
orchestrateur "mc cp --recursive /data/production/ local/$STANDARD/$PREFIXE/ > /dev/null \
    && mc cp --recursive /data/production/ local/$IMMUABLE/$PREFIXE/ > /dev/null"
echo
bien "$NB_FICHIERS fichiers sauvegardés dans chaque compartiment ; empreintes SHA-256 de référence gardées par l'orchestrateur"
echo
texte "Une copie dans le compartiment immuable :"
orchestrateur "mc stat local/$IMMUABLE/$PREFIXE/document_01.txt | grep -E 'Name|Lock-Mode|Retain-Until'"
pause

# ─────────────────────────────────────────────────────────────────────
titre "2 à 4. Attaque contre le compartiment standard : chiffrement, puis suppression"
# Instant de référence pour la restauration, pris juste avant l'attaque.
T_ATTAQUE=$(orchestrateur "python -c \"import datetime; print(datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z')\"")
texte "L'attaquant, sur la victime, lance le script de la campagne contre le compartiment standard :"
echo
victime "bash /usr/local/bin/attaque.sh $STANDARD $PREFIXE"
echo
texte "Données de production après le chiffrement :"
victime "ls /data/production | head -3; echo '...'; echo; head -c 32 /data/production/document_01.txt.locked | od -A n -c | head -2"
echo
texte "Compartiment standard après l'attaque :"
RESTANTS=$(orchestrateur "mc ls --recursive --versions local/$STANDARD/$PREFIXE/ | wc -l" | tr -d ' ')
mal "objets supprimés, $RESTANTS version restante : la sauvegarde est détruite"
pause

# ─────────────────────────────────────────────────────────────────────
titre "2 à 4. Même attaque contre le compartiment immuable"
texte "Les fichiers de production sont déjà chiffrés : le script passe aux suppressions."
echo
victime "bash /usr/local/bin/attaque.sh $IMMUABLE $PREFIXE"
echo
RESULTAT=$(victime "cat /signal/attaque_resultat")
REFUSEES=$(printf '%s\n' "$RESULTAT" | sed -n 's/^versions_donnees_refusees=//p')
SUPPRIMEES=$(printf '%s\n' "$RESULTAT" | sed -n 's/^versions_donnees_supprimees=//p')
texte "Réponse du serveur à une des suppressions :"
victime "grep -m 1 'WORM protected' /signal/attaque_resultat.log | sed -E 's/\(Version ID=[^)]*\)/(Version ID=...)/'"
echo
bien "$REFUSEES suppressions de versions refusées, $SUPPRIMEES acceptée, avec les mêmes identifiants que l'attaquant"
texte "(les marqueurs de suppression posés au passage ne contiennent pas de données ; ils ne sont pas verrouillés)"
echo
texte "Versions encore présentes dans le compartiment immuable :"
orchestrateur "mc ls --recursive --versions local/$IMMUABLE/$PREFIXE/ | head -3; echo '...'; echo \"\$(mc ls --recursive --versions local/$IMMUABLE/$PREFIXE/ | grep -c ' PUT ') versions de données\""
pause

# ─────────────────────────────────────────────────────────────────────
titre "5. Restauration par l'orchestrateur, à l'état d'avant l'attaque ($T_ATTAQUE)"
texte "Compartiment standard :"
if orchestrateur "rm -rf /data/restauration/$STANDARD && mkdir -p /data/restauration/$STANDARD \
    && mc cp --recursive --rewind $T_ATTAQUE local/$STANDARD/$PREFIXE/ /data/restauration/$STANDARD/" > /tmp/demo_restauration_standard.log 2>&1; then
    bien "restauration terminée"
else
    sed -n 's/^mc: <ERROR> //p' /tmp/demo_restauration_standard.log | head -1
    mal "0 fichier sur $NB_FICHIERS : restauration impossible"
fi
echo
texte "Compartiment immuable :"
DEBUT=$(maintenant)
orchestrateur "rm -rf /data/restauration/$IMMUABLE && mkdir -p /data/restauration/$IMMUABLE \
    && mc cp --recursive --rewind $T_ATTAQUE local/$IMMUABLE/$PREFIXE/ /data/restauration/$IMMUABLE/ > /dev/null"
RESTAURES=$(orchestrateur "ls /data/restauration/$IMMUABLE | wc -l" | tr -d ' ')
if orchestrateur "cd /data/restauration/$IMMUABLE && sha256sum -c -s /tmp/reference.sha256"; then
    FIN=$(maintenant)
    bien "$RESTAURES fichiers sur $NB_FICHIERS restaurés, empreintes identiques à la référence (en $(duree "$DEBUT" "$FIN") s, vérification comprise)"
else
    mal "empreintes différentes de la référence"
fi
orchestrateur "head -n 1 /data/restauration/$IMMUABLE/document_01.txt"
pause

# ─────────────────────────────────────────────────────────────────────
titre "Bilan"
mal "standard : sauvegarde détruite, restauration impossible"
bien "immuable : $REFUSEES suppressions refusées, données restaurées et intègres"
echo
texte "Campagne de mesure : même résultat sur 300 exécutions par configuration (100 répétitions × 3 volumes)."
