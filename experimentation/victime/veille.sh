#!/bin/bash
# Attend le signal de l'orchestrateur (fichier /signal/go) puis déclenche
# l'attaque. Le déclenchement par fichier sur volume partagé est un choix
# d'implémentation simple : il évite d'exposer un service réseau
# supplémentaire dans un environnement dont le seul rôle est de mesurer
# la résistance des sauvegardes, pas la robustesse d'un canal de contrôle.
set -euo pipefail

echo "[veille] configuration de l'alias mc avec les identifiants du service de sauvegarde"
until mc alias set local "http://${MINIO_ENDPOINT}" "${SAUVEGARDE_ACCESS_KEY}" "${SAUVEGARDE_SECRET_KEY}" > /dev/null 2>&1; do
    sleep 1
done
echo "[veille] alias configuré, en attente de commandes"

while true; do
    if [ -f /signal/go ]; then
        # shellcheck disable=SC1091
        source /signal/commande.env
        rm -f /signal/go
        bash /usr/local/bin/attaque.sh "$BUCKET" "$PREFIX"
        touch /signal/pret
    fi
    sleep 0.2
done
