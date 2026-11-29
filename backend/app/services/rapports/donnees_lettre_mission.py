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
from app.models.organisation import Cabinet, Utilisateur
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.rapports import donnees_der, lettre_mission, mentions
from app.services.signataire import signataire_de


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
    )
