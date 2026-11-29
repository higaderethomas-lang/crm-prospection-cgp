"""L'accord sur la civilité connue.

Constaté : le DER de Karine FERRAND (Mme) disait « Vous êtes entré en
relation », mot pour mot celui de Joseph CHARPENTIER (M.) ; DER, lettre de mission,
mandat et rapport des arbitrages écrivaient « Je soussigné(e) » ; le bilan
« Né(e) le » et « Divorcé(e) », quand le même dossier écrit « Madame, ».
L'écriture épicène ne reste que quand la civilité n'est pas connue.
"""

import pytest

from app.services.rapports import bilan, formats


@pytest.mark.parametrize(
    ("texte", "civilite", "attendu"),
    [
        ("Né(e) le", "M.", "Né le"),
        ("Né(e) le", "Mme", "Née le"),
        ("Né(e) le", "", "Né(e) le"),
        ("Né(e) le", None, "Né(e) le"),
        ("Veuf(ve)", "Mme", "Veuve"),
        ("Veuf(ve)", "M.", "Veuf"),
        ("Je soussigné(e)", "Mme", "Je soussignée"),
        ("Pacsé(e)", "M.", "Pacsé"),
        ("Célibataire", "Mme", "Célibataire"),
    ],
)
def test_accorder(texte, civilite, attendu) -> None:
    assert formats.accorder(texte, civilite) == attendu


@pytest.mark.parametrize(
    ("civilites", "attendu"),
    [
        (["Mme"], "Divorcée"),
        (["M.", "Mme"], "Divorcés"),
        (["Mme", "Mme"], "Divorcées"),
        (["M.", None], "Divorcé(e)"),
        ([None], "Divorcé(e)"),
    ],
)
def test_accorder_une_situation_du_foyer(civilites, attendu) -> None:
    assert formats.accorder_foyer("Divorcé(e)", civilites) == attendu


def test_le_soussigne_s_accorde_sur_le_signataire() -> None:
    assert formats.soussigne("Karine FERRAND", "Karine FERRAND", civilite="Mme") == (
        "Je soussignée Karine FERRAND"
    )
    assert formats.soussigne(
        "Karine FERRAND", "Bellerive Gestion", "Représentant légal", civilite="Mme"
    ) == "Je soussignée Karine FERRAND, représentant légal de Bellerive Gestion,"
    assert formats.soussigne("Karine FERRAND", "Karine FERRAND") == (
        "Je soussigné(e) Karine FERRAND"
    )


def test_le_der_accorde_l_entree_en_relation_et_l_attestation(session, utilisateur_dev) -> None:
    from app.models.organisation import Cabinet
    from tests.socle import ID_CABINET_DEV
    from app.services.rapports import der, donnees_der
    from tests.factories import completer_fiche_cabinet, make_personne
    from tests.lisible import lisible

    completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
    karine = make_personne(session, nom="Ferrand", prenom="Karine")
    karine.civilite = "Mme"
    session.flush()

    texte = lisible(der.construire_html(donnees_der.rassembler(session, utilisateur_dev, karine)))

    assert "Vous êtes entrée en relation" in texte
    assert "Je soussignée Karine FERRAND" in texte
    assert "soussigné(e)" not in texte


class TestUneSeuleLectureDeLaCivilite:
    """La civilité se lit à UNE source pour le bilan et le DER : la fiche du
    bilan d'abord, la ligne CRM à défaut (`signataire.civilite_de`)."""

    def test_la_fiche_du_bilan_d_abord_le_crm_a_defaut(self, session) -> None:
        from app.services.signataire import civilite_de, signataire_de
        from tests.factories import make_fiche_patrimoniale, make_personne

        karine = make_personne(session, nom="Ferrand", prenom="Karine")
        karine.civilite = "M."  # une ligne CRM fausse
        make_fiche_patrimoniale(session, karine, {"personne1": {"civilite": "Mme"}})
        charpentier = make_personne(session, nom="Charpentier", prenom="Joseph")
        charpentier.civilite = "M."
        session.flush()

        assert civilite_de(session, karine) == "Mme"
        assert signataire_de(session, karine)["civilite"] == "Mme"
        assert civilite_de(session, charpentier) == "M."

    def test_le_bilan_prend_la_civilite_du_crm_a_defaut(
        self, session, utilisateur_dev
    ) -> None:
        from app.services.rapports import bilan, donnees_bilan
        from tests.factories import make_fiche_patrimoniale, make_personne

        charpentier = make_personne(session, nom="Charpentier", prenom="Joseph")
        charpentier.civilite = "M."
        make_fiche_patrimoniale(session, charpentier, {"personne1": {"dateNaissance": "1958-01-01"}})
        session.flush()

        html = bilan.construire_html(donnees_bilan.rassembler(session, utilisateur_dev, charpentier))

        assert "Né le" in html
        assert "Né(e) le" not in html

    def test_le_der_d_une_societe_s_accorde_sur_la_societe(
        self, session, utilisateur_dev
    ) -> None:
        """« Vous êtes entré en relation » : c'est la société qui entre en
        relation, pas son représentant (« entrée »). L'attestation, elle,
        reste celle de qui signe."""
        from app.models.organisation import Cabinet
        from tests.socle import ID_CABINET_DEV
        from app.services.rapports import der, donnees_der
        from tests.factories import completer_fiche_cabinet, make_personne
        from tests.lisible import lisible

        completer_fiche_cabinet(session, session.get(Cabinet, ID_CABINET_DEV))
        texier = make_personne(session, nom="Texier", prenom="Denis")
        texier.civilite = "M."
        societe = make_personne(session, nom="Alizé Gestion", prenom=None)
        societe.nature = "morale"
        societe.dirigeant_id = texier.id
        session.flush()

        texte = lisible(der.construire_html(donnees_der.rassembler(session, utilisateur_dev, societe)))

        assert "Vous êtes entrée en relation" in texte
        assert "Je soussigné Denis TEXIER" in texte


def test_le_bilan_accorde_la_naissance_de_chaque_membre() -> None:
    html = bilan._bloc_membre({"civilite": "Mme", "prenom": "Karine", "nom": "Ferrand"}, "Karine")
    assert "Née le" in html
    assert "Né(e)" not in html
    html = bilan._bloc_membre({"prenom": "Eliane", "nom": "Rocher"}, "Eliane")
    assert "Né(e) le" in html
