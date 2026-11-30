"""Un exemplaire nourri de chaque document que le cabinet produit : DER,
lettre de mission, convention RTO, bilan patrimonial et rapport LCB-FT du client.

Ce module ne teste rien : il construit. Deux usages, et c'est pour les servir
tous les deux qu'il existe plutôt que d'être recopié dans chacun.

- `test_charte_documents.py` mesure la charte sur tous les documents à la fois.
- `test_planche_visuelle.py` en fait des images, pour la relecture à l'oeil.

**Les cas sont nourris, pas minimaux** : une colonne se chevauche sur un cas
dense, jamais sur un cas vide, et c'est le cas dense qu'un CGP imprime.
"""

from sqlalchemy.orm import Session as SessionSql


def pied_du_cabinet(session: SessionSql) -> dict[str, str]:
    """Le pied que toute pièce porte en production : le cabinet de dev, fiche
    réglementaire complète (`conftest`), et sa ligne de mentions sur une
    seconde ligne. C'est le cas qui coûte de la hauteur, donc celui à
    mesurer."""
    from app.models.organisation import Cabinet
    from app.services import mentions_legales
    from tests.socle import ID_CABINET_DEV

    return mentions_legales.pied_de_la_piece(session.get(Cabinet, ID_CABINET_DEV))


def html_bilan(session: SessionSql, utilisateur) -> str:
    from tests.test_rapport_bilan import _bilan_dense, _rendre

    return _rendre(session, utilisateur, _bilan_dense())


def html_der(session: SessionSql, utilisateur) -> str:
    from tests.test_rapport_der import _rendre

    return _rendre(session, utilisateur)


def html_lettre_mission(session: SessionSql, utilisateur) -> str:
    from tests.test_rapport_lettre_mission import _rendre

    return _rendre(session, utilisateur)


def html_convention_rto(session: SessionSql, utilisateur) -> str:
    """Le cas dense : cabinet CIF rémunéré par honoraires, barème en annexe."""
    from tests.test_rapport_convention_rto import BAREME, _rendre

    return _rendre(
        session, utilisateur, rto_remuneration="honoraires", rto_bareme=BAREME
    )


def html_lcb_ft_client(session: SessionSql, utilisateur) -> str:
    """Un contrôle client figé : les réponses s'impriment, pas les manques."""
    from tests.factories import make_fiche_patrimoniale, make_personne
    from tests.test_rapport_lcb_ft import _controle_fige, _registre_frais, _rendre

    _registre_frais(session)
    personne = make_personne(session, prenom="Henri", nom="Bertin")
    make_fiche_patrimoniale(session, personne, {
        "personne1": {
            "pieceIdentite": "Carte nationale d'identité",
            "numPiece": "X123",
            "nationalite": "Française",
            "residenceFiscale": "france",
        },
    })
    _controle_fige(session, personne)
    return _rendre(session, utilisateur, personne)


#: Les documents qui ne demandent que la session, par nom de fichier.
SUR_SESSION: dict = {}

#: Ceux qui ne demandent rien du tout.
SANS_CONTEXTE: dict = {}

#: Ceux qui demandent en plus l'utilisateur qui édite.
SUR_UTILISATEUR = {
    "bilan": html_bilan,
    "der": html_der,
    "lettre-mission": html_lettre_mission,
    "convention-rto": html_convention_rto,
    "lcb-ft-client": html_lcb_ft_client,
}
