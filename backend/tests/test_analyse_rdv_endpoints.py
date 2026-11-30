"""Endpoints de l'analyse IA des rendez-vous.

Les appels Mistral sont TOUJOURS remplacés (extracteurs injectés par
`_extracteurs`, transcription monkeypatchée) : zéro réseau.
"""

import io

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.config import reglages
from app.models.analyse_rdv import AnalyseRdv, PropositionTranscript
from app.models.crm import FichePatrimoniale
from app.services import mistral_ocr
from app.services.analyse_rdv.extraction import Extracteurs
from tests.factories import (
    make_cabinet,
    make_personne,
    make_prospect_avec_opportunite,
    make_rendez_vous,
)

# Le transcript porte TOUTES les citations que les stubs renvoient, et ce
# n'est pas de la décoration : une valeur dont la
# citation ne se retrouve pas dans le transcript est REJETÉE (fermeture de
# la porte à l'invention, `extraction._citation_du_transcript`). Une fixture
# qui citerait un passage absent décrirait une entrée que la production
# refuse.
TRANSCRIPT = (
    "Conseiller : bonjour. Client : je suis architecte, je gagne 4 200 net. "
    "on habite à Annecy, j'habite à Annecy, on habite a Annecy. "
    "je paie 6 000 d'impôt, environ 200 000, dans les 200 000, à peu près. "
    "je veux préparer ma retraite, je vois ça sur le long terme."
)
# Un MP3 minimal : tag ID3 puis du bruit (les magic bytes suffisent).
AUDIO_MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 64


@pytest.fixture
def mistral_configure(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", "cle-de-test")


@pytest.fixture
def sans_cle(monkeypatch):
    monkeypatch.setattr(reglages, "mistral_api_key", None)


def _rien(morceau):
    return {}


def _extracteurs_stub(
    champs=None, patrimoine=None, questionnaire=None, connaissance=None, resume=None
) -> Extracteurs:
    return Extracteurs(
        champs=lambda t: champs or {},
        patrimoine=lambda t: patrimoine or {},
        questionnaire=lambda t: questionnaire or {},
        connaissance=lambda t: connaissance or {},
        resume=lambda t: resume or {},
    )


@pytest.fixture
def extracteurs_stub(monkeypatch):
    """Injecte des extracteurs stubs ; le test peut les remplacer."""

    def _injecter(**kwargs):
        stub = _extracteurs_stub(**kwargs)
        monkeypatch.setattr(
            "app.routers.analyse_rdv._extracteurs", lambda: stub
        )
        return stub

    _injecter()
    return _injecter


def _rdv(session: SessionSql, **kwargs):
    personne, opportunite = make_prospect_avec_opportunite(
        session, nom="Garnier", prenom="Julien", **kwargs
    )
    return personne, make_rendez_vous(session, opportunite, type="bilan_patrimonial")


class TestGardes:
    def test_sans_cle_mistral_409_transcript(
        self, client: TestClient, session: SessionSql, sans_cle
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "mistral_non_configure"

    def test_sans_cle_mistral_409_audio(
        self, client: TestClient, session: SessionSql, sans_cle
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", AUDIO_MP3, "audio/mpeg")},
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "mistral_non_configure"

    def test_transcript_vide_422(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": "   "},
        )
        assert reponse.status_code == 422

    def test_rdv_d_une_autre_personne_404(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        _, rdv = _rdv(session)
        autre = make_personne(session, nom="Rousseau", prenom="Claire")
        reponse = client.post(
            f"/api/v1/personnes/{autre.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 404

    def test_personne_hors_perimetre_404(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        autre_cabinet = make_cabinet(session)
        personne, rdv = _rdv(session, cabinet_id=autre_cabinet.id)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 404


class TestAnalyseTranscript:
    def test_chaine_complete_reponse_et_persistance(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        rdv.commentaire = "Note du CGP."
        session.add(
            FichePatrimoniale(
                personne_id=personne.id,
                donnees={
                    "impotRevenu": "4800",
                    "placementsFinanciers": [
                        {"type": "PEA", "etablissement": "Valorneo",
                         "encours": "60000", "dateOuverture": "",
                         "attribution": "Commun"}
                    ],
                },
            )
        )
        session.flush()
        extracteurs_stub(
            champs={
                "personne1.profession": {
                    "valeur": "Architecte",
                    "certitude": "affirme",
                    "citation": "je suis architecte",
                },
                "liquidites": {
                    "valeur": 200000,
                    "certitude": "approximatif",
                    "citation": "dans les 200 000, à peu près",
                },
                "impotRevenu": {
                    "valeur": 6000,
                    "certitude": "affirme",
                    "citation": "je paie 6 000 d'impôt",
                    "periodicite": "annuel",
                },
            },
            patrimoine={
                "placementsFinanciers": [
                    {"type": "PEA", "encours": 60000},  # doublon du PEA en fiche
                    {"type": "Assurance-vie", "etablissement": "Banque Exemple",
                     "encours": 200000},
                ]
            },
            questionnaire={
                # `objectifsPrecisions` et pas `q1Risque` : les champs de
                # l'ancien questionnaire maison ont quitté l'analyse (le vrai
                # questionnaire se remplit en rendez-vous), et
                # `horizonPlacement` aussi (l'horizon vit par ligne d'objectif).
                "objectifsPrecisions": {
                    "valeur": "Départ visé en 2030, transmission aux enfants",
                    "certitude": "affirme",
                    "citation": "je vois ça sur le long terme",
                },
                "objectifs": {
                    "valeur": ["Préparer la retraite"],
                    "certitude": "affirme",
                    "citation": "je veux préparer ma retraite",
                },
            },
            connaissance={"projets": ["Départ en retraite visé en 2030"]},
            resume={"puces": ["Bilan patrimonial complet", "À faire : ouvrir un PER"]},
        )

        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 200
        corps = reponse.json()
        assert "transcript" not in corps

        appliques = {c["champ"]: c for c in corps["champs_appliques"]}
        assert set(appliques) == {
            "personne1.profession", "objectifsPrecisions", "objectifs",
        }
        assert appliques["personne1.profession"]["citation"] == "je suis architecte"
        a_confirmer = {c["champ"]: c for c in corps["a_confirmer"]}
        assert set(a_confirmer) == {"liquidites"}
        assert a_confirmer["liquidites"]["proposition_id"]
        assert [c["champ"] for c in corps["conflits"]] == ["impotRevenu"]
        assert corps["conflits"][0]["valeur_actuelle"] == "4800"
        assert corps["conflits"][0]["valeur_proposee"] == "6000"
        assert corps["patrimoine_ajoute"] == 1
        assert corps["resume"].startswith("- Bilan patrimonial complet")
        assert "Départ en retraite visé en 2030" in corps["connaissance_client"]

        fiche = session.get(FichePatrimoniale, personne.id)
        assert fiche.donnees["personne1"]["profession"] == "Architecte"
        assert fiche.donnees["liquidites"] == "200000"
        assert fiche.donnees["impotRevenu"] == "4800"  # le conflit n'écrit pas
        assert fiche.donnees["objectifsPrecisions"] == (
            "Départ visé en 2030, transmission aux enfants"
        )
        # Un objectif s'écrit EN LIGNE :
        # l'analyse ne sait dire que le libellé, l'horizon et le montant se
        # remplissent au rendez-vous. L'ancien libellé dit par le modèle est
        # ramené à celui de l'onglet Objectifs.
        assert fiche.donnees["objectifs"] == [
            {"libelle": "Préparer sa retraite", "horizon": "", "montant": ""},
        ]
        assert len(fiche.donnees["placementsFinanciers"]) == 2
        assert "Projets et échéances" in fiche.donnees["connaissanceClient"]

        session.refresh(rdv)
        assert rdv.commentaire.startswith("Note du CGP.\n\n")
        assert "Résumé du rendez-vous (IA) :" in rdv.commentaire

        analyse = session.execute(
            sa.select(AnalyseRdv).where(AnalyseRdv.rendez_vous_id == rdv.id)
        ).scalar_one()
        assert analyse.transcript == TRANSCRIPT
        assert analyse.personne_id == personne.id

    def test_panne_mistral_sur_transcript_long_503(
        self, client: TestClient, session: SessionSql, mistral_configure,
        monkeypatch,
    ):
        # Sur un transcript LONG (découpé en morceaux), une panne
        # totale de Mistral rendait un 200 vide, le CGP croyait le RDV
        # creux. Attendu : 503 analyse_indisponible, rejouable, comme sur
        # un transcript court.
        personne, rdv = _rdv(session)

        def _panne(t):
            raise mistral_ocr.ErreurMistral("HTTP 503", statut=503)

        stub = Extracteurs(
            champs=_panne, patrimoine=_panne, questionnaire=_panne,
            connaissance=_panne, resume=_panne,
        )
        monkeypatch.setattr("app.routers.analyse_rdv._extracteurs", lambda: stub)
        transcript_long = "Client : je gagne 4 200 net par mois. " * 800
        assert len(transcript_long) > 24000  # au-delà du seuil de découpage
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": transcript_long},
        )
        assert reponse.status_code == 503
        assert reponse.json()["erreur"]["code"] == "analyse_indisponible"

    def test_fiche_absente_creee(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        extracteurs_stub(
            champs={"ville": {"valeur": "Annecy", "certitude": "affirme",
                              "citation": "on habite à Annecy"}}
        )
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 200
        fiche = session.get(FichePatrimoniale, personne.id)
        assert fiche.donnees["ville"] == "Annecy"


class TestAnalyseAudio:
    def test_audio_transcrit_puis_meme_chaine(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub, monkeypatch,
    ):
        personne, rdv = _rdv(session)
        vus = {}

        def _transcrire(self, audio, mime, nom="audio"):
            vus["mime"], vus["octets"] = mime, len(audio)
            return "Client : j'habite à Annecy."

        monkeypatch.setattr(mistral_ocr.ClientMistral, "transcrire", _transcrire)
        extracteurs_stub(
            champs={"ville": {"valeur": "Annecy", "certitude": "affirme",
                              "citation": "j'habite à Annecy"}}
        )
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", AUDIO_MP3, "audio/mpeg")},
        )
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["transcript"] == "Client : j'habite à Annecy."
        assert vus == {"mime": "audio/mpeg", "octets": len(AUDIO_MP3)}
        fiche = session.get(FichePatrimoniale, personne.id)
        assert fiche.donnees["ville"] == "Annecy"
        # L'audio n'est pas conservé : seul le transcript entre en base.
        analyse = session.execute(
            sa.select(AnalyseRdv).where(AnalyseRdv.rendez_vous_id == rdv.id)
        ).scalar_one()
        assert analyse.transcript == "Client : j'habite à Annecy."

    def test_type_non_audio_415(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("piege.pdf", b"%PDF-1.4 faux audio", "audio/mpeg")},
        )
        assert reponse.status_code == 415
        assert reponse.json()["erreur"]["code"] == "type_fichier_refuse"

    def test_fichier_vide_422(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", b"", "audio/mpeg")},
        )
        assert reponse.status_code == 422
        assert reponse.json()["erreur"]["code"] == "champs_invalides"

    def test_fichier_trop_lourd_413(
        self, client: TestClient, session: SessionSql, mistral_configure, monkeypatch
    ):
        monkeypatch.setattr(
            "app.routers.analyse_rdv.TAILLE_MAX_FICHIER_OCTETS", 32
        )
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", AUDIO_MP3, "audio/mpeg")},
        )
        assert reponse.status_code == 413
        assert reponse.json()["erreur"]["code"] == "fichier_trop_lourd"

    def test_voxtral_400_devient_422_traduit(
        self, client: TestClient, session: SessionSql, mistral_configure, monkeypatch
    ):
        personne, rdv = _rdv(session)

        def _refus(self, audio, mime, nom="audio"):
            raise mistral_ocr.ErreurMistral(
                "HTTP 400 sur /v1/audio/transcriptions", statut=400
            )

        monkeypatch.setattr(mistral_ocr.ClientMistral, "transcrire", _refus)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", AUDIO_MP3, "audio/mpeg")},
        )
        assert reponse.status_code == 422
        corps = reponse.json()["erreur"]
        assert corps["code"] == "audio_illisible"
        assert "inaudible" in corps["message"]

    def test_panne_voxtral_503(
        self, client: TestClient, session: SessionSql, mistral_configure, monkeypatch
    ):
        personne, rdv = _rdv(session)

        def _panne(self, audio, mime, nom="audio"):
            raise mistral_ocr.ErreurMistral("HTTP 503", statut=503)

        monkeypatch.setattr(mistral_ocr.ClientMistral, "transcrire", _panne)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-audio",
            files={"fichier": ("rdv.mp3", AUDIO_MP3, "audio/mpeg")},
        )
        assert reponse.status_code == 503


def _pdf_pages(textes: list[str]) -> bytes:
    """Un PDF valide d'une page par texte (vide : page blanche), suffisant
    pour pdfplumber : le format complet est hors sujet ici."""
    n = len(textes)
    font = 3 + 2 * n
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
            + f"] /Count {n} >>"
        ).encode(),
    ]
    for i, texte in enumerate(textes):
        contenu = f"BT /F1 12 Tf 50 700 Td ({texte}) Tj ET".encode("latin-1")
        objets.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {4 + 2 * i} 0 R "
                f"/Resources << /Font << /F1 {font} 0 R >> >> >>"
            ).encode()
        )
        objets.append(
            b"<< /Length " + str(len(contenu)).encode() + b" >>\nstream\n"
            + contenu + b"\nendstream"
        )
    objets.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for i, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(f"{i} 0 obj\n".encode() + objet + b"\nendobj\n")
    xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n")
    for position in positions:
        sortie.write(f"{position:010d} 00000 n \n".encode())
    sortie.write(
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF".encode()
    )
    return sortie.getvalue()


def _pdf_minimal(texte: str) -> bytes:
    return _pdf_pages([texte])


class TestExtraireTextePdf:
    def test_toutes_les_pages_sous_le_plafond(self):
        from app.services.analyse_rdv.texte_pdf import extraire_texte_pdf

        texte = extraire_texte_pdf(_pdf_pages(["page un", "page deux"]))
        assert "page un" in texte and "page deux" in texte

    def test_extraction_plafonnee_en_pages(self, monkeypatch):
        # Un PDF pathologique de centaines de pages ne doit pas occuper le
        # worker : au-delà du plafond, on s'arrête là (pas d'erreur).
        from app.services.analyse_rdv import texte_pdf

        monkeypatch.setattr(texte_pdf, "_PAGES_MAX", 2)
        texte = texte_pdf.extraire_texte_pdf(
            _pdf_pages(["page un", "page deux", "page trois"])
        )
        assert "page un" in texte and "page deux" in texte
        assert "page trois" not in texte


class TestAnalyseTranscriptPdf:
    def test_pdf_extrait_puis_meme_chaine(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        extracteurs_stub(
            champs={"ville": {"valeur": "Annecy", "certitude": "affirme",
                              "citation": "on habite a Annecy"}}
        )
        pdf = _pdf_minimal("Client : on habite a Annecy.")
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("transcript.pdf", pdf, "application/pdf")},
        )
        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        assert "Annecy" in corps["transcript"]
        fiche = session.get(FichePatrimoniale, personne.id)
        assert fiche.donnees["ville"] == "Annecy"
        analyse = session.execute(
            sa.select(AnalyseRdv).where(AnalyseRdv.rendez_vous_id == rdv.id)
        ).scalar_one()
        assert "Annecy" in analyse.transcript

    def test_pdf_sans_texte_422(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("scan.pdf", _pdf_minimal(""), "application/pdf")},
        )
        assert reponse.status_code == 422
        corps = reponse.json()["erreur"]
        assert corps["code"] == "pdf_sans_texte"
        assert "scanné" in corps["message"]

    def test_fichier_non_pdf_415(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("piege.pdf", AUDIO_MP3, "application/pdf")},
        )
        assert reponse.status_code == 415
        assert reponse.json()["erreur"]["code"] == "type_fichier_refuse"

    def test_pdf_corrompu_422(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("casse.pdf", b"%PDF-1.4 tronque", "application/pdf")},
        )
        assert reponse.status_code == 422
        assert reponse.json()["erreur"]["code"] == "pdf_sans_texte"

    def test_sans_cle_409(
        self, client: TestClient, session: SessionSql, sans_cle
    ):
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("transcript.pdf", _pdf_minimal("bonjour"),
                               "application/pdf")},
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "mistral_non_configure"

    def test_trop_lourd_413(
        self, client: TestClient, session: SessionSql, mistral_configure, monkeypatch
    ):
        monkeypatch.setattr("app.routers.analyse_rdv.TAILLE_MAX_FICHIER_OCTETS", 32)
        personne, rdv = _rdv(session)
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}"
            "/analyse-transcript-pdf",
            files={"fichier": ("transcript.pdf", _pdf_minimal("bonjour"),
                               "application/pdf")},
        )
        assert reponse.status_code == 413
        assert reponse.json()["erreur"]["code"] == "fichier_trop_lourd"


class TestSchemaCascade:
    def test_fk_personne_id_en_cascade(self, session: SessionSql):
        # Alignées sur fiche_patrimoniale : une personne supprimée emporte
        # ses analyses et propositions, jamais une erreur FK orpheline.
        regles = dict(
            session.execute(
                sa.text(
                    "SELECT constraint_name, delete_rule "
                    "FROM information_schema.referential_constraints "
                    "WHERE constraint_name IN ("
                    "'fk_analyse_rdv_personne_id_personne', "
                    "'fk_proposition_transcript_personne_id_personne')"
                )
            ).all()
        )
        assert regles == {
            "fk_analyse_rdv_personne_id_personne": "CASCADE",
            "fk_proposition_transcript_personne_id_personne": "CASCADE",
        }


class TestPropositions:
    def _analyser(self, client, session, extracteurs_stub, personne, rdv):
        extracteurs_stub(
            champs={
                "liquidites": {"valeur": 200000, "certitude": "approximatif",
                               "citation": "environ 200 000"},
                "impotRevenu": {"valeur": 6000, "certitude": "affirme",
                                "citation": "6 000 d'impôt"},
            }
        )
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert reponse.status_code == 200
        return reponse.json()

    def test_liste_seulement_a_confirmer_et_conflits(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        session.add(FichePatrimoniale(personne_id=personne.id,
                                      donnees={"impotRevenu": "4800"}))
        session.flush()
        self._analyser(client, session, extracteurs_stub, personne, rdv)

        reponse = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-transcript"
        )
        assert reponse.status_code == 200
        elements = reponse.json()["elements"]
        assert {e["champ"]: e["statut"] for e in elements} == {
            "liquidites": "a_confirmer",
            "impotRevenu": "conflit",
        }
        assert all(e["date_rdv"] == rdv.date_prevue.isoformat() for e in elements)
        conflit = next(e for e in elements if e["champ"] == "impotRevenu")
        assert conflit["valeur_actuelle"] == "4800"

    def test_confirmer_puis_disparait_de_la_liste(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub, utilisateur_dev,
    ):
        personne, rdv = _rdv(session)
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        proposition_id = corps["a_confirmer"][0]["proposition_id"]

        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "confirmer"},
        )
        assert reponse.status_code == 200
        assert reponse.json()["statut"] == "confirmee"
        proposition = session.get(PropositionTranscript, proposition_id)
        assert proposition.traite_le is not None
        assert proposition.traite_par == utilisateur_dev.id

        restants = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-transcript"
        ).json()["elements"]
        assert "liquidites" not in {e["champ"] for e in restants}

    def test_adopter_un_conflit_ecrit_le_bilan(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        session.add(FichePatrimoniale(personne_id=personne.id,
                                      donnees={"impotRevenu": "4800"}))
        session.flush()
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        proposition_id = corps["conflits"][0]["proposition_id"]

        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "adopter"},
        )
        assert reponse.status_code == 200
        assert reponse.json()["statut"] == "adoptee"
        fiche = session.get(FichePatrimoniale, personne.id)
        session.refresh(fiche)
        assert fiche.donnees["impotRevenu"] == "6000"

    def test_ecarter_une_a_confirmer_retire_la_valeur_intacte(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        # L'analyse a ÉCRIT la valeur a_confirmer au bilan : « Écarter »
        # doit la retirer (retour à vide), sinon le bouton ment au CGP.
        personne, rdv = _rdv(session)
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        fiche = session.get(FichePatrimoniale, personne.id)
        session.refresh(fiche)
        assert fiche.donnees["liquidites"] == "200000"
        proposition_id = corps["a_confirmer"][0]["proposition_id"]

        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "ecarter"},
        )
        assert reponse.status_code == 200
        session.refresh(fiche)
        assert fiche.donnees["liquidites"] == ""

    def test_ecarter_une_a_confirmer_modifiee_ne_touche_rien(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        # Le CGP a corrigé la valeur entre-temps : sa correction prime,
        # écarter ne touche plus au champ.
        personne, rdv = _rdv(session)
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        fiche = session.get(FichePatrimoniale, personne.id)
        session.refresh(fiche)
        donnees = dict(fiche.donnees)
        donnees["liquidites"] = "250000"
        fiche.donnees = donnees
        session.flush()
        proposition_id = corps["a_confirmer"][0]["proposition_id"]

        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "ecarter"},
        )
        assert reponse.status_code == 200
        session.refresh(fiche)
        assert fiche.donnees["liquidites"] == "250000"

    def test_ecarter_ne_touche_pas_le_bilan(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        session.add(FichePatrimoniale(personne_id=personne.id,
                                      donnees={"impotRevenu": "4800"}))
        session.flush()
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        proposition_id = corps["conflits"][0]["proposition_id"]

        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "ecarter"},
        )
        assert reponse.status_code == 200
        fiche = session.get(FichePatrimoniale, personne.id)
        session.refresh(fiche)
        assert fiche.donnees["impotRevenu"] == "4800"

    def test_double_traitement_409(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        proposition_id = corps["a_confirmer"][0]["proposition_id"]
        assert client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "confirmer"},
        ).status_code == 200
        rejoue = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "ecarter"},
        )
        assert rejoue.status_code == 409
        assert rejoue.json()["erreur"]["code"] == "deja_traitee"

    def test_action_inadaptee_au_statut_409(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        personne, rdv = _rdv(session)
        corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
        proposition_id = corps["a_confirmer"][0]["proposition_id"]
        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition_id}",
            json={"action": "adopter"},  # adopter exige un conflit
        )
        assert reponse.status_code == 409
        assert reponse.json()["erreur"]["code"] == "action_invalide"

    def test_rejouer_le_meme_transcript_ne_double_rien(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        # Idempotence du re-dépôt : le CGP redépose le même transcript
        # (double clic, relance après timeout). Ni résumé doublé au compte
        # rendu, ni conflit dupliqué tant que le premier est pendant.
        personne, rdv = _rdv(session)
        session.add(FichePatrimoniale(personne_id=personne.id,
                                      donnees={"impotRevenu": "4800"}))
        session.flush()
        extracteurs_stub(
            champs={
                "impotRevenu": {"valeur": 6000, "certitude": "affirme",
                                "citation": "6 000 d'impôt"},
            },
            resume={"puces": ["Bilan patrimonial complet"]},
        )
        premier = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert premier.status_code == 200
        assert [c["champ"] for c in premier.json()["conflits"]] == ["impotRevenu"]

        second = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": TRANSCRIPT},
        )
        assert second.status_code == 200
        assert second.json()["conflits"] == []

        session.refresh(rdv)
        assert rdv.commentaire.count("Résumé du rendez-vous (IA) :") == 1
        elements = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-transcript"
        ).json()["elements"]
        assert [e["champ"] for e in elements] == ["impotRevenu"]

    def test_lectures_decisives_verrouillees_for_update(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        """Deux actions concurrentes sur la même proposition : une seule
        gagne, l'autre doit voir le statut déjà changé (409 deja_traitee,
        couvert par test_double_traitement_409). Le harnais de test vit
        dans UNE transaction : la rivalité réelle ne s'y joue pas, on
        vérifie donc que les lectures décisives partent verrouillées
        (FOR UPDATE) : la fiche à l'application de l'analyse, la
        proposition et la fiche à l'action."""
        from app.db import moteur

        captures: list[str] = []

        def _capter(conn, cursor, statement, parameters, context, executemany):
            captures.append(statement)

        sa.event.listen(moteur, "before_cursor_execute", _capter)
        try:
            personne, rdv = _rdv(session)
            session.add(FichePatrimoniale(personne_id=personne.id,
                                          donnees={"impotRevenu": "4800"}))
            session.flush()
            corps = self._analyser(client, session, extracteurs_stub, personne, rdv)
            assert any(
                "fiche_patrimoniale" in s and "FOR UPDATE" in s for s in captures
            ), "l'application de l'analyse doit lire la fiche verrouillée"

            captures.clear()
            proposition_id = corps["conflits"][0]["proposition_id"]
            reponse = client.post(
                f"/api/v1/propositions-transcript/{proposition_id}",
                json={"action": "adopter"},
            )
            assert reponse.status_code == 200
            assert any(
                "proposition_transcript" in s and "FOR UPDATE" in s
                for s in captures
            ), "l'action doit lire la proposition verrouillée"
            assert any(
                "fiche_patrimoniale" in s and "FOR UPDATE" in s for s in captures
            ), "adopter doit lire la fiche verrouillée"
        finally:
            sa.event.remove(moteur, "before_cursor_execute", _capter)

    def test_proposition_hors_perimetre_404(
        self, client: TestClient, session: SessionSql, mistral_configure
    ):
        autre_cabinet = make_cabinet(session)
        personne, rdv = _rdv(session, cabinet_id=autre_cabinet.id)
        analyse = AnalyseRdv(
            rendez_vous_id=rdv.id, personne_id=personne.id, transcript="t"
        )
        session.add(analyse)
        session.flush()
        proposition = PropositionTranscript(
            analyse_id=analyse.id,
            personne_id=personne.id,
            champ="ville",
            valeur="Annecy",
            statut="a_confirmer",
        )
        session.add(proposition)
        session.flush()
        reponse = client.post(
            f"/api/v1/propositions-transcript/{proposition.id}",
            json={"action": "confirmer"},
        )
        assert reponse.status_code == 404


def test_adopter_une_proposition_d_avant_sur_nbparts_ecrit_nbpartssaisi(
    client: TestClient, session: SessionSql
):
    """`nbParts` est réécrit à chaque enregistrement ;
    une proposition de rendez-vous posée avant sur `nbParts` s'écrit sur la
    clé saisie, sinon l'adopter n'avait aucun effet."""
    personne, rdv = _rdv(session)
    analyse = AnalyseRdv(rendez_vous_id=rdv.id, personne_id=personne.id, transcript="t")
    session.add(analyse)
    session.flush()
    proposition = PropositionTranscript(
        analyse_id=analyse.id, personne_id=personne.id, champ="nbParts",
        valeur="2.5", statut="conflit",
    )
    session.add(proposition)
    session.flush()
    reponse = client.post(
        f"/api/v1/propositions-transcript/{proposition.id}", json={"action": "adopter"}
    )
    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    donnees = session.get(FichePatrimoniale, personne.id).donnees
    assert donnees["nbPartsSaisi"] == "2.5"


def test_confirmer_une_proposition_d_avant_sur_nbparts_ecrit_nbpartssaisi(
    client: TestClient, session: SessionSql
):
    personne, rdv = _rdv(session)
    analyse = AnalyseRdv(rendez_vous_id=rdv.id, personne_id=personne.id, transcript="t")
    session.add(analyse)
    session.flush()
    proposition = PropositionTranscript(
        analyse_id=analyse.id, personne_id=personne.id, champ="nbParts",
        valeur="2.5", statut="a_confirmer",
    )
    session.add(proposition)
    session.flush()
    listees = client.get(f"/api/v1/personnes/{personne.id}/propositions-transcript").json()
    assert [e["champ"] for e in listees["elements"]] == ["nbPartsSaisi"]
    reponse = client.post(
        f"/api/v1/propositions-transcript/{proposition.id}", json={"action": "confirmer"}
    )
    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.get(FichePatrimoniale, personne.id).donnees["nbPartsSaisi"] == "2.5"


def test_confirmer_une_proposition_d_avant_n_ecrase_pas_une_saisie(
    client: TestClient, session: SessionSql
):
    """Une pastille `a_confirmer` d'avant sur `nbParts` ne remplace pas des
    parts que le CGP a saisies depuis : confirmer n'écrit que sur une case
    vide."""
    personne, rdv = _rdv(session)
    session.add(FichePatrimoniale(personne_id=personne.id, donnees={"nbPartsSaisi": "3"}))
    analyse = AnalyseRdv(rendez_vous_id=rdv.id, personne_id=personne.id, transcript="t")
    session.add(analyse)
    session.flush()
    proposition = PropositionTranscript(
        analyse_id=analyse.id, personne_id=personne.id, champ="nbParts",
        valeur="2.5", statut="a_confirmer",
    )
    session.add(proposition)
    session.flush()
    reponse = client.post(
        f"/api/v1/propositions-transcript/{proposition.id}", json={"action": "confirmer"}
    )
    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.get(FichePatrimoniale, personne.id).donnees["nbPartsSaisi"] == "3"


def test_le_prompt_demande_les_parts_saisies() -> None:
    from app.services.analyse_rdv.prompts import PROMPT_CHAMPS

    assert "nbPartsSaisi : nombre de parts fiscales" in PROMPT_CHAMPS
    assert " nbParts :" not in PROMPT_CHAMPS


class TestGardesDeLecture:
    """Gardes de l'analyse (redépôt, valeurs écartées), vues par l'endpoint."""

    TRANSCRIPT = (
        "Client : j'ai environ 200 000 de côté. Je veux préparer ma retraite. "
        "Vous pouvez me joindre au 04 50 11 22 33."
    )

    def _analyser(self, client, personne, rdv):
        reponse = client.post(
            f"/api/v1/personnes/{personne.id}/rendez-vous/{rdv.id}/analyse-transcript",
            json={"transcript": self.TRANSCRIPT},
        )
        assert reponse.status_code == 200
        return reponse.json()

    def test_valeur_ecartee_ne_revient_pas_au_redepot(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        # Un audio redéposé réécrivait les valeurs que le
        # conseiller avait écartées.
        extracteurs_stub(
            champs={"liquidites": {"valeur": 200000, "certitude": "approximatif",
                                   "citation": "j'ai environ 200 000 de côté"}},
            questionnaire={"objectifs": {"valeur": ["Préparer la retraite"],
                                         "certitude": "suppose",
                                         "citation": "Je veux préparer ma retraite"}},
        )
        personne, rdv = _rdv(session)
        premiere = self._analyser(client, personne, rdv)
        assert {p["champ"] for p in premiere["a_confirmer"]} == {"liquidites", "objectifs"}
        for proposition in premiere["a_confirmer"]:
            assert client.post(
                f"/api/v1/propositions-transcript/{proposition['proposition_id']}",
                json={"action": "ecarter"},
            ).status_code == 200

        seconde = self._analyser(client, personne, rdv)
        assert seconde["a_confirmer"] == [] and seconde["champs_appliques"] == []
        fiche = session.get(FichePatrimoniale, personne.id)
        session.refresh(fiche)
        assert fiche.donnees["liquidites"] == ""
        assert fiche.donnees["objectifs"] == []
        pendantes = client.get(
            f"/api/v1/personnes/{personne.id}/propositions-transcript"
        ).json()["elements"]
        assert pendantes == []

    def test_telephone_du_cabinet_n_est_pas_celui_du_client(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub,
    ):
        from app.models.organisation import Cabinet

        personne, rdv = _rdv(session)
        session.get(Cabinet, personne.cabinet_id).telephone = "+33 4 50 11 22 33"
        session.flush()
        extracteurs_stub(champs={"personne1.telephone": {
            "valeur": "04 50 11 22 33", "certitude": "affirme",
            "citation": "Vous pouvez me joindre au 04 50 11 22 33",
        }})
        corps = self._analyser(client, personne, rdv)
        assert corps["champs_appliques"] == [] and corps["a_confirmer"] == []

    def test_passages_perdus_dans_la_reponse(
        self, client: TestClient, session: SessionSql, mistral_configure,
        extracteurs_stub, monkeypatch,
    ):
        monkeypatch.setattr(
            "app.services.analyse_rdv.extraction.decouper", lambda t: ["a", "b"]
        )

        def resume(morceau):
            if morceau == "b":
                raise RuntimeError("panne")
            return {}

        stub = extracteurs_stub()
        stub.resume = resume
        personne, rdv = _rdv(session)
        corps = self._analyser(client, personne, rdv)
        assert corps["passages_perdus"] == 1
