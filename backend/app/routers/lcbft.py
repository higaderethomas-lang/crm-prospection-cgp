"""Le contrôle LCB-FT vu de l'écran.

**AUCUNE ROUTE PUBLIQUE, ET ÇA NE SE NÉGOCIE PAS.** Il est interdit
d'informer le client (interdiction de divulgation) : ni un niveau de
vigilance, ni un motif de couperet, ni une correspondance de criblage ne
sortent par le portail ou par un mail. Ce routeur est authentifié et le
restera.

**LE CONSEILLER REMPLIT ICI** : le LCB-FT n'est pas une déclaration du
client, c'est un contrôle interne dont le conseiller répond et sur lequel il
s'engage.
"""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Response
from sqlalchemy.orm import Session as SessionSql

from app.auth import UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.crm import QuestionnaireEnvoi
from app.models.organisation import Utilisateur
# La lecture des correspondances du criblage, avec leur registre et leur auteur :
# une seule forme servie, ici comme sur `GET /personnes/{id}/criblage`.
from app.routers.criblage import _correspondances as correspondances_criblage
from app.schemas.lcbft import (
    Controle,
    CorpsControle,
    CorpsEvaluation,
    EtatLcbft,
    Evaluation,
)
from app.services import lcbft, lcbft_controle, lcbft_declenchement, questionnaires_pdf
from app.services.personnes import (
    exiger_le_droit_de_figer_lcbft,
    nom_affichage_py,
    personne_du_perimetre,
    peut_figer_lcbft,
)
from app.services.reglementaire import rendre_pdf
from app.services.securite_fichiers import entete_disposition

router = APIRouter()


def _element(envoi: QuestionnaireEnvoi, nom_auteur: str | None) -> Controle:
    """Le contrôle tel qu'il a été FIGÉ. Aucun recalcul : le barème bougera,
    et un niveau relu à travers le barème du jour ferait changer un dossier
    déjà signé."""
    score = envoi.score or {}
    return Controle(
        id=envoi.id,
        modele=envoi.modele,
        niveau=lcbft_controle.niveau_effectif(envoi),
        niveau_calcule=score.get("niveau"),
        niveau_retenu=envoi.niveau_retenu,
        retenu_motif=envoi.retenu_motif,
        couperets=score.get("couperets", []),
        score=score.get("score", 0),
        seuil_renforcee=score.get("seuil_renforcee", 0),
        visio_requise=bool(score.get("visio_requise")),
        justificatifs_requis=score.get("justificatifs_requis", []),
        engagement_le=envoi.engagement_le,
        engage_par_nom=nom_auteur,
        valide_le=envoi.valide_le,
    )


def _controles(session: SessionSql, personne_id: uuid.UUID) -> list[Controle]:
    lignes = session.execute(
        sa.select(QuestionnaireEnvoi, Utilisateur)
        .outerjoin(Utilisateur, Utilisateur.id == QuestionnaireEnvoi.valide_par)
        .where(
            QuestionnaireEnvoi.personne_id == personne_id,
            QuestionnaireEnvoi.modele.in_(tuple(lcbft_controle.MODELES_LCBFT)),
            QuestionnaireEnvoi.valide_le.is_not(None),
        )
        .order_by(QuestionnaireEnvoi.valide_le.desc(), QuestionnaireEnvoi.id.desc())
    ).all()
    return [
        _element(envoi, nom_affichage_py(auteur.prenom, auteur.nom) if auteur else None)
        for envoi, auteur in lignes
    ]


@router.get("/personnes/{personne_id}/lcbft", response_model=EtatLcbft)
def lire_lcbft(
    personne_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> EtatLcbft:
    """Le dernier contrôle de chaque niveau, et l'historique.

    `client` NUL n'est PAS « vigilance normale » : un contrôle absent ne se
    lit jamais comme un contrôle réussi (« pas de RLAB = pas d'exécution »).

    `requis` dit si le contrôle client est DÛ : sur un
    dossier standard il ne l'est pas, et l'écran ne montre rien.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    historique = _controles(session, personne.id)
    declenchement = lcbft_declenchement.declenchement_client(
        session, utilisateur, personne
    )

    client = next(
        (c for c in historique if c.modele == lcbft_controle.MODELE_CLIENT), None
    )
    return EtatLcbft(
        client=client,
        historique=historique,
        requis=declenchement.requis,
        motifs=[
            {"motif": m.motif, "libelle": m.libelle} for m in declenchement.motifs
        ],
        prefill=declenchement.prefill,
        correspondances=correspondances_criblage(session, personne.id),
        peut_controler_lcbft=peut_figer_lcbft(session, utilisateur, personne),
    )


@router.post("/personnes/{personne_id}/lcbft/evaluation", response_model=Evaluation)
def evaluer_lcbft(
    personne_id: uuid.UUID,
    corps: CorpsEvaluation,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Evaluation:
    """Écran conseiller. Le niveau que ces
    réponses produiraient, SANS RIEN ÉCRIRE.

    Le conseiller doit LIRE le calcul avant de s'engager : le niveau retenu
    ne peut être que plus sévère que le calculé, ce qui suppose de
    le connaître avant de choisir. Le barème reste au serveur, l'écran ne le
    refait pas.

    Même validation qu'à l'enregistrement (422 sur un contrôle incomplet) :
    évaluer un dossier à trous rendrait un niveau que l'enregistrement
    refuserait ensuite.
    """
    personne_du_perimetre(session, utilisateur, personne_id)
    erreurs = lcbft.erreurs_de_validation(corps.reponses)
    if erreurs:
        raise ErreurApi(
            "champs_invalides",
            "Ce contrôle est incomplet.",
            422,
            {"reponses": lcbft.libelles_des_erreurs(erreurs)},
        )
    resultat = lcbft.scorer(corps.reponses)
    return Evaluation(
        niveau=resultat.niveau,
        couperets=[
            {"motif": c.motif, "libelle": c.libelle, "niveau": c.niveau}
            for c in resultat.couperets
        ],
        score=resultat.score,
        seuil_renforcee=resultat.seuil_renforcee,
        visio_requise=resultat.visio_requise,
        justificatifs_requis=list(resultat.justificatifs_requis),
    )


@router.post(
    "/personnes/{personne_id}/lcbft", response_model=Controle, status_code=201
)
def enregistrer_lcbft(
    personne_id: uuid.UUID,
    corps: CorpsControle,
    session: SessionDep,
    utilisateur: UtilisateurDep,
) -> Controle:
    """Le conseiller fige un contrôle et s'engage sur son
    niveau.

    UNE LIGNE NEUVE À CHAQUE APPEL. Un second contrôle ne corrige pas le
    premier, il s'y ajoute : la vigilance est constante, et
    l'historique est ce qu'un contrôleur vient lire.
    """
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    exiger_le_droit_de_figer_lcbft(session, utilisateur, personne)

    if not corps.engagement:
        raise ErreurApi(
            "champs_invalides",
            "Le conseiller doit s'engager sur le niveau de vigilance.",
            422,
            {"engagement": "requis"},
        )

    envoi = lcbft_controle.enregistrer(
        session,
        personne.id,
        corps.modele,
        corps.reponses,
        engage_par=utilisateur.id,
        niveau_retenu=corps.niveau_retenu,
        retenu_motif=corps.retenu_motif,
    )
    session.commit()
    return _element(envoi, nom_affichage_py(utilisateur.prenom, utilisateur.nom))


@router.get("/questionnaires/{envoi_id}/pdf")
def pdf_du_controle(
    envoi_id: uuid.UUID, session: SessionDep, utilisateur: UtilisateurDep
) -> Response:
    """Le RÉSUMÉ imprimable d'un contrôle LCB-FT client figé.

    Seul questionnaire gardé dans ce périmètre : un `questionnaire_envoi` de
    famille `client` et de modèle `lcbft_client`. Tout autre envoi rend 404,
    comme un envoi d'une personne hors périmètre ou pas encore figé.

    RENDU À LA DEMANDE, RIEN N'EST STOCKÉ : le document se déduit de la
    ligne figée, il est le même à chaque fois."""
    envoi = session.get(QuestionnaireEnvoi, envoi_id)
    if (
        envoi is None
        or envoi.famille != "client"
        or envoi.modele not in lcbft_controle.MODELES_LCBFT
    ):
        raise introuvable("Contrôle introuvable.")
    # Le périmètre se lit sur la PERSONNE de l'envoi (404 hors périmètre).
    personne_du_perimetre(session, utilisateur, envoi.personne_id)
    if envoi.valide_le is None:
        raise introuvable("Ce contrôle n'a pas encore été figé.")
    nom_fichier = questionnaires_pdf.nom_de_fichier_envoi(session, envoi)
    html = questionnaires_pdf.construire_html_envoi(session, envoi)
    # Transaction refermée avant l'impression (invariant 9) : une connexion
    # du pool ne reste pas prise pendant les secondes du rendu.
    session.commit()
    return Response(
        content=rendre_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": entete_disposition(nom_fichier, inline=True)},
    )
