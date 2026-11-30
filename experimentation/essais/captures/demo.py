"""Déroulé pas à pas d'une combinaison du banc, pour les captures d'écran
du mémoire. Mêmes fonctions que la campagne (mesure.py, réutilisé tel
quel), mais chaque étape est lancée à part, pour pouvoir photographier
l'état du banc entre deux étapes. Aucune mesure n'est enregistrée dans
les résultats de la campagne.

Usage, dans le conteneur orchestrateur, après provisionnement.py :
    python /essais/captures/demo.py preparer      jeu réaliste de 100 Mio
    python /essais/captures/demo.py sauvegarder   copie dans les deux compartiments
    python /essais/captures/demo.py attaquer immuable|standard
    python /essais/captures/demo.py restaurer immuable|standard

Le manifeste SHA-256 et l'heure de chaque attaque sont gardés dans
/resultats/captures/etat.json, sur le poste hôte, hors de portée du
conteneur victime, comme le manifeste de la campagne."""
import json
import os
import sys
import time

sys.path.insert(0, "/app")
sys.path.insert(0, "/essais")

import mesure  # noqa: E402
from commun import configurer_alias_admin  # noqa: E402
from generer_jeu_realiste import generer_jeu_realiste  # noqa: E402

PREFIXE = "demo"
TAILLE = mesure.VOLUMES["100M"]
GRAINE = 2026
ETAT = "/resultats/captures/etat.json"


def lire_etat():
    if os.path.exists(ETAT):
        with open(ETAT) as f:
            return json.load(f)
    return {}


def ecrire_etat(etat):
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    with open(ETAT, "w") as f:
        json.dump(etat, f)


def preparer():
    mesure.vider_dossier(mesure.DOSSIER_PRODUCTION)
    generer_jeu_realiste(mesure.DOSSIER_PRODUCTION, TAILLE, GRAINE)
    manifeste = mesure.calculer_manifeste(mesure.DOSSIER_PRODUCTION)
    ecrire_etat({"manifeste": manifeste})
    print(f"[demo] {len(manifeste)} fichiers générés dans {mesure.DOSSIER_PRODUCTION}, "
          f"manifeste SHA-256 enregistré hors de la victime")


def sauvegarder():
    for config, bucket in mesure.BUCKETS.items():
        debut = time.time()
        mesure.mc("cp", "--recursive", f"{mesure.DOSSIER_PRODUCTION}/",
                  f"local/{bucket}/{PREFIXE}/")
        print(f"[demo] sauvegarde {config} vers {bucket}/{PREFIXE} : "
              f"{time.time() - debut:.3f} s")


def attaquer(config):
    bucket = mesure.BUCKETS[config]
    etat = lire_etat()
    t_attaque, t_fin, resultat = mesure.declencher_attaque(bucket, PREFIXE)
    etat[f"t_attaque_{config}"] = t_attaque
    ecrire_etat(etat)
    print(f"[demo] attaque sur {bucket}/{PREFIXE} : {t_fin - t_attaque:.3f} s")
    for cle, valeur in resultat.items():
        print(f"[demo]   {cle} = {valeur}")


def restaurer(config):
    bucket = mesure.BUCKETS[config]
    etat = lire_etat()
    t_attaque = etat[f"t_attaque_{config}"]
    debut = time.time()
    if mesure.restaurer(bucket, PREFIXE, t_attaque):
        integre, perte = mesure.verifier_integrite(etat["manifeste"])
    else:
        integre, perte = False, 1.0
    print(f"[demo] restauration depuis {bucket}/{PREFIXE} : {time.time() - debut:.3f} s")
    print(f"[demo] fichiers restaurés : "
          f"{len(mesure.calculer_manifeste(mesure.DOSSIER_RESTAURATION))} "
          f"sur {len(etat['manifeste'])}")
    print(f"[demo] intégrité vérifiée : {integre}, taux de perte : {perte:.0%}")


def main():
    configurer_alias_admin()
    etape, args = sys.argv[1], sys.argv[2:]
    {"preparer": preparer, "sauvegarder": sauvegarder,
     "attaquer": attaquer, "restaurer": restaurer}[etape](*args)


if __name__ == "__main__":
    main()
