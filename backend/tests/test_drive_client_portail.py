"""Le drive du client sur son portail : le client voit SEULEMENT ce
qui le concerne.

Ce que ces tests tiennent, dans l'ordre de ce qui coûterait le plus cher : ce
qui NE descend PAS. Le portail s'ouvre sans compte, sur un jeton qui peut être
transféré, imprimé, retrouvé dans une boîte mail.
"""

import uuid
from datetime import date, datetime, timezone

import pytest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import QuestionnaireEnvoi
from app.models.reglementaire import DocumentGenere, PieceDossier
from app.routers import depot
from app.routers.depot import GardeParIp
from tests.socle import ID_UTILISATEUR_DEV
from app.services import drive_client, lien_depot
from tests.factories import make_personne


@pytest.fixture(autouse=True)
def garde_ip_vierge(monkeypatch):
    monkeypatch.setattr(depot, "garde_ip", GardeParIp())


def _lien(session: SessionSql):
    personne = make_personne(session, prenom="Pascal", nom="Lambert")
    _, jeton = lien_depot.creer_lien(
        session, personne.id, cree_par=ID_UTILISATEUR_DEV
    )
    return personne, jeton


def _document(session: SessionSql, personne_id, type_: str, statut="finalise"):
    document = DocumentGenere(
        personne_id=personne_id,
        type=type_,
        contenu_html="<p>Contenu</p>",
        statut=statut,
    )
    session.add(document)
    session.flush()
    return document


def _piece(session: SessionSql, personne_id, nom_fichier: str) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne_id,
        type="autre",
        nom_fichier=nom_fichier,
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=1024,
        mime="application/pdf",
        deposee_par_client=True,
    )
    session.add(piece)
    session.flush()
    return piece


def _drive(client_anonyme: TestClient, jeton: str) -> list[dict]:
    reponse = client_anonyme.get(f"/api/v1/depot/{jeton}/documents")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["elements"]


class TestCeQuiNeDescendJamais:
    """La liste blanche, dans le sens qui compte."""

    def test_le_rapport_LCB_FT_reste_au_cabinet(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Ils décrivent le client, ils ne lui sont pas destinés : un rapport
        de vigilance remis à la personne surveillée n'a plus d'objet."""
        personne, jeton = _lien(session)
        _document(session, personne.id, "rapport_lcb_ft")
        assert _drive(client_anonyme, jeton) == []

    def test_un_BROUILLON_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Un document qu'on est en train d'écrire n'est pas un document, et
        il n'a pas de PDF."""
        personne, jeton = _lien(session)
        _document(session, personne.id, "der", statut="brouillon")
        assert _drive(client_anonyme, jeton) == []


    def test_le_CONTROLE_LCB_FT_ne_descend_pas_et_ne_se_telecharge_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Le rapport LCB-FT était gardé, le QUESTIONNAIRE qui le nourrit ne
        l'était pas.

        `_questionnaires` prenait tout envoi validé sans regarder son modèle,
        et le libellé retombait sur le code brut - « lcbft_operation » écrit
        au client, avec derrière un PDF de 103 Ko qui dit son niveau de
        vigilance et les motifs retenus. D'où une liste blanche : une liste noire
        aurait laissé passer le premier type de document ajouté ensuite, et ce
        type-là pouvait être un rapport interne. Les modèles LCB-FT sont nés
        APRÈS la table des libellés.

        LES DEUX CHEMINS SE FERMENT ENSEMBLE parce qu'`autorise` relit
        `lignes` : la liste ne le montre plus, et l'identifiant deviné se
        heurte au même refus. Ce test tient les deux, le second étant celui
        qui compte - le jeton est public.
        """
        personne, jeton = _lien(session)
        # Posé comme `lcbft_controle` le pose : `valide_par` y dit que c'est
        # le CONSEILLER qui a rempli.
        envoi = QuestionnaireEnvoi(
            personne_id=personne.id,
            famille="client",
            modele="lcbft_client",
            demande_par=ID_UTILISATEUR_DEV,
            valide_par=ID_UTILISATEUR_DEV,
            valide_le=datetime.now(timezone.utc),
            reponses={},
        )
        session.add(envoi)
        session.flush()

        assert _drive(client_anonyme, jeton) == []
        refuse = client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/questionnaire/{envoi.id}"
        )
        assert refuse.status_code == 404


    def test_la_liste_date_au_jour_de_Paris_et_pas_au_jour_UTC(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """La ligne dit le même jour que le PDF qu'elle ouvre.

        Le commit `ee3dc6ab` a mis les documents à l'heure de Paris ; la LISTE
        du portail, elle, tronquait encore l'horodatage UTC. Entre minuit à
        Paris et minuit UTC, le client lisait donc « 08/09 » sur une ligne
        dont le résumé imprimé dit « 09/09 » - deux dates pour un seul acte,
        dans le seul écran qu'il voit.

        L'instant choisi est celui du défaut d'origine : 01h32 à Paris, soit
        la veille en UTC.
        """
        personne, jeton = _lien(session)
        piece = _piece(session, personne.id, "cni.pdf")
        # 2026-09-08T23:32Z, c'est le 9 septembre à 01h32 à Paris.
        piece.televerse_le = datetime(2026, 9, 8, 23, 32, tzinfo=timezone.utc)
        session.flush()

        (ligne,) = _drive(client_anonyme, jeton)
        assert ligne["date"] == "2026-09-09", (
            f"la liste date au jour UTC : {ligne['date']}"
        )

    def test_le_refus_du_drive_ne_parle_pas_de_questionnaire(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Un client qui cliquait sur sa pièce d'identité
        ou sur sa lettre de mission lisait « Ce questionnaire n'est pas
        disponible ».

        Le drive réutilisait le refus des PAGES de questionnaire :
        le mot était faux dans deux cas sur trois.

        L'UNICITÉ DU REFUS EST CONSERVÉE, et c'est elle qui protège : un seul
        message pour les trois catégories du drive, donc rien à apprendre de
        qui devine un identifiant. Elle vaut PAR CONTEXTE, pas dans l'absolu -
        le contexte est déjà donné par l'URL demandée.
        """
        _, jeton = _lien(session)
        inconnu = uuid.uuid4()

        for categorie in ("piece", "document", "questionnaire"):
            refus = client_anonyme.get(
                f"/api/v1/depot/{jeton}/documents/{categorie}/{inconnu}"
            )
            assert refus.status_code == 404, (categorie, refus.text)
            corps = refus.json()
            # Un seul et même message pour les trois : rien ne distingue une catégorie
            # d'une autre, ni un identifiant inconnu d'un identifiant d'autrui.
            assert corps["code"] == "ligne_indisponible", categorie
            assert "questionnaire" not in corps["message"], categorie

    def test_une_piece_SUPPRIMEE_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Une ligne du drive était une pièce que le conseiller avait retirée
        (`brouillon-scan.pdf`).

        Le retrait est un SOFT DELETE (doctrine du repo) : la ligne reste pour
        l'histoire, l'objet part du bucket. Tous les autres lecteurs de
        `piece_dossier` filtrent `supprime_le IS NULL` (16 requêtes, 9 modules) ;
        `_pieces` était le seul à ne pas le faire, si bien que le portail
        montrait au client une pièce retirée de son dossier, et que le clic
        rendait 404 puisque l'objet n'existait plus.
        """
        personne, jeton = _lien(session)
        vivante = _piece(session, personne.id, "cni.pdf")
        retiree = _piece(session, personne.id, "scan-retire.pdf")
        retiree.supprime_le = datetime.now(timezone.utc)
        session.flush()

        assert [ligne["libelle"] for ligne in _drive(client_anonyme, jeton)] == [
            "cni.pdf"
        ]
        # LES DEUX CHEMINS SE FERMENT ENSEMBLE (`autorise` relit `lignes`) : la
        # liste ne la montre plus, et l'identifiant deviné se heurte au même
        # refus. Le second compte le plus, le jeton est public.
        assert client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/piece/{retiree.id}"
        ).status_code == 404
        assert drive_client.autorise(session, personne.id, "piece", vivante.id)

    def test_le_document_d_un_AUTRE_client_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        autre = make_personne(session, prenom="Bruno", nom="Guillot")
        chez_l_autre = _document(session, autre.id, "der")
        assert _drive(client_anonyme, jeton) == []
        refuse = client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/{chez_l_autre.id}"
        )
        assert refuse.status_code == 404


class TestCeQuiDescend:
    def test_les_documents_qui_lui_sont_destines(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        _document(session, personne.id, "der")
        _document(session, personne.id, "lettre_mission")
        libelles = {ligne["libelle"] for ligne in _drive(client_anonyme, jeton)}
        assert libelles == {
            "Document d'entrée en relation", "Lettre de mission",
        }


class TestLeBilanDuClient:
    """Premier pas de l'espace client : le client
    relit SON bilan patrimonial depuis son lien, en lecture seule. Même liste
    blanche que le reste du drive : figé, jamais un brouillon, jamais celui
    d'un autre."""

    def test_le_bilan_fige_descend_sous_son_nom(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        _document(session, personne.id, "bilan_patrimonial", statut="signe")
        assert [l["libelle"] for l in _drive(client_anonyme, jeton)] == [
            "Bilan patrimonial"
        ]

    def test_un_bilan_en_brouillon_ou_refuse_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        _document(session, personne.id, "bilan_patrimonial", statut="brouillon")
        refuse = _document(session, personne.id, "bilan_patrimonial", statut="refuse")
        assert _drive(client_anonyme, jeton) == []
        assert not drive_client.autorise(session, personne.id, "document", refuse.id)

    def test_le_bilan_d_un_autre_client_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        autre = make_personne(session, prenom="Bruno", nom="Guillot")
        chez_l_autre = _document(session, autre.id, "bilan_patrimonial", statut="signe")
        assert _drive(client_anonyme, jeton) == []
        assert client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/{chez_l_autre.id}"
        ).status_code == 404


class TestLeBilanDuFoyer:
    """Chaque membre du couple voit
    l'intégralité du bilan du foyer, puisque les deux signent la conformité. Le
    bilan du conjoint descend ; ses autres documents, jamais."""

    def test_le_bilan_signe_par_le_conjoint_descend(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        from tests.factories import make_foyer

        personne, jeton = _lien(session)
        conjoint = make_personne(session, prenom="Anne", nom="Lambert")
        make_foyer(session, personne, conjoint)
        _document(session, conjoint.id, "bilan_patrimonial", statut="signe")
        assert [l["libelle"] for l in _drive(client_anonyme, jeton)] == ["Bilan patrimonial"]

    def test_les_autres_documents_du_conjoint_ne_descendent_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        from tests.factories import make_foyer

        personne, jeton = _lien(session)
        conjoint = make_personne(session, prenom="Anne", nom="Lambert")
        make_foyer(session, personne, conjoint)
        chez_le_conjoint = _document(session, conjoint.id, "der", statut="signe")
        assert _drive(client_anonyme, jeton) == []
        assert not drive_client.autorise(session, personne.id, "document", chez_le_conjoint.id)

    def test_un_bilan_de_foyer_en_brouillon_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        from tests.factories import make_foyer

        personne, jeton = _lien(session)
        conjoint = make_personne(session, prenom="Anne", nom="Lambert")
        make_foyer(session, personne, conjoint)
        _document(session, conjoint.id, "bilan_patrimonial", statut="brouillon")
        assert _drive(client_anonyme, jeton) == []

    def test_le_bilan_d_un_autre_foyer_ne_descend_toujours_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        from tests.factories import make_foyer

        personne, jeton = _lien(session)
        voisin = make_personne(session, prenom="Bruno", nom="Guillot")
        epouse = make_personne(session, prenom="Agnes", nom="Guillot")
        make_foyer(session, voisin, epouse)
        _document(session, epouse.id, "bilan_patrimonial", statut="signe")
        assert _drive(client_anonyme, jeton) == []


class TestLeTelechargement:
    def test_l_autorisation_est_RELUE_depuis_le_magasin(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Jamais depuis la liste servie plus tôt : le jeton est public, et un
        identifiant deviné doit se heurter à la même règle que l'affichage."""
        personne, _jeton = _lien(session)
        interdit = _document(session, personne.id, "rapport_lcb_ft")
        assert not drive_client.autorise(
            session, personne.id, "document", interdit.id
        )

    def test_une_categorie_hors_vocabulaire_est_refusee(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Vocabulaire fermé : c'est elle qui décide de quel magasin on lit, et
        elle vient d'une URL publique."""
        personne, jeton = _lien(session)
        document = _document(session, personne.id, "der")
        refuse = client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/tout/{document.id}"
        )
        assert refuse.status_code == 404
        assert not drive_client.autorise(
            session, personne.id, "tout", document.id
        )

    def test_un_identifiant_illisible_rend_le_meme_refus(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Un refus unique pour tous les cas : il n'apprend rien à qui
        essaie."""
        _personne, jeton = _lien(session)
        assert client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/pas-un-uuid"
        ).status_code == 404
        assert client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/{uuid.uuid4()}"
        ).status_code == 404


class TestLaVersionLaPlusOfficielle:
    """À chaque étape, la dernière version : généré -> en ligne, signé -> on
    remplace par le signé, la version la plus officielle."""

    def test_un_document_REFUSE_ne_descend_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """`!= brouillon` le laissait passer : un document que le client
        vient de refuser de signer n'a rien à faire dans son drive."""
        personne, jeton = _lien(session)
        refuse = _document(session, personne.id, "der", statut="refuse")
        assert _drive(client_anonyme, jeton) == []
        assert not drive_client.autorise(
            session, personne.id, "document", refuse.id
        )

    def test_un_document_en_signature_descend_encore(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        personne, jeton = _lien(session)
        _document(session, personne.id, "der", statut="envoye_signature")
        assert [l["categorie"] for l in _drive(client_anonyme, jeton)] == ["document"]

    def test_la_date_affichee_est_celle_de_la_signature(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Signé, c'est la version signée qui est servie : la date doit être
        la sienne, pas celle de la finalisation."""
        from datetime import date, datetime, timezone

        personne, jeton = _lien(session)
        document = _document(session, personne.id, "der", statut="signe")
        document.finalise_le = datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc)
        document.signe_le = date(2026, 9, 5)
        session.flush()
        [ligne] = _drive(client_anonyme, jeton)
        assert ligne["date"] == "2026-09-05"

    def test_sans_signature_la_date_reste_la_finalisation(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        from datetime import datetime, timezone

        personne, jeton = _lien(session)
        document = _document(session, personne.id, "der")
        document.finalise_le = datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc)
        session.flush()
        [ligne] = _drive(client_anonyme, jeton)
        assert ligne["date"] == "2026-09-01"

    def test_le_telechargement_sert_le_pdf_signe_des_qu_il_existe(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        """Le portail passe par `lire_pdf_officiel` : le signé remplace la
        finalisation sans que la ligne du drive change."""
        personne, jeton = _lien(session)
        document = _document(session, personne.id, "der", statut="signe")
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_pdf_signe",
            lambda document_id: b"%PDF-signe",
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_pdf",
            lambda document_id: b"%PDF-finalise",
        )
        reponse = client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/{document.id}"
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.content == b"%PDF-signe"

    def test_sans_pdf_signe_la_finalisation_est_servie(
        self, client_anonyme: TestClient, session: SessionSql, monkeypatch
    ) -> None:
        personne, jeton = _lien(session)
        document = _document(session, personne.id, "der")
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_pdf_signe",
            lambda document_id: None,
        )
        monkeypatch.setattr(
            "app.routers.depot.stockage_documents.lire_pdf",
            lambda document_id: b"%PDF-finalise",
        )
        reponse = client_anonyme.get(
            f"/api/v1/depot/{jeton}/documents/document/{document.id}"
        )
        assert reponse.status_code == 200, reponse.text
        assert reponse.content == b"%PDF-finalise"


class TestDeuxLignesNeSeLisentJamaisPareil:
    """Deux lignes strictement indistinguables, sans aucun
    moyen pour le client de savoir laquelle ouvrir. Le libellé vient d'une
    table fermée, deux objets du même type le rendent identique. Trois
    règles : un libellé sans jumeau reste
    nu ; des jumeaux aux qualifiants tous présents et tous différents
    prennent le leur ; sinon TOUT le groupe passe à l'ordinal.

    L'IDENTITÉ D'UNE LIGNE DE DRIVE EST CE QU'ELLE MONTRE, libellé ET date :
    l'écran affiche les deux (`DriveDepot.tsx`), deux documents de deux
    jours différents se distinguent donc déjà.
    """


    def test_deux_documents_du_meme_type_le_meme_jour_se_departagent(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Deux documents du même type signés le même jour rendaient deux
        lignes strictement identiques."""
        personne, jeton = _lien(session)
        premier = _document(session, personne.id, "lettre_mission", statut="signe")
        premier.finalise_le = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        premier.signe_le = date(2026, 9, 3)
        second = _document(session, personne.id, "lettre_mission", statut="signe")
        second.finalise_le = datetime(2026, 9, 3, 15, 0, tzinfo=timezone.utc)
        second.signe_le = date(2026, 9, 3)
        session.flush()

        assert [ligne["libelle"] for ligne in _drive(client_anonyme, jeton)] == [
            "Lettre de mission · Document 1",
            "Lettre de mission · Document 2",
        ]

    def test_deux_documents_du_meme_type_a_des_JOURS_DIFFERENTS_restent_nus(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """Deux documents, l'un du 03/09 l'autre du 06/09 : chaque ligne porte
        sa date, il n'y a rien à départager."""
        personne, jeton = _lien(session)
        premier = _document(session, personne.id, "lettre_mission", statut="signe")
        premier.finalise_le = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        premier.signe_le = date(2026, 9, 3)
        second = _document(session, personne.id, "lettre_mission", statut="signe")
        second.finalise_le = datetime(2026, 9, 6, 9, 0, tzinfo=timezone.utc)
        second.signe_le = date(2026, 9, 6)
        session.flush()

        assert [ligne["libelle"] for ligne in _drive(client_anonyme, jeton)] == [
            "Lettre de mission",
            "Lettre de mission",
        ]

    def test_deux_pieces_de_MEME_NOM_le_meme_jour_se_departagent(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """La dédup du portail porte sur le SHA-256, pas sur le nom :
        deux fichiers différents nommés pareil passent tous les deux, et le
        client relit deux lignes identiques."""
        personne, jeton = _lien(session)
        premiere = _piece(session, personne.id, "justificatif.pdf")
        premiere.televerse_le = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        seconde = _piece(session, personne.id, "justificatif.pdf")
        seconde.televerse_le = datetime(2026, 9, 3, 16, 0, tzinfo=timezone.utc)
        session.flush()

        assert [ligne["libelle"] for ligne in _drive(client_anonyme, jeton)] == [
            "Pièce 1 · justificatif.pdf",
            "Pièce 2 · justificatif.pdf",
        ]

    def test_les_libelles_ne_changent_pas_d_un_chargement_a_l_autre(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """LE TRI EST FERMÉ SUR L'ID, et ce n'est pas cosmétique : deux
        objets nés dans la même transaction portent le même horodatage à la
        microseconde près (c'est le cas des seeds de démo), l'ordre est alors
        laissé au moteur. Depuis que le rang porte un ordinal AFFICHÉ, un
        ordre instable renomme les deux lignes d'un chargement à l'autre.

        Cinq relances : un défaut d'ordre ne se manifeste pas toujours au
        premier appel."""
        personne, jeton = _lien(session)
        instant = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        for _ in range(2):
            piece = _piece(session, personne.id, "justificatif.pdf")
            piece.televerse_le = instant
        session.flush()

        premier = [ligne["libelle"] for ligne in _drive(client_anonyme, jeton)]
        assert premier == [
            "Pièce 1 · justificatif.pdf",
            "Pièce 2 · justificatif.pdf",
        ]
        for relance in range(4):
            assert [
                ligne["libelle"] for ligne in _drive(client_anonyme, jeton)
            ] == premier, f"relance {relance + 1}"

    def test_l_ordinal_suit_l_ID_quand_l_horodatage_ne_departage_pas(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """LA CLÉ DE RUPTURE EST L'ID, et rien ne la remplace : deux objets
        nés dans la même transaction portent le même horodatage, `ORDER BY`
        n'a alors plus rien à comparer et l'ordre revient au moteur.

        Le défaut ne se voit pas en relançant la même requête, qui rend
        volontiers le même ordre : il se voit quand l'ordre PHYSIQUE change
        sous la table. Une ligne réécrite part en fin de tas ; on réécrit
        donc celle dont l'id est le plus petit, pour que le tas soit
        exactement l'inverse des ids. Sans clé de rupture, « Pièce 1 » passe
        à l'autre."""
        personne, jeton = _lien(session)
        instant = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        premiere = _piece(session, personne.id, "justificatif.pdf")
        premiere.televerse_le = instant
        seconde = _piece(session, personne.id, "justificatif.pdf")
        seconde.televerse_le = instant
        session.flush()
        plus_petite = min((premiere, seconde), key=lambda piece: str(piece.id))
        plus_petite.taille_octets = 2048
        session.flush()

        par_libelle = {
            ligne["libelle"]: ligne["id"] for ligne in _drive(client_anonyme, jeton)
        }
        assert par_libelle["Pièce 1 · justificatif.pdf"] == str(plus_petite.id), (
            "l'ordinal a suivi l'ordre du tas et non la clé fermée"
        )

    def test_l_ordinal_d_un_DOCUMENT_suit_l_id_lui_aussi(
        self, client_anonyme: TestClient, session: SessionSql
    ) -> None:
        """La même clé de rupture dans la même passe : deux documents
        finalisés par le même geste portent le même horodatage."""
        personne, jeton = _lien(session)
        instant = datetime(2026, 9, 3, 9, 0, tzinfo=timezone.utc)
        premier = _document(session, personne.id, "lettre_mission", statut="signe")
        premier.finalise_le = instant
        premier.signe_le = date(2026, 9, 3)
        second = _document(session, personne.id, "lettre_mission", statut="signe")
        second.finalise_le = instant
        second.signe_le = date(2026, 9, 3)
        session.flush()
        plus_petit = min((premier, second), key=lambda document: str(document.id))
        plus_petit.contenu_html = "<p>Relu</p>"
        session.flush()

        par_libelle = {
            ligne["libelle"]: ligne["id"] for ligne in _drive(client_anonyme, jeton)
        }
        assert par_libelle["Lettre de mission · Document 1"] == str(plus_petit.id)

