"""Les documents réglementaires générés.

1. Un nom de fichier hors latin-1 ne fait plus de 500 au téléchargement : tout
   `Content-Disposition` passe par `securite_fichiers.entete_disposition`, et la
   translittération couvre ligatures et lettres barrées.
2. Un DER finalisé dont la fiche cabinet a changé le dit sur sa ligne d'envoi.
3. Un trou dans le texte d'un document qui sort (« À compléter », jeton de
   gabarit) se dit : motif sur la ligne d'un finalisé, cloche pour une version
   signée. « Non renseigné » et la tournure légale ne déclenchent rien.
"""

import ast
import uuid
from datetime import date
from pathlib import Path

import httpx
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.notification import Notification
from app.models.organisation import Cabinet
from app.models.reglementaire import DocumentGenere
from tests.socle import ID_CABINET_DEV, ID_UTILISATEUR_DEV
from app.services import relecture_signatures
from app.services.horloge import aujourdhui_paris
from app.services.enveloppe_signature import CHAMPS_DER_TELS_QUELS, MOTIF_DER_PERIME
from app.services.rapports import formats
from app.services.securite_fichiers import entete_disposition
from app.services.texte.trous import texte_du_html, trou_du_document
from tests.factories import completer_fiche_cabinet, make_lead
from tests.faux_yousign import FauxYousign, brancher
from tests.test_reglementaire import _mock_stockage_documents
from tests.test_relecture_signatures import (  # noqa: F401 (fixtures)
    DEMANDE,
    _reponses,
    _un_client,
    coffre,
    compte,
)
from tests.test_signature_webhook import REFERENCE, dossier, stockage_muet  # noqa: F401

def _pdf_valide(titre: str) -> bytes:
    """Un vrai PDF d'une page, portant cette ligne de texte."""
    flux = f"BT /F1 14 Tf 20 150 Td ({titre}) Tj ET".encode("latin-1")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200]"
        b" /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, corps in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + corps + b"\nendobj\n"
    depart = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    for position in positions:
        sortie += b"%010d 00000 n \n" % position
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{depart}\n"
    ).encode() + b"%%EOF\n"
    return bytes(sortie)


# --- 1. Le nom de fichier hors latin-1 ----------------------------------------------


def test_la_translitteration_couvre_ligatures_et_lettres_barrees():
    assert formats.en_ascii("cœur æther straße łódź øresund đak") == (
        "coeur aether strasse lodz oresund dak"
    )
    assert formats.nom_de_fichier("der", "Łódź Cœur-Ærø", date(2026, 11, 7)) == (
        "der-lodz-coeur-aero-2026-11-07.pdf"
    )
    # Une apostrophe typographique sépare toujours, comme avant la table.
    assert formats.nom_de_fichier("der", "O\u2019Hara", date(2026, 11, 7)) == (
        "der-o-hara-2026-11-07.pdf"
    )


def test_l_entete_d_un_nom_non_ascii_porte_le_repli_ascii_et_filename_etoile():
    entete = entete_disposition("Łukasz cœur.pdf", inline=True)
    assert entete == (
        "inline; filename=\"Lukasz coeur.pdf\"; filename*=utf-8''%C5%81ukasz%20c%C5%93ur.pdf"
    )
    entete.encode("latin-1")
    # Un nom ASCII garde sa forme simple (les tests du dépôt la lisent mot à mot).
    assert entete_disposition("scan.pdf") == 'attachment; filename="scan.pdf"'


def test_le_pdf_d_un_client_au_prenom_hors_latin1_se_telecharge(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    """Le défaut : « Łukasz » restait tel quel dans le nom, Starlette levait
    `UnicodeEncodeError` en latin-1 et la route rendait 500. Le prénom est une
    variante hors latin-1 posée sur un patronyme du roster (ZELLER) : seul le
    patronyme est un personnage."""
    _mock_stockage_documents(monkeypatch)
    personne = make_lead(session, nom="Zeller", prenom="Łukasz")
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires", json={"type": "der"}
    ).json()
    client.patch(
        f"/api/v1/documents-reglementaires/{cree['id']}", json={"contenu_html": "<p>DER.</p>"}
    )
    client.post(f"/api/v1/documents-reglementaires/{cree['id']}/finaliser")

    reponse = client.get(f"/api/v1/documents-reglementaires/{cree['id']}/pdf")

    assert reponse.status_code == 200
    disposition = reponse.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="der-lukasz-zeller-')
    disposition.encode("ascii")


_ROUTEURS = Path(__file__).resolve().parents[1] / "app" / "routers"


def _filenames_a_la_main(chemin: Path) -> list[int]:
    """Les lignes où une chaîne du routeur écrit `filename=` elle-même (les
    commentaires ne comptent pas : seules les chaînes du code sont lues)."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    return sorted(
        noeud.lineno
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Constant)
        and isinstance(noeud.value, str)
        and "filename=" in noeud.value
    )


def test_aucun_routeur_ne_pose_filename_a_la_main():
    """GARDE : un `Content-Disposition` passe par `entete_disposition`, qui
    échappe et translittère. Un `f'inline; filename="{nom}"'` écrit à la main
    rouvre le 500 du nom hors latin-1."""
    fautifs = {
        chemin.name: lignes
        for chemin in sorted(_ROUTEURS.glob("*.py"))
        if (lignes := _filenames_a_la_main(chemin))
    }
    assert fautifs == {}


# --- 2. Le DER finalisé périmé --------------------------------------------------


def _der_finalise(client: TestClient, session: SessionSql, personne, contenu: str | None = None):
    cree = client.post(
        f"/api/v1/personnes/{personne.id}/documents-reglementaires", json={"type": "der"}
    ).json()
    if contenu is not None:
        client.patch(
            f"/api/v1/documents-reglementaires/{cree['id']}", json={"contenu_html": contenu}
        )
    assert client.post(
        f"/api/v1/documents-reglementaires/{cree['id']}/finaliser"
    ).status_code == 200
    return cree["id"]


def _ligne_der(client: TestClient, personne) -> dict:
    corps = client.get(
        f"/api/v1/personnes/{personne.id}/enveloppes-signature/candidats",
        params={"famille": "client"},
    ).json()
    return next(c for c in corps["attendus"] if c["type"] == "der")


def test_un_der_finalise_dit_que_la_fiche_cabinet_a_change(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    cabinet = completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_lead(session, nom="Clement", prenom="Serge")
    document_id = _der_finalise(client, session, personne)
    # La garde des champs comparés : le DER composé les imprime tels quels.
    contenu = session.get(DocumentGenere, uuid.UUID(document_id)).contenu_html
    from app.services.rapports import mentions

    identite = mentions.depuis_cabinet(cabinet)
    for champ in CHAMPS_DER_TELS_QUELS:
        valeur = getattr(identite, champ)
        assert valeur and valeur in contenu, champ

    ligne = _ligne_der(client, personne)
    assert ligne["etat"] == "pret"
    assert ligne["motif"] is None

    cabinet.rcp_numero_police = "999 000 222"
    session.flush()
    ligne = _ligne_der(client, personne)
    assert ligne["etat"] == "pret"
    assert ligne["motif"] == MOTIF_DER_PERIME


# --- 3. Les trous du texte ----------------------------------------------------------


def test_un_brouillon_a_completer_finalise_le_dit_sur_sa_ligne(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    _mock_stockage_documents(monkeypatch)
    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    personne = make_lead(session, nom="Marchand", prenom="Hervé")
    _der_finalise(client, session, personne, "<p>Médiateur : [À compléter]</p>")

    ligne = _ligne_der(client, personne)

    assert ligne["etat"] == "pret"
    assert ligne["motif"] == "Texte figé avec « À compléter » : il partirait tel quel."


def test_les_familles_retenues_et_celles_qui_ne_declenchent_rien():
    assert trou_du_document("Médiateur : [À compléter]")[0] == "À compléter"
    assert trou_du_document("Montant : None")[0] == "None"
    assert trou_du_document("Bonjour {{ client.nom }}")[0] == "{{"
    assert trou_du_document("Vos objectifs restent à préciser.")[0] == "restent à préciser"
    assert trou_du_document("Questionnaire incomplet : 2 questions")[0] == (
        "Questionnaire incomplet"
    )
    # Ni la tournure légale, ni le « non renseigné » que l'application imprime à dessein.
    assert trou_du_document(
        "Le cabinet ne répond pas des informations non communiquées par le client."
    ) is None
    assert trou_du_document("Revenu : Non renseigné\nNon renseigné dans votre dossier.") is None
    # Les phrases voulues du document d'adéquation d'une opération.
    assert trou_du_document(
        "Les préférences du Client en matière de durabilité ne sont pas renseignées à la "
        "date de la présente déclaration."
    ) is None
    assert trou_du_document(
        "Le profil de risque du Client n'est pas renseigné à son dossier."
    ) is None
    # La feuille de style d'un document n'est pas son texte.
    assert trou_du_document(texte_du_html(
        "<style>@media print { .a { color: red }}</style><p>Texte.</p>"
    )) is None


def _notifications_de_trou(session: SessionSql) -> list[Notification]:
    session.expire_all()
    return session.execute(
        sa.select(Notification).where(
            Notification.type == relecture_signatures.TYPE_NOTIFICATION_TROU
        )
    ).scalars().all()


def test_un_pdf_signe_qui_porte_none_previent_une_seule_fois(
    client, session, dossier, stockage_muet, compte, coffre, monkeypatch  # noqa: F811
):
    envoye = _un_client(client, session, dossier)
    reponses = _reponses("done")
    signe = _pdf_valide("Montant : None")
    reponses[f"GET {DEMANDE}/documents/download"] = lambda _r: httpx.Response(
        200, content=signe, headers={"content-type": "application/pdf"}
    )
    brancher(monkeypatch, FauxYousign(reponses=reponses))

    assert relecture_signatures.relire(session)["conclues"] == 1
    # Une seconde relecture du même PDF signé (rapatriement rejoué).
    relecture_signatures.archiver_pdfs_signes(
        session, compte, REFERENCE, [uuid.UUID(envoye["id"])]
    )

    [notification] = _notifications_de_trou(session)
    assert notification.titre == "Version signée avec « None » : à refaire signer"
    assert notification.utilisateur_id == ID_UTILISATEUR_DEV


def test_l_exemplaire_depose_a_la_main_est_lu_aussi(
    client: TestClient, session: SessionSql, monkeypatch
) -> None:
    signes: dict = {}
    module = "app.services.stockage_documents"
    finalises: dict = {}
    monkeypatch.setattr(f"{module}.enregistrer_pdf", finalises.__setitem__)
    monkeypatch.setattr(f"{module}.lire_pdf", finalises.get)
    monkeypatch.setattr(f"{module}.enregistrer_pdf_signe", signes.__setitem__)
    monkeypatch.setattr(f"{module}.lire_pdf_signe", signes.get)
    personne = make_lead(session, nom="Tessier", prenom="Jacques")
    session.commit()
    document_id = _der_finalise(client, session, personne, "<p>DER.</p>")
    client.post(f"/api/v1/documents-reglementaires/{document_id}/signature/envoyer")
    client.post(
        f"/api/v1/documents-reglementaires/{document_id}/signature/confirmer",
        json={"date_signature": aujourdhui_paris().isoformat()},
    )

    r = client.post(
        f"/api/v1/documents-reglementaires/{document_id}/exemplaire-signe",
        files={"fichier": ("scan.pdf", _pdf_valide("Mediateur : [A completer]"), "application/pdf")},
    )

    assert r.status_code == 200, r.text
    [notification] = _notifications_de_trou(session)
    assert notification.titre == "Version signée avec « A completer » : à refaire signer"
