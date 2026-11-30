"""Rassembler ce que la lettre de mission imprime.

La lettre de mission parle du cabinet et de la relation, pas du patrimoine :
sa matière est la fiche réglementaire (`services/fiche_cabinet`), le
conseiller en charge et le signataire du client. Aucune donnée patrimoniale
n'y entre - le bilan et le rapport d'adéquation portent déjà celles-là.

La garde de complétude du cabinet (409 `cabinet_incomplet`) tombe au
routeur, AVANT de composer, comme pour le DER.
"""

from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.erreurs import ErreurApi
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import DossierReglementaire
from app.schemas.cabinet import conditions_valides
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.rapports import donnees_der, lettre_mission, mentions
from app.services.signataire import signataire_de


def conditions_mission(
    session: SessionSql, personne: Personne, cabinet: Cabinet | None
) -> lettre_mission.MissionCif | None:
    """Les conditions de la mission CIF : celles du dossier du client
    d'abord, puis les conditions par défaut du cabinet, sinon rien. Un
    cabinet CIF sans aucune des deux ne peut pas composer sa lettre :
    422 `fiche_cabinet_incomplete`."""
    if cabinet is None or not cabinet.agrement_cif:
        return None
    dossier = session.get(DossierReglementaire, personne.id)
    # Une valeur stockée invalide vaut absente : celle du client cède à celle
    # du cabinet, et sans aucune valide, le 422 ci-dessous (jamais un 500).
    conditions = (
        conditions_valides((dossier.donnees or {}).get("mission_cif")) if dossier else None
    ) or conditions_valides(cabinet.conditions_mission_cif)
    if conditions is None:
        raise ErreurApi(
            "fiche_cabinet_incomplete",
            "Les conditions de la mission de conseil ne sont renseignées ni "
            "dans le dossier du client ni dans la fiche du cabinet.",
            422,
            {"conditions_mission_cif": "requises pour un cabinet CIF"},
        )
    # Article L. 541-8-1 du Code monétaire et financier : un conseil
    # indépendant ne se fait pas rémunérer par des tiers.
    if cabinet.conseil_cif_independant is True and conditions.mode_remuneration != "honoraires":
        raise ErreurApi(
            "fiche_cabinet_incomplete",
            "Un conseil indépendant n'est rémunéré que par honoraires : "
            "les conditions de la mission sont à corriger.",
            422,
            {"conditions_mission_cif": "un conseil indépendant n'est rémunéré que par honoraires"},
        )
    return lettre_mission.MissionCif(
        mode_remuneration=conditions.mode_remuneration,
        honoraires_montant=conditions.honoraires_montant,
        duree_mois=conditions.duree_mois,
        suivi_periodique=conditions.suivi_periodique,
    )


def rassembler(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    au: date | None = None,
) -> lettre_mission.Donnees:
    """La lettre de mission d'une personne, prête à composer. `au` : la
    date d'édition."""
    au = au or aujourdhui_paris()
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id
        else utilisateur
    )
    signataire = signataire_de(session, personne)
    return lettre_mission.Donnees(
        client=lettre_mission.Client(
            nom=(
                (personne.nom or "").strip()
                if personne.nature == "morale"
                else nom_affichage_py(personne.prenom, personne.nom)
            ),
            signataire=nom_affichage_py(signataire.get("prenom"), signataire.get("nom")),
            qualite=(signataire.get("qualite") or "").strip(),
            civilite=signataire.get("civilite") or "",
        ),
        conseiller=(
            nom_affichage_py(conseiller.prenom, conseiller.nom) if conseiller else ""
        ),
        cabinet=mentions.depuis_cabinet(cabinet),
        date_edition=au,
        lieu=donnees_der.ville(cabinet.adresse if cabinet else None),
        mission_cif=conditions_mission(session, personne, cabinet),
    )
