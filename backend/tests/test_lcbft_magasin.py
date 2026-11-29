"""Le contrôle LCB-FT figé, et l'engagement du conseiller.

CE QUI DISTINGUE CE QUESTIONNAIRE DES TROIS AUTRES, et qui commande tout ce
fichier : les trois autres sont des DÉCLARATIONS DU CLIENT, remplies par lui
ou avec lui, et le conseiller n'a pas le droit de les corriger. Le LCB-FT est
un CONTRÔLE INTERNE : c'est le conseiller qui le remplit, qui répond de son
résultat, et qui S'ENGAGE dessus.

D'où trois règles qu'aucun autre modèle ne porte :

- **les réponses viennent du CORPS**, pas de la fiche : il n'y a pas de
  magasin où le client les aurait écrites ;
- **l'engagement est obligatoire** : figer un niveau de vigilance sans que
  personne ne le signe, c'est produire un document réglementaire que
  personne n'assume ;
- **retenir un niveau différent du calculé exige un motif écrit.** L'outil
  propose, l'humain dispose - mais il dit pourquoi.

Et une règle héritée des questionnaires, qui vaut ici comme ailleurs : **une ligne
validée ne se modifie plus.** Un second contrôle est une seconde ligne.
"""

import logging
import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import CriblageCorrespondance
from app.models.crm import QuestionnaireEnvoi
from app.services.horloge import aujourdhui_paris
from app.services import criblage
from tests.factories import make_personne
import pytest

pytestmark = pytest.mark.usefixtures("registre_vierge")

# Un dossier propre, au plancher du score et sans couperet.
REPONSES: dict = {
    "identite_verifiee": True,
    "residence_fiscale": "france",
    "pays_liste": "aucun",
    "ppe": "non",
    "situation_professionnelle": "salarie",
    "origine_fonds": "revenus_activite",
    "origine_fonds_justifiee": "oui",
    "entree_en_relation": "face_a_face",
    "coherence_patrimoine": "coherent",
    "secteur_activite_sensible": False,
    "tiers_payeur": False,
    "operation_complexe": False,
    "montant_versement": 20_000,
    "montant_versement_12_mois": 20_000,
    "gel_avoirs": "aucune_correspondance",
}


def _poser(client: TestClient, personne_id, **corps):
    return client.post(
        f"/api/v1/personnes/{personne_id}/lcbft",
        json={
            "modele": "lcbft_client",
            "reponses": REPONSES,
            "engagement": True,
            **corps,
        },
    )


def _envois(session: SessionSql, personne_id) -> list[QuestionnaireEnvoi]:
    """Les contrôles de cette personne, du plus ancien au plus récent.

    TRI SUR `valide_le`, JAMAIS SUR `demande_le`. `demande_le` vient d'un
    `server_default=now()`, et `now()` en Postgres est l'instant de la
    TRANSACTION : deux contrôles posés dans la même transaction de test
    partagent la même valeur, et l'ordre devient celui du plan d'exécution.
    Ce test passait seul et rougissait dans la suite complète, exactement le
    piège déjà connu sur l'ordre des signataires et celui des
    rendez-vous. `valide_le` est posé depuis Python, il diffère à chaque
    appel ; `id` ferme l'ordre."""
    return (
        session.execute(
            sa.select(QuestionnaireEnvoi)
            .where(QuestionnaireEnvoi.personne_id == personne_id)
            .order_by(QuestionnaireEnvoi.valide_le, QuestionnaireEnvoi.id)
        )
        .scalars()
        .all()
    )


# --- Le contrôle se fige, avec son niveau ---------------------------------


def test_un_controle_propre_fige_la_vigilance_normale(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(client, personne.id)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["niveau"] == "normale"
    assert corps["niveau_calcule"] == "normale"
    assert corps["couperets"] == []
    assert corps["visio_requise"] is False


def test_un_couperet_fige_la_vigilance_renforcee_et_le_dit(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    corps = _poser(
        client, personne.id, reponses={**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"}
    ).json()

    assert corps["niveau"] == "renforcee"
    assert [c["motif"] for c in corps["couperets"]] == ["ppe"]
    # La visio n'est due qu'à distance : ce client est vu en face
    # à face, la renforcée ne l'impose pas.
    assert corps["visio_requise"] is False


def test_le_resultat_est_copie_dans_la_ligne_pas_recalcule(
    session: SessionSql, client: TestClient
) -> None:
    """Même doctrine que les questionnaires : le barème est « indicatif, à valider par le
    responsable LCB-FT », donc il bougera. Un niveau recalculé à la lecture
    ferait changer un dossier déjà signé."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    _poser(client, personne.id, reponses={**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"})

    envoi = _envois(session, personne.id)[0]
    assert envoi.reponses["ppe"] == "client"
    assert envoi.score["niveau"] == "renforcee"
    assert envoi.valide_le is not None


# --- L'engagement du conseiller -------------------------------------------


def test_l_engagement_nomme_son_conseiller_et_son_instant(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    corps = _poser(client, personne.id).json()

    assert corps["engage_par_nom"]
    assert corps["engagement_le"]
    envoi = _envois(session, personne.id)[0]
    assert envoi.valide_par is not None
    assert envoi.engagement_le is not None


def test_sans_engagement_rien_ne_se_fige(
    session: SessionSql, client: TestClient
) -> None:
    """Figer un niveau de vigilance que personne ne signe, c'est produire un
    document réglementaire que personne n'assume."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(client, personne.id, engagement=False)

    assert reponse.status_code == 422, reponse.text
    assert _envois(session, personne.id) == []


# --- Retenir un autre niveau que le calculé -------------------------------


def test_le_conseiller_peut_retenir_un_niveau_plus_severe(
    session: SessionSql, client: TestClient
) -> None:
    """Le sens qui ne se discute pas : durcir. Un conseiller qui sent quelque
    chose que le questionnaire n'a pas vu doit pouvoir monter, toujours."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    corps = _poser(
        client,
        personne.id,
        niveau_retenu="renforcee",
        retenu_motif="Comportement inhabituel en rendez-vous",
    ).json()

    assert corps["niveau_calcule"] == "normale"
    assert corps["niveau"] == "renforcee"
    assert corps["retenu_motif"] == "Comportement inhabituel en rendez-vous"


def test_retenir_un_niveau_different_sans_motif_est_refuse(
    session: SessionSql, client: TestClient
) -> None:
    """Un écart au calcul s'explique et se conserve : c'est exactement ce
    qu'un contrôleur viendra lire."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(client, personne.id, niveau_retenu="renforcee")

    assert reponse.status_code == 422, reponse.text


def test_un_couperet_de_refus_ne_se_desarme_pas_a_la_main(
    session: SessionSql, client: TestClient
) -> None:
    """LA garde du lot. Le refus proposé vient d'un gel retenu, d'un pays sous
    contre-mesures ou d'un refus de justifier l'origine des fonds : ramener ça
    à « vigilance normale » d'un clic reviendrait à rendre le questionnaire
    décoratif. On peut MONTER, jamais descendre sous ce que les couperets
    imposent."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "origine_fonds_justifiee": "refus"},
        niveau_retenu="normale",
        retenu_motif="le client m'a expliqué de vive voix",
    )

    assert reponse.status_code == 422, reponse.text


def test_on_ne_descend_pas_non_plus_sous_une_vigilance_renforcee_calculee(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"},
        niveau_retenu="normale",
        retenu_motif="PPE mais dossier limpide",
    )

    assert reponse.status_code == 422, reponse.text


# --- Ce qu'un contrôle incomplet ne peut pas faire ------------------------


def test_un_questionnaire_incomplet_ne_se_fige_pas(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    reponse = _poser(client, personne.id, reponses={"ppe": "non"})

    assert reponse.status_code == 422, reponse.text
    assert _envois(session, personne.id) == []


# --- Les deux niveaux, client et opération --------------------------------


# --- Un second contrôle est une seconde ligne -----------------------------


def test_un_second_controle_s_ajoute_il_ne_remplace_pas(
    session: SessionSql, client: TestClient
) -> None:
    """Règle héritée des questionnaires : une ligne validée ne se modifie plus. La
    vigilance est constante, les contrôles se succèdent, et l'historique est
    ce qu'un contrôleur vient lire."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _poser(client, personne.id)

    reponse = _poser(client, personne.id, reponses={**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"})

    assert reponse.status_code == 201, reponse.text
    lignes = _envois(session, personne.id)
    assert len(lignes) == 2
    assert lignes[0].score["niveau"] == "normale"
    assert lignes[1].score["niveau"] == "renforcee"


# --- La lecture -----------------------------------------------------------


def test_le_dernier_controle_se_lit_avec_son_historique(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _poser(client, personne.id)
    _poser(client, personne.id, reponses={**REPONSES, "ppe": "client", "ppe_fonction": "Maire d'une commune de plus de 50 000 habitants"})

    corps = client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()

    assert corps["client"]["niveau"] == "renforcee"
    assert len(corps["historique"]) == 2


def test_une_personne_sans_controle_le_dit_sans_inventer_un_niveau(
    session: SessionSql, client: TestClient
) -> None:
    """Nul, et non « normale » : « pas de RLAB = pas d'exécution », un
    contrôle absent ne se lit pas comme un contrôle réussi."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    corps = client.get(f"/api/v1/personnes/{personne.id}/lcbft").json()

    assert corps["client"] is None
    assert corps["historique"] == []


def test_le_formulaire_se_sert_sans_son_bareme(client: TestClient) -> None:
    """Même règle que les trois autres questionnaires : le front pose
    les questions, il ne sait pas ce qu'elles pèsent."""
    corps = client.get("/api/v1/referentiel/questionnaire-lcbft").json()

    assert corps["questions"]
    assert "points" not in repr(corps)


def test_hors_perimetre_rend_404(client: TestClient) -> None:
    reponse = client.get(f"/api/v1/personnes/{uuid.uuid4()}/lcbft")

    assert reponse.status_code == 404


# --- Le criblage entre dans le contrôle -----------------------------------


def test_le_criblage_indisponible_fige_une_vigilance_renforcee(
    session: SessionSql, client: TestClient
) -> None:
    """Le bout de la chaîne : le registre absent devient un couperet, et se
    fige dans la ligne du contrôle."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    corps = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "indisponible"}
    ).json()

    assert corps["niveau"] == "renforcee"
    assert "criblage_indisponible" in [c["motif"] for c in corps["couperets"]]


def test_un_gel_retenu_propose_le_refus(
    session: SessionSql, client: TestClient
) -> None:
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    _registre_utilisable(session)

    corps = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "gel_avoirs": "correspondance_retenue"},
    ).json()

    assert corps["niveau"] == "refus_propose"


# --- Le criblage n'est pas une réponse de formulaire -----------------------
#
# `gel_avoirs` est préremplie par le criblage à l'ouverture de l'écran, PUIS
# rendue éditable comme n'importe quelle autre question. Rien ne la
# réconciliait au serveur : un conseiller pouvait figer « aucune
# correspondance » sur une personne dont une correspondance est RETENUE en
# base, ce qui transformait un refus proposé en vigilance normale sans laisser
# de trace, et sans passer par `verifier_la_retenue`, qui ne surveille que le
# niveau.


def _registre_utilisable(session: SessionSql, nom: str | None = None) -> None:
    """Un registre en cours de validité, avec ou sans la personne du test
    dedans. Sans elle, une entrée qui ne se rapproche de personne : une liste
    vide n'est plus acceptée (une liste qu'on ne sait pas lire n'est pas une
    liste)."""
    detail = [
        {
            "IdRegistre": 4240,
            "Nature": "Personne physique",
            "Nom": nom or "SOREL",
            "RegistreDetail": [
                {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Pascal" if nom else "Gilles"}]}
            ],
        }
    ]
    criblage.remplacer_le_registre(
        session,
        {
            "Publications": {
                "DatePublication": aujourdhui_paris().isoformat(),
                "PublicationDetail": detail,
            }
        },
    )


def test_sans_correspondance_la_reponse_de_criblage_reste_libre(
    session: SessionSql, client: TestClient
) -> None:
    """Le criblage ne dit rien contre le conseiller : il ne l'empêche PAS de
    durcir. Un conseiller qui sait quelque chose que le registre ignore doit
    pouvoir le dire, comme sur le niveau de vigilance."""
    _registre_utilisable(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    assert criblage.cribler(session, personne) == "aucune_correspondance"

    # La réponse conforme au criblage passe.
    propre = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )
    assert propre.status_code == 201, propre.text
    assert propre.json()["niveau"] == "normale"

    # Et la montée aussi : le conseiller peut être plus sévère que le registre.
    durci = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "gel_avoirs": "correspondance_retenue"},
    )
    assert durci.status_code == 201, durci.text
    assert durci.json()["niveau"] == "refus_propose"


def test_une_correspondance_retenue_ne_s_efface_pas_a_la_saisie(
    session: SessionSql, client: TestClient
) -> None:
    """Le cas à tenir : figer « aucune correspondance » sur une personne
    dont une correspondance est retenue rendrait un refus proposé en vigilance
    normale. Le serveur refuse, il ne réécrit pas en silence : le conseiller
    doit voir ce qu'il s'apprêtait à effacer."""
    _registre_utilisable(session, nom="LAMBERT")
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()
    criblage.statuer(session, trouvee, "retenue", None, "Identité confirmée")
    assert criblage.cribler(session, personne) == "correspondance_retenue"

    reponse = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )

    assert reponse.status_code == 422, reponse.text
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "criblage_moins_severe"
    assert erreur["details"]["gel_avoirs_saisi"] == "aucune_correspondance"
    assert erreur["details"]["gel_avoirs_crible"] == "correspondance_retenue"
    # RIEN N'EST ÉCRIT : le contrôle refusé ne laisse pas de ligne.
    assert _envois(session, personne.id) == []


def _societe(session: SessionSql, **lies):
    """Une personne morale saine (« ACME », absente du registre) et les
    personnes qui la portent : `beneficiaire` (quote-part inconnue) et
    `dirigeant`."""
    from app.models.crm import BeneficiaireEffectif

    societe = make_personne(session, nom="ACME", prenom=None)
    societe.nature = "morale"
    if (dirigeant := lies.get("dirigeant")) is not None:
        societe.dirigeant_id = dirigeant.id
    if (beneficiaire := lies.get("beneficiaire")) is not None:
        session.add(
            BeneficiaireEffectif(societe_id=societe.id, personne_id=beneficiaire.id)
        )
    session.flush()
    return societe


def test_le_gel_retenu_d_un_beneficiaire_effectif_ne_s_efface_pas_sur_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    """Un gel s'étend à la société que la personne gelée détient (lignes
    directrices DG Trésor-ACPR du 16/03/2026, § 141 ;
    `criblage.personnes_liees`). La société saine se figeait « aucune
    correspondance » avec un bénéficiaire effectif retenu au registre."""
    _registre_utilisable(session, nom="LAMBERT")
    beneficiaire = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, beneficiaire)
    trouvee = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == beneficiaire.id
        )
    ).scalar_one()
    criblage.statuer(session, trouvee, "retenue", None, "Identité confirmée par la pièce.")
    societe = _societe(session, beneficiaire=beneficiaire)
    assert criblage.cribler(session, societe) == "aucune_correspondance"

    reponse = _poser(
        client, societe.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )

    assert reponse.status_code == 422, reponse.text
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "criblage_moins_severe"
    assert erreur["details"]["gel_avoirs_crible"] == "correspondance_retenue"
    assert "Pascal LAMBERT" in erreur["message"]
    assert _envois(session, societe.id) == []


def test_le_dirigeant_jamais_crible_l_est_au_controle_de_la_societe(
    session: SessionSql, client: TestClient
) -> None:
    """Un dirigeant en statut lead n'est pas criblé la nuit
    (`rafraichir_gels_avoirs.STATUTS_CRIBLES`) : le contrôle de la société le
    crible lui-même, sinon il ne voit rien."""
    _registre_utilisable(session, nom="LAMBERT")
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal", statut="lead")
    societe = _societe(session, dirigeant=dirigeant)

    refusee = _poser(
        client, societe.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )

    assert refusee.status_code == 422, refusee.text
    assert refusee.json()["erreur"]["details"]["gel_avoirs_crible"] == "correspondance_a_lever"
    assert criblage.etat_des_correspondances(session, dirigeant) == "correspondance_a_lever"


def test_une_societe_aux_personnes_saines_se_fige_sans_correspondance(
    session: SessionSql, client: TestClient
) -> None:
    _registre_utilisable(session)
    societe = _societe(
        session,
        beneficiaire=make_personne(session, nom="Lambert", prenom="Pascal"),
        dirigeant=make_personne(session, nom="Guillot", prenom="Bruno"),
    )

    assert _poser(client, societe.id).status_code == 201


def test_une_correspondance_a_lever_ne_se_tait_pas_non_plus(
    session: SessionSql, client: TestClient
) -> None:
    """Une correspondance ouverte n'est pas un refus - les homonymes sont
    garantis - mais elle interdit de dire « aucune »."""
    _registre_utilisable(session, nom="LAMBERT")
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    assert criblage.cribler(session, personne) == "correspondance_a_lever"

    refusee = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )
    assert refusee.status_code == 422
    assert refusee.json()["erreur"]["code"] == "criblage_moins_severe"

    # Dire ce que le registre dit passe, et fige la vigilance renforcée.
    acceptee = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "gel_avoirs": "correspondance_a_lever"},
    )
    assert acceptee.status_code == 201, acceptee.text
    assert acceptee.json()["niveau"] == "renforcee"


def test_sans_registre_utilisable_le_serveur_ne_reconcilie_rien(
    session: SessionSql, client: TestClient
) -> None:
    """« En cours de validité » est la condition : un registre absent ou
    périmé n'est pas un criblage, c'est une absence de criblage. Le contraire
    refuserait tout contrôle sur une base qui n'a jamais reçu d'import, et
    ferait dire au serveur ce qu'il ne sait pas."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    assert criblage.cribler(session, personne) == "indisponible"

    reponse = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )

    assert reponse.status_code == 201, reponse.text


# --- Le registre périmé n'est PAS une porte de sortie ----------------------
#
# La reconciliation sortait avant toute comparaison dès que le registre était
# indisponible ou périmé (plus de sept jours) : le conseiller pouvait alors
# répondre « aucune correspondance » et effacer le couperet sans aucune trace.
# Une panne de cron de huit jours le désarmait pour tout le réseau.
#
# CE QUI FERME LE TROU : les correspondances sont COPIÉES, jamais pointées
# (`models/criblage`), donc elles survivent au remplacement comme à la
# péremption du miroir. Ce que le dernier criblage connu a trouvé continue de
# mordre, registre à jour ou non.


def _perimer_le_registre(session: SessionSql, jours: int = 8) -> None:
    """Vieillit le dernier import au-delà de la péremption (sept jours)."""
    dernier = criblage.dernier_import(session)
    assert dernier is not None
    dernier.importe_le = aujourdhui_paris() - timedelta(days=jours)
    session.flush()


def test_une_correspondance_retenue_mord_meme_registre_perime(
    session: SessionSql, client: TestClient
) -> None:
    """Le cas de la panne de cron. Le registre est périmé, donc `cribler` rend
    « indisponible » ; la correspondance RETENUE sur cette personne, elle, est
    toujours en base et dit toujours la même chose."""
    _registre_utilisable(session, nom="LAMBERT")
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()
    criblage.statuer(session, trouvee, "retenue", None, "Identité confirmée")
    _perimer_le_registre(session)
    assert criblage.cribler(session, personne) == "indisponible"

    reponse = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )

    assert reponse.status_code == 422, reponse.text
    erreur = reponse.json()["erreur"]
    assert erreur["code"] == "criblage_moins_severe"
    assert erreur["details"]["gel_avoirs_crible"] == "correspondance_retenue"
    # Le message doit dire que le registre est périmé : sans ça le conseiller
    # cherche un import récent qui n'existe pas.
    assert erreur["details"]["registre_perime"] is True
    assert _envois(session, personne.id) == []


def test_une_correspondance_a_lever_mord_aussi_registre_perime(
    session: SessionSql, client: TestClient
) -> None:
    _registre_utilisable(session, nom="LAMBERT")
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    _perimer_le_registre(session)

    refusee = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )
    assert refusee.status_code == 422
    assert refusee.json()["erreur"]["code"] == "criblage_moins_severe"

    # Dire ce que la correspondance connue dit passe.
    acceptee = _poser(
        client,
        personne.id,
        reponses={**REPONSES, "gel_avoirs": "correspondance_a_lever"},
    )
    assert acceptee.status_code == 201, acceptee.text


def test_une_correspondance_levee_ne_mord_plus_registre_perime(
    session: SessionSql, client: TestClient
) -> None:
    """Une fois l'homonyme écarté par un humain, il ne bloque plus rien : le
    registre périmé redevient une simple absence de criblage."""
    _registre_utilisable(session, nom="LAMBERT")
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, personne)
    trouvee = session.execute(sa.select(CriblageCorrespondance)).scalars().one()
    criblage.statuer(session, trouvee, "levee", None, "Homonyme, date différente")
    _perimer_le_registre(session)

    reponse = _poser(
        client, personne.id, reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"}
    )
    assert reponse.status_code == 201, reponse.text


def test_le_criblage_non_reconcilie_laisse_une_trace_serveur(
    session: SessionSql, client: TestClient, caplog
) -> None:
    """Le cas irréductible : personne jamais criblée, registre indisponible.
    Le serveur ne peut rien affirmer et laisse passer - mais il l'ÉCRIT. Sans
    trace, une panne de cron désarmerait le contrôle en silence, et rien dans
    le dossier ne dirait qu'un couperet n'a pas pu être vérifié."""
    personne = make_personne(session, nom="Lambert", prenom="Pascal")
    assert criblage.cribler(session, personne) == "indisponible"

    with caplog.at_level(logging.INFO, logger="crm"):
        reponse = _poser(
            client,
            personne.id,
            reponses={**REPONSES, "gel_avoirs": "aucune_correspondance"},
        )

    assert reponse.status_code == 201, reponse.text
    traces = [
        enregistrement
        for enregistrement in caplog.records
        if getattr(enregistrement, "evenement", {}).get("type")
        == "lcbft_criblage_non_reconcilie"
    ]
    assert len(traces) == 1
    evenement = traces[0].evenement
    assert evenement["gel_avoirs_saisi"] == "aucune_correspondance"
    assert evenement["personne_id"] == str(personne.id)
    assert evenement["dernier_import_le"] is None


def test_aucune_trace_quand_le_criblage_a_pu_se_faire(
    session: SessionSql, client: TestClient, caplog
) -> None:
    """La trace dit « je n'ai pas pu vérifier », pas « j'ai vérifié » : sur un
    registre utilisable elle serait du bruit, et le bruit se cesse de lire."""
    _registre_utilisable(session)
    personne = make_personne(session, nom="Lambert", prenom="Pascal")

    with caplog.at_level(logging.INFO, logger="crm"):
        assert _poser(client, personne.id).status_code == 201

    assert not [
        enregistrement
        for enregistrement in caplog.records
        if getattr(enregistrement, "evenement", {}).get("type")
        == "lcbft_criblage_non_reconcilie"
    ]


# --- Le statut de LISTE, par lot --------------------------------------------


