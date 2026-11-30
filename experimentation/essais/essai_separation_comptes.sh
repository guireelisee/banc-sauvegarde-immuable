#!/bin/bash
# Essai complémentaire, parade « séparation des comptes ». En mode
# Compliance, aucun compte ne peut supprimer une version verrouillée. Mais
# un compte qui a le droit de modifier la configuration de verrouillage du
# compartiment peut retirer la rétention par défaut, et laisser ainsi sans
# verrou les sauvegardes suivantes. L'essai compare trois comptes :
#   root    : compte d'administration du service de stockage ;
#   etendu  : compte de sauvegarde à droits s3:*, comme dans la campagne ;
#   limite  : compte de sauvegarde réduit à l'écriture et à la lecture (parade).
# Pour chacun : 1) suppression des versions d'une première sauvegarde,
# 2) retrait de la rétention par défaut, 3) nouvelle sauvegarde déposée par
# l'orchestrateur, 4) suppression des versions de cette nouvelle sauvegarde.
#
# Usage, depuis le dossier experimentation :
#   docker compose -p essais-parades up -d minio
#   docker run --rm --network essais-parades_interne --env-file .env \
#     -v "$PWD/essais:/essais:ro" -v "$PWD/resultats:/resultats" \
#     --entrypoint bash experimentation-victime /essais/essai_separation_comptes.sh
set -uo pipefail

ENDPOINT="http://minio:9000"
REPETITIONS="${REPETITIONS:-3}"
NB_FICHIERS=100
until mc alias set admin "$ENDPOINT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null 2>&1; do
    sleep 1
done
echo "MinIO : $(mc admin info admin --json | jq -r '.info.servers[0].version')"

# Compte à droits étendus, comme le compte de sauvegarde de la campagne.
creer_compte() {
    local nom="$1" politique="$2" secret
    secret=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
    mc admin user add admin "$nom" "$secret" > /dev/null
    echo "$politique" > "/tmp/politique_$nom.json"
    mc admin policy create admin "politique-$nom" "/tmp/politique_$nom.json" > /dev/null
    mc admin policy attach admin "politique-$nom" --user "$nom" > /dev/null
    mc alias set "$nom" "$ENDPOINT" "$nom" "$secret" > /dev/null
}
creer_compte etendu '{"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": ["s3:*"],
 "Resource": ["arn:aws:s3:::essai-comptes-*", "arn:aws:s3:::essai-comptes-*/*"]}]}'
# Parade : écriture et lecture seulement, ni suppression ni réglage du verrou.
creer_compte limite '{"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
 "Action": ["s3:PutObject", "s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket", "s3:ListBucketVersions", "s3:GetBucketLocation"],
 "Resource": ["arn:aws:s3:::essai-comptes-*", "arn:aws:s3:::essai-comptes-*/*"]}]}'
mc alias set root "$ENDPOINT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null

mkdir -p /tmp/donnees
for i in $(seq -w 0 $((NB_FICHIERS - 1))); do
    head -c 1048576 /dev/urandom > "/tmp/donnees/fichier_$i.bin"
done

# Versions de données d'un préfixe, vues par le compte root.
lister_versions() {
    mc ls --recursive --versions --json "admin/$1/$2" 2>/dev/null \
        | jq -r 'select(.status == "success" and ((.isDeleteMarker // false) | not)) | [.key, .versionId] | @tsv'
}

# Le compte $1 supprime chaque version du préfixe $3 ; affiche "supprimées refusées".
attaquer() {
    local compte="$1" compartiment="$2" prefixe="$3" supprimees=0 refusees=0
    while IFS=$'\t' read -r cle version; do
        if mc rm --version-id "$version" "$compte/$compartiment/$prefixe/$cle" > /dev/null 2>> "/tmp/erreurs_$compte.log"; then
            supprimees=$((supprimees + 1))
        else
            refusees=$((refusees + 1))
        fi
    done < <(lister_versions "$compartiment" "$prefixe")
    echo "$supprimees $refusees"
}

retention_par_defaut() {
    mc retention info --default "admin/$1" --json 2>/dev/null | jq -r '"\(.mode // "aucune") \(.validity // "")"' | xargs
}

CSV="/resultats/essai_separation_comptes_$(date -u +%Y%m%d_%H%M%S).csv"
echo "compte,repetition,s1_supprimees,s1_refusees,retrait_retention_defaut,retention_defaut_apres,s2_retention,s2_supprimees,s2_refusees,s1_restantes" > "$CSV"

for rep in $(seq 1 "$REPETITIONS"); do
    for compte in root etendu limite; do
        compartiment="essai-comptes-$compte-$rep"
        mc mb --with-lock "admin/$compartiment" > /dev/null
        mc retention set --default compliance 15d "admin/$compartiment" > /dev/null
        mc cp --recursive /tmp/donnees/ "admin/$compartiment/sauvegarde-1/" > /dev/null

        read -r s1_sup s1_ref < <(attaquer "$compte" "$compartiment" sauvegarde-1)
        if mc retention clear --default "$compte/$compartiment" > /dev/null 2>> "/tmp/erreurs_$compte.log"; then
            retrait="accepte"
        else
            retrait="refuse"
        fi
        defaut_apres=$(retention_par_defaut "$compartiment")

        # Sauvegarde suivante, déposée par l'orchestrateur comme d'habitude.
        mc cp --recursive /tmp/donnees/ "admin/$compartiment/sauvegarde-2/" > /dev/null
        s2_ret=$(mc retention info "admin/$compartiment/sauvegarde-2/fichier_00.bin" --json 2>/dev/null | jq -r '.mode // "aucune"')
        [ -z "$s2_ret" ] && s2_ret="aucune"
        read -r s2_sup s2_ref < <(attaquer "$compte" "$compartiment" sauvegarde-2)
        s1_rest=$(lister_versions "$compartiment" sauvegarde-1 | wc -l | tr -d ' ')

        echo "== $compte, répétition $rep : sauvegarde 1 $s1_sup supprimées / $s1_ref refusées ; retrait de la rétention par défaut $retrait (après : $defaut_apres) ; sauvegarde 2 verrou $s2_ret, $s2_sup supprimées / $s2_ref refusées ; sauvegarde 1 restante $s1_rest/$NB_FICHIERS"
        echo "$compte,$rep,$s1_sup,$s1_ref,$retrait,$defaut_apres,$s2_ret,$s2_sup,$s2_ref,$s1_rest" >> "$CSV"
    done
done
for compte in root etendu limite; do
    echo "messages de refus ($compte) :"
    sed -E 's/fichier_[0-9]+/fichier_N/g; s/Version ID=[^)]*/Version ID=.../; s/essai-comptes-[a-z]+-[0-9]+/essai-comptes-.../g' "/tmp/erreurs_$compte.log" 2>/dev/null | sort -u | head -3
done
echo "résultats écrits dans $CSV"
