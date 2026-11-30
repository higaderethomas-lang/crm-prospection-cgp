"""La consommation de l'IA d'un périmètre de cabinets, lue sur le journal du
coût (`appel_ia`) : carte « Consommation Mistral » des Réglages. Une estimation d'après la grille de `couts.py`, jamais la facture.

Les agrégats se font en SQL (sommes filtrées, GROUP BY). Python ne range que
des groupes déjà sommés : l'usage se lit sur l'appelant (`fichier:fonction`),
une vingtaine de valeurs au plus.

Les jours et les mois sont ceux de Paris (`horloge`), comme le plafond du jour.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, datetime, time, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.organisation import Utilisateur
from app.models.plateforme import AppelIA
from app.services.horloge import FUSEAU_PARIS, heure_paris_sql
from app.services.ia import couts

JOURS_DE_LA_COURBE = 30

# L'usage d'un appel, lu sur son appelant (premier cadre hors de la porte,
# `journal.appelant`) et son modèle. La première règle qui répond l'emporte.
# Un appelant nouveau tombe dans « Autres usages » : l'appel reste compté.
USAGES: tuple[tuple[str, str], ...] = (
    ("transcription", "Transcription audio"),
    ("avis_imposition", "Lecture des avis d'imposition"),
    ("analyse_rdv", "Analyse des rendez-vous"),
    ("pieces", "Lecture des pièces"),
    ("conformite_cabinet", "Conformité du cabinet"),
    ("autre", "Autres usages"),
)
_LIBELLES = dict(USAGES)


def usage_de(appelant: str, modele: str) -> str:
    if modele in couts.PRIX_PAR_MINUTE_USD:
        return "transcription"
    if "_analyser_avis_imposition" in appelant or "lecture_pieces/avis_imposition" in appelant:
        return "avis_imposition"
    if "analyse_rdv" in appelant:
        return "analyse_rdv"
    if appelant.startswith(
        ("services/mistral_ocr.py", "services/lecture_pieces/", "routers/depot.py")
    ):
        return "pieces"
    if "conformite_cabinet" in appelant:
        return "conformite_cabinet"
    return "autre"


def _debut(jour: date) -> datetime:
    return datetime.combine(jour, time(0), tzinfo=FUSEAU_PARIS)


def _sommes(condition: sa.ColumnElement[bool] | None = None) -> list[sa.ColumnElement]:
    """Appels, jetons d'entrée, de sortie, pages, secondes d'audio, coût,
    restreints à `condition` (FILTER) quand elle est donnée."""

    def filtre(expression):
        return expression if condition is None else expression.filter(condition)

    return [
        filtre(sa.func.count()),
        sa.func.coalesce(filtre(sa.func.sum(AppelIA.jetons_entree)), 0),
        sa.func.coalesce(filtre(sa.func.sum(AppelIA.jetons_sortie)), 0),
        sa.func.coalesce(filtre(sa.func.sum(AppelIA.pages)), 0),
        sa.func.coalesce(filtre(sa.func.sum(AppelIA.secondes_audio)), 0.0),
        sa.func.coalesce(filtre(sa.func.sum(AppelIA.cout_eur_ht)), 0.0),
    ]


def _agregat(valeurs) -> dict:
    appels, entree, sortie, pages, secondes, cout = valeurs
    return {
        "appels": int(appels),
        "jetons_entree": int(entree),
        "jetons_sortie": int(sortie),
        "pages": int(pages),
        "secondes_audio": float(secondes),
        "cout_eur_ht": float(cout),
    }


def _ajouter(cumul: dict, agregat: dict) -> None:
    for cle, valeur in agregat.items():
        cumul[cle] = cumul.get(cle, 0) + valeur


def consommation(
    session: SessionSql,
    *,
    cabinets: list[uuid.UUID] | None,
    maintenant: datetime,
    hors_cabinet_de: uuid.UUID | None = None,
    seulement_de: uuid.UUID | None = None,
) -> dict:
    """`cabinets` : le périmètre (None : tous les appels, hors cabinet compris).
    `hors_cabinet_de` : ajoute les appels hors cabinet de CET utilisateur (un
    conseiller de plusieurs cabinets n'a pas de cabinet sûr, `plafond`).
    `seulement_de` : vue personnelle, les seuls appels de
    cet utilisateur dans le périmètre, et aucune ventilation par conseiller.
    `maintenant` : l'instant de la lecture (les tests le fixent)."""
    jour = maintenant.astimezone(FUSEAU_PARIS).date()
    debut_jour = _debut(jour)
    fin = _debut(jour + timedelta(days=1))
    debut_7j = _debut(jour - timedelta(days=6))
    debut_30j = _debut(jour - timedelta(days=JOURS_DE_LA_COURBE - 1))
    premier_du_mois = jour.replace(day=1)
    debut_mois = _debut(premier_du_mois)
    debut_mois_precedent = _debut((premier_du_mois - timedelta(days=1)).replace(day=1))

    perimetre = [AppelIA.le < fin]
    if cabinets is not None:
        dans_le_perimetre = AppelIA.cabinet_id.in_(cabinets)
        if hors_cabinet_de is not None:
            dans_le_perimetre = sa.or_(
                dans_le_perimetre,
                sa.and_(AppelIA.cabinet_id.is_(None), AppelIA.utilisateur_id == hors_cabinet_de),
            )
        perimetre.append(dans_le_perimetre)
    if seulement_de is not None:
        perimetre.append(AppelIA.utilisateur_id == seulement_de)
    du_mois = [*perimetre, AppelIA.le >= debut_mois]

    periodes = {
        "aujourd_hui": AppelIA.le >= debut_jour,
        "sept_jours": AppelIA.le >= debut_7j,
        "mois_en_cours": AppelIA.le >= debut_mois,
        "mois_precedent": sa.and_(AppelIA.le >= debut_mois_precedent, AppelIA.le < debut_mois),
    }
    colonnes = [colonne for condition in periodes.values() for colonne in _sommes(condition)]
    ligne = session.execute(
        sa.select(*colonnes).where(
            *perimetre, AppelIA.le >= min(debut_mois_precedent, debut_30j)
        )
    ).one()
    rendu_periodes = {
        nom: _agregat(ligne[i * 6 : (i + 1) * 6]) for i, nom in enumerate(periodes)
    }

    par_usage: dict[str, dict] = {}
    for appelant, modele, *valeurs in session.execute(
        sa.select(AppelIA.appelant, AppelIA.modele, *_sommes())
        .where(*du_mois)
        .group_by(AppelIA.appelant, AppelIA.modele)
    ):
        _ajouter(par_usage.setdefault(usage_de(appelant, modele), {}), _agregat(valeurs))

    par_conseiller = []
    if seulement_de is None:
        par_conseiller = [
            {"utilisateur_id": uid, "prenom": prenom, "nom": nom, **_agregat(valeurs)}
            for uid, prenom, nom, *valeurs in session.execute(
                sa.select(AppelIA.utilisateur_id, Utilisateur.prenom, Utilisateur.nom, *_sommes())
                .outerjoin(Utilisateur, Utilisateur.id == AppelIA.utilisateur_id)
                .where(*du_mois)
                .group_by(AppelIA.utilisateur_id, Utilisateur.prenom, Utilisateur.nom)
            )
        ]
        par_conseiller.sort(key=lambda c: -c["cout_eur_ht"])

    jour_paris = sa.cast(heure_paris_sql(AppelIA.le), sa.Date)
    lus = {
        un_jour: (int(appels), float(cout))
        for un_jour, appels, cout in session.execute(
            sa.select(
                jour_paris,
                sa.func.count(),
                sa.func.coalesce(sa.func.sum(AppelIA.cout_eur_ht), 0.0),
            )
            .where(*perimetre, AppelIA.le >= debut_30j)
            .group_by(jour_paris)
        )
    }
    par_jour = []
    for decalage in range(JOURS_DE_LA_COURBE - 1, -1, -1):
        un_jour = jour - timedelta(days=decalage)
        appels, cout = lus.get(un_jour, (0, 0.0))
        par_jour.append({"jour": un_jour, "appels": appels, "cout_eur_ht": cout})

    jours_du_mois = calendar.monthrange(jour.year, jour.month)[1]
    cout_du_mois = rendu_periodes["mois_en_cours"]["cout_eur_ht"]
    return {
        "jour": jour,
        "periodes": rendu_periodes,
        "par_usage": sorted(
            (
                {"usage": code, "libelle": _LIBELLES[code], **agregat}
                for code, agregat in par_usage.items()
            ),
            key=lambda u: -u["cout_eur_ht"],
        ),
        "par_conseiller": par_conseiller,
        "par_jour": par_jour,
        "jours_ecoules": jour.day,
        "jours_du_mois": jours_du_mois,
        "projection_mois_eur_ht": cout_du_mois / jour.day * jours_du_mois,
        "plafond_journalier_eur_ht": reglages.ia_plafond_journalier_eur_ht,
        "tarifs_du": couts.TARIFS_RELEVES_LE,
    }
