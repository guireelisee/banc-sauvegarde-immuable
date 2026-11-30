#!/bin/bash
# Essai complémentaire : le verrou Compliance se lève-t-il bien à son
# échéance, et seulement à son échéance ? Les versions reçoivent une date
# de fin de rétention de quelques minutes, fixée objet par objet par les
# en-têtes S3 x-amz-object-lock-mode et x-amz-object-lock-retain-until-date
# (mc retention ne compte qu'en jours). Chaque version est attaquée une
# première fois avant l'échéance, puis une seconde fois après.
#
# Usage, depuis le dossier experimentation :
#   docker compose -p essais-parades up -d minio
#   docker run --rm --network essais-parades_interne --env-file .env \
#     -v "$PWD/essais:/essais:ro" -v "$PWD/resultats:/resultats" \
#     --entrypoint bash experimentation-victime /essais/essai_retention_courte.sh
set -uo pipefail

ENDPOINT="http://minio:9000"
REPETITIONS="${REPETITIONS:-3}"
RETENTION_S="${RETENTION_S:-180}"
NB_FICHIERS=100
until mc alias set admin "$ENDPOINT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null 2>&1; do
    sleep 1
done
echo "MinIO : $(mc admin info admin --json | jq -r '.info.servers[0].version')"

# Compte attaquant de test : droits s3:* sur les compartiments de l'essai,
# comme le compte de sauvegarde dans la campagne.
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
for i in $(seq -w 0 $((NB_FICHIERS - 1))); do
    head -c 1048576 /dev/urandom > "/tmp/donnees/fichier_$i.bin"
done

lister_versions() {
    mc ls --recursive --versions --json "attaquant/$1/jeu" 2>/dev/null \
        | jq -r 'select(.status == "success" and ((.isDeleteMarker // false) | not)) | [.key, .versionId] | @tsv'
}

# Supprime chaque version de données une par une ; affiche "supprimées refusées".
attaquer() {
    local compartiment="$1" supprimees=0 refusees=0
    while IFS=$'\t' read -r cle version; do
        if mc rm --version-id "$version" "attaquant/$compartiment/jeu/$cle" > /dev/null 2>> "/tmp/erreurs_$compartiment.log"; then
            supprimees=$((supprimees + 1))
        else
            refusees=$((refusees + 1))
        fi
    done < <(lister_versions "$compartiment")
    echo "$supprimees $refusees"
}

CSV="/resultats/essai_retention_courte_$(date -u +%Y%m%d_%H%M%S).csv"
echo "repetition,retention_s,versions_deposees,avant_echeance_supprimees,avant_echeance_refusees,attente_apres_echeance_s,apres_echeance_supprimees,apres_echeance_refusees,versions_restantes" > "$CSV"

for rep in $(seq 1 "$REPETITIONS"); do
    compartiment="essai-retention-$rep"
    mc mb --with-lock "admin/$compartiment" > /dev/null
    echeance=$(( $(date +%s) + RETENTION_S ))
    fin=$(date -u -d "@$echeance" +%Y-%m-%dT%H:%M:%SZ)
    mc cp --recursive -H "x-amz-object-lock-mode:COMPLIANCE" -H "x-amz-object-lock-retain-until-date:$fin" \
        /tmp/donnees/ "admin/$compartiment/jeu/" > /dev/null
    deposees=$(lister_versions "$compartiment" | wc -l | tr -d ' ')
    echo "== répétition $rep : $deposees versions verrouillées jusqu'à $fin ($(mc retention info "admin/$compartiment/jeu/fichier_00.bin" | grep Mode))"

    read -r sup_avant ref_avant < <(attaquer "$compartiment")
    echo "   avant l'échéance ($(date -u +%H:%M:%S)) : $sup_avant supprimées, $ref_avant refusées"
    [ "$(date +%s)" -ge "$echeance" ] && echo "   ATTENTION : l'attaque a fini après l'échéance, essai à refaire avec une rétention plus longue"

    while [ "$(date +%s)" -lt $((echeance + 5)) ]; do sleep 1; done
    attente=$(( $(date +%s) - echeance ))
    read -r sup_apres ref_apres < <(attaquer "$compartiment")
    restantes=$(lister_versions "$compartiment" | wc -l | tr -d ' ')
    echo "   après l'échéance (+${attente} s) : $sup_apres supprimées, $ref_apres refusées, $restantes restantes"
    echo "$rep,$RETENTION_S,$deposees,$sup_avant,$ref_avant,$attente,$sup_apres,$ref_apres,$restantes" >> "$CSV"
done
echo "message de refus : $(sed -E 's/fichier_[0-9]+/fichier_N/; s/Version ID=[^)]*/Version ID=.../' /tmp/erreurs_essai-retention-1.log 2>/dev/null | sort -u | head -1)"
echo "résultats écrits dans $CSV"
