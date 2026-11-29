"""Une fiche société créée par erreur se supprime (elle persistait autrefois
hors pipe, sans aucune route).

Ce que ces tests tiennent : une fiche vide de traces opposables part avec
ce qui pendait à elle ; une fiche qui en porte une est ARCHIVÉE, plus
refusée (détail dans `test_archivage_fiche.py`).
"""

import logging
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.activite import Interaction, RendezVous
from app.models.criblage import CriblageCorrespondance
from app.models.crm import (
    FichePatrimoniale, Opportunite, Personne, QuestionnaireEnvoi,
)
from app.models.reglementaire import DocumentGenere, PieceDossier
from app.services import stockage_documents
from app.services.horloge import aujourdhui_paris
from tests.factories import (
    ID_UTILISATEUR_DEV, make_personne,
    poser_controle_lcbft,
)


def _societe(session: SessionSql, client: TestClient) -> tuple[Personne, uuid.UUID]:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    r = client.post(f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Bellerive Gestion"})
    assert r.status_code == 201, r.text
    return dirigeant, uuid.UUID(r.json()["personne_id"])


def _poser_document(session: SessionSql, personne_id: uuid.UUID) -> None:
    """Une trace opposable : un document réglementaire sorti du brouillon."""
    session.add(DocumentGenere(personne_id=personne_id, type="der", statut="finalise"))
    session.flush()


def test_une_societe_vide_part_avec_ce_qui_pendait_a_elle(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant, sid = _societe(session, client)
    # Entrée dans le pipe avec un rendez-vous, une fiche.
    assert client.post(f"/api/v1/prospects/{sid}/entree-pipe", json={"etape": "r1", "date_rdv": str(aujourdhui_paris())}).status_code == 200
    v = client.get(f"/api/v1/personnes/{sid}/fiche-patrimoniale").json()
    assert client.put(f"/api/v1/personnes/{sid}/fiche-patrimoniale", json={"donnees": {"codeApe": "6420Z"}, "updated_at": v["updated_at"], "bilan_personne_id": v["bilan_personne_id"]}).status_code == 200

    # **Retenu AVANT la suppression** : après, l'opportunité a disparu et il
    # n'y a plus de quoi retrouver son rendez-vous.
    opportunites = list(
        session.execute(
            sa.select(Opportunite.id).where(Opportunite.personne_id == sid)
        ).scalars()
    )
    assert opportunites, "l'entrée dans le pipe doit avoir créé une opportunité"

    r = client.delete(f"/api/v1/personnes/{sid}")
    assert r.status_code == 204, r.text

    assert session.get(Personne, sid) is None
    for modele, colonne in ((Opportunite, Opportunite.personne_id), (FichePatrimoniale, FichePatrimoniale.personne_id)):
        assert session.execute(sa.select(modele).where(colonne == sid)).first() is None
    # **Les rendez-vous de CETTE société, pas tous ceux de la base.**
    # L'assertion portait sur `select(RendezVous)` sans filtre :
    # elle tenait sur une base vide - celle de la CI - et tombait chez qui a
    # joué `seed_demo`, qui en sème. Un test d'effet de bord mesure ce qu'il a
    # posé, sinon il mesure la base de son voisin.
    assert session.execute(
        sa.select(RendezVous).where(RendezVous.opportunite_id.in_(opportunites))
    ).first() is None
    # Le dirigeant ne la voit plus, et n'a pas bougé.
    assert client.get(f"/api/v1/personnes/{dirigeant.id}/societes").json() == []
    assert session.get(Personne, dirigeant.id) is not None


def test_une_societe_qui_porte_un_document_est_archivee(
    session: SessionSql, client: TestClient
) -> None:
    """Plus de 409 `fiche_utilisee` : la ligne reste, le
    document aussi, la fiche sort des outils."""
    _, sid = _societe(session, client)
    client.post(f"/api/v1/prospects/{sid}/entree-pipe", json={"etape": "r1"})
    opportunite = session.execute(sa.select(Opportunite).where(Opportunite.personne_id == sid)).scalar_one()
    _poser_document(session, sid)
    session.commit()
    r = client.delete(f"/api/v1/personnes/{sid}")
    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, sid).archivee_le is not None
    assert session.get(Opportunite, opportunite.id) is not None


def test_une_fiche_PHYSIQUE_se_supprime_aussi(
    session: SessionSql, client: TestClient
) -> None:
    """Une fiche de personne physique se supprime aussi.

    La route leur était fermée au motif qu'une fiche physique porte un
    historique de relation. C'est vrai d'un CLIENT, pas d'un lead saisi deux
    fois ni d'un prospect créé sur un mauvais nom - et ceux-là restaient à
    vie. Ce qui protège l'historique n'est pas la nature, ce sont les
    TRACES, et la garde qui les compte n'a pas bougé."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, personne.id) is None


def test_un_LEAD_part_avec_ses_commentaires(
    session: SessionSql, client: TestClient
) -> None:
    """Un lead se supprime par la MÊME route qu'une fiche : ses commentaires
    (`interaction`, FK sans cascade) partent avec lui."""
    lead = make_personne(session, statut="lead", nom="Clement", prenom="Serge")
    session.add(
        Interaction(
            personne_id=lead.id, auteur_id=ID_UTILISATEUR_DEV, texte="Rappeler lundi"
        )
    )
    session.commit()

    r = client.delete(f"/api/v1/personnes/{lead.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, lead.id) is None
    reste = session.execute(
        sa.select(sa.func.count()).select_from(Interaction).where(
            Interaction.personne_id == lead.id
        )
    ).scalar_one()
    assert reste == 0


def test_une_physique_qui_DIRIGE_une_societe_ne_se_supprime_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Les deux clés étrangères passeraient à NULL : la fiche société
    survivrait sans dirigeant ni signataire, et rien à l'écran ne dirait
    pourquoi."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    creation = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    )
    assert creation.status_code == 201, creation.text

    r = client.delete(f"/api/v1/personnes/{dirigeant.id}")

    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "dirige_une_societe"
    assert "Bellerive" in r.json()["erreur"]["details"]["societes"]


def test_supprimer_le_PORTEUR_d_un_foyer_de_deux_separe_d_abord(
    session: SessionSql, client: TestClient
) -> None:
    """Rien ne se perd : le foyer se sépare avant la
    suppression (même séquence que le détachement). Martine garde ses
    éléments du bilan et les communs en entier ; ceux de Jules partent avec
    lui. Personnages de test : Jules Gauthier, Martine Sauvage."""
    from tests.factories import make_fiche_patrimoniale, make_foyer

    jules = make_personne(session, nom="Gauthier", prenom="Jules")
    martine = make_personne(session, nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    make_fiche_patrimoniale(session, jules, {
        "personne1": {"prenom": "Jules"},
        "biensImmobiliers": [
            {"description": "Studio de Jules", "valeur": "150000", "attribution": "personne1"},
            {"description": "Atelier de Martine", "valeur": "200000", "attribution": "personne2"},
            {"description": "Maison", "valeur": "600000", "attribution": "Commun"},
        ],
        "ville": "Paris",
    })
    make_fiche_patrimoniale(session, martine, {"personne1": {"prenom": "Martine"}})
    session.flush()

    r = client.delete(f"/api/v1/personnes/{jules.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, jules.id) is None
    assert session.get(Personne, martine.id).foyer_id is None
    lu = client.get(f"/api/v1/personnes/{martine.id}/fiche-patrimoniale").json()
    assert lu["bilan_personne_id"] == str(martine.id)
    donnees = lu["donnees"]
    assert [b["description"] for b in donnees["biensImmobiliers"]] == ["Atelier de Martine", "Maison"]
    # Seule, Martine est en tête de son bilan.
    assert donnees["biensImmobiliers"][0]["attribution"] == "personne1"
    assert donnees["ville"] == "Paris"
    assert donnees["personne1"] == {"prenom": "Martine"}


def test_supprimer_l_autre_membre_d_un_foyer_de_deux_laisse_le_bilan_au_porteur(
    session: SessionSql, client: TestClient
) -> None:
    from tests.factories import make_fiche_patrimoniale, make_foyer

    jules = make_personne(session, nom="Gauthier", prenom="Jules")
    martine = make_personne(session, nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    make_fiche_patrimoniale(session, jules, {
        "biensImmobiliers": [
            {"description": "Atelier de Martine", "valeur": "200000", "attribution": "personne2"},
            {"description": "Maison", "valeur": "600000", "attribution": "Commun"},
        ],
    })
    session.flush()

    assert client.delete(f"/api/v1/personnes/{martine.id}").status_code == 204

    lu = client.get(f"/api/v1/personnes/{jules.id}/fiche-patrimoniale").json()
    assert [b["description"] for b in lu["donnees"]["biensImmobiliers"]] == ["Maison"]


def test_le_PORTEUR_d_un_foyer_de_TROIS_ne_se_supprime_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Foyer d'avant le plafond de deux : la séparation ne sait pas répartir
    le bilan entre trois. Le refus d'avant tient."""
    from tests.factories import make_fiche_patrimoniale, make_foyer

    porteur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre")
    tiers = make_personne(session, nom="Vidal", prenom="Sylvie")
    make_foyer(session, porteur, conjoint, tiers)
    make_fiche_patrimoniale(session, porteur, {"liquidites": "800000"})
    session.flush()

    r = client.delete(f"/api/v1/personnes/{porteur.id}")

    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "porte_le_bilan_du_foyer"


def test_SEULE_dans_son_foyer_elle_se_supprime(
    session: SessionSql, client: TestClient
) -> None:
    """Plus personne à protéger : le garde ne sert qu'à sauver le bilan de
    l'autre membre."""
    from tests.factories import make_fiche_patrimoniale, make_foyer

    seule = make_personne(session, nom="Vidal", prenom="Sylvie")
    make_foyer(session, seule)
    make_fiche_patrimoniale(session, seule, {"liquidites": "1000"})
    session.flush()

    assert client.delete(f"/api/v1/personnes/{seule.id}").status_code == 204


def test_supprimer_le_dernier_autre_membre_dissout_le_foyer(
    session: SessionSql, client: TestClient
) -> None:
    """Défaut corrigé : après la suppression de la conjointe,
    le membre restant gardait son `foyer_id`, la Base client affichait
    « Dans un foyer » et la modale proposait « Détacher du foyer » sur une
    personne seule. Même règle que la corbeille du foyer : à une
    personne, ce n'est plus un foyer."""
    from tests.factories import make_fiche_patrimoniale, make_foyer

    porteur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre")
    make_foyer(session, porteur, conjoint)
    make_fiche_patrimoniale(session, porteur, {"liquidites": "800000"})
    session.flush()

    assert client.delete(f"/api/v1/personnes/{conjoint.id}").status_code == 204

    session.expire_all()
    assert session.get(Personne, porteur.id).foyer_id is None
    assert client.get(f"/api/v1/personnes/{porteur.id}/foyer").json()["foyer_id"] is None


def test_un_foyer_de_trois_reste_un_foyer_apres_une_suppression(
    session: SessionSql, client: TestClient
) -> None:
    """Deux membres restent : le foyer tient."""
    from tests.factories import make_fiche_patrimoniale, make_foyer

    porteur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre")
    tiers = make_personne(session, nom="Vidal", prenom="Sylvie")
    foyer = make_foyer(session, porteur, conjoint, tiers)
    make_fiche_patrimoniale(session, porteur, {"liquidites": "800000"})
    session.flush()

    assert client.delete(f"/api/v1/personnes/{tiers.id}").status_code == 204

    session.expire_all()
    assert session.get(Personne, porteur.id).foyer_id == foyer.id
    assert session.get(Personne, conjoint.id).foyer_id == foyer.id


def test_la_trace_opposable_n_efface_pas_les_gardes_actionnables(
    session: SessionSql, client: TestClient
) -> None:
    """Le refus définitif (`fiche_utilisee`) se disait autrefois avant les
    gardes actionnables. Il n'y a plus de refus définitif : la fiche tracée s'archive, et
    le geste qui lève la garde (supprimer la société d'abord) n'est plus perdu. La garde
    « dirige une société » tient pour l'archivage comme pour la
    suppression."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    creation = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    )
    assert creation.status_code == 201, creation.text
    _poser_document(session, dirigeant.id)
    session.commit()

    r = client.delete(f"/api/v1/personnes/{dirigeant.id}")

    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "dirige_une_societe"


def test_hors_perimetre_c_est_introuvable(session: SessionSql, client: TestClient) -> None:
    r = client.delete(f"/api/v1/personnes/{uuid.uuid4()}")
    assert r.status_code == 404


def test_un_RLAB_fige_archive_au_lieu_de_supprimer(
    session: SessionSql, client: TestClient
) -> None:
    """LCB-FT : les RLAB et justificatifs se conservent 5 ans après la fin
    de la relation.

    `questionnaire_envoi.personne_id` est en `ON DELETE CASCADE` et les
    contrôles n'étaient comptés nulle part : une fiche portant un RLAB validé
    mais aucun document généré se supprimait, et le RLAB partait avec elle.
    Un contrôle figé est une trace opposable au sens exact du mot : la
    fiche s'archive, le RLAB reste.
    """
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()
    poser_controle_lcbft(client, personne.id)

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, personne.id).archivee_le is not None
    assert session.execute(
        sa.select(QuestionnaireEnvoi).where(QuestionnaireEnvoi.personne_id == personne.id)
    ).first() is not None


def test_un_controle_NON_valide_ne_retient_rien(
    session: SessionSql, client: TestClient
) -> None:
    """Un brouillon n'atteste rien : seuls les contrôles FIGÉS se conservent.
    Sans cette nuance, une saisie abandonnée gèlerait la fiche à vie."""
    personne = make_personne(session, nom="Clement", prenom="Serge")
    session.add(
        QuestionnaireEnvoi(
            personne_id=personne.id,
            famille="client",
            modele="lcbft_client",
            demande_le=datetime.now(timezone.utc),
        )
    )
    session.commit()

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text


# Criblage et pièces


def _correspondance(session: SessionSql, personne: Personne, statut: str) -> None:
    """Une correspondance au registre des gels, au statut donné. Statuée,
    elle porte son motif (contrainte `statue_a_son_motif`)."""
    statuee = statut != "a_lever"
    session.add(
        CriblageCorrespondance(
            personne_id=personne.id,
            id_registre=999_902,
            nom_registre="LAMBERT Pascal",
            source="nom",
            publication_le=aujourdhui_paris(),
            statut=statut,
            statue_par=ID_UTILISATEUR_DEV if statuee else None,
            statue_le=datetime.now(timezone.utc) if statuee else None,
            motif="Statuée par le conseiller." if statuee else None,
        )
    )
    session.commit()


def test_une_correspondance_au_gel_retenue_archive_la_fiche(
    session: SessionSql, client: TestClient
) -> None:
    """La preuve de criblage se conserve (L561-12). `criblage_correspondance` part en
    CASCADE avec la personne et n'était comptée nulle part : supprimer la
    fiche effaçait la preuve du contrôle des gels. Elle s'archive, la preuve
    reste. Une correspondance encore `a_lever`
    refuse (409 `gel_a_lever`, `test_archivage_fiche.py`)."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _correspondance(session, personne, "retenue")

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, personne.id).archivee_le is not None
    assert session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).first() is not None


def test_une_correspondance_LEVEE_ne_retient_pas_la_fiche(
    session: SessionSql, client: TestClient
) -> None:
    """Comportement inchangé. Question ouverte : faut-il garder la preuve
    d'une levée ?"""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _correspondance(session, personne, "levee")

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text


def _piece(session: SessionSql, personne: Personne, chemin: str) -> uuid.UUID:
    piece = PieceDossier(
        personne_id=personne.id,
        type="rib",
        nom_fichier="rib.pdf",
        chemin_stockage=chemin,
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.commit()
    return piece.id


def test_les_objets_storage_des_pieces_partent_avec_la_fiche(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """Les lignes `piece_dossier` étaient effacées, leurs fichiers restaient
    dans le bucket : des pièces d'identité sans propriétaire, à vie."""
    retires: list[str] = []
    monkeypatch.setattr(stockage_documents, "supprimer_piece", retires.append)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    piece_id = _piece(session, personne, "pieces/lambert-rib.pdf")

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text
    assert retires == ["pieces/lambert-rib.pdf"]
    session.expire_all()
    assert session.get(PieceDossier, piece_id) is None



def test_la_photo_part_avec_la_fiche(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """La photo de profil restait dans le bucket après la suppression de la
    fiche."""
    from app.services import stockage_photos

    retirees: list = []
    monkeypatch.setattr(stockage_photos, "supprimer_photo", retirees.append)
    avec_photo = make_personne(session, nom="Lambert", prenom="Pascal")
    avec_photo.photo_url = f"/api/v1/personnes/{avec_photo.id}/photo"
    sans_photo = make_personne(session, nom="Marchand", prenom="Hervé")
    session.commit()

    assert client.delete(f"/api/v1/personnes/{avec_photo.id}").status_code == 204
    assert client.delete(f"/api/v1/personnes/{sans_photo.id}").status_code == 204
    assert retirees == [avec_photo.id]

def test_une_panne_storage_ne_fait_pas_echouer_la_suppression(
    session: SessionSql, client: TestClient, monkeypatch, caplog
) -> None:
    """La ligne d'abord, l'objet ensuite (même ordre que
    `conformite_cabinet.retirer_brouillon`) : une panne laisse un déchet
    balayable et journalisé, jamais une fiche à moitié supprimée."""

    def en_panne(chemin: str) -> None:
        raise ErreurApi("stockage_indisponible", "Stockage indisponible.", 503)

    monkeypatch.setattr(stockage_documents, "supprimer_piece", en_panne)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _piece(session, personne, "pieces/lambert-rib-panne.pdf")

    with caplog.at_level(logging.ERROR):
        r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 204, r.text
    session.expire_all()
    assert session.get(Personne, personne.id) is None
    assert "pieces/lambert-rib-panne.pdf" in caplog.text
