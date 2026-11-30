"""Rassembler ce que la convention RTO imprime.

Comme la lettre de mission, la convention parle du cabinet et de la relation,
pas du patrimoine : la fiche réglementaire, le conseiller en charge, le
signataire du client, et deux champs propres à la RTO (la rémunération et son
barème). Elle est réservée aux cabinets CIF : 422 `statut_cif_requis` sinon.
"""

from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.crm import Personne
from app.models.organisation import Cabinet, Utilisateur
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.rapports import convention_rto, donnees_der, mentions
from app.services.rapports.lettre_mission import Client
from app.services.signataire import signataire_de


def exiger_statut_cif(session: SessionSql, personne: Personne) -> Cabinet:
    """Le cabinet de la personne, s'il est CIF ; 422 `statut_cif_requis`."""
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    if cabinet is None or not cabinet.agrement_cif:
        raise ErreurApi(
            "statut_cif_requis", "La convention RTO est réservée aux cabinets CIF.", 422
        )
    return cabinet


def _bareme(cabinet: Cabinet) -> tuple[convention_rto.LigneBareme, ...]:
    return tuple(
        convention_rto.LigneBareme(
            libelle=(ligne.get("libelle") or "").strip(),
            montant=(ligne.get("montant") or "").strip(),
        )
        for ligne in (cabinet.rto_bareme or [])
    )


def rassembler(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    au: date | None = None,
) -> convention_rto.Donnees:
    """La convention RTO d'une personne, prête à composer. `au` : la date
    d'édition."""
    au = au or aujourdhui_paris()
    cabinet = exiger_statut_cif(session, personne)
    remuneration = cabinet.rto_remuneration
    bareme = _bareme(cabinet)
    if remuneration not in ("aucune", "honoraires") or (
        remuneration == "honoraires" and not bareme
    ):
        raise ErreurApi(
            "fiche_cabinet_incomplete",
            "Les conditions de rémunération de la réception-transmission "
            "d'ordres ne sont pas renseignées dans la fiche du cabinet.",
            422,
            {"rto_remuneration": "à renseigner, avec un barème en cas d'honoraires"},
        )
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id
        else utilisateur
    )
    signataire = signataire_de(session, personne)
    return convention_rto.Donnees(
        client=Client(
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
        lieu=donnees_der.ville(cabinet.adresse),
        remuneration=remuneration,
        bareme=bareme if remuneration == "honoraires" else (),
    )
