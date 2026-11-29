"""Le rafraîchissement nocturne du registre des gels.

CE QUE CE TRAVAIL FAIT, ET QU'UN APPEL À LA VOLÉE NE FERAIT JAMAIS : il
RE-CRIBLE la clientèle quand la liste bouge. C'est la vigilance constante
exigée en LCB-FT. Personne ne rappellerait l'API pour un client d'il y a six
mois ; le cron, lui, le fait toutes les nuits.

Trois comportements y sont tenus, et chacun a coûté une décision :

- **rien à faire si la publication n'a pas bougé** : 12 Mo par nuit pour
  rien, et 25 123 lignes réécrites, ce serait payer cher un fichier
  identique ;
- **une panne ne casse rien** : le miroir de la veille reste en place et
  garde sa date d'import. C'est le criblage qui décidera qu'il est périmé au
  bout d'une semaine, pas ce module ;
- **le re-criblage n'annule pas les levées** : sinon le conseiller relèverait
  les mêmes homonymes chaque matin.
"""

import logging
from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app import rafraichir_gels_avoirs
from app.models.criblage import (
    CriblageCorrespondance,
    GelAvoirsImport,
    GelAvoirsRegistre,
)
from app.services import criblage
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne
import pytest

pytestmark = pytest.mark.usefixtures("registre_vierge")


def _correspondances(session: SessionSql, personne) -> list[CriblageCorrespondance]:
    """Les correspondances DE CETTE PERSONNE, jamais un compte sur la table
    entière : la base de développement porte des données de démonstration, et
    une assertion globale y compterait des lignes qui ne sont pas du test.
    """
    return (
        session.execute(
            sa.select(CriblageCorrespondance).where(
                CriblageCorrespondance.personne_id == personne.id
            )
        )
        .scalars()
        .all()
    )


class TresorBouchon:
    """Le Trésor, réduit à ce que le travail lui demande."""

    def __init__(self, publication: date, noms: tuple[str, ...] = ("LAMBERT",)):
        self.publication = publication
        self.noms = noms
        self.appels_flux = 0

    def derniere_publication_date(self) -> date | None:
        return self.publication

    def flux(self) -> dict:
        self.appels_flux += 1
        return {
            "Publications": {
                "DatePublication": self.publication.isoformat(),
                "PublicationDetail": [
                    {
                        "IdRegistre": 1000 + rang,
                        "Nature": "Personne physique",
                        "Nom": nom,
                        "RegistreDetail": [
                            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Pascal"}]}
                        ],
                    }
                    for rang, nom in enumerate(self.noms)
                ],
            }
        }


class TresorEnPanne:
    def derniere_publication_date(self) -> date | None:
        raise rafraichir_gels_avoirs.ErreurRegistreGels("injoignable")

    def flux(self) -> dict:  # pragma: no cover - jamais atteint
        raise AssertionError("le flux ne doit pas être demandé")


def test_un_registre_neuf_se_charge_et_crible_le_portefeuille(
    session: SessionSql,
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    tresor = TresorBouchon(aujourdhui_paris())

    bilan = rafraichir_gels_avoirs.rafraichir(session, tresor)

    assert bilan["charge"] is True
    assert bilan["registres"] == 1
    assert len(_correspondances(session, personne)) == 1
    assert session.execute(sa.select(GelAvoirsRegistre)).first() is not None


def test_une_publication_inchangee_ne_retelecharge_rien(
    session: SessionSql,
) -> None:
    """12 Mo et 25 123 lignes réécrites pour un fichier identique : le point
    d'API qui rend la date existe exactement pour éviter ça."""
    tresor = TresorBouchon(aujourdhui_paris())
    rafraichir_gels_avoirs.rafraichir(session, tresor)
    appels_apres_premier = tresor.appels_flux

    bilan = rafraichir_gels_avoirs.rafraichir(session, tresor)

    assert bilan["charge"] is False
    assert tresor.appels_flux == appels_apres_premier


def test_une_publication_plus_fraiche_recharge(session: SessionSql) -> None:
    hier = aujourdhui_paris() - timedelta(days=1)
    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(hier))

    bilan = rafraichir_gels_avoirs.rafraichir(
        session, TresorBouchon(aujourdhui_paris(), noms=("LAMBERT", "GUILLOT"))
    )

    assert bilan["charge"] is True
    assert bilan["registres"] == 2


def test_une_panne_du_tresor_laisse_le_miroir_en_place(session: SessionSql) -> None:
    """Le miroir de la veille reste, avec sa date d'import : c'est le
    criblage qui décidera qu'il est périmé au bout d'une semaine, pas ce
    module. Rien ne doit être vidé sur une panne."""
    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(aujourdhui_paris()))
    avant = session.execute(sa.select(sa.func.count()).select_from(GelAvoirsRegistre)).scalar()

    bilan = rafraichir_gels_avoirs.rafraichir(session, TresorEnPanne())

    assert bilan["charge"] is False
    assert bilan["erreur"]
    apres = session.execute(sa.select(sa.func.count()).select_from(GelAvoirsRegistre)).scalar()
    assert apres == avant
    assert session.execute(sa.select(GelAvoirsImport)).first() is not None


def test_le_recriblage_n_annule_pas_une_levee(session: SessionSql) -> None:
    """Sinon le conseiller relèverait les mêmes homonymes chaque matin, et
    finirait par lever sans regarder."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(aujourdhui_paris()))
    trouvee = _correspondances(session, personne)[0]
    criblage.statuer(session, trouvee, "levee", None, "Homonyme, né en 1944")

    rafraichir_gels_avoirs.rafraichir(
        session, TresorBouchon(aujourdhui_paris() + timedelta(days=1))
    )

    lignes = _correspondances(session, personne)
    assert len(lignes) == 1
    assert lignes[0].statut == "levee"
    assert criblage.cribler(session, personne) == "aucune_correspondance"


def test_une_personne_qui_entre_dans_la_liste_est_trouvee_au_passage_suivant(
    session: SessionSql,
) -> None:
    """LE point du miroir. Le client était propre à l'entrée en relation ; il
    est sanctionné six mois plus tard, et c'est le cron qui le voit."""
    personne = make_personne(session, nom="Guillot", prenom="Bruno")
    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(aujourdhui_paris()))
    assert criblage.cribler(session, personne) == "aucune_correspondance"

    rafraichir_gels_avoirs.rafraichir(
        session,
        TresorBouchon(aujourdhui_paris() + timedelta(days=1), noms=("GUILLOT",)),
    )

    assert len(_correspondances(session, personne)) == 1
    assert criblage.cribler(session, personne) == "correspondance_a_lever"


def test_les_leads_ne_sont_pas_cribles(session: SessionSql) -> None:
    """Un lead n'est pas encore une relation d'affaires : le cribler
    fabriquerait des correspondances à lever sur des noms achetés en masse,
    et noierait les vraies."""
    lead = make_personne(session, nom="Lambert", prenom="Pascal", statut="lead")

    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(aujourdhui_paris()))

    assert _correspondances(session, lead) == []


class TresorVide(TresorBouchon):
    """Une publication datée du jour, sans une ligne : page tronquée ou
    format changé."""

    def flux(self) -> dict:
        self.appels_flux += 1
        return {
            "Publications": {
                "DatePublication": self.publication.isoformat(),
                "PublicationDetail": [],
            }
        }


def test_une_publication_vide_laisse_le_miroir_et_le_dit_au_journal(
    session: SessionSql, caplog
) -> None:
    """« Une liste qu'on ne sait pas lire n'est pas une liste » : le
    miroir de la veille reste, et
    l'exploitation le lit au journal, pas seulement dans la sortie du cron."""
    hier = aujourdhui_paris() - timedelta(days=1)
    rafraichir_gels_avoirs.rafraichir(session, TresorBouchon(hier))

    with caplog.at_level(logging.INFO, logger="crm"):
        bilan = rafraichir_gels_avoirs.rafraichir(session, TresorVide(aujourdhui_paris()))

    assert bilan["charge"] is False
    assert bilan["erreur"]
    assert session.execute(sa.select(GelAvoirsRegistre)).first() is not None
    assert criblage.dernier_import(session).publication_le == hier
    assert [
        enregistrement
        for enregistrement in caplog.records
        if getattr(enregistrement, "evenement", {}).get("type")
        == "criblage_liste_inexploitable"
    ]
