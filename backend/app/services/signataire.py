"""Qui SIGNE pour une personne du CRM.

Le signataire d'une société peut être distinct de son dirigeant sur les
documents. Des gabarits et un envoi en signature qui ne connaîtraient que la
personne elle-même nommeraient la SOCIÉTÉ, qui ne tient pas un stylo.

UNE SEULE RÈGLE, lue ici par ses deux consommateurs (les variables de rendu
des gabarits, et les signataires par défaut de l'envoi en signature
sans corps), pour qu'un document et sa demande de signature ne
nomment jamais deux personnes différentes :

- personne PHYSIQUE : elle-même, la règle d'avant ne bouge pas ;
- personne MORALE : le signataire DÉSIGNÉ (`personne.signataire_id`, posé par
  `PUT /personnes/{societe}/signataire`), à défaut son DIRIGEANT
  (`dirigeant_id`), à défaut la société elle-même, comme avant.

LE REPLI PASSE PAR UNE PERSONNE, PAS PAR UNE CHAÎNE DE CARACTÈRES. Le
« Représentant légal signataire » du bloc 03 était un champ texte libre : le
sélecteur de signataire l'a remplacé, et la clé `representantLegal` a quitté
la fiche société. Le dirigeant est une personne reliée, il porte son nom, son
prénom et son email, et une correction sur SA fiche se répercute ici. Seule
`qualiteRepresentant` (« Président », « Gérant ») reste sur la fiche : c'est
un libellé de bulletin assureur, pas une identité.
"""

from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import BeneficiaireEffectif, Personne

QUALITE_BENEFICIAIRE = "Bénéficiaire effectif"
QUALITE_REPRESENTANT = "Représentant légal"


CIVILITES = ("M.", "Mme")


def civilite_de(session: SessionSql, personne: Personne) -> str:
    """« M. », « Mme », ou vide : LA lecture de la civilité, pour le bilan,
    le DER et les autres documents. Le bloc d'état civil de SA
    fiche d'abord (`personne1` de son bilan, ce que le conseiller corrige),
    la ligne CRM à défaut. Une société n'en a pas."""
    if personne.nature == "morale":
        return ""
    from app.services import bilan_foyer

    bloc = bilan_foyer.lire_bilan(session, None, personne).get("personne1")
    valeur = bloc.get("civilite") if isinstance(bloc, dict) else None
    if valeur in CIVILITES:
        return valeur
    return personne.civilite if personne.civilite in CIVILITES else ""


def _signataire(session: SessionSql, personne: Personne, qualite: str) -> dict[str, Any]:
    return {
        "personne_id": str(personne.id),
        "nom": personne.nom or "",
        "prenom": personne.prenom or "",
        "email": personne.email or "",
        "qualite": qualite,
        # L'accord des attestations (« Je soussignée ») : celle
        # de qui signe, vide quand elle n'est pas connue.
        "civilite": civilite_de(session, personne),
    }


def _qualite(
    session: SessionSql, societe: Personne, signataire: Personne, fiche: dict[str, Any]
) -> str:
    """La qualité imprimée sur le bulletin de l'assureur.

    LE DIRIGEANT L'EMPORTE quand il est les deux : sa capacité à engager la
    société vient de son mandat, pas de sa détention. `qualiteRepresentant`
    est le libellé exact que le conseiller a saisi (« Président »,
    « Gérant ») ; sans lui, le générique.
    """
    if signataire.id == societe.dirigeant_id:
        return (fiche.get("qualiteRepresentant") or "").strip() or QUALITE_REPRESENTANT
    rattache = session.execute(
        BeneficiaireEffectif.__table__.select().where(
            BeneficiaireEffectif.societe_id == societe.id,
            BeneficiaireEffectif.personne_id == signataire.id,
        )
    ).first()
    return QUALITE_BENEFICIAIRE if rattache is not None else QUALITE_REPRESENTANT


def signataire_de(
    session: SessionSql, personne: Personne, fiche: dict[str, Any] | None = None
) -> dict[str, Any]:
    """`nom`, `prenom`, `email`, `qualite` et `personne_id` (str) du
    signataire.

    JAMAIS D'ERREUR : une société sans désignation et sans dirigeant rend la
    société elle-même, le document se génère et signale ce qui manque.
    Un signataire qui aurait disparu de la base retombe de la
    même façon : `SET NULL` sur la colonne évite ce cas, la garde le couvre
    quand même.
    """
    fiche = fiche or {}
    if personne.nature == "morale":
        for candidat_id in (personne.signataire_id, personne.dirigeant_id):
            if candidat_id is None:
                continue
            candidat = session.get(Personne, candidat_id)
            if candidat is None:
                continue
            return _signataire(session, candidat, _qualite(session, personne, candidat, fiche))
    return _signataire(session, personne, "")
