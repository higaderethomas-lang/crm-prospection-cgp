"""Le rapport de vigilance LCB-FT du client, composé : il imprime le dernier contrôle FIGÉ (jamais recalculé), le
criblage daté du registre des gels, le statut PPE déclaratif - et ce qui
manque se dit en toutes lettres au lieu de s'inventer."""

from dataclasses import asdict
from datetime import date, datetime, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import (
    CriblageCorrespondance, GelAvoirsImport, GelAvoirsRegistre,
)
from app.models.crm import Personne, QuestionnaireEnvoi
from app.models.organisation import Cabinet, Utilisateur
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services import lcbft
from app.services.horloge import aujourdhui_paris
from app.services.rapports import donnees_lcb_ft, rapport_lcb_ft
from tests.factories import (
    completer_fiche_cabinet, make_fiche_patrimoniale, make_personne,
    reponses_lcbft_propres,
)

AU = date(2026, 9, 8)
QUAND = datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc)


def _sans_registre(session: SessionSql) -> None:
    """L'état « miroir jamais chargé » : la base de dev, seedée ou criblée
    par le cron, peut porter des imports - on les efface dans la
    transaction du test (annulée à la fin, comme tout le reste)."""
    session.execute(sa.delete(GelAvoirsImport))
    session.flush()


def _registre_frais(session: SessionSql) -> None:
    """Un miroir chargé aujourd'hui : le criblage peut affirmer."""
    _sans_registre(session)
    session.add(
        GelAvoirsImport(
            publication_le=aujourdhui_paris(),
            importe_le=aujourdhui_paris(),
            nb_registres=0,
        )
    )
    session.flush()


def _controle_fige(
    session: SessionSql,
    personne: Personne,
    reponses: dict | None = None,
    niveau_retenu: str | None = None,
    retenu_motif: str | None = None,
    quand: datetime | None = None,
) -> QuestionnaireEnvoi:
    """Un contrôle CLIENT figé, la ligne telle que `lcbft_controle` l'écrit :
    réponses recopiées, score du vrai scoreur, engagement du conseiller."""
    reponses = reponses or reponses_lcbft_propres()
    quand = quand or QUAND
    envoi = QuestionnaireEnvoi(
        personne_id=personne.id,
        famille="client",
        modele="lcbft_client",
        demande_le=quand,
        demande_par=ID_UTILISATEUR_DEV,
        valide_le=quand,
        valide_par=ID_UTILISATEUR_DEV,
        engagement_le=quand,
        reponses=reponses,
        score=asdict(lcbft.scorer(reponses)),
        niveau_retenu=niveau_retenu,
        retenu_motif=retenu_motif,
    )
    session.add(envoi)
    session.flush()
    return envoi


def _rendre(session: SessionSql, utilisateur: Utilisateur, personne: Personne) -> str:
    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    return rapport_lcb_ft.construire_html(
        donnees_lcb_ft.rassembler_client(session, utilisateur, personne, au=AU)
    )


class TestSansDossier:
    """Ce qui manque se DIT : pas de contrôle, pas de pièce, pas de
    registre - le document constate, il n'invente pas."""

    def test_le_vide_se_dit_en_toutes_lettres(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _sans_registre(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        html = _rendre(session, utilisateur_dev, personne)
        assert "Henri BERTIN" in html
        assert "Aucun contrôle LCB-FT client n'a été arrêté à ce jour" in html
        # Le contrôle client est dû à l'entrée en relation, pour tout le
        # monde : le document le dit, sans invoquer un cas du mémo.
        assert "qu'il est dû dès l'entrée en relation" in html
        assert "n'a jamais été chargé" in html
        assert "ne vaut jamais absence de correspondance" in html
        # L'accord suit le nom : nationalité, résidence.
        assert "Non renseignée à ce jour" in html
        assert "déclaration non renseignée à ce jour" in html.lower()  # PPE
        assert "aucune conclusion n'est tirée" in html
        assert "None" not in html

    def test_un_controle_du_et_absent_se_denonce(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Une PPE déclarée à la fiche rend le contrôle DÛ : son absence ne
        se lit plus comme « rien à faire »."""
        _sans_registre(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        make_fiche_patrimoniale(session, personne, {
            "personne1": {"ppe": True, "nationalite": "Française",
                          "residenceFiscale": "france"},
        })
        html = _rendre(session, utilisateur_dev, personne)
        assert "alors qu'il est dû dès l'entrée en relation" in html
        assert "pas de RLAB, pas d'exécution" in html
        # La déclaration PPE de la fiche remonte, déclarative.
        assert "Le client lui-même" in html
        assert "déclaré par le client" in html


class TestAvecControle:
    def test_le_controle_fige_s_imprime_reponses_et_niveau(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _registre_frais(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        make_fiche_patrimoniale(session, personne, {
            "personne1": {"pieceIdentite": "Carte nationale d'identité",
                          "numPiece": "X123", "nationalite": "Française",
                          "residenceFiscale": "france"},
        })
        _controle_fige(session, personne)
        html = _rendre(session, utilisateur_dev, personne)
        # Les réponses dans les mots du formulaire, jamais les clés.
        assert "Pièce d'identité en cours de validité vérifiée" in html
        assert "Revenus d'activité" in html
        assert "Justifiée, pièce au dossier" in html
        assert "coherence_patrimoine" not in html
        # Le niveau qui fait foi, libellé.
        assert "Vigilance normale" in html
        assert "<strong>vigilance normale</strong>" in html
        # La date du contrôle et l'engagement du conseiller.
        assert "Contrôle arrêté le 1er septembre 2026" in html
        assert "qui s'y engage" in html
        # La pièce retenue et le criblage daté.
        assert "Carte nationale d'identité n° X123" in html
        assert "aucune correspondance" in html
        assert "miroir chargé le" in html

    def test_les_couperets_et_la_vigilance_renforcee(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _registre_frais(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        reponses = {**reponses_lcbft_propres(), "ppe": "client",
                    "entree_en_relation": "distance"}
        _controle_fige(session, personne)
        # Le plus récent des contrôles fait foi : on en fige un second, plus
        # sévère. (« dernier » en minuscules : la garde du roster lit les mots
        # français en capitales comme des noms.)
        _controle_fige(
            session, personne, reponses=reponses,
            quand=datetime(2026, 9, 5, 10, 0, tzinfo=timezone.utc),
        )
        html = _rendre(session, utilisateur_dev, personne)
        assert "Personne politiquement exposée, dès le 1er euro" in html
        assert "Vigilance renforcée" in html
        assert "vigilance complémentaire ou renforcée</strong>" in html
        assert "L. 561-10" in html
        # Le point d'attention du barème et la visio de la renforcée.
        assert "Entrée en relation à distance" in html
        assert "visioconférence obligatoire" in html

    def test_le_niveau_retenu_prime_et_son_motif_s_imprime(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le niveau se LIT dans la ligne (`niveau_effectif`), jamais
        recalculé : un niveau durci à la main s'imprime avec son motif."""
        _registre_frais(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        _controle_fige(
            session, personne,
            niveau_retenu="renforcee",
            retenu_motif="Doute sur la cohérence du train de vie.",
        )
        html = _rendre(session, utilisateur_dev, personne)
        assert "Niveau retenu par le conseiller" in html
        assert "Doute sur la cohérence du train de vie." in html
        # La conclusion suit le niveau RETENU, pas le calcul.
        assert "vigilance complémentaire ou renforcée</strong>" in html

    def test_une_correspondance_retenue_se_dit_gel(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        _registre_frais(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        session.add(GelAvoirsRegistre(
            id_registre=999_901, nature="Personne physique",
            nom="BERTIN Henri", detail={},
        ))
        session.flush()
        # Une correspondance STATUÉE porte qui l'a tranchée et pourquoi
        # (contrainte `statue_a_son_motif`), comme l'écran l'écrit.
        session.add(CriblageCorrespondance(
            personne_id=personne.id, id_registre=999_901,
            nom_registre="BERTIN Henri", source="nom",
            publication_le=aujourdhui_paris(), statut="retenue",
            statue_par=ID_UTILISATEUR_DEV,
            statue_le=QUAND,
            motif="Correspondance confirmée par le conseiller.",
        ))
        session.flush()
        html = _rendre(session, utilisateur_dev, personne)
        assert "<strong>correspondance retenue</strong>" in html
        assert "obligations de gel des avoirs s'appliquent immédiatement" in html


class TestConseillerSignataire:
    def test_le_conseiller_signe_seul(
        self, session: SessionSql, utilisateur_dev: Utilisateur
    ) -> None:
        """Le contrôle LCB-FT est un contrôle INTERNE dont le conseiller
        répond : une seule case de signature, la sienne."""
        _sans_registre(session)
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        html = _rendre(session, utilisateur_dev, personne)
        derniere = html.split("<article")[-1]
        assert derniere.count("signature-ligne") == 1
        assert "Le conseiller" in derniere
        assert "Fait à Paris, le" in derniere


def test_aucune_feuille_ne_passe_sous_son_pied(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Même garde que le DER, sur le cas le plus long : contrôle figé
    complet, couperets et points d'attention."""
    from tests.test_rapport_bilan_kyc import _debordements

    _registre_frais(session)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    make_fiche_patrimoniale(session, personne, {
        "personne1": {"pieceIdentite": "Carte nationale d'identité",
                      "numPiece": "X123", "nationalite": "Française",
                      "residenceFiscale": "france"},
    })
    reponses = {**reponses_lcbft_propres(), "ppe": "client",
                "entree_en_relation": "distance",
                "secteur_activite_sensible": True}
    _controle_fige(session, personne, reponses=reponses)
    html = _rendre(session, utilisateur_dev, personne)
    assert _debordements(html) == []


class TestApi:
    def test_generer_compose_sans_gabarit(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        _sans_registre(session)
        completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/documents-reglementaires",
            json={"type": "rapport_lcb_ft"},
        )
        assert reponse.status_code == 201, reponse.text
        contenu = reponse.json()["contenu_html"]
        assert "Rapport de vigilance<br /><em>LCB-FT</em>" in contenu
        assert "Henri BERTIN" in contenu

    def test_un_brouillon_se_recompose(
        self, session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
    ) -> None:
        from app.models.reglementaire import DocumentGenere

        _sans_registre(session)
        completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
        personne = make_personne(session, prenom="Henri", nom="Bertin")
        document = DocumentGenere(
            personne_id=personne.id, type="rapport_lcb_ft",
            contenu_html="", statut="brouillon",
        )
        session.add(document)
        session.flush()
        reponse = client.post(
            f"/api/v1/documents-reglementaires/{document.id}/recomposer"
        )
        assert reponse.status_code == 200, reponse.text
        assert "Henri BERTIN" in reponse.json()["contenu_html"]
