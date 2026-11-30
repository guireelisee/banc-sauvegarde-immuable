"""Campagne sur jeu de données réaliste : le protocole de la campagne
finale (mesure.py, réutilisé tel quel) appliqué aux trois volumes
(100 Mio, 1 Gio, 10 Gio) et aux deux compartiments, avec le jeu
réaliste de generer_jeu_realiste.py au lieu des fichiers de 1 Mio.

Seul le générateur de données change. Pour une répétition et un volume
donnés, les deux compartiments reçoivent un jeu de même structure (même
graine, donc mêmes noms, tailles, textes et nombres). Les octets
aléatoires (images, bases, archives, binaires) viennent de os.urandom
et ne sont pas reproduits par la graine. La graine change d'une
répétition à l'autre, et d'un lot à l'autre grâce à GRAINE_DEPART.

Chaque ligne est écrite dans le CSV dès que la combinaison est mesurée,
pour ne rien perdre si un lot s'interrompt.

Usage, dans le conteneur orchestrateur, après provisionnement.py :
    python /essais/campagne_realiste.py
Variables d'environnement facultatives :
    REPETITIONS     nombre de répétitions du lot (3 par défaut)
    VOLUMES_TESTES  sous-ensemble des volumes, ex. "100M,1G" (tous par défaut)
    GRAINE_DEPART   graine de la première répétition du lot (2026 par défaut)
    LOT             numéro du lot, recopié dans le CSV (1 par défaut)"""
import csv
import os
import sys
import uuid

sys.path.insert(0, "/app")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mesure  # noqa: E402
from commun import configurer_alias_admin  # noqa: E402
from generer_jeu_realiste import generer_jeu_realiste  # noqa: E402

REPETITIONS = int(os.environ.get("REPETITIONS", "3"))
VOLUMES_TESTES = [v for v in os.environ.get("VOLUMES_TESTES", "").split(",") if v]
GRAINE_DEPART = int(os.environ.get("GRAINE_DEPART", "2026"))
LOT = int(os.environ.get("LOT", "1"))
DOSSIER = os.path.join(mesure.DOSSIER_RESULTATS, "campagne_realiste")


def compter_fichiers(dossier):
    return sum(len(f) for _, _, f in os.walk(dossier))


def main():
    configurer_alias_admin()
    run_id = "realiste-" + uuid.uuid4().hex[:8]
    os.makedirs(DOSSIER, exist_ok=True)
    chemin = os.path.join(DOSSIER, f"{run_id}.csv")
    print(f"[campagne] lot {LOT}, {REPETITIONS} répétitions, graine de départ "
          f"{GRAINE_DEPART}, résultats dans {chemin}", flush=True)

    with open(chemin, "w", newline="") as f:
        writer = None
        for repetition in range(1, REPETITIONS + 1):
            graine = GRAINE_DEPART + repetition - 1
            mesure.generer_jeu_donnees = lambda d, t, g=graine: generer_jeu_realiste(d, t, g)
            for nom_volume, taille_octets in mesure.VOLUMES.items():
                if VOLUMES_TESTES and nom_volume not in VOLUMES_TESTES:
                    continue
                for config, bucket in mesure.BUCKETS.items():
                    ligne = mesure.executer_combinaison(
                        config, bucket, nom_volume, taille_octets, run_id, repetition)
                    # Même nombre de fichiers avant et après chiffrement (un .locked par fichier).
                    ligne["nb_fichiers"] = compter_fichiers(mesure.DOSSIER_PRODUCTION)
                    ligne["jeu_donnees"] = "realiste"
                    ligne["graine"] = graine
                    ligne["lot"] = LOT
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(ligne.keys()))
                        writer.writeheader()
                    writer.writerow(ligne)
                    f.flush()
                    print(f"[campagne] rép. {repetition} {nom_volume} {config} : "
                          f"{ligne['nb_fichiers']} fichiers, RTO {ligne['rto_secondes']} s, "
                          f"attaque {ligne['duree_attaque_s']} s, "
                          f"restauration {ligne['duree_restauration_s']} s, "
                          f"intègre {ligne['integrite_verifiee']}", flush=True)
    print(f"[campagne] résultats écrits dans {chemin}", flush=True)


if __name__ == "__main__":
    main()
