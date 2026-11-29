"""Tests du journal unifié d'une personne."""

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.depot import LienDepot
from app.models.emails import EmailProgramme
from app.models.reglementaire import PieceDossier
from app.models.verdicts import VerdictPiece
from tests.socle import ID_UTILISATEUR_DEV
from tests.factories import (
    make_cabinet,
    make_interaction,
    make_personne,
    make_prospect_avec_opportunite,
    make_rendez_vous,
)


def _piece(
    session: SessionSql,
    personne: Personne,
    *,
    type: str = "piece_identite",
    type_piece: str | None = None,
    nom_fichier: str = "cni.pdf",
    deposee_par_client: bool = False,
    televerse_par: uuid.UUID | None = ID_UTILISATEUR_DEV,
    televerse_le: datetime | None = None,
    supprime_le: datetime | None = None,
) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne.id,
        type=type,
        type_piece=type_piece,
        nom_fichier=nom_fichier,
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=1024,
        mime="application/pdf",
        deposee_par_client=deposee_par_client,
        televerse_par=None if deposee_par_client else televerse_par,
        supprime_le=supprime_le,
    )
    session.add(piece)
    session.flush()
    if televerse_le is not None:
        piece.televerse_le = televerse_le
        session.flush()
    return piece


def _lien_depot(
    session: SessionSql,
    personne: Personne,
    *,
    cree_le: datetime | None = None,
    revoque_le: datetime | None = None,
) -> LienDepot:
    lien = LienDepot(
        personne_id=personne.id,
        jeton_empreinte=uuid.uuid4().hex,
        cree_par=ID_UTILISATEUR_DEV,
        expire_le=datetime.now(timezone.utc) + timedelta(days=60),
        revoque_le=revoque_le,
    )
    session.add(lien)
    session.flush()
    if cree_le is not None:
        lien.cree_le = cree_le
        session.flush()
    return lien


def _mail(
    session: SessionSql,
    personne: Personne,
    *,
    type: str = "confirmation_rdv",
    sujet: str = "Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
    corps: str = "Corps de test",
    statut: str = "envoye",
    envoyer_le: datetime | None = None,
    envoye_le: datetime | None = None,
    expediteur_id: uuid.UUID | None = ID_UTILISATEUR_DEV,
) -> EmailProgramme:
    mail = EmailProgramme(
        personne_id=personne.id,
        type=type,
        destinataire=personne.email,
        sujet=sujet,
        corps=corps,
        envoyer_le=envoyer_le or datetime.now(timezone.utc),
        statut=statut,
        envoye_le=envoye_le,
        expediteur_id=expediteur_id,
    )
    session.add(mail)
    session.flush()
    return mail


def _verdict(
    session: SessionSql,
    piece: PieceDossier,
    *,
    gravite: str = "bloquant",
    code: str = "cni_expiree",
    texte_cgp: str = "Carte d'identité expirée le 14/02/2020.",
) -> VerdictPiece:
    verdict = VerdictPiece(
        piece_id=piece.id,
        personne_id=piece.personne_id,
        code=code,
        gravite=gravite,
        texte_cgp=texte_cgp,
    )
    session.add(verdict)
    session.flush()
    return verdict


def test_journal_type_interaction(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    make_interaction(session, personne, texte="Rappelé, ne décroche pas.")
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["total"] == 1
    entree = corps["elements"][0]
    assert entree["type"] == "interaction"
    assert entree["libelle"] == "Rappelé, ne décroche pas."
    assert entree["auteur"] is not None


def test_journal_type_rdv(client: TestClient, session: SessionSql) -> None:
    personne, opportunite = make_prospect_avec_opportunite(session)
    make_rendez_vous(session, opportunite, type="strategie", statut="planifie")
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    entree = reponse.json()["elements"][0]
    assert entree["type"] == "rdv"
    assert "Stratégie d'investissement" in entree["libelle"]
    assert "planifié" in entree["libelle"]


def test_journal_relance_annulee(client: TestClient, session: SessionSql) -> None:
    """La relance refermée par la reprise reste dans le carnet de bord :
    c'est la seule trace que le prospect a été mis en pause pour cette date. Le
    libellé dit qu'elle n'a pas eu lieu, personne ne la lit comme un appel à
    passer."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    make_rendez_vous(session, opportunite, type="appel", statut="annule")
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    entree = reponse.json()["elements"][0]
    assert entree["libelle"] == "Appel (annulé)"


def test_journal_type_piece_deposee(client: TestClient, session: SessionSql) -> None:
    """Le dépôt d'une pièce par le CGP : le carnet de bord dit ce qui
    est arrivé au dossier, avec le nom du fichier reçu."""
    personne, _ = make_prospect_avec_opportunite(session)
    _piece(session, personne, type="piece_identite", nom_fichier="cni-recto.pdf")
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    entree = reponse.json()["elements"][0]
    assert entree["type"] == "piece_deposee"
    assert entree["libelle"] == "Pièce déposée : Pièce d'identité (cni-recto.pdf)"
    assert entree["auteur"] is not None


def test_journal_piece_du_portail_a_pour_auteur_le_client(
    client: TestClient, session: SessionSql
) -> None:
    """Une pièce arrivée par le portail n'a pas de téléverseur en base
    (le client n'a pas de compte), `deposee_par_client` la distingue."""
    personne, _ = make_prospect_avec_opportunite(session)
    _piece(session, personne, deposee_par_client=True)
    entree = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"][0]
    assert entree["auteur"] == "le client"


def test_journal_piece_typee_prend_le_libelle_du_referentiel(
    client: TestClient, session: SessionSql
) -> None:
    """`type_piece` (référentiel des pièces) est plus fin que l'enum CGP :
    c'est lui qui nomme la pièce quand il est posé."""
    personne, _ = make_prospect_avec_opportunite(session)
    _piece(session, personne, type="autre", type_piece="releve_bancaire")
    entree = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"][0]
    assert entree["libelle"].startswith("Pièce déposée : Relevé bancaire (")


def test_journal_piece_supprimee_reste_au_journal(
    client: TestClient, session: SessionSql
) -> None:
    """Soft delete : la pièce sort du dossier, pas de l'histoire.
    Le dépôt a eu lieu, le carnet de bord le garde."""
    personne, _ = make_prospect_avec_opportunite(session)
    _piece(session, personne, supprime_le=datetime.now(timezone.utc))
    corps = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    assert corps["total"] == 1
    assert corps["elements"][0]["type"] == "piece_deposee"


def test_journal_type_verdict_piece(client: TestClient, session: SessionSql) -> None:
    """Un document rejeté doit se voir dans le carnet de bord."""
    personne, _ = make_prospect_avec_opportunite(session)
    piece = _piece(session, personne)
    _verdict(session, piece, texte_cgp="Carte d'identité expirée le 14/02/2020.")
    entrees = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"]
    refus = [e for e in entrees if e["type"] == "verdict_piece"]
    assert len(refus) == 1
    assert refus[0]["libelle"] == "Pièce refusée : Carte d'identité expirée le 14/02/2020."
    assert refus[0]["auteur"] is None


def test_journal_verdict_non_bloquant_absent(
    client: TestClient, session: SessionSql
) -> None:
    """Un avertissement appelle l'arbitrage du CGP, il ne refuse rien : il
    n'a pas sa ligne dans le carnet de bord."""
    personne, _ = make_prospect_avec_opportunite(session)
    piece = _piece(session, personne)
    _verdict(session, piece, gravite="avertissement", code="identite_divergente")
    corps = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    assert corps["total"] == 1
    assert corps["elements"][0]["type"] == "piece_deposee"


def test_journal_refus_se_lit_au_dessus_du_depot(
    client: TestClient, session: SessionSql
) -> None:
    """Le verdict suit le dépôt qu'il juge : en lecture antichronologique il
    se lit juste au-dessus, même quand la pièce est contrôlée dans la foulée."""
    personne, _ = make_prospect_avec_opportunite(session)
    piece = _piece(session, personne)
    _verdict(session, piece)
    types = [
        e["type"]
        for e in client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"]
    ]
    assert types == ["verdict_piece", "piece_deposee"]


def test_journal_type_email_envoye(client: TestClient, session: SessionSql) -> None:
    """Les mails automatiques partis au prospect, avec leur type nommé
    en clair et leur objet."""
    personne, _ = make_prospect_avec_opportunite(session)
    _mail(
        session, personne, type="confirmation_rdv",
        sujet="Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
        envoye_le=datetime(2026, 8, 12, 9, 0, tzinfo=timezone.utc),
    )
    entree = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"][0]
    assert entree["type"] == "email_envoye"
    assert entree["libelle"] == (
        "Mail envoyé · Confirmation de rendez-vous : "
        "Anne CHEVALIER et Marie DUPONT - Bilan patrimonial"
    )
    assert entree["auteur"] is not None
    assert entree["date"] == "2026-08-12T09:00:00Z"


def test_journal_mail_en_attente_absent(
    client: TestClient, session: SessionSql
) -> None:
    """Le carnet de bord dit ce qui s'est passé, pas ce qui était prévu : un
    mail programmé non parti n'a rien à y faire."""
    personne, _ = make_prospect_avec_opportunite(session)
    _mail(session, personne, statut="en_attente")
    assert client.get(f"/api/v1/personnes/{personne.id}/journal").json()["total"] == 0


def test_journal_mail_annule_absent(client: TestClient, session: SessionSql) -> None:
    """Un mail annulé au dernier moment (dossier complété entre la
    programmation et l'échéance) n'est jamais parti."""
    personne, _ = make_prospect_avec_opportunite(session)
    _mail(session, personne, statut="annule")
    assert client.get(f"/api/v1/personnes/{personne.id}/journal").json()["total"] == 0


def test_journal_mail_sans_date_envoi_retombe_sur_l_echeance(
    client: TestClient, session: SessionSql
) -> None:
    """`envoye_le` date de la migration 0056 : une ligne `envoye` plus
    ancienne n'en a pas, l'échéance est alors la meilleure approximation."""
    personne, _ = make_prospect_avec_opportunite(session)
    _mail(
        session, personne, envoye_le=None,
        envoyer_le=datetime(2026, 7, 1, 8, 0, tzinfo=timezone.utc),
    )
    entree = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"][0]
    assert entree["date"] == "2026-07-01T08:00:00Z"


def test_journal_nomme_les_six_types_de_mail(
    client: TestClient, session: SessionSql
) -> None:
    """Les mails automatiques se lisent sans décoder un code, la relance
    envoyée d'un clic par le conseiller comprise : sans son libellé, sa
    ligne sortirait au code brut."""
    personne, _ = make_prospect_avec_opportunite(session)
    for type_mail in ("confirmation_rdv", "rappel_veille", "relance_pieces",
                      "relance_apres_rdv", "relance_pieces_manuelle",
                      "mail_manuel"):
        _mail(session, personne, type=type_mail)
    libelles = [
        e["libelle"]
        for e in client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"]
    ]
    assert sorted(libelle.split(" : ")[0] for libelle in libelles) == [
        "Mail envoyé · Confirmation de rendez-vous",
        "Mail envoyé · Mail écrit par le conseiller",
        "Mail envoyé · Rappel de la veille",
        "Mail envoyé · Relance après rendez-vous",
        "Mail envoyé · Relance de pièces",
        "Mail envoyé · Relance de pièces (envoyée par le conseiller)",
    ]


def test_journal_type_lien_depot(client: TestClient, session: SessionSql) -> None:
    """Le lien ouvert pour le client est le point de départ de
    l'attente des pièces, celui qui dit s'il faut relancer.

    « Créé » et non « envoyé » : « Copier le lien » crée un lien sans
    qu'aucun mail parte, et le journal affirmerait un envoi jamais fait. Un
    mail qui l'annonce a sa propre ligne (« Mail envoyé · … ») : armer n'est
    pas envoyer."""
    personne, _ = make_prospect_avec_opportunite(session)
    _lien_depot(session, personne)
    entree = client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"][0]
    assert entree["type"] == "lien_depot"
    assert entree["libelle"] == "Lien de dépôt créé"
    assert entree["auteur"] is not None


def test_journal_lien_remplace_garde_sa_ligne(
    client: TestClient, session: SessionSql
) -> None:
    """Un seul lien vivant par personne : le renouveler révoque le précédent.
    Les deux envois ont eu lieu, les deux se lisent."""
    personne, _ = make_prospect_avec_opportunite(session)
    _lien_depot(
        session, personne,
        cree_le=datetime(2026, 7, 1, tzinfo=timezone.utc),
        revoque_le=datetime(2026, 8, 1, tzinfo=timezone.utc),
    )
    _lien_depot(session, personne, cree_le=datetime(2026, 8, 1, tzinfo=timezone.utc))
    corps = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    assert corps["total"] == 2
    assert [e["type"] for e in corps["elements"]] == ["lien_depot", "lien_depot"]


def test_journal_carnet_de_bord_complet_dans_l_ordre(
    client: TestClient, session: SessionSql
) -> None:
    """Le carnet de bord d'un prospect, toutes sources mêlées : l'ordre
    antichronologique global tient d'une source à l'autre."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    make_interaction(
        session, personne, texte="Premier contact.",
        date=datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc),
    )
    _lien_depot(session, personne, cree_le=datetime(2026, 6, 2, 10, 0, tzinfo=timezone.utc))
    _mail(
        session, personne, type="relance_pieces",
        envoye_le=datetime(2026, 6, 3, 10, 0, tzinfo=timezone.utc),
    )
    _piece(
        session, personne, deposee_par_client=True,
        televerse_le=datetime(2026, 6, 4, 10, 0, tzinfo=timezone.utc),
    )
    make_rendez_vous(session, opportunite, date_prevue=date(2026, 6, 5))
    types = [
        e["type"]
        for e in client.get(f"/api/v1/personnes/{personne.id}/journal").json()["elements"]
    ]
    assert types == [
        "rdv", "piece_deposee", "email_envoye", "lien_depot", "interaction",
    ]


def test_journal_pagination_toutes_sources(
    client: TestClient, session: SessionSql
) -> None:
    """La pagination compte le flux fusionné, pas une source."""
    personne, _ = make_prospect_avec_opportunite(session)
    make_interaction(session, personne, date=datetime(2026, 6, 1, tzinfo=timezone.utc))
    _lien_depot(session, personne, cree_le=datetime(2026, 6, 2, tzinfo=timezone.utc))
    _mail(session, personne, envoye_le=datetime(2026, 6, 3, tzinfo=timezone.utc))
    _piece(session, personne, televerse_le=datetime(2026, 6, 4, tzinfo=timezone.utc))
    corps = client.get(f"/api/v1/personnes/{personne.id}/journal?par_page=2&page=2").json()
    assert corps["total"] == 4
    assert [e["type"] for e in corps["elements"]] == ["lien_depot", "interaction"]


def test_journal_tri_antichronologique(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    make_interaction(
        session, personne, texte="Ancien", date=datetime(2026, 1, 1, tzinfo=timezone.utc)
    )
    make_interaction(
        session, personne, texte="Recent", date=datetime(2026, 6, 1, tzinfo=timezone.utc)
    )
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    libelles = [e["libelle"] for e in reponse.json()["elements"]]
    assert libelles == ["Recent", "Ancien"]


def test_journal_pagination(client: TestClient, session: SessionSql) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    for i in range(3):
        make_interaction(session, personne, texte=f"Commentaire {i}")
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal?par_page=2&page=1")
    corps = reponse.json()
    assert corps["total"] == 3
    assert len(corps["elements"]) == 2
    assert corps["page"] == 1
    assert corps["par_page"] == 2


def test_journal_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    personne = make_personne(session, cabinet_id=autre_cabinet.id)
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


# ─── Détail d'un mail du journal ───


def test_detail_mail_rend_objet_et_corps(
    client: TestClient, session: SessionSql
) -> None:
    """Un clic sur le mail en montre le détail. Le corps servi est celui qui
    est parti, intégralement."""
    personne, _ = make_prospect_avec_opportunite(session)
    corps = "Bonjour Anne,\n\nVoici les documents à préparer.\n\nBien à vous."
    mail = _mail(
        session, personne,
        sujet="Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
        corps=corps,
    )
    reponse = client.get(
        f"/api/v1/personnes/{personne.id}/journal/mails/{mail.id}"
    )
    assert reponse.status_code == 200
    assert reponse.json() == {
        "id": str(mail.id),
        "sujet": "Anne CHEVALIER et Marie DUPONT - Bilan patrimonial",
        "corps": corps,
        "destinataire": personne.email,
    }


def test_detail_mail_dun_autre_dossier_404(
    client: TestClient, session: SessionSql
) -> None:
    """Garde de discrétion : le mail servi est celui du DOSSIER CONSULTÉ.
    L'identifiant du mail seul n'ouvre rien, il est recoupé avec la personne
    de l'URL."""
    personne, _ = make_prospect_avec_opportunite(session)
    autre, _ = make_prospect_avec_opportunite(session)
    mail_autre = _mail(session, autre)
    reponse = client.get(
        f"/api/v1/personnes/{personne.id}/journal/mails/{mail_autre.id}"
    )
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_detail_mail_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre_cabinet = make_cabinet(session)
    personne = make_personne(session, cabinet_id=autre_cabinet.id)
    mail = _mail(session, personne)
    reponse = client.get(
        f"/api/v1/personnes/{personne.id}/journal/mails/{mail.id}"
    )
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"


def test_detail_mail_non_parti_404(client: TestClient, session: SessionSql) -> None:
    """Le détail explique une ligne du carnet de bord : ce que le journal ne
    montre pas (en_attente, annule), il ne l'ouvre pas non plus."""
    personne, _ = make_prospect_avec_opportunite(session)
    programme = _mail(session, personne, statut="en_attente")
    annule = _mail(session, personne, statut="annule")
    for mail in (programme, annule):
        reponse = client.get(
            f"/api/v1/personnes/{personne.id}/journal/mails/{mail.id}"
        )
        assert reponse.status_code == 404


def test_detail_mail_manuel_lisible(client: TestClient, session: SessionSql) -> None:
    """Le mail écrit par le conseiller est tracé dans la MÊME table,
    corps compris. C'est le cas qui motive la demande (contrôler ce qu'un
    conseiller a écrit), il ne demande aucun stockage de plus."""
    personne, _ = make_prospect_avec_opportunite(session)
    mail = _mail(
        session, personne, type="mail_manuel",
        sujet="Suite à notre échange",
        corps="Bonjour,\n\nJe vous joins le lien de dépôt.\n\nCordialement.",
    )
    corps = client.get(
        f"/api/v1/personnes/{personne.id}/journal/mails/{mail.id}"
    ).json()
    assert corps["corps"].startswith("Bonjour,")
    assert corps["sujet"] == "Suite à notre échange"


def test_le_journal_dit_l_etape_du_rendez_vous(
    session: SessionSql, client: TestClient
) -> None:
    """Les rendez-vous disent leur étape (R-1, R0, R1, R2). Trois lignes qui
    se suivent - Présentation, Bilan, Stratégie - ne diraient pas où en est
    le prospect, alors que tout le reste de l'outil parle en R."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    make_rendez_vous(
        session, opportunite, type="bilan_patrimonial",
        date_prevue=date(2026, 8, 24), statut="honore",
    )

    entrees = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    libelles = [e["libelle"] for e in entrees["elements"]]

    assert "Rendez-vous R0 · Bilan patrimonial (honoré)" in libelles


def test_un_rendez_vous_hors_pipe_n_a_pas_d_etape(
    session: SessionSql, client: TestClient
) -> None:
    """Un appel n'entre jamais dans la logique du pipe. Lui coller
    un R serait inventer une étape qu'il n'a pas."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    make_rendez_vous(
        session, opportunite, type="appel",
        date_prevue=date(2026, 8, 24), statut="honore",
    )

    entrees = client.get(f"/api/v1/personnes/{personne.id}/journal").json()
    libelles = [e["libelle"] for e in entrees["elements"]]

    assert "Appel (honoré)" in libelles


def test_export_csv_du_journal_entier(client: TestClient, session: SessionSql) -> None:
    """Le journal s'exporte en cas de contrôle, en
    entier (pas la page affichée), avec la date de Paris."""
    personne, opportunite = make_prospect_avec_opportunite(session)
    for numero in range(30):
        make_interaction(session, personne, texte=f"Note {numero}; avec point-virgule")
    make_rendez_vous(session, opportunite, date_prevue=date(2026, 9, 15))
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal/export")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/csv")
    disposition = reponse.headers["content-disposition"]
    assert "journal-" in disposition and ".csv" in disposition
    texte = reponse.content.decode("utf-8")
    assert texte.startswith("﻿Date;Heure;Type;Libellé;Auteur\r\n")
    lignes = texte.lstrip("﻿").strip().split("\r\n")
    assert len(lignes) == 1 + 31
    assert '"Note 0; avec point-virgule"' in texte
    # Un rendez-vous est daté au jour : il s'exporte sans heure.
    rendez_vous = next(ligne for ligne in lignes if ";Rendez-vous;" in ligne)
    assert rendez_vous.startswith("15/09/2026;;Rendez-vous;")


def test_export_du_journal_hors_perimetre_404(client: TestClient, session: SessionSql) -> None:
    autre_cabinet = make_cabinet(session)
    personne = make_personne(session, cabinet_id=autre_cabinet.id)
    reponse = client.get(f"/api/v1/personnes/{personne.id}/journal/export")
    assert reponse.status_code == 404


def test_export_du_journal_neutralise_les_formules(
    client: TestClient, session: SessionSql
) -> None:
    personne, _ = make_prospect_avec_opportunite(session)
    make_interaction(session, personne, texte='=HYPERLINK("http://x")')
    texte = client.get(f"/api/v1/personnes/{personne.id}/journal/export").content.decode()
    assert "'=HYPERLINK" in texte
