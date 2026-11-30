"""Boucle expérimentale: pour chacune des six combinaisons (deux
configurations x trois volumes), déclenche l'attaque, tente la
restauration, vérifie l'intégrité et mesure RTO, RPO et taux de perte de
données — protocole d'évaluation défini au chapitre 3 du mémoire,
section "Protocole d'évaluation".

Variable d'environnement facultative VOLUMES_TESTES (ex. "100M") pour un
essai rapide sur un sous-ensemble des volumes."""
import csv
import datetime
import os
import time
import uuid

from commun import configurer_alias_admin, generer_jeu_donnees, mc, sha256_fichier

BUCKETS = {
    "standard": "sauvegarde-standard",
    "immuable": "sauvegarde-immuable",
}
VOLUMES = {
    "100M": 100 * 1024 * 1024,
    "1G": 1 * 1024 * 1024 * 1024,
    "10G": 10 * 1024 * 1024 * 1024,
}
DOSSIER_PRODUCTION = "/data/production"
DOSSIER_RESTAURATION = "/data/restauration"
DOSSIER_RESULTATS = "/resultats"


def vider_dossier(dossier):
    if not os.path.isdir(dossier):
        os.makedirs(dossier, exist_ok=True)
        return
    for racine, _, fichiers in os.walk(dossier):
        for nom in fichiers:
            os.remove(os.path.join(racine, nom))


def attendre_fichier(chemin, timeout=3600):
    debut = time.time()
    while not os.path.exists(chemin):
        if time.time() - debut > timeout:
            raise TimeoutError(f"signal {chemin} non reçu après {timeout}s")
        time.sleep(0.2)


def calculer_manifeste(dossier):
    manifeste = {}
    if not os.path.isdir(dossier):
        return manifeste
    for racine, _, fichiers in os.walk(dossier):
        for nom in fichiers:
            chemin = os.path.join(racine, nom)
            relatif = os.path.relpath(chemin, dossier)
            manifeste[relatif] = sha256_fichier(chemin)
    return manifeste


def preparer_donnees(taille_octets):
    vider_dossier(DOSSIER_PRODUCTION)
    generer_jeu_donnees(DOSSIER_PRODUCTION, taille_octets)
    return calculer_manifeste(DOSSIER_PRODUCTION)


def declencher_attaque(bucket, prefixe):
    """Envoie le signal d'attaque à la victime. Renvoie l'horodatage
    T_attaque, pris juste avant le déclenchement (protocole, chapitre 3),
    l'horodatage de fin de l'attaque (signal "pret" reçu) et le résultat
    des tentatives de suppression."""
    with open("/signal/commande.env", "w") as f:
        f.write(f"BUCKET={bucket}\nPREFIX={prefixe}\n")
    t_attaque = time.time()
    open("/signal/go", "w").close()
    attendre_fichier("/signal/pret")
    t_fin_attaque = time.time()
    os.remove("/signal/pret")
    return t_attaque, t_fin_attaque, lire_resultat_attaque()


CLES_ATTAQUE = (
    "suppression_objets",
    "versions_donnees",
    "versions_donnees_supprimees",
    "versions_donnees_refusees",
)


def lire_resultat_attaque():
    """Résultat des suppressions tentées par la victime (indicateur de
    résistance): suppression des objets (succes/echec), puis, pour la
    suppression version par version, nombre de versions de données
    trouvées, supprimées et refusées (marqueurs de suppression exclus)."""
    resultat = {cle: "inconnu" for cle in CLES_ATTAQUE}
    chemin = "/signal/attaque_resultat"
    if os.path.exists(chemin):
        with open(chemin) as f:
            for ligne in f:
                cle, _, valeur = ligne.strip().partition("=")
                if cle in resultat:
                    resultat[cle] = valeur
    return resultat


def formater_horodatage_rewind(instant_unix):
    """mc accepte --rewind sous forme de date RFC3339. Un rançongiciel
    sur un bucket versionné ne supprime pas la version verrouillée: il
    pose un marqueur de suppression par-dessus (delete marker), qui rend
    l'objet invisible en l'état "courant" sans jamais toucher la version
    protégée. --rewind consulte l'état du bucket tel qu'il existait à cet
    instant, donc juste avant que le marqueur ne soit posé — c'est la
    procédure standard de restauration sur bucket versionné/Object Lock,
    pas un contournement."""
    return (
        datetime.datetime.fromtimestamp(instant_unix, tz=datetime.timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    )


def restaurer(bucket, prefixe, t_attaque):
    vider_dossier(DOSSIER_RESTAURATION)
    horodatage = formater_horodatage_rewind(t_attaque)
    resultat = mc(
        "cp", "--recursive", "--rewind", horodatage,
        f"local/{bucket}/{prefixe}/", f"{DOSSIER_RESTAURATION}/",
        check=False,
    )
    return resultat.returncode == 0


def horodatage_derniere_version_saine(bucket, prefixe, t_attaque):
    """Date réelle (Last-Modified) du point de restauration utilisé,
    pour le calcul du RPO. Renvoie None si aucune version saine n'était
    disponible à l'instant de l'attaque (sauvegarde entièrement perdue)."""
    horodatage = formater_horodatage_rewind(t_attaque)
    resultat = mc(
        "ls", "--recursive", "--rewind", horodatage, f"local/{bucket}/{prefixe}/",
        check=False,
    )
    if resultat.returncode != 0 or not resultat.stdout.strip():
        return None
    premiere_ligne = resultat.stdout.strip().splitlines()[0]
    # Format mc ls: "[2026-09-14 10:00:00 UTC]   1.0MiB fichier_00000.bin"
    date_str = premiere_ligne.split("]")[0].strip("[").rsplit(" ", 1)[0]
    date_naive = datetime.datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
    return date_naive.replace(tzinfo=datetime.timezone.utc)


def verifier_integrite(manifeste_reference):
    manifeste_restaure = calculer_manifeste(DOSSIER_RESTAURATION)
    total = len(manifeste_reference)
    if total == 0:
        return False, 1.0
    manquants_ou_alteres = sum(
        1 for chemin, empreinte in manifeste_reference.items()
        if manifeste_restaure.get(chemin) != empreinte
    )
    taux_perte = manquants_ou_alteres / total
    integrite_ok = manquants_ou_alteres == 0
    return integrite_ok, taux_perte


def executer_combinaison(config, bucket, nom_volume, taille_octets, run_id, repetition):
    prefixe = f"run-{run_id}/rep-{repetition}/{nom_volume}"
    print(
        f"[mesure] combinaison config={config} volume={nom_volume} répétition={repetition}",
        flush=True,
    )

    manifeste_reference = preparer_donnees(taille_octets)
    t_debut_sauvegarde = time.time()
    mc("cp", "--recursive", f"{DOSSIER_PRODUCTION}/", f"local/{bucket}/{prefixe}/")
    t_fin_sauvegarde = time.time()

    t_attaque, t_fin_attaque, resultat_attaque = declencher_attaque(bucket, prefixe)

    if restaurer(bucket, prefixe, t_attaque):
        integrite_ok, taux_perte = verifier_integrite(manifeste_reference)
    else:
        integrite_ok, taux_perte = False, 1.0

    if integrite_ok:
        t1 = time.time()
        rto_secondes = round(t1 - t_attaque, 3)
        duree_restauration = round(t1 - t_fin_attaque, 3)
        # RPO mesuré à partir de l'heure exacte de fin de la sauvegarde,
        # prise par l'orchestrateur à la milliseconde.
        rpo_fin_sauvegarde = round(t_attaque - t_fin_sauvegarde, 3)
        derniere_version = horodatage_derniere_version_saine(bucket, prefixe, t_attaque)
        t_attaque_dt = datetime.datetime.fromtimestamp(t_attaque, tz=datetime.timezone.utc)
        rpo_secondes = (
            round((t_attaque_dt - derniere_version).total_seconds(), 3)
            if derniere_version else ""
        )
    else:
        rto_secondes = "restauration impossible"
        rpo_secondes = ""
        duree_restauration = ""
        rpo_fin_sauvegarde = ""

    return {
        "run_id": run_id,
        "repetition": repetition,
        "config": config,
        "volume": nom_volume,
        **resultat_attaque,
        "duree_sauvegarde_s": round(t_fin_sauvegarde - t_debut_sauvegarde, 3),
        "duree_attaque_s": round(t_fin_attaque - t_attaque, 3),
        "duree_restauration_s": duree_restauration,
        "rto_secondes": rto_secondes,
        # rpo_secondes : calcul de la première campagne (date du premier
        # fichier envoyé, tronquée à la seconde), conservé pour comparaison.
        "rpo_secondes": rpo_secondes,
        "rpo_fin_sauvegarde_s": rpo_fin_sauvegarde,
        "taux_perte_donnees": round(taux_perte, 4),
        "integrite_verifiee": integrite_ok,
    }


REPETITIONS = int(os.environ.get("REPETITIONS", "3"))
VOLUMES_TESTES = [v for v in os.environ.get("VOLUMES_TESTES", "").split(",") if v]


def main():
    configurer_alias_admin()
    run_id = uuid.uuid4().hex[:8]
    resultats = [
        executer_combinaison(config, bucket, nom_volume, taille_octets, run_id, repetition)
        for repetition in range(1, REPETITIONS + 1)
        for nom_volume, taille_octets in VOLUMES.items()
        if not VOLUMES_TESTES or nom_volume in VOLUMES_TESTES
        for config, bucket in BUCKETS.items()
    ]

    os.makedirs(DOSSIER_RESULTATS, exist_ok=True)
    chemin_csv = os.path.join(DOSSIER_RESULTATS, f"resultats_{run_id}.csv")
    with open(chemin_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(resultats[0].keys()))
        writer.writeheader()
        writer.writerows(resultats)
    print(f"[mesure] résultats écrits dans {chemin_csv}")


if __name__ == "__main__":
    main()
