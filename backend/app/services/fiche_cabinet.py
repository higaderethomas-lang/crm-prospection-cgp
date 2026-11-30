"""La fiche réglementaire du cabinet : ce que le document d'entrée en
relation exige d'elle, et ce qui manque.

Une seule liste, dans l'ordre du DER : l'écran Mon cabinet la montre, le
wizard d'enveloppe
la cite, la création du DER la refuse. Trois lecteurs, une vérité.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet


@dataclass(frozen=True)
class Manque:
    champ: str
    libelle: str


# Exigés sans condition, dans l'ordre du DER : identité, en-tête,
# immatriculation, fourniture du contrat, RCP, réclamation, médiation, RGPD.
EXIGES: tuple[tuple[str, str], ...] = (
    ("forme_juridique", "Forme juridique"),
    ("capital_social", "Capital social"),
    ("siren", "SIREN"),
    ("rcs", "Ville du RCS"),
    ("code_naf", "Code NAF"),
    ("adresse", "Adresse du siège"),
    ("telephone", "Téléphone"),
    ("email", "Email"),
    ("code_orias", "Code ORIAS"),
    ("categorie_courtier", "Catégorie de courtier"),
    ("niveau_conseil", "Niveau de conseil"),
    ("rcp_assureur", "Assureur RCP"),
    ("rcp_numero_police", "N° de police RCP"),
    ("reclamation_adresse", "Adresse du service réclamation"),
    ("reclamation_email", "Email du service réclamation"),
    ("reclamation_responsable", "Responsable des réclamations"),
    ("mediateur_nom", "Médiateur"),
    ("mediateur_adresse", "Adresse du médiateur"),
    ("mediateur_email", "Email du médiateur"),
    ("rgpd_responsable", "Responsable du traitement des données"),
)

# Exigés en plus quand le cabinet est CIF : l'association, le numéro
# d'adhérent et la nature du conseil (indépendant ou non) s'impriment au DER.
EXIGES_CIF: tuple[tuple[str, str], ...] = (
    ("association_cif", "Association du CIF"),
    ("numero_adherent_cif", "N° d'adhérent du CIF"),
    ("conseil_cif_independant", "Nature du conseil (indépendant ou non)"),
)

# Ce que seul le courtier d'assurance doit renseigner : un cabinet CIF sans
# agrément COA n'a ni catégorie, ni niveau de conseil, ni médiateur de
# l'assurance (son médiateur est celui de l'AMF, constant).
EXIGES_COA_SEULEMENT: frozenset[str] = frozenset({
    "categorie_courtier", "niveau_conseil",
    "mediateur_nom", "mediateur_adresse", "mediateur_email",
})


def _cif_seul(cabinet: Cabinet) -> bool:
    return bool(cabinet.agrement_cif) and not cabinet.agrement_coa


#: Les champs dont le changement date `statuts_modifies_le` : le DER et la
#: lettre de mission signés avant ce changement sont à mettre à jour.
CHAMPS_STATUT: tuple[str, ...] = (
    "agrement_cif", "agrement_coa", "agrement_carte_t", "association",
    "association_cif", "conseil_cif_independant",
)


def refus_statut(
    agrement_cif: bool | None,
    agrement_coa: bool | None,
    encaisse_des_fonds: bool | None,
    champ_statut: str = "agrement_cif",
    exiger_un_statut: bool = True,
) -> dict[str, str]:
    """Les deux règles du statut, jugées sur le résultat (la déclaration
    d'agréments comme le PATCH de la fiche) : au moins un statut principal
    (CIF ou COA), et pas d'encaissement de fonds pour un CIF sans COA. Un
    cabinet CIF et COA peut encaisser des primes au titre de l'assurance,
    garantie financière à l'appui (article L. 512-7 du Code des assurances) ;
    au titre du conseil en investissements financiers, il ne reçoit aucun
    fonds de ses clients. Rend les raisons par champ, vide si cohérent.

    `exiger_un_statut=False` : la première règle ne se juge pas (un cabinet
    qui n'a pas encore déclaré ses statuts vaut courtier, il garde sa fiche
    modifiable)."""
    refus: dict[str, str] = {}
    if exiger_un_statut and not agrement_cif and not agrement_coa:
        refus[champ_statut] = "au moins un statut principal (CIF ou COA) est requis"
    if agrement_cif and not agrement_coa and encaisse_des_fonds:
        refus["encaisse_des_fonds"] = (
            "un CIF sans agrément COA ne peut pas recevoir de fonds de ses clients"
        )
    return refus


# Les modes de rémunération d'un cabinet, dans l'ordre où le DER les
# imprime (migration 0146). `combinaison` n'existe plus : c'était la coche
# des deux premiers, la liste le dit mieux.
MODES_REMUNERATION: tuple[str, ...] = ("honoraires", "commission", "autre")


def modes_remuneration(cabinet: Cabinet | None) -> tuple[str, ...]:
    """Les modes retenus, dans l'ordre de `MODES_REMUNERATION`.

    Repli sur la colonne scalaire `mode_remuneration` tant que la liste est
    nulle : la migration 0146 l'a remplie partout, ce repli ne sert qu'à un
    cabinet créé entre-temps par une branche voisine. Sans cabinet, la
    commission, comme le défaut de colonne.
    """
    if cabinet is None:
        return ("commission",)
    retenus = cabinet.modes_remuneration or (
        ["honoraires", "commission"]
        if cabinet.mode_remuneration == "combinaison"
        else [cabinet.mode_remuneration]
    )
    # Jamais vide : un JSONB écrit à la main, ou dont on retirerait une
    # valeur de l'énumération, rendrait un tuple vide, et derrière c'est un
    # 500 sur `CabinetDetail` (au moins un mode) et un `IndexError` sur la
    # variable de gabarit (`services/reglementaire`). La commission, comme
    # le défaut de colonne.
    return tuple(mode for mode in MODES_REMUNERATION if mode in retenus) or (
        "commission",
    )


# La mention des sur-commissions imprimée par le DER : une phrase
# obligatoire quand le cabinet en perçoit. C'est un PARAMÈTRE du cabinet, pas
# une constante du document : `cabinet.mention_sur_commissions` la
# surcharge, nul = ce défaut, même doctrine que `parametres_bilan` (un
# défaut corrigé ici rattrape les cabinets déjà créés). Les paragraphes se
# séparent par une ligne blanche, le DER en fait un paragraphe chacun.
MENTION_SUR_COMMISSIONS = """\
Le cabinet peut percevoir de certaines compagnies d'assurance partenaires \
des rémunérations complémentaires, appelées surcommissions ou allocations \
exceptionnelles. Elles sont calculées globalement sur l'ensemble de la \
production du cabinet au cours d'une période, et non contrat par contrat. \
Elles sont versées par la compagnie sur sa propre marge : elles ne sont pas \
prélevées sur votre contrat, ne réduisent pas le montant investi et ne \
modifient aucun des frais qui vous sont communiqués.

Ces rémunérations sont assorties d'engagements de production et de clauses \
de reprise. Le cabinet peut par ailleurs percevoir par anticipation une \
partie de sa rémunération récurrente future, remboursable à la compagnie \
sur plusieurs années.

Parce qu'elles dépendent du volume et de la nature de la production, ces \
rémunérations sont susceptibles de créer un conflit d'intérêts. Le cabinet \
applique une politique de gestion des conflits d'intérêts destinée à \
garantir que le choix du contrat et des supports repose exclusivement sur \
votre situation et vos objectifs."""


def mention_sur_commissions(cabinet: Cabinet | None) -> str:
    """La mention effective : celle du cabinet, ou le défaut du produit."""
    if cabinet is None:
        return MENTION_SUR_COMMISSIONS
    return (cabinet.mention_sur_commissions or "").strip() or MENTION_SUR_COMMISSIONS


LIBELLE_GARANTIE_ASSUREUR = "Assureur de la garantie financière"
LIBELLE_GARANTIE_NUMERO = "N° de la garantie financière"
LIBELLE_REMUNERATION = "Précision sur la rémunération"
LIBELLE_NIVEAU_3 = "Niveau de conseil 3 réservé à la catégorie c"
LIBELLE_NIVEAU_1_C = "Catégorie c : niveau de conseil 2 ou 3 (le niveau 1 est incohérent)"
LIBELLE_INDEPENDANT_COMMISSION = (
    "Conseil indépendant : rémunération par honoraires, sans commission"
)


def _renseigne(valeur: object) -> bool:
    if isinstance(valeur, str):
        return bool(valeur.strip())
    if isinstance(valeur, Decimal | int | float):
        return True
    return valeur is not None


def manquants(cabinet: Cabinet) -> list[Manque]:
    """Ce que le DER ne peut pas imprimer, dans l'ordre où il le lirait.
    Fonction pure : elle ne lit que le cabinet."""
    manques = [
        Manque(champ, libelle)
        for champ, libelle in EXIGES
        if not (_cif_seul(cabinet) and champ in EXIGES_COA_SEULEMENT)
        and not _renseigne(getattr(cabinet, champ))
    ]
    if cabinet.agrement_cif:
        manques += [
            Manque(champ, libelle)
            for champ, libelle in EXIGES_CIF
            if not _renseigne(getattr(cabinet, champ))
        ]
    if cabinet.encaisse_des_fonds:
        if not _renseigne(cabinet.garantie_financiere_assureur):
            manques.append(
                Manque("garantie_financiere_assureur", LIBELLE_GARANTIE_ASSUREUR)
            )
        if not _renseigne(cabinet.garantie_financiere_numero):
            manques.append(
                Manque("garantie_financiere_numero", LIBELLE_GARANTIE_NUMERO)
            )
    # La commission est incluse dans la prime, elle se décrit d'elle-même ;
    # des honoraires ou un autre mode se chiffrent (migration 0146 : la
    # règle porte désormais sur la LISTE des modes).
    if modes_remuneration(cabinet) != ("commission",) and not _renseigne(
        cabinet.remuneration_precision
    ):
        manques.append(Manque("remuneration_precision", LIBELLE_REMUNERATION))
    # Article L. 541-8-1 du Code monétaire et financier : un conseil
    # indépendant n'est rémunéré que par le client. Sans COA, la commission
    # ne peut venir que du conseil : le DER se contredirait.
    if (
        _cif_seul(cabinet)
        and cabinet.conseil_cif_independant is True
        and "commission" in modes_remuneration(cabinet)
    ):
        manques.append(Manque("modes_remuneration", LIBELLE_INDEPENDANT_COMMISSION))
    # Le niveau 3 (analyse impartiale d'un nombre suffisant de contrats)
    # n'existe qu'en catégorie c.
    if _cif_seul(cabinet):
        return manques
    if cabinet.niveau_conseil == 3 and cabinet.categorie_courtier != "c":
        manques.append(Manque("niveau_conseil", LIBELLE_NIVEAU_3))
    if cabinet.niveau_conseil == 1 and cabinet.categorie_courtier == "c":
        manques.append(Manque("niveau_conseil", LIBELLE_NIVEAU_1_C))
    return manques


#: LES MENTIONS DU PIED : ce que
#: la ligne réglementaire de chaque pièce remise au client imprime
#: (`rapports/mentions.ligne_reglementaire`) et qu'elle OMET en silence quand la
#: fiche ne le porte pas. Identification de l'intermédiaire : dénomination,
#: forme, capital, immatriculation, siège, ORIAS.
MENTIONS_DU_PIED: tuple[str, ...] = (
    "forme_juridique", "capital_social", "siren", "rcs", "adresse", "code_orias",
)
#: Les documents qui REFUSENT une fiche incomplète (409 `cabinet_incomplet`) :
#: leur liste est `EXIGES` entière, l'alerte des mentions ne les concerne pas.
DOCUMENTS_QUI_REFUSENT: frozenset[str] = frozenset({"der", "lettre_mission"})


def mentions_manquantes(cabinet: Cabinet | None, type_document: str) -> list[Manque]:
    """Les mentions du pied que ce document imprimerait sans elles. Jamais un
    refus : une alerte en une ligne avant l'envoi (le DER et la lettre de
    mission gardent leur refus)."""
    if type_document in DOCUMENTS_QUI_REFUSENT:
        return []
    libelles = dict(EXIGES)
    if cabinet is None:
        return [Manque(champ, libelles[champ]) for champ in MENTIONS_DU_PIED]
    return [
        Manque(champ, libelles[champ])
        for champ in MENTIONS_DU_PIED
        if not _renseigne(getattr(cabinet, champ))
    ]


def manquants_du_cabinet(session: SessionSql, cabinet: Cabinet | None) -> list[Manque]:
    """La liste des champs exigés pour un cabinet chargé. Sans cabinet
    (personne orpheline), tout manque : on ne compose pas un DER sans
    intermédiaire."""
    if cabinet is None:
        return [Manque(champ, libelle) for champ, libelle in EXIGES]
    return manquants(cabinet)


def phrase(manques: list[Manque], visibles: int = 2) -> str:
    """« Capital social, Code NAF et 5 autres » : de quoi situer le trou
    sans réciter la fiche."""
    libelles = [m.libelle for m in manques]
    if len(libelles) <= visibles:
        return ", ".join(libelles)
    reste = len(libelles) - visibles
    return (
        f"{', '.join(libelles[:visibles])} et {reste} autre{'s' if reste > 1 else ''}"
    )
