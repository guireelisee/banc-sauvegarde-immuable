"""Agrège les CSV de la campagne finale (deux configurations, attaque
version par version) et produit, pour chaque configuration et chaque
volume : nombre d'exécutions, résistance, et pour les durées la moyenne,
l'écart-type, l'intervalle de confiance à 95 % (loi de Student), le
minimum et le maximum.

Usage : python3 analyser.py resultats/resultats_A.csv resultats/resultats_B.csv ...
Écrit resultats/synthese_campagne.csv (ou le fichier désigné par la variable
d'environnement SYNTHESE) et affiche un résumé."""
import csv
import math
import os
import statistics
import sys

CONFIGS = ["standard", "immuable"]
VOLUMES = ["100M", "1G", "10G"]
DUREES = ["duree_sauvegarde_s", "duree_attaque_s", "duree_restauration_s", "rto_secondes", "rpo_fin_sauvegarde_s"]


def quantile_normal(p):
    """Quantile de la loi normale centrée réduite (approximation d'Acklam)."""
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    if p > 0.5:
        return -quantile_normal(1 - p)
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def quantile_student(p, ddl):
    """Quantile de la loi de Student (développement de Cornish-Fisher),
    précis à 10^-3 près dès 10 degrés de liberté."""
    z = quantile_normal(p)
    return (
        z
        + (z**3 + z) / (4 * ddl)
        + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * ddl**2)
        + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * ddl**3)
    )


def resumer(valeurs):
    n = len(valeurs)
    moyenne = statistics.mean(valeurs)
    ecart_type = statistics.stdev(valeurs) if n > 1 else 0.0
    demi_ic = quantile_student(0.975, n - 1) * ecart_type / math.sqrt(n) if n > 1 else 0.0
    return moyenne, ecart_type, demi_ic, min(valeurs), max(valeurs)


def main(fichiers):
    lignes = []
    for fichier in fichiers:
        with open(fichier) as f:
            lignes.extend(csv.DictReader(f))

    synthese = []
    for config in CONFIGS:
        for volume in VOLUMES:
            groupe = [l for l in lignes if l["config"] == config and l["volume"] == volume]
            if not groupe:
                continue
            ligne = {
                "config": config,
                "volume": volume,
                "executions": len(groupe),
                "restaurations_integres": sum(l["integrite_verifiee"] == "True" for l in groupe),
                "versions_donnees": sum(int(l["versions_donnees"]) for l in groupe),
                "versions_donnees_supprimees": sum(int(l["versions_donnees_supprimees"]) for l in groupe),
                "versions_donnees_refusees": sum(int(l["versions_donnees_refusees"]) for l in groupe),
                "perte_moyenne": statistics.mean(float(l["taux_perte_donnees"]) for l in groupe),
            }
            for duree in DUREES:
                valeurs = [float(l[duree]) for l in groupe if l[duree] not in ("", "restauration impossible")]
                if valeurs:
                    moyenne, ecart_type, demi_ic, mini, maxi = resumer(valeurs)
                    ligne.update({
                        f"{duree}_moyenne": round(moyenne, 3),
                        f"{duree}_ecart_type": round(ecart_type, 3),
                        f"{duree}_ic95": round(demi_ic, 3),
                        f"{duree}_min": round(mini, 3),
                        f"{duree}_max": round(maxi, 3),
                    })
            synthese.append(ligne)

    champs = []
    for ligne in synthese:
        champs.extend(k for k in ligne if k not in champs)
    with open(os.environ.get("SYNTHESE", "resultats/synthese_campagne.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=champs)
        writer.writeheader()
        writer.writerows(synthese)

    for l in synthese:
        texte = (
            f"{l['config']:<10} {l['volume']:>4}  n={l['executions']:<3} "
            f"intègres {l['restaurations_integres']}/{l['executions']}  "
            f"versions supprimées {l['versions_donnees_supprimees']}, refusées {l['versions_donnees_refusees']}"
        )
        if "rto_secondes_moyenne" in l:
            texte += (
                f"\n{'':16}RTO {l['rto_secondes_moyenne']} s ± {l['rto_secondes_ic95']} "
                f"(écart-type {l['rto_secondes_ecart_type']}, {l['rto_secondes_min']} à {l['rto_secondes_max']})"
                f"  attaque {l['duree_attaque_s_moyenne']} s ± {l['duree_attaque_s_ic95']}"
                f"  restauration {l['duree_restauration_s_moyenne']} s ± {l['duree_restauration_s_ic95']}"
                f"  RPO {l['rpo_fin_sauvegarde_s_moyenne']} s"
            )
        print(texte)


if __name__ == "__main__":
    main(sys.argv[1:])
