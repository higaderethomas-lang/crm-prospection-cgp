"""Le criblage contre le miroir local du registre des gels.

CE QUE CE FICHIER TIENT : **le criblage ne
rend jamais « aucune correspondance » quand il ne sait pas.** Un registre
jamais importé, ou périmé, rend « indisponible ». Confondre les deux serait
donner un feu vert sur une absence d'information, et le moteur bascule
justement en vigilance renforcée sur « indisponible ».

Et la seconde règle, qui tient à la doctrine du repo : **une correspondance
est COPIÉE, jamais pointée**. Le registre se remplace à chaque publication ;
une correspondance qui pointerait une ligne partie de la liste disparaîtrait
avec elle, alors qu'elle est la preuve de ce qui a été trouvé, à une date.
"""

from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import (
    CriblageCorrespondance,
    GelAvoirsImport,
    GelAvoirsNom,
    GelAvoirsRegistre,
)
from app.services import criblage
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne
import pytest

pytestmark = pytest.mark.usefixtures("registre_vierge")


def _importer(
    session: SessionSql,
    nom: str = "CLEMENT",
    prenoms: tuple[str, ...] = ("Serge Andrew",),
    naissance: tuple[str, str, str] | None = ("20", "10", "1976"),
    id_registre: int = 4240,
    publication: date | None = None,
) -> None:
    """Un registre posé dans le miroir, par le même chemin que le cron."""
    detail = [{"TypeChamp": "PRENOM", "Valeur": [{"Prenom": p} for p in prenoms]}]
    if naissance:
        jour, mois, annee = naissance
        detail.append(
            {
                "TypeChamp": "DATE_DE_NAISSANCE",
                "Valeur": [{"Jour": jour, "Mois": mois, "Annee": annee}],
            }
        )
    flux = {
        "Publications": {
            "DatePublication": (publication or aujourdhui_paris()).isoformat(),
            "PublicationDetail": [
                {
                    "IdRegistre": id_registre,
                    "Nature": "Personne physique",
                    "Nom": nom,
                    "RegistreDetail": detail,
                }
            ],
        }
    }
    criblage.remplacer_le_registre(session, flux)


# --- L'import remplace, il n'empile pas -----------------------------------


def test_l_import_pose_le_registre_ses_noms_et_sa_publication(
    session: SessionSql,
) -> None:
    _importer(session)

    assert session.get(GelAvoirsRegistre, 4240) is not None
    noms = session.execute(sa.select(GelAvoirsNom.nom_normalise)).scalars().all()
    assert "clement" in noms
    assert "clement serge andrew" in noms
    dernier = criblage.dernier_import(session)
    assert dernier is not None
    assert dernier.nb_registres == 1


def test_un_second_import_remplace_le_precedent(session: SessionSql) -> None:
    """Le registre est un MIROIR, pas un journal : une personne retirée de la
    liste par le Trésor ne doit plus se rapprocher. Empiler la garderait
    gelée à vie chez nous."""
    _importer(session, id_registre=4240, nom="CLEMENT")
    _importer(session, id_registre=99, nom="LAMBERT", prenoms=("Pascal",))

    restants = session.execute(sa.select(GelAvoirsRegistre.id_registre)).scalars().all()
    assert restants == [99]
    noms = session.execute(sa.select(GelAvoirsNom.nom_normalise)).scalars().all()
    assert "clement" not in noms


def test_un_flux_de_forme_inattendue_ne_vide_pas_le_miroir(
    session: SessionSql,
) -> None:
    """La garde qui compte : un registre vidé, c'est un criblage qui rend
    « aucune correspondance » sur tout le portefeuille."""
    _importer(session)

    try:
        criblage.remplacer_le_registre(session, {"autre_chose": []})
    except ValueError:
        pass
    else:  # pragma: no cover - le test échoue plus bas si on passe ici
        raise AssertionError("un flux invalide doit lever")

    assert session.get(GelAvoirsRegistre, 4240) is not None


def _flux(*lignes: dict) -> dict:
    return {
        "Publications": {
            "DatePublication": aujourdhui_paris().isoformat(),
            "PublicationDetail": list(lignes),
        }
    }


def _ligne(id_registre: int, nom: str = "LAMBERT", **autres) -> dict:
    return {
        "IdRegistre": id_registre,
        "Nature": "Personne physique",
        "Nom": nom,
        "RegistreDetail": [],
        **autres,
    }


@pytest.mark.parametrize(
    "flux",
    [
        _flux(),
        _flux({"Nature": "Personne physique", "Nom": "LAMBERT", "RegistreDetail": []}),
    ],
    ids=["publication_vide", "aucun_id_registre"],
)
def test_une_liste_vide_ne_vide_pas_le_miroir(session: SessionSql, flux: dict) -> None:
    """Une liste qu'on ne sait pas lire n'est pas une liste : sans registre
    à poser, le miroir vidé et la trace du jour feraient passer tout le
    portefeuille « aucune correspondance »."""
    _importer(session)
    traces_avant = session.execute(
        sa.select(sa.func.count()).select_from(GelAvoirsImport)
    ).scalar_one()

    with pytest.raises(ValueError):
        criblage.remplacer_le_registre(session, flux)

    assert session.get(GelAvoirsRegistre, 4240) is not None
    assert (
        session.execute(sa.select(sa.func.count()).select_from(GelAvoirsImport)).scalar_one()
        == traces_avant
    )


def test_une_chute_de_plus_de_moitie_des_registres_est_refusee(
    session: SessionSql,
) -> None:
    """Un flux tronqué n'est pas une levée de sanctions en masse : le Trésor
    ne retire jamais la moitié de sa liste d'une publication à l'autre."""
    criblage.remplacer_le_registre(session, _flux(*(_ligne(100 + i) for i in range(5))))

    with pytest.raises(ValueError):
        criblage.remplacer_le_registre(session, _flux(_ligne(100), _ligne(101)))

    assert criblage.dernier_import(session).nb_registres == 5
    assert session.get(GelAvoirsRegistre, 104) is not None


def test_une_baisse_de_moitie_tout_au_plus_passe(session: SessionSql) -> None:
    criblage.remplacer_le_registre(session, _flux(*(_ligne(100 + i) for i in range(4))))

    trace = criblage.remplacer_le_registre(session, _flux(_ligne(100), _ligne(101)))

    assert trace.nb_registres == 2


# --- Plusieurs dates de naissance au registre ------------------------------


def _deux_dates(session: SessionSql) -> None:
    """Un registre aux identités multiples : deux dates complètes publiées."""
    criblage.remplacer_le_registre(
        session,
        _flux(
            _ligne(
                4250,
                RegistreDetail=[
                    {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Pascal"}]},
                    {
                        "TypeChamp": "DATE_DE_NAISSANCE",
                        "Valeur": [
                            {"Jour": "1", "Mois": "2", "Annee": "1950"},
                            {"Jour": "19", "Mois": "1", "Annee": "1944"},
                        ],
                    },
                ],
            )
        ),
    )


def test_une_seule_date_du_registre_qui_concorde_suffit_a_garder(
    session: SessionSql,
) -> None:
    """Il suffit qu'une date confirme, il faut que toutes écartent : la
    seconde date publiée ne doit pas être ignorée, sinon la première,
    différente, écarterait un vrai gel."""
    _deux_dates(session)
    personne = make_personne(
        session, nom="Lambert", prenom="Pascal", date_naissance=date(1944, 1, 19)
    )

    assert criblage.cribler(session, personne) == "correspondance_a_lever"


def test_toutes_les_dates_du_registre_doivent_differer_pour_ecarter(
    session: SessionSql,
) -> None:
    _deux_dates(session)
    personne = make_personne(
        session, nom="Lambert", prenom="Pascal", date_naissance=date(1960, 6, 6)
    )

    assert criblage.cribler(session, personne) == "aucune_correspondance"


# --- Les formes juridiques d'une personne morale ---------------------------


def _societe(session: SessionSql, nom: str):
    personne = make_personne(session, nom=nom, prenom=None)
    personne.nature = "morale"
    session.flush()
    return personne


@pytest.mark.parametrize(
    ("au_registre", "au_crm"),
    [("ACME SAS", "ACME"), ("ACME", "SCI ACME"), ("ACME LLC", "ACME SARL")],
)
def test_la_forme_juridique_ne_separe_pas_une_societe_de_son_gel(
    session: SessionSql, au_registre: str, au_crm: str
) -> None:
    """Une forme juridique gardée dans la chaîne ferait manquer la société
    gelée dès que le registre et la fiche ne l'écrivent pas pareil."""
    criblage.remplacer_le_registre(
        session, _flux(_ligne(4260, au_registre, Nature="Personne morale"))
    )

    assert criblage.cribler(session, _societe(session, au_crm)) == "correspondance_a_lever"


def test_une_personne_physique_garde_tous_ses_mots(session: SessionSql) -> None:
    """La forme ne se retire que d'un nom MORAL : « Sa » est aussi un nom de
    famille portugais, le retirer d'une fiche physique la viderait."""
    criblage.remplacer_le_registre(session, _flux(_ligne(4270, "ACME SAS")))
    personne = make_personne(session, nom="Acme", prenom=None)

    assert criblage.cribler(session, personne) == "aucune_correspondance"


# --- Le criblage d'une personne -------------------------------------------


def test_un_homonyme_rend_une_correspondance_a_lever(session: SessionSql) -> None:
    """Jamais un refus : les homonymes sont garantis sur les noms courants, et
    plus d'un quart du registre n'a pas de date pour les départager."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    etat = criblage.cribler(session, personne)

    assert etat == "correspondance_a_lever"
    trouvees = (
        session.execute(sa.select(CriblageCorrespondance)).scalars().all()
    )
    assert len(trouvees) == 1
    assert trouvees[0].statut == "a_lever"


def test_un_nom_different_ne_rend_aucune_correspondance(
    session: SessionSql,
) -> None:
    _importer(session, nom="CLEMENT")
    personne = make_personne(session, nom="Guillot", prenom="Bruno")

    assert criblage.cribler(session, personne) == "aucune_correspondance"


def test_une_date_de_naissance_differente_ecarte(session: SessionSql) -> None:
    """La date écarte. Le registre porte le 20/10/1976, la fiche une autre :
    l'homonyme n'est pas la personne visée."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=("3", "5", "1980"))
    personne = make_personne(
        session, nom="Lambert", prenom="Pascal", date_naissance=date(1944, 1, 19)
    )

    assert criblage.cribler(session, personne) == "aucune_correspondance"


def test_une_date_absente_du_registre_n_ecarte_pas(session: SessionSql) -> None:
    """Le test qui protège le quart du registre sans date exploitable."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(
        session, nom="Lambert", prenom="Pascal", date_naissance=date(1944, 1, 19)
    )

    assert criblage.cribler(session, personne) == "correspondance_a_lever"


def test_une_correspondance_retenue_rend_l_etat_le_plus_grave(
    session: SessionSql,
) -> None:
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()

    criblage.statuer(session, trouvee, "retenue", None, "Identité confirmée")

    assert criblage.cribler(session, personne) == "correspondance_retenue"


def test_une_correspondance_levee_ne_pese_plus(session: SessionSql) -> None:
    """Une fois l'homonyme écarté par un humain, la personne redevient
    criblable sans alerte - sinon le conseiller lèverait la même
    correspondance à chaque contrôle."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()

    criblage.statuer(session, trouvee, "levee", None, "Homonyme, né en 1944")

    assert criblage.cribler(session, personne) == "aucune_correspondance"


def test_recribler_ne_duplique_pas_une_correspondance_deja_statuee(
    session: SessionSql,
) -> None:
    """Le portefeuille est re-criblé à chaque publication : une levée doit
    tenir, sinon le conseiller relève les mêmes homonymes tous les jours."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()
    criblage.statuer(session, trouvee, "levee", None, "Homonyme")

    criblage.cribler(session, personne)

    lignes = session.execute(sa.select(CriblageCorrespondance)).scalars().all()
    assert len(lignes) == 1
    assert lignes[0].statut == "levee"


def test_la_correspondance_copie_le_nom_du_registre(session: SessionSql) -> None:
    """COPIÉ, JAMAIS POINTÉ : le miroir se remplace à chaque publication, et
    une personne retirée de la liste emporterait sinon la preuve de ce qu'on
    avait trouvé."""
    _importer(session, nom="LAMBERT", prenoms=("Pascal",), naissance=None)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)

    _importer(session, id_registre=777, nom="AUTRE", prenoms=(), naissance=None)

    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()
    assert trouvee.nom_registre
    assert "lambert" in trouvee.nom_registre.lower()


# --- Ce que le criblage rend quand il ne sait pas --------------------------


def test_un_registre_jamais_importe_rend_indisponible(session: SessionSql) -> None:
    """CRITÈRE 5 DE LA SPEC. Rendre « aucune correspondance » sur une base
    vide serait un feu vert sur une absence d'information."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    assert criblage.cribler(session, personne) == "indisponible"


def test_un_registre_perime_rend_indisponible(session: SessionSql) -> None:
    """Périmé se mesure sur la date d'IMPORT, pas sur celle de publication :
    le Trésor peut ne rien publier pendant plusieurs jours sans que notre
    miroir soit en retard."""
    _importer(session)
    vieux = aujourdhui_paris() - timedelta(days=criblage.JOURS_AVANT_PEREMPTION + 1)
    session.execute(sa.update(GelAvoirsImport).values(importe_le=vieux))
    session.flush()

    personne = make_personne(session, nom="Guillot", prenom="Bruno")
    assert criblage.cribler(session, personne) == "indisponible"


def test_une_personne_sans_nom_exploitable_ne_crible_pas_tout_le_registre(
    session: SessionSql,
) -> None:
    """Sans la garde de `noms_a_chercher`, une fiche à demi remplie
    rapprocherait la chaîne vide."""
    _importer(session)
    personne = make_personne(session, nom="   ", prenom=None)

    assert criblage.cribler(session, personne) == "aucune_correspondance"
    assert session.execute(sa.select(CriblageCorrespondance)).first() is None


# --- Le rapprochement approché (migration 0161) -----------------------------


def test_une_faute_d_une_lettre_se_rapproche(session: SessionSql) -> None:
    """Le banc d'essai (en tête de `services/criblage`) : l'égalité
    stricte rattrapait 0 faute sur 200, la distance de 1 les rattrape
    toutes pour une correspondance de plus sur 40 patronymes courants."""
    _importer(session, nom="CLEMENT", prenoms=("Serge",), naissance=None)
    personne = make_personne(session, nom="Clemant", prenom=None)

    assert criblage.cribler(session, personne) == criblage.ETAT_A_LEVER


def test_un_nom_court_reste_a_l_egalite_stricte(session: SessionSql) -> None:
    """Sous 5 caractères, pas d'approché : « Brin » est à une lettre de
    « BRUN », mais un nom de 4 lettres muté d'une lettre n'est plus le même
    nom - le rapprocher inventerait."""
    _importer(session, nom="BRUN", prenoms=(), naissance=None)
    personne = make_personne(session, nom="Brin", prenom=None)

    assert criblage.cribler(session, personne) == criblage.ETAT_AUCUNE


def test_deux_lettres_d_ecart_ne_se_rapprochent_pas(session: SessionSql) -> None:
    """Le seuil est 1, mesuré : à 2, le banc rendait 72 correspondances sur
    40 clients courants - chaque correspondance de plus est une levée de
    plus, et le coût est humain."""
    _importer(session, nom="CLEMENT", prenoms=(), naissance=None)
    personne = make_personne(session, nom="Clamant", prenom=None)

    assert criblage.cribler(session, personne) == criblage.ETAT_AUCUNE
