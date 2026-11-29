"""La lettre de mission composée : la fiche
du cabinet la remplit, les articles s'enchaînent, le client et le
conseiller signent, et le pied porte l'immatriculation du cabinet.
Même patron de tests que le DER (`test_rapport_der.py`)."""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV
from app.services.rapports import donnees_lettre_mission, formats, lettre_mission
from tests.factories import completer_fiche_cabinet, make_personne
from tests.lisible import lisible

AU = date(2026, 9, 8)


def _cabinet(session: SessionSql, **sur) -> Cabinet:
    cabinet = completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    for champ, valeur in sur.items():
        setattr(cabinet, champ, valeur)
    session.flush()
    return cabinet


def _rendre(session: SessionSql, utilisateur: Utilisateur, **sur) -> str:
    _cabinet(session, **sur)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    return lettre_mission.construire_html(
        donnees_lettre_mission.rassembler(session, utilisateur, personne, au=AU)
    )


class TestDocument:
    def test_la_couverture_nomme_le_client_et_le_cabinet(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        couverture = html.split("<article")[1]
        assert "Henri\u00a0BERTIN" in couverture  # insécable
        assert f"Remise le {formats.date_longue(AU)}" in couverture
        assert "Cabinet de développement" in couverture
        assert "Lettre<br /><em>de mission</em>" in couverture
        assert "None" not in html

    def test_les_articles_du_perimetre_reglementaire(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        # L'objet et le périmètre : bilan, recommandations, suivi.
        assert "Article 1 : Objet et périmètre de la mission" in lisible(html)
        assert "bilan de votre situation patrimoniale" in html
        assert "recommandations personnalisées" in html
        assert "suivi de la relation" in html
        # Statuts : ORIAS, immatriculation, RC pro, ACPR.
        assert "Article 2 : Statuts et immatriculations du cabinet" in lisible(html)
        assert "en qualité de courtier d'assurance" in html
        assert "SIREN 812 345 678" in html
        assert "Assureur Exemple, contrat n° 127 000 111" in html
        assert "Autorité de Contrôle Prudentiel et de Résolution" in html
        # Information et conseil : DDA article 20, L. 521-4.
        assert "directive (UE) 2016/97" in html
        assert "L. 521-4" in html
        # Réclamations et médiateur, données personnelles, durée et droit.
        assert "Service réclamation, 12 rue de la Bourse, 75002 Paris" in html
        assert "Médiateur de la consommation" in html
        assert "règlement (UE) 2016/679 (RGPD)" in html
        assert "cinq (5) ans" in html
        assert "préavis de trente jours" in html
        assert "droit français" in html

    def test_la_remuneration_suit_les_modes_et_la_transparence_dda(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        assert "d'une commission (rémunération incluse dans la prime" in html
        assert "de la nature de la rémunération qu'il perçoit" in html
        compose = _rendre(
            session, utilisateur_dev,
            modes_remuneration=["honoraires", "commission"],
            remuneration_precision="1 % de l'encours conseillé",
        )
        assert "d'honoraires (rémunération payée directement" in compose
        assert "d'une commission (rémunération incluse dans la prime" in compose
        assert compose.count("1 % de l'encours conseillé") == 1
        # L'ordre de la fiche (migration 0146), comme le DER.
        assert compose.index("d'honoraires") < compose.index("d'une commission")

    def test_les_sur_commissions_ne_s_impriment_que_cochees(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev, percoit_sur_commissions=False)
        assert "surcommissions" not in html
        html = _rendre(session, utilisateur_dev, percoit_sur_commissions=True)
        assert "appelées surcommissions ou allocations exceptionnelles" in html

    def test_l_encaissement_de_fonds_deux_branches(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        assert "n'encaisse aucun fonds" in html
        assert "sans objet" in html
        html = _rendre(
            session, utilisateur_dev, encaisse_des_fonds=True,
            garantie_financiere_assureur="Garant Exemple",
            garantie_financiere_numero="G-1",
        )
        assert "est habilité à encaisser des fonds" in html
        assert "Garant Exemple, n° G-1" in html
        assert "n'encaisse aucun fonds" not in html

    def test_les_plafonds_de_rc_pro_se_disent_quand_ils_sont_connus(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Les plafonds sont facultatifs dans la fiche : dits quand ils sont
        là, jamais un blanc étiqueté sinon (même règle que le DER)."""
        sans = _rendre(session, utilisateur_dev)
        assert "par sinistre" not in sans
        avec = _rendre(
            session, utilisateur_dev,
            rcp_montant_sinistre=Decimal("1570000"),
            rcp_montant_annee=Decimal("2320000"),
        )
        assert f"garantie de {formats.euros(Decimal('1570000'))} par sinistre" in avec
        assert f"{formats.euros(Decimal('2320000'))} par année d'assurance" in avec

    def test_l_acceptation_et_les_deux_signatures_ferment(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        derniere = html.split("<article")[-1]
        assert "Je soussigné(e) Henri BERTIN" in derniere
        assert f"Fait à Paris, le {formats.date_longue(AU)}" in derniere
        assert "Le client" in derniere
        assert "Le conseiller" in derniere
        assert derniere.count("signature-ligne") == 2

    def test_chaque_feuille_porte_les_mentions_du_cabinet(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        feuilles = html.split("<article")[2:]
        assert feuilles, "au moins une feuille intérieure"
        for feuille in feuilles:
            assert "Immatriculé à l'ORIAS sous le n° 12 345 678 (www.orias.fr)" in feuille
            assert "SIREN 812 345 678" in feuille

    def test_aucune_liste_ne_sort_sans_sa_classe(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Même piège que le DER : le reset de la charte laisse un `<ul>` nu
        sans retrait et plus gros que le texte voisin."""
        html = _rendre(session, utilisateur_dev)
        assert "<ul>" not in html
        assert html.count("<ul") == html.count("<ul class='liste-mission'>")


def test_aucune_feuille_ne_passe_sous_son_pied(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Même garde que le DER : le pied à mentions ne mange pas le corps,
    sur le cas le plus long de la fiche (trois modes, sur-commissions)."""
    from tests.test_rapport_bilan_kyc import _debordements

    html = _rendre(
        session, utilisateur_dev,
        modes_remuneration=["honoraires", "commission", "autre"],
        remuneration_precision="1 % de l'encours conseillé, honoraires de bilan",
        percoit_sur_commissions=True,
        rcp_montant_sinistre=Decimal("1570000"),
        rcp_montant_annee=Decimal("2320000"),
    )
    assert _debordements(html) == []


class TestApi:
    def test_generer_compose_sans_gabarit(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "lettre_mission"},
        )
        assert reponse.status_code == 201, reponse.text
        contenu = reponse.json()["contenu_html"]
        assert "Lettre<br /><em>de mission</em>" in contenu
        assert "Je soussigné(e) Henri BERTIN" in contenu

    def test_la_fiche_incomplete_refuse_avant_de_composer(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        """Même garde que le DER : une lettre de mission qui imprimerait un
        blanc à la place de l'ORIAS n'en est pas une."""
        cabinet = session.get(Cabinet, ID_CABINET_DEV)
        cabinet.code_orias = None
        session.flush()
        personne = make_personne(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "lettre_mission"},
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "cabinet_incomplet"

    def test_un_brouillon_se_recompose(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        """La lettre de mission entre dans `TYPES_COMPOSES` : un brouillon
        né vide (d'avant le composeur) se régénère."""
        from app.models.reglementaire import DocumentGenere

        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        document = DocumentGenere(
            personne_id=personne.id, type="lettre_mission",
            contenu_html="", statut="brouillon",
        )
        session.add(document)
        session.flush()
        reponse = client.post(
            f"/api/v1/documents-reglementaires/{document.id}/recomposer"
        )
        assert reponse.status_code == 200, reponse.text
        assert "Je soussigné(e) Henri BERTIN" in reponse.json()["contenu_html"]
