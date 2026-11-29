"""Rafraîchit le miroir du registre national des gels et re-crible le
portefeuille.

À poser en cron, une fois par nuit, depuis backend/ :

    30 3 * * * uv run python -m app.rafraichir_gels_avoirs

CE QU'IL FAIT QU'UN APPEL À LA VOLÉE NE FERAIT JAMAIS : il RE-CRIBLE les
personnes déjà en portefeuille. C'est la vigilance constante -
un client propre à l'entrée en relation peut être sanctionné six mois plus
tard, et personne ne rappellerait l'API pour lui. Le cron, lui, le voit.

TROIS RÈGLES, chacune une décision :

1. **Rien à faire si la publication n'a pas bougé.** Le point d'API qui rend
   la date existe exactement pour ça : 12 Mo par nuit et plus de 25 000 lignes
   réécrites pour un fichier identique, ce serait payer cher.
2. **Une panne ne casse rien.** Le miroir de la veille reste en place avec sa
   date d'import. Ce module ne vide jamais rien sur un échec ; c'est le
   criblage qui décidera qu'il est périmé au bout d'une semaine, et qui le
   dira en rendant « indisponible ».
3. **Les LEADS ne sont pas criblés.** Un lead n'est pas une relation
   d'affaires : le cribler fabriquerait des correspondances à lever sur des
   noms achetés en masse, et noierait les vraies sous le bruit.
"""

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.db import Session
from app.battements import noter_passage
from app.journalisation import configurer_journalisation_cron, journaliser_evenement
from app.models.crm import Personne
from app.services import criblage
from app.services.gels_avoirs_api import ClientGelsAvoirs, ErreurRegistreGels
from app.services.personnes import non_archivee

__all__ = ["rafraichir", "principal", "ErreurRegistreGels"]

# Les statuts que le criblage couvre. « lead » en est absent, cf. l'en-tête.
STATUTS_CRIBLES: tuple[str, ...] = ("prospect", "client")


def rafraichir(session: SessionSql, tresor=None) -> dict:
    """Charge la publication si elle est neuve, puis re-crible.

    Rend un bilan plutôt que de lever : ce travail tourne sans personne
    devant l'écran, et son seul lecteur est un journal de cron.
    """
    tresor = tresor or ClientGelsAvoirs()
    bilan = {
        "charge": False,
        "registres": 0,
        "correspondances_neuves": 0,
        "erreur": None,
    }

    dernier = criblage.dernier_import(session)
    try:
        publication = tresor.derniere_publication_date()
    except ErreurRegistreGels as erreur:
        bilan["erreur"] = str(erreur)
        return bilan

    # Date illisible : on télécharge quand même. Mieux vaut un import de trop
    # qu'un import manqué parce que le Trésor a changé le format d'une chaîne.
    if (
        publication is not None
        and dernier is not None
        and dernier.publication_le >= publication
    ):
        return bilan

    try:
        flux = tresor.flux()
        trace = criblage.remplacer_le_registre(session, flux)
    except (ErreurRegistreGels, ValueError) as erreur:
        # `ValueError` vient de `registres` (un flux de forme inattendue) ou
        # de `refuser_une_liste_inexploitable` (vide, ou tronqué). Il lève
        # AVANT toute suppression, le miroir est donc intact ici.
        session.rollback()
        bilan["erreur"] = str(erreur)
        if isinstance(erreur, ValueError):
            # Une ligne au journal d'événements, pas seulement la sortie du
            # cron : la liste de la veille reste en vigueur et vieillit, et
            # l'exploitation doit le lire avant la péremption des sept jours.
            journaliser_evenement(
                "criblage_liste_inexploitable",
                raison=str(erreur),
                publication_le=publication.isoformat() if publication else None,
            )
        return bilan

    bilan["charge"] = True
    bilan["registres"] = trace.nb_registres
    bilan["correspondances_neuves"] = _recribler(session)
    session.commit()
    return bilan


def _recribler(session: SessionSql) -> int:
    """Crible tout le portefeuille et compte les correspondances NEUVES.

    Une par une et non en une requête d'ensemble : `cribler` porte la règle
    d'écartement par date et le respect des levées déjà posées, et la
    dupliquer en SQL ferait diverger les deux chemins - celui du cron et
    celui de l'écran.

    raccourci: une lecture par personne. Plafond : quelques milliers de
    personnes, ce qui tient largement dans une nuit. Upgrade : un
    rapprochement en une jointure d'ensemble, le jour où le portefeuille se
    compte en dizaines de milliers.
    """
    avant = _nb_correspondances(session)
    personnes = (
        session.execute(
            # Une fiche archivée par la suppression n'est plus une
            # relation suivie : sa preuve de criblage reste, rien ne s'y ajoute.
            sa.select(Personne).where(Personne.statut.in_(STATUTS_CRIBLES), non_archivee())
        )
        .scalars()
        .all()
    )
    for personne in personnes:
        criblage.cribler(session, personne)
    return _nb_correspondances(session) - avant


def _nb_correspondances(session: SessionSql) -> int:
    from app.models.criblage import CriblageCorrespondance

    return session.execute(
        sa.select(sa.func.count()).select_from(CriblageCorrespondance)
    ).scalar_one()


def principal() -> None:
    configurer_journalisation_cron()
    with Session() as session:
        bilan = rafraichir(session)
    if bilan["erreur"]:
        print(f"registre des gels : NON RAFRAÎCHI ({bilan['erreur']})")
        return
    # Passe réussie, chargement ou non : le battement (`app/battements.py`).
    noter_passage("rafraichir_gels_avoirs")
    if not bilan["charge"]:
        print("registre des gels : déjà à jour, rien à charger")
        return
    print(
        f"registre des gels : {bilan['registres']} registres chargés, "
        f"{bilan['correspondances_neuves']} correspondance(s) neuve(s)"
    )


if __name__ == "__main__":
    principal()
