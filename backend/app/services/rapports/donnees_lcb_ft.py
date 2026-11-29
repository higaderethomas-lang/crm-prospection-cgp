"""Rassembler ce que le rapport LCB-FT du client imprime (`rapport_lcb_ft.py`).

Sa matière : le dernier contrôle FIGÉ (`services/lcbft_controle`, seul à
faire foi), le criblage du registre national des gels (`services/criblage`)
et l'état civil de la fiche patrimoniale.

TROIS RÈGLES, et chacune vient d'un module amont :

1. **Le niveau se LIT dans la ligne figée, jamais recalculé**
   (`lcbft_controle.niveau_effectif`) : le barème est indicatif, il
   bougera, et un document opposable ne doit pas changer de conclusion à
   la relecture.
2. **Le criblage se REJOUE au moment de composer** (`criblage.cribler`,
   le même geste que l'écran) : le document date ce qu'il affirme. Un
   registre périmé retombe sur la dernière correspondance connue
   (`etat_des_correspondances`), et un registre jamais chargé se dit
   tel quel - jamais un feu vert inventé.
3. **Ce qui manque se dit, il ne s'invente pas** : pas de contrôle figé,
   pas de pièce, pas de déclaration PPE - le rassembleur rend du vide
   typé, et le composeur écrit « information non renseignée à ce jour ». Le
   déclenchement (`lcbft_declenchement`) est lu pour distinguer « dû et
   absent » de « aucun cas du mémo ne l'exige ».
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import BeneficiaireEffectif, Personne, QuestionnaireEnvoi
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import PieceDossier
from app.services import (
    bilan_foyer, criblage, lcbft, lcbft_controle, lcbft_declenchement, reglementaire,
)
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.rapports import donnees_bilan, donnees_der, formats, mentions
from app.services.rapports.mentions import IdentiteCabinet
from app.services.signataire import signataire_de

# Les libellés de résidence fiscale de l'état civil sont les codes du
# questionnaire (`lcbft.RESIDENCES`) : une seule table les traduit.
_LIBELLES_RESIDENCE = dict(lcbft.RESIDENCES)


@dataclass(frozen=True)
class Criblage:
    """Ce que le registre national des gels dit au moment de composer.

    `etat` : une valeur de `lcbft.CRIBLAGE`, ou vide quand rien ne peut
    être affirmé (registre jamais chargé ET aucune correspondance connue).
    `perime` : le miroir a plus de sept jours, l'état est celui du dernier
    criblage connu."""

    etat: str
    registre_du: date | None
    perime: bool


@dataclass(frozen=True)
class Controle:
    """Un contrôle LCB-FT FIGÉ, prêt à imprimer : les réponses libellées
    dans les mots du formulaire, les couperets, le score et le niveau qui
    fait foi. Tout est LU dans la ligne (`questionnaire_envoi`), rien n'est
    recalculé."""

    fige_le: date
    engage_par: str
    # (question, réponse libellée), dans l'ordre du référentiel, réponses
    # renseignées seulement.
    reponses: tuple[tuple[str, str], ...]
    # Les cas du mémo qui ont mordu, par libellé.
    couperets: tuple[str, ...]
    score: int
    seuil_renforcee: int
    detail_score: tuple[str, ...]
    niveau_calcule: str
    niveau_effectif: str
    visio_requise: bool
    niveau_retenu: str = ""
    retenu_motif: str = ""
    # La réponse « pièce d'identité vérifiée » du contrôle, par sa CLÉ stable
    # (`identite_verifiee`) et non par son libellé : le composeur la citait en
    # scannant les libellés, et une reformulation dans `lcbft.QUESTIONS`
    # l'aurait fait disparaître en silence. Vide quand
    # la question n'a pas été renseignée.
    identite_verifiee: str = ""


@dataclass(frozen=True)
class PersonneLiee:
    """Une personne PHYSIQUE qui détient ou représente une personne morale :
    son représentant légal ou l'un de ses bénéficiaires effectifs. C'est
    sur elles que se lit la vigilance PPE, pas
    sur la société (articles L. 561-5 et R. 561-7 du Code monétaire et
    financier).

    `ppe` : ce que la personne a DÉCLARÉ pour elle-même (son contrôle arrêté
    d'abord, sa fiche à défaut) : « Oui », « Non » ou « Proche d'une personne
    politiquement exposée » ; vide quand rien n'a été recueilli."""

    nom: str
    personne_id: uuid.UUID | None = None
    qualite: str = ""
    part_detenue: Decimal | None = None
    ppe: str = ""


@dataclass(frozen=True)
class DonneesClient:
    """Le rapport LCB-FT du CLIENT (vigilance à l'entrée en relation et
    pendant la relation), prêt à composer."""

    client_nom: str
    conseiller: str
    cabinet: IdentiteCabinet
    date_edition: date
    criblage: Criblage
    lieu: str = ""
    # L'identité et son support, lus sur la personne et l'état civil de la
    # fiche patrimoniale. Vides quand rien n'est renseigné : le document
    # le dit.
    date_naissance: date | None = None
    profession: str = ""
    adresse: str = ""
    nationalite: str = ""
    residence_fiscale: str = ""
    piece_identite: str = ""
    # La déclaration PPE, DÉCLARATIVE (aucun prestataire de vérification).
    # Vide = jamais recueillie ; sinon le libellé de ce
    # qui a été déclaré (contrôle figé d'abord, fiche à défaut).
    ppe_declare: str = ""
    controle: Controle | None = None
    # Le contrôle est-il DÛ (un cas du mémo se lit dans le dossier) : sert
    # à distinguer « dû et absent » de « rien ne l'exige ».
    controle_du: bool = False
    # LA PERSONNE MORALE. Son identité se lit dans l'audit de son dirigeant
    # (`societe_origine_id`, bloc 02) : elle n'en garde aucune copie. Ni
    # nationalité ni résidence fiscale
    # de particulier ; la PPE se lit sur ses personnes liées.
    morale: bool = False
    forme_juridique: str = ""
    siret: str = ""
    siege: str = ""
    activite: str = ""
    # Le signataire désigné, à défaut le dirigeant ; nul quand la
    # société n'a ni l'un ni l'autre.
    representant: PersonneLiee | None = None
    beneficiaires: tuple[PersonneLiee, ...] = ()
    kbis_depose: bool = False


def criblage_du_jour(session: SessionSql, personne: Personne) -> Criblage:
    """Crible la personne et date le résultat, comme l'écran le fait.

    `cribler` écrit les correspondances neuves : le geste est le même que
    celui du questionnaire, et il est voulu - un rapport de vigilance qui
    n'interroge pas le registre n'en est pas un. Registre périmé : on
    retombe sur la dernière correspondance connue (même repli que
    `lcbft_controle.verifier_le_criblage`), et l'état reste vide quand
    rien n'a jamais été su. Une société répond aussi de ses bénéficiaires
    effectifs et de son dirigeant (`criblage.criblage_retenu`), comme au
    contrôle qu'on fige."""
    dernier = criblage.dernier_import(session)
    etat, perime, _porteur = criblage.criblage_retenu(session, personne)
    return Criblage(
        etat=etat,
        registre_du=dernier.importe_le if dernier is not None else None,
        perime=perime,
    )


def _libelle_reponse(question: dict, valeur: object) -> str:
    """La réponse dans les mots du formulaire : le libellé de l'option, un
    Oui/Non, un montant en euros. Une valeur hors référentiel s'imprime
    telle quelle (mieux vaut un slug qu'un silence, règle de
    `lcbft.libelles_des_erreurs`)."""
    if question["type"] == "single":
        return dict(question["options"]).get(valeur, str(valeur))
    if question["type"] == "bool":
        return "Oui" if valeur is True else "Non"
    if question["type"] == "montant":
        return formats.euros(valeur)
    return str(valeur)


def controle_imprime(session: SessionSql, envoi: QuestionnaireEnvoi) -> Controle:
    """La ligne figée, traduite pour l'impression."""
    reponses = envoi.reponses or {}
    score = envoi.score or {}
    engage = (
        session.get(Utilisateur, envoi.valide_par) if envoi.valide_par else None
    )
    return Controle(
        fige_le=aujourdhui_paris(envoi.valide_le),
        engage_par=nom_affichage_py(engage.prenom, engage.nom) if engage else "",
        reponses=tuple(
            (question["question"], _libelle_reponse(question, reponses[question["cle"]]))
            for question in lcbft.QUESTIONS
            if reponses.get(question["cle"]) not in (None, "", [], {})
        ),
        couperets=tuple(
            c.get("libelle", c.get("motif", ""))
            for c in (score.get("couperets") or [])
        ),
        score=int(score.get("score") or 0),
        seuil_renforcee=int(score.get("seuil_renforcee") or lcbft.SEUIL_RENFORCEE),
        detail_score=tuple(score.get("detail_score") or []),
        niveau_calcule=score.get("niveau") or "",
        niveau_effectif=lcbft_controle.niveau_effectif(envoi) or "",
        visio_requise=bool(score.get("visio_requise")),
        niveau_retenu=envoi.niveau_retenu or "",
        retenu_motif=envoi.retenu_motif or "",
        identite_verifiee=(
            ""
            if reponses.get("identite_verifiee") in (None, "", [], {})
            else _libelle_reponse(
                lcbft.question("identite_verifiee"),
                reponses["identite_verifiee"],
            )
        ),
    )


def _ppe_declare(envoi: QuestionnaireEnvoi | None, etat_civil: dict) -> str:
    """Ce que le client a DÉCLARÉ : la réponse du contrôle figé d'abord
    (elle engage le conseiller), la case de la fiche à défaut. Une case
    décochée ne dit pas « non » (elle ne distingue pas « non » de « jamais
    posée », doctrine de `lcbft_declenchement.prefill_client`) : vide."""
    if envoi is not None:
        valeur = (envoi.reponses or {}).get("ppe")
        if valeur not in (None, ""):
            return dict(lcbft.PPE_CAS).get(valeur, str(valeur))
    if etat_civil.get("ppe") is True:
        return "Le client lui-même"
    return ""


def _ppe_de_la_personne(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> str:
    """La PPE qu'une personne liée à une société a déclarée POUR ELLE-MÊME :
    la réponse de son contrôle arrêté (« Le client lui-même » s'y lit
    « Oui »), la case de sa fiche à défaut. Même doctrine que `_ppe_declare` :
    une case décochée ne dit pas « non »."""
    envoi = lcbft_controle.dernier_controle(
        session, personne.id, lcbft_controle.MODELE_CLIENT
    )
    valeur = (envoi.reponses or {}).get("ppe") if envoi is not None else None
    if valeur not in (None, ""):
        return {
            "non": "Non",
            "client": "Oui",
            "proche": "Proche d'une personne politiquement exposée",
        }.get(valeur, dict(lcbft.PPE_CAS).get(valeur, str(valeur)))
    sien, _ = donnees_bilan.etats_civils_vus_de(session, utilisateur, personne)
    return "Oui" if sien.get("ppe") is True else ""


def _identite_de_la_societe(
    session: SessionSql, utilisateur: Utilisateur | None, societe: Personne
) -> dict:
    """La ligne de l'audit du dirigeant dont la société est née (bloc 02),
    lue dans son bilan servi ; vide sans dirigeant ni ligne d'origine."""
    dirigeant = (
        session.get(Personne, societe.dirigeant_id) if societe.dirigeant_id else None
    )
    if dirigeant is None or not societe.societe_origine_id:
        return {}
    lignes = bilan_foyer.lire_bilan(session, utilisateur, dirigeant).get("societes")
    return next(
        (
            ligne for ligne in (lignes if isinstance(lignes, list) else [])
            if isinstance(ligne, dict) and ligne.get("id") == societe.societe_origine_id
        ),
        {},
    )


def _kbis_depose(session: SessionSql, personne: Personne) -> bool:
    """Un extrait Kbis au dossier, non supprimé. Par `type_piece` (référentiel
    des pièces) : l'enum historique `type` ne le connaît pas."""
    return session.execute(
        sa.select(PieceDossier.id).where(
            PieceDossier.personne_id == personne.id,
            PieceDossier.supprime_le.is_(None),
            PieceDossier.type_piece == "kbis",
        ).limit(1)
    ).first() is not None


def _champs_de_la_morale(
    session: SessionSql, utilisateur: Utilisateur | None, societe: Personne
) -> dict:
    """Ce que le rapport d'une personne MORALE imprime en plus :
    son identité de société, son représentant, ses bénéficiaires effectifs."""
    audit = _identite_de_la_societe(session, utilisateur, societe)
    siege = ", ".join(
        p for p in (
            str(audit.get("siegeAdresse") or "").strip(),
            " ".join(
                q for q in (
                    str(audit.get("siegeCodePostal") or "").strip(),
                    str(audit.get("siegeCommune") or "").strip(),
                ) if q
            ),
        ) if p
    )
    # La fiche de la société porte `qualiteRepresentant` (« Président »,
    # « Gérant ») : sans elle, seul le libellé générique sortirait.
    signataire = signataire_de(
        session, societe, bilan_foyer.lire_bilan(session, utilisateur, societe)
    )
    # La société elle-même en repli (`signataire_de`) : personne ne la
    # représente, et le document le dit.
    represente = signataire.get("personne_id") != str(societe.id)
    representant = (
        PersonneLiee(
            nom=nom_affichage_py(signataire.get("prenom"), signataire.get("nom")),
            personne_id=uuid.UUID(signataire["personne_id"]),
            qualite=(signataire.get("qualite") or "").strip(),
            ppe=_ppe_de_la_personne(
                session, utilisateur,
                session.get(Personne, uuid.UUID(signataire["personne_id"])),
            ),
        )
        if represente
        else None
    )
    beneficiaires = tuple(
        PersonneLiee(
            nom=nom_affichage_py(personne.prenom, personne.nom),
            personne_id=personne.id,
            # La part saisie, à défaut la détention directe de l'audit :
            # la même lecture que l'écran.
            part_detenue=(
                liaison.part_detenue
                if liaison.part_detenue is not None
                else reglementaire.part_directe_auditee(
                    session, utilisateur, societe, personne
                )
            ),
            ppe=_ppe_de_la_personne(session, utilisateur, personne),
        )
        for liaison, personne in session.execute(
            sa.select(BeneficiaireEffectif, Personne)
            .join(Personne, Personne.id == BeneficiaireEffectif.personne_id)
            .where(BeneficiaireEffectif.societe_id == societe.id)
            .order_by(Personne.nom, Personne.prenom)
        ).all()
    )
    return {
        "morale": True,
        "forme_juridique": str(audit.get("forme") or "").strip(),
        "siret": str(audit.get("siret") or "").strip(),
        "siege": siege,
        "activite": str(audit.get("activite") or "").strip(),
        "representant": representant,
        "beneficiaires": beneficiaires,
        "kbis_depose": _kbis_depose(session, societe),
    }


def _adresse(personne: Personne, bilan: dict) -> str:
    """L'adresse imprimée : chaque partie de la ligne CRM, à défaut celle des
    coordonnées du foyer (`CLES_COORDONNEES`, la carte que le bilan imprime).
    Le second membre d'un foyer n'a souvent que sa ville au CRM : son rapport
    LCB-FT imprimait « 33200 Bordeaux » quand le bilan du même jour disait la
    rue."""

    def partie(colonne: str, cle: str) -> str:
        return (getattr(personne, colonne) or "").strip() or str(bilan.get(cle) or "").strip()

    return ", ".join(
        p for p in (
            partie("adresse", "adresse"),
            " ".join(
                q for q in (partie("code_postal", "codePostal"), partie("ville", "ville"))
                if q
            ),
        ) if p
    )


def rassembler_client(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    au: date | None = None,
) -> DonneesClient:
    """Le rapport LCB-FT d'une personne, prêt à composer. `au` : la date
    d'édition."""
    au = au or aujourdhui_paris()
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id
        else utilisateur
    )
    bilan = bilan_foyer.lire_bilan(session, utilisateur, personne)
    # SON état civil, par la règle du bilan du couple :
    # `personne1` du bilan servi est vide pour le second membre d'un foyer.
    etat_civil, _ = donnees_bilan.etats_civils_vus_de(
        session, utilisateur, personne, bilan
    )
    envoi = lcbft_controle.dernier_controle(
        session, personne.id, lcbft_controle.MODELE_CLIENT
    )
    controle = controle_imprime(session, envoi) if envoi is not None else None
    piece = " ".join(
        p for p in (
            (etat_civil.get("pieceIdentite") or "").strip(),
            f"n° {etat_civil.get('numPiece', '').strip()}"
            if (etat_civil.get("numPiece") or "").strip() else "",
        ) if p
    )
    signataire = signataire_de(session, personne)
    return DonneesClient(
        client_nom=(
            (personne.nom or "").strip()
            if personne.nature == "morale"
            else nom_affichage_py(personne.prenom, personne.nom)
        ) or nom_affichage_py(signataire.get("prenom"), signataire.get("nom")),
        conseiller=(
            nom_affichage_py(conseiller.prenom, conseiller.nom) if conseiller else ""
        ),
        cabinet=mentions.depuis_cabinet(cabinet),
        date_edition=au,
        criblage=criblage_du_jour(session, personne),
        lieu=donnees_der.ville(cabinet.adresse if cabinet else None),
        date_naissance=personne.date_naissance,
        profession=(personne.profession or "").strip(),
        adresse=_adresse(personne, bilan),
        nationalite=(etat_civil.get("nationalite") or "").strip(),
        residence_fiscale=_LIBELLES_RESIDENCE.get(
            etat_civil.get("residenceFiscale") or "", ""
        ),
        piece_identite=piece,
        ppe_declare=_ppe_declare(envoi, etat_civil),
        controle=controle,
        controle_du=lcbft_declenchement.declenchement_client(
            session, utilisateur, personne
        ).requis,
        **(
            _champs_de_la_morale(session, utilisateur, personne)
            if personne.nature == "morale"
            else {}
        ),
    )
