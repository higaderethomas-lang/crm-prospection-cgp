"""Le bilan patrimonial commun à un foyer.

Deux personnes d'un même foyer partagent UN
bilan (patrimoine, revenus, charges, fiscalité, objectifs), sans que l'état
civil ni le questionnaire investisseur se mélangent, sans qu'aucune donnée
existante ne se perde.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Foyer
from app.services import bilan_foyer
from tests.factories import (
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
    version_lue,
)


def _couple(session: SessionSql) -> tuple:
    """Deux personnes d'un même foyer. Roster fictif fermé : Géraldine et
    Pierre Vasseur."""
    geraldine = make_personne(
        session, statut="client", nom="Vasseur", prenom="Géraldine"
    )
    pierre = make_personne(session, statut="prospect", nom="Vasseur", prenom="Pierre")
    make_foyer(session, geraldine, pierre)
    return geraldine, pierre


def _bilan(client: TestClient, personne_id: uuid.UUID, propre: bool = False) -> dict:
    url = f"/api/v1/personnes/{personne_id}/fiche-patrimoniale"
    if propre:
        url += "?propre=true"
    reponse = client.get(url)
    assert reponse.status_code == 200
    return reponse.json()


def _enregistrer(client: TestClient, personne_id: uuid.UUID, donnees: dict) -> dict:
    reponse = client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale",
        json={**version_lue(client, personne_id), "donnees": donnees},
    )
    assert reponse.status_code == 200
    return reponse.json()


# --- Le partage des clés (service pur) --------------------------------------


def test_les_cles_communes_et_personnelles_ne_se_recouvrent_pas() -> None:
    """Seul le BILAN devient commun.
    L'état civil, le questionnaire investisseur et les notes restent par
    personne, le profil de risque étant individuel par obligation
    réglementaire."""
    personnelles = {
        "personne1",
        "personne2",
        # `situationMatrimoniale`, `regimeMatrimonial` et `enfants` sont
        # communs : ils se saisissent au niveau du foyer.
        # `adresse`, `ville` et `codePostal` ÉTAIENT ICI. Ils sont devenus
        # communs : les coordonnées du foyer sont les mêmes pour ses deux
        # membres. Ils étaient classés avec l'état civil alors que la carte
        # qui les porte s'appelle « Coordonnées du foyer » : un ménage habite
        # à une adresse. Le téléphone et l'e-mail, eux, restent personnels et
        # vivent dans les blocs `personne1` / `personne2`.
        "questionnaireRisque1",
        "questionnaireRisque2",
        "q1Risque",
        "q2Risque",
        "esgImportance",
        "notes",
        "connaissanceClient",
    }
    assert personnelles & bilan_foyer.CLES_COMMUNES == set()
    assert bilan_foyer.CLES_COORDONNEES <= bilan_foyer.CLES_COMMUNES
    assert bilan_foyer.CLES_SITUATION_FOYER <= bilan_foyer.CLES_COMMUNES
    assert "biensImmobiliers" in bilan_foyer.CLES_COMMUNES
    assert "impotRevenu" in bilan_foyer.CLES_COMMUNES
    assert "revenuFiscalReference" in bilan_foyer.CLES_COMMUNES
    assert "objectifs" in bilan_foyer.CLES_COMMUNES


def test_un_bilan_sans_montant_n_est_pas_rempli() -> None:
    """Le front envoie la forme complète de `FicheData` à chaque
    enregistrement : une fiche où seul l'état civil a été saisi porte toutes
    les clés communes à leur défaut. C'est la VALEUR qui tranche, sinon tout
    bilan passerait pour rempli et l'écran demanderait un arbitrage à
    chaque rattachement."""
    etat_civil_seul = {
        "personne1": {"nom": "Vasseur", "prenom": "Géraldine"},
        "biensImmobiliers": [],
        "placementsFinanciers": [],
        "liquidites": "",
        "liquiditesAttribution": "Commun",
        "societeAttribution": "Commun",
        "detientSociete": False,
        "objectifs": [],
        "tmi": "",
    }
    assert bilan_foyer.bilan_commun_rempli(etat_civil_seul) is False
    assert bilan_foyer.bilan_commun_rempli({}) is False
    assert bilan_foyer.bilan_commun_rempli(None) is False
    assert bilan_foyer.bilan_commun_rempli({**etat_civil_seul, "liquidites": "  "}) is False
    assert bilan_foyer.bilan_commun_rempli({**etat_civil_seul, "tmi": "30%"}) is True
    assert (
        bilan_foyer.bilan_commun_rempli(
            {**etat_civil_seul, "placementsFinanciers": [{"encours": "1000"}]}
        )
        is True
    )
    # Une attribution seule ne témoigne de rien : elle vaut « Commun » par
    # défaut sur une fiche vierge.
    assert (
        bilan_foyer.bilan_commun_rempli(
            {"liquiditesAttribution": "Monsieur", "impotRevenuAttribution": "Madame"}
        )
        is False
    )


def test_les_trois_cases_d_un_montant_sont_toutes_communes() -> None:
    """Un montant se saisit en trois cases sur un foyer. Les deux
    clés de membre sont COMMUNES comme la case historique dont elles
    viennent - personnelles, elles couperaient le bilan d'un foyer en deux,
    la case commune venant de la référence et les deux autres de la ligne du
    membre par lequel on entre.

    Et elles TÉMOIGNENT : un bilan dont le seul montant vit dans la case
    d'un membre est un bilan rempli."""
    for champ in bilan_foyer.MONTANTS_TROIS_CASES:
        for cle in bilan_foyer.cases_du_montant(champ):
            assert cle in bilan_foyer.CLES_COMMUNES, cle
            assert cle in bilan_foyer.CLES_TEMOIN, cle
    assert bilan_foyer.bilan_commun_rempli({"liquiditesPersonne2": "40000"}) is True
    # `impotRevenu` garde UNE case : de la fiscalité, une déclaration par
    # foyer. Aucune clé de membre n'existe pour lui.
    assert "impotRevenu" not in bilan_foyer.MONTANTS_TROIS_CASES
    assert "impotRevenuPersonne1" not in bilan_foyer.CLES_COMMUNES


def test_les_coordonnees_sont_COMMUNES_au_foyer() -> None:
    """Les coordonnées du foyer sont les mêmes et liées entre les deux
    personnes d'un foyer.

    La carte de l'écran s'appelle « Coordonnées du foyer » depuis toujours ;
    ses trois champs vivaient pourtant dans le volet personnel, donc chacun
    avait la sienne et corriger l'adresse d'un côté laissait l'autre afficher
    l'ancienne."""
    for cle in ("adresse", "codePostal", "ville"):
        assert cle in bilan_foyer.CLES_COMMUNES, cle


def test_une_adresse_ne_TEMOIGNE_pas_d_un_bilan_rempli() -> None:
    """Elle arrive du CRM, du portail de dépôt ou d'une saisie de deux
    minutes : la compter ferait passer pour « bilan rempli » un dossier où
    personne n'a rien renseigné, et demanderait de choisir la ligne de
    référence sur un foyer tout neuf. Même raison que les attributions."""
    assert not (bilan_foyer.CLES_COORDONNEES & bilan_foyer.CLES_TEMOIN)
    assert bilan_foyer.bilan_commun_rempli(
        {"adresse": "47 rue Vivienne", "codePostal": "75002", "ville": "Paris"}
    ) is False


def test_le_TELEPHONE_et_l_EMAIL_restent_personnels() -> None:
    """Deux conjoints n'ont ni le même numéro ni la même boîte : seule
    l'adresse est celle du ménage. Les deux autres vivent dans les blocs
    d'état civil, qui restent personnels."""
    for cle in ("telephone", "email"):
        assert cle not in bilan_foyer.CLES_COMMUNES, cle


def test_la_liste_de_societes_est_commune_au_foyer() -> None:
    """Le patrimoine professionnel est une LISTE de sociétés, comme
    les biens, les placements et les crédits. Elle est COMMUNE au foyer :
    chaque ligne y porte son attribution, c'est elle qui dit à qui est la
    société. Personnelle, elle couperait le patrimoine professionnel d'un
    foyer en deux, chaque membre voyant sa propre liste.

    Et l'ancienne forme reste commune elle aussi : une fiche d'avant la
    porte encore, et c'est à la lecture qu'elle se convertit. Sur la
    mauvaise ligne, la conversion perdrait la valorisation du foyer."""
    assert "societes" in bilan_foyer.CLES_COMMUNES
    assert "societes" in bilan_foyer.CLES_TEMOIN
    for cle in (
        "detientSociete",
        "nomSociete",
        "formeSociete",
        "partsSociete",
        "societeAttribution",
        "valorisationSociete",
        "valorisationSocietePersonne1",
        "valorisationSocietePersonne2",
    ):
        assert cle in bilan_foyer.CLES_COMMUNES, cle
    # Une société au bilan est un bilan rempli, même sans autre montant.
    assert (
        bilan_foyer.bilan_commun_rempli({"societes": [{"nom": "Bellerive Gestion"}]}) is True
    )
    assert bilan_foyer.bilan_commun_rempli({"societes": []}) is False


def test_une_cle_commune_absente_de_la_reference_ne_se_rattrape_pas() -> None:
    """Sinon un bien retiré du bilan du foyer ressusciterait depuis l'ancien
    bilan conservé du conjoint."""
    propres = {"personne1": {"nom": "Vasseur"}, "biensImmobiliers": [{"valeur": "1"}]}
    reference = {"personne1": {"nom": "Autre"}, "liquidites": "500"}
    compose = bilan_foyer.composer(propres, reference)
    assert compose["personne1"] == {"nom": "Vasseur"}
    assert compose["liquidites"] == "500"
    assert "biensImmobiliers" not in compose


# --- La résolution : symétrique, et rien n'est écrasé -----------------------


def test_les_deux_membres_lisent_le_meme_bilan(
    session: SessionSql, client: TestClient
) -> None:
    """Contrainte : ouvrir la fiche de l'un ou de l'autre montre le
    même bilan. Un seul des deux a un bilan rempli, il devient celui du
    foyer sans que personne n'ait à trancher."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {"personne1": {"nom": "Vasseur", "prenom": "Géraldine"}, "liquidites": "40000"},
    )

    vu_de_geraldine = _bilan(client, geraldine.id)
    vu_de_pierre = _bilan(client, pierre.id)

    assert vu_de_geraldine["donnees"]["liquidites"] == "40000"
    assert vu_de_pierre["donnees"]["liquidites"] == "40000"
    assert vu_de_pierre["bilan_partage"] is True
    assert vu_de_pierre["bilan_personne_id"] == str(geraldine.id)
    assert vu_de_geraldine["bilan_partage"] is False
    assert vu_de_geraldine["bilan_personne_id"] == str(geraldine.id)


def test_l_etat_civil_et_le_questionnaire_restent_par_personne(
    session: SessionSql, client: TestClient
) -> None:
    """Le profil de risque est individuel par obligation réglementaire : il
    ne suit JAMAIS le bilan commun."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(
        session,
        geraldine,
        {
            "personne1": {"nom": "Vasseur", "prenom": "Géraldine"},
            "questionnaireRisque1": {"horizon": "long"},
            "liquidites": "40000",
        },
    )
    make_fiche_patrimoniale(
        session,
        pierre,
        {"personne1": {"nom": "Vasseur", "prenom": "Pierre"}, "questionnaireRisque1": {}},
    )

    vu_de_pierre = _bilan(client, pierre.id)["donnees"]

    assert vu_de_pierre["personne1"]["prenom"] == "Pierre"
    assert vu_de_pierre["questionnaireRisque1"] == {}
    assert vu_de_pierre["liquidites"] == "40000"


def test_ecrire_depuis_le_conjoint_alimente_le_bilan_du_foyer(
    session: SessionSql, client: TestClient
) -> None:
    """Le conseiller remplit le patrimoine depuis la fiche de Pierre : il
    part sur la ligne de référence, et Géraldine le voit. Ce que Pierre
    écrit d'état civil reste chez lui."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})

    _enregistrer(
        client,
        pierre.id,
        {
            "personne1": {"nom": "Vasseur", "prenom": "Pierre"},
            "liquidites": "55000",
            "impotRevenu": "9000",
        },
    )

    assert _bilan(client, geraldine.id)["donnees"]["liquidites"] == "55000"
    assert _bilan(client, geraldine.id)["donnees"]["impotRevenu"] == "9000"
    fiche_geraldine = session.get(FichePatrimoniale, geraldine.id)
    session.refresh(fiche_geraldine)
    assert "personne1" not in fiche_geraldine.donnees
    assert _bilan(client, pierre.id)["donnees"]["personne1"]["prenom"] == "Pierre"


def test_le_bilan_non_retenu_est_conserve_et_relisible(
    session: SessionSql, client: TestClient
) -> None:
    """Contrainte : aucune donnée existante n'est perdue ni écrasée
    en silence, le bilan qui n'est pas retenu reste lisible. Il vit sur sa
    propre ligne, plus jamais réécrite, servie par `?propre=true`."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})
    make_fiche_patrimoniale(
        session, pierre, {"liquidites": "12000", "tmi": "11%"}
    )
    # Deux bilans remplis : c'est le conseiller qui tranche.
    reponse = client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(geraldine.id)},
    )
    assert reponse.status_code == 200

    # Pierre travaille désormais le bilan du foyer...
    _enregistrer(
        client, pierre.id, {"personne1": {"prenom": "Pierre"}, "liquidites": "60000"}
    )

    # ... et son ancien bilan est intact.
    conserve = _bilan(client, pierre.id, propre=True)
    assert conserve["donnees"]["liquidites"] == "12000"
    assert conserve["donnees"]["tmi"] == "11%"
    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "60000"
    assert _bilan(client, pierre.id)["bilan_propre_rempli"] is True


def test_deux_bilans_remplis_demandent_un_choix(
    session: SessionSql, client: TestClient
) -> None:
    """Tant que personne n'a tranché, chacun garde SON bilan : l'état
    d'avant le rattachement, rien ne se mélange en silence."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})
    make_fiche_patrimoniale(session, pierre, {"liquidites": "12000"})

    reponse = client.post(
        f"/api/v1/personnes/{pierre.id}/foyer/rattacher",
        json={"autre_personne_id": str(geraldine.id)},
    )
    assert reponse.status_code == 200
    assert reponse.json()["choix_bilan_requis"] is True

    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "12000"
    assert _bilan(client, geraldine.id)["donnees"]["liquidites"] == "40000"
    etat = client.get(f"/api/v1/personnes/{pierre.id}/foyer").json()
    assert etat["choix_bilan_requis"] is True
    assert etat["bilan_rempli"] is True
    assert etat["membres"][0]["bilan_rempli"] is True

    client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(geraldine.id)},
    )
    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "40000"
    assert client.get(f"/api/v1/personnes/{pierre.id}/foyer").json()[
        "choix_bilan_requis"
    ] is False


def test_un_seul_bilan_rempli_ne_demande_rien(
    session: SessionSql, client: TestClient
) -> None:
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})

    reponse = client.post(
        f"/api/v1/personnes/{pierre.id}/foyer/rattacher",
        json={"autre_personne_id": str(geraldine.id)},
    )

    assert reponse.json()["choix_bilan_requis"] is False
    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "40000"


def test_aucun_bilan_rempli_ne_demande_rien_non_plus(
    session: SessionSql, client: TestClient
) -> None:
    """Un membre est désigné d'office (le plus ancien, départagé par
    l'identifiant) : laisser chacun sur sa ligne ferait deux bilans
    divergents dès la première frappe, et l'arbitrage serait sans objet
    puisqu'il n'y a rien à arbitrer. Ce qui compte est que la désignation
    soit la MÊME vue des deux côtés."""
    geraldine, pierre = _couple(session)

    vu_de_pierre = client.get(f"/api/v1/personnes/{pierre.id}/foyer").json()
    vu_de_geraldine = client.get(f"/api/v1/personnes/{geraldine.id}/foyer").json()

    assert vu_de_pierre["choix_bilan_requis"] is False
    assert vu_de_pierre["bilan_personne_id"] == vu_de_geraldine["bilan_personne_id"]
    assert vu_de_pierre["bilan_personne_id"] in {str(geraldine.id), str(pierre.id)}
    _enregistrer(client, pierre.id, {"liquidites": "9000"})
    assert _bilan(client, geraldine.id)["donnees"]["liquidites"] == "9000"


def test_choix_refuse_une_personne_hors_du_foyer(
    session: SessionSql, client: TestClient
) -> None:
    geraldine, pierre = _couple(session)
    etranger = make_personne(session, statut="client", nom="Bertin", prenom="Henri")

    reponse = client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(etranger.id)},
    )

    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_choix_refuse_sans_foyer(session: SessionSql, client: TestClient) -> None:
    personne = make_personne(session, statut="client", nom="Bertin", prenom="Henri")
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/foyer/bilan",
        json={"bilan_personne_id": str(personne.id)},
    )
    assert reponse.status_code == 422


def test_detacher_rend_a_chacun_le_bilan_du_foyer(
    session: SessionSql, client: TestClient
) -> None:
    """À la séparation, chacun repart avec le
    bilan du foyer, communs en entier. Le bilan conservé du non-porteur est
    archivé, pas perdu (`tests/test_separation_foyer.py`)."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})
    make_fiche_patrimoniale(session, pierre, {"liquidites": "12000"})
    client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(geraldine.id)},
    )
    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "40000"

    assert client.delete(f"/api/v1/personnes/{pierre.id}/foyer").status_code == 204

    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "40000"
    assert _bilan(client, pierre.id)["bilan_partage"] is False
    archive = client.get(
        f"/api/v1/personnes/{pierre.id}/fiche-patrimoniale?avant_foyer=true"
    ).json()
    assert archive["donnees"]["liquidites"] == "12000"
    assert _bilan(client, geraldine.id)["donnees"]["liquidites"] == "40000"


def test_detacher_la_reference_efface_le_choix(
    session: SessionSql, client: TestClient
) -> None:
    """Un choix qui pointe hors du foyer ferait lire au membre restant le
    bilan de quelqu'un qui n'en fait plus partie."""
    geraldine, pierre = _couple(session)
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})
    make_fiche_patrimoniale(session, pierre, {"liquidites": "12000"})
    client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(geraldine.id)},
    )
    foyer_id = geraldine.foyer_id

    client.delete(f"/api/v1/personnes/{geraldine.id}/foyer")

    foyer = session.get(Foyer, foyer_id)
    session.refresh(foyer)
    assert foyer.bilan_personne_id is None
    # Pierre emporte le bilan du foyer, pas son ancien.
    assert _bilan(client, pierre.id)["donnees"]["liquidites"] == "40000"


def test_un_membre_hors_perimetre_ne_porte_jamais_le_bilan(
    session: SessionSql, client: TestClient
) -> None:
    """La résolution ne regarde que les membres visibles : servir le
    bilan d'un membre invisible montrerait le patrimoine du client d'un
    autre cabinet."""
    from tests.factories import make_cabinet

    autre_cabinet = make_cabinet(session)
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    invisible = make_personne(
        session,
        statut="client",
        nom="Vasseur",
        prenom="Pierre",
        cabinet_id=autre_cabinet.id,
    )
    make_foyer(session, geraldine, invisible)
    make_fiche_patrimoniale(session, invisible, {"liquidites": "999999"})

    corps = _bilan(client, geraldine.id)

    assert corps["donnees"] == {}
    assert corps["bilan_partage"] is False


def test_le_miroir_des_coordonnees_ne_saute_pas_de_personne(
    session: SessionSql, client: TestClient
) -> None:
    """L'email du bilan est celui de `personne1`, qui reste PERSONNEL : il
    se recopie sur la ligne CRM de la personne qui enregistre, jamais sur
    celle du membre qui porte le bilan du foyer."""
    geraldine, pierre = _couple(session)
    geraldine.email = None
    pierre.email = None
    session.flush()
    make_fiche_patrimoniale(session, geraldine, {"liquidites": "40000"})

    _enregistrer(
        client,
        pierre.id,
        {"personne1": {"email": "pierre.vasseur@example.com"}, "liquidites": "41000"},
    )

    session.refresh(pierre)
    session.refresh(geraldine)
    assert pierre.email == "pierre.vasseur@example.com"
    assert geraldine.email is None


class TestObjectifsEnLignes:
    """Un objectif porte son
    horizon et son montant. Deux formes coexistent dans le JSONB, et
    `objectifs_du_bilan` rend TOUJOURS des libellés : c'est ce que lisent le
    profil, les potentiels et le questionnaire de risque."""

    def test_la_forme_ancienne_se_lit_encore(self) -> None:
        donnees = {"objectifs": ["Préparer la retraite", "Réduire la fiscalité"]}
        assert bilan_foyer.objectifs_du_bilan(donnees) == [
            "Préparer la retraite", "Réduire la fiscalité",
        ]
        assert bilan_foyer.objectifs_detailles(donnees) == [
            bilan_foyer.LigneObjectif("Préparer la retraite"),
            bilan_foyer.LigneObjectif("Réduire la fiscalité"),
        ]

    def test_la_forme_en_lignes_porte_horizon_et_montant(self) -> None:
        donnees = {
            "objectifs": [
                {"libelle": "Constituer un capital", "horizon": "5 ans", "montant": "50 000"},
                {"libelle": "Transmettre le patrimoine", "horizon": "10 ans",
                 "montant": "100 000"},
            ]
        }
        assert bilan_foyer.objectifs_detailles(donnees) == [
            bilan_foyer.LigneObjectif("Constituer un capital", "5 ans", "50 000"),
            bilan_foyer.LigneObjectif("Transmettre le patrimoine", "10 ans", "100 000"),
        ]
        # Ce que lisent les consommateurs : des libellés, rien d'autre.
        assert bilan_foyer.objectifs_du_bilan(donnees) == [
            "Constituer un capital", "Transmettre le patrimoine",
        ]

    def test_les_deux_formes_se_melangent_sans_casser(self) -> None:
        """Une analyse de rendez-vous ajoute une ligne à une fiche d'avant :
        la liste porte alors les deux formes jusqu'au prochain
        enregistrement de l'écran."""
        donnees = {
            "objectifs": [
                "Préparer la retraite",
                {"libelle": "Constituer un capital", "horizon": "", "montant": ""},
            ]
        }
        assert bilan_foyer.objectifs_du_bilan(donnees) == [
            "Préparer la retraite", "Constituer un capital",
        ]

    def test_ce_qu_un_ecran_ne_saurait_pas_montrer_tombe(self) -> None:
        donnees = {
            "objectifs": [
                "  ", None, 42, {}, {"libelle": "  "},
                {"libelle": "Réduire la fiscalité"},
            ]
        }
        assert bilan_foyer.objectifs_du_bilan(donnees) == ["Réduire la fiscalité"]
        assert bilan_foyer.objectifs_du_bilan({"objectifs": "retraite"}) == []
        assert bilan_foyer.objectifs_du_bilan({}) == []

    def test_la_precision_se_lit_et_s_imprime_entre_parentheses(self) -> None:
        donnees = {
            "objectifs": [
                {"libelle": "Financer un projet", "horizon": "", "montant": "",
                 "precision": " Études des enfants "},
                {"libelle": "Préparer sa retraite", "horizon": "", "montant": ""},
            ]
        }
        projet, retraite = bilan_foyer.objectifs_detailles(donnees)
        assert projet.precision == "Études des enfants"
        assert projet.libelle_complet == "Financer un projet (Études des enfants)"
        assert retraite.libelle_complet == "Préparer sa retraite"
        # Une précision sous un objectif qui n'en porte pas : invisible à
        # l'écran, elle ne s'imprime pas.
        assert bilan_foyer.LigneObjectif("Préparer sa retraite", precision="x").libelle_complet == "Préparer sa retraite"
        # Le contrat des libellés ne change pas : la précision n'y entre pas.
        assert bilan_foyer.objectifs_du_bilan(donnees) == ["Financer un projet", "Préparer sa retraite"]


class TestEpurationDesObjectifs:
    """Une ligne d'objectif sans rien de saisi ne s'écrit pas, même règle que
    les supports et les dettes de la fiche société. N'IMPORTE LAQUELLE des
    trois cases suffit à la garder : un montant saisi avant le libellé est une
    saisie en cours."""

    def test_la_ligne_entierement_vide_sort(self) -> None:
        donnees = {
            "objectifs": [
                {"libelle": "Préparer la retraite", "horizon": "", "montant": ""},
                {"libelle": "", "horizon": "", "montant": ""},
            ]
        }
        bilan_foyer.epurer_objectifs_vides(donnees)
        assert donnees["objectifs"] == [
            {"libelle": "Préparer la retraite", "horizon": "", "montant": ""},
        ]

    def test_un_montant_saisi_avant_le_libelle_reste(self) -> None:
        donnees = {"objectifs": [{"libelle": "", "horizon": "", "montant": "50000"}]}
        bilan_foyer.epurer_objectifs_vides(donnees)
        assert donnees["objectifs"] == [{"libelle": "", "horizon": "", "montant": "50000"}]
        # Il ne s'imprime pas pour autant : un objectif sans libellé n'a rien
        # à dire sur un document.
        assert bilan_foyer.objectifs_detailles(donnees) == []

    def test_une_precision_saisie_seule_garde_la_ligne(self) -> None:
        ligne = {"libelle": "", "horizon": "", "montant": "", "precision": "Achat RP à Tours"}
        donnees = {"objectifs": [ligne]}
        bilan_foyer.epurer_objectifs_vides(donnees)
        assert donnees["objectifs"] == [ligne]

    def test_les_trois_tableaux_d_objectifs_sont_epures(self) -> None:
        vide = {"libelle": "", "horizon": "", "montant": ""}
        donnees = {
            "objectifs": [vide],
            "objectifsEntreprise": [vide, {"libelle": "Acquérir les murs"}],
            "objectifsOperation": [vide],
        }
        bilan_foyer.epurer_objectifs_vides(donnees)
        assert donnees["objectifs"] == []
        assert donnees["objectifsEntreprise"] == [{"libelle": "Acquérir les murs"}]
        assert donnees["objectifsOperation"] == []

    def test_les_libelles_nus_d_avant_traversent(self) -> None:
        donnees = {"objectifs": ["Préparer la retraite"], "notes": "à garder"}
        bilan_foyer.epurer_objectifs_vides(donnees)
        assert donnees == {"objectifs": ["Préparer la retraite"], "notes": "à garder"}


class TestObjectifsIdentifies:
    """Une ligne de business potentiel référence
    un objectif par IDENTIFIANT, jamais par libellé recopié. Même précédent
    que les crédits historiques (`historique:{rang}`) : un objectif déjà en
    base sans identifiant en reçoit un de repli fondé sur son RANG dans le
    tableau brut, jamais écrit ici."""

    def test_identifiant_reel_quand_il_existe(self) -> None:
        donnees = {
            "objectifs": [
                {"id": "obj-1", "libelle": "Retraite", "horizon": "", "montant": ""},
            ]
        }
        assert bilan_foyer.objectifs_identifies(donnees) == [
            ("obj-1", bilan_foyer.LigneObjectif("Retraite")),
        ]

    def test_identifiant_de_repli_fonde_sur_le_rang(self) -> None:
        """La forme ancienne (chaîne nue, ou dict sans id) : un identifiant
        de repli, fondé sur la position dans le tableau BRUT (avant filtre
        des lignes sans libellé)."""
        donnees = {
            "objectifs": [
                "Préparer la retraite",
                {"libelle": ""},  # ligne vide en cours de saisie : sautée
                {"libelle": "Transmettre le patrimoine"},
            ]
        }
        assert bilan_foyer.objectifs_identifies(donnees) == [
            ("legacy:0", bilan_foyer.LigneObjectif("Préparer la retraite")),
            ("legacy:2", bilan_foyer.LigneObjectif("Transmettre le patrimoine")),
        ]

    def test_sans_objectifs_rend_une_liste_vide(self) -> None:
        assert bilan_foyer.objectifs_identifies({}) == []

    def test_libelles_objectifs_lies_dans_l_ordre_des_ids(self) -> None:
        donnees = {
            "objectifs": [
                {"id": "obj-1", "libelle": "Retraite"},
                {"id": "obj-2", "libelle": "Transmission"},
            ]
        }
        assert bilan_foyer.libelles_objectifs_lies(
            donnees, ["obj-2", "obj-1"]
        ) == ["Transmission", "Retraite"]

    def test_un_identifiant_disparu_ne_plante_pas(self) -> None:
        """Un objectif supprimé après rattachement : la
        référence reste sur la ligne de potentiel, la lecture l'ignore
        plutôt que de planter."""
        donnees = {"objectifs": [{"id": "obj-1", "libelle": "Retraite"}]}
        assert bilan_foyer.libelles_objectifs_lies(
            donnees, ["obj-1", "obj-disparu"]
        ) == ["Retraite"]


def test_composer_ne_ressuscite_pas_une_situation_videe() -> None:
    """La situation est commune : une fois écrite sur la référence, ce qu'une
    ligne de conjoint gardait d'avant ne revient plus."""
    compose = bilan_foyer.composer(
        {"regimeMatrimonial": "Séparation de biens", "enfants": [{"prenom": "Henri"}]},
        {"regimeMatrimonial": "", "enfants": [], bilan_foyer.SITUATION_REPRISE: True},
    )
    assert compose["regimeMatrimonial"] == ""
    assert compose["enfants"] == []


def test_une_situation_de_foyer_ne_vaut_pas_bilan_rempli() -> None:
    assert not bilan_foyer.bilan_commun_rempli({"situationMatrimoniale": "Marié(e)", "enfants": [{}]})


def test_une_ecriture_sans_effet_ne_touche_pas_la_reference_reprise(
    session: SessionSql, utilisateur_dev
) -> None:
    """La situation reprise d'un autre membre est LUE : la composer ne compte pas
    comme un changement, et la ligne de référence garde son horodatage."""
    premier = make_personne(session, nom="Lambert", prenom="Pascal")
    second = make_personne(session, nom="Barbier", prenom="Lydie")
    make_foyer(session, premier, second)
    reference = make_fiche_patrimoniale(session, premier, {"personnesACharge": "2"})
    make_fiche_patrimoniale(session, second, {"situationMatrimoniale": "marie"})
    session.flush()
    avant = reference.donnees

    with bilan_foyer.ecrire_bilan(session, utilisateur_dev, premier):
        pass

    assert reference.donnees == avant


def test_les_plafonds_retraite_des_deux_declarants_sont_communs() -> None:
    """Plafonds retraite affichés séparément
    par déclarant. Les deux séries vivent dans le bilan du foyer : sinon la
    conjointe ne verrait pas le plafond de l'autre déclarant."""
    assert "plafondsRetraiteAnnees" in bilan_foyer.CLES_COMMUNES
    assert "plafondsRetraiteAnneesDeclarant2" in bilan_foyer.CLES_COMMUNES


def test_les_revenus_du_foyer_saisis_sont_communs_au_foyer() -> None:
    """« Revenus du foyer » saisis, lus par les
    deux membres comme le revenu fiscal de référence qu'ils remplacent."""
    assert "revenusFoyer" in bilan_foyer.CLES_COMMUNES


def test_le_revenu_imposable_et_les_parts_saisies_sont_communs_au_foyer() -> None:
    """Saisis depuis l'avis du foyer
    fiscal, lus par les deux membres comme l'impôt et la TMI."""
    assert "revenuImposable" in bilan_foyer.CLES_COMMUNES
    assert "nbPartsSaisi" in bilan_foyer.CLES_COMMUNES


def test_la_contribution_sur_les_hauts_revenus_est_commune_au_foyer() -> None:
    """Comme l'IFI, la case et son montant
    vivent dans le bilan du foyer, lus par les deux membres."""
    assert "cehr" in bilan_foyer.CLES_COMMUNES
    assert "cehrMontant" in bilan_foyer.CLES_COMMUNES


def test_le_commentaire_de_synthese_est_commun_au_foyer() -> None:
    """Un champ commentaire sur le
    tableau de bord de synthèse, lu par les deux membres du foyer."""
    assert "commentaireSynthese" in bilan_foyer.CLES_COMMENTAIRES
    assert "commentaireSynthese" in bilan_foyer.CLES_COMMUNES


def test_le_commentaire_de_l_etat_civil_est_commun_au_foyer() -> None:
    """Un commentaire en bas de chaque étiquette,
    l'état civil compris, lu par les deux membres comme les autres."""
    assert "commentaireEtatCivil" in bilan_foyer.CLES_COMMENTAIRES
    assert "commentaireEtatCivil" in bilan_foyer.CLES_COMMUNES
    # Écrit, il témoigne d'un bilan rempli, comme les autres commentaires.
    assert bilan_foyer.bilan_commun_rempli({"commentaireEtatCivil": "Divorce en cours"})


def test_le_commentaire_du_patrimoine_professionnel_est_commun_au_foyer() -> None:
    """Le patrimoine professionnel a son
    commentaire unique en bas de l'étiquette, commun comme les sociétés."""
    assert "commentairePatrimoinePro" in bilan_foyer.CLES_COMMENTAIRES
    assert "commentairePatrimoinePro" in bilan_foyer.CLES_COMMUNES


def test_les_notes_du_journal_ne_font_pas_un_bilan_rempli() -> None:
    """Les Notes du Journal (`commentaireSynthese`) restent
    communes au foyer, mais une note seule ne fait pas un bilan : rattacher ce
    contact ne demande pas lequel des deux bilans garder."""
    assert "commentaireSynthese" in bilan_foyer.CLES_COMMUNES
    assert not bilan_foyer.bilan_commun_rempli({"commentaireSynthese": "Relancer sur le PER"})
