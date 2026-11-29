"""Pot commun des leads et règles RGPD.

Le pot commun est l'ensemble des leads d'un cabinet SANS conseiller : visibles
et appelables par tout le cabinet (périmètre `restreindre_aux_cabinets`).

Les règles :

- fin de mois : les injoignables, les pas intéressés et les leads jamais
  appelés partent au pot commun ;
- relance à plus de 3 mois, ou 3 mois sans action : le lead part au pot ;
- jamais au pot : RDV, hors cible, opposition ;
- depuis le pot, un RDV ou une relance à moins de 3 mois fait entrer le lead
  dans le portefeuille de celui qui appelle ;
- une opposition bloque le numéro définitivement, conservée sous forme
  d'empreinte ;
- chaque lead porte sa source, sa base légale, sa date de collecte et sa
  date de purge.
"""

import hashlib
import re
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.activite import AppelLead
from app.models.crm import OppositionTelephone, Personne
from app.models.organisation import UtilisateurCabinet
from app.services.appels_lead import _ajouter_mois
from app.services.horloge import FUSEAU_PARIS

#: Trois mois : au-delà, une relance ou un silence rendent le lead au pot.
MOIS_AVANT_POT = 3

#: Durée de conservation d'un lead, comptée depuis la collecte
#: (recommandation CNIL pour la prospection B2B : trois ans). raccourci: la
#: date de purge ne recule pas au dernier contact ; upgrade si le besoin se présente.
ANS_DE_CONSERVATION = 3

#: Base légale posée quand la source n'en dit rien (prospection B2B).
BASE_LEGALE_PAR_DEFAUT = "Intérêt légitime"

#: Les statuts qui partent au pot à la clôture du mois.
STATUTS_CLOTURE = frozenset({"nouveau", "injoignable", "pas_interesse"})

#: Les statuts qui n'y vont jamais.
JAMAIS_AU_POT = frozenset({"rdv_pris", "hors_cible", "opposition"})

LIBELLE_DONNEES_PURGEES = "Données purgées"


# --- Empreinte des numéros en opposition ------------------------------------


def numero_normalise(telephone: str | None) -> str | None:
    """Les chiffres du numéro, à la française : `+33 6 12...`, `0033 6...` et
    `06 12...` donnent la même chaîne. Nul si rien de composable."""
    if not telephone:
        return None
    chiffres = re.sub(r"[^0-9]", "", telephone)
    if chiffres.startswith("0033"):
        chiffres = "0" + chiffres[4:]
    elif chiffres.startswith("33") and len(chiffres) == 11:
        chiffres = "0" + chiffres[2:]
    return chiffres or None


def empreinte_telephone(telephone: str | None) -> str | None:
    numero = numero_normalise(telephone)
    if numero is None:
        return None
    return hashlib.sha256(numero.encode()).hexdigest()


def enregistrer_opposition(session: SessionSql, telephone: str | None) -> None:
    empreinte = empreinte_telephone(telephone)
    if empreinte is None:
        return
    session.execute(
        insert(OppositionTelephone)
        .values(empreinte=empreinte)
        .on_conflict_do_nothing(index_elements=["empreinte"])
    )


def retirer_opposition(session: SessionSql, telephone: str | None) -> None:
    """Annulation d'un appel « opposition » posé par erreur : l'empreinte part,
    sauf si un autre lead de ce numéro reste en opposition."""
    empreinte = empreinte_telephone(telephone)
    if empreinte is None:
        return
    numero = numero_normalise(telephone)
    for autre in session.scalars(
        sa.select(Personne.telephone).where(
            Personne.statut_lead == "opposition", Personne.telephone.is_not(None)
        )
    ):
        if numero_normalise(autre) == numero:
            return
    session.execute(sa.delete(OppositionTelephone).where(OppositionTelephone.empreinte == empreinte))


def numero_en_opposition(session: SessionSql, telephone: str | None) -> bool:
    empreinte = empreinte_telephone(telephone)
    if empreinte is None:
        return False
    return session.get(OppositionTelephone, empreinte) is not None


def refuser_numero_en_opposition(session: SessionSql, telephone: str | None) -> None:
    if numero_en_opposition(session, telephone):
        raise ErreurApi(
            "numero_en_opposition",
            "Ce numéro a fait opposition : il ne peut plus être contacté.",
            409,
            {"telephone": "numéro en opposition"},
        )


# --- Champs RGPD à l'entrée d'un lead ---------------------------------------


def poser_rgpd_par_defaut(personne: Personne, aujourdhui: date) -> None:
    """Base légale, date de collecte et date de purge, quand l'entrée (saisie,
    import) ne les fournit pas. Ne remplace jamais une valeur donnée."""
    if not personne.base_legale:
        personne.base_legale = BASE_LEGALE_PAR_DEFAUT
    if personne.date_collecte is None:
        personne.date_collecte = aujourdhui
    if personne.date_purge is None:
        personne.date_purge = _ajouter_mois(personne.date_collecte, 12 * ANS_DE_CONSERVATION)


# --- Attribution et pot commun ----------------------------------------------


def remettre_au_pot(personne: Personne) -> None:
    if personne.conseiller_id is not None:
        personne.conseiller_precedent_id = personne.conseiller_id
    personne.conseiller_id = None


def reprendre_depuis_le_pot(
    session: SessionSql,
    personne: Personne,
    auteur_id: uuid.UUID | None,
    resultat: str,
    date_prevue: datetime | None,
    aujourdhui: date,
) -> None:
    """Un RDV, ou une relance à moins de trois mois, pris sur un lead du pot
    le fait entrer dans le portefeuille de celui qui appelle, s'il porte un
    portefeuille DANS le cabinet du lead (conseiller ou titulaire) : une
    assistante, un rôle groupe ou un confrère d'un autre cabinet laissent le
    lead au pot."""
    if personne.conseiller_id is not None or auteur_id is None:
        return
    porte_un_portefeuille = session.scalar(
        sa.select(UtilisateurCabinet.utilisateur_id).where(
            UtilisateurCabinet.utilisateur_id == auteur_id,
            UtilisateurCabinet.cabinet_id == personne.cabinet_id,
            UtilisateurCabinet.role.in_(("conseiller", "titulaire")),
        )
    )
    if porte_un_portefeuille is None:
        return
    if resultat == "rdv":
        personne.conseiller_id = auteur_id
        return
    if resultat == "a_relancer" and date_prevue is not None:
        jour = date_prevue.astimezone(FUSEAU_PARIS).date()
        if jour < _ajouter_mois(aujourdhui, MOIS_AVANT_POT):
            personne.conseiller_id = auteur_id


def _condition_lead_actif(cabinets: list[uuid.UUID]) -> list[sa.ColumnElement[bool]]:
    return [
        Personne.statut == "lead",
        Personne.archive.is_(False),
        # Supprimé mais archivé : hors de tout pot, de tout compte.
        Personne.archivee_le.is_(None),
        Personne.conseiller_id.is_not(None),
        Personne.cabinet_id.in_(cabinets),
        sa.or_(Personne.statut_lead.is_(None), Personne.statut_lead.not_in(JAMAIS_AU_POT)),
    ]


def _condition_trois_mois(aujourdhui: date) -> sa.ColumnElement[bool]:
    """Relance à plus de trois mois, ou trois mois sans action."""
    limite_relance = _ajouter_mois(aujourdhui, MOIS_AVANT_POT)
    seuil_silence = _ajouter_mois(aujourdhui, -MOIS_AVANT_POT)
    debut_seuil = datetime.combine(seuil_silence, datetime.min.time(), tzinfo=FUSEAU_PARIS)
    return sa.or_(
        sa.and_(Personne.statut_lead == "a_rappeler", Personne.date_relance > limite_relance),
        sa.and_(
            Personne.statut_lead == "a_rappeler",
            sa.func.coalesce(Personne.statut_lead_depuis, Personne.created_at) < debut_seuil,
        ),
    )


def _basculer(session: SessionSql, conditions: list[sa.ColumnElement[bool]]) -> int:
    """Passe au pot les leads qui remplissent `conditions`, en gardant leur
    dernier conseiller. Rend le nombre de leads déplacés."""
    resultat = session.execute(
        sa.update(Personne)
        .where(*conditions)
        .values(
            conseiller_precedent_id=Personne.conseiller_id,
            conseiller_id=None,
        )
        .execution_options(synchronize_session=False)
    )
    return resultat.rowcount or 0


def cloturer_le_mois(
    session: SessionSql, cabinets: list[uuid.UUID], aujourdhui: date
) -> int:
    """La clôture de fin de mois : injoignables, pas intéressés et jamais
    appelés au pot, plus la règle des trois mois. Ne commit pas."""
    if not cabinets:
        return 0
    return _basculer(
        session,
        [
            *_condition_lead_actif(cabinets),
            sa.or_(
                Personne.statut_lead.in_(STATUTS_CLOTURE),
                Personne.statut_lead.is_(None),
                _condition_trois_mois(aujourdhui),
            ),
        ],
    )


def appliquer_regle_des_trois_mois(
    session: SessionSql, cabinets: list[uuid.UUID], aujourdhui: date
) -> int:
    """La seule règle des trois mois, sans attendre la fin du mois (passage
    quotidien). Ne commit pas."""
    if not cabinets:
        return 0
    return _basculer(
        session, [*_condition_lead_actif(cabinets), _condition_trois_mois(aujourdhui)]
    )


# --- Purge ------------------------------------------------------------------


def purger_leads_echus(session: SessionSql, aujourdhui: date) -> int:
    """Efface les données personnelles des leads dont la date de purge est
    atteinte. La ligne reste (journal d'appels, statistiques), vidée de tout
    ce qui identifie la personne et archivée. Les prospects et clients ne
    sont jamais touchés : leur conservation suit leur propre régime. Ne
    commit pas."""
    resultat = session.execute(
        sa.update(Personne)
        .where(
            Personne.statut == "lead",
            Personne.date_purge.is_not(None),
            Personne.date_purge <= aujourdhui,
            Personne.nom != LIBELLE_DONNEES_PURGEES,
        )
        .values(
            nom=LIBELLE_DONNEES_PURGEES,
            prenom=None,
            civilite=None,
            telephone=None,
            email=None,
            linkedin_url=None,
            photo_url=None,
            titre_poste=None,
            date_naissance=None,
            entreprise=None,
            entreprise_ville=None,
            entreprise_siren=None,
            entreprise_naf=None,
            entreprise_activite=None,
            entreprise_forme=None,
            entreprise_effectif=None,
            entreprise_ca=None,
            entreprise_resultat=None,
            annee_naissance=None,
            entreprise_exercice=None,
            entreprise_region=None,
            entreprise_autres=None,
            societe_op_nom=None,
            societe_op_siren=None,
            societe_op_ca=None,
            commentaire_import=None,
            adresse=None,
            ville=None,
            code_postal=None,
            profession=None,
            notes_objectifs=None,
            archive=True,
        )
        .returning(Personne.id)
        .execution_options(synchronize_session=False)
    )
    purges = list(resultat.scalars())
    if purges:
        # Les commentaires d'appel nomment souvent la personne : effacés aussi.
        session.execute(
            sa.update(AppelLead)
            .where(AppelLead.personne_id.in_(purges))
            .values(commentaire=None)
            .execution_options(synchronize_session=False)
        )
    return len(purges)

