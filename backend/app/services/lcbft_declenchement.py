"""Le déclenchement CONDITIONNEL du LCB-FT.

Quand il n'y a pas besoin, rien ne s'affiche ; quand il y a besoin, le
contrôle sort automatiquement. Le contrôle LCB-FT n'est pas une carte posée
sur chaque ligne et chaque fiche : il n'apparaît que si UN cas de la
procédure LCB-FT s'applique, et le CRM le décide lui-même à partir de ce
qu'il sait déjà.

CE QUI DÉCLENCHE, et d'où ça se lit. Les cas de la procédure qui sont des
FAITS déjà saisis ailleurs, pas des appréciations du conseiller :

- la **résidence fiscale hors de France** et la **PPE**, dans l'état civil
  de la fiche patrimoniale (`personne1.residenceFiscale`, `personne1.ppe`),
  et les mêmes faits sur le CONJOINT (`personne2`, une seule fiche pour le
  foyer ; la PPE vise le client, un proche ou un bénéficiaire effectif) ;
- une correspondance au registre national des gels.

Les cas de la procédure qui restent des appréciations (tiers payeur,
opération complexe, origine des fonds) ne se déduisent de rien : ils se
répondent DANS le contrôle, une fois celui-ci ouvert. Le pays à haut risque,
lui, se préremplit depuis la nationalité sur la base datée des listes
(`prefill_client`), sans rien déclencher. Ce module ne devine
pas ; s'il ne sait pas, il ne déclenche pas. (Le PRÉ-REMPLISSAGE est un
autre sujet : une origine des fonds déjà écrite au dossier réglementaire ou
une pièce d'identité déposée se reportent dans les réponses, sans jamais
rien déclencher - cf. `prefill_dossier`.)
"""

import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Utilisateur
from app.models.reglementaire import DossierReglementaire, PieceDossier
from app.services import bilan_foyer, criblage, lcbft, pays_a_risque
from app.services.pieces_depot import ID_PIECE_IDENTITE
from app.services.rapports import donnees_bilan

# Les codes de résidence fiscale de l'état civil sont CEUX du questionnaire
# LCB-FT (`lcbft.RESIDENCES`) : la réponse se pré-remplit sans traduction.
RESIDENCES_ETRANGERES: frozenset[str] = frozenset({"ue_eee", "hors_ue"})

# Le vocabulaire fermé du front (`StatutPro`, FicheClient.tsx) : « Sans
# activité » est le seul statut sans revenu d'activité qui ne soit pas la
# retraite, que la procédure exclut expressément.
STATUT_SANS_ACTIVITE = "Sans activité"

# Le statut professionnel de la fiche traduit dans le vocabulaire du
# questionnaire (`lcbft.SITUATIONS`), qui est plus court : ni fonctionnaire
# ni profession libérale n'y ont d'entrée propre. Le rapprochement est celui
# du sens - un fonctionnaire est salarié, une profession libérale est
# indépendante - et le conseiller garde la main : le champ reste modifiable.
# « Étudiant » n'a pas d'antécédent côté fiche, la liste du LCB-FT le porte
# quand même : le conseiller le choisit lui-même.
SITUATION_PAR_STATUT_PRO: dict[str, str] = {
    "Salarié(e)": "salarie",
    "Fonctionnaire": "salarie",
    "TNS": "independant",
    "Profession libérale": "independant",
    "Dirigeant(e) de société": "dirigeant",
    "Retraité(e)": "retraite",
    STATUT_SANS_ACTIVITE: "sans_activite",
    "Demandeur d'emploi": "sans_activite",
}


@dataclass(frozen=True)
class Motif:
    """Un cas de la procédure qui déclenche. `motif` est la clé stable, `libelle` ce
    que l'écran montre au conseiller."""

    motif: str
    libelle: str


@dataclass(frozen=True)
class Declenchement:
    requis: bool
    motifs: list[Motif] = field(default_factory=list)
    # Ce que le CRM sait déjà et impose au contrôle : la résidence fiscale,
    # la PPE. Le conseiller ne recopie pas ce que la fiche porte.
    prefill: dict[str, Any] = field(default_factory=dict)


def _etat_civil(bilan: dict[str, Any]) -> dict[str, Any]:
    etat_civil = bilan.get("personne1")
    return etat_civil if isinstance(etat_civil, dict) else {}


def bilan_lu_pour(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> dict[str, Any]:
    """Le bilan de la personne (`lire_bilan`), ses deux blocs d'état civil
    lus PAR MEMBRE : `personne1` est le sien, `personne2` celui de son
    conjoint, par la règle du bilan du couple
    (`donnees_bilan.etats_civils_vus_de`).

    Sur un foyer, `personne1` du bilan servi
    est la propre fiche du membre, vide pour le second quand son état civil
    est saisi chez le porteur. Son contrôle ne se préremplissait pas
    (`prefill: {}`) et sa résidence fiscale étrangère ne le déclenchait pas,
    alors que le porteur, lui, la lisait en « conjoint ». Tout ce qui lit
    l'état civil pour le LCB-FT passe par ici."""
    bilan = bilan_foyer.lire_bilan(session, utilisateur, personne)
    sien, conjoint = donnees_bilan.etats_civils_vus_de(
        session, utilisateur, personne, bilan
    )
    # LES FAITS QUI DÉCLENCHENT NE SE PERDENT PAS : le bloc du conjoint ne
    # reprend la saisie de cette fiche que sous le même prénom, et sa propre
    # fiche prime. Un « Conjoint saisi sur cette fiche (sans prénom) » PPE ou
    # résident à l'étranger déclenchait avant cette lecture ; manquer un motif
    # coûte plus cher qu'un contrôle de trop. Union des seuls faits positifs.
    saisi_ici = bilan.get("personne2")
    if isinstance(saisi_ici, dict):
        conjoint = dict(conjoint)
        if saisi_ici.get("ppe") is True:
            conjoint["ppe"] = True
        if (
            saisi_ici.get("residenceFiscale") in RESIDENCES_ETRANGERES
            and conjoint.get("residenceFiscale") not in RESIDENCES_ETRANGERES
        ):
            conjoint["residenceFiscale"] = saisi_ici["residenceFiscale"]
    return {**bilan, "personne1": sien, "personne2": conjoint}


def _etat_civil_conjoint(bilan: dict[str, Any]) -> dict[str, Any]:
    conjoint = bilan.get("personne2")
    return conjoint if isinstance(conjoint, dict) else {}


def motifs_client(bilan: dict[str, Any]) -> list[Motif]:
    """Les cas qui tiennent à la PERSONNE, lus dans son état civil, et ceux
    de son CONJOINT : le foyer est une seule fiche, et la PPE vise le client,
    un proche ou un bénéficiaire effectif. La fiche saisit la PPE
    et la résidence fiscale du conjoint (`personne2`) ; les lire ici est ce
    qui les fait compter. Le motif nomme le conjoint : le conseiller sait
    qui déclenche."""
    etat_civil = _etat_civil(bilan)
    conjoint = _etat_civil_conjoint(bilan)
    motifs: list[Motif] = []
    if etat_civil.get("residenceFiscale") in RESIDENCES_ETRANGERES:
        motifs.append(
            Motif("residence_fiscale_etrangere", "Résidence fiscale hors de France")
        )
    if etat_civil.get("ppe") is True:
        motifs.append(Motif("ppe", "Personne politiquement exposée"))
    if conjoint.get("residenceFiscale") in RESIDENCES_ETRANGERES:
        motifs.append(
            Motif(
                "residence_fiscale_etrangere_conjoint",
                "Résidence fiscale du conjoint hors de France",
            )
        )
    if conjoint.get("ppe") is True:
        motifs.append(
            Motif("ppe_conjoint", "Conjoint personne politiquement exposée")
        )
    return motifs


def prefill_client(bilan: dict[str, Any]) -> dict[str, Any]:
    """Ce que l'état civil impose au questionnaire : la résidence fiscale
    (même vocabulaire), la PPE quand elle est déclarée, la situation
    professionnelle quand le statut est saisi.

    TOUT CE QUI EST SU, ET RIEN DE PLUS : tout ce qui peut se préremplir
    se préremplit, et reste ajustable. La limite tient en une
    phrase : on ne pré-remplit que sur une donnée POSITIVEMENT saisie dans
    la fiche. Une case décochée n'impose pas « non » - `ppe` est un booléen
    qui vaut `false` avant toute saisie (`FicheClient.tsx`), et il ne
    distingue donc pas « non » de « jamais posée ». Répondre « non » à la
    place du conseiller sur une question qui l'engage réglementairement
    coûte plus cher que le clic qu'on lui épargnerait."""
    etat_civil = _etat_civil(bilan)
    prefill: dict[str, Any] = {}
    residence = etat_civil.get("residenceFiscale")
    if residence in {code for code, _ in lcbft.RESIDENCES}:
        prefill["residence_fiscale"] = residence
    if etat_civil.get("ppe") is True:
        prefill["ppe"] = "client"
    # La PPE du CONJOINT : la fiche du foyer la saisit
    # (`personne2.ppe`) et `motifs_client` la lit déjà. Dans le
    # vocabulaire du questionnaire (`lcbft.PPE_CAS`), le conjoint est « Un
    # membre de sa famille ou un proche » : `proche`. Le client PPE l'emporte
    # s'il l'est aussi (le `elif` garde la clé déjà posée : une seule
    # réponse, la plus directe), et une case décochée n'impose toujours
    # rien - même doctrine que `personne1.ppe`.
    elif _etat_civil_conjoint(bilan).get("ppe") is True:
        prefill["ppe"] = "proche"
    situation = SITUATION_PAR_STATUT_PRO.get(etat_civil.get("statutPro") or "")
    if situation is not None:
        prefill["situation_professionnelle"] = situation
    # La nationalité du client sur une liste du GAFI ou de l'Union (base datée
    # et relue, `services/pays_a_risque`) : la question n'est plus
    # jugée de mémoire. Un pays reconnu préremplit ; rien de reconnu ne
    # préremplit JAMAIS « aucun ».
    niveau = pays_a_risque.niveau_de_la_question([etat_civil.get("nationalite")])
    if niveau is not None:
        prefill["pays_liste"] = niveau
    return prefill


# L'origine des fonds du dossier réglementaire, traduite vers le vocabulaire
# fermé du questionnaire (`lcbft.ORIGINES_FONDS`). Le champ source est un
# TEXTE LIBRE (clé `donnees.lcbft.origineFonds`, aucune liste fermée côté
# front) : seules les formulations dont le sens ne se
# discute pas se traduisent - les libellés du référentiel eux-mêmes et les
# mots nus sans double lecture. Une phrase composée (« épargne et
# succession »), un montant, une formulation inconnue ne préremplissent
# RIEN : traduire un texte ambigu répondrait à la place du conseiller.
# JAMAIS `autre` : classer l'inconnu dans « autre » serait une réponse
# inventée, et « autre » pèse un point au barème (`lcbft._POINTS`).
# Clés NORMALISÉES (minuscules, sans accents, apostrophe droite).
ORIGINE_FONDS_PAR_TEXTE: dict[str, str] = {
    "revenus d'activite": "revenus_activite",
    "salaire": "revenus_activite",
    "salaires": "revenus_activite",
    "epargne": "epargne",
    "epargne constituee": "epargne",
    "cession d'actifs": "cession_actifs",
    "succession ou donation": "succession_donation",
    "succession": "succession_donation",
    "donation": "succession_donation",
    "heritage": "succession_donation",
    "indemnite": "indemnite",
}


def _normaliser_texte(texte: str) -> str:
    """Minuscules, sans accents, apostrophe typographique ramenée à la
    droite, espaces repliés : « Épargne  constituée » et « epargne
    constituee » sont le même texte."""
    sans_accents = "".join(
        c
        for c in unicodedata.normalize("NFKD", texte)
        if not unicodedata.combining(c)
    )
    return " ".join(sans_accents.lower().replace("’", "'").split())


def origine_fonds_depuis_texte(texte: object) -> str | None:
    """Le code `lcbft.ORIGINES_FONDS` que ce texte libre impose, ou None :
    ne pas savoir n'est pas savoir."""
    if not isinstance(texte, str):
        return None
    return ORIGINE_FONDS_PAR_TEXTE.get(_normaliser_texte(texte))


def _piece_identite_deposee(session: SessionSql, personne_id: uuid.UUID) -> bool:
    """Une pièce d'identité au référentiel des pièces, non
    supprimée. Deux colonnes la désignent selon le chemin d'arrivée :
    `type_piece` (portail de dépôt, id fin du référentiel) et `type` (enum
    historique du CGP) - la valeur est la même chaîne dans les deux."""
    return (
        session.execute(
            sa.select(sa.literal(True))
            .select_from(PieceDossier)
            .where(
                PieceDossier.personne_id == personne_id,
                PieceDossier.supprime_le.is_(None),
                sa.or_(
                    PieceDossier.type_piece == ID_PIECE_IDENTITE,
                    PieceDossier.type == ID_PIECE_IDENTITE,
                ),
            )
            .limit(1)
        ).scalar()
        is not None
    )


def prefill_dossier(session: SessionSql, personne: Personne) -> dict[str, Any]:
    """Ce que le DOSSIER (hors fiche patrimoniale) impose au questionnaire.
    Même doctrine que `prefill_client` : une donnée
    POSITIVEMENT saisie, jamais une déduction d'absence.

    - `origine_fonds` : le texte libre du dossier réglementaire
      (`donnees.lcbft.origineFonds`), traduit quand il est sans ambiguïté
      (cf. `ORIGINE_FONDS_PAR_TEXTE`) ;
    - `identite_verifiee` : une pièce d'identité DÉPOSÉE au dossier est une
      donnée positive - le champ reste éditable, le conseiller peut la juger
      périmée. L'absence de pièce n'impose JAMAIS `false` : ne pas avoir
      reçu la pièce n'est pas avoir constaté son absence.

    Servi au contrôle CLIENT (`declenchement_client`).

    Ce qui reste écarté, à dessein : `pays_liste` ici (la nationalité le
    préremplit, `prefill_client`, sur la base datée des listes), `coherence_patrimoine` et
    `secteur_activite_sensible` (appréciations du conseiller, pas des
    faits)."""
    prefill: dict[str, Any] = {}
    donnees = (
        session.execute(
            sa.select(DossierReglementaire.donnees).where(
                DossierReglementaire.personne_id == personne.id
            )
        ).scalar()
        or {}
    )
    lcbft_dossier = donnees.get("lcbft")
    if isinstance(lcbft_dossier, dict):
        origine = origine_fonds_depuis_texte(lcbft_dossier.get("origineFonds"))
        if origine is not None:
            prefill["origine_fonds"] = origine
    if _piece_identite_deposee(session, personne.id):
        prefill["identite_verifiee"] = True
    return prefill


def _dedoublonner(motifs: list[Motif]) -> list[Motif]:
    vus: set[str] = set()
    uniques: list[Motif] = []
    for motif in motifs:
        if motif.motif in vus:
            continue
        vus.add(motif.motif)
        uniques.append(motif)
    return uniques


def declenchement_client(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> Declenchement:
    """Le LCB-FT CLIENT (Conformité client) : les cas de la personne.
    Toujours dû (entrée en relation) : un client standard a lui aussi son
    contrôle."""
    bilan = bilan_lu_pour(session, utilisateur, personne)
    motifs = list(motifs_client(bilan))
    # UNE CORRESPONDANCE AU REGISTRE DES GELS DÉCLENCHE, ELLE AUSSI. Sans ce
    # motif, une personne rapprochée du registre national des gels mais au
    # dossier par ailleurs standard n'avait AUCUN contrôle dû : `rlab_manquant`
    # laissait signer, et la correspondance restait invisible - la seule
    # obligation dont l'effet est immédiat (le gel) était la seule que le
    # déclenchement ignorait. Le questionnaire porte pourtant `gel_avoirs` en
    # couperet : le cas vient de la procédure, pas d'ici.
    #
    # LECTURE SEULE (`etat_des_correspondances`, jamais `cribler`) : ce
    # chemin sert des GET, il ne pose rien. Les correspondances sont posées
    # par le cron de nuit et par `GET /personnes/{id}/criblage` ; une personne
    # jamais criblée n'a donc pas ce motif avant le prochain passage, et c'est
    # le cron qui borne ce délai à une nuit. Une correspondance LEVÉE ne
    # déclenche plus : un humain a tranché, la répéter crierait pour rien.
    #
    # UNE SOCIÉTÉ LIT AUSSI SES BÉNÉFICIAIRES EFFECTIFS ET SON DIRIGEANT
    # (`criblage.etat_des_correspondances_liees`) : le gel d'un associé s'étend à la
    # société qu'il détient.
    etat_criblage, _porteur = criblage.etat_des_correspondances_liees(
        session, personne
    )
    if etat_criblage == criblage.ETAT_RETENUE:
        motifs.append(
            Motif(
                "correspondance_gel_retenue",
                "Correspondance retenue au registre des gels",
            )
        )
    elif etat_criblage == criblage.ETAT_A_LEVER:
        motifs.append(
            Motif(
                "correspondance_gel_a_lever",
                "Correspondance au registre des gels à lever",
            )
        )
    motifs = _dedoublonner(motifs)
    # LE CONTRÔLE CLIENT EST DÛ POUR TOUT LE MONDE : à
    # l'entrée en relation, le LCB-FT client se fait toujours, dans
    # « Conformité client ». Les cas ci-dessus ne décident plus SI il est dû,
    # seulement ce qu'ils disent en plus ; sans eux, le seul motif est
    # l'entrée en relation.
    if not motifs:
        motifs.append(
            Motif(
                "entree_en_relation",
                "Contrôle obligatoire à l'entrée en relation",
            )
        )
    # La fiche d'abord, le dossier ensuite, et JAMAIS d'écrasement d'une clé
    # déjà posée (`setdefault`) : les deux sources sont disjointes
    # aujourd'hui, la garde tient le jour où elles ne le seront plus.
    prefill = prefill_client(bilan)
    for cle, valeur in prefill_dossier(session, personne).items():
        prefill.setdefault(cle, valeur)
    for cle, valeur in prefill_societe(session, utilisateur, personne).items():
        # Le pays le plus grave l'emporte : une liste noire venue d'un
        # bénéficiaire effectif ne s'efface pas sous une liste grise.
        if cle == "pays_liste" and valeur == "appel_action":
            prefill[cle] = valeur
        else:
            prefill.setdefault(cle, valeur)
    return Declenchement(requis=bool(motifs), motifs=motifs, prefill=prefill)


def prefill_societe(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> dict[str, Any]:
    """Ce que les personnes qui portent une SOCIÉTÉ imposent à son contrôle :
    la PPE et le pays à risque, lus dans l'état civil de ses bénéficiaires
    effectifs et de son dirigeant (`criblage.personnes_liees`). Vide pour une
    personne physique.

    Une société n'a pas d'état civil : sa fiche ne préremplissait ni l'un ni
    l'autre, et un bénéficiaire effectif exposé ou d'une nationalité listée
    passait sous silence. Le dirigeant exposé se range sous
    « Un bénéficiaire effectif », seule réponse du questionnaire qui désigne
    une personne de la société (`lcbft.PPE_CAS`) : à défaut d'autre, le
    représentant légal est le bénéficiaire effectif (art. R.561-1 CMF).

    Même doctrine que `prefill_client` : une donnée POSITIVEMENT saisie,
    jamais « non » ni « aucun » faute de rien reconnaître.
    """
    etats_civils = [
        _etat_civil(bilan_lu_pour(session, utilisateur, liee))
        for liee in criblage.personnes_liees(session, personne)
    ]
    prefill: dict[str, Any] = {}
    if any(etat_civil.get("ppe") is True for etat_civil in etats_civils):
        prefill["ppe"] = "beneficiaire_effectif"
    niveau = pays_a_risque.niveau_de_la_question(
        [etat_civil.get("nationalite") for etat_civil in etats_civils]
    )
    if niveau is not None:
        prefill["pays_liste"] = niveau
    return prefill
