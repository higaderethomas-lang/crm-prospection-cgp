"""Le déclenchement CONDITIONNEL du LCB-FT.

Quand il n'y a pas besoin, rien ne sort ; quand il y a besoin, le contrôle
sort automatiquement. Le contrôle client reste dû à l'entrée en relation ;
les cas de vigilance (résidence fiscale hors de France, PPE, gel) disent en
plus pourquoi, et la fiche pré-remplit les réponses.
"""

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import CriblageCorrespondance
from app.models.organisation import Utilisateur
from app.models.reglementaire import DossierReglementaire, PieceDossier
from app.services import criblage
from app.services import lcbft_declenchement as declenchement
from app.services.horloge import aujourdhui_paris
from tests.factories import make_fiche_patrimoniale, make_prospect_avec_opportunite

DOSSIER_STANDARD_LCBFT = {"personne1": {"residenceFiscale": "france", "ppe": False, "statutPro": "Salarié(e)"}}
NON_RESIDENT = {"personne1": {"residenceFiscale": "hors_ue"}}


# --- Le service, fonction pure sur le bilan et les montants ----------------


class TestLesCasQuiDeclenchent:
    def test_un_dossier_standard_ne_declenche_rien(self) -> None:
        assert declenchement.motifs_client(DOSSIER_STANDARD_LCBFT) == []

    def test_un_bilan_vide_ne_declenche_rien(self) -> None:
        """Ne pas savoir n'est pas savoir : sans état civil, rien ne sort."""
        assert declenchement.motifs_client({}) == []

    def test_la_residence_fiscale_etrangere_declenche(self) -> None:
        motifs = declenchement.motifs_client(NON_RESIDENT)
        assert [m.motif for m in motifs] == ["residence_fiscale_etrangere"]
        motifs_ue = declenchement.motifs_client({"personne1": {"residenceFiscale": "ue_eee"}})
        assert [m.motif for m in motifs_ue] == ["residence_fiscale_etrangere"]

    def test_la_ppe_declenche(self) -> None:
        motifs = declenchement.motifs_client({"personne1": {"ppe": True}})
        assert [m.motif for m in motifs] == ["ppe"]


    def test_la_ppe_du_conjoint_declenche_et_le_nomme(self) -> None:
        """Mémo : « PPE (client, proche ou bénéficiaire effectif) ». La fiche
        saisit la PPE du conjoint (`personne2`) ; elle compte, et le motif dit
        qui déclenche."""
        motifs = declenchement.motifs_client({**DOSSIER_STANDARD_LCBFT, "personne2": {"ppe": True}})
        assert [(m.motif, m.libelle) for m in motifs] == [
            ("ppe_conjoint", "Conjoint personne politiquement exposée")
        ]

    def test_la_residence_fiscale_etrangere_du_conjoint_declenche(self) -> None:
        motifs = declenchement.motifs_client(
            {**DOSSIER_STANDARD_LCBFT, "personne2": {"residenceFiscale": "ue_eee"}}
        )
        assert [m.motif for m in motifs] == ["residence_fiscale_etrangere_conjoint"]
        assert "conjoint" in motifs[0].libelle

    def test_le_client_et_le_conjoint_gardent_chacun_leur_motif(self) -> None:
        motifs = declenchement.motifs_client(
            {"personne1": {"ppe": True}, "personne2": {"ppe": True, "residenceFiscale": "hors_ue"}}
        )
        assert [m.motif for m in motifs] == [
            "ppe", "residence_fiscale_etrangere_conjoint", "ppe_conjoint",
        ]

    def test_un_conjoint_standard_ne_declenche_rien(self) -> None:
        assert declenchement.motifs_client(
            {**DOSSIER_STANDARD_LCBFT, "personne2": {"residenceFiscale": "france", "ppe": False}}
        ) == []


class TestCeQueLaFicheImpose:
    def test_la_residence_et_la_ppe_pre_remplissent_le_controle(self) -> None:
        prefill = declenchement.prefill_client({"personne1": {"residenceFiscale": "hors_ue", "ppe": True}})
        assert prefill == {"residence_fiscale": "hors_ue", "ppe": "client"}

    def test_une_ppe_decochee_n_impose_pas_non(self) -> None:
        """Répondre « non » à la place du conseiller serait une réponse
        inventée : une case décochée n'impose rien.

        Préremplir par défaut tout ce qui peut l'être ne change pas ce cas-là :
        `ppe` vaut `false` avant toute saisie, il ne distingue pas « non »
        de « jamais posée »."""
        assert declenchement.prefill_client({"personne1": {"ppe": False}}) == {}

    def test_le_statut_professionnel_pre_remplit_la_situation(self) -> None:
        """Le vocabulaire de la fiche est
        plus fin que celui du questionnaire : le rapprochement est celui du
        sens, et le champ reste modifiable."""
        for statut, attendu in [
            ("Salarié(e)", "salarie"),
            ("Fonctionnaire", "salarie"),
            ("TNS", "independant"),
            ("Profession libérale", "independant"),
            ("Dirigeant(e) de société", "dirigeant"),
            ("Retraité(e)", "retraite"),
            ("Sans activité", "sans_activite"),
            ("Demandeur d'emploi", "sans_activite"),
        ]:
            prefill = declenchement.prefill_client({"personne1": {"statutPro": statut}})
            assert prefill == {"situation_professionnelle": attendu}, statut

    def test_un_statut_absent_ou_inconnu_n_impose_rien(self) -> None:
        assert declenchement.prefill_client({"personne1": {"statutPro": ""}}) == {}
        assert declenchement.prefill_client({"personne1": {}}) == {}
        assert declenchement.prefill_client({"personne1": {"statutPro": "Pirate"}}) == {}

    def test_la_ppe_du_conjoint_pre_remplit_proche(self) -> None:
        """La fiche saisit la PPE du conjoint
        (`personne2.ppe`), le questionnaire a la valeur qui la dit
        (`PPE_CAS` : « Un membre de sa famille ou un proche »)."""
        prefill = declenchement.prefill_client({"personne2": {"ppe": True}})
        assert prefill == {"ppe": "proche"}

    def test_le_client_ppe_l_emporte_sur_le_conjoint(self) -> None:
        """Jamais d'écrasement d'une clé déjà posée : client et conjoint
        tous deux PPE, la réponse reste « client », la plus directe."""
        prefill = declenchement.prefill_client(
            {"personne1": {"ppe": True}, "personne2": {"ppe": True}}
        )
        assert prefill["ppe"] == "client"

    def test_un_conjoint_non_ppe_ou_absent_n_impose_rien(self) -> None:
        assert declenchement.prefill_client({"personne2": {"ppe": False}}) == {}
        assert declenchement.prefill_client({"personne2": {}}) == {}


class TestCeQueLeDossierImpose:
    """Tout ce qui peut être prérempli l'est. L'origine des fonds du dossier
    réglementaire est un texte
    LIBRE : seule une formulation sans double lecture se traduit."""

    def test_les_textes_surs_se_traduisent(self) -> None:
        for texte, attendu in [
            ("Revenus d'activité", "revenus_activite"),
            ("salaire", "revenus_activite"),
            ("Épargne", "epargne"),
            ("épargne constituée", "epargne"),
            ("Cession d'actifs", "cession_actifs"),
            ("Succession ou donation", "succession_donation"),
            ("succession", "succession_donation"),
            ("Héritage", "succession_donation"),
            ("indemnité", "indemnite"),
        ]:
            assert declenchement.origine_fonds_depuis_texte(texte) == attendu, texte

    def test_un_texte_ambigu_ou_vide_n_impose_rien(self) -> None:
        """Traduire une phrase composée ou un texte inconnu répondrait à la
        place du conseiller - et rien ne se classe en « autre »."""
        for texte in [
            "épargne et succession",
            "vente de la maison de Deauville",
            "autre",
            "",
            "   ",
            None,
            12_000,
        ]:
            assert declenchement.origine_fonds_depuis_texte(texte) is None, texte


# --- Ce que l'API sert ------------------------------------------------------


def _etat_lcbft(client: TestClient, personne_id) -> dict:
    reponse = client.get(f"/api/v1/personnes/{personne_id}/lcbft")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_la_ppe_du_conjoint_fait_sortir_le_lcbft(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    """Le foyer est une seule fiche : la PPE saisie sur le conjoint déclenche
    le contrôle client, avec le motif qui le nomme."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(
        session, personne, {**DOSSIER_STANDARD_LCBFT, "personne2": {"ppe": True}}
    )
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    assert etat["requis"] is True
    assert [m["libelle"] for m in etat["motifs"]] == ["Conjoint personne politiquement exposée"]
    # Et la réponse arrive pré-remplie, dans le vocabulaire du questionnaire.
    assert etat["prefill"]["ppe"] == "proche"


def _piece_identite(session: SessionSql, personne_id: uuid.UUID) -> PieceDossier:
    piece = PieceDossier(
        personne_id=personne_id,
        type="autre",
        type_piece="piece_identite",
        nom_fichier="cni.pdf",
        chemin_stockage=f"pieces/{uuid.uuid4()}.pdf",
        taille_octets=10,
        mime="application/pdf",
    )
    session.add(piece)
    session.flush()
    return piece


def test_le_dossier_reglementaire_et_la_piece_deposee_pre_remplissent(
    session: SessionSql, client: TestClient
) -> None:
    """L'origine des fonds écrite au dossier
    réglementaire (texte sûr) et la pièce d'identité déposée arrivent
    pré-remplies au contrôle client, SANS écraser ce que la fiche impose."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(session, personne, NON_RESIDENT)
    session.add(
        DossierReglementaire(
            personne_id=personne.id, donnees={"lcbft": {"origineFonds": "Épargne"}}
        )
    )
    _piece_identite(session, personne.id)
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    assert etat["prefill"] == {
        "residence_fiscale": "hors_ue",
        "origine_fonds": "epargne",
        "identite_verifiee": True,
    }


def test_un_texte_libre_ambigu_et_une_piece_supprimee_n_imposent_rien(
    session: SessionSql, client: TestClient
) -> None:
    """L'absence n'est pas une donnée : un texte que la table ne connaît pas
    ne préremplit pas l'origine, une pièce retirée du dossier ne vaut pas
    identité vérifiée - et jamais de « false » inventé."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(session, personne, NON_RESIDENT)
    session.add(
        DossierReglementaire(
            personne_id=personne.id,
            donnees={"lcbft": {"origineFonds": "épargne et succession"}},
        )
    )
    piece = _piece_identite(session, personne.id)
    piece.supprime_le = datetime.now(timezone.utc)
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    assert etat["prefill"] == {"residence_fiscale": "hors_ue"}


# --- Une correspondance au registre des gels déclenche, elle aussi ----------


def _armer_le_registre(session: SessionSql, nom: str, prenom: str) -> None:
    criblage.remplacer_le_registre(
        session,
        {
            "Publications": {
                "DatePublication": aujourdhui_paris().isoformat(),
                "PublicationDetail": [
                    {
                        "IdRegistre": 4240,
                        "Nature": "Personne physique",
                        "Nom": nom,
                        "RegistreDetail": [
                            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": prenom}]},
                            {"TypeChamp": "MOTIFS", "Valeur": [{"Motifs": "Gel européen."}]},
                        ],
                    }
                ],
            }
        },
    )


def test_une_correspondance_a_lever_fait_sortir_le_lcbft_client(
    session: SessionSql, client: TestClient
) -> None:
    """Le trou que ce motif bouche : une personne rapprochée du registre des
    gels mais au dossier par ailleurs standard n'avait AUCUN contrôle dû, et
    `rlab_manquant` laissait signer."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(session, personne, DOSSIER_STANDARD_LCBFT)
    _armer_le_registre(session, "LAMBERT", "Pascal")
    criblage.cribler(session, personne)
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    assert etat["requis"] is True
    assert [m["motif"] for m in etat["motifs"]] == ["correspondance_gel_a_lever"]


def test_une_correspondance_levee_ne_declenche_plus(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    """Un humain a tranché : répéter le motif crierait pour rien."""
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(session, personne, DOSSIER_STANDARD_LCBFT)
    _armer_le_registre(session, "LAMBERT", "Pascal")
    criblage.cribler(session, personne)
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalar_one()
    criblage.statuer(session, ligne, "levee", utilisateur_dev.id, "Homonyme, dates disjointes.")
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    # Plus de motif de gel, mais le contrôle client reste dû (entrée en relation).
    assert [m["motif"] for m in etat["motifs"]] == ["entree_en_relation"]


def test_une_correspondance_retenue_declenche_et_le_dit(
    session: SessionSql, client: TestClient, utilisateur_dev: Utilisateur
) -> None:
    personne, _ = make_prospect_avec_opportunite(session, nom="Lambert", prenom="Pascal")
    make_fiche_patrimoniale(session, personne, DOSSIER_STANDARD_LCBFT)
    _armer_le_registre(session, "LAMBERT", "Pascal")
    criblage.cribler(session, personne)
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == personne.id
        )
    ).scalar_one()
    criblage.statuer(session, ligne, "retenue", utilisateur_dev.id, "Identité confirmée.")
    session.commit()

    etat = _etat_lcbft(client, personne.id)
    assert etat["requis"] is True
    assert [m["motif"] for m in etat["motifs"]] == ["correspondance_gel_retenue"]


# --- Une société lit les personnes qui la portent ---------------------------


def test_une_societe_lit_le_gel_la_ppe_et_le_pays_de_ses_personnes(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """La société n'a pas d'état civil : sans les personnes liées, sa fiche
    ne préremplirait rien et le gel retenu de son dirigeant ne déclencherait
    aucun motif."""
    from app.models.crm import BeneficiaireEffectif
    from tests.factories import make_personne

    _armer_le_registre(session, "LAMBERT", "Pascal")
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    criblage.cribler(session, dirigeant)
    ligne = session.execute(
        sa.select(CriblageCorrespondance).where(
            CriblageCorrespondance.personne_id == dirigeant.id
        )
    ).scalar_one()
    criblage.statuer(session, ligne, "retenue", utilisateur_dev.id, "Identité confirmée par la pièce.")
    beneficiaire = make_personne(session, nom="Guillot", prenom="Bruno")
    make_fiche_patrimoniale(
        session, beneficiaire, {"personne1": {"ppe": True, "nationalite": "syrienne"}}
    )
    societe = make_personne(session, nom="ACME", prenom=None)
    societe.nature = "morale"
    societe.dirigeant_id = dirigeant.id
    session.add(BeneficiaireEffectif(societe_id=societe.id, personne_id=beneficiaire.id))
    session.flush()

    resultat = declenchement.declenchement_client(session, utilisateur_dev, societe)

    assert "correspondance_gel_retenue" in [m.motif for m in resultat.motifs]
    assert resultat.prefill["ppe"] == "beneficiaire_effectif"
    assert resultat.prefill["pays_liste"] == "surveillance_renforcee"


def test_une_personne_physique_ne_lit_que_sa_fiche(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    from tests.factories import make_personne

    personne = make_personne(session, nom="Guillot", prenom="Bruno")

    assert declenchement.prefill_societe(session, utilisateur_dev, personne) == {}


