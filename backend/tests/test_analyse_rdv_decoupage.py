"""Découpage chevauchant et fusions des morceaux d'un transcript long.

Tout est déterministe (aucun réseau) : la logique de découpage/fusion se
couvre sans clé ni appel API.
"""

import pytest

from app.services.analyse_rdv.decoupage import (
    decouper,
    extraire_morceaux,
    fusionner_champs,
    fusionner_notes,
)
from app.services.mistral_ocr import ErreurMistral, SortieIllisible


class TestDecouper:
    def test_transcript_court_un_seul_morceau(self):
        # RDV normal (sous le seuil) : pas de découpage, comportement et
        # coût inchangés.
        court = "Conseiller : bonjour. Client : bonjour."
        assert decouper(court) == [court]

    def test_vide_rend_liste_vide(self):
        assert decouper("   ") == []

    def test_transcript_long_morceaux_chevauchants_couvrant_tout(self):
        long = "Phrase numéro un. " * 3000  # ~54 000 caractères
        morceaux = decouper(long)
        assert len(morceaux) >= 2
        # Chaque morceau reste sous une taille raisonnable.
        assert all(len(m) <= 17000 for m in morceaux)
        # Chevauchement : la fin d'un morceau réapparaît DANS le suivant
        # (l'assertion contre `precedent + suivant` était tautologique :
        # precedent[-200:] est toujours dans precedent).
        for precedent, suivant in zip(morceaux, morceaux[1:]):
            assert precedent[-200:] in suivant

    def test_coupe_sur_fin_de_phrase(self):
        long = "Le patrimoine du client est estimé à 250 000 euros. " * 700
        morceaux = decouper(long)
        assert len(morceaux) >= 2
        for m in morceaux[:-1]:
            assert m.rstrip().endswith(".")


class TestExtraireMorceaux:
    def test_ordre_preserve_en_parallele(self):
        # L'ordre du RDV porte du sens (dernière valeur gagnante) : la
        # parallélisation ne doit jamais le perdre.
        morceaux = [f"morceau {i}" for i in range(8)]
        resultats = extraire_morceaux(morceaux, lambda m: {"vu": m})
        assert [r["vu"] for r in resultats] == morceaux

    def test_un_morceau_en_echec_ne_perd_pas_l_entretien(self):
        def extraire(m):
            if m == "b":
                raise RuntimeError("morceau perdu")
            return {"vu": m}

        resultats = extraire_morceaux(["a", "b", "c"], extraire)
        assert resultats[0] == {"vu": "a"}
        assert resultats[1] is None
        assert resultats[2] == {"vu": "c"}

    def test_panne_totale_releve_l_erreur_mistral(self):
        # TOUS les morceaux en ErreurMistral = panne du fournisseur, pas un
        # RDV creux : le résultat vide mentirait au CGP (200 sans rien),
        # l'erreur doit remonter pour faire un 503 rejouable.
        def _panne(morceau):
            raise ErreurMistral("HTTP 503", statut=503)

        with pytest.raises(ErreurMistral):
            extraire_morceaux(["a", "b", "c"], _panne)

    def test_sortie_illisible_n_est_jamais_relancee_sur_le_meme_morceau(self):
        # `SortieIllisible` vient APRÈS la seconde demande du client (deux appels
        # payés) : relancer le même morceau en paierait deux de plus pour la même
        # réponse trop longue. Elle file droit aux moitiés : un appel par morceau,
        # un par moitié, jamais quatre lectures (huit appels payés).
        appels: list[str] = []

        def _illisible(morceau):
            appels.append(morceau)
            raise SortieIllisible("JSON coupé")

        long = "Le client parle de sa retraite. " * 300  # ~9 600 caractères
        with pytest.raises(SortieIllisible):
            extraire_morceaux([long], _illisible)
        assert len(appels) == 3
        assert appels[0] == long

        appels.clear()
        with pytest.raises(SortieIllisible):
            extraire_morceaux(["court"], _illisible)
        assert appels == ["court"]


class TestFusionnerChamps:
    def test_derniere_valeur_scalaire_gagne(self):
        # Le client se corrige en cours de RDV : la dernière formulation prime.
        fusion = fusionner_champs([
            {"liquidites": "200000"},
            {"liquidites": "250000"},
        ])
        assert fusion["liquidites"] == "250000"

    def test_ignore_les_valeurs_vides(self):
        fusion = fusionner_champs([
            {"impotRevenu": 3600},
            {"impotRevenu": None},
            {"impotRevenu": ""},
        ])
        assert fusion["impotRevenu"] == 3600

    def test_union_des_listes(self):
        fusion = fusionner_champs([
            {"objectifs": ["Préparer la retraite"]},
            {"objectifs": ["Transmettre le patrimoine", "Préparer la retraite"]},
        ])
        assert fusion["objectifs"] == [
            "Préparer la retraite",
            "Transmettre le patrimoine",
        ]

    def test_robuste_aux_morceaux_sans_info(self):
        assert fusionner_champs([None, {}, {"ville": "Annecy"}]) == {"ville": "Annecy"}

    def test_union_des_listes_enveloppees(self):
        # Les extracteurs rendent des enveloppes {"valeur": ...} : deux
        # morceaux qui livrent chacun des objectifs doivent s'UNIR, pas se
        # remplacer (la fusion regarde la valeur DÉPLIÉE, pas l'enveloppe).
        fusion = fusionner_champs([
            {"objectifs": {"valeur": ["Préparer la retraite"],
                           "certitude": "affirme", "citation": "ma retraite"}},
            {"objectifs": {"valeur": ["Transmettre le patrimoine"],
                           "certitude": "affirme", "citation": "transmettre"}},
        ])
        assert fusion["objectifs"]["valeur"] == [
            "Préparer la retraite",
            "Transmettre le patrimoine",
        ]

    def test_valeur_nulle_enveloppee_n_ecrase_pas(self):
        # Un morceau tardif sans info ({"valeur": null}) ne doit pas écraser
        # une bonne valeur d'un morceau antérieur.
        fusion = fusionner_champs([
            {"liquidites": {"valeur": 200000, "certitude": "affirme",
                            "citation": "200 000 de côté"}},
            {"liquidites": {"valeur": None}},
        ])
        assert fusion["liquidites"]["valeur"] == 200000


class TestFusionnerNotes:
    def test_dedoublonne_les_puces_du_chevauchement(self):
        fusion = fusionner_notes([
            "- Projet d'achat immobilier dans 3 ans\n- Transmission aux enfants",
            "- transmission aux enfants\n- Départ en retraite en 2030",
        ])
        assert fusion == (
            "- Projet d'achat immobilier dans 3 ans\n"
            "- Transmission aux enfants\n"
            "- Départ en retraite en 2030"
        )

    def test_blocs_vides_ignores(self):
        assert fusionner_notes(["", None, "- Une note"]) == "- Une note"
