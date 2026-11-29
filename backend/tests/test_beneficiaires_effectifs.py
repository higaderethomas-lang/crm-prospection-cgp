"""Les bénéficiaires effectifs d'une personne MORALE, et son signataire.

Une société déclare ses bénéficiaires effectifs et désigne explicitement son
signataire : le dirigeant n'est pas forcément le décisionnaire.

UNE TABLE DE LIAISON, et non du JSONB : le lien porte un attribut (le
pourcentage détenu) et il est plusieurs-à-plusieurs, un bénéficiaire
effectif pouvant l'être de deux sociétés. La doctrine « une PERSONNE, pas
une table » porte sur l'ENTITÉ : le bénéficiaire effectif EST une
personne du CRM, c'est le lien qui a besoin d'une table.

Roster fictif fermé : Pascal Lambert (dirigeant), Bellerive Gestion (société),
Patrick Fabre et Géraldine Vasseur (bénéficiaires effectifs), Haubert AM
(société morale rattachée). Contrôle de périmètre : Jacques
Tessier (dirigeant d'une société d'un AUTRE cabinet), Henri Bertin (son
bénéficiaire effectif), Manufacture Vercors (la société elle-même).
"""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import BeneficiaireEffectif, Personne
from app.services import bilan_foyer
from tests.factories import (
    make_cabinet,
    make_fiche_patrimoniale,
    make_foyer,
    make_personne,
)
from tests.test_personne_morale import _creer as _creer_societe


def _creer_be(client: TestClient, societe_id: uuid.UUID, **corps):
    return client.post(
        f"/api/v1/personnes/{societe_id}/beneficiaires",
        json={"nom": "Fabre", "prenom": "Patrick", **corps},
    )


def _rattacher(client: TestClient, societe_id: uuid.UUID, **corps):
    return client.post(
        f"/api/v1/personnes/{societe_id}/beneficiaires/rattacher", json=corps
    )


def _societe(session: SessionSql, dirigeant: Personne) -> Personne:
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="prospect",
        nature="morale",
        nom="Bellerive Gestion",
        dirigeant_id=dirigeant.id,
    )
    session.add(societe)
    session.flush()
    return societe


def test_la_liaison_se_pose_et_porte_la_part(session: SessionSql) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    fabre = make_personne(session, nom="Fabre", prenom="Patrick")

    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=fabre.id, part_detenue=45,
    ))
    session.flush()

    ligne = session.execute(
        sa.select(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        )
    ).scalar_one()
    assert ligne.personne_id == fabre.id
    assert float(ligne.part_detenue) == 45.0


def test_le_meme_beneficiaire_ne_se_pose_pas_deux_fois(
    session: SessionSql,
) -> None:
    """Deux clics ne font pas deux lignes : la seconde compterait sa part en
    double dans le total, et le feuillet assureur serait faux."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    fabre = make_personne(session, nom="Fabre", prenom="Patrick")
    session.add(BeneficiaireEffectif(societe_id=societe.id, personne_id=fabre.id))
    session.flush()

    session.add(BeneficiaireEffectif(societe_id=societe.id, personne_id=fabre.id))
    with pytest.raises(sa.exc.IntegrityError):
        session.flush()


def test_le_signataire_est_une_colonne_de_la_morale(
    session: SessionSql,
) -> None:
    """Il peut être le DIRIGEANT, qui n'est pas forcément bénéficiaire
    effectif : c'est tout le point de la demande. Une case sur la ligne de
    liaison ne pouvait pas le désigner."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)

    societe.signataire_id = dirigeant.id
    session.flush()

    assert session.get(Personne, societe.id).signataire_id == dirigeant.id


def test_supprimer_le_beneficiaire_emporte_la_LIAISON_pas_la_societe(
    session: SessionSql,
) -> None:
    """CASCADE ici et non SET NULL comme `dirigeant_id` : une liaison vers
    une personne supprimée est inutilisable, là où une société privée de son
    dirigeant garde ses contrats et sa conformité."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    fabre = make_personne(session, nom="Fabre", prenom="Patrick")
    session.add(BeneficiaireEffectif(societe_id=societe.id, personne_id=fabre.id))
    session.flush()

    session.delete(fabre)
    session.flush()

    assert session.get(Personne, societe.id) is not None
    assert session.execute(
        sa.select(sa.func.count()).select_from(BeneficiaireEffectif)
        .where(BeneficiaireEffectif.societe_id == societe.id)
    ).scalar_one() == 0


def test_creer_un_beneficiaire_cree_une_PERSONNE_hors_pipe(
    session: SessionSql, client: TestClient
) -> None:
    """Même logique que le rattachement conjoint : la création d'un
    bénéficiaire effectif crée automatiquement une fiche prospect hors pipe."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(
        client, societe.id,
        email="patrick.fabre@exemple.com", telephone="0601020304",
        date_naissance="1958-04-12", pays_naissance="France",
        part_detenue=45,
    )

    assert reponse.status_code == 201, reponse.text
    beneficiaire = session.get(Personne, uuid.UUID(reponse.json()["personne_id"]))
    assert beneficiaire.statut == "prospect"
    assert beneficiaire.nature == "physique"
    assert beneficiaire.nom == "FABRE"
    assert beneficiaire.prenom == "Patrick"
    assert beneficiaire.email == "patrick.fabre@exemple.com"
    assert str(beneficiaire.date_naissance) == "1958-04-12"


def test_le_beneficiaire_n_ouvre_AUCUNE_opportunite(
    session: SessionSql, client: TestClient
) -> None:
    """Hors pipe : c'est un contact de conformité, pas une affaire qu'on
    travaille. En ouvrir une poserait dans le kanban une carte à l'étape R-1
    que personne n'a décidé de travailler."""
    from app.models.crm import Opportunite

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(client, societe.id)

    personne_id = uuid.UUID(reponse.json()["personne_id"])
    assert session.execute(
        sa.select(sa.func.count()).select_from(Opportunite)
        .where(Opportunite.personne_id == personne_id)
    ).scalar_one() == 0


def test_le_beneficiaire_suit_le_cabinet_et_le_conseiller_de_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(client, societe.id)

    beneficiaire = session.get(Personne, uuid.UUID(reponse.json()["personne_id"]))
    assert beneficiaire.cabinet_id == societe.cabinet_id
    assert beneficiaire.conseiller_id == societe.conseiller_id


def test_le_pays_de_naissance_va_dans_le_BILAN_du_beneficiaire(
    session: SessionSql, client: TestClient
) -> None:
    """Seul des sept champs sans colonne sur `personne`. Il s'écrit sur
    `lieuNaissance`, le champ que sa propre fiche affiche déjà : une colonne
    de plus ferait deux vérités."""
    from app.models.crm import FichePatrimoniale

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(client, societe.id, pays_naissance="Portugal")

    fiche = session.get(
        FichePatrimoniale, uuid.UUID(reponse.json()["personne_id"])
    )
    assert fiche.donnees["personne1"]["lieuNaissance"] == "Portugal"
    # L'invariant, dit sur ce qu'il PROTÈGE : le pré-remplissage CRM
    # ne pose une valeur que sur une clé JAMAIS enregistrée. Tant qu'aucune
    # de ces clés-là n'est écrite ici, la fiche du bénéficiaire continue
    # d'afficher son nom, son prénom et ses coordonnées venus de la personne
    # (`fusionnerFiche`, `FicheClient.tsx`).
    assert not set(fiche.donnees["personne1"]) & {
        "civilite",
        "nom",
        "prenom",
        "email",
        "telephone",
        "dateNaissance",
        "profession",
    }


def test_le_pays_de_naissance_reste_sur_l_ECRAN_d_un_beneficiaire_en_FOYER(
    session: SessionSql, client: TestClient
) -> None:
    """Toute écriture du bilan passe par le chemin unique.

    Le bilan d'un foyer est PARTAGÉ : la fiche servie à un membre mêle ses
    clés personnelles et les clés COMMUNES de la référence. Une ligne de
    bilan posée en direct, hors du chemin unique, n'apparaîtrait alors sur
    aucun des deux écrans, ferait un second bilan que les agrégats
    additionnent, et basculerait la résolution en « choix requis ».

    Vérifié sur `lire_bilan`, c'est-à-dire sur ce que l'ÉCRAN montre : la
    ligne brute est justement ce qu'un conseiller n'a jamais sous les yeux.

    Le foyer se forme APRÈS la création, seul ordre possible : la création
    d'un bénéficiaire effectif ouvre toujours une personne neuve, donc sans
    foyer. Ce que le test tient est le point d'arrivée, pas la chronologie :
    son pays doit être là où le partage sait le retrouver.
    """
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(client, societe.id, pays_naissance="Portugal")
    beneficiaire = session.get(
        Personne, uuid.UUID(reponse.json()["personne_id"])
    )

    # Géraldine porte un bilan commun rempli, le bénéficiaire non : c'est
    # donc elle la référence du foyer.
    conjointe = make_personne(session, nom="Vasseur", prenom="Géraldine")
    make_fiche_patrimoniale(
        session, conjointe, {"liquidites": 50000, "personne1": {"nom": "Vasseur"}}
    )
    make_foyer(session, beneficiaire, conjointe)
    session.commit()

    reference = bilan_foyer.resoudre(session, None, beneficiaire)
    # Le pays n'a pas fait un SECOND bilan : la référence reste Géraldine et
    # rien ne bascule en « choix requis », donc le partage tient.
    assert reference.personne_id == conjointe.id
    assert reference.choix_requis is False

    ecran_beneficiaire = bilan_foyer.lire_bilan(session, None, beneficiaire)
    assert ecran_beneficiaire["personne1"]["lieuNaissance"] == "Portugal"
    # Le volet commun du foyer lui arrive quand même : sa ligne n'a pas
    # remplacé celle de la référence.
    assert ecran_beneficiaire["liquidites"] == 50000
    # Et l'écran de Géraldine garde le sien : `lieuNaissance` est PERSONNEL,
    # il ne traverse pas le foyer.
    assert "lieuNaissance" not in bilan_foyer.lire_bilan(
        session, None, conjointe
    )["personne1"]


def test_sans_pays_de_naissance_aucun_bilan_n_est_ecrit(
    session: SessionSql, client: TestClient
) -> None:
    from app.models.crm import FichePatrimoniale

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _creer_be(client, societe.id)

    assert session.get(
        FichePatrimoniale, uuid.UUID(reponse.json()["personne_id"])
    ) is None


def test_une_personne_physique_n_a_pas_de_beneficiaires_effectifs(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    session.commit()

    reponse = _creer_be(client, dirigeant.id)

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "societe_invalide"


# --- Rattacher un bénéficiaire effectif déjà en base ------------------------


def test_rattacher_une_personne_existante_ne_la_duplique_pas(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    vasseur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()

    reponse = _rattacher(
        client, societe.id, personne_id=str(vasseur.id), part_detenue=30
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["personne_id"] == str(vasseur.id)
    assert session.execute(
        sa.select(sa.func.count()).select_from(Personne)
        .where(Personne.nom == "VASSEUR")
    ).scalar_one() == 1


def test_rattacher_le_DIRIGEANT_est_permis(
    session: SessionSql, client: TestClient
) -> None:
    """Il est souvent l'associé majoritaire. Rien ne l'interdit, et
    l'interdire obligerait à saisir deux fois la même personne."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _rattacher(client, societe.id, personne_id=str(dirigeant.id))

    assert reponse.status_code == 201, reponse.text


def test_rattacher_deux_fois_la_meme_personne_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    """La seconde ligne compterait sa part en double dans le total, et le
    feuillet assureur serait faux."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    vasseur = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()
    _rattacher(client, societe.id, personne_id=str(vasseur.id))

    seconde = _rattacher(client, societe.id, personne_id=str(vasseur.id))

    assert seconde.status_code == 409
    assert seconde.json()["erreur"]["code"] == "beneficiaire_deja_rattache"


def test_rattacher_une_MORALE_est_permis(
    session: SessionSql, client: TestClient
) -> None:
    """Le document de référence le prévoit : « si un bénéficiaire est une
    personne morale, collecter aussi ses Kbis, statuts, bilan et
    bénéficiaires ». Seul le chemin de CRÉATION reste réservé aux
    physiques : ses champs sont ceux d'un individu."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    holding = Personne(
        cabinet_id=societe.cabinet_id, conseiller_id=societe.conseiller_id,
        statut="prospect", nature="morale", nom="Haubert AM",
    )
    session.add(holding)
    session.commit()

    reponse = _rattacher(client, societe.id, personne_id=str(holding.id))

    assert reponse.status_code == 201, reponse.text


def test_rattacher_une_personne_inexistante_rend_404(
    session: SessionSql, client: TestClient
) -> None:
    """Nommé `inexistante` et non `hors_perimetre` :
    un `uuid4()` frais teste l'ABSENCE, pas le périmètre. Le hors périmètre
    a son propre test, sur une vraie personne d'un autre cabinet (plus bas,
    section contrôle de périmètre)."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = _rattacher(client, societe.id, personne_id=str(uuid.uuid4()))

    assert reponse.status_code == 404


# --- Lire, corriger et détacher ----------------------------------------------


def test_la_liste_rend_l_identite_et_la_part(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    _creer_be(client, societe.id, part_detenue=45, email="patrick.fabre@exemple.com")

    liste = client.get(f"/api/v1/personnes/{societe.id}/beneficiaires").json()

    assert len(liste) == 1
    assert liste[0]["nom"] == "FABRE"
    assert liste[0]["prenom"] == "Patrick"
    assert liste[0]["email"] == "patrick.fabre@exemple.com"
    assert float(liste[0]["part_detenue"]) == 45.0
    assert liste[0]["est_signataire"] is False


def _societe_auditee(
    session: SessionSql, client: TestClient, ligne: dict, foyer: bool = False,
    conjoint_hors_perimetre: bool = False,
) -> tuple[Personne, uuid.UUID]:
    """Samuel DESCHAMPS et la société ACME de son audit, ouverte par
    la route : le dirigeant y naît bénéficiaire effectif sans part."""
    dirigeant = make_personne(session, nom="Deschamps", prenom="Samuel")
    if foyer or conjoint_hors_perimetre:
        conjointe = (
            make_personne(
                session, nom="Rocher", prenom="Eliane",
                cabinet_id=make_cabinet(session).id, conseiller_id=None,
            )
            if conjoint_hors_perimetre
            else make_personne(session, nom="Rocher", prenom="Eliane")
        )
        make_foyer(session, dirigeant, conjointe)
    make_fiche_patrimoniale(session, dirigeant, {
        "personne1": {"nom": "Deschamps", "prenom": "Samuel"},
        "societes": [{"id": "s-acme", "nom": "ACME", **ligne}],
    })
    session.commit()
    reponse = _creer_societe(client, dirigeant.id, nom="ACME", societe_origine_id="s-acme")
    assert reponse.status_code == 201, reponse.text
    return dirigeant, uuid.UUID(reponse.json()["personne_id"])


def test_la_detention_directe_de_l_audit_couvre_le_dirigeant(
    session: SessionSql, client: TestClient
) -> None:
    """Sans cela, la ligne afficherait « Samuel DESCHAMPS / Dirigeant
    / - / 0 % du capital couvert » pour une société « Détention : 100 % »
    en direct. La part se lit à l'audit, à côté de la saisie, sans s'y
    recopier."""
    _, societe_id = _societe_auditee(session, client, {"parts": "50,5"})

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert liste[0]["part_detenue"] is None
    assert liste[0]["part_auditee"] == "50.5"


def test_une_part_saisie_sur_la_liaison_prime_sur_l_audit(
    session: SessionSql, client: TestClient
) -> None:
    _, societe_id = _societe_auditee(session, client, {"parts": "100"})
    liaison = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()[0]
    client.patch(f"/api/v1/beneficiaires/{liaison['id']}", json={"part_detenue": 60})

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert float(liste[0]["part_detenue"]) == 60.0
    # Effacée, la saisie redevient nulle : l'audit ne s'y substitue pas.
    reponse = client.patch(
        f"/api/v1/beneficiaires/{liaison['id']}", json={"part_detenue": None}
    )
    assert reponse.json()["part_detenue"] is None
    assert float(reponse.json()["part_auditee"]) == 100.0


def test_une_societe_detenue_par_une_holding_ne_se_devine_pas(
    session: SessionSql, client: TestClient
) -> None:
    """La part via une holding n'est pas une détention directe du
    dirigeant : rien ne se reprend."""
    _, societe_id = _societe_auditee(
        session, client, {"parts": "100", "detenuPar": "s-holding"}
    )

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert liste[0]["part_auditee"] is None


def test_une_societe_commune_au_foyer_ne_se_devine_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Commune au foyer, l'audit ne dit pas lequel des deux la détient
    (« on ne devine jamais »)."""
    _, societe_id = _societe_auditee(
        session, client, {"parts": "100", "attribution": "Commun"}, foyer=True,
    )

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert liste[0]["part_auditee"] is None


def test_une_societe_commune_avec_un_conjoint_hors_perimetre_ne_se_devine_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Le conjoint invisible, le foyer ne compterait plus qu'un membre, et
    la société « Commun » serait imputée au dirigeant."""
    _, societe_id = _societe_auditee(
        session, client, {"parts": "100", "attribution": "Commun"},
        conjoint_hors_perimetre=True,
    )

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert liste[0]["part_auditee"] is None


def test_une_societe_attribuee_au_dirigeant_dans_un_foyer_se_reprend(
    session: SessionSql, client: TestClient
) -> None:
    """L'attribution le désigne exactement (`personne:<id>`) : la part est
    la sienne, foyer ou non."""
    dirigeant = make_personne(session, nom="Deschamps", prenom="Samuel")
    make_foyer(session, dirigeant, make_personne(session, nom="Rocher", prenom="Eliane"))
    make_fiche_patrimoniale(session, dirigeant, {
        "societes": [{"id": "s-acme", "nom": "ACME", "parts": "100",
                      "attribution": f"personne:{dirigeant.id}"}],
    })
    session.commit()
    reponse = _creer_societe(client, dirigeant.id, nom="ACME", societe_origine_id="s-acme")
    societe_id = reponse.json()["personne_id"]

    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()

    assert float(liste[0]["part_auditee"]) == 100.0


def test_un_dirigeant_hors_perimetre_ne_livre_pas_son_audit(
    session: SessionSql, utilisateur_dev
) -> None:
    """L'audit ne se lit pas sans contrôle de périmètre."""
    from app.services import reglementaire

    autre = make_cabinet(session)
    dirigeant = make_personne(
        session, nom="Tessier", prenom="Jacques", cabinet_id=autre.id, conseiller_id=None,
    )
    make_fiche_patrimoniale(session, dirigeant, {
        "societes": [{"id": "s-vercors", "nom": "Manufacture Vercors", "parts": "100"}],
    })
    societe = _societe(session, make_personne(session, nom="Lambert", prenom="Pascal"))
    societe.dirigeant_id = dirigeant.id
    societe.societe_origine_id = "s-vercors"
    session.flush()

    assert reglementaire.part_directe_auditee(
        session, utilisateur_dev, societe, dirigeant
    ) is None


def test_la_liste_est_triee_par_nom(
    session: SessionSql, client: TestClient
) -> None:
    """Une liste de conformité se relit ; un ordre d'insertion ne se relit
    pas."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    _creer_be(client, societe.id, nom="Vasseur", prenom="Géraldine")
    _creer_be(client, societe.id, nom="Fabre", prenom="Patrick")

    liste = client.get(f"/api/v1/personnes/{societe.id}/beneficiaires").json()

    assert [b["nom"] for b in liste] == ["FABRE", "VASSEUR"]


def test_corriger_la_part_detenue(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, part_detenue=45).json()

    reponse = client.patch(
        f"/api/v1/beneficiaires/{cree['beneficiaire_id']}",
        json={"part_detenue": 60},
    )

    assert reponse.status_code == 200, reponse.text
    assert float(reponse.json()["part_detenue"]) == 60.0


def test_patch_vide_laisse_la_part_inchangee(
    session: SessionSql, client: TestClient
) -> None:
    """Un `PATCH {}` ne mentionne pas `part_detenue` : il ne doit rien
    effacer. Sans garde sur `model_fields_set`, le défaut `None` du schéma
    en ferait un `PUT` déguisé, et une donnée de conformité disparaîtrait en
    silence."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, part_detenue=45).json()

    reponse = client.patch(
        f"/api/v1/beneficiaires/{cree['beneficiaire_id']}", json={}
    )

    assert reponse.status_code == 200, reponse.text
    assert float(reponse.json()["part_detenue"]) == 45.0


def test_patch_part_detenue_null_efface_bien_la_part(
    session: SessionSql, client: TestClient
) -> None:
    """L'autre moitié de l'invariant : un champ explicitement porté à
    `null` doit, lui, effacer la valeur."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, part_detenue=45).json()

    reponse = client.patch(
        f"/api/v1/beneficiaires/{cree['beneficiaire_id']}",
        json={"part_detenue": None},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["part_detenue"] is None


def test_detacher_laisse_la_PERSONNE_debout(
    session: SessionSql, client: TestClient
) -> None:
    """Elle porte peut-être déjà un dossier, des rendez-vous, un journal.
    Détacher un lien de conformité n'est pas supprimer quelqu'un."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id).json()

    reponse = client.delete(f"/api/v1/beneficiaires/{cree['beneficiaire_id']}")

    assert reponse.status_code == 204
    assert session.get(Personne, uuid.UUID(cree["personne_id"])) is not None
    assert client.get(
        f"/api/v1/personnes/{societe.id}/beneficiaires"
    ).json() == []


def test_detacher_le_signataire_efface_la_designation(
    session: SessionSql, client: TestClient
) -> None:
    """Sinon la société garderait un signataire qui n'est plus rattaché :
    le bulletin de l'assureur nommerait quelqu'un que la fiche ne montre
    plus."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id).json()
    client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": cree["personne_id"]},
    )

    client.delete(f"/api/v1/beneficiaires/{cree['beneficiaire_id']}")

    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id is None


# --- Le dirigeant reste bénéficiaire effectif : il ne doit jamais y avoir
# zéro bénéficiaire effectif.
# Les sociétés ci-dessous naissent par l'API (`_creer_societe`), pas par
# `_societe` en direct : c'est l'endpoint de création qui pose la liaison
# du dirigeant, un objet construit en base ne l'a jamais.


def test_detacher_le_dirigeant_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer_societe(client, dirigeant.id).json()["personne_id"])
    [liaison] = client.get(
        f"/api/v1/personnes/{societe_id}/beneficiaires"
    ).json()

    reponse = client.delete(f"/api/v1/beneficiaires/{liaison['id']}")

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "dirigeant_indetachable"
    # Le refus n'a rien retiré : la liaison est toujours là.
    assert client.get(
        f"/api/v1/personnes/{societe_id}/beneficiaires"
    ).json() == [liaison]


def test_detacher_un_autre_beneficiaire_reste_permis(
    session: SessionSql, client: TestClient
) -> None:
    """Le refus vise le dirigeant, pas la liste : un bénéficiaire ordinaire
    se détache normalement, dirigeant compris dans la liste ou pas."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer_societe(client, dirigeant.id).json()["personne_id"])
    fabre = _creer_be(client, societe_id).json()

    reponse = client.delete(f"/api/v1/beneficiaires/{fabre['beneficiaire_id']}")

    assert reponse.status_code == 204
    liste = client.get(f"/api/v1/personnes/{societe_id}/beneficiaires").json()
    assert [b["personne_id"] for b in liste] == [str(dirigeant.id)]


def test_un_ancien_dirigeant_se_detache(
    session: SessionSql, client: TestClient
) -> None:
    """`dirigeant_id` part en `NULL` (SET NULL) si la société perd son
    dirigeant : la comparaison se fait sur cette colonne lue à l'instant de
    l'appel, jamais sur un drapeau figé à la création de la liaison."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer_societe(client, dirigeant.id).json()["personne_id"])
    [liaison] = client.get(
        f"/api/v1/personnes/{societe_id}/beneficiaires"
    ).json()

    societe = session.get(Personne, societe_id)
    societe.dirigeant_id = None
    session.commit()

    reponse = client.delete(f"/api/v1/beneficiaires/{liaison['id']}")

    assert reponse.status_code == 204, reponse.text
    assert client.get(
        f"/api/v1/personnes/{societe_id}/beneficiaires"
    ).json() == []


def test_le_dirigeant_reste_designable_signataire_et_un_autre_aussi(
    session: SessionSql, client: TestClient
) -> None:
    """Cette règle ne change rien au signataire : le dirigeant y est
    toujours librement désignable, comme n'importe quel autre bénéficiaire
    effectif de la société."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe_id = uuid.UUID(_creer_societe(client, dirigeant.id).json()["personne_id"])
    fisher_id = _creer_be(client, societe_id).json()["personne_id"]

    designation_dirigeant = client.put(
        f"/api/v1/personnes/{societe_id}/signataire",
        json={"personne_id": str(dirigeant.id)},
    )
    assert designation_dirigeant.status_code == 200, designation_dirigeant.text

    designation_fisher = client.put(
        f"/api/v1/personnes/{societe_id}/signataire",
        json={"personne_id": fisher_id},
    )
    assert designation_fisher.status_code == 200, designation_fisher.text
    session.expire_all()
    assert session.get(Personne, societe_id).signataire_id == uuid.UUID(fisher_id)


def test_detacher_le_dirigeant_d_une_societe_hors_perimetre_rend_404(
    session: SessionSql, client: TestClient
) -> None:
    """Le contrôle de périmètre reste devant le nouveau refus : une société
    d'un autre cabinet rend 404, jamais 409."""
    societe = _societe_hors_perimetre(session)
    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=societe.dirigeant_id,
    ))
    session.commit()
    [liaison] = session.execute(
        sa.select(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        )
    ).scalars()

    reponse = client.delete(f"/api/v1/beneficiaires/{liaison.id}")

    assert reponse.status_code == 404
    assert session.get(BeneficiaireEffectif, liaison.id) is not None


# --- Désigner le signataire --------------------------------------------------


def test_le_dirigeant_peut_etre_signataire_SANS_etre_beneficiaire(
    session: SessionSql, client: TestClient
) -> None:
    """Le coeur de la règle : le dirigeant n'est pas forcément le
    décisionnaire. Une case sur la ligne de bénéficiaire effectif ne
    pourrait pas le désigner."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(dirigeant.id)},
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id == dirigeant.id


def test_un_beneficiaire_effectif_peut_etre_signataire(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id).json()

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": cree["personne_id"]},
    )

    assert reponse.status_code == 200, reponse.text
    liste = client.get(f"/api/v1/personnes/{societe.id}/beneficiaires").json()
    assert liste[0]["est_signataire"] is True


def test_un_etranger_a_la_fiche_ne_peut_pas_signer(
    session: SessionSql, client: TestClient
) -> None:
    """Désigner quelqu'un qui n'est ni le dirigeant ni un bénéficiaire
    effectif produirait un bulletin assureur faux."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    etranger = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(etranger.id)},
    )

    assert reponse.status_code == 409
    assert reponse.json()["erreur"]["code"] == "signataire_invalide"


def test_un_seul_signataire_a_la_fois(
    session: SessionSql, client: TestClient
) -> None:
    """La colonne le garantit par construction : désigner le second efface
    le premier, il n'y a pas d'état à deux signataires."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id).json()
    premiere = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(dirigeant.id)},
    )
    assert premiere.status_code == 200, premiere.text

    client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": cree["personne_id"]},
    )

    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id == uuid.UUID(
        cree["personne_id"]
    )


def test_la_designation_se_retire(
    session: SessionSql, client: TestClient
) -> None:
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    premiere = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(dirigeant.id)},
    )
    assert premiere.status_code == 200, premiere.text

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire", json={"personne_id": None}
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id is None


# --- Contrôle de périmètre : les SEPT endpoints des bénéficiaires - créer,
# rattacher, lister, corriger, détacher, désigner le signataire, et le
# retour GET societes-beneficiaire ---------------------------------------
#
# Ces sept tests tiennent l'invariant dans la suite, sur la surface la plus
# dangereuse des bénéficiaires - une régression de
# périmètre ici exposerait la conformité d'une société à un autre cabinet,
# et sur les deux endpoints d'ÉCRITURE elle en CRÉERAIT chez lui.


def _societe_hors_perimetre(session: SessionSql) -> Personne:
    """Une société d'un AUTRE cabinet, invisible du conseiller de test (même
    doctrine que `test_le_client_d_un_autre_cabinet_est_invisible`)."""
    autre_cabinet = make_cabinet(session)
    dirigeant = make_personne(
        session, nom="Tessier", prenom="Jacques",
        cabinet_id=autre_cabinet.id, conseiller_id=None,
    )
    societe = Personne(
        cabinet_id=autre_cabinet.id,
        conseiller_id=dirigeant.conseiller_id,
        statut="prospect",
        nature="morale",
        nom="Manufacture Vercors",
        dirigeant_id=dirigeant.id,
    )
    session.add(societe)
    session.flush()
    return societe


def test_creer_un_beneficiaire_hors_perimetre_rend_404_sans_rien_creer(
    session: SessionSql, client: TestClient
) -> None:
    """Sur une LECTURE, une régression de périmètre fait fuiter la donnée
    d'un autre cabinet. Sur cette ÉCRITURE, elle en crée chez lui : une
    personne physique et sa liaison, dans un cabinet dont l'auteur ignore
    l'existence. D'où l'assertion sur l'absence d'effet, et pas seulement
    sur le 404."""
    societe = _societe_hors_perimetre(session)
    session.commit()

    reponse = _creer_be(client, societe.id, part_detenue=30)

    assert reponse.status_code == 404
    assert session.execute(
        sa.select(sa.func.count()).select_from(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        )
    ).scalar_one() == 0
    assert session.execute(
        sa.select(sa.func.count()).select_from(Personne).where(
            Personne.nom == "Fabre", Personne.prenom == "Patrick"
        )
    ).scalar_one() == 0


def test_rattacher_a_une_societe_hors_perimetre_rend_404_sans_effet(
    session: SessionSql, client: TestClient
) -> None:
    """Le rattachement contrôle DEUX personnes : la société visée et celle
    qu'on lui rattache. Ici c'est la SOCIÉTÉ qui est hors périmètre, et la
    personne rattachée est parfaitement visible - le cas qu'un contrôle posé
    du seul côté du bénéficiaire laisserait passer."""
    societe = _societe_hors_perimetre(session)
    visible = make_personne(session, nom="Fabre", prenom="Patrick")
    session.commit()

    reponse = _rattacher(
        client, societe.id, personne_id=str(visible.id), part_detenue=30
    )

    assert reponse.status_code == 404
    assert session.execute(
        sa.select(sa.func.count()).select_from(BeneficiaireEffectif).where(
            BeneficiaireEffectif.societe_id == societe.id
        )
    ).scalar_one() == 0


def test_lister_beneficiaires_d_une_societe_hors_perimetre_rend_404(
    session: SessionSql, client: TestClient
) -> None:
    societe = _societe_hors_perimetre(session)
    beneficiaire = make_personne(
        session, nom="Bertin", prenom="Henri", cabinet_id=societe.cabinet_id,
    )
    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=beneficiaire.id, part_detenue=30,
    ))
    session.commit()

    reponse = client.get(f"/api/v1/personnes/{societe.id}/beneficiaires")

    assert reponse.status_code == 404


def test_corriger_un_beneficiaire_hors_perimetre_rend_404_sans_effet(
    session: SessionSql, client: TestClient
) -> None:
    societe = _societe_hors_perimetre(session)
    beneficiaire = make_personne(
        session, nom="Bertin", prenom="Henri", cabinet_id=societe.cabinet_id,
    )
    liaison = BeneficiaireEffectif(
        societe_id=societe.id, personne_id=beneficiaire.id, part_detenue=30,
    )
    session.add(liaison)
    session.commit()

    reponse = client.patch(
        f"/api/v1/beneficiaires/{liaison.id}", json={"part_detenue": 99}
    )

    assert reponse.status_code == 404
    session.expire_all()
    assert float(
        session.get(BeneficiaireEffectif, liaison.id).part_detenue
    ) == 30.0


def test_detacher_un_beneficiaire_hors_perimetre_rend_404_sans_effet(
    session: SessionSql, client: TestClient
) -> None:
    societe = _societe_hors_perimetre(session)
    beneficiaire = make_personne(
        session, nom="Bertin", prenom="Henri", cabinet_id=societe.cabinet_id,
    )
    liaison = BeneficiaireEffectif(societe_id=societe.id, personne_id=beneficiaire.id)
    session.add(liaison)
    session.commit()
    liaison_id = liaison.id

    reponse = client.delete(f"/api/v1/beneficiaires/{liaison_id}")

    assert reponse.status_code == 404
    assert session.get(BeneficiaireEffectif, liaison_id) is not None


def test_designer_signataire_d_une_societe_hors_perimetre_rend_404_sans_effet(
    session: SessionSql, client: TestClient
) -> None:
    societe = _societe_hors_perimetre(session)

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(societe.dirigeant_id)},
    )

    assert reponse.status_code == 404
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id is None


def test_lister_societes_beneficiaire_hors_perimetre_rend_404(
    session: SessionSql, client: TestClient
) -> None:
    """Le filtrage porte sur le BÉNÉFICIAIRE, pas sur la société : un
    conseiller ne doit pas apprendre l'existence d'une société qu'il n'a pas
    le droit de voir, même depuis la fiche de la personne qui y est liée."""
    societe = _societe_hors_perimetre(session)
    beneficiaire = make_personne(
        session, nom="Bertin", prenom="Henri", cabinet_id=societe.cabinet_id,
    )
    session.add(BeneficiaireEffectif(
        societe_id=societe.id, personne_id=beneficiaire.id, part_detenue=30,
    ))
    session.commit()

    reponse = client.get(
        f"/api/v1/personnes/{beneficiaire.id}/societes-beneficiaire"
    )

    assert reponse.status_code == 404


def test_le_beneficiaire_retrouve_SES_societes(
    session: SessionSql, client: TestClient
) -> None:
    """La moitié « retour » de la liaison, comme `GET /societes` pour le
    dirigeant : une bascule entre fiches liées se lit des deux côtés, sinon
    on ne sort d'une fiche que par où l'on y est entré."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, part_detenue=45).json()

    liste = client.get(
        f"/api/v1/personnes/{cree['personne_id']}/societes-beneficiaire"
    ).json()

    assert [s["nom"] for s in liste] == ["Bellerive Gestion"]
    assert float(liste[0]["part_detenue"]) == 45.0
    assert liste[0]["est_signataire"] is False


def test_sans_societe_la_liste_est_vide_et_non_une_erreur(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Vasseur", prenom="Géraldine")
    session.commit()

    reponse = client.get(
        f"/api/v1/personnes/{personne.id}/societes-beneficiaire"
    )

    assert reponse.status_code == 200
    assert reponse.json() == []


# ── QUI SIGNE POUR LA SOCIÉTÉ ───────────────────────────────────────────────
#
# Le repli du milieu n'est pas une chaîne de caractères (un
# `representantLegal` en texte libre) mais le DIRIGEANT, personne reliée.


def _designer(client: TestClient, societe: Personne, personne_id) -> None:
    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(personne_id)},
    )
    assert reponse.status_code == 200, reponse.text


def test_le_signataire_est_le_beneficiaire_designe(
    session: SessionSql, client: TestClient
) -> None:
    """Le cas type : la personne qui signe pour la société n'est pas
    forcément son dirigeant. Le gabarit et l'envoi en signature lisent la
    MÊME désignation, sinon un document nomme quelqu'un et sa demande de
    signature quelqu'un d'autre."""
    from app.models.organisation import Utilisateur
    from tests.socle import ID_UTILISATEUR_DEV
    from app.services.cycle_signature import signataires_par_defaut
    from app.services.reglementaire import variables_de_rendu
    from app.services.signataire import signataire_de

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, email="p.fabre@exemple.fr").json()
    _designer(client, societe, cree["personne_id"])
    session.expire_all()
    societe = session.get(Personne, societe.id)

    designe = signataire_de(session, societe, {})
    assert (designe["nom"], designe["prenom"]) == ("FABRE", "Patrick")
    assert designe["qualite"] == "Bénéficiaire effectif"
    assert designe["email"] == "p.fabre@exemple.fr"
    assert designe["personne_id"] == cree["personne_id"]

    utilisateur = session.get(Utilisateur, ID_UTILISATEUR_DEV)
    variables = variables_de_rendu(session, utilisateur, societe.id, societe)
    assert variables["signataire"]["nom"] == "FABRE"
    assert variables["signataire"]["prenom"] == "Patrick"
    assert variables["signataire"]["qualite"] == "Bénéficiaire effectif"

    [demande] = signataires_par_defaut(session, societe)
    assert demande["nom"] == "Patrick FABRE"
    assert demande["email"] == "p.fabre@exemple.fr"
    assert demande["personne_id"] == uuid.UUID(cree["personne_id"])


def test_une_holding_beneficiaire_effectif_ne_se_designe_pas_signataire(
    session: SessionSql, client: TestClient
) -> None:
    """Une société ne tient pas un stylo. Une holding se rattache comme
    bénéficiaire effectif : elle entrerait de ce fait dans les signataires
    désignables, et l'enveloppe partirait sans personne pour signer."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    holding = _societe(session, dirigeant)
    holding.nom = "Bellerive Obligations Convictions"
    session.commit()
    assert _rattacher(
        client, societe.id, personne_id=str(holding.id)
    ).status_code == 201

    reponse = client.put(
        f"/api/v1/personnes/{societe.id}/signataire",
        json={"personne_id": str(holding.id)},
    )

    assert reponse.status_code == 409, reponse.text
    assert reponse.json()["erreur"]["code"] == "signataire_invalide"
    assert "physique" in reponse.json()["erreur"]["message"]
    session.expire_all()
    assert session.get(Personne, societe.id).signataire_id is None


def test_sans_designation_le_representant_legal_signe(
    session: SessionSql, client: TestClient
) -> None:
    """Le repli du milieu. Il ne lit plus un champ texte `representantLegal`
    (retiré de la fiche société avec le sélecteur de signataire) mais le
    DIRIGEANT : une personne reliée porte son nom, son email, et se corrige
    sur SA fiche. `qualiteRepresentant` reste le libellé du bulletin."""
    from app.services.cycle_signature import signataires_par_defaut
    from app.services.signataire import signataire_de

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()

    designe = signataire_de(session, societe, {"qualiteRepresentant": "Président"})
    assert designe["personne_id"] == str(dirigeant.id)
    assert (designe["nom"], designe["prenom"]) == ("LAMBERT", "Pascal")
    assert designe["qualite"] == "Président"
    assert designe["email"] == dirigeant.email

    # Sans qualité saisie, le générique plutôt que le vide : le bulletin de
    # l'assureur porte toujours une qualité.
    assert signataire_de(session, societe, {})["qualite"] == "Représentant légal"

    [demande] = signataires_par_defaut(session, societe)
    assert demande["personne_id"] == dirigeant.id
    assert demande["nom"] == "Pascal LAMBERT"


def test_le_dirigeant_signataire_garde_sa_qualite_de_mandataire(
    session: SessionSql, client: TestClient
) -> None:
    """Quand il est les DEUX, sa capacité à engager la société vient de son
    mandat, pas de sa détention : « Président », jamais « Bénéficiaire
    effectif »."""
    from app.services.signataire import signataire_de

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    _rattacher(client, societe.id, personne_id=str(dirigeant.id))
    _designer(client, societe, dirigeant.id)
    session.expire_all()
    societe = session.get(Personne, societe.id)

    designe = signataire_de(session, societe, {"qualiteRepresentant": "Gérant"})
    assert designe["personne_id"] == str(dirigeant.id)
    assert designe["qualite"] == "Gérant"


def test_une_societe_sans_dirigeant_signe_pour_elle_meme(
    session: SessionSql,
) -> None:
    """Le bout de la chaîne. Une société orpheline ne fait pas échouer la
    génération : le document sort et signale ce qui manque."""
    from app.services.signataire import signataire_de

    temoin = make_personne(session, nom="Vasseur", prenom="Géraldine")
    orpheline = Personne(
        cabinet_id=temoin.cabinet_id,
        conseiller_id=temoin.conseiller_id,
        statut="prospect",
        nature="morale",
        nom="Haubert AM",
    )
    session.add(orpheline)
    session.commit()

    assert signataire_de(session, orpheline, {}) == {
        "personne_id": str(orpheline.id), "nom": "Haubert AM", "prenom": "",
        "email": "", "qualite": "", "civilite": "",
    }


def test_une_personne_physique_signe_pour_elle_meme(session: SessionSql) -> None:
    """La règle d'avant ne bouge pas pour les particuliers."""
    from app.services.cycle_signature import signataires_par_defaut
    from app.services.signataire import signataire_de

    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    personne.email = "p.lambert@exemple.fr"
    session.commit()

    assert signataire_de(session, personne, {}) == {
        "personne_id": str(personne.id), "nom": "LAMBERT", "prenom": "Pascal",
        "email": "p.lambert@exemple.fr", "qualite": "", "civilite": "",
    }
    assert signataires_par_defaut(session, personne) == [
        {
            "personne_id": personne.id,
            "nom": "Pascal LAMBERT",
            "email": "p.lambert@exemple.fr",
        }
    ]


def test_l_envoi_en_signature_nomme_le_beneficiaire_designe(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """De bout en bout : sans corps, l'envoi en signature d'un document de la
    société part au signataire désigné, pas à la société."""
    from tests.test_reglementaire import _document_finalise

    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = _societe(session, dirigeant)
    session.commit()
    cree = _creer_be(client, societe.id, email="p.fabre@exemple.fr").json()
    _designer(client, societe, cree["personne_id"])

    document = _document_finalise(client, societe.id, monkeypatch)
    reponse = client.post(
        f"/api/v1/documents-reglementaires/{document['id']}/signature/envoyer"
    )

    assert reponse.status_code == 200, reponse.text
    # Le conseiller devant, puis le signataire désigné.
    [conseiller, signataire] = reponse.json()["signataires"]
    assert conseiller["personne_id"] is None
    assert signataire["nom"] == "Patrick FABRE"
    assert signataire["email"] == "p.fabre@exemple.fr"
    assert signataire["personne_id"] == cree["personne_id"]
