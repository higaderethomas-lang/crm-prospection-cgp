"""Le contrôle LCB-FT figé : validation par le conseiller et engagement.

Le LCB-FT est un CONTRÔLE INTERNE, pas une déclaration du client : le
conseiller le remplit, en répond, et s'y ENGAGE.

Quatre conséquences, et chacune est une règle de ce module :

1. **Les réponses viennent du corps de la requête.** Il n'existe aucun
   magasin où le client les aurait écrites.
2. **L'engagement est obligatoire.** Figer un niveau de vigilance que
   personne ne signe, c'est produire un document réglementaire que personne
   n'assume.
3. **On peut MONTER, jamais descendre sous les couperets.** Le conseiller qui
   sent quelque chose que le questionnaire n'a pas vu doit pouvoir durcir,
   toujours. Ramener un refus proposé à « vigilance normale » d'un clic
   rendrait en revanche le questionnaire décoratif - et ce refus vient d'un
   gel retenu, d'un pays sous contre-mesures ou d'un client qui refuse de
   justifier ses fonds.
4. **Le criblage n'est pas une réponse de formulaire.** `gel_avoirs` est
   préremplie par le registre puis rendue éditable : le serveur la
   RÉCONCILIE, et refuse une valeur moins sévère que le criblage - celui du
   jour, ou à défaut la dernière correspondance connue quand le miroir est
   périmé (`verifier_le_criblage`). Sinon la règle 3 se contournait par le
   bas : il suffisait d'effacer le couperet au lieu de baisser le niveau, et
   une panne de cron l'aurait désarmée pour tout le réseau.
"""

import uuid
from dataclasses import asdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.journalisation import journaliser_evenement
from app.models.crm import Personne, QuestionnaireEnvoi
from app.services import criblage, lcbft
from app.services.personnes import nom_affichage_py
import sqlalchemy as sa

from app.services.lcbft_modeles import MODELE_CLIENT

# Le modèle de contrôle, et sa famille au sens de `questionnaire_envoi`.
MODELES_LCBFT: dict[str, str] = {
    MODELE_CLIENT: "client",
}


def _refuser(code: str, message: str, details=None) -> None:
    raise ErreurApi(code, message, 422, details)


def plus_grave(a: str, b: str) -> str:
    return a if lcbft.GRAVITE[a] >= lcbft.GRAVITE[b] else b


def verifier_la_retenue(calcule: str, retenu: str | None, motif: str | None) -> None:
    """Un niveau retenu se justifie, et il ne descend jamais sous le calcul.

    LE SENS QUI NE SE DISCUTE PAS EST LA MONTÉE. Descendre reviendrait à
    désarmer à la main un couperet réglementaire - or ces couperets sont
    précisément ce que la procédure impose sans discussion (PPE dès le 1er €, gel
    retenu, pays sous contre-mesures). Le conseiller qui juge le calcul trop
    sévère n'a pas à le contourner : il corrige la réponse qui l'a produit, ce
    qui laisse une trace, ou il escalade.
    """
    if retenu is None:
        return
    if retenu not in lcbft.NIVEAUX:
        _refuser(
            "champs_invalides",
            "Niveau de vigilance inconnu.",
            {"niveau_retenu": f"valeurs acceptées : {', '.join(lcbft.NIVEAUX)}"},
        )
    if not (motif or "").strip():
        _refuser(
            "champs_invalides",
            "Un niveau retenu différent du calcul doit être motivé.",
            {"retenu_motif": "requis"},
        )
    if plus_grave(calcule, retenu) != retenu:
        _refuser(
            "niveau_moins_severe",
            "Le niveau retenu ne peut pas être moins sévère que le niveau "
            "calculé. Corrigez la réponse qui le produit, ou escaladez.",
            {"niveau_calcule": calcule, "niveau_retenu": retenu},
        )


def verifier_le_criblage(
    session: SessionSql, personne_id: uuid.UUID, reponses: dict
) -> None:
    """Refuse une réponse `gel_avoirs` moins sévère que le criblage en cours.

    QUATRIÈME RÈGLE DE CE MODULE, et la même que la troisième vue d'un autre
    côté : on peut monter, jamais descendre sous un couperet. L'écran
    préremplit `gel_avoirs` avec l'état du criblage, puis la rend éditable
    comme n'importe quelle question ; rien ne la relisait ici. Un conseiller
    pouvait donc figer « aucune correspondance » sur une personne dont une
    correspondance est RETENUE en base : le refus proposé redevenait une
    vigilance normale, sans passer par `verifier_la_retenue` - qui ne
    surveille que le niveau, jamais les réponses - et sans laisser de trace.

    **REFUSER, JAMAIS RÉÉCRIRE.** Réécrire en silence produirait un contrôle
    que le conseiller n'a pas rempli et sur lequel il s'engage pourtant ; le
    réécrire en le disant supposerait un canal de retour que la route n'a pas.
    Un 422 nommé lui montre ce qu'il s'apprêtait à effacer, et rien n'est
    écrit.

    **UN REGISTRE PÉRIMÉ N'EST PAS UNE PORTE DE SORTIE.**
    `cribler` rend `indisponible` dès que le miroir a plus de sept jours ; en
    sortir là serait le seul chemin par lequel cette règle se contourne, et
    une panne de cron de huit jours la désarmerait pour tout le réseau. On
    retombe donc sur ce que le DERNIER criblage connu a trouvé
    (`criblage.etat_des_correspondances`) : les correspondances sont copiées,
    jamais pointées, elles survivent à la péremption comme au remplacement du
    miroir. Une correspondance retenue ou à lever mord toujours, registre à
    jour ou non ; une correspondance levée par un humain ne mord plus.

    **CE QU'ON NE SAIT PAS, ON LE DIT AU JOURNAL.** Registre indisponible ET
    aucune correspondance connue : le serveur ne peut rien affirmer, il laisse
    passer et écrit `lcbft_criblage_non_reconcilie`. C'est irréductible - une
    personne jamais criblée pendant la panne n'a pas d'histoire à relire - mais
    un couperet qu'on n'a pas pu vérifier ne doit pas disparaître en silence.
    La trace ne sort JAMAIS quand le criblage a pu se faire : elle dit « je
    n'ai pas pu vérifier », et du bruit ne se lirait plus.

    **LA MONTÉE RESTE LIBRE.** Un conseiller qui sait quelque chose que le
    registre ignore doit pouvoir durcir, ici comme sur le niveau.
    """
    personne = session.get(Personne, personne_id)
    if personne is None:
        return
    saisie = reponses.get("gel_avoirs")
    # Une SOCIÉTÉ répond aussi du criblage de ses bénéficiaires effectifs et
    # de son dirigeant (`criblage.criblage_retenu`, lignes directrices
    # DG Trésor-ACPR du 16/03/2026, point 141). Registre périmé : la dernière
    # correspondance connue.
    etat, perime, porteur = criblage.criblage_retenu(session, personne)
    if not etat:
        dernier = criblage.dernier_import(session)
        journaliser_evenement(
            "lcbft_criblage_non_reconcilie",
            personne_id=str(personne_id),
            gel_avoirs_saisi=saisie,
            dernier_import_le=(
                dernier.importe_le.isoformat() if dernier is not None else None
            ),
        )
        return
    # Une valeur hors référentiel a déjà été refusée par la validation des
    # réponses : ici, elle n'est simplement pas comparable.
    if saisie not in lcbft.GRAVITE_CRIBLAGE:
        return
    if lcbft.GRAVITE_CRIBLAGE[saisie] < lcbft.GRAVITE_CRIBLAGE[etat]:
        _refuser(
            "criblage_moins_severe",
            "Le criblage du registre national des gels dit "
            f"« {dict(lcbft.CRIBLAGE)[etat]} »"
            + (
                # Sans le nom, le conseiller cherche la correspondance sur la
                # fiche de la société, où elle n'est pas.
                f" pour {nom_affichage_py(porteur.prenom, porteur.nom)}, "
                "bénéficiaire effectif ou dirigeant de la société"
                if porteur.id != personne.id
                else ""
            )
            + (
                " (dernière correspondance connue, le registre n'a pas été "
                "rafraîchi depuis plus de sept jours)"
                if perime
                else ""
            )
            + " : la réponse saisie ne peut pas l'effacer. Levez la "
            "correspondance, ou reprenez la réponse.",
            {
                "gel_avoirs_saisi": saisie,
                "gel_avoirs_crible": etat,
                "registre_perime": perime,
            },
        )


def enregistrer(
    session: SessionSql,
    personne_id: uuid.UUID,
    modele: str,
    reponses: dict,
    engage_par: uuid.UUID,
    niveau_retenu: str | None = None,
    retenu_motif: str | None = None,
) -> QuestionnaireEnvoi:
    """Fige un contrôle LCB-FT, avec l'engagement de son conseiller.

    UNE LIGNE NEUVE À CHAQUE FOIS, jamais une retouche : la vigilance est
    constante, les contrôles se succèdent, et l'historique est ce
    qu'un contrôleur vient lire.

    RIEN N'EST ÉCRIT SI QUELQUE CHOSE CLOCHE : les réponses sont validées, le
    niveau retenu est vérifié, et seulement ensuite la ligne naît. Un contrôle
    à moitié figé serait pire qu'aucun contrôle.
    """
    famille = MODELES_LCBFT.get(modele)
    if famille is None:
        _refuser(
            "champs_invalides",
            f"Questionnaire inconnu : {modele}.",
            {"modele": f"valeurs acceptées : {', '.join(sorted(MODELES_LCBFT))}"},
        )
    erreurs = lcbft.erreurs_de_validation(reponses)
    if erreurs:
        _refuser(
            "champs_invalides",
            "Ce contrôle est incomplet : un contrôle opposable à moitié "
            "rempli est pire qu'aucun contrôle.",
            {"reponses": lcbft.libelles_des_erreurs(erreurs)},
        )

    verifier_le_criblage(session, personne_id, reponses)

    resultat = lcbft.scorer(reponses)
    verifier_la_retenue(resultat.niveau, niveau_retenu, retenu_motif)

    maintenant = datetime.now(timezone.utc)
    envoi = QuestionnaireEnvoi(
        personne_id=personne_id,
        famille=famille,
        modele=modele,
        demande_par=engage_par,
        # `valide_le` porte l'instant du contrôle ; `valide_par` dit que c'est
        # le CONSEILLER et non le client, ce qui est toute la différence entre
        # une déclaration et un contrôle interne.
        valide_le=maintenant,
        valide_par=engage_par,
        engagement_le=maintenant,
        reponses=reponses,
        score=asdict(resultat),
        niveau_retenu=niveau_retenu,
        retenu_motif=(retenu_motif or "").strip() or None,
    )
    session.add(envoi)
    session.flush()
    return envoi


def niveau_effectif(envoi: QuestionnaireEnvoi) -> str | None:
    """Le niveau qui fait foi : celui qu'un humain a retenu, sinon le calcul.

    LU DANS LA LIGNE, jamais recalculé. Le barème est « indicatif, à valider
    par le responsable LCB-FT » : il bougera, et un niveau recalculé à la
    lecture ferait changer un dossier déjà signé.
    """
    return niveau_qui_fait_foi(envoi.niveau_retenu, (envoi.score or {}).get("niveau"))


def niveau_qui_fait_foi(retenu: str | None, calcule: str | None) -> str | None:
    """La règle elle-même, une fois : le niveau retenu par un humain, sinon le
    calcul. `niveau_effectif` la lit sur la ligne, le résumé imprimé
    (`questionnaires_pdf._conclusion`) sur l'engagement et le score."""
    return retenu or calcule


def dernier_controle(
    session: SessionSql,
    personne_id: uuid.UUID,
    modele: str,
) -> QuestionnaireEnvoi | None:
    """Le dernier contrôle FIGÉ de ce modèle. Lui seul fait foi : la
    vigilance est constante. Lecture publique : le composeur du rapport
    LCB-FT (`rapports/donnees_lcb_ft`) imprime ce qu'il dit."""
    requete = sa.select(QuestionnaireEnvoi).where(
        QuestionnaireEnvoi.personne_id == personne_id,
        QuestionnaireEnvoi.modele == modele,
        QuestionnaireEnvoi.valide_le.is_not(None),
    )
    return session.execute(
        requete.order_by(
            QuestionnaireEnvoi.valide_le.desc(), QuestionnaireEnvoi.id.desc()
        ).limit(1)
    ).scalar_one_or_none()


def refus_propose(
    session: SessionSql,
    personne_id: uuid.UUID,
) -> str | None:
    """Ce qui BLOQUE (sans quoi un refus proposé ne bloquait ni l'avancement
    ni la signature). Le message à servir en 409
    `refus_lcbft` quand le dernier contrôle client propose le refus
    d'accompagnement ; None sinon.

    L'outil PROPOSE le refus, il ne le prononce pas : la relation
    n'est pas fermée, mais on n'avance pas, on ne signe pas et on n'envoie
    rien en signature tant qu'un humain n'a pas tranché. Trancher, c'est
    figer un NOUVEAU contrôle (corriger la réponse fautive laisse une trace)
    ou escalader hors de l'outil. Un contrôle plus récent au niveau normal
    ou renforcé lève le blocage de lui-même.
    """
    client = dernier_controle(session, personne_id, MODELE_CLIENT)
    if client is not None and niveau_effectif(client) == "refus_propose":
        return (
            "Le dernier contrôle LCB-FT client propose le refus "
            "d'accompagnement : ni avancée, ni signature, ni envoi en "
            "signature tant qu'un nouveau contrôle n'a pas conclu autrement."
        )
    return None


