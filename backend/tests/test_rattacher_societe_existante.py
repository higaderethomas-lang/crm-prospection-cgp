"""Rattacher une personne à une société DÉJÀ dans l'outil."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import BeneficiaireEffectif, FichePatrimoniale, Personne
from app.services import bilan_foyer
from app.services.rapports import donnees_bilan
from tests.factories import make_cabinet, make_fiche_patrimoniale, make_foyer, make_personne


def _societe(session: SessionSql, dirigeant: Personne) -> Personne:
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id, conseiller_id=dirigeant.conseiller_id,
        statut="prospect", nature="morale", nom="Bellerive Gestion",
        dirigeant_id=dirigeant.id, societe_origine_id="ligne-1",
    )
    session.add(societe)
    session.flush()
    make_fiche_patrimoniale(session, dirigeant, {"societes": [{
        "id": "ligne-1", "nom": "Bellerive Gestion", "forme": "SAS",
        "valorisation": "1 000 000", "parts": "60", "attribution": "Commun",
    }]})
    return societe


def _rattacher(client: TestClient, personne: Personne, societe: Personne, **corps):
    return client.post(
        f"/api/v1/personnes/{personne.id}/societes/rattacher",
        json={"societe_id": str(societe.id), "role": "associe", "parts": "10", **corps},
    )


def test_la_ligne_relit_la_valorisation_de_la_societe(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)

    reponse = _rattacher(client, associe, societe, role="associe", parts="10")

    assert reponse.status_code == 201, reponse.text
    lignes = bilan_foyer.lire_bilan(session, utilisateur_dev, associe)["societes"]
    assert lignes[0]["societeFicheId"] == str(societe.id)
    assert lignes[0]["valorisation"] == "1 000 000"
    assert lignes[0]["forme"] == "SAS"
    assert lignes[0]["parts"] == "10"

    # Corrigée sur le bilan société, la valeur se lit chez l'associé.
    fiche = session.get(FichePatrimoniale, dirigeant.id)
    fiche.donnees = {"societes": [{**fiche.donnees["societes"][0], "valorisation": "2 000 000"}]}
    session.flush()
    assert bilan_foyer.lire_bilan(session, utilisateur_dev, associe)["societes"][0]["valorisation"] == "2 000 000"


def test_un_petit_associe_n_entre_pas_aux_beneficiaires_effectifs(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    assert _rattacher(client, associe, societe, parts="5").status_code == 201
    assert session.query(BeneficiaireEffectif).filter_by(
        societe_id=societe.id, personne_id=associe.id
    ).count() == 0


def test_au_dela_de_25_pct_il_y_entre(session: SessionSql, client: TestClient) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    assert _rattacher(client, associe, societe, parts="40").status_code == 201
    assert session.query(BeneficiaireEffectif).filter_by(
        societe_id=societe.id, personne_id=associe.id
    ).count() == 1


def test_on_ne_rattache_pas_deux_fois(session: SessionSql, client: TestClient) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    assert _rattacher(client, associe, societe).status_code == 201
    assert _rattacher(client, associe, societe).status_code == 409
    assert _rattacher(client, dirigeant, societe).status_code == 409


def test_la_recherche_propose_les_societes_du_perimetre(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    url = f"/api/v1/personnes/{associe.id}/societes-rattachables"
    assert [s["id"] for s in client.get(url, params={"q": "beller"}).json()] == [str(societe.id)]
    assert client.get(url, params={"q": "b"}).json() == []
    _rattacher(client, associe, societe)
    assert client.get(url, params={"q": "beller"}).json() == []
    # Sa propre société n'est pas à rattacher.
    autre = f"/api/v1/personnes/{dirigeant.id}/societes-rattachables"
    assert client.get(autre, params={"q": "beller"}).json() == []


def test_la_recherche_tient_un_perimetre_sans_restriction(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """Un administrateur n'a pas de liste de cabinets (`None`) : l'application
    réelle répondait 500 là où le compte de test en a une."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    monkeypatch.setattr(
        "app.routers.fiche_personne.perimetre_personnes", lambda *_: (None, None)
    )
    reponse = client.get(
        f"/api/v1/personnes/{associe.id}/societes-rattachables", params={"q": "beller"}
    )
    assert reponse.status_code == 200, reponse.text
    assert str(societe.id) in [ligne["id"] for ligne in reponse.json()]


def _ecrire_ligne(client: TestClient, personne: Personne, fiche_id: object) -> None:
    lu = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            "donnees": {"societes": [{"id": "x", "societeFicheId": str(fiche_id)}]},
            "updated_at": lu["updated_at"],
            "bilan_personne_id": lu["bilan_personne_id"],
        },
    )
    assert reponse.status_code == 200, reponse.text


def test_societe_fiche_id_ne_lit_pas_une_societe_d_un_autre_cabinet(
    session: SessionSql, client: TestClient
) -> None:
    """L'identifiant vient du client : sans borne, un PUT ouvrait la lecture
    d'une société hors périmètre."""
    autre = make_cabinet(session)
    dirigeant = make_personne(
        session, cabinet_id=autre.id, conseiller_id=None, nom="Lambert", prenom="Pascal"
    )
    societe = _societe(session, dirigeant)
    moi = make_personne(session, nom="Barbier", prenom="Lydie")

    _ecrire_ligne(client, moi, societe.id)

    lu = client.get(f"/api/v1/personnes/{moi.id}/fiche-patrimoniale").json()
    ligne = lu["donnees"]["societes"][0]
    assert "nom" not in ligne
    assert "valorisation" not in ligne


def test_societe_fiche_id_ne_lit_pas_une_personne_physique(
    session: SessionSql, client: TestClient
) -> None:
    cible = make_personne(session, nom="Lambert", prenom="Pascal")
    moi = make_personne(session, nom="Barbier", prenom="Lydie")

    _ecrire_ligne(client, moi, cible.id)

    lu = client.get(f"/api/v1/personnes/{moi.id}/fiche-patrimoniale").json()
    assert "nom" not in lu["donnees"]["societes"][0]


def test_on_ne_rattache_pas_a_une_societe_d_un_autre_cabinet(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """Un utilisateur de deux cabinets voit les deux périmètres : le rattachement
    exposerait pourtant la société au conseiller de la fiche."""
    autre = make_cabinet(session)
    dirigeant = make_personne(
        session, cabinet_id=autre.id, conseiller_id=None, nom="Lambert", prenom="Pascal"
    )
    societe = _societe(session, dirigeant)
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    monkeypatch.setattr(
        "app.routers.fiche_personne._societe_du_perimetre", lambda *_a, **_k: societe
    )

    reponse = _rattacher(client, associe, societe)

    assert reponse.status_code == 409
    assert "societes" not in bilan_foyer.lire_bilan(session, None, associe)


def test_la_recherche_ne_propose_pas_un_autre_cabinet(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    autre = make_cabinet(session)
    dirigeant = make_personne(
        session, cabinet_id=autre.id, conseiller_id=None, nom="Lambert", prenom="Pascal"
    )
    _societe(session, dirigeant)
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    monkeypatch.setattr(
        "app.routers.fiche_personne.perimetre_personnes", lambda *_: (None, None)
    )

    reponse = client.get(
        f"/api/v1/personnes/{associe.id}/societes-rattachables", params={"q": "beller"}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == []


def test_role_et_part_sont_obligatoires(session: SessionSql, client: TestClient) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    url = f"/api/v1/personnes/{associe.id}/societes/rattacher"

    assert client.post(url, json={"societe_id": str(societe.id)}).status_code == 422
    for parts in ("0", "150", "1000", "abc"):
        corps = {"societe_id": str(societe.id), "role": "associe", "parts": parts}
        assert client.post(url, json=corps).status_code == 422, parts


def test_le_role_dirigeant_ne_change_pas_le_dirigeant_de_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)

    assert _rattacher(client, associe, societe, role="dirigeant", parts="5").status_code == 201

    session.expire_all()
    assert session.get(Personne, societe.id).dirigeant_id == dirigeant.id
    assert session.query(BeneficiaireEffectif).filter_by(
        societe_id=societe.id, personne_id=associe.id
    ).count() == 1


def test_une_ligne_rattachee_sans_part_ne_vaut_pas_toute_la_societe() -> None:
    rattachee = {"societeFicheId": "x", "valorisation": "1 000 000", "parts": ""}
    assert donnees_bilan._quote_part_societe(rattachee) == 0.0
    assert donnees_bilan._quote_part_societe({**rattachee, "parts": "10"}) == 100000.0
    saisie = {"valorisation": "1 000 000", "parts": ""}
    assert donnees_bilan._quote_part_societe(saisie) == 1000000.0


def test_les_membres_gardent_leur_situation_en_quittant_le_foyer(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    premier = make_personne(session, nom="Lambert", prenom="Pascal")
    second = make_personne(session, nom="Barbier", prenom="Lydie")
    foyer = make_foyer(session)
    premier.foyer_id = second.foyer_id = foyer.id
    make_fiche_patrimoniale(session, premier, {
        "situationMatrimoniale": "marie", "enfants": [{"prenom": "Henri"}],
    })
    session.flush()

    assert client.delete(f"/api/v1/personnes/{second.id}/foyer").status_code == 204

    session.expire_all()
    for membre in (premier, second):
        lu = bilan_foyer.lire_bilan(session, utilisateur_dev, membre)
        assert lu["situationMatrimoniale"] == "marie"
        assert lu["enfants"] == [{"prenom": "Henri"}]


# --- Écrire à la source ---------------------------------------------------


def _ecrire(client: TestClient, societe: Personne, champs: dict):
    return client.patch(
        f"/api/v1/personnes/{societe.id}/audit-societe", json={"champs": champs}
    )


def test_une_saisie_chez_l_associe_s_ecrit_a_la_source(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """« Si je rattache une société à un client, je veux les mêmes champs » :
    la saisie part sur la ligne d'audit du dirigeant, et se lit partout."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    assert _rattacher(client, associe, societe).status_code == 201

    reponse = _ecrire(
        client, societe,
        {"activite": "Holding", "exercices": {"1": {"chiffreAffaires": "200 000"}}},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["dirigeant_id"] == str(dirigeant.id)
    source = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"][0]
    assert source["activite"] == "Holding"
    assert source["exercices"][1] == {"chiffreAffaires": "200 000"}
    # Le reste de la ligne d'audit ne bouge pas.
    assert source["valorisation"] == "1 000 000"
    assert source["parts"] == "60"
    # Et l'associé relit la même chose, sa part à lui intacte.
    chez_lui = bilan_foyer.lire_bilan(session, utilisateur_dev, associe)["societes"][0]
    assert chez_lui["activite"] == "Holding"
    assert chez_lui["exercices"][1] == {"chiffreAffaires": "200 000"}
    assert chez_lui["parts"] == "10"


def test_la_detention_reste_propre_au_detenteur(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    for champ in ("parts", "role", "detenuPar", "mandatExerce", "remontees", "nom"):
        reponse = _ecrire(client, societe, {champ: "x"})
        assert reponse.status_code == 422, champ
        assert reponse.json()["erreur"]["code"] == "champs_invalides"
    assert _ecrire(client, societe, {}).status_code == 422


def test_une_societe_sans_ligne_d_audit_409(session: SessionSql, client: TestClient) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    societe.societe_origine_id = "ligne-retiree"
    session.flush()
    reponse = _ecrire(client, societe, {"activite": "Holding"})
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "societe_sans_audit"


def test_une_societe_d_un_autre_cabinet_404(session: SessionSql, client: TestClient) -> None:
    autre = make_cabinet(session)
    dirigeant = make_personne(
        session, cabinet_id=autre.id, conseiller_id=None, nom="Lambert", prenom="Pascal"
    )
    societe = _societe(session, dirigeant)
    assert _ecrire(client, societe, {"activite": "Holding"}).status_code == 404


def test_une_case_d_exercice_ne_reecrit_pas_les_autres(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Le tableau entier, lu dix minutes plus tôt, ne doit pas effacer un
    exercice corrigé entre-temps sur le bilan société."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    fiche = session.get(FichePatrimoniale, dirigeant.id)
    fiche.donnees = {"societes": [{
        **fiche.donnees["societes"][0],
        "exercices": [{"chiffreAffaires": "100"}, {"chiffreAffaires": "90", "resultat": "9"}],
    }]}
    session.flush()

    assert _ecrire(
        client, societe, {"exercices": {"1": {"resultat": "12"}}}
    ).status_code == 200

    exercices = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"][0]["exercices"]
    assert exercices[0] == {"chiffreAffaires": "100"}
    assert exercices[1] == {"chiffreAffaires": "90", "resultat": "12"}
    assert len(exercices) == 4
    assert _ecrire(client, societe, {"exercices": {"4": {"resultat": "1"}}}).status_code == 422
    assert _ecrire(client, societe, {"exercices": "tout"}).status_code == 422


def test_une_source_vide_ne_masque_pas_la_fiche_du_detenteur(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Une ligne d'audit naît avec ses cases vides : relues telles quelles,
    elles recouvraient un SIRET lu sur une pièce de l'associé."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe(session, dirigeant)
    fiche = session.get(FichePatrimoniale, dirigeant.id)
    fiche.donnees = {"societes": [{**fiche.donnees["societes"][0], "siret": "", "exercices": [{}, {}]}]}
    make_fiche_patrimoniale(session, associe, {"societes": [{
        "id": "a1", "nom": "Bellerive Gestion", "societeFicheId": str(societe.id),
        "siret": "12345678900011", "parts": "10", "attribution": "Commun",
    }]})
    session.flush()

    ligne = bilan_foyer.lire_bilan(session, utilisateur_dev, associe)["societes"][0]
    assert ligne["siret"] == "12345678900011"
    assert ligne["forme"] == "SAS"


def _societe_sans_dirigeant(session: SessionSql) -> Personne:
    """Une société sans dirigeant ni ligne d'audit (fiches d'avant, données de
    démonstration) : rien ne la reliait plus à un bilan."""
    societe = make_personne(session, nom="Bellerive Gestion", prenom=None, nature="morale")
    session.flush()
    return societe


def test_un_dirigeant_rattache_une_societe_sans_dirigeant_et_en_devient_le_dirigeant(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """« Ajoutez cette société
    aux sociétés rattachées du dirigeant » était une impasse, le rattachement
    ne reliait pas la fiche société à son dirigeant. Rattachée en dirigeant,
    la société sans dirigeant le prend, et la ligne posée devient sa ligne
    d'audit (qualification, exercices, objectifs de l'entreprise)."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe_sans_dirigeant(session)

    reponse = _rattacher(client, dirigeant, societe, role="dirigeant", parts="60")

    assert reponse.status_code == 201, reponse.text
    session.refresh(societe)
    assert societe.dirigeant_id == dirigeant.id
    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert societe.societe_origine_id == ligne["id"]
    # Sa propre ligne d'audit : elle ne se relit pas ailleurs.
    assert "societeFicheId" not in ligne
    assert (ligne["nom"], ligne["role"], ligne["parts"]) == ("Bellerive Gestion", "dirigeant", "60")
    fiche = client.get(f"/api/v1/personnes/{societe.id}/fiche-patrimoniale").json()
    assert fiche["personne"]["dirigeant_id"] == str(dirigeant.id)
    assert fiche["personne"]["societe_origine_id"] == ligne["id"]
    assert [s["id"] for s in client.get(f"/api/v1/personnes/{dirigeant.id}/societes").json()] == [
        str(societe.id)
    ]


def test_un_associe_ne_devient_pas_dirigeant(session: SessionSql, client: TestClient) -> None:
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe_sans_dirigeant(session)

    assert _rattacher(client, associe, societe, role="associe", parts="10").status_code == 201

    session.refresh(societe)
    assert societe.dirigeant_id is None
    assert societe.societe_origine_id is None


def _ligne_audit(client: TestClient, societe: Personne):
    return client.post(f"/api/v1/societes/{societe.id}/ligne-audit")


def test_la_societe_revient_au_bilan_de_son_dirigeant(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Une société dont la ligne d'audit a quitté le bilan
    de son dirigeant (retirée de ses sociétés, ou fiche d'avant sans ligne)
    n'avait plus ni qualification, ni exercices, ni objectifs, et aucun geste
    ne la rendait. Un geste depuis sa fiche la remet, sous son identifiant
    d'origine."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    fiche = session.get(FichePatrimoniale, dirigeant.id)
    fiche.donnees = {"societes": []}
    session.flush()

    reponse = _ligne_audit(client, societe)

    assert reponse.status_code == 201, reponse.text
    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert (ligne["id"], ligne["nom"], ligne["role"]) == ("ligne-1", "Bellerive Gestion", "dirigeant")
    assert "societeFicheId" not in ligne
    # Déjà là : rien à remettre.
    assert _ligne_audit(client, societe).status_code == 409


def test_une_societe_sans_ligne_d_origine_en_recoit_une(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe_sans_dirigeant(session)
    societe.dirigeant_id = dirigeant.id
    session.flush()

    assert _ligne_audit(client, societe).status_code == 201

    session.refresh(societe)
    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert societe.societe_origine_id == ligne["id"]


def test_sans_dirigeant_rien_a_remettre(session: SessionSql, client: TestClient) -> None:
    reponse = _ligne_audit(client, _societe_sans_dirigeant(session))
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "sans_dirigeant"


def test_un_dirigeant_sans_part_se_rattache(session: SessionSql, client: TestClient) -> None:
    """Un gérant non associé ne détient rien ; 0 %
    lui est permis, jamais à un associé."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    associe = make_personne(session, nom="Barbier", prenom="Lydie")
    societe = _societe_sans_dirigeant(session)
    assert _rattacher(client, associe, societe, role="associe", parts="0").status_code == 422
    assert _rattacher(client, dirigeant, societe, role="dirigeant", parts="0").status_code == 201
    session.refresh(societe)
    assert societe.dirigeant_id == dirigeant.id


def test_la_ligne_qui_rattache_deja_la_societe_est_adoptee_pas_doublee(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Une fiche d'avant sans ligne d'origine, dont le dirigeant porte déjà
    une ligne à son nom : elle devient la ligne d'audit, sans seconde ligne."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe_sans_dirigeant(session)
    societe.dirigeant_id = dirigeant.id
    make_fiche_patrimoniale(session, dirigeant, {"societes": [
        {"id": "l-libre", "nom": "bellerive  gestion", "forme": "SAS", "parts": "60"},
    ]})
    session.flush()

    assert _ligne_audit(client, societe).status_code == 201

    session.refresh(societe)
    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert (ligne["id"], ligne["forme"], ligne["parts"]) == ("l-libre", "SAS", "60")
    assert societe.societe_origine_id == "l-libre"


def test_une_ligne_rattachee_devient_la_ligne_d_audit(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe_sans_dirigeant(session)
    societe.dirigeant_id = dirigeant.id
    make_fiche_patrimoniale(session, dirigeant, {"societes": [
        {"id": "l-fiche", "societeFicheId": str(societe.id), "nom": "Bellerive Gestion", "parts": "60"},
    ]})
    session.flush()

    assert _ligne_audit(client, societe).status_code == 201

    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert ligne["id"] == "l-fiche"
    assert "societeFicheId" not in ligne


def test_en_foyer_la_ligne_va_au_bilan_commun_au_nom_du_dirigeant(
    session: SessionSql, client: TestClient, utilisateur_dev
) -> None:
    """Le bilan commun est porté par le plus ancien membre : la ligne y va,
    attribuée au dirigeant, là où la fiche société la relit."""
    conjointe = make_personne(session, nom="Barbier", prenom="Lydie")
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    make_foyer(session, conjointe, dirigeant)
    societe = _societe_sans_dirigeant(session)
    societe.dirigeant_id = dirigeant.id
    session.flush()

    assert _ligne_audit(client, societe).status_code == 201

    session.refresh(societe)
    (ligne,) = bilan_foyer.lire_bilan(session, utilisateur_dev, dirigeant)["societes"]
    assert ligne["attribution"] == bilan_foyer.cle_membre(dirigeant.id)
    assert ligne["id"] == societe.societe_origine_id
    relu = client.get(f"/api/v1/personnes/{dirigeant.id}/fiche-patrimoniale").json()
    assert [s["id"] for s in relu["donnees"]["societes"]] == [ligne["id"]]


def test_un_porteur_que_le_lecteur_ne_peut_pas_ecrire_refuse(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """La lecture résout le foyer sans périmètre : si elle ne tombe pas sur le
    bilan qu'on écrit, la ligne irait dans une copie que personne ne relit."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe_sans_dirigeant(session)
    societe.dirigeant_id = dirigeant.id
    session.flush()
    vraie = bilan_foyer.resoudre

    def resoudre(session_, utilisateur, personne):
        reference = vraie(session_, utilisateur, personne)
        if utilisateur is None:
            return reference.__class__(**{**reference.__dict__, "personne_id": societe.id})
        return reference

    monkeypatch.setattr(bilan_foyer, "resoudre", resoudre)
    reponse = _ligne_audit(client, societe)
    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "societe_sans_audit"
