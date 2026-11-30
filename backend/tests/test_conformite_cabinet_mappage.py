"""Schéma de la conformité cabinet (migration 0002) et mappage pièce x agrément."""

from datetime import datetime, timezone

from app.models.conformite_cabinet import PieceCabinet
from app.models.notification import Notification
from app.models.emails import EmailProgramme
from tests.factories import make_cabinet, make_utilisateur


class TestSchema:
    def test_colonnes_et_tables(self, session):
        cabinet = make_cabinet(session)
        session.refresh(cabinet)
        # Pas d'IOBSP : aucune colonne. Le CIF existe, faux par défaut.
        assert cabinet.agrement_cif is False
        assert not hasattr(cabinet, "agrement_iobsp")
        assert not hasattr(cabinet, "categorie_orias_credit")
        assert cabinet.association is None
        assert cabinet.categorie_orias_assurance is None
        assert cabinet.evaluation_periodique_souscrite is False
        assert cabinet.assureurs_plus_33_pct == []

        user = make_utilisateur(session, cabinet)
        piece = PieceCabinet(
            cabinet_id=cabinet.id,
            type_piece="kbis",
            etat="lue",
            fichier_cle="pieces-cabinet/x.pdf",
            nom_fichier="x.pdf",
            mime="application/pdf",
            taille_octets=10,
            depose_par=user.id,
        )
        session.add(piece)
        session.add(
            Notification(
                utilisateur_id=user.id,
                cabinet_id=cabinet.id,
                type="conformite_cabinet",
                titre="t",
                corps="c",
                cle="k1",
            )
        )
        session.add(
            EmailProgramme(
                personne_id=None,
                type="alerte_conformite_cabinet",
                destinataire="a@b.fr",
                sujet="s",
                corps="c",
                envoyer_le=datetime.now(timezone.utc),
            )
        )
        session.flush()
        session.refresh(piece)
        assert piece.valeurs == {} and piece.valeurs_lues == {}
        assert piece.statuts_couverts == []
        assert piece.depose_le is not None


def test_une_seule_validee_hors_formation(session):
    import pytest
    from sqlalchemy.exc import IntegrityError

    cabinet = make_cabinet(session)

    def piece(type_piece, etat="validee"):
        return PieceCabinet(
            cabinet_id=cabinet.id, type_piece=type_piece, etat=etat,
            fichier_cle="k", nom_fichier="n", mime="application/pdf", taille_octets=1,
        )

    # La formation s'additionne : plusieurs validées.
    session.add_all([piece("formation"), piece("formation"), piece("kbis", "archivee")])
    session.add(piece("kbis"))
    session.flush()
    session.add(piece("kbis"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_une_seule_rc_pro_validee(session):
    """Sans CIF, plus de police par statut : la RC pro entre
    dans l'index unique comme toute pièce non cumulative."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    cabinet = make_cabinet(session)
    for _ in range(2):
        session.add(PieceCabinet(
            cabinet_id=cabinet.id, type_piece="rc_pro", etat="validee",
            fichier_cle="k", nom_fichier="n", mime="application/pdf", taille_octets=1,
        ))
    with pytest.raises(IntegrityError):
        session.flush()


def _cabinet(session, **attrs):
    cabinet = make_cabinet(session)
    for cle, valeur in attrs.items():
        setattr(cabinet, cle, valeur)
    return cabinet


def _codes(cabinet):
    from app.services.conformite_cabinet.mappage import pieces_exigees

    return {piece.code for piece, _ in pieces_exigees(cabinet)}


class TestMappage:
    def test_agrements_cif_coa_et_carte_t_seulement(self):
        from app.services.conformite_cabinet.mappage import (
            AGREMENTS,
            HEURES_CARTE_T_TRIENNAL,
            HEURES_FORMATION,
            SEUILS_GARANTIE,
            SEUILS_RC_PRO,
        )

        assert AGREMENTS == ("cif", "coa", "carte_t")
        assert SEUILS_RC_PRO == {"cif": (150_000, 300_000), "coa": (1_500_000, 2_000_000)}
        assert SEUILS_GARANTIE == {"coa": 115_000}
        assert HEURES_FORMATION == {"cif": 7, "coa": 15, "carte_t": 14}
        assert HEURES_CARTE_T_TRIENNAL == 42

    def test_coa_seul(self, session):
        codes = _codes(_cabinet(session, agrement_coa=True, encaisse_des_fonds=False))
        assert {"rc_pro", "attestation_orias", "adhesion_association", "formation", "kbis"} <= codes
        assert not {"garantie_financiere", "attestation_habilitation"} & codes

    def test_coa_qui_encaisse_exige_la_garantie(self, session):
        codes = _codes(_cabinet(session, agrement_coa=True, encaisse_des_fonds=True))
        assert "garantie_financiere" in codes

    def test_carte_t_portee_par_la_structure(self, session):
        """Carte T portée par la structure qui habilite : le cabinet ne
        fournit que l'attestation d'habilitation et la formation immobilière.
        Ni carte CCI, ni garantie, ni registre des mandats, ni barème, ni
        socle (le socle et la RC pro sont des exigences de la COA)."""
        codes = _codes(_cabinet(session, agrement_carte_t=True, encaisse_des_fonds=True))
        assert codes == {"attestation_habilitation", "formation"}

    def test_coa_et_carte_t(self, session):
        codes = _codes(_cabinet(session, agrement_coa=True, agrement_carte_t=True))
        assert {"attestation_habilitation", "formation", "rc_pro", "kbis"} <= codes
        assert not {"carte_cci", "registre_mandats", "bareme_honoraires", "programme_activite"} & codes

    def test_attestation_habilitation(self):
        from app.services.conformite_cabinet.mappage import PIECES

        piece = next(p for p in PIECES if p.code == "attestation_habilitation")
        assert piece.libelle == "Attestation d'habilitation (carte T)"
        assert piece.par_personne and piece.echeance == "annuelle"
        assert set(piece.exigee_par) == {"carte_t"}

    def test_pieces_retirees(self):
        from app.services.conformite_cabinet import mappage

        codes = {p.code for p in mappage.PIECES}
        assert not {"carte_cci", "registre_mandats", "bareme_honoraires"} & codes
        assert not hasattr(mappage, "SEUIL_GARANTIE_CARTE_T")
        for piece in mappage.PIECES:
            assert set(piece.exigee_par) <= {"cif", "coa", "carte_t"}

    def test_aucun_agrement_aucune_piece(self, session):
        from app.services.conformite_cabinet.mappage import pieces_exigees

        assert pieces_exigees(_cabinet(session)) == []

    def test_categorie_c_exige_l_analyse_de_marche(self, session):
        assert "analyse_marche" in _codes(
            _cabinet(session, agrement_coa=True, categorie_courtier="c")
        )
        assert "analyse_marche" not in _codes(
            _cabinet(session, agrement_coa=True, categorie_courtier="b")
        )
        assert "analyse_marche" not in _codes(
            _cabinet(session, agrement_carte_t=True, categorie_courtier="c")
        )

    def test_blocs_coa_et_carte_t(self, session):
        from app.services.conformite_cabinet.mappage import (
            agrements_detenus,
            bloc_de,
            pieces_exigees,
        )

        cabinet = _cabinet(session, agrement_coa=True, agrement_carte_t=True)
        detenus = agrements_detenus(cabinet)
        assert detenus == ["coa", "carte_t"]
        blocs = {p.code: bloc_de(ag, detenus, p) for p, ag in pieces_exigees(cabinet)}
        # Exigée par les deux : socle ; par la COA seule : bloc COA ; le
        # socle de la note reste au socle même exigé par la COA seule.
        assert blocs["formation"] == "socle"
        assert blocs["rc_pro"] == "coa"
        assert blocs["attestation_habilitation"] == "carte_t"
        assert blocs["kbis"] == "socle"

    def test_bloc_socle_note_meme_avec_un_seul_agrement(self, session):
        from app.services.conformite_cabinet.mappage import bloc_de, pieces_exigees

        cabinet = _cabinet(session, agrement_coa=True)
        blocs = {p.code: bloc_de(ag, ["coa"], p) for p, ag in pieces_exigees(cabinet)}
        assert blocs["kbis"] == "socle"
        assert blocs["rc_pro"] == "coa"

    def test_marqueurs_par_personne_et_partenaire(self):
        from app.services.conformite_cabinet.mappage import PIECES

        par_code = {p.code: p for p in PIECES}
        assert par_code["formation"].par_personne and par_code["casier_judiciaire"].par_personne
        assert par_code["conventions_partenaires"].par_partenaire
        assert par_code["attestation_habilitation"].par_personne
        assert len(PIECES) == 18
        for piece in PIECES:
            assert "\u2014" not in piece.libelle and "\u2013" not in piece.libelle

    def test_toutes_les_pieces_passent_par_la_lecture(self):
        from app.services.conformite_cabinet.mappage import PIECES

        assert all(p.lisible for p in PIECES)

    def test_bloc_de_sans_exigeant(self):
        import pytest

        from app.services.conformite_cabinet.mappage import PIECES, bloc_de

        socle = next(p for p in PIECES if p.code == "kbis")
        autre = next(p for p in PIECES if p.code == "rc_pro")
        assert bloc_de([], ["coa"], socle) == "socle"
        with pytest.raises(ValueError):
            bloc_de([], ["coa"], autre)
