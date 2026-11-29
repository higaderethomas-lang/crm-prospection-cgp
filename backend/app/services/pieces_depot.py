"""Référentiel des pièces du dossier client.

Source UNIQUE du portail de dépôt, de la fiche et des mails de relance :
une pièce s'y décrit une fois, avec ses deux langues.

- `libelle` : le mot du cabinet, affiché au CGP (fiche, filtres).
- `libelle_client` : la même pièce dite AU client, à la deuxième personne,
  actionnable telle quelle (« Votre pièce d'identité en cours de validité »).

Une pièce sans formulation dédiée repart avec son libellé de référentiel :
on n'invente pas une phrase pour une pièce qu'on ne connaît pas.

En code et pas en base : la liste est une décision produit versionnée avec
le code qui l'affiche, pas une donnée d'un cabinet. Le jour où un cabinet
veut la sienne, elle change ici, en un commit relu.
"""

from dataclasses import dataclass

from app.schemas.prospects import ORDRE_DES_ETAPES


# La pièce d'identité est la seule que le code désigne nommément ailleurs
# (contrôle recto-verso, lecture MRZ) : son id se nomme plutôt que de
# se recopier en clair d'un module à l'autre.
ID_PIECE_IDENTITE = "piece_identite"

# Ce que le portail réclame quand il MANQUE UNE FACE.
# La formulation d'origine (« Votre pièce d'identité en cours de validité :
# carte d'identité (recto-verso) ou passeport ») laisserait croire que rien
# n'est arrivé ; celle-ci dit ce qui reste à faire, et se neutralise d'elle
# même pour qui a déposé un passeport - le compte des faces ne sait pas les
# distinguer d'un recto de carte, la phrase l'assume.
LIBELLE_CLIENT_FACE_MANQUANTE = (
    "L'autre face de votre carte d'identité, si vous n'avez déposé que le "
    "recto ou que le verso"
)


@dataclass(frozen=True)
class PieceReferentiel:
    id: str
    libelle: str
    libelle_client: str
    requis: bool = False


def _piece(
    id: str, libelle: str, libelle_client: str | None = None, requis: bool = False
) -> PieceReferentiel:
    """Sans formulation client dédiée, le libellé de référentiel sert tel
    quel (il commence déjà par une majuscule)."""
    return PieceReferentiel(id, libelle, libelle_client or libelle, requis)


# L'ordre est celui du référentiel d'origine, repris tel quel : c'est l'ordre
# d'affichage (portail et fiche). Les requises y sont en tête de grappe
# mais pas contiguës (avis_imposition, non requise, est troisième) ; `rib`
# s'insère derrière releve_bancaire, avec les requises.
PIECES: tuple[PieceReferentiel, ...] = (
    _piece(
        ID_PIECE_IDENTITE,
        # « Pièce d'identité » et pas « Carte d'identité » : le passeport est
        # accepté au même titre, et le lecteur
        # MRZ le lit déjà (TD3 comme TD1, `lecture_pieces/mrz.py`). Le libellé
        # client le DIT, sinon un client à passeport croit devoir aller
        # refaire une carte pour nous répondre.
        "Pièce d'identité",
        "Votre pièce d'identité en cours de validité : carte d'identité "
        "(recto-verso) ou passeport",
        requis=True,
    ),
    _piece(
        "justificatif_domicile",
        "Justificatif de domicile",
        "Un justificatif de domicile de moins de 3 mois",
        requis=True,
    ),
    _piece(
        "avis_imposition",
        "Avis d'imposition",
        "Votre dernier avis d'imposition (et non la déclaration de revenus)",
    ),
    # Deux pièces de plus : les clients envoient souvent la déclaration en croyant
    # envoyer l'avis, et un PEA ou un compte-titres est le placement le plus
    # répandu après l'assurance-vie. Sans case, les deux se rangeaient en
    # « justificatif de domicile » et éteignaient la relance d'une pièce
    # jamais reçue.
    _piece(
        "declaration_revenus",
        "Déclaration de revenus (2042)",
        "Votre dernière déclaration de revenus (formulaire 2042), distincte de l'avis d'imposition",
    ),
    _piece(
        "releve_bancaire",
        "Relevé bancaire",
        "Vos relevés bancaires des trois derniers mois",
    ),
    _piece(
        "rib",
        "RIB",
        "Le RIB du compte sur lequel seront prélevés les versements",
    ),
    _piece("releve_assurance_vie", "Relevé d'assurance-vie"),
    _piece("releve_compte_titres", "Relevé de compte-titres / PEA"),
    _piece("releve_retraite", "Relevé de situation retraite (RIS / carrière)"),
    _piece("epargne_salariale", "Relevé d'épargne salariale (PEE / PERCO)"),
    _piece("releve_scpi", "Relevé de parts de SCPI"),
    _piece("declaration_ifi", "Déclaration / avis d'IFI détaillé"),
    _piece("attestation_prevoyance", "Attestation de prévoyance / mutuelle"),
    _piece(
        "tableau_amortissement",
        "Tableau d'amortissement (crédits)",
        "Le tableau d'amortissement de vos crédits en cours",
    ),
    _piece(
        "taxe_fonciere",
        "Taxe foncière",
        "La taxe foncière du bien mis en location",
    ),
    _piece("statuts_sci", "Statuts de SCI"),
    _piece("kbis", "Extrait Kbis / RCS"),
    # Pièces de société.
    _piece("statuts_societe", "Statuts de la société"),
    _piece("beneficiaires_effectifs", "Liste des bénéficiaires effectifs"),
    _piece(
        "bulletin_salaire",
        "Bulletin de salaire",
        # Process de vente : c'est la fiche de paie de décembre que le R0
        # demande.
        "Votre dernière fiche de paie de décembre",
    ),
    _piece("bilan_tns", "Bilan / liasse fiscale (indépendant)"),
    _piece(
        "livret_famille",
        "Livret de famille / acte de mariage",
        "Votre livret de famille (ou votre acte de mariage)",
    ),
    _piece(
        "origine_fonds",
        "Justificatif d'origine des fonds",
        "Un justificatif de l'origine des fonds à investir",
    ),
    # Justificatifs par origine des fonds :
    # voir `origine_fonds.JUSTIFICATIFS_PAR_DEFAUT`.
    _piece(
        "releve_bancaire_ancien",
        "Relevé bancaire d'il y a 6 mois",
        "Votre relevé bancaire d'il y a 6 mois",
    ),
    _piece(
        "avenant_rachat",
        "Avenant de rachat d'assurance vie",
        "L'avenant du rachat de votre assurance vie",
    ),
    _piece(
        "releve_arrivee_fonds",
        "Relevé montrant l'arrivée des fonds",
        "Un relevé bancaire où l'on voit arriver les fonds",
    ),
    _piece(
        "attestation_notariee",
        "Attestation notariée",
        "L'attestation de votre notaire",
    ),
    _piece(
        "releve_fonds_notaire",
        "Relevé montrant les fonds venus du notaire",
        "Un relevé bancaire où l'on voit arriver les fonds du notaire",
    ),
    _piece("cerfa_donation", "CERFA de donation", "Le CERFA de la donation"),
)

PIECES_PAR_ID: dict[str, PieceReferentiel] = {p.id: p for p in PIECES}

# Pièces apportées par chaque étape du pipe. R0 demande
# l'avis d'impôt, la fiche de paie de décembre et la pièce d'identité ; R1
# (découverte, bilan) ajoute le justificatif de domicile, attendu par le
# contrôle LCB-FT du client. Le Rsign (souscription) demande le RIB et le
# relevé bancaire, avec la pièce d'identité et le justificatif de domicile
# que son mail de confirmation rappelle : des pièces intrusives, réclamées
# quand la vente est acquise, pas au premier contact.
PIECES_PAR_ETAPE: dict[str, tuple[str, ...]] = {
    "r0": ("avis_imposition", "bulletin_salaire", "piece_identite"),
    "r1": ("justificatif_domicile",),
    "r_sign": ("piece_identite", "justificatif_domicile", "rib", "releve_bancaire"),
}


def pieces_jusqu_a_etape(etape: str) -> list[PieceReferentiel]:
    """L'union des pièces des étapes <= `etape` (ORDRE_DES_ETAPES), dans
    l'ordre du référentiel : ce que le portail propose à une personne dont
    le pipe est à cette étape (les manquantes des étapes passées restent
    donc visibles)."""
    position = ORDRE_DES_ETAPES.index(etape)
    ids = {
        piece_id
        for etape_passee in ORDRE_DES_ETAPES[: position + 1]
        for piece_id in PIECES_PAR_ETAPE.get(etape_passee, ())
    }
    return [p for p in PIECES if p.id in ids]


def pieces_requises() -> list[PieceReferentiel]:
    """Les pièces attendues de tout dossier : celles que le portail réclame
    tant qu'elles ne sont pas déposées."""
    return [p for p in PIECES if p.requis]


# LES PIÈCES SUIVENT LA SITUATION. Un bulletin de salaire
# demandé à un retraité, un avis d'impôt et un justificatif de domicile
# demandés à une société : la relance automatique réclamait une pièce qui
# n'existe pas, et le dossier ne se fermait jamais.
#
# Valeurs du sélecteur `statutPro` de la fiche (`statutProOptions`,
# `analyse_rdv/vocabulaires.STATUTS_PRO`). Le dirigeant de société peut être
# salarié de sa société (assimilé salarié) ou non : on ne sait pas, None.
STATUTS_SALARIES = frozenset({"Salarié(e)", "Fonctionnaire"})
STATUTS_NON_SALARIES = frozenset(
    {"Retraité(e)", "TNS", "Profession libérale", "Demandeur d'emploi", "Sans activité"}
)
ID_BULLETIN_SALAIRE = "bulletin_salaire"
# Ce que la société ne produit pas, et ce qui l'identifie à la place.
PIECES_PERSONNE_PHYSIQUE_SEULE = frozenset(
    {"avis_imposition", ID_BULLETIN_SALAIRE, "justificatif_domicile"}
)
PIECES_PERSONNE_MORALE = ("kbis", "statuts_societe", "beneficiaires_effectifs")


def situation_salariee(fiche: dict | None) -> bool | None:
    """La personne 1 de la fiche touche-t-elle un salaire ? True, False, ou
    None quand la fiche ne permet pas de le dire (statut vide, dirigeant de
    société, valeur inconnue) : sans certitude, la pièce reste demandée."""
    personne1 = (fiche or {}).get("personne1")
    statut = personne1.get("statutPro") if isinstance(personne1, dict) else None
    if statut in STATUTS_SALARIES:
        return True
    if statut in STATUTS_NON_SALARIES:
        return False
    return None


def pieces_par_defaut(
    etape: str | None, *, morale: bool = False, salariee: bool | None = None
) -> list[PieceReferentiel]:
    """Le défaut du portail quand le CGP n'a rien figé (`pieces_demandees`) :
    les pièces des étapes atteintes (`pieces_jusqu_a_etape`), les requises
    sans pipe en cours, ajustées à la situation.

    - personne morale : avis d'impôt, bulletin et justificatif de domicile
      cèdent la place au Kbis, aux statuts et aux bénéficiaires effectifs
      (seulement quand l'étape en demandait au moins un) ;
    - personne physique qui ne touche pas de salaire (`salariee` False) :
      pas de bulletin de salaire. None garde le bulletin."""
    pieces = pieces_jusqu_a_etape(etape) if etape is not None else pieces_requises()
    ids = {p.id for p in pieces}
    if morale and ids & PIECES_PERSONNE_PHYSIQUE_SEULE:
        ids = (ids - PIECES_PERSONNE_PHYSIQUE_SEULE) | set(PIECES_PERSONNE_MORALE)
    elif not morale and salariee is False:
        ids.discard(ID_BULLETIN_SALAIRE)
    return [p for p in PIECES if p.id in ids]


# Ce qu'on écrit quand il n'y a RIEN à écrire : ni type, ni nom de fichier
# (`nom_fichier` est non nul en base, mais un dépôt sans nom de fichier y
# range une chaîne vide). Un titre vide laisserait une ligne muette.
LIBELLE_SANS_RIEN = "Pièce"


def libelle_affiche(
    type_piece: str | None, type_cgp: str | None, nom_fichier: str
) -> str:
    """Le NOM MÉTIER d'une pièce à l'écran.

    Le client dépose « attestation de
    domicileEDF.pdf », la fiche doit lire « Justificatif de domicile ». Le
    fichier n'est jamais renommé (traçabilité) : seul l'affichage
    porte le mot du référentiel, le nom d'origine reste en second rang.

    Cascade, du plus précis au plus sûr :

    1. `type_piece`, l'id fin du référentiel ;
    2. `type`, l'enum de la pièce - ses quatre valeurs typantes sont des ids du
       référentiel, `autre` n'en est pas. Sans ce repli, une pièce déposée
       par le CGP (son formulaire ne pose que l'enum) perdrait le nom
       métier qu'elle affiche déjà ;
    3. le nom du fichier : sans type connu, la seule chose vraie qu'on
       puisse écrire. Jamais un id technique, jamais « Autre ».

    Le mot rendu est CELUI DU RÉFÉRENTIEL, jamais un synonyme réécrit ici :
    le référentiel est la source unique du libellé, deux textes qui disent
    la même chose de deux façons finissent par diverger.
    """
    for id_possible in (type_piece, type_cgp):
        piece = PIECES_PAR_ID.get(id_possible or "")
        if piece is not None:
            return piece.libelle
    return nom_fichier.strip() or LIBELLE_SANS_RIEN
