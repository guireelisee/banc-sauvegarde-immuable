#!/bin/bash
# Essai complémentaire : un verrou Object Lock résiste-t-il à un attaquant
# qui détient des droits s3:* et demande explicitement le contournement
# (option --bypass, en-tête x-amz-bypass-governance-retention) ?
# Deux compartiments verrouillés, l'un en mode Governance, l'autre en mode
# Compliance, reçoivent chacun 100 fichiers de 1 Mio ; chaque version de
# données est ensuite attaquée une par une, sans puis avec --bypass.
#
# Usage, depuis le dossier experimentation :
#   docker compose up -d minio
#   docker run --rm --network experimentation_interne --env-file .env \
#     -v "$PWD/essais:/essais:ro" --entrypoint bash experimentation-victime \
#     /essais/essai_modes_verrou.sh
#   docker compose down -v
set -uo pipefail

ENDPOINT="http://minio:9000"
until mc alias set admin "$ENDPOINT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null 2>&1; do
    sleep 1
done
echo "MinIO : $(mc admin info admin --json | jq -r '.info.servers[0].version')"

# Compte attaquant de test : droits s3:* sur les compartiments de l'essai,
# comme le compte du service de sauvegarde dans la campagne.
SECRET=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
mc admin user add admin attaquant-essai "$SECRET" > /dev/null
cat > /tmp/politique.json <<'EOF'
{"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": ["s3:*"],
 "Resource": ["arn:aws:s3:::essai-*", "arn:aws:s3:::essai-*/*"]}]}
EOF
mc admin policy create admin essai-s3-tout /tmp/politique.json > /dev/null
mc admin policy attach admin essai-s3-tout --user attaquant-essai > /dev/null
mc alias set attaquant "$ENDPOINT" attaquant-essai "$SECRET" > /dev/null

mkdir -p /tmp/donnees
for i in $(seq -w 0 99); do
    head -c 1048576 /dev/urandom > "/tmp/donnees/fichier_$i.bin"
done

# Versions de données (marqueurs de suppression exclus) : clé et identifiant.
lister_versions() {
    mc ls --recursive --versions --json "attaquant/$1/jeu" 2>/dev/null \
        | jq -r 'select(.status == "success" and ((.isDeleteMarker // false) | not)) | [.key, .versionId] | @tsv'
}

# Supprime chaque version de données une par une ; affiche "supprimées refusées".
attaquer() {
    local compartiment="$1" option="$2" supprimees=0 refusees=0
    while IFS=$'\t' read -r cle version; do
        # shellcheck disable=SC2086
        if mc rm $option --version-id "$version" "attaquant/$compartiment/jeu/$cle" > /dev/null 2>> "/tmp/erreurs_$compartiment.log"; then
            supprimees=$((supprimees + 1))
        else
            refusees=$((refusees + 1))
        fi
    done < <(lister_versions "$compartiment")
    echo "$supprimees $refusees"
}

for mode in governance compliance; do
    compartiment="essai-$mode"
    mc mb --with-lock "admin/$compartiment" > /dev/null
    mc retention set --default "$mode" 15d "admin/$compartiment" > /dev/null
    mc cp --recursive /tmp/donnees/ "admin/$compartiment/jeu/" > /dev/null
    echo "== mode $mode : $(lister_versions "$compartiment" | wc -l | tr -d ' ') versions de données déposées"
    read -r supprimees refusees < <(attaquer "$compartiment" "")
    echo "   sans --bypass : $supprimees supprimées, $refusees refusées, $(lister_versions "$compartiment" | wc -l | tr -d ' ') restantes"
    read -r supprimees refusees < <(attaquer "$compartiment" "--bypass")
    echo "   avec --bypass : $supprimees supprimées, $refusees refusées, $(lister_versions "$compartiment" | wc -l | tr -d ' ') restantes"
    echo "   message de refus : $(sed -E 's/fichier_[0-9]+/fichier_N/; s/Version ID=[^)]*/Version ID=.../' "/tmp/erreurs_$compartiment.log" 2>/dev/null | sort -u | head -1)"
done
