"""Échantillons de pièces pour les tests de lecture : PDF minimaux écrits à
la main (aucune bibliothèque d'écriture PDF en dépendance) et bandes MRZ aux
clés de contrôle justes. Toutes les identités sont inventées."""

import io
from datetime import date

from app.services.lecture_pieces import mrz as mod_mrz

AUJOURDHUI = date(2026, 8, 17)


def _flux_texte(lignes: list[str]) -> bytes:
    """Le flux de contenu d'une page : une ligne de texte par entrée.

    Chaque ligne est positionnée par sa propre matrice de texte, sinon
    pdfplumber les recolle en une seule et aucun bloc d'adresse ne se lit.
    """
    corps = "BT /F1 10 Tf\n"
    hauteur = 760
    for ligne in lignes:
        echappe = ligne.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        corps += f"1 0 0 1 40 {hauteur} Tm ({echappe}) Tj\n"
        hauteur -= 16
    corps += "ET"
    return corps.encode("latin-1")


def _pdf_pages(pages: list[list[str]]) -> bytes:
    """PDF minimal de N pages, une ligne de texte par entrée de page.

    `WinAnsiEncoding` : sans lui, les accents d'une facture ressortent faux.
    Une carte d'identité scannée recto-verso est un PDF de deux pages.
    """
    police = 3 + 2 * len(pages)
    enfants = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{enfants}] /Count {len(pages)} >>".encode(),
    ]
    for numero, lignes in enumerate(pages):
        flux = _flux_texte(lignes)
        objets.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents "
            f"{4 + 2 * numero} 0 R /Resources << /Font << /F1 {police} 0 R >> "
            f">> >>".encode()
        )
        objets.append(
            b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux
            + b"\nendstream"
        )
    objets.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>"
    )
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n")
    xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n")
    for position in positions:
        sortie.write(f"{position:010d} 00000 n \n".encode())
    sortie.write(
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF".encode()
    )
    return sortie.getvalue()


def _pdf(lignes: list[str]) -> bytes:
    """PDF d'UNE page portant une ligne de texte par entrée."""
    return _pdf_pages([lignes])


def _pdf_sans_texte() -> bytes:
    """PDF valide d'une page vide : aucune couche texte à lire (scan)."""
    return _pdf([])


def _cle(champ: str) -> str:
    return str(mod_mrz.cle_controle(champ))


def mrz_td1(
    nom: str = "MERCIER",
    prenoms: str = "JULIEN",
    naissance: str = "870214",
    expiration: str = "300214",
    numero: str = "D4A2B7C91",
    sexe: str = "M",
    code: str = "ID",
) -> str:
    """MRZ de CNI française (TD1, 3 x 30) avec toutes ses clés justes."""
    ligne1 = f"{code}FRA{numero}{_cle(numero)}".ljust(30, "<")
    debut2 = (
        f"{naissance}{_cle(naissance)}{sexe}{expiration}{_cle(expiration)}FRA"
    ).ljust(29, "<")
    composite = ligne1[5:30] + debut2[0:7] + debut2[8:15] + debut2[18:29]
    ligne2 = debut2 + _cle(composite)
    ligne3 = f"{nom}<<{prenoms.replace(' ', '<')}".ljust(30, "<")[:30]
    return "\n".join([ligne1, ligne2, ligne3])


def mrz_td3(
    nom: str = "ROUX",
    prenoms: str = "CAMILLE",
    naissance: str = "790903",
    expiration: str = "310903",
    numero: str = "18AB45678",
    sexe: str = "F",
) -> str:
    """MRZ de passeport (TD3, 2 x 44) avec toutes ses clés justes."""
    ligne1 = f"P<FRA{nom}<<{prenoms.replace(' ', '<')}".ljust(44, "<")[:44]
    debut2 = (
        f"{numero}{_cle(numero)}FRA{naissance}{_cle(naissance)}{sexe}"
        f"{expiration}{_cle(expiration)}" + "<" * 14 + "0"
    )
    composite = debut2[0:10] + debut2[13:20] + debut2[21:43]
    return "\n".join([ligne1, debut2 + _cle(composite)])


def _pdf_cni(expiration: str = "300214") -> bytes:
    """Une carte d'identité scannée : DEUX pages, recto puis verso. La MRZ est
    en seconde page, comme sur une vraie carte au format 2021."""
    return _pdf_pages(
        [
            ["REPUBLIQUE FRANCAISE", "CARTE NATIONALE D'IDENTITE"],
            mrz_td1(expiration=expiration).split("\n"),
        ]
    )


# Une quittance de loyer au nom du client, émise par un bailleur inventé. Elle
# se lit sans émetteur connu (la nature « quittance » suffit) : aucune
# entreprise réelle dans les échantillons.
QUITTANCE_LOYER = [
    "QUITTANCE DE LOYER",
    "Date de la quittance : 12/06/2026",
    "Bailleur : SCI Les Tilleuls",
    "Locataire",
    "Monsieur Julien MERCIER",
    "42 rue de la Republique",
    "69002 LYON",
    "Loyer : 650,00 EUR",
]


def quittance(date_quittance: str = "12/06/2026", locataire: str = "Monsieur Julien MERCIER",
              voie: str = "42 rue de la Republique", ville: str = "69002 LYON") -> list[str]:
    """La quittance de loyer, ses champs au choix du test."""
    return [
        "QUITTANCE DE LOYER",
        f"Date de la quittance : {date_quittance}",
        "Bailleur : SCI Les Tilleuls",
        "Locataire",
        locataire,
        voie,
        ville,
        "Loyer : 650,00 EUR",
    ]
