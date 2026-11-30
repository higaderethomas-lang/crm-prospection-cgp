"""Le DER multistatuts : un cabinet CIF (seul ou avec l'agrément COA) voit son
statut, son association, la nature de son conseil et le médiateur de l'AMF ;
un cabinet COA seul garde un DER identique, au caractère près, à
l'instantané pris avant le statut CIF."""

from pathlib import Path

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import mentions
from tests.lisible import lisible
from tests.test_rapport_der import _cabinet, _rendre

REFERENCE = Path(__file__).parent / "fixtures" / "der_coa_reference.html"

CIF = {
    "agrement_cif": True,
    "association_cif": "cncef",
    "numero_adherent_cif": "CIF-4521",
    "conseil_cif_independant": False,
    "numero_cncef": "A-778",
    "mediateur_nom": "La Médiation de l'Assurance",
}


def test_der_coa_seul_inchange(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    """Instantané pris avant tout changement, pour la date et la fiche de
    `_rendre` : le rendu ne porte ni identifiant ni horodatage, il se
    compare tel quel."""
    html = _rendre(session, utilisateur_dev, agrement_cif=False)
    assert html == REFERENCE.read_text(encoding="utf-8")


def test_der_cif_coa(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=True, **CIF))
    assert "conseiller en investissements financiers" in texte
    assert (
        "CNCEF Patrimoine, association agréée par l'Autorité des marchés financiers"
        in texte
    )
    assert "CIF-4521" in texte
    assert "conseil non indépendant" in texte
    assert "Médiateur de l'AMF" in texte
    assert "17 place de la Bourse" in texte
    assert "courtier d'assurance" in texte
    assert "La Médiation de l'Assurance" in texte


def test_der_cif_seul(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(session, utilisateur_dev, agrement_coa=False, **CIF))
    assert "conseiller en investissements financiers" in texte
    assert "Médiateur de l'AMF" in texte
    assert "courtier d'assurance" not in texte
    assert "catégorie" not in texte.lower()
    assert "Médiation de l'Assurance" not in texte
    assert "Niveau de conseil" not in texte
    assert "surcommissions" not in texte


def test_der_cif_independant(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    texte = lisible(_rendre(
        session, utilisateur_dev, **{**CIF, "conseil_cif_independant": True}
    ))
    assert "conseil indépendant" in texte
    assert "conseil non indépendant" not in texte
    assert "rémunération de tiers" in texte
    assert "reversées intégralement au client" in texte


def test_pied_de_page_cif(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    cabinet = _cabinet(session, **{**CIF, "agrement_coa": True})
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de courtier d'assurance et de conseiller en investissements financiers"
    )
    cabinet = _cabinet(session, agrement_coa=False)
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de conseiller en investissements financiers"
    )
    cabinet = _cabinet(session, agrement_cif=False, agrement_coa=True)
    assert mentions.orias(mentions.depuis_cabinet(cabinet)).endswith(
        "en qualité de courtier d'assurance"
    )


def test_la_charte_vaut_pour_les_der_cif(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Ni cadratin ni ponctuation détachable dans les trois formes du DER CIF."""
    from app.services.navigateur import page_imprimee
    from tests.test_charte_documents import _PONCTUATION_DETACHEE, TIRETS_INTERDITS

    for coa, independant in ((True, False), (False, True), (False, False)):
        html = _rendre(
            session, utilisateur_dev,
            **{**CIF, "agrement_coa": coa, "conseil_cif_independant": independant},
        )
        assert not any(tiret in html for tiret in TIRETS_INTERDITS)
        with page_imprimee(html) as page:
            assert not page.evaluate(_PONCTUATION_DETACHEE)


def _cabinet_cif_seul(session: SessionSql):
    """Un cabinet CIF seul : la fiche CIF complète, rien de ce qui ne
    concerne que le courtier d'assurance."""
    from app.services import fiche_cabinet

    cabinet = _cabinet(session, **{**CIF, "agrement_coa": False})
    for champ in fiche_cabinet.EXIGES_COA_SEULEMENT:
        setattr(cabinet, champ, None)
    cabinet.numero_cncef = None
    session.flush()
    return cabinet


def test_un_cif_seul_n_a_pas_a_renseigner_l_assurance(session: SessionSql) -> None:
    from app.services import fiche_cabinet

    cabinet = _cabinet_cif_seul(session)
    assert fiche_cabinet.manquants(cabinet) == []
    # Les exigences CIF, elles, restent dues.
    cabinet.numero_adherent_cif = None
    assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == ["numero_adherent_cif"]


def test_cif_et_coa_gardent_les_exigences_du_courtier(session: SessionSql) -> None:
    from app.services import fiche_cabinet

    cabinet = _cabinet(session, **{**CIF, "agrement_coa": True})
    cabinet.categorie_courtier = None
    cabinet.mediateur_nom = None
    assert {"categorie_courtier", "mediateur_nom"} <= {
        m.champ for m in fiche_cabinet.manquants(cabinet)
    }


def test_le_der_d_un_cif_seul_se_genere(session: SessionSql, client) -> None:
    from tests.factories import make_personne

    _cabinet_cif_seul(session)
    personne = make_personne(session)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 201, reponse.text


def test_signature_mail_cif_seul(session: SessionSql) -> None:
    from app.services import mentions_legales

    texte = mentions_legales.composer(_cabinet_cif_seul(session))
    assert "Adhérent de CNCEF Patrimoine, association agréée" in texte
    assert "n° CIF-4521" in texte
    assert "Médiateur de l'AMF, Autorité des marchés financiers" in texte
    assert "www.amf-france.org/fr/le-mediateur" in texte
    assert "CNCEF n°" not in texte
    assert "Médiation de l'Assurance" not in texte
    assert "en qualité de conseiller en investissements financiers" in texte
    assert "courtier d'assurance" not in texte


def test_signature_mail_cif_et_coa(session: SessionSql) -> None:
    from app.services import mentions_legales

    texte = mentions_legales.composer(_cabinet(session, **{**CIF, "agrement_coa": True}))
    assert "CNCEF n° A-778" in texte
    assert "La Médiation de l'Assurance" in texte
    assert "Médiateur de l'AMF" in texte
    assert "courtier d'assurance et de conseiller en investissements financiers" in texte


# --- Revue finale : fonds, liens, rémunération ----------------------------


def test_der_cif_coa_qui_encaisse_ne_se_contredit_pas(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """CIF et COA qui encaisse : la garantie financière s'imprime, et la
    phrase « ni fonds ni instruments financiers » est bornée au conseil."""
    texte = lisible(_rendre(
        session, utilisateur_dev, agrement_coa=True, encaisse_des_fonds=True,
        garantie_financiere_assureur="Garanties Mutuelles",
        garantie_financiere_numero="GF-12", **CIF,
    ))
    assert "Garanties Mutuelles" in texte
    assert "n'encaisse pas de fonds" not in texte
    assert (
        "Au titre de cette activité, il ne détient ni fonds ni instruments "
        "financiers du client." in texte
    )
    assert "Il ne détient ni fonds" not in texte


def test_der_independant_reverse_sans_refuser(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    texte = lisible(_rendre(
        session, utilisateur_dev, **{**CIF, "conseil_cif_independant": True}
    ))
    assert "ne conserve aucune rémunération de tiers" in texte
    assert "celles éventuellement reçues sont reversées intégralement au client" in texte
    assert "n'accepte ni" not in texte


def test_der_liens_selon_le_statut(session: SessionSql, utilisateur_dev: Utilisateur) -> None:
    def _liens(**sur) -> str:
        texte = lisible(_rendre(session, utilisateur_dev, liens_financiers=None, **sur))
        debut = texte.index("n'entretient pas de relation significative")
        return texte[debut:texte.index(".", debut + 200) + 1]

    cif_coa = _liens(agrement_coa=True, **CIF)
    assert "une entreprise d'assurance" in cif_coa
    assert "un producteur d'instruments financiers" in cif_coa
    cif_seul = _liens(agrement_coa=False, **CIF)
    assert "un producteur d'instruments financiers" in cif_seul
    assert "entreprise d'assurance" not in cif_seul
    assert "10" not in cif_seul
    coa_seul = _liens(agrement_cif=False, agrement_coa=True)
    assert "une entreprise d'assurance" in coa_seul
    assert "producteur" not in coa_seul


def test_der_honoraires_d_un_cif_seul_payes_par_le_client(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    seul = lisible(_rendre(
        session, utilisateur_dev, agrement_coa=False,
        modes_remuneration=["honoraires"], remuneration_precision="1 500 € HT", **CIF,
    ))
    assert "rémunération payée directement par le client" in seul
    assert "souscripteur" not in seul
    courtier = lisible(_rendre(
        session, utilisateur_dev, agrement_coa=True,
        modes_remuneration=["honoraires"], remuneration_precision="1 500 € HT", **CIF,
    ))
    assert "payée directement par le souscripteur ou l'adhérent" in courtier


def test_cif_seul_independant_a_commission_est_incoherent(session: SessionSql) -> None:
    from app.services import fiche_cabinet

    cabinet = _cabinet_cif_seul(session)
    cabinet.conseil_cif_independant = True
    cabinet.modes_remuneration = ["honoraires", "commission"]
    cabinet.remuneration_precision = "1 % de l'encours"
    assert [m.champ for m in fiche_cabinet.manquants(cabinet)] == ["modes_remuneration"]
    # Honoraires seuls : cohérent.
    cabinet.modes_remuneration = ["honoraires"]
    assert fiche_cabinet.manquants(cabinet) == []
    # Non indépendant, ou CIF et COA : la commission reste possible.
    cabinet.modes_remuneration = ["commission"]
    cabinet.conseil_cif_independant = False
    assert fiche_cabinet.manquants(cabinet) == []


def test_le_der_refuse_un_cif_independant_a_commission(session: SessionSql, client) -> None:
    from tests.factories import make_personne

    cabinet = _cabinet_cif_seul(session)
    cabinet.conseil_cif_independant = True
    cabinet.modes_remuneration = ["commission"]
    session.flush()
    personne = make_personne(session)
    reponse = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires",
        json={"type": "der"},
    )
    assert reponse.status_code == 409, reponse.text
    assert reponse.json()["erreur"]["code"] == "cabinet_incomplet"
    assert [m["champ"] for m in reponse.json()["erreur"]["details"]["manquants"]] == [
        "modes_remuneration"
    ]
