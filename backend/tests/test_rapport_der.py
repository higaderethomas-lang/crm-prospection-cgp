"""Le document d'entrée en relation composé : la fiche
du cabinet le remplit, la catégorie et le niveau en changent le texte, le
client atteste, deux signatures ferment, et le pied porte l'immatriculation
du cabinet."""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV
from app.services.rapports import der, donnees_der, formats, mentions
from tests.factories import (
    completer_fiche_cabinet, make_fiche_patrimoniale, make_personne,
)
from tests.lisible import lisible

AU = date(2026, 8, 27)


def _cabinet(session: SessionSql, **sur) -> Cabinet:
    cabinet = completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    for champ, valeur in sur.items():
        setattr(cabinet, champ, valeur)
    session.flush()
    return cabinet


def _rendre(session: SessionSql, utilisateur: Utilisateur, **sur) -> str:
    _cabinet(session, **sur)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    return der.construire_html(
        donnees_der.rassembler(session, utilisateur, personne, au=AU)
    )


class TestMentions:
    """`mentions.ligne_reglementaire` : la ligne réglementaire, sans blanc étiqueté."""

    def test_la_ligne_complete(self, session: SessionSql, utilisateur_dev) -> None:
        identite = mentions.depuis_cabinet(_cabinet(session))
        capital = formats.euros(Decimal("10000"), centimes=True)
        assert mentions.ligne_reglementaire(identite) == (
            f"Cabinet de développement, SAS au capital de {capital} - "
            "SIREN 812 345 678, RCS Paris - 12 rue de la Bourse, 75002 Paris - "
            "01 42 00 00 00 · contact@exemple.test - Code NAF 6622Z - "
            "Immatriculé à l'ORIAS sous le n° 12 345 678 (www.orias.fr) "
            "en qualité de courtier d'assurance"
        )

    def test_ce_qui_manque_est_omis(self, session: SessionSql, utilisateur_dev) -> None:
        identite = mentions.depuis_cabinet(
            _cabinet(session, code_naf=None, site_internet=None, capital_social=None)
        )
        ligne = mentions.ligne_reglementaire(identite)
        assert "NAF" not in ligne
        assert "capital" not in ligne
        assert "None" not in ligne

    def test_sans_cabinet_tout_est_vide(self) -> None:
        identite = mentions.depuis_cabinet(None)
        assert mentions.ligne_reglementaire(identite) == ""
        assert identite.modes_remuneration == ("commission",)


def test_la_ville_se_lit_en_fin_d_adresse() -> None:
    assert donnees_der.ville("12 rue de la Bourse, 75002 Paris") == "Paris"
    assert donnees_der.ville("3 avenue du Lac 69006 Lyon") == "Lyon"
    assert donnees_der.ville("rue sans code postal") == ""
    assert donnees_der.ville(None) == ""
    assert donnees_der.ville("4 place de Budapest, CS 92459, 75436 Paris Cedex 09") == "Paris"
    assert donnees_der.ville("BP 12345 75002 Paris") == "Paris"
    assert donnees_der.ville("12 rue de la Bourse, 75002 Paris, France") == ""


class TestDocument:
    def test_la_couverture_nomme_le_client_le_conseiller_et_le_cabinet(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        couverture = html.split("<article")[1]
        assert "Henri\u00a0BERTIN" in couverture  # insécable
        assert f"Remis le {formats.date_longue(AU)}" in couverture
        assert "Cabinet de développement" in couverture
        assert "Document<br /><em>d'entrée en relation</em>" in couverture
        assert "None" not in html

    def test_la_categorie_b_renvoie_a_la_liste_sur_demande(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le DER ne liste pas d'assureurs : il dit que la liste
        est disponible sur simple demande, sans promettre une liste vide."""
        html = _rendre(session, utilisateur_dev, categorie_courtier="b")
        assert "nombre restreint de contrats" in html
        assert "est disponible sur simple demande" in html
        assert "sont les suivantes" not in html

    def test_la_categorie_c_se_prevaut_d_une_analyse_impartiale(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev, categorie_courtier="c")
        assert "analyse impartiale et personnalisée" in html
        # Catégorie c : la rémunération se communique sur demande au-delà
        # de 20 000 euros de prime professionnelle.
        assert f"excède {formats.euros(20000)}" in html

    def test_le_niveau_de_conseil_change_la_phrase(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        assert "n'est pas en mesure de fournir un service de recommandation" in _rendre(
            session, utilisateur_dev, niveau_conseil=1
        )
        html = _rendre(session, utilisateur_dev, niveau_conseil=2)
        assert "est en mesure de fournir un service de recommandation" in html
        assert "n'est pas en mesure" not in html
        assert "Niveau de conseil 2" in html
        # Jamais de promesse d'évaluation périodique.
        assert "évaluation périodique" not in html

    def test_la_remuneration_suit_le_mode(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        assert "d'une commission (rémunération incluse dans la prime" in _rendre(
            session, utilisateur_dev
        )
        html = _rendre(
            session, utilisateur_dev, modes_remuneration=["honoraires"],
            remuneration_precision="1 % de l'encours conseillé",
        )
        assert "d'honoraires (rémunération payée directement" in html
        assert "1 % de l'encours conseillé" in html

    def test_chaque_mode_retenu_a_son_paragraphe(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Migration 0146 : plusieurs modes, plusieurs phrases, et la
        précision une seule fois."""
        html = _rendre(
            session, utilisateur_dev,
            modes_remuneration=["commission", "honoraires"],
            remuneration_precision="1 % de l'encours conseillé",
        )
        assert "d'honoraires (rémunération payée directement" in html
        assert "d'une commission (rémunération incluse dans la prime" in html
        assert html.count("1 % de l'encours conseillé") == 1
        # L'ordre du DER, pas celui de la saisie.
        assert html.index("d'honoraires") < html.index("d'une commission")
        # La commission seule ne traîne pas de précision derrière elle.
        seule = _rendre(
            session, utilisateur_dev, modes_remuneration=["commission"],
            remuneration_precision="1 % de l'encours conseillé",
        )
        assert "Précision sur la rémunération" not in seule

    def test_la_mention_des_sur_commissions_ne_s_imprime_que_si_la_case_est_cochee(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Cochée, la phrase obligatoire se
        met toute seule ; décochée, le DER n'en dit rien."""
        from app.services import fiche_cabinet

        html = _rendre(session, utilisateur_dev, percoit_sur_commissions=False)
        assert "surcommissions" not in html
        html = _rendre(session, utilisateur_dev, percoit_sur_commissions=True)
        assert "appelées surcommissions ou allocations exceptionnelles" in html
        assert "ne sont pas prélevées sur votre contrat" in html
        assert "conflit d'intérêts" in html
        # Trois paragraphes, un par ligne blanche du texte paramétré.
        assert html.count("Ces rémunérations sont assorties") == 1
        assert fiche_cabinet.MENTION_SUR_COMMISSIONS.split("\n\n")[0][:40] in html
        # Après les modes de rémunération, dans la même section.
        assert html.index("est rémunéré sur la base") < html.index("surcommissions")

    def test_le_cabinet_reecrit_sa_mention(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(
            session, utilisateur_dev, percoit_sur_commissions=True,
            mention_sur_commissions="Premier paragraphe.\n\nSecond paragraphe.",
        )
        assert "<p>Premier paragraphe.</p>" in html
        assert "<p>Second paragraphe.</p>" in html
        assert "allocations exceptionnelles" not in html

    def test_la_garantie_financiere_et_les_liens(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        assert "Sans objet : l'intermédiaire n'encaisse pas de fonds" in lisible(html)
        assert "n'entretient pas de relation significative" in html
        html = _rendre(
            session, utilisateur_dev, encaisse_des_fonds=True,
            garantie_financiere_assureur="Garant Exemple", garantie_financiere_numero="G-1",
            liens_financiers="Assureur Alpha (12 % du capital)",
        )
        assert "Garant Exemple, n° G-1" in html
        assert "a des liens financiers avec Assureur Alpha (12 % du capital)" in html
        assert "n'entretient pas" not in html

    def test_reclamation_mediation_et_donnees_personnelles(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev, rgpd_dpo="Pascal LAMBERT, dpo@exemple.test")
        assert "Service réclamation, 12 rue de la Bourse, 75002 Paris" in html
        assert "reclamation@exemple.test" in html
        assert "deux mois après l'envoi d'une première réclamation" in html
        assert "Médiateur de la consommation" in html
        assert "1 rue de la Médiation, 75001 Paris" in html
        assert "Responsable du traitement : Jean DUPONT, contact@exemple.test" in lisible(html)
        assert "Délégué à la protection des données : Pascal LAMBERT, dpo@exemple.test" in lisible(html)
        assert mentions.ADRESSE_CNIL in html

    def test_l_attestation_et_les_deux_signatures_ferment(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        derniere = html.split("<article")[-1]
        assert "Je soussigné(e) Henri BERTIN atteste avoir reçu" in derniere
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


class TestApi:
    def test_generer_compose_sans_gabarit(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "der"},
        )
        assert reponse.status_code == 201, reponse.text
        contenu = reponse.json()["contenu_html"]
        assert "Document<br /><em>d'entrée en relation</em>" in contenu
        assert "Je soussigné(e) Henri BERTIN" in contenu

    def test_l_apercu_refuse_une_fiche_incomplete(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        cabinet = session.get(Cabinet, ID_CABINET_DEV)
        cabinet.code_orias = None
        session.flush()
        personne = make_personne(session)
        reponse = client.get(f"/api/v1/personnes/{personne.id}/der/apercu")
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "cabinet_incomplet"


def test_aucune_feuille_du_der_ne_passe_sous_son_pied(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Même garde que le bilan : le pied à mentions ne mange pas le corps."""
    from tests.test_rapport_bilan_kyc import _debordements

    html = _rendre(
        session, utilisateur_dev,
        adresse="Immeuble Le Quadrilobe, 12 rue de la Bourse, entrée B, 75002 Paris",
        site_internet="https://cabinet-de-developpement-conseil-patrimonial.exemple.test",
        # Le cas le plus long de la section rémunération (migration 0146) :
        # trois modes, leur précision et les trois paragraphes des
        # sur-commissions.
        modes_remuneration=["honoraires", "commission", "autre"],
        remuneration_precision="1 % de l'encours conseillé, honoraires de bilan",
        percoit_sur_commissions=True,
    )
    assert _debordements(html) == []


class TestRecomposer:
    """Un brouillon composé se régénère, un document figé
    jamais, un gabarit ne se compose pas."""

    def test_un_brouillon_vide_se_recompose(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        from app.models.reglementaire import DocumentGenere

        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        # Un DER né VIDE, comme avant le composeur.
        document = DocumentGenere(
            personne_id=personne.id, type="der", contenu_html="", statut="brouillon",
        )
        session.add(document)
        session.flush()
        reponse = client.post(f"/api/v1/documents-reglementaires/{document.id}/recomposer")
        assert reponse.status_code == 200, reponse.text
        assert "Je soussigné(e) Henri BERTIN" in reponse.json()["contenu_html"]
        assert reponse.json()["statut"] == "brouillon"

    def test_un_document_fige_ne_se_recompose_pas(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        from app.models.reglementaire import DocumentGenere

        personne = make_personne(session)
        fige = DocumentGenere(
            personne_id=personne.id, type="der", contenu_html="<p>x</p>", statut="finalise",
        )
        session.add(fige)
        session.flush()
        r = client.post(f"/api/v1/documents-reglementaires/{fige.id}/recomposer")
        assert r.status_code == 409 and r.json()["erreur"]["code"] == "statut_invalide"


class TestLeDerReelDUnCabinet:
    """Le DER d'un cabinet réel porte six sections et un tableau de RC pro :
    ils y sont, dans son ordre."""

    def test_la_rc_pro_en_tableau_quand_les_plafonds_sont_dits(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(
            session, utilisateur_dev,
            rcp_montant_sinistre=Decimal("1570000"), rcp_montant_annee=Decimal("2320000"),
            rcp_date_debut=date(2025, 1, 1), rcp_date_expiration=date(2026, 2, 28),
        )
        assert "Montants de garantie de la responsabilité civile professionnelle" in html
        assert formats.euros(Decimal("1570000")) in html
        assert formats.euros(Decimal("2320000")) in html
        assert "Du 1er janvier 2025 au 28 février 2026" in html
        assert "Intermédiation en assurance" in html

    def test_un_plafond_absent_rend_un_tiret_nu_jamais_une_balise(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """`_tableau` échappe ses cellules : le `formats.TIRET` balisé s'y
        imprimerait sinon en toutes lettres (« <span class='nul'>-</span> »)."""
        html = _rendre(
            session, utilisateur_dev,
            rcp_montant_sinistre=Decimal("1570000"), rcp_montant_annee=None,
            rcp_date_debut=None, rcp_date_expiration=None,
        )
        assert "Montants de garantie" in html
        assert "span class=" not in html.split("Montants de garantie")[1].split("</table>")[0]

    def test_sans_plafond_la_ligne_d_avant_suffit(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(
            session, utilisateur_dev,
            rcp_montant_sinistre=None, rcp_montant_annee=None, rcp_date_debut=None,
        )
        assert "Montants de garantie" not in html
        assert "Responsabilité civile professionnelle" in html

    def test_les_sections_fixes_du_der_reel(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = _rendre(session, utilisateur_dev)
        # Durabilité (règlement (UE) 2019/2088, article 2 point 24).
        assert "Politique en matière de durabilité" in html
        assert "règlement (UE) 2019/2088" in html
        assert "règlement Taxonomie" in html
        # Support durable (article 325-5 RG AMF) : le choix RÉEL du client
        # (`support_communication`), jamais un choix électronique en dur -
        # voir `TestSupportCommunication` pour les trois cas ; ici, rien
        # n'a été recueilli (`make_personne` par défaut).
        assert "article 325-5 du règlement général de l'AMF" in html
        assert "n'a pas encore été recueilli auprès du client" in html
        # Moyens de communication, mise à jour, convention sur la preuve.
        assert "adresses professionnelles et les adresses partagées" in html
        assert "exemplaire contresigné" in html
        assert "articles 1366 et 1367 du Code civil" in html
        assert "règlement (UE) 910/2014 (eIDAS)" in html
        # La convention vaut POUR le cas d'une signature électronique, elle
        # ne la constate pas (un DER signé sur papier ne doit pas affirmer
        # le contraire).
        assert "Lorsque le présent document est signé électroniquement" in html
        assert "Code civil, que le présent document est signé" not in html
        # Dans l'ordre du DER de référence : durabilité avant les réclamations, preuve avant l'attestation.
        assert html.index("Politique en matière de durabilité") < html.index("Réclamations et médiation")
        assert html.index("Convention sur la preuve") < html.index("Je soussigné")

    def test_les_delais_de_traitement_de_la_reclamation_se_disent(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Recommandation ACPR 2022-R-01 : les deux
        délais que le cabinet s'engage à tenir. Sans eux, le manquement se
        constate à la seule lecture du document."""
        html = _rendre(session, utilisateur_dev)
        assert "s'engage à traiter votre réclamation dans les délais suivants" in html
        assert (
            "Dix jours ouvrables maximum à compter de la date d'envoi de la "
            "réclamation, pour accuser réception, sauf si la réponse elle-même "
            "est apportée au client dans ce délai."
        ) in html
        assert (
            "Deux mois maximum entre la date d'envoi de la réclamation et la "
            "date d'envoi de la réponse au client, sauf survenance de "
            "circonstances particulières dûment justifiées."
        ) in html
        # Les délais s'annoncent avec la saisine interne, avant le médiateur.
        assert html.index("Dix jours ouvrables") < html.index("Médiateur de la consommation")

    def test_aucune_liste_du_der_ne_sort_sans_sa_classe(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le reset de la charte (`* { margin: 0; padding: 0 }`) laisse un
        `<ul>` nu sans retrait ET à la taille de police du navigateur : mesuré
        à Chromium, 12,27 px contre 10,93 px pour le texte voisin, soit deux
        engagements de délai imprimés PLUS GROS que le reste du document, puces
        à cheval sur la marge. La classe n'est pas décorative."""
        html = _rendre(session, utilisateur_dev)
        assert "<ul>" not in html
        assert html.count("<ul") == html.count("<ul class='der-liste'>")

    def test_la_duree_de_conservation_des_donnees_se_dit(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """RGPD article 13.2.a : la durée de conservation
        est une information obligatoire à la collecte."""
        html = _rendre(session, utilisateur_dev)
        assert (
            "Les données collectées vous concernant vous et vos proches seront "
            "conservées pendant toute la durée de nos relations contractuelles "
            "et ensuite en archive pendant un délai de cinq (5) ans, à défaut "
            "des délais plus courts ou plus longs spécialement prévus notamment "
            "en cas de litige."
        ) in html


class TestSupportCommunication:
    """Le choix RÉEL du support de remise (`personne.support_communication`,
    migration 0153) : le DER n'affirme pas, pour TOUT client, avoir recueilli
    un choix pour le support électronique par une case cochée en dur. La case
    cochée suit le choix réel, et l'absence
    de choix se dit en toutes lettres plutôt que de s'inventer une case."""

    def _avec_choix(
        self, session: SessionSql, utilisateur: Utilisateur, choix: str | None
    ) -> str:
        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        personne.support_communication = choix
        session.flush()
        return der.construire_html(
            donnees_der.rassembler(session, utilisateur, personne, au=AU)
        )

    def test_electronique_coche_la_bonne_case(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = self._avec_choix(session, utilisateur_dev, "electronique")
        assert "[X] le support durable électronique" in html
        assert "[ ] le support papier" in html
        assert "[X] le support papier" not in html

    def test_papier_coche_la_bonne_case_avec_un_texte_adapte(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = self._avec_choix(session, utilisateur_dev, "papier")
        assert "[X] le support papier" in html
        assert "remis sur support papier" in html
        assert "[ ] le support durable électronique" in html
        assert "[X] le support durable électronique" not in html

    def test_choix_jamais_demande_ne_coche_rien(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        html = self._avec_choix(session, utilisateur_dev, None)
        assert "n'a pas encore été recueilli auprès du client" in html
        assert "[X]" not in html
        assert "[ ]" not in html


class TestLesObjectifsDuClient:
    """Les objectifs du client remontent dans le document d'entrée en
    relation. La seule section du DER qui parle du
    client, et la seule facultative."""

    def _avec_objectifs(
        self, session: SessionSql, utilisateur: Utilisateur, objectifs: list
    ) -> str:
        _cabinet(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        make_fiche_patrimoniale(session, personne, {"objectifs": objectifs})
        return der.construire_html(
            donnees_der.rassembler(session, utilisateur, personne, au=AU)
        )

    def test_les_deux_objectifs_remontent_avec_horizon_et_montant(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le critère d'acceptation du ticket, mot pour mot : cinq ans pour
        50 000 euros, dix ans pour 100 000 euros."""
        html = self._avec_objectifs(session, utilisateur_dev, [
            {"libelle": "Constituer un capital", "horizon": "5 ans", "montant": "50000"},
            {"libelle": "Transmettre le patrimoine", "horizon": "10 ans",
             "montant": "100000"},
        ])
        assert "Vos objectifs" in html
        assert "<td class='gauche'>Constituer un capital</td>" in html
        assert "<td class='gauche'>5 ans</td>" in html
        assert f"<td class='gauche'>{formats.euros(50000)}</td>" in html
        assert "<td class='gauche'>Transmettre le patrimoine</td>" in html
        assert "<td class='gauche'>10 ans</td>" in html
        assert f"<td class='gauche'>{formats.euros(100000)}</td>" in html
        # Après les sections réglementaires, avant l'attestation.
        assert html.index("Convention sur la preuve") < html.index("Vos objectifs")
        assert html.index("Vos objectifs") < html.index("Je soussigné")

    def test_un_revenu_vise_s_imprime_par_mois(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Retraite et revenus complémentaires
        se saisissent en €/mois ; imprimés sans « /mois », 1 500 se lirait
        comme un capital."""
        html = self._avec_objectifs(session, utilisateur_dev, [
            {"libelle": "Préparer sa retraite", "horizon": "", "montant": "1500"},
            {"libelle": "Percevoir des revenus complémentaires", "horizon": "",
             "montant": "800"},
            {"libelle": "Constituer un capital", "horizon": "", "montant": "50000"},
        ])
        assert f"<td class='gauche'>{formats.euros(1500)}/mois</td>" in html
        assert f"<td class='gauche'>{formats.euros(800)}/mois</td>" in html
        assert f"<td class='gauche'>{formats.euros(50000)}</td>" in html

    def test_un_objectif_sans_horizon_ni_montant_s_imprime_quand_meme(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Une fiche ancienne porte des chaînes nues : elle
        remonte, ses deux colonnes vides se lisant « - » comme partout."""
        html = self._avec_objectifs(
            session, utilisateur_dev, ["Préparer la retraite"]
        )
        assert "<td class='gauche'>Préparer la retraite</td>" in html
        assert "<td class='gauche'>-</td>" in html

    def test_sans_objectif_la_section_n_existe_pas(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Un DER se remet à l'entrée en relation, souvent avant que la
        fiche soit remplie : pas de titre orphelin, et la garde
        `cabinet_incomplet` ne bouge pas."""
        assert "Vos objectifs" not in _rendre(session, utilisateur_dev)
        assert "Vos objectifs" not in self._avec_objectifs(session, utilisateur_dev, [])

    def test_aucune_feuille_ne_passe_sous_son_pied_avec_les_objectifs(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """La section entre dans la pagination comme les autres : ni titre
        orphelin, ni corps sous le filet du pied."""
        from tests.test_rapport_bilan_kyc import _debordements

        html = self._avec_objectifs(session, utilisateur_dev, [
            {"libelle": f"Objectif numéro {rang}", "horizon": "Moyen terme (3-8 ans)",
             "montant": "120000"}
            for rang in range(1, 21)
        ])
        assert _debordements(html) == []


class TestAttestationDUneSociete:
    """Pas de « Je soussigné(e) Denis TEXIER, Représentant légal atteste »,
    sans la société représentée ni la virgule qui ferme l'incise."""

    def test_le_representant_nomme_la_societe(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _cabinet(session)
        dirigeant = make_personne(session, prenom="Denis", nom="Texier")
        societe = make_personne(session, prenom="", nom="Manufacture Vercors", nature="morale")
        societe.dirigeant_id = dirigeant.id
        session.flush()
        html = lisible(der.construire_html(
            donnees_der.rassembler(session, utilisateur_dev, societe, au=AU)
        ))
        assert (
            "Je soussigné(e) Denis TEXIER, représentant légal de Manufacture "
            "Vercors, atteste avoir reçu"
        ) in html

    def test_la_case_de_signature_nomme_le_representant(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le DER d'une société ne se signe pas sous « LE CLIENT Bellerive
        Gestion », sans le nom de la personne qui signe."""
        _cabinet(session)
        dirigeant = make_personne(session, prenom="Denis", nom="Texier")
        societe = make_personne(session, prenom="", nom="Manufacture Vercors", nature="morale")
        societe.dirigeant_id = dirigeant.id
        session.flush()
        html = lisible(der.construire_html(
            donnees_der.rassembler(session, utilisateur_dev, societe, au=AU)
        ))
        assert (
            "<div class='signature-nom'>Denis TEXIER, pour Manufacture Vercors</div>"
        ) in html

    def test_la_civilite_connue_accorde_le_soussigne(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Pas de « Je soussigné(e) Richard TELLIER » quand la civilité (M.)
        est connue. La civilité est celle de QUI SIGNE."""
        _cabinet(session)
        henri = make_personne(session, prenom="Henri", nom="Bertin")
        henri.civilite = "M."
        sylvie = make_personne(session, prenom="Sylvie", nom="Vidal")
        sylvie.civilite = "Mme"
        societe = make_personne(session, prenom="", nom="Arve Gestion", nature="morale")
        societe.dirigeant_id = sylvie.id
        session.flush()

        def attestation(personne) -> str:
            return lisible(der.construire_html(
                donnees_der.rassembler(session, utilisateur_dev, personne, au=AU)
            ))

        assert "Je soussigné Henri BERTIN atteste" in attestation(henri)
        assert "Je soussignée Sylvie VIDAL atteste" in attestation(sylvie)
        assert "Je soussignée Sylvie VIDAL, représentant légal d'Arve Gestion," in attestation(societe)

    def test_la_formule_commune(self) -> None:
        assert formats.soussigne("Joseph CHARPENTIER", "Joseph CHARPENTIER") == (
            "Je soussigné(e) Joseph CHARPENTIER"
        )
        assert formats.soussigne("Joseph CHARPENTIER", "Joseph CHARPENTIER", civilite="M.") == (
            "Je soussigné Joseph CHARPENTIER"
        )
        assert formats.soussigne("Sylvie VIDAL", "Sylvie VIDAL", civilite="Mme") == (
            "Je soussignée Sylvie VIDAL"
        )
        assert formats.soussigne("Denis TEXIER", "Alpha SAS", "Président") == (
            "Je soussigné(e) Denis TEXIER, président d'Alpha SAS,"
        )
