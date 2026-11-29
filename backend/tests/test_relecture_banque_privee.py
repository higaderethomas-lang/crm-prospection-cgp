"""Relecture « banque privée » des documents remis au client.

Chaque document a été relu comme le lirait un directeur de banque privée qui
le remet en rendez-vous. Ces gardes tiennent ce qui a été corrigé : une
redite, un mot de l'outil, une majuscule criée, un contresens. Elles portent
sur les exemplaires nourris de `documents_de_reference`, ceux de la planche.
"""

import re
from dataclasses import replace

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet
from tests.socle import ID_CABINET_DEV
from app.services.rapports import mentions
from tests import documents_de_reference as reference


def _texte(html: str) -> str:
    """Le texte imprimé : ni la feuille de style, ni les balises."""
    corps = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", corps))


def test_le_service_reclamation_ne_se_nomme_qu_une_fois(session: SessionSql) -> None:
    identite = mentions.depuis_cabinet(session.get(Cabinet, ID_CABINET_DEV))
    for adresse in (
        "Service réclamation, 12 rue de la Bourse, 75002 Paris",
        "12 rue de la Bourse, 75002 Paris",
    ):
        identite = replace(identite, reclamation_adresse=adresse)
        assert mentions.adresse_reclamation(identite) == (
            "Service réclamation, 12 rue de la Bourse, 75002 Paris"
        )


def test_der_et_lettre_de_mission_sans_service_double(
    session: SessionSql, utilisateur_dev
) -> None:
    for nom in ("der", "lettre-mission"):
        texte = _texte(reference.SUR_UTILISATEUR[nom](session, utilisateur_dev))
        assert "Service réclamation, Service réclamation" not in texte, nom
        # Le même canal se nomme pareil partout : « Courriel », comme le médiateur.
        assert "Par mail" not in texte and "Par courriel" in texte, nom


def test_les_rapports_lcbft_parlent_au_lecteur_pas_a_l_outil(
    session: SessionSql, utilisateur_dev
) -> None:
    for nom in ("lcb-ft-client",):
        texte = _texte(reference.SUR_UTILISATEUR[nom](session, utilisateur_dev))
        assert "figé" not in texte, nom
        assert "STANDARD" not in texte and "RENFORCÉE" not in texte, nom
        assert "Rapport établi par" not in texte, nom
        assert "mouvement d'argent" not in texte, nom


def test_le_bilan_ne_dit_qu_une_fois_ce_qu_il_dit(
    session: SessionSql, utilisateur_dev
) -> None:
    texte = _texte(reference.html_bilan(session, utilisateur_dev))
    assert "Un net saisi l'emporte toujours" not in texte
    # La source des chiffres est dite en couverture, une seule fois.
    assert texte.count("éléments communiqués par le client") == 1
    # Le seuil d'endettement : dans la tuile de synthèse et sur la jauge.
    assert "selon la méthode retenue par le cabinet ; seuil" not in texte
    assert not re.search(r"page \d+-\d+", texte)
    assert "R0" not in texte


def test_la_lettre_de_mission_ne_redit_pas_l_orias_des_parties(
    session: SessionSql, utilisateur_dev
) -> None:
    html = reference.html_lettre_mission(session, utilisateur_dev)
    parties = _texte(html.split("Article 1")[0].split("Identification des parties")[-1])
    assert "ORIAS" not in parties
    assert "ORIAS" in _texte(html.split("Article 2")[1])


def test_le_representant_d_une_societe_s_ecrit_en_minuscule(
    session: SessionSql, utilisateur_dev
) -> None:
    """« Denis TEXIER, Représentant légal » dans le tableau des parties : la
    qualité est un nom commun, comme dans l'attestation."""
    from app.services.rapports import donnees_lettre_mission, lettre_mission
    from tests.factories import completer_fiche_cabinet, make_personne

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    dirigeant = make_personne(session, prenom="Denis", nom="Texier")
    societe = make_personne(session, prenom="", nom="Manufacture Vercors")
    societe.nature = "morale"
    societe.dirigeant_id = dirigeant.id
    session.flush()
    texte = _texte(lettre_mission.construire_html(
        donnees_lettre_mission.rassembler(session, utilisateur_dev, societe)
    ))
    assert "Denis TEXIER, représentant légal" in texte
    assert "Représentant légal" not in texte


def test_une_qualite_en_sigle_garde_ses_capitales() -> None:
    from app.services.rapports import formats

    assert formats.minuscule_initiale("Représentant légal") == "représentant légal"
    assert formats.minuscule_initiale("PDG") == "PDG"
    assert formats.soussigne("Denis TEXIER", "Alpha SAS", "DG") == (
        "Je soussigné(e) Denis TEXIER, DG d'Alpha SAS,"
    )


def test_une_duree_de_moins_d_un_an_se_dit_en_mois() -> None:
    from app.services.rapports import formats

    assert formats.duree(0.5) == "6 mois"
    assert formats.duree(1) == "1 an"
