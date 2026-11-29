"""La suppression d'une fiche qui porte des traces opposables ARCHIVE.

Sinon (409 `fiche_utilisee`), la fiche resterait à vie dans les listes.
Archivée, la fiche sort de tous les outils du conseiller (listes, pipe,
Maintenant : la fiche sort de tous les outils du conseiller (listes, pipe,
recherche, agenda) et répond 404 comme une fiche supprimée ; ses traces
(documents réglementaires, contrôles LCB-FT, criblage) restent en base. Ce
qui agirait dans le futur (mails
programmés, liens de dépôt) est annulé.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import CriblageCorrespondance
from app.models.crm import Personne, QuestionnaireEnvoi
from app.models.depot import LienDepot
from app.models.emails import EmailProgramme
from app.models.reglementaire import DocumentGenere
from app.services import lien_depot
from app.services.horloge import aujourdhui_paris
from app.services.lcbft_controle import MODELES_LCBFT
from tests.factories import (
    ID_UTILISATEUR_DEV,
    make_fiche_patrimoniale,
    make_foyer,
    make_interaction,
    make_personne,
    make_prospect_avec_opportunite,
    make_rendez_vous,
    poser_controle_lcbft,
)


def _poser_document(session: SessionSql, personne_id: uuid.UUID) -> DocumentGenere:
    """Une trace opposable : un document réglementaire sorti du brouillon."""
    document = DocumentGenere(personne_id=personne_id, type="der", statut="finalise")
    session.add(document)
    session.flush()
    return document


def _avec_trace(
    session: SessionSql, nom: str, prenom: str
) -> tuple[Personne, DocumentGenere]:
    personne, _ = make_prospect_avec_opportunite(
        session, nom=nom, prenom=prenom, etape="r1"
    )
    document = _poser_document(session, personne.id)
    session.commit()
    return personne, document


def _supprimer(client: TestClient, personne_id: uuid.UUID) -> None:
    r = client.delete(f"/api/v1/personnes/{personne_id}")
    assert r.status_code == 204, r.text


# --- Le geste ----------------------------------------------------------------


def test_une_fiche_qui_porte_un_document_est_archivee_pas_refusee(
    session: SessionSql, client: TestClient
) -> None:
    personne, document = _avec_trace(session, "Zeller", "Martin")

    _supprimer(client, personne.id)

    session.expire_all()
    archivee = session.get(Personne, personne.id)
    assert archivee is not None
    assert archivee.archivee_le is not None
    assert archivee.archivee_par == ID_UTILISATEUR_DEV
    assert session.get(DocumentGenere, document.id) is not None
    # Ouverte par son identifiant, elle répond comme une fiche supprimée.
    assert client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").status_code == 404
    assert client.get(f"/api/v1/personnes/{personne.id}/rendez-vous").status_code == 404
    # Un second geste ne la trouve plus.
    assert client.delete(f"/api/v1/personnes/{personne.id}").status_code == 404


def test_le_controle_lcbft_et_le_criblage_restent_en_base(
    session: SessionSql, client: TestClient
) -> None:
    """L561-12 : conservation cinq ans. L'archivage ne touche à aucune des
    deux tables, que la cascade de la suppression aurait vidées. La
    correspondance est RETENUE : une correspondance encore à lever refuse
    l'archivage (test plus bas)."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()
    # Le contrôle d'abord : une correspondance posée avant refuserait une
    # réponse « aucune correspondance » (`criblage_moins_severe`).
    poser_controle_lcbft(client, personne.id)
    session.add(
        CriblageCorrespondance(
            personne_id=personne.id,
            id_registre=999_903,
            nom_registre="LAMBERT Pascal",
            source="nom",
            publication_le=aujourdhui_paris(),
            statut="retenue",
            motif="Même date de naissance que la personne inscrite.",
        )
    )
    session.commit()

    _supprimer(client, personne.id)

    session.expire_all()
    assert session.get(Personne, personne.id).archivee_le is not None
    assert session.execute(
        sa.select(sa.func.count()).select_from(QuestionnaireEnvoi).where(
            QuestionnaireEnvoi.personne_id == personne.id,
            QuestionnaireEnvoi.modele.in_(tuple(MODELES_LCBFT)),
            QuestionnaireEnvoi.valide_le.is_not(None),
        )
    ).scalar_one() == 1
    assert session.execute(
        sa.select(sa.func.count()).select_from(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalar_one() == 1


def test_les_mails_programmes_sont_annules_et_les_liens_de_depot_revoques(
    session: SessionSql, client: TestClient
) -> None:
    """Ce qui agirait dans le futur s'arrête : un client « supprimé » ne
    reçoit plus de mail, et son lien de dépôt ne s'ouvre plus. Ce qui est
    déjà parti reste (historique)."""
    personne, _ = _avec_trace(session, "Zeller", "Martin")
    maintenant = datetime.now(timezone.utc)
    a_venir = EmailProgramme(
        personne_id=personne.id, type="relance_pieces", destinataire=personne.email,
        sujet="Vos pièces", corps="Corps.", envoyer_le=maintenant + timedelta(days=3),
    )
    parti = EmailProgramme(
        personne_id=personne.id, type="relance_pieces", destinataire=personne.email,
        sujet="Vos pièces", corps="Corps.", envoyer_le=maintenant - timedelta(days=3),
        statut="envoye",
    )
    session.add_all([a_venir, parti])
    lien, _ = lien_depot.creer_lien(session, personne.id, ID_UTILISATEUR_DEV)
    session.commit()

    _supprimer(client, personne.id)

    session.expire_all()
    assert session.get(EmailProgramme, a_venir.id).statut == "annule"
    assert session.get(EmailProgramme, parti.id).statut == "envoye"
    assert session.get(LienDepot, lien.id).revoque_le is not None


def test_un_foyer_de_deux_se_separe_avant_l_archivage(
    session: SessionSql, client: TestClient
) -> None:
    """Même séquence qu'avant une suppression : l'autre membre repart seul,
    avec ses éléments et les communs. Jules Gauthier, Martine Sauvage."""
    jules, _ = _avec_trace(session, "Gauthier", "Jules")
    martine = make_personne(session, nom="Sauvage", prenom="Martine")
    make_foyer(session, jules, martine)
    make_fiche_patrimoniale(session, jules, {
        "biensImmobiliers": [
            {"description": "Atelier de Martine", "valeur": "200000", "attribution": "personne2"},
            {"description": "Maison", "valeur": "600000", "attribution": "Commun"},
        ],
    })
    session.commit()

    _supprimer(client, jules.id)

    session.expire_all()
    assert session.get(Personne, jules.id).archivee_le is not None
    assert session.get(Personne, jules.id).foyer_id is None
    assert session.get(Personne, martine.id).foyer_id is None
    lu = client.get(f"/api/v1/personnes/{martine.id}/fiche-patrimoniale").json()
    assert [b["description"] for b in lu["donnees"]["biensImmobiliers"]] == [
        "Atelier de Martine", "Maison",
    ]


def test_seule_dans_son_foyer_elle_le_quitte_en_s_archivant(
    session: SessionSql, client: TestClient
) -> None:
    """Un membre invisible compterait encore dans le plafond de deux
    (`foyer_complet`) : l'archivée ne reste dans aucun foyer."""
    personne, _ = _avec_trace(session, "Vidal", "Sylvie")
    make_foyer(session, personne)
    session.commit()

    _supprimer(client, personne.id)

    session.expire_all()
    assert session.get(Personne, personne.id).foyer_id is None


def test_les_refus_actionnables_tiennent_aussi_pour_l_archivage(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant, _ = _avec_trace(session, "Lambert", "Pascal")
    creation = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Bellerive Gestion"}
    )
    assert creation.status_code == 201, creation.text

    r = client.delete(f"/api/v1/personnes/{dirigeant.id}")

    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "dirige_une_societe"
    session.expire_all()
    assert session.get(Personne, dirigeant.id).archivee_le is None


def _correspondance(session: SessionSql, personne: Personne, statut: str, id_registre: int) -> None:
    session.add(
        CriblageCorrespondance(
            personne_id=personne.id,
            id_registre=id_registre,
            nom_registre=f"{personne.nom} {personne.prenom}",
            source="nom",
            publication_le=aujourdhui_paris(),
            statut=statut,
            motif=None if statut == "a_lever" else "Date de naissance différente.",
        )
    )
    session.commit()


@pytest.mark.parametrize("nature", ["physique", "morale"])
def test_une_correspondance_aux_gels_a_lever_refuse_l_archivage(
    session: SessionSql, client: TestClient, nature: str
) -> None:
    """Tant qu'une correspondance au registre
    des gels reste à lever, la fiche ne s'archive pas. Archivée, elle sortirait
    de la conformité, et plus personne ne pourrait lever le doute. L'aperçu
    le dit d'avance (bouton grisé), le DELETE refuse pareil."""
    personne, _ = _avec_trace(session, "Tessier", "Jacques")
    personne.nature = nature
    _correspondance(session, personne, "a_lever", 999_911)

    apercu = client.get(f"/api/v1/personnes/{personne.id}/suppression")
    assert apercu.status_code == 200, apercu.text
    refus = apercu.json()["refus"]
    assert refus is not None
    assert refus["code"] == "gel_a_lever"
    assert "registre des gels" in refus["message"]
    assert "Conformité client" in refus["message"]

    r = client.delete(f"/api/v1/personnes/{personne.id}")

    assert r.status_code == 409, r.text
    assert r.json()["erreur"]["code"] == "gel_a_lever"
    session.expire_all()
    assert session.get(Personne, personne.id).archivee_le is None


def test_le_gel_a_lever_passe_avant_les_autres_refus(
    session: SessionSql, client: TestClient
) -> None:
    """Ordre documenté : le gel d'abord, puis `dirige_une_societe`."""
    dirigeant, _ = _avec_trace(session, "Tessier", "Jacques")
    creation = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Bellerive Gestion"}
    )
    assert creation.status_code == 201, creation.text
    _correspondance(session, dirigeant, "a_lever", 999_914)

    assert client.get(f"/api/v1/personnes/{dirigeant.id}/suppression").json()["refus"]["code"] == "gel_a_lever"
    r = client.delete(f"/api/v1/personnes/{dirigeant.id}")
    assert r.status_code == 409
    assert r.json()["erreur"]["code"] == "gel_a_lever"


def test_une_correspondance_levee_ou_retenue_ne_refuse_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Seul « à lever » attend un geste : une correspondance statuée par un
    humain ne bloque rien (la retenue se conserve, la fiche s'archive)."""
    personne, _ = _avec_trace(session, "Tessier", "Jacques")
    _correspondance(session, personne, "levee", 999_912)
    _correspondance(session, personne, "retenue", 999_913)

    assert client.get(f"/api/v1/personnes/{personne.id}/suppression").json()["refus"] is None
    _supprimer(client, personne.id)

    session.expire_all()
    assert session.get(Personne, personne.id).archivee_le is not None


def test_un_lien_reste_ouvert_sur_une_fiche_archivee_ne_s_ouvre_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Seconde barrière : un lien qui aurait échappé à la révocation (posé
    après l'archivage, ou ancien format) ne rouvre pas une fiche archivée."""
    personne, _ = _avec_trace(session, "Boyer", "Jacques")
    session.commit()
    _supprimer(client, personne.id)
    _, jeton = lien_depot.creer_lien(session, personne.id, ID_UTILISATEUR_DEV)
    session.commit()

    for url in (f"/api/v1/depot/{jeton}", f"/api/v1/depot/{jeton}/questionnaire/connaissance"):
        r = client.get(url)
        assert r.status_code == 404, (url, r.text)
        assert r.json()["code"] == "lien_invalide"


def test_une_societe_archivee_ne_bloque_plus_son_dirigeant(
    session: SessionSql, client: TestClient
) -> None:
    """La société archivée ne reste pas comptée par
    `dirige_une_societe` (le dirigeant ne partirait plus jamais) ni listée sur
    sa fiche (lien vers un 404). Le dirigeant s'archive alors avec elle :
    le supprimer passerait `dirigeant_id` à NULL sur une société dont les
    traces se conservent."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()
    creation = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Bellerive Gestion"}
    )
    assert creation.status_code == 201, creation.text
    societe_id = uuid.UUID(creation.json()["personne_id"])
    _poser_document(session, societe_id)
    session.commit()
    _supprimer(client, societe_id)

    assert client.get(f"/api/v1/personnes/{dirigeant.id}/societes").json() == []
    apercu = client.get(f"/api/v1/personnes/{dirigeant.id}/suppression").json()
    assert apercu["refus"] is None
    assert apercu["mode"] == "archivage"
    assert apercu["conserves"] == {"societes_archivees": 1}

    _supprimer(client, dirigeant.id)

    session.expire_all()
    assert session.get(Personne, dirigeant.id).archivee_le is not None
    assert session.get(Personne, societe_id).dirigeant_id == dirigeant.id


def test_un_mail_pose_apres_l_archivage_ne_part_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Le geste annule les mails en attente ; un mail posé ensuite (cron,
    signature reçue) est rattrapé au déclencheur."""
    from app.envoyer_emails import _sans_objet

    personne, _ = _avec_trace(session, "Zeller", "Martin")
    _supprimer(client, personne.id)
    tardif = EmailProgramme(
        personne_id=personne.id, type="relance_signature", destinataire=personne.email,
        sujet="Votre signature", corps="Corps.", envoyer_le=datetime.now(timezone.utc),
    )
    session.add(tardif)
    session.flush()

    assert _sans_objet(session, tardif) is True


# --- Hors des outils -----------------------------------------------------------


def _present(client: TestClient, url: str, marque: str) -> bool:
    r = client.get(url)
    assert r.status_code == 200, (url, r.text)
    return marque in r.text


# --- L'aperçu ---------------------------------------------------------------


def test_l_apercu_d_une_fiche_sans_trace_dit_ce_qui_part(
    session: SessionSql, client: TestClient
) -> None:
    personne, opportunite = make_prospect_avec_opportunite(
        session, nom="Schmitt", prenom="Denis", etape="r1"
    )
    make_rendez_vous(session, opportunite)
    make_rendez_vous(session, opportunite, type="presentation")
    make_interaction(session, personne)
    session.commit()

    r = client.get(f"/api/v1/personnes/{personne.id}/suppression")

    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["mode"] == "suppression"
    assert corps["refus"] is None
    assert corps["conserves"] == {}
    assert corps["supprimes"]["rendez_vous"] == 2
    assert corps["supprimes"]["opportunites"] == 1
    assert corps["supprimes"]["interactions"] == 1
    # Les zéros ne s'annoncent pas.
    assert 0 not in corps["supprimes"].values()
    # L'aperçu n'a rien touché.
    session.expire_all()
    assert session.get(Personne, personne.id) is not None


def test_l_apercu_d_une_fiche_tracee_annonce_l_archivage(
    session: SessionSql, client: TestClient
) -> None:
    personne, _ = _avec_trace(session, "Zeller", "Martin")
    poser_controle_lcbft(client, personne.id)

    corps = client.get(f"/api/v1/personnes/{personne.id}/suppression").json()

    assert corps["mode"] == "archivage"
    assert corps["refus"] is None
    assert corps["conserves"] == {"documents": 1, "controles_lcbft": 1}
    assert corps["supprimes"] == {}


def test_l_apercu_dit_d_avance_le_refus_dirige_une_societe(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()
    assert client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes", json={"nom": "Bellerive Gestion"}
    ).status_code == 201

    corps = client.get(f"/api/v1/personnes/{dirigeant.id}/suppression").json()

    assert corps["refus"]["code"] == "dirige_une_societe"
    assert "Bellerive" in corps["refus"]["details"]["societes"]
    assert corps["refus"]["message"]


def test_l_apercu_dit_d_avance_le_refus_du_porteur_d_un_foyer_de_trois(
    session: SessionSql, client: TestClient
) -> None:
    porteur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    conjoint = make_personne(session, nom="Vasseur", prenom="Pierre")
    tiers = make_personne(session, nom="Vidal", prenom="Sylvie")
    make_foyer(session, porteur, conjoint, tiers)
    make_fiche_patrimoniale(session, porteur, {"liquidites": "800000"})
    session.commit()

    corps = client.get(f"/api/v1/personnes/{porteur.id}/suppression").json()

    assert corps["refus"]["code"] == "porte_le_bilan_du_foyer"
    # L'aperçu ne sépare rien.
    session.expire_all()
    assert session.get(Personne, conjoint.id).foyer_id is not None


def test_l_apercu_d_un_membre_d_un_foyer_de_deux_ne_refuse_pas(
    session: SessionSql, client: TestClient
) -> None:
    jules = make_personne(session, nom="Gauthier", prenom="Jules")
    martine = make_personne(session, nom="Sauvage", prenom="Martine")
    foyer = make_foyer(session, jules, martine)
    make_fiche_patrimoniale(session, jules, {"liquidites": "1000"})
    session.commit()

    corps = client.get(f"/api/v1/personnes/{jules.id}/suppression").json()

    assert corps["refus"] is None
    session.expire_all()
    assert session.get(Personne, martine.id).foyer_id == foyer.id


def test_l_apercu_d_une_fiche_archivee_est_introuvable(
    session: SessionSql, client: TestClient
) -> None:
    personne, _ = _avec_trace(session, "Zeller", "Martin")
    _supprimer(client, personne.id)

    assert client.get(f"/api/v1/personnes/{personne.id}/suppression").status_code == 404


# --- Les passages automatiques ------------------------------------------------


def test_le_recriblage_de_nuit_saute_l_archivee(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    from app import rafraichir_gels_avoirs
    from app.services import criblage

    personne, _ = _avec_trace(session, "Zeller", "Martin")
    suivie, _ = make_prospect_avec_opportunite(session, nom="Schmitt", prenom="Denis")
    session.commit()
    _supprimer(client, personne.id)
    vus: list[uuid.UUID] = []
    monkeypatch.setattr(criblage, "cribler", lambda _s, p: vus.append(p.id))

    rafraichir_gels_avoirs._recribler(session)

    assert vus, "le recriblage doit avoir balayé le portefeuille"
    assert personne.id not in vus
    assert suivie.id in vus


def test_la_regle_des_trois_mois_ne_remet_pas_l_archivee_au_pot(
    session: SessionSql, client: TestClient
) -> None:
    from app.services import pot_commun

    lead = make_personne(session, statut="lead", nom="Yvart", prenom="Dominique")
    lead.statut_lead = "a_rappeler"
    lead.date_relance = aujourdhui_paris() + timedelta(days=200)
    session.add(
        CriblageCorrespondance(
            personne_id=lead.id, id_registre=999_905, nom_registre="YVART Dominique",
            source="nom", publication_le=aujourdhui_paris(), statut="retenue",
            motif="Même date de naissance que la personne inscrite.",
        )
    )
    session.commit()
    _supprimer(client, lead.id)

    pot_commun.appliquer_regle_des_trois_mois(session, [lead.cabinet_id], aujourdhui_paris())

    session.expire_all()
    assert session.get(Personne, lead.id).conseiller_id == ID_UTILISATEUR_DEV


