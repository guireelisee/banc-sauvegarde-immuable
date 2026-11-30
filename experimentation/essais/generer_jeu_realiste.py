"""Génère un jeu de données « réaliste » pour l'essai complémentaire :
des fichiers de types et de tailles variés (documents, tableurs, PDF,
images, base SQLite, archives, gros fichiers binaires), rangés dans une
arborescence de service. Tout le contenu est fictif et généré sur place,
aucune donnée réelle ni personnelle n'est utilisée.

Bibliothèque standard uniquement, pour tourner dans l'image
python:3.12-alpine de l'orchestrateur sans paquet supplémentaire.

Usage : python generer_jeu_realiste.py DOSSIER TAILLE_MIO [GRAINE]
"""
import csv
import io
import json
import os
import random
import sqlite3
import struct
import sys
import zipfile
import zlib

MIO = 1024 * 1024
KIO = 1024

DOSSIERS = ["direction", "comptabilite", "technique", "commun"]
MOTS = ("sauvegarde rapport budget projet réunion contrat facture service "
        "client fournisseur livraison inventaire maintenance serveur réseau "
        "procédure sécurité audit planning trimestre bilan analyse mission").split()

# Part du volume total attribuée à chaque type, et plage de taille d'un fichier.
# Ces proportions sont une hypothèse de travail, pas une mesure.
PROFIL = [
    ("txt",    0.03, (2 * KIO, 40 * KIO)),
    ("csv",    0.06, (50 * KIO, 2 * MIO)),
    ("json",   0.04, (10 * KIO, 500 * KIO)),
    ("pdf",    0.10, (30 * KIO, 1 * MIO)),
    ("docx",   0.05, (15 * KIO, 200 * KIO)),
    ("xlsx",   0.06, (20 * KIO, 500 * KIO)),
    ("png",    0.16, (100 * KIO, 3 * MIO)),
    ("sqlite", 0.12, (2 * MIO, 8 * MIO)),
    ("zip",    0.10, (1 * MIO, 5 * MIO)),
    ("bin",    0.28, (8 * MIO, 20 * MIO)),
]


def phrase(r, n=12):
    return " ".join(r.choice(MOTS) for _ in range(n)).capitalize() + "."


def texte(r, taille):
    lignes, total = [], 0
    while total < taille:
        l = phrase(r, r.randint(8, 18))
        lignes.append(l)
        total += len(l.encode()) + 1
    return "\n".join(lignes)


def ecrire_txt(chemin, taille, r):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte(r, taille))


def ecrire_csv(chemin, taille, r):
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["reference", "date", "libelle", "quantite", "montant_fcfa"])
        i = 0
        while f.tell() < taille:
            i += 1
            w.writerow([f"REF-{i:06d}", f"2026-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}",
                        r.choice(MOTS), r.randint(1, 500), r.randint(1_000, 5_000_000)])


def ecrire_json(chemin, taille, r):
    with open(chemin, "w", encoding="utf-8") as f:
        while f.tell() < taille:
            evt = {"horodatage": f"2026-10-{r.randint(1, 26):02d}T{r.randint(0, 23):02d}:{r.randint(0, 59):02d}:00Z",
                   "niveau": r.choice(["INFO", "WARN", "ERROR"]),
                   "service": r.choice(["web", "api", "base", "sauvegarde"]),
                   "message": phrase(r, 8)}
            f.write(json.dumps(evt, ensure_ascii=False) + "\n")


def ecrire_pdf(chemin, taille, r):
    """PDF minimal valide : pages de texte, police standard Helvetica."""
    pages, total = [], 0
    while total < taille:
        lignes = [phrase(r, 10) for _ in range(45)]
        corps = "BT /F1 10 Tf 50 800 Td 14 TL " + " ".join(
            "(" + l.replace("(", "").replace(")", "") + ") '" for l in lignes) + " ET"
        pages.append(corps.encode("cp1252", "replace"))
        total += len(pages[-1])
    objets = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
              b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for corps in pages:
        n_page, n_flux = len(objets) + 1, len(objets) + 2
        kids.append(f"{n_page} 0 R")
        objets.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                      f"/Resources << /Font << /F1 3 0 R >> >> /Contents {n_flux} 0 R >>".encode())
        objets.append(b"<< /Length " + str(len(corps)).encode() + b" >>\nstream\n" + corps + b"\nendstream")
    objets[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for i, o in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode())
    for p in positions:
        sortie.write(f"{p:010d} 00000 n \n".encode())
    sortie.write(f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    with open(chemin, "wb") as f:
        f.write(sortie.getvalue())


def xml_echappe(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ecrire_docx(chemin, taille, r):
    paragraphes = "".join(f"<w:p><w:r><w:t>{xml_echappe(phrase(r, 14))}</w:t></w:r></w:p>"
                          for _ in range(max(1, taille // 60)))
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{paragraphes}</w:body></w:document>")


def ecrire_xlsx(chemin, taille, r):
    lignes = []
    for i in range(1, max(2, taille // 40)):
        lignes.append(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>{r.choice(MOTS)}</t></is></c>'
                      f'<c r="B{i}"><v>{r.randint(1, 500)}</v></c><c r="C{i}"><v>{r.randint(1_000, 5_000_000)}</v></c></row>')
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Feuille1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   f"<sheetData>{''.join(lignes)}</sheetData></worksheet>")


def ecrire_png(chemin, taille, r):
    """Image RVB : dégradé et bruit, à peu près autant d'octets que la taille visée."""
    cote = max(16, int((taille / 3) ** 0.5))
    brut = bytearray()
    for y in range(cote):
        brut.append(0)  # filtre PNG « aucun » en tête de ligne
        if r.random() < 0.7:
            brut += os.urandom(cote * 3)
        else:
            brut += bytes(v for x in range(cote) for v in (x * 255 // cote, y * 255 // cote, 128))

    def bloc(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(chemin, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", cote, cote, 8, 2, 0, 0, 0))
                + bloc(b"IDAT", zlib.compress(bytes(brut), 6)) + bloc(b"IEND", b""))


def ecrire_sqlite(chemin, taille, r):
    con = sqlite3.connect(chemin)
    con.execute("CREATE TABLE factures (id INTEGER PRIMARY KEY, reference TEXT, date TEXT, libelle TEXT, montant INTEGER, piece BLOB)")
    i = 0
    while os.path.getsize(chemin) < taille:
        lot = [(f"FAC-{i + k:07d}", f"2026-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}", phrase(r, 6),
                r.randint(1_000, 5_000_000), os.urandom(r.randint(200, 2000))) for k in range(500)]
        con.executemany("INSERT INTO factures (reference, date, libelle, montant, piece) VALUES (?,?,?,?,?)", lot)
        con.commit()
        i += 500
    con.close()


def ecrire_zip(chemin, taille, r):
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        k, ecrit = 0, 0
        while ecrit < taille:
            k += 1
            z.writestr(f"rapport_{k:03d}.txt", texte(r, 20 * KIO))
            z.writestr(f"annexe_{k:03d}.bin", os.urandom(200 * KIO))
            ecrit = sum(i.compress_size for i in z.infolist())


def ecrire_bin(chemin, taille, r):
    with open(chemin, "wb") as f:
        reste = taille
        while reste > 0:
            n = min(reste, MIO)
            f.write(os.urandom(n))
            reste -= n


ECRIVAINS = {"txt": ecrire_txt, "csv": ecrire_csv, "json": ecrire_json, "pdf": ecrire_pdf,
             "docx": ecrire_docx, "xlsx": ecrire_xlsx, "png": ecrire_png, "sqlite": ecrire_sqlite,
             "zip": ecrire_zip, "bin": ecrire_bin}


def generer_jeu_realiste(dossier, taille_octets, graine=2026):
    r = random.Random(graine)
    os.makedirs(dossier, exist_ok=True)
    for d in DOSSIERS:
        os.makedirs(os.path.join(dossier, d), exist_ok=True)
    for ext, part, (mini, maxi) in PROFIL:
        budget, k = part * taille_octets, 0
        while budget > 0:
            k += 1
            t = min(int(r.uniform(mini, maxi)), max(int(budget), mini))
            chemin = os.path.join(dossier, r.choice(DOSSIERS), f"{ext}_{k:04d}.{ext}")
            ECRIVAINS[ext](chemin, t, r)
            budget -= os.path.getsize(chemin)


if __name__ == "__main__":
    generer_jeu_realiste(sys.argv[1], int(float(sys.argv[2]) * MIO), int(sys.argv[3]) if len(sys.argv) > 3 else 2026)
