"""Provisionnement one-shot de l'environnement MinIO: les deux buckets
comparés (standard, immuable) et l'utilisateur représentant le
"service de sauvegarde", dont les identifiants sont ceux que l'attaquant
est supposé déjà détenir (hypothèse de départ du protocole, section
chapitre 3, "Architecture de la solution")."""
import os

from commun import configurer_alias_admin, mc

BUCKET_STANDARD = "sauvegarde-standard"
BUCKET_IMMUABLE = "sauvegarde-immuable"
RETENTION_JOURS = 15


def creer_buckets():
    # Bucket standard: permissions IAM classiques, aucun verrou.
    mc("mb", f"local/{BUCKET_STANDARD}", check=False)

    # Bucket immuable: Object Lock activé à la création. Chez MinIO comme
    # chez AWS S3, le versioning doit être actif avant l'activation du
    # verrou: --with-lock active les deux atomiquement à la création du
    # bucket, ce qui évite l'échec silencieux décrit dans le protocole.
    mc("mb", f"local/{BUCKET_IMMUABLE}", "--with-lock", check=False)
    mc(
        "retention", "set", "--default", "compliance", f"{RETENTION_JOURS}d",
        f"local/{BUCKET_IMMUABLE}",
    )


def creer_utilisateur_service_sauvegarde():
    access_key = os.environ["SAUVEGARDE_ACCESS_KEY"]
    secret_key = os.environ["SAUVEGARDE_SECRET_KEY"]
    mc("admin", "user", "add", "local", access_key, secret_key, check=False)

    # Droits étendus (pas seulement lecture/écriture, mais suppression
    # comprise) sur les deux buckets: c'est précisément ce niveau
    # d'accès, une fois compromis, que teste H1/H2 — pas un compte à
    # droits restreints qui rendrait le scénario trivial.
    politique = f"""{{
  "Version": "2012-10-17",
  "Statement": [
    {{
      "Effect": "Allow",
      "Action": ["s3:*"],
      "Resource": [
        "arn:aws:s3:::{BUCKET_STANDARD}",
        "arn:aws:s3:::{BUCKET_STANDARD}/*",
        "arn:aws:s3:::{BUCKET_IMMUABLE}",
        "arn:aws:s3:::{BUCKET_IMMUABLE}/*"
      ]
    }}
  ]
}}"""
    chemin_politique = "/tmp/politique_service_sauvegarde.json"
    with open(chemin_politique, "w") as f:
        f.write(politique)

    mc("admin", "policy", "create", "local", "service-sauvegarde", chemin_politique, check=False)
    mc("admin", "policy", "attach", "local", "service-sauvegarde", "--user", access_key, check=False)


if __name__ == "__main__":
    configurer_alias_admin()
    creer_buckets()
    creer_utilisateur_service_sauvegarde()
    print("[provisionnement] buckets et utilisateur du service de sauvegarde prêts")
