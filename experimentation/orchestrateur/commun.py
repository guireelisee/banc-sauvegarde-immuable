import hashlib
import os
import subprocess

MINIO_ALIAS = "local"
MINIO_ENDPOINT = os.environ["MINIO_ENDPOINT"]


def mc(*args, check=True):
    """Exécute une commande mc et retourne le CompletedProcess."""
    resultat = subprocess.run(["mc", *args], capture_output=True, text=True)
    if check and resultat.returncode != 0:
        raise RuntimeError(f"mc {' '.join(args)} a échoué : {resultat.stderr}")
    return resultat


def configurer_alias_admin():
    """Alias mc de l'orchestrateur, avec le compte root MinIO — utilisé
    pour le provisionnement et pour les opérations légitimes de sauvegarde
    et de restauration. L'attaquant (conteneur victime) utilise un alias
    distinct, avec les identifiants du service de sauvegarde uniquement."""
    mc(
        "alias", "set", MINIO_ALIAS, f"http://{MINIO_ENDPOINT}",
        os.environ["MINIO_ROOT_USER"], os.environ["MINIO_ROOT_PASSWORD"],
    )


def sha256_fichier(chemin, taille_bloc=1024 * 1024):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(taille_bloc), b""):
            h.update(bloc)
    return h.hexdigest()


def generer_jeu_donnees(dossier, taille_octets, taille_fichier=1024 * 1024):
    """Génère des fichiers de contenu aléatoire jusqu'à atteindre taille_octets."""
    os.makedirs(dossier, exist_ok=True)
    ecrit = 0
    index = 0
    while ecrit < taille_octets:
        taille = min(taille_fichier, taille_octets - ecrit)
        chemin = os.path.join(dossier, f"fichier_{index:05d}.bin")
        with open(chemin, "wb") as f:
            f.write(os.urandom(taille))
        ecrit += taille
        index += 1
