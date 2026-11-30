"""Ce qu'un document DIT ÊTRE, lu sur son titre.

## Le défaut que ce module corrige

Des pièces déposées sans type choisi, classées par leur seul CONTENU : la
bande d'une pièce d'identité, le revenu fiscal de référence d'un avis, un
bloc d'adresse pour un justificatif. Le dernier motif est très large : un
RIB et un relevé de titres portent tous les deux un nom et une adresse, et
tout ce que les deux premiers ne prenaient pas se rangeait en justificatif
de domicile. Une carte d'identité sans bande lisible, une quittance de loyer
ou un bulletin de paie ne se rangeaient nulle part.

**Un document dit ce qu'il est, en haut, en toutes lettres.** « Relevé
d'Identité Bancaire (RIB) », « Bulletin de paie », « CARTE NATIONALE
D'IDENTITE ». Le lire là coûte une recherche de chaîne, ne demande ni réseau
ni clé, et tranche AVANT le motif large.

## Deux garanties, et la seconde compte autant que la première

1. **Nommer ce qu'on sait nommer.** Les titres reconnus rendent l'id du
   référentiel des pièces (`services/pieces_depot.py`).
2. **Refuser de classer ce qu'on sait ne PAS être un justificatif.** Un
   document qui se nomme sans avoir de case au référentiel (un document
   d'informations clés, un relevé de situation) est reconnu pour ne pas
   être rangé faux, jamais pour être rangé.

**Le titre se cherche EN TÊTE.** « carte d'identité » figure dans la liste
des pièces à fournir de beaucoup de courriers, et chercher dans les
cinquante pages ferait d'une lettre de banque une pièce d'identité.
Vingt-cinq lignes couvrent l'en-tête et le titre des documents courants,
bulletin de paie compris, dont le titre arrive souvent en neuvième ligne.
"""

from __future__ import annotations

from app.services.lecture_pieces.communs import sans_accents

# Le nombre de lignes qui font « le haut du document ».
LIGNES_DE_TITRE = 25

# Le document d'informations clés (DIC / KID) d'un support d'investissement.
# C'est le document qui parle le plus des autres : le DIC d'une SCPI dit
# « société civile de placement immobilier », celui d'un fonds euros dit
# « assurance ». Il se cherche donc AVANT tous les titres, sinon il se
# rangerait en relevé de SCPI ou en assurance-vie. Le référentiel de ce CRM
# n'a pas de case pour lui : il est reconnu pour n'être rangé nulle part.
TITRES_DIC: tuple[str, ...] = (
    "document d'informations cles",
    "informations cles pour l'investisseur",
    "(dic)",
    "(kid",
    "priips",
)

# (id du référentiel des pièces, motifs). **L'ordre compte** : le premier qui
# répond gagne, et le plus spécifique passe devant. Motifs sans accent et en
# minuscules, comparés au texte traité de même.
TITRES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "piece_identite",
        (
            "carte nationale d'identite",
            "carte d'identite",
            "passeport",
            "titre de sejour",
            "carte de sejour",
            "carte de resident",
        ),
    ),
    (
        "bulletin_salaire",
        ("bulletin de paie", "bulletin de salaire", "fiche de paie"),
    ),
    # « Relevé d'identité bancaire » AVANT tout motif de relevé : il porte le
    # mot « relevé » comme le mot « identité », et se rangerait des deux
    # mauvais côtés.
    ("rib", ("releve d'identite bancaire", "(rib)", "iban a communiquer")),
    ("taxe_fonciere", ("taxe fonciere", "taxes foncieres")),
    (
        "kbis",
        ("extrait kbis", "extrait k-bis", "extrait k bis",
         "registre du commerce et des societes"),
    ),
    (
        "tableau_amortissement",
        ("tableau d'amortissement", "echeancier de pret",
         "tableau de remboursement"),
    ),
    # Le titre d'une quittance suffit : le bloc d'adresse la trouverait aussi,
    # mais pas toujours (bailleur et locataire se lisent parfois sur la même
    # ligne).
    (
        "justificatif_domicile",
        ("quittance de loyer", "attestation d'hebergement",
         "attestation de domicile"),
    ),
    # AVANT le relevé bancaire : « releve de compte-titres » contient
    # « releve de compte », et le plus spécifique passe devant.
    (
        "releve_compte_titres",
        ("releve de compte-titres", "releve de compte titres", "compte-titres",
         "releve de portefeuille", "plan d'epargne en actions", "(pea)"),
    ),
    (
        "declaration_revenus",
        ("declaration des revenus", "declaration de revenus",
         "formulaire n. 2042", "formulaire no 2042", "declaration pre-remplie"),
    ),
    # Des types du référentiel qui avaient leur CASE mais aucun titre : une
    # pièce déposée sans type choisi n'allait nulle part, et la relance du
    # client continuait de réclamer un document qu'il avait envoyé.
    (
        "livret_famille",
        ("livret de famille", "acte de mariage", "contrat de mariage",
         "registres de l'etat civil"),
    ),
    (
        "origine_fonds",
        ("attestation d'origine des fonds", "origine des fonds",
         "provenance des fonds"),
    ),
    (
        "bilan_tns",
        ("liasse fiscale", "bilan et compte de resultat", "bilan simplifie",
         "compte de resultat"),
    ),
    (
        "releve_retraite",
        ("releve de situation individuelle", "releve de carriere",
         "estimation indicative globale", "assurance retraite"),
    ),
    (
        "epargne_salariale",
        ("epargne salariale", "plan d'epargne entreprise", "perco",
         "plan d'epargne groupe"),
    ),
    # L'ASSURANCE-VIE AVANT LA SCPI, mesuré : les unités de compte d'un
    # contrat d'assurance-vie sont très souvent des SCPI, et le mot figure
    # donc en tête de son relevé. Un contrat qui se dit « assurance-vie » en
    # EST un, quels que soient ses supports ; l'inverse n'arrive pas, un
    # relevé de parts de SCPI ne se dit jamais assurance-vie.
    (
        "releve_assurance_vie",
        ("assurance-vie", "assurance vie", "contrat de capitalisation"),
    ),
    # APRÈS l'assurance-vie : « SCPI » est le mot d'un relevé de parts comme
    # d'une unité de compte.
    (
        "releve_scpi",
        ("bulletin de situation - scpi", "porteur de parts",
         "releve de parts de scpi", "scpi"),
    ),
    ("releve_bancaire", ("releve de compte", "releve de vos comptes")),
    (
        "attestation_prevoyance",
        ("attestation de prevoyance", "attestation mutuelle",
         "attestation de mutuelle"),
    ),
    # « statuts » nu EN DERNIER : c'est le titre réel des statuts déposés
    # (« STATUTS », sans autre mot), mais le mot vit aussi dans le corps
    # d'autres actes. Tout ce qui se nomme mieux est déjà parti au-dessus.
    ("statuts_sci", ("statuts de la sci", "statuts de sci", "statuts")),
)

# Ce qu'on sait NOMMER sans pouvoir le RANGER : aucune case au référentiel
# des pièces ne leur correspond. Les reconnaître empêche seulement de les
# classer faux.
AUTRES_DOCUMENTS: tuple[str, ...] = (
    "releve de situation",
    *TITRES_DIC,
)


def _tete(texte: str) -> str:
    """Le haut du document, sans accents et en minuscules."""
    lignes = [ligne for ligne in texte.splitlines() if ligne.strip()]
    return sans_accents("\n".join(lignes[:LIGNES_DE_TITRE])).lower()


def type_par_le_titre(texte: str) -> str | None:
    """L'id du référentiel que le document annonce, ou None.

    None veut dire « ce document ne se nomme pas », jamais « ce n'est rien » :
    la lecture par le contenu prend alors le relais, comme avant. Un DIC rend
    None : il se nomme, mais sans case au référentiel
    (`nomme_un_autre_document` le dit).
    """
    if not texte:
        return None
    tete = _tete(texte)
    if any(motif in tete for motif in TITRES_DIC):
        return None
    for identifiant, motifs in TITRES:
        if any(motif in tete for motif in motifs):
            return identifiant
    return None


def nomme_un_autre_document(texte: str) -> bool:
    """Le document se nomme, mais ce nom n'a pas de case au référentiel.

    Sert à une seule chose : couper la lecture par bloc d'adresse. Un relevé
    de situation porte un nom et une adresse, il se lisait donc très bien
    comme un justificatif de domicile, et un justificatif de domicile qui
    n'en est pas éteint la relance du client sur une pièce qu'il n'a jamais
    envoyée.
    """
    if not texte:
        return False
    tete = _tete(texte)
    return any(motif in tete for motif in AUTRES_DOCUMENTS)
