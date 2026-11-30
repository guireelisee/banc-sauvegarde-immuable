# Banc d'essai : sauvegarde standard contre sauvegarde immuable

Ce dépôt contient le banc d'essai et les données du mémoire de master
*Immuabilité des sauvegardes cloud face aux rançongiciels : évaluation
expérimentale et bonnes pratiques* (Elisée A. Enoch GUIRE, master MISI,
IBAM, Université Joseph KI-ZERBO, 2026).

Le banc oppose, sur un stockage objet MinIO compatible S3, une sauvegarde
standard à une sauvegarde verrouillée par Object Lock en mode Compliance.
Une attaque simulée, menée avec les identifiants valides du compte de
sauvegarde, chiffre les données de production puis tente de supprimer
chaque version de la sauvegarde. L'orchestrateur restaure ensuite les
données, vérifie leur intégrité par SHA-256 et mesure la résistance, le
RTO, le RPO et le taux de perte de données.

## Architecture

Trois conteneurs Docker partagent un réseau interne sans accès à Internet
(`internal: true`) :

| Conteneur | Rôle |
|---|---|
| `minio` | stockage objet, avec deux compartiments, `sauvegarde-standard` (ni versioning ni verrou) et `sauvegarde-immuable` (versioning et rétention par défaut en mode Compliance) |
| `victime` | poste compromis, qui attend un signal puis lance l'attaque (`victime/attaque.sh`) avec le compte de sauvegarde |
| `orchestrateur` | génère les données, sauvegarde, déclenche l'attaque, restaure par point dans le temps et écrit les mesures en CSV |

Aucun port n'est publié sur le poste hôte.

## Environnement des mesures

| Élément | Version |
|---|---|
| Machine | Apple MacBook Pro, puce M4, 16 Go de mémoire, macOS |
| Docker | Docker Desktop, moteur 29.8.2, Docker Compose v5.5.1 |
| MinIO | RELEASE.2025-09-07T16-13-09Z |
| Client `mc` | RELEASE.2025-08-13T08-35-41Z |
| Orchestrateur | image `python:3.12-alpine` |
| Victime | image `alpine:3.24` |

Les images MinIO et `mc` sont épinglées par empreinte dans
`docker-compose.yml` et les Dockerfiles.

## Avertissements

- **Données de test uniquement.** En mode Compliance, aucune version
  verrouillée ne peut être supprimée par l'API avant la fin de sa
  rétention, pas même par le compte root. Chaque répétition verrouille
  environ 11 Gio. Entre deux lots, les scripts suppriment donc les volumes
  au niveau de Docker, hors API. N'utilisez jamais ces scripts sur un
  stockage réel.
- **Durée de rétention.** La campagne a tourné avec la rétention par
  défaut fixée dans `orchestrateur/provisionnement.py`, soit 15 jours
  (`RETENTION_JOURS = 15`). Le banc de démonstration qui a servi aux
  captures d'écran du mémoire (`essais/captures/banc_demo.sh`) la ramène à
  1 jour. La durée de rétention n'influe pas sur les mesures, puisque la
  plus longue exécution, sauvegarde comprise, a duré 725 s.
- **Scripts de lots écrits pour macOS.** `essais/lancer_lots_realiste.sh`
  utilise `caffeinate`, `df -g /System/Volumes/Data` et `fstrim` dans la
  machine virtuelle de Docker Desktop. Sur un autre système, ces lignes
  sont à adapter.
- **Espace disque.** Le script de lots exige 12 Gio libres par répétition,
  plus une marge de 30 Gio.

## Utilisation

Toutes les commandes se lancent depuis le dossier `experimentation`. Le
nom de ce dossier fixe celui du projet Docker, et donc celui des images
(`experimentation-orchestrateur`, `experimentation-victime`) que les
autres scripts réutilisent. Ne le renommez pas.

```bash
cd experimentation
cp .env.example .env          # puis remplacer les deux secrets
docker compose build
```

### Campagne du mémoire, sur jeu de données réaliste

```bash
bash essais/lancer_lots_realiste.sh 10 10 10   # un nombre de répétitions par lot
python3 analyser.py resultats/campagne_realiste/realiste-*.csv
```

Chaque répétition mesure les six combinaisons, deux configurations par
trois volumes (100 Mio, 1 Gio et 10 Gio). Le jeu de données est fictif et
généré sur place par `essais/generer_jeu_realiste.py`. En cas
d'interruption, la campagne reprend avec
`PREMIER_LOT=… GRAINE_DEPART=… bash essais/lancer_lots_realiste.sh …`.

`docker compose up` seul lance le protocole d'origine
(`orchestrateur/mesure.py`) sur des fichiers aléatoires de 1 Mio. Les
résultats du mémoire proviennent de la campagne sur jeu réaliste.

### Essais complémentaires

Les trois essais de l'hypothèse H2 sont dans `essais/` :

- `essai_modes_verrou.sh` compare les modes Governance et Compliance face
  à une demande de contournement ;
- `essai_retention_courte.sh` vérifie que le verrou se lève à son
  échéance, et seulement à son échéance ;
- `essai_separation_comptes.sh` compare trois comptes, root, de sauvegarde
  à droits étendus et de sauvegarde à droits limités.

La commande exacte de chaque essai figure en tête de son script.

### Démonstration

`bash demo/demo.sh` déroule une exécution pas à pas sur 20 fichiers de
1 Mio, avec des pauses entre les étapes. Les durées affichées ne sont pas
des mesures de RTO.

## Données publiées

`experimentation/resultats/` contient les données brutes du mémoire :

- `campagne_realiste/` : les onze CSV de la campagne du 22 au 25 novembre
  2026, un par lot, soit 100 répétitions et 600 exécutions. Une coupure
  de courant a interrompu la campagne le 24 novembre, après la
  soixante-cinquième répétition, d'où onze lots au lieu de dix ;
- `essai_modes_verrou_20261004_1308.txt`,
  `essai_retention_courte_20261027_081735.csv` et
  `essai_separation_comptes_20261027_103110.csv` : les trois essais
  complémentaires ;
- `mesures_annexes/debit_hachage_20261127.txt` : le débit des fonctions
  de hachage, qui a départagé SHA-256 et SHA3-256.

Colonnes principales des CSV de la campagne :

| Colonne | Contenu |
|---|---|
| `config`, `volume` | `standard` ou `immuable`, et `100M`, `1G` ou `10G` |
| `versions_donnees_supprimees`, `versions_donnees_refusees` | issue des suppressions de version tentées par l'attaque |
| `duree_sauvegarde_s`, `duree_attaque_s`, `duree_restauration_s` | durées des trois phases, en secondes |
| `rto_secondes` | durée entre le déclenchement de l'attaque et la fin de la restauration vérifiée, ou `restauration impossible` |
| `rpo_fin_sauvegarde_s` | écart entre la fin de la sauvegarde et l'attaque, retenu comme RPO dans le mémoire |
| `rpo_secondes` | calcul d'une première campagne, à partir de la date de la dernière version tronquée à la seconde, gardé pour comparaison |
| `taux_perte_donnees`, `integrite_verifiee` | part des fichiers manquants ou altérés et résultat de la vérification SHA-256 |
| `nb_fichiers`, `graine`, `lot` | taille du jeu, graine du générateur et numéro du lot |

`analyser.py` agrège ces CSV et retrouve le tableau des résultats du
mémoire, par exemple un RTO de 624,1 s ± 4,8 s à 10 Gio côté immuable.

## Licence

Code et données sous licence MIT, voir [LICENSE](LICENSE).
