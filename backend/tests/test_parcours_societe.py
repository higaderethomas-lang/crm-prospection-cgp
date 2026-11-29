"""Parcours de la fiche prospect personne morale, joué de bout en bout.

Chaque endpoint a ses tests unitaires (`test_personne_morale.py`,
`test_beneficiaires_effectifs.py`).
Ce qu'aucun d'eux ne tient : que la SUITE des gestes s'enchaîne, dans
l'ordre, sur les mêmes objets. Un test unitaire prend son endpoint isolé, il
ne prouve rien de l'enchaînement.

UN SEUL SCÉNARIO ORDONNÉ, pas huit tests indépendants : l'intérêt est dans
la succession. Chaque étape est commentée et porte des assertions qui
nomment le geste du parcours qu'elle vérifie, pour qu'un échec dise lequel a
cassé.

Roster fictif fermé, repris de `test_beneficiaires_effectifs.py` : Pascal
Lambert (dirigeant), Bellerive Gestion (société), Patrick Fabre (bénéficiaire
créé de zéro) et Géraldine Vasseur (bénéficiaire rattachée).

Ce test ne remplace pas la vérification humaine à l'écran (rendu, navigation,
libellés) : il prouve seulement que l'API enchaîne les gestes sans casser.
"""

import uuid

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Opportunite, Personne
from app.services import bilan_foyer
from tests.factories import make_interaction, make_personne
from tests.test_beneficiaires_effectifs import _creer_be, _rattacher


def test_le_parcours_societe_s_enchaine_de_bout_en_bout(
    session: SessionSql, client: TestClient
) -> None:
    # --- 1. Créer une société depuis l'audit de son dirigeant --------------
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()

    creation_societe = client.post(
        f"/api/v1/personnes/{dirigeant.id}/societes",
        json={"nom": "Bellerive Gestion"},
    )
    assert creation_societe.status_code == 201, (
        f"1. création de la société depuis l'audit du dirigeant : "
        f"{creation_societe.text}"
    )
    societe_id = uuid.UUID(creation_societe.json()["personne_id"])
    societe = session.get(Personne, societe_id)

    assert societe.nature == "morale", "1. la société doit naître MORALE"
    assert societe.statut == "prospect", "1. la société doit naître PROSPECT"
    assert (
        session.execute(
            sa.select(sa.func.count())
            .select_from(Opportunite)
            .where(Opportunite.personne_id == societe.id)
        ).scalar_one()
        == 0
    ), "1. la société ne doit ouvrir AUCUNE opportunité à sa création"
    assert societe.cabinet_id == dirigeant.cabinet_id, (
        "1. la société doit porter le cabinet du dirigeant"
    )
    assert societe.conseiller_id == dirigeant.conseiller_id, (
        "1. la société doit porter le conseiller du dirigeant"
    )
    beneficiaires_a_la_naissance = client.get(
        f"/api/v1/personnes/{societe.id}/beneficiaires"
    ).json()
    assert [b["personne_id"] for b in beneficiaires_a_la_naissance] == [
        str(dirigeant.id)
    ], (
        "1. la liste des bénéficiaires effectifs ne doit jamais être vide : "
        f"le dirigeant y est déjà : {beneficiaires_a_la_naissance}"
    )
    assert beneficiaires_a_la_naissance[0]["nom"] == dirigeant.nom, (
        "1. son identité se lit à la source, sur la fiche du dirigeant"
    )

    # --- 2. La liaison va dans les deux sens --------------------------------
    assert societe.dirigeant_id == dirigeant.id, (
        "2. la société doit nommer son dirigeant"
    )
    societes_du_dirigeant = client.get(
        f"/api/v1/personnes/{dirigeant.id}/societes"
    ).json()
    assert [s["id"] for s in societes_du_dirigeant] == [str(societe.id)], (
        "2. le dirigeant doit retrouver sa société"
    )

    # --- 3. Le journal et les rendez-vous de la société sont les SIENS, pas
    # ceux du dirigeant, et réciproquement. C'est la raison d'être du choix
    # « une personne, pas une table » : deux fiches distinctes doivent
    # rendre deux carnets de bord distincts, sur la même colonne de liaison.
    #
    # La société naît hors pipe (geste 1) : le seul chemin pour lui poser un
    # rendez-vous est le vrai geste produit qui l'y fait entrer, `entree-pipe` :
    # il ouvre l'opportunité et le rendez-vous en un seul appel, pas une
    # Opportunite bricolée en direct.
    entree_pipe_societe = client.post(
        f"/api/v1/prospects/{societe.id}/entree-pipe",
        json={"etape": "r1", "date_rdv": "2026-09-01"},
    )
    assert entree_pipe_societe.status_code == 200, (
        f"3. entrée en pipe de la société : {entree_pipe_societe.text}"
    )
    make_interaction(
        session, societe, texte="Relance de Bellerive Gestion sur le contrat cadre."
    )
    session.commit()

    entree_pipe_dirigeant = client.post(
        f"/api/v1/prospects/{dirigeant.id}/entree-pipe",
        json={"etape": "r0", "date_rdv": "2026-09-02"},
    )
    assert entree_pipe_dirigeant.status_code == 200, (
        f"3. entrée en pipe du dirigeant : {entree_pipe_dirigeant.text}"
    )
    make_interaction(
        session, dirigeant, texte="Appel personnel avec Pascal Lambert."
    )
    session.commit()

    journal_societe = client.get(f"/api/v1/personnes/{societe.id}/journal").json()
    assert journal_societe["total"] == 2, (
        "3. le journal de la société doit porter ses DEUX entrées "
        f"(interaction + rdv), pas celles du dirigeant : {journal_societe}"
    )
    libelles_societe = " | ".join(e["libelle"] for e in journal_societe["elements"])
    assert "Pascal Lambert" not in libelles_societe, (
        "3. le journal de la société ne doit PAS montrer l'entrée du dirigeant"
    )

    journal_dirigeant = client.get(f"/api/v1/personnes/{dirigeant.id}/journal").json()
    assert journal_dirigeant["total"] == 2, (
        "3. le journal du dirigeant doit porter ses DEUX entrées "
        f"(interaction + rdv), pas celles de la société : {journal_dirigeant}"
    )
    libelles_dirigeant = " | ".join(
        e["libelle"] for e in journal_dirigeant["elements"]
    )
    assert "Bellerive Gestion" not in libelles_dirigeant, (
        "3. le journal du dirigeant ne doit PAS montrer l'entrée de la société"
    )

    # --- 4. Ajouter deux bénéficiaires effectifs : un créé de zéro (avec
    # pays de naissance), un rattaché parmi les personnes existantes -------
    creation_fisher = _creer_be(
        client,
        societe.id,
        email="patrick.fabre@exemple.com",
        telephone="0601020304",
        date_naissance="1958-04-12",
        pays_naissance="Portugal",
        part_detenue=45,
    )
    assert creation_fisher.status_code == 201, (
        f"4. création du bénéficiaire Fabre : {creation_fisher.text}"
    )
    fisher_id = uuid.UUID(creation_fisher.json()["personne_id"])

    vasseur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()
    rattachement_weiss = _rattacher(
        client, societe.id, personne_id=str(vasseur.id), part_detenue=30
    )
    assert rattachement_weiss.status_code == 201, (
        f"4. rattachement de la bénéficiaire Vasseur : {rattachement_weiss.text}"
    )

    liste_beneficiaires = client.get(
        f"/api/v1/personnes/{societe.id}/beneficiaires"
    ).json()
    # Trois lignes et non deux : le dirigeant y est déjà, posé au geste 1.
    assert [b["nom"] for b in liste_beneficiaires] == [
        "FABRE", "LAMBERT", "VASSEUR",
    ], "4. la liste doit rendre les trois bénéficiaires, triés par nom"

    # --- 5. La fiche de Fabre existe et est hors pipe : prospect, aucune
    # opportunité, et son pays de naissance se lit sur SON écran ------------
    fabre = session.get(Personne, fisher_id)
    assert fabre.statut == "prospect", (
        "5. la fiche du bénéficiaire créé doit être PROSPECT"
    )
    assert (
        session.execute(
            sa.select(sa.func.count())
            .select_from(Opportunite)
            .where(Opportunite.personne_id == fabre.id)
        ).scalar_one()
        == 0
    ), "5. la fiche du bénéficiaire créé ne doit ouvrir AUCUNE opportunité"
    ecran_fisher = bilan_foyer.lire_bilan(session, None, fabre)
    assert ecran_fisher["personne1"]["lieuNaissance"] == "Portugal", (
        "5. le pays de naissance doit se lire sur l'ÉCRAN de Fabre "
        "(bilan_foyer.lire_bilan), pas sur la ligne brute"
    )

    # --- 6. Désigner le dirigeant comme signataire : être bénéficiaire
    # effectif et être signataire
    # restent deux qualités INDÉPENDANTES, l'une ne vaut pas l'autre --------
    dirigeant_dans_la_liste = next(
        b for b in liste_beneficiaires if b["nom"] == "LAMBERT"
    )
    assert dirigeant_dans_la_liste["est_signataire"] is False, (
        "6. précondition : le dirigeant est déjà bénéficiaire effectif, "
        "mais pas encore signataire"
    )
    designation_dirigeant = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(dirigeant.id)},
    )
    assert designation_dirigeant.status_code == 200, (
        f"6. désignation du dirigeant comme signataire : "
        f"{designation_dirigeant.text}"
    )
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id == dirigeant.id, (
        "6. le dirigeant doit être enregistré comme signataire"
    )

    # --- 7. Désigner un bénéficiaire à la place : un seul signataire, puis
    # le détacher : la désignation part avec lui, sa fiche reste debout -----
    designation_fisher = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(fisher_id)},
    )
    assert designation_fisher.status_code == 200, (
        f"7. désignation de Fabre comme signataire : {designation_fisher.text}"
    )
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id == fisher_id, (
        "7. Fabre doit remplacer le dirigeant comme signataire"
    )

    liste_apres_designation = client.get(
        f"/api/v1/personnes/{societe.id}/beneficiaires"
    ).json()
    signataires = [b for b in liste_apres_designation if b["est_signataire"]]
    assert [s["nom"] for s in signataires] == ["FABRE"], (
        "7. UN SEUL signataire à la fois, et c'est Fabre qui remplace le "
        f"dirigeant : {liste_apres_designation}"
    )

    # Le dirigeant, lui, ne se détache pas : la liste ne doit jamais tomber
    # à zéro bénéficiaire effectif. Le geste de détachement
    # qui suit vise donc un bénéficiaire ordinaire, Fabre, pas le dirigeant.
    beneficiaire_id_dirigeant = next(
        b["id"] for b in liste_apres_designation if b["nom"] == "LAMBERT"
    )
    refus_detachement_dirigeant = client.delete(
        f"/api/v1/beneficiaires/{beneficiaire_id_dirigeant}"
    )
    assert refus_detachement_dirigeant.status_code == 409, (
        "7. détacher le dirigeant doit être refusé : "
        f"{refus_detachement_dirigeant.text}"
    )
    assert client.get(
        f"/api/v1/personnes/{societe.id}/beneficiaires"
    ).json() == liste_apres_designation, (
        "7. le refus ne doit rien avoir changé à la liste"
    )

    beneficiaire_id_fisher = creation_fisher.json()["beneficiaire_id"]
    detachement_fisher = client.delete(
        f"/api/v1/beneficiaires/{beneficiaire_id_fisher}"
    )
    assert detachement_fisher.status_code == 204, (
        f"7. détachement de Fabre : {detachement_fisher.text}"
    )
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id is None, (
        "7. détacher le signataire doit EFFACER la désignation avec lui"
    )
    assert session.get(Personne, fisher_id) is not None, (
        "7. détacher la liaison ne doit PAS supprimer la fiche de Fabre"
    )

    # --- 8. L'autre sens : depuis la fiche du bénéficiaire restant (Vasseur),
    # elle retrouve la société -----------------------------------------------
    societes_de_weiss = client.get(
        f"/api/v1/personnes/{vasseur.id}/societes-beneficiaire"
    ).json()
    assert [s["nom"] for s in societes_de_weiss] == ["Bellerive Gestion"], (
        "8. Vasseur, restée bénéficiaire, doit retrouver sa société"
    )
