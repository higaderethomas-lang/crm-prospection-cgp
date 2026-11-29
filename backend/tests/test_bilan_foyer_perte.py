"""Les trois portes par lesquelles un bilan de foyer se faisait effacer.

La cause était unique : la fiche servie à un membre change SANS que ce
membre ait rien fait (un rattachement, un choix de bilan, une saisie sur
l'autre fiche), l'écran garde son document en cache, et sa sauvegarde
automatique renvoie ce document PÉRIMÉ. Le `PUT` remplaçant intégralement,
les clés communes vides du périmé partaient sur la ligne de
référence et écrasaient le bilan du couple, sans une erreur.

Ces trois séquences sont rejouées ici de bout en bout, telles que l'écran
les produit : on LIT la fiche, on joue le geste, puis on renvoie le
document lu avec la version lue. Le serveur doit refuser en 409, et le
bilan du couple doit être intact après le refus.

Personnages fictifs :
Géraldine et Pierre Vasseur.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from tests.factories import make_fiche_patrimoniale, make_foyer, make_personne

# Le document que l'écran renvoie : la forme complète de `FicheData`, clés
# communes comprises, à leur valeur par défaut tant que rien n'a été saisi.
# C'est ce qui rendait la perte silencieuse : un document « vide » n'est pas
# un document muet, il porte des clés communes vides.
DOCUMENT_VIERGE: dict = {
    "personne1": {"nom": "Vasseur", "prenom": "Pierre"},
    "personne2": {"nom": "", "prenom": ""},
    "biensImmobiliers": [],
    "placementsFinanciers": [],
    "creditsEnCours": [],
    "societes": [],
    "liquidites": "",
    "liquiditesPersonne1": "",
    "liquiditesPersonne2": "",
    "impotRevenu": "",
    "tmi": "",
    "objectifs": [],
}


def _lire(client: TestClient, personne_id: uuid.UUID) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/fiche-patrimoniale")
    assert reponse.status_code == 200
    return reponse.json()


def _version(corps: dict) -> dict:
    """La version du document lu, telle que l'écran la garde et la renvoie :
    son horodatage et le membre qui le portait."""
    return {
        "updated_at": corps["updated_at"],
        "bilan_personne_id": corps["bilan_personne_id"],
    }


def _enregistrer(
    client: TestClient, personne_id: uuid.UUID, donnees: dict, version: dict
):
    return client.put(
        f"/api/v1/personnes/{personne_id}/fiche-patrimoniale",
        json={"donnees": donnees, **version},
    )


def _bilan_de_geraldine(donnees: dict) -> dict:
    return {
        **DOCUMENT_VIERGE,
        "personne1": {"nom": "Vasseur", "prenom": "Géraldine"},
        **donnees,
    }


def test_rattacher_puis_taper_n_efface_plus_le_bilan_du_conjoint(
    session: SessionSql, client: TestClient
) -> None:
    """Porte 1. Géraldine porte 500 000 euros de liquidités et une résidence
    principale, Pierre n'a jamais rien saisi. Le conseiller ouvre la fiche de
    Pierre, rattache Géraldine, puis tape un caractère : l'écran renvoie le
    document vide qu'il avait chargé avant le rattachement."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="prospect", nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(
        session,
        geraldine,
        _bilan_de_geraldine(
            {
                "liquidites": "500000",
                "biensImmobiliers": [
                    {"type": "Résidence principale", "valeur": "400000"}
                ],
            }
        ),
    )

    # 1. La fiche de Pierre est chargée : vide, et c'est la sienne.
    vue_par_l_ecran = _lire(client, pierre.id)
    assert vue_par_l_ecran["donnees"] == {}

    # 2. Le conseiller rattache Géraldine depuis cette fiche.
    reponse = client.post(
        f"/api/v1/personnes/{pierre.id}/foyer/rattacher",
        json={"autre_personne_id": str(geraldine.id)},
    )
    assert reponse.status_code == 200

    # 3. Il tape un caractère : la sauvegarde automatique part avec le
    #    document et la version d'AVANT le rattachement.
    refus = _enregistrer(
        client, pierre.id, DOCUMENT_VIERGE, _version(vue_par_l_ecran)
    )

    assert refus.status_code == 409
    assert refus.json()["erreur"]["code"] == "fiche_perimee"
    bilan = _lire(client, geraldine.id)["donnees"]
    assert bilan["liquidites"] == "500000"
    assert bilan["biensImmobiliers"] == [
        {"type": "Résidence principale", "valeur": "400000"}
    ]


def test_choisir_le_bilan_puis_taper_n_efface_plus_celui_qu_on_vient_de_choisir(
    session: SessionSql, client: TestClient
) -> None:
    """Porte 2. Les deux membres ont un bilan rempli, l'écran demande lequel
    fait foi. Le conseiller, sur la fiche de Pierre, désigne celui de
    Géraldine, puis tape : le bilan qu'il vient de retenir se faisait écraser
    par celui qu'il venait d'écarter."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(
        session,
        geraldine,
        _bilan_de_geraldine(
            {
                "liquidites": "200000",
                "biensImmobiliers": [
                    {"type": "Résidence principale", "valeur": "400000"}
                ],
            }
        ),
    )
    bilan_de_pierre = {**DOCUMENT_VIERGE, "liquidites": "75000"}
    make_fiche_patrimoniale(session, pierre, bilan_de_pierre)
    make_foyer(session, geraldine, pierre)

    # 1. La fiche de Pierre est chargée : tant que le choix n'est pas fait,
    #    chacun garde la sienne.
    vue_par_l_ecran = _lire(client, pierre.id)
    assert vue_par_l_ecran["choix_bilan_requis"] is True
    assert vue_par_l_ecran["donnees"]["liquidites"] == "75000"

    # 2. Le conseiller tranche en faveur de Géraldine.
    reponse = client.put(
        f"/api/v1/personnes/{pierre.id}/foyer/bilan",
        json={"bilan_personne_id": str(geraldine.id)},
    )
    assert reponse.status_code == 200

    # 3. Il tape : le document de Pierre repart tel qu'il était affiché.
    refus = _enregistrer(
        client, pierre.id, bilan_de_pierre, _version(vue_par_l_ecran)
    )

    assert refus.status_code == 409
    assert refus.json()["erreur"]["code"] == "fiche_perimee"
    bilan = _lire(client, pierre.id)["donnees"]
    assert bilan["liquidites"] == "200000"
    assert bilan["biensImmobiliers"] == [
        {"type": "Résidence principale", "valeur": "400000"}
    ]
    # Et le bilan écarté n'a pas bougé non plus.
    conserve = client.get(
        f"/api/v1/personnes/{pierre.id}/fiche-patrimoniale?propre=true"
    ).json()
    assert conserve["donnees"]["liquidites"] == "75000"


def test_basculer_d_une_fiche_a_l_autre_n_efface_plus_la_saisie_de_l_autre(
    session: SessionSql, client: TestClient
) -> None:
    """Porte 3. Le geste attendu : remplir monsieur, puis madame,
    pendant le même rendez-vous. Le conseiller saisit sur la fiche de Pierre,
    revient sur celle de Géraldine restée en cache, et tape."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="client", nom="Vasseur", prenom="Pierre")
    make_foyer(session, geraldine, pierre)
    document_du_foyer = _bilan_de_geraldine({"liquidites": "20000"})
    make_fiche_patrimoniale(session, geraldine, document_du_foyer)

    # 1. La fiche de Géraldine est ouverte, puis laissée en cache.
    vue_par_l_ecran = _lire(client, geraldine.id)
    assert vue_par_l_ecran["donnees"]["liquidites"] == "20000"

    # 2. Le conseiller bascule sur la fiche de Pierre et corrige le montant.
    vue_de_pierre = _lire(client, pierre.id)
    assert vue_de_pierre["bilan_partage"] is True
    accepte = _enregistrer(
        client,
        pierre.id,
        {**DOCUMENT_VIERGE, "liquidites": "999999"},
        _version(vue_de_pierre),
    )
    assert accepte.status_code == 200

    # 3. Il revient sur la fiche de Géraldine, servie par le cache, et tape.
    refus = _enregistrer(
        client, geraldine.id, document_du_foyer, _version(vue_par_l_ecran)
    )

    assert refus.status_code == 409
    assert refus.json()["erreur"]["code"] == "fiche_perimee"
    assert _lire(client, geraldine.id)["donnees"]["liquidites"] == "999999"
    assert _lire(client, pierre.id)["donnees"]["liquidites"] == "999999"


def test_la_version_relue_apres_un_refus_est_acceptee(
    session: SessionSql, client: TestClient
) -> None:
    """Le refus ne bloque pas le conseiller : il relit, rebase sa saisie et
    renvoie. Sans ça, un 409 tournerait en boucle et la fiche deviendrait
    ineditable."""
    geraldine = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    pierre = make_personne(session, statut="prospect", nom="Vasseur", prenom="Pierre")
    make_fiche_patrimoniale(
        session, geraldine, _bilan_de_geraldine({"liquidites": "500000"})
    )
    perimee = _lire(client, pierre.id)
    client.post(
        f"/api/v1/personnes/{pierre.id}/foyer/rattacher",
        json={"autre_personne_id": str(geraldine.id)},
    )
    assert (
        _enregistrer(client, pierre.id, DOCUMENT_VIERGE, _version(perimee)).status_code
        == 409
    )

    fraiche = _lire(client, pierre.id)
    fusionnee = {**fraiche["donnees"], "impotRevenu": "9000"}
    accepte = _enregistrer(client, pierre.id, fusionnee, _version(fraiche))

    assert accepte.status_code == 200
    bilan = _lire(client, geraldine.id)["donnees"]
    assert bilan["liquidites"] == "500000"
    assert bilan["impotRevenu"] == "9000"


def test_une_fiche_sans_foyer_reste_protegee_par_sa_propre_version(
    session: SessionSql, client: TestClient
) -> None:
    """Le verrou ne connaît pas le foyer : il compare la version du document
    servi. Deux onglets sur la même personne, le second écrit par-dessus le
    premier, le premier est refusé au lieu d'annuler la correction."""
    personne = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    make_fiche_patrimoniale(session, personne, {"liquidites": "100000"})
    onglet_a = _lire(client, personne.id)
    onglet_b = _lire(client, personne.id)

    assert (
        _enregistrer(
            client, personne.id, {"liquidites": "500000"}, _version(onglet_b)
        ).status_code
        == 200
    )
    refus = _enregistrer(
        client, personne.id, {"taxeFonciere": "3500"}, _version(onglet_a)
    )

    assert refus.status_code == 409
    assert _lire(client, personne.id)["donnees"]["liquidites"] == "500000"


def test_deux_enregistrements_croises_le_second_est_refuse_sous_le_verrou(
    session: SessionSql, client: TestClient, monkeypatch
) -> None:
    """Deux conseillers enregistrent la même
    fiche dans la même seconde, les deux `PUT` rendaient 200 et la saisie du
    premier disparaissait pendant que son écran affichait « Enregistré ».

    Le contrôle de version se faisait AVANT le `FOR UPDATE` d'`ecrire_bilan` :
    le second lisait la version d'avant, attendait le verrou, puis écrasait.
    On rejoue ici l'entrelacement : l'autre écriture est committée pendant que
    ce `PUT` attend le verrou, c'est-à-dire juste avant que la ligne lui soit
    rendue. Le contrôle fait SOUS le verrou la voit et refuse en 409."""
    import sqlalchemy as sa

    from app.models.crm import FichePatrimoniale
    from app.services import bilan_foyer

    personne = make_personne(session, statut="client", nom="Vasseur", prenom="Géraldine")
    make_fiche_patrimoniale(session, personne, {"liquidites": "100000"})
    lu = _lire(client, personne.id)

    original = bilan_foyer._ligne_de_bilan
    deja = {"fait": False}

    def ligne_apres_l_autre_ecriture(session_, personne_id, **options):
        if options.get("verrouiller") and not deja["fait"]:
            deja["fait"] = True
            # La ligne déjà chargée par CETTE requête, avant l'attente du
            # verrou : c'est elle qui garderait la version d'avant.
            session_.get(FichePatrimoniale, personne_id)
            session_.execute(
                sa.update(FichePatrimoniale)
                .where(FichePatrimoniale.personne_id == personne_id)
                .values(
                    donnees={"liquidites": "100000", "secteurActivite": "Banque"},
                    updated_at=sa.func.clock_timestamp(),
                )
                .execution_options(synchronize_session=False)
            )
            # Pas d'`expire_all` : la ligne déjà chargée par la lecture garde
            # la version d'avant, exactement comme une session qui l'aurait
            # lue avant d'attendre le verrou. Le `FOR UPDATE` la relit.
        return original(session_, personne_id, **options)

    monkeypatch.setattr(bilan_foyer, "_ligne_de_bilan", ligne_apres_l_autre_ecriture)
    refus = _enregistrer(
        client, personne.id, {"liquidites": "100000", "employeur": "X"}, _version(lu)
    )
    monkeypatch.undo()

    assert refus.status_code == 409
    assert _lire(client, personne.id)["donnees"]["secteurActivite"] == "Banque"
