"""Les mentions obligatoires du cabinet sur un document : dénomination,
forme, SIREN et RCS, siège, coordonnées, code NAF, « Immatriculé à
l'ORIAS n° X, www.orias.fr » et la catégorie d'inscription.

Un seul endroit pour les composer : le DER les imprime en pied de chaque
feuille, les autres composeurs (bilan, lettre de mission, LCB-FT) les
reprennent.
L'immatriculation est celle du cabinet, courtier en propre.

Le module est une feuille de données : il ne lit pas la base, il reçoit
`IdentiteCabinet`, construite par `depuis_cabinet` depuis le modèle.
"""

import re
from dataclasses import dataclass
from html import escape
from datetime import date
from decimal import Decimal

from app.models.organisation import Cabinet
from app.services import fiche_cabinet
from app.services.rapports import formats

ADRESSE_ORIAS = "1 rue Jules Lefebvre, 75009 Paris"
SITE_ORIAS = "www.orias.fr"
ADRESSE_ACPR = (
    "Autorité de Contrôle Prudentiel et de Résolution (ACPR), 4 place de "
    "Budapest, CS 92459, 75436 Paris Cedex 09, acpr.banque-france.fr"
)
ADRESSE_CNIL = "CNIL, 3 place de Fontenoy, TSA 80715, 75334 Paris Cedex 07, www.cnil.fr"

# Les cabinets du réseau sont des courtiers en propre : la catégorie
# d'inscription s'imprime sans condition.
QUALITE_COURTIER = "en qualité de courtier d'assurance"
QUALITE_CIF = "en qualité de conseiller en investissements financiers"
QUALITE_COURTIER_ET_CIF = (
    "en qualité de courtier d'assurance et de conseiller en investissements financiers"
)
ADRESSE_AMF = (
    "Autorité des marchés financiers (AMF), 17 place de la Bourse, "
    "75082 Paris Cedex 02, www.amf-france.org"
)
# Le médiateur compétent pour le conseil en investissements financiers.
MEDIATEUR_AMF: tuple[tuple[str, str], ...] = (
    ("Médiateur", "Médiateur de l'AMF, Autorité des marchés financiers"),
    ("Adresse", "17 place de la Bourse, 75082 Paris Cedex 02"),
    ("Site internet", "www.amf-france.org/fr/le-mediateur"),
)
LIBELLES_ASSOCIATION_CIF = {
    "cncef": "CNCEF Patrimoine",
    "cncgp": "CNCGP",
    "anacofi": "ANACOFI-CIF",
    "compagnie_cgp_cif": "La Compagnie des CGP-CIF",
    "autre": "association agréée",
}
_PREFIXE_ORIAS = re.compile(r"^\s*orias\s*n[°o]?\s*", re.IGNORECASE)


@dataclass(frozen=True)
class IdentiteCabinet:
    """La fiche réglementaire du cabinet, prête à imprimer. Chaînes vides
    pour ce qui n'est pas renseigné : un composeur n'imprime jamais
    « None », et la complétude se juge avant (`services/fiche_cabinet`)."""

    raison_sociale: str
    nom_usage: str
    forme_juridique: str
    capital_social: Decimal | None
    siren: str
    rcs: str
    code_naf: str
    adresse: str
    telephone: str
    email: str
    site_internet: str
    code_orias: str
    numero_cncef: str
    categorie_courtier: str
    niveau_conseil: int | None
    liens_financiers: str
    encaisse_des_fonds: bool
    garantie_financiere_assureur: str
    garantie_financiere_numero: str
    rcp_assureur: str
    rcp_numero_police: str
    # Les modes retenus (migration 0146), jamais vides : le DER imprime un
    # paragraphe par mode.
    modes_remuneration: tuple[str, ...]
    remuneration_precision: str
    # Les sur-commissions (migration 0146) : la mention est celle du
    # cabinet, ou le défaut du produit. Elle ne s'imprime que si la case
    # est cochée.
    percoit_sur_commissions: bool
    mention_sur_commissions: str
    reclamation_adresse: str
    reclamation_email: str
    reclamation_responsable: str
    reclamation_procedure_url: str
    mediateur_nom: str
    mediateur_adresse: str
    mediateur_email: str
    mediateur_site: str
    rgpd_responsable: str
    rgpd_dpo: str
    # La RC pro en tableau : plafonds et
    # période de garantie, facultatifs ; sans eux, la ligne d'avant.
    rcp_montant_sinistre: Decimal | None = None
    rcp_montant_annee: Decimal | None = None
    rcp_date_debut: date | None = None
    rcp_date_expiration: date | None = None
    # Catégorie c : les assureurs qui pèsent plus d'un tiers du chiffre
    # d'affaires de distribution de l'année précédente (fiche de conformité).
    assureurs_plus_33_pct: tuple[str, ...] = ()
    # Les statuts réglementaires du cabinet. Le défaut `agrement_coa = True`
    # garde le comportement d'avant pour un cabinet qui n'a rien déclaré.
    agrement_coa: bool = True
    agrement_cif: bool = False
    association_cif: str = ""
    numero_adherent_cif: str = ""
    conseil_cif_independant: bool | None = None


def _texte(valeur: object) -> str:
    return (valeur or "").strip() if isinstance(valeur, str) else ""


def depuis_cabinet(cabinet: Cabinet | None) -> IdentiteCabinet:
    """La fiche du modèle vers la feuille de données. Sans cabinet (personne
    orpheline), tout est vide : le document dit alors ce qu'il ne sait pas,
    il n'invente pas un intermédiaire."""
    champs = {
        nom: _texte(getattr(cabinet, nom, None)) if cabinet else ""
        for nom in (
            "forme_juridique", "siren", "rcs", "code_naf", "adresse", "telephone",
            "email", "site_internet", "code_orias", "numero_cncef",
            "categorie_courtier", "liens_financiers", "garantie_financiere_assureur",
            "garantie_financiere_numero", "rcp_assureur", "rcp_numero_police",
            "remuneration_precision", "reclamation_adresse", "reclamation_email",
            "reclamation_responsable", "reclamation_procedure_url", "mediateur_nom",
            "mediateur_adresse", "mediateur_email", "mediateur_site",
            "rgpd_responsable", "rgpd_dpo",
        )
    }
    return IdentiteCabinet(
        raison_sociale=_texte(cabinet.nom) if cabinet else "",
        nom_usage=(
            (_texte(cabinet.nom_commercial) or _texte(cabinet.nom)) if cabinet else ""
        ),
        capital_social=cabinet.capital_social if cabinet else None,
        niveau_conseil=cabinet.niveau_conseil if cabinet else None,
        encaisse_des_fonds=bool(cabinet.encaisse_des_fonds) if cabinet else False,
        modes_remuneration=fiche_cabinet.modes_remuneration(cabinet),
        percoit_sur_commissions=(
            bool(cabinet.percoit_sur_commissions) if cabinet else False
        ),
        mention_sur_commissions=fiche_cabinet.mention_sur_commissions(cabinet),
        rcp_montant_sinistre=cabinet.rcp_montant_sinistre if cabinet else None,
        rcp_montant_annee=cabinet.rcp_montant_annee if cabinet else None,
        rcp_date_debut=cabinet.rcp_date_debut if cabinet else None,
        rcp_date_expiration=cabinet.rcp_date_expiration if cabinet else None,
        assureurs_plus_33_pct=tuple(
            nom for nom in ((cabinet.assureurs_plus_33_pct or []) if cabinet else [])
            if str(nom).strip()
        ),
        agrement_coa=bool(cabinet.agrement_coa) if cabinet else True,
        agrement_cif=bool(cabinet.agrement_cif) if cabinet else False,
        association_cif=_texte(cabinet.association_cif) if cabinet else "",
        numero_adherent_cif=_texte(cabinet.numero_adherent_cif) if cabinet else "",
        conseil_cif_independant=cabinet.conseil_cif_independant if cabinet else None,
        **{
            **champs,
            # Groupés à l'impression : rangés en chiffres seuls
            # par le contrôle de format, ils sortiraient « 812345676 » à côté des cabinets
            # saisis avant la règle, qui lisaient « 793 214 665 ».
            "siren": formats.siren(champs["siren"]),
            "code_orias": formats.orias(champs["code_orias"]),
        },
    )


def _avec_prefixe(valeur: str, prefixe: str) -> str:
    """« ORIAS n° 12345678 » que la colonne porte « 12345678 » ou déjà
    « ORIAS n° 12345678 » : ces colonnes sont du texte libre (même règle que
    `services/mentions_legales`)."""
    if valeur.lower().startswith(prefixe.split()[0].lower()):
        return valeur
    return f"{prefixe} {valeur}"


def denomination(identite: IdentiteCabinet) -> str:
    """« Cabinet Boyer, SAS au capital de 10 000,00 € » : la personne
    morale immatriculée, jamais le nom d'usage (il n'est pas au registre)."""
    parts = [identite.raison_sociale]
    if identite.forme_juridique:
        parts.append(identite.forme_juridique)
    if identite.capital_social is not None:
        parts[-1] = (
            f"{parts[-1]} au capital de {formats.euros(identite.capital_social, centimes=True)}"
        )
    return ", ".join(p for p in parts if p)


def immatriculation(identite: IdentiteCabinet) -> str:
    """« SIREN 812 345 678, RCS Paris »."""
    parts = []
    if identite.siren:
        parts.append(_avec_prefixe(identite.siren, "SIREN"))
    if identite.rcs:
        parts.append(_avec_prefixe(identite.rcs, "RCS"))
    return ", ".join(parts)


def adresse_reclamation(identite: IdentiteCabinet) -> str:
    """« Service réclamation, 12 rue de la Bourse, 75002 Paris ». La colonne
    est du texte libre, et le cabinet y écrit souvent déjà le service : le
    DER et la lettre de mission imprimeraient sinon « Service réclamation,
    Service réclamation, ... »."""
    adresse = identite.reclamation_adresse.strip()
    if not adresse or adresse.casefold().startswith("service réclamation"):
        return adresse
    return f"Service réclamation, {adresse}"


def numero_orias(identite: IdentiteCabinet) -> str:
    """Le numéro nu : « 12345678 » que la colonne porte « 12345678 »,
    « ORIAS n° 12345678 » ou « ORIAS N° 12345678 » (texte libre)."""
    return formats.orias(_PREFIXE_ORIAS.sub("", identite.code_orias).strip())


def est_courtier(identite: IdentiteCabinet) -> bool:
    """Le cabinet exerce l'intermédiation en assurance : toujours sans statut
    CIF, avec l'agrément COA sinon."""
    return identite.agrement_coa or not identite.agrement_cif


def qualites(identite: IdentiteCabinet) -> str:
    """La qualité d'inscription à l'ORIAS, selon les statuts du cabinet."""
    if not identite.agrement_cif:
        return QUALITE_COURTIER
    return QUALITE_COURTIER_ET_CIF if identite.agrement_coa else QUALITE_CIF


def libelle_association_cif(identite: IdentiteCabinet) -> str:
    return LIBELLES_ASSOCIATION_CIF.get(
        identite.association_cif, LIBELLES_ASSOCIATION_CIF["autre"]
    )


def association_cif(identite: IdentiteCabinet) -> str:
    """« Adhérent de CNCEF Patrimoine, association agréée par l'Autorité des
    marchés financiers, n° 4521 »."""
    if identite.association_cif in LIBELLES_ASSOCIATION_CIF and (
        identite.association_cif != "autre"
    ):
        ligne = (
            f"Adhérent de {libelle_association_cif(identite)}, association "
            "agréée par l'Autorité des marchés financiers"
        )
    else:
        ligne = (
            "Adhérent d'une association agréée par l'Autorité des marchés "
            "financiers"
        )
    if identite.numero_adherent_cif:
        ligne += f", n° {identite.numero_adherent_cif}"
    return ligne


def orias(identite: IdentiteCabinet) -> str:
    """« Immatriculé à l'ORIAS sous le n° 12345678 (www.orias.fr) en qualité
    de courtier d'assurance »."""
    if not identite.code_orias:
        return ""
    return (
        f"Immatriculé à l'ORIAS sous le n° {numero_orias(identite)}"
        f" ({SITE_ORIAS}) {qualites(identite)}"
    )


def ligne_reglementaire(identite: IdentiteCabinet) -> str:
    """La ligne du pied de page, en un seul paragraphe : dénomination,
    immatriculation, siège, coordonnées, NAF, ORIAS. Ce qui manque est
    omis, jamais remplacé par un blanc étiqueté."""
    coordonnees = " · ".join(
        p for p in (identite.telephone, identite.email, identite.site_internet) if p
    )
    segments = [
        denomination(identite),
        immatriculation(identite),
        identite.adresse,
        coordonnees,
        f"Code NAF {identite.code_naf}" if identite.code_naf else "",
        orias(identite),
    ]
    return " - ".join(s for s in segments if s)


# --- Le pied des pièces remises au client ----------------------------------

#: Le signataire d'une pièce dont on ne connaît ni le client ni le conseiller
#: (simulation sans rattachement tirée par un compte hors cabinet). Partout
#: ailleurs, c'est le cabinet qui signe.
SIGNATAIRE_PAR_DEFAUT = "Le cabinet"

#: Ce que la seconde ligne du pied coûte à la feuille, mesuré dans Chromium
#: sur le bilan (deux lignes de 6,2 pt, marge de sécurité comprise).
RESERVE_PIED_MENTIONS_MM = 7.5


def mention_du_pied(
    intitule: str, jour: date, cabinet_nom: str = "", mentions_cabinet: str = ""
) -> str:
    """Le texte de gauche du pied d'une pièce : « <cabinet> · <intitulé> ·
    <date> », et dessous la ligne réglementaire du cabinet quand on la
    connaît.

    Un seul endroit pour tous les documents : chacun composerait son
    pied, et chacun y écrirait le nom du groupe en dur. La feuille qui
    porte la seconde ligne perd `RESERVE_PIED_MENTIONS_MM` de hauteur utile,
    réservée par l'appelant."""
    signataire = escape(cabinet_nom, quote=False) or SIGNATAIRE_PAR_DEFAUT
    dessous = (
        f"<br />{escape(mentions_cabinet, quote=False)}" if mentions_cabinet else ""
    )
    return (
        f"<span class='pied-mentions'>{signataire} · {escape(intitule, quote=False)}"
        f" · {formats.date_longue(jour)}{dessous}</span>"
    )
