"""Ce que la personne a SIGNE se lit sur sa fiche, pas seulement ce qu'elle
possède.

Après la séparation du foyer, un KYC ou un bilan signé par les deux reste
porté par un seul des deux ; l'autre doit le retrouver, sans doublon.

Personnages du roster fictif fermé : Jules Gauthier et Martine Sauvage.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.reglementaire import (
    DocumentGenere,
    EnveloppeDocument,
    EnveloppeSignature,
    SignataireDocument,
)
from tests.socle import ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import make_cabinet, make_foyer, make_personne


def _couple_separe(session: SessionSql, client: TestClient) -> tuple[Personne, Personne]:
    jules = make_personne(session, statut="client", nom="Gauthier", prenom="Jules")
    martine = make_personne(session, statut="prospect", nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    session.commit()
    assert client.delete(f"/api/v1/personnes/{jules.id}/foyer").status_code == 204
    return jules, martine


def _kyc_signe_par(
    session: SessionSql, titulaire: Personne, *signataires: Personne
) -> DocumentGenere:
    document = DocumentGenere(
        personne_id=titulaire.id, type="der", statut="signe",
        signe_le=aujourdhui_paris(),
    )
    session.add(document)
    session.flush()
    for rang, personne in enumerate(signataires):
        session.add(SignataireDocument(
            document_genere_id=document.id, personne_id=personne.id, ordre=rang,
            nom=f"{personne.prenom} {personne.nom}", signe_le=aujourdhui_paris(),
        ))
    session.commit()
    return document


def _enveloppe_avec(
    session: SessionSql, titulaire: Personne, document: DocumentGenere
) -> EnveloppeSignature:
    enveloppe = EnveloppeSignature(
        personne_id=titulaire.id, nom="Conformité client", statut="signee",
        envoyee_par=ID_UTILISATEUR_DEV,
    )
    session.add(enveloppe)
    session.flush()
    session.add(EnveloppeDocument(
        enveloppe_id=enveloppe.id, document_genere_id=document.id, ordre=0
    ))
    session.commit()
    return enveloppe


def _ids_documents(client: TestClient, personne: Personne) -> list[str]:
    reponse = client.get(f"/api/v1/personnes/{personne.id}/documents-reglementaires")
    assert reponse.status_code == 200
    return [d["id"] for d in reponse.json()["elements"]]


def _ids_enveloppes(client: TestClient, personne: Personne) -> list[str]:
    reponse = client.get(f"/api/v1/personnes/{personne.id}/enveloppes-signature")
    assert reponse.status_code == 200
    return [e["id"] for e in reponse.json()["elements"]]


def test_le_kyc_signe_par_les_deux_apparait_chez_chacun_apres_separation(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple_separe(session, client)
    kyc = _kyc_signe_par(session, jules, jules, martine)

    assert _ids_documents(client, jules) == [str(kyc.id)]
    assert _ids_documents(client, martine) == [str(kyc.id)]


def test_l_enveloppe_signee_par_muriel_apparait_sur_sa_fiche(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple_separe(session, client)
    kyc = _kyc_signe_par(session, jules, jules, martine)
    enveloppe = _enveloppe_avec(session, jules, kyc)

    assert _ids_enveloppes(client, martine) == [str(enveloppe.id)]
    assert _ids_enveloppes(client, jules) == [str(enveloppe.id)]


def test_un_document_n_apparait_qu_une_fois(
    session: SessionSql, client: TestClient
) -> None:
    """Titulaire ET signataire, et deux documents dans l'enveloppe signés par
    la même personne : une seule ligne."""
    jules, martine = _couple_separe(session, client)
    kyc = _kyc_signe_par(session, jules, jules, martine)
    second = _kyc_signe_par(session, jules, jules, martine)
    enveloppe = _enveloppe_avec(session, jules, kyc)
    session.add(EnveloppeDocument(
        enveloppe_id=enveloppe.id, document_genere_id=second.id, ordre=1
    ))
    session.commit()

    assert sorted(_ids_documents(client, jules)) == sorted([str(kyc.id), str(second.id)])
    assert _ids_enveloppes(client, jules) == [str(enveloppe.id)]
    assert _ids_enveloppes(client, martine) == [str(enveloppe.id)]


def test_un_document_que_la_personne_n_a_pas_signe_n_apparait_pas(
    session: SessionSql, client: TestClient
) -> None:
    jules, martine = _couple_separe(session, client)
    kyc = _kyc_signe_par(session, jules, jules)
    _enveloppe_avec(session, jules, kyc)

    assert _ids_documents(client, martine) == []
    assert _ids_enveloppes(client, martine) == []


def test_une_enveloppe_portee_hors_perimetre_ne_se_liste_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Martine a signé une enveloppe portée par Jules, que l'utilisateur ne
    voit pas (autre cabinet) : son détail rendrait 404 au clic, elle ne se
    liste donc pas sur la fiche de Martine."""
    jules = make_personne(
        session, statut="client", nom="Gauthier", prenom="Jules",
        cabinet_id=make_cabinet(session).id, conseiller_id=None,
    )
    martine = make_personne(session, statut="prospect", nom="Sauvage", prenom="Martine")
    kyc = _kyc_signe_par(session, jules, jules, martine)
    _enveloppe_avec(session, jules, kyc)

    assert client.get(f"/api/v1/personnes/{jules.id}/enveloppes-signature").status_code == 404
    assert _ids_enveloppes(client, martine) == []
