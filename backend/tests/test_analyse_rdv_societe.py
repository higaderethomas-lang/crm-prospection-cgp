"""L'analyse d'un rendez-vous de PERSONNE MORALE.

Le besoin : un second extracteur, propre à la personne
morale - schéma pour les blocs 03 à 07, prompt dédié, règles d'application
(jamais écraser une saisie, proposer en conflit sinon), et le routage qui
choisit l'extracteur selon `nature`. Plus les bénéficiaires effectifs, qui
ne sont pas du JSONB mais des personnes du CRM reliées par table : eux
passeront par des propositions à trancher, comme les pièces, jamais en
écriture directe.

CE QUE CES TESTS TIENNENT, dans l'ordre où le défaut est né :
- une fiche société ne reçoit JAMAIS un bilan de particulier (c'est ce qui,
  la veille, faisait renommer la société par son propre transcript) ;
- les règles d'application sont bien celles de partout (vide : on écrit,
  occupé : on ne touche à rien et on propose) ;
- les tableaux à lignes fixes se COMPLÈTENT, ils ne s'empilent pas ;
- un bénéficiaire effectif n'entre au CRM que si un humain l'a voulu.

Zéro réseau : les extracteurs sont injectés.
"""

import uuid
from datetime import date

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.analyse_rdv import PropositionTranscript
from app.models.crm import (
    BeneficiaireEffectif, FichePatrimoniale, Opportunite, Personne,
)
from app.services.analyse_rdv.extraction import Extracteurs, ExtracteursSociete
from app.services.horloge import aujourdhui_paris
from tests.factories import make_personne, make_rendez_vous

# Le code APE cité par le stub figure dans le transcript : une valeur dont la
# citation n'y est pas est rejetée
# (`extraction._citation_du_transcript`).
TRANSCRIPT = (
    "Conseiller : parlons de la société. Dirigeant : on a 600 000 € de "
    "trésorerie, dont 400 000 dont on n'a pas besoin. Notre code APE est 6420Z."
)


@pytest.fixture
def mistral_configure(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")


@pytest.fixture
def extracteurs_physiques(monkeypatch):
    """Les extracteurs de la fiche PHYSIQUE : le second chemin ne doit rien
    enlever au premier."""

    def _injecter(**reponses) -> Extracteurs:
        stub = Extracteurs(**{
            cle: (lambda t, r=reponses.get(cle): r or {})
            for cle in ("champs", "patrimoine", "questionnaire",
                        "connaissance", "resume")
        })
        monkeypatch.setattr("app.routers.analyse_rdv._extracteurs", lambda: stub)
        return stub

    _injecter()
    return _injecter


@pytest.fixture
def extracteurs_societe(monkeypatch):
    """Injecte les extracteurs SOCIÉTÉ ; le test fournit ses réponses."""

    def _injecter(
        champs=None, tableaux=None, connaissance=None, resume=None
    ) -> ExtracteursSociete:
        stub = ExtracteursSociete(
            champs=lambda t: champs or {},
            tableaux=lambda t: tableaux or {},
            connaissance=lambda t: connaissance or {},
            resume=lambda t: resume or {},
        )
        monkeypatch.setattr(
            "app.routers.analyse_rdv._extracteurs_societe", lambda: stub
        )
        return stub

    _injecter()
    return _injecter


def _societe_avec_rdv(session: SessionSql, client: TestClient):
    """Une société prospect, entrée au pipe pour avoir un rendez-vous.

    Un rendez-vous pend à une OPPORTUNITÉ, et une société naît sans (même
    règle que le conjoint) : elle entre au pipe comme le ferait le
    conseiller avant de la recevoir.
    """
    dirigeant = make_personne(session, nom="Mercier", prenom="Olivier")
    societe_id = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Belvedere Gestion"},
    ).json()["personne_id"]
    assert client.post(
        f"/api/v1/prospects/{societe_id}/entree-pipe",
        json={"etape": "r1", "date_rdv": str(aujourdhui_paris())},
    ).status_code == 200
    societe = session.get(Personne, uuid.UUID(societe_id))
    session.refresh(societe)
    rdv = make_rendez_vous(
        session, _opportunite_de(session, societe), type="bilan_patrimonial"
    )
    session.commit()
    return societe, rdv


def _opportunite_de(session: SessionSql, societe) -> Opportunite:
    return session.execute(
        sa.select(Opportunite).where(Opportunite.personne_id == societe.id)
    ).scalars().first()


def _analyser(client: TestClient, societe, rdv):
    return client.post(
        f"/api/v1/personnes/{societe.id}/rendez-vous/{rdv.id}/analyse-transcript",
        json={"transcript": TRANSCRIPT},
    )


def _beneficiaires_de(session: SessionSql, societe) -> list[Personne]:
    """Les bénéficiaires effectifs CRÉÉS par l'analyse : ceux de la société,
    dirigeant exclu (il naît bénéficiaire à la création).

    Cherchés par la LIAISON et jamais par le nom : une base de
    développement porte déjà des personnages fictifs, et un `Personne.nom ==
    "Fontaine"` y trouve des homonymes qui n'ont rien à voir avec ce test.
    """
    return [
        p
        for p in session.execute(
            sa.select(Personne)
            .join(
                BeneficiaireEffectif,
                BeneficiaireEffectif.personne_id == Personne.id,
            )
            .where(BeneficiaireEffectif.societe_id == societe.id)
        ).scalars().all()
        if p.id != societe.dirigeant_id
    ]


def _donnees(session: SessionSql, personne_id) -> dict:
    session.expire_all()
    fiche = session.execute(
        sa.select(FichePatrimoniale).where(
            FichePatrimoniale.personne_id == personne_id
        )
    ).scalar_one_or_none()
    return dict(fiche.donnees) if fiche else {}


class TestRoutageParNature:
    def test_une_MORALE_recoit_les_champs_de_SA_fiche(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Le routage se décide sur `nature`, AVANT le réseau."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(champs={
            "codeApe": {"valeur": "6420Z", "certitude": "affirme", "citation": "6420Z"},
            "excedentAReorienter": {"valeur": 400000, "certitude": "affirme"},
            "regimeFiscal": {"valeur": "PM patrimoniale soumise à l'IS"},
        })

        r = _analyser(client, societe, rdv)

        assert r.status_code == 200, r.text
        donnees = _donnees(session, societe.id)
        assert donnees["codeApe"] == "6420Z"
        assert donnees["excedentAReorienter"] == "400000"
        assert donnees["regimeFiscal"] == "PM patrimoniale soumise à l'IS"

    def test_aucun_etat_civil_n_entre_dans_une_societe(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """LE DÉFAUT D'ORIGINE. L'extracteur des physiques
        écrivait `personne1.nom` dans la fiche société, et le miroir
        d'identité renommait ensuite la société avec le nom de qui parlait.
        Le prompt société n'a pas ces champs, et son registre les rejette :
        même un modèle qui les rendrait n'écrirait rien."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(champs={
            "personne1": {"nom": {"valeur": "Fontaine"}, "prenom": {"valeur": "Hugo"}},
            "situationMatrimoniale": {"valeur": "Marié(e)"},
            "liquidites": {"valeur": 50000},
            "codeApe": {"valeur": "6420Z"},
        })

        assert _analyser(client, societe, rdv).status_code == 200
        donnees = _donnees(session, societe.id)
        assert "personne1" not in donnees
        assert "situationMatrimoniale" not in donnees
        assert "liquidites" not in donnees
        # Ce qui est du ressort de la société, lui, est bien écrit.
        assert donnees["codeApe"] == "6420Z"
        session.refresh(societe)
        assert societe.nom == "Belvedere Gestion"

    def test_une_PHYSIQUE_garde_son_pipeline(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_physiques,
    ) -> None:
        """Le second chemin n'enlève rien au premier."""
        from tests.factories import make_prospect_avec_opportunite

        personne, opportunite = make_prospect_avec_opportunite(
            session, nom="Garnier", prenom="Julien"
        )
        rdv = make_rendez_vous(session, opportunite, type="bilan_patrimonial")
        session.commit()
        extracteurs_physiques(
            champs={"liquidites": {"valeur": 50000, "certitude": "affirme"}}
        )

        r = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )

        assert r.status_code == 200, r.text
        assert _donnees(session, personne.id)["liquidites"] == "50000"


class TestReglesDApplication:
    def test_un_champ_DEJA_saisi_ne_bouge_pas_et_fait_un_conflit(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """La règle de partout : ce que le conseiller a saisi prime."""
        societe, rdv = _societe_avec_rdv(session, client)
        version = client.get(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale"
        ).json()
        assert client.put(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale",
            json={
                "donnees": {"codeApe": "1234Z"},
                "updated_at": version["updated_at"],
                "bilan_personne_id": version["bilan_personne_id"],
            },
        ).status_code == 200
        extracteurs_societe(champs={
            "codeApe": {"valeur": "6420Z", "certitude": "affirme", "citation": "6420Z"},
        })

        r = _analyser(client, societe, rdv)

        assert _donnees(session, societe.id)["codeApe"] == "1234Z"
        conflits = r.json()["conflits"]
        assert [c["champ"] for c in conflits] == ["codeApe"]
        assert conflits[0]["valeur_actuelle"] == "1234Z"
        assert conflits[0]["valeur_proposee"] == "6420Z"

    def test_une_valeur_hors_vocabulaire_est_REJETEE(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Les listes fermées viennent du front au mot près : une valeur
        inventée corromprait un Select sans option correspondante."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(champs={
            "regimeFiscal": {"valeur": "Régime inventé"},
            "horizonExcedent": {"valeur": "1 à 3 ans"},
        })

        assert _analyser(client, societe, rdv).status_code == 200
        donnees = _donnees(session, societe.id)
        assert "regimeFiscal" not in donnees
        assert donnees["horizonExcedent"] == "1 à 3 ans"

    def test_les_objectifs_du_contrat_s_AJOUTENT(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Un objectif acté au rendez-vous précédent ne disparaît pas parce
        que le dirigeant n'en reparle pas."""
        societe, rdv = _societe_avec_rdv(session, client)
        version = client.get(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale"
        ).json()
        client.put(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale",
            json={
                "donnees": {
                    "objectifsContrat": ["Améliorer le résultat de l'entreprise"]
                },
                "updated_at": version["updated_at"],
                "bilan_personne_id": version["bilan_personne_id"],
            },
        )
        extracteurs_societe(champs={
            "objectifsContrat": {"valeur": ["Diversifier hors immobilier"]},
        })

        assert _analyser(client, societe, rdv).status_code == 200
        assert _donnees(session, societe.id)["objectifsContrat"] == [
            "Améliorer le résultat de l'entreprise",
            "Diversifier hors immobilier",
        ]


class TestTableauxALignesFixes:
    def test_la_ligne_du_referentiel_se_COMPLETE(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """L'analyse COMPLÈTE la ligne du même support avant d'en ajouter
        une : une seconde ligne « Compte à terme / DAT » pour la même banque
        ferait deux fois le même support, et le total compterait deux fois.
        (Les supports se posent un par un à
        l'écran et la liste s'allonge au geste du conseiller ; l'analyse,
        elle, garde cette règle : elle ne crée une ligne que si aucune ne
        porte ce support.)"""
        societe, rdv = _societe_avec_rdv(session, client)
        version = client.get(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale"
        ).json()
        client.put(
            f"/api/v1/personnes/{societe.id}/fiche-patrimoniale",
            json={
                "donnees": {"tresorerie": [
                    {"support": "Compte à terme / DAT", "etablissement": "Banque Exemple",
                     "montant": "", "rendement": "", "echeance": ""},
                ]},
                "updated_at": version["updated_at"],
                "bilan_personne_id": version["bilan_personne_id"],
            },
        )
        extracteurs_societe(tableaux={"tresorerie": [
            {"support": "Compte à terme / DAT", "etablissement": "Autre banque",
             "montant": 250000, "rendement": "3,2 %"},
        ]})

        assert _analyser(client, societe, rdv).status_code == 200
        lignes = _donnees(session, societe.id)["tresorerie"]
        assert len(lignes) == 1
        # Le montant et le rendement entrent, l'établissement DÉJÀ SAISI ne
        # bouge pas : rien n'écrase jamais une saisie.
        assert lignes[0]["montant"] == "250000"
        assert lignes[0]["rendement"] == "3,2 %"
        assert lignes[0]["etablissement"] == "Banque Exemple"

    def test_un_concours_hors_liste_retombe_sur_Autre(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """« Autre » est la case du référentiel prévue pour ça : jeter la
        ligne perdrait un capital restant dû qui a été dit."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(tableaux={"dettes": [
            {"concours": "Prêt exotique", "crd": 120000, "mensualite": 2500},
        ]})

        assert _analyser(client, societe, rdv).status_code == 200
        dettes = _donnees(session, societe.id)["dettes"]
        assert dettes[0]["concours"] == "Autre"
        assert dettes[0]["crd"] == "120000"


class TestConnaissanceClient:
    def test_une_societe_recoit_SON_portrait_qualitatif(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """L'onglet Rendez-vous d'une morale porte la même carte que celui
        d'une physique : sans cette écriture, elle
        serait montée pour ne jamais rien recevoir.

        Le cadrage du prompt, lui, est celui d'une ENTREPRISE (ce qui borne
        la trésorerie plaçable), mais les sept rubriques sont les mêmes :
        c'est l'écran qui les lit, et il ne sait afficher que celles-là."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(connaissance={
            "contraintes": ["besoin en fonds de roulement saisonnier"],
            "projets": ["acquisition d'un concurrent envisagée en 2027"],
        })

        r = _analyser(client, societe, rdv)

        assert r.status_code == 200, r.text
        portrait = _donnees(session, societe.id)["connaissanceClient"]
        assert "Contraintes et points de vigilance" in portrait
        assert "besoin en fonds de roulement saisonnier" in portrait
        assert "acquisition d'un concurrent envisagée en 2027" in portrait
        assert r.json()["connaissance_client"] == portrait

    def test_le_portrait_s_AJOUTE_sans_effacer_le_precedent(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Fusion additive, comme côté physique : ce qui a été noté à un
        rendez-vous précédent ne disparaît pas parce qu'on n'en reparle
        pas."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(connaissance={"contraintes": ["dette à rembourser en 2028"]})
        _analyser(client, societe, rdv)
        rdv2 = make_rendez_vous(
            session, _opportunite_de(session, societe), type="strategie"
        )
        session.commit()
        extracteurs_societe(connaissance={"contraintes": ["caution personnelle donnée"]})

        _analyser(client, societe, rdv2)

        portrait = _donnees(session, societe.id)["connaissanceClient"]
        assert "dette à rembourser en 2028" in portrait
        assert "caution personnelle donnée" in portrait


class TestBeneficiairesEffectifs:
    def _proposition(self, session: SessionSql, societe) -> PropositionTranscript:
        return session.execute(
            sa.select(PropositionTranscript).where(
                PropositionTranscript.personne_id == societe.id,
                PropositionTranscript.champ == "beneficiairesEffectifs",
            )
        ).scalars().one()

    def test_un_beneficiaire_entendu_est_PROPOSE_jamais_cree(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Créer une personne physique sans que personne l'ait voulu ferait
        entrer au CRM un homonyme ou un prénom mal transcrit - et cette
        personne-là porterait ensuite une conformité et une pièce d'identité
        à réclamer."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(tableaux={"beneficiaires": [
            {"nom": "Fontaine", "prenom": "Hugo", "partDetenue": 60,
             "dateNaissance": "12/03/1975", "lieuNaissance": "Paris"},
        ]})

        r = _analyser(client, societe, rdv)

        assert r.status_code == 200, r.text
        proposition = self._proposition(session, societe)
        assert proposition.statut == "a_confirmer"
        assert proposition.valeur == "Hugo FONTAINE · 60 % · 12/03/1975"
        assert proposition.valeur_json["nom"] == "Fontaine"
        # RIEN n'a été créé : ni fiche, ni liaison au-delà du dirigeant.
        liaisons = session.execute(
            sa.select(BeneficiaireEffectif).where(
                BeneficiaireEffectif.societe_id == societe.id
            )
        ).scalars().all()
        assert len(liaisons) == 1  # le dirigeant, posé à la création

    def test_une_part_SEULE_ne_propose_personne(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """« 60 % pour mon associé » ne nomme personne."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(tableaux={"beneficiaires": [{"partDetenue": 60}]})

        assert _analyser(client, societe, rdv).status_code == 200
        assert session.execute(
            sa.select(sa.func.count()).select_from(PropositionTranscript).where(
                PropositionTranscript.personne_id == societe.id
            )
        ).scalar_one() == 0

    def test_CONFIRMER_cree_la_personne_et_sa_liaison(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """C'est le geste du conseiller qui fait naître, dans une seule
        transaction, la fiche et le lien."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(tableaux={"beneficiaires": [
            {"nom": "Fontaine", "prenom": "Hugo", "partDetenue": 60,
             "dateNaissance": "12/03/1975", "lieuNaissance": "Paris"},
        ]})
        _analyser(client, societe, rdv)
        proposition = self._proposition(session, societe)

        r = client.post(
            f"/api/v1/propositions-transcript/{proposition.id}",
            json={"action": "confirmer"},
        )

        assert r.status_code == 200, r.text
        session.expire_all()
        cree = _beneficiaires_de(session, societe)[0]
        assert cree.prenom == "Hugo"
        assert cree.nature == "physique"
        assert cree.statut == "prospect"
        assert cree.date_naissance == date(1975, 3, 12)
        # Cabinet et conseiller sont ceux de la société : une fiche hors
        # périmètre de son auteur serait invisible de lui.
        assert cree.cabinet_id == societe.cabinet_id
        liaison = session.execute(
            sa.select(BeneficiaireEffectif).where(
                BeneficiaireEffectif.societe_id == societe.id,
                BeneficiaireEffectif.personne_id == cree.id,
            )
        ).scalars().one()
        assert liaison.part_detenue == 60
        # Le lieu de naissance passe par le chemin d'écriture unique du
        # bilan, sur la ligne propre du bénéficiaire.
        assert _donnees(session, cree.id)["personne1"]["lieuNaissance"] == "Paris"

    def test_ECARTER_ne_cree_rien_et_n_efface_rien(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Rien n'avait été écrit : il n'y a rien à retirer. Passer par le
        chemin commun aurait cherché à nettoyer une clé du JSONB que
        personne n'écrit."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(
            champs={"codeApe": {"valeur": "6420Z"}},
            tableaux={"beneficiaires": [{"nom": "Fontaine", "prenom": "Hugo"}]},
        )
        _analyser(client, societe, rdv)
        proposition = self._proposition(session, societe)

        r = client.post(
            f"/api/v1/propositions-transcript/{proposition.id}",
            json={"action": "ecarter"},
        )

        assert r.status_code == 200, r.text
        session.expire_all()
        assert _beneficiaires_de(session, societe) == []
        donnees = _donnees(session, societe.id)
        assert donnees["codeApe"] == "6420Z"
        assert "beneficiairesEffectifs" not in donnees

    def test_ecarte_ne_revient_pas_au_redepot(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Un transcript redéposé ne
        représente pas un bénéficiaire que le conseiller a écarté."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(
            tableaux={"beneficiaires": [{"nom": "Fontaine", "prenom": "Hugo"}]},
        )
        _analyser(client, societe, rdv)
        proposition = self._proposition(session, societe)
        client.post(
            f"/api/v1/propositions-transcript/{proposition.id}",
            json={"action": "ecarter"},
        )
        assert _analyser(client, societe, rdv).json()["a_confirmer"] == []

    def test_confirme_DEUX_FOIS_ne_fait_pas_deux_fiches(
        self, session: SessionSql, client: TestClient,
        mistral_configure, extracteurs_societe,
    ) -> None:
        """Deux rendez-vous qui citent le même associé, ou un transcript
        redéposé : la comparaison est normalisée, comme partout ici."""
        societe, rdv = _societe_avec_rdv(session, client)
        extracteurs_societe(tableaux={"beneficiaires": [
            {"nom": "Fontaine", "prenom": "Hugo"},
        ]})
        _analyser(client, societe, rdv)
        premiere = self._proposition(session, societe)
        client.post(
            f"/api/v1/propositions-transcript/{premiere.id}",
            json={"action": "confirmer"},
        )
        # Un second rendez-vous, le même associé cité autrement.
        rdv2 = make_rendez_vous(
            session, _opportunite_de(session, societe), type="strategie"
        )
        session.commit()
        extracteurs_societe(tableaux={"beneficiaires": [
            {"nom": "FONTAINE", "prenom": "hugo", "partDetenue": 60},
        ]})
        _analyser(client, societe, rdv2)
        session.expire_all()
        seconde = session.execute(
            sa.select(PropositionTranscript).where(
                PropositionTranscript.personne_id == societe.id,
                PropositionTranscript.champ == "beneficiairesEffectifs",
                PropositionTranscript.statut == "a_confirmer",
            )
        ).scalars().one()

        client.post(
            f"/api/v1/propositions-transcript/{seconde.id}",
            json={"action": "confirmer"},
        )

        session.expire_all()
        assert len(_beneficiaires_de(session, societe)) == 1
