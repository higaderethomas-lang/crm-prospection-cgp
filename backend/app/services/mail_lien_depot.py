"""LE MAIL DU LIEN DE DÉPÔT : un bouton envoie le lien de dépôt par email,
avec un mail qui structure les pièces du dossier demandées au client.

Le serveur prépare le mail ; l'écran l'ouvre dans le circuit du mail manuel
(aperçu modifiable, envoi depuis la boîte Gmail du CGP, copie, repli
`mailto:`).

Les pièces sont celles que le PORTAIL attend encore de ce client
(`relances_pieces.attendues_manquantes`, la définition unique de « ce qui
manque », celle de la page publique et des relances) : une pièce déjà déposée
n'est pas redemandée. Elles se rangent par rubrique, dans l'ordre d'un dossier ;
une rubrique sans pièce ne s'écrit pas. Le lien est le lien VIVANT du client,
jamais un nouveau (un lien par client, qu'on renvoie).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.crm import Personne
from app.models.organisation import Utilisateur
from app.services import lien_depot, relances_pieces, templates_mails
from app.services.mails_rdv import MARQUEUR_LIEN_DEPOT_PIECES, bonjour_prenom

SUJET = "Les documents de votre dossier"

#: Les rubriques du mail, dans l'ordre d'un dossier. Une pièce absente d'ici
#: (référentiel enrichi plus tard) se range en dernier, sous « Autres documents ».
RUBRIQUES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Identité et famille", ("piece_identite", "justificatif_domicile", "livret_famille")),
    ("Fiscalité", ("avis_imposition", "declaration_revenus", "declaration_ifi", "taxe_fonciere")),
    ("Revenus", ("bulletin_salaire", "bilan_tns")),
    ("Banque", ("releve_bancaire", "rib", "releve_bancaire_ancien")),
    ("Patrimoine et placements", (
        "releve_assurance_vie", "releve_compte_titres", "releve_retraite", "epargne_salariale",
        "releve_scpi", "attestation_prevoyance", "tableau_amortissement", "statuts_sci",
    )),
    ("Société", ("kbis", "statuts_societe", "beneficiaires_effectifs")),
    ("Origine des fonds", (
        "origine_fonds", "avenant_rachat", "releve_arrivee_fonds", "attestation_notariee",
        "releve_fonds_notaire", "cerfa_donation",
    )),
)
AUTRES = "Autres documents"


def _par_rubrique(pieces) -> list[tuple[str, list[str]]]:
    rubrique_de = {piece_id: titre for titre, ids in RUBRIQUES for piece_id in ids}
    groupes: dict[str, list[str]] = {}
    for piece in pieces:
        groupes.setdefault(rubrique_de.get(piece.id, AUTRES), []).append(piece.libelle_client)
    ordre = [titre for titre, _ in RUBRIQUES] + [AUTRES]
    return [(titre, groupes[titre]) for titre in ordre if titre in groupes]


def preparer(session: SessionSql, utilisateur: Utilisateur, personne: Personne) -> dict[str, Any]:
    """Le mail prérempli : `{personne_id, destinataires, sujet, corps, url}` (forme du
    mail de demande de pièces). 409 `lien_depot_absent` sans lien vivant relisible :
    le CGP génère d'abord le lien."""
    url = lien_depot.url_lien_vivant(session, personne.id)
    if url is None:
        raise ErreurApi(
            "lien_depot_absent",
            "Aucun lien de dépôt actif à envoyer : générez d'abord le lien.",
            409,
        )
    groupes = _par_rubrique(relances_pieces.attendues_manquantes(session, personne.id))
    signature = templates_mails.signature_resolue(session, utilisateur).texte
    corps = f"{bonjour_prenom(personne.prenom)}\n\n"
    if groupes:
        corps += (
            "Afin de poursuivre les opérations sur votre dossier, pouvez-vous, je vous prie, "
            "me transmettre les documents suivants :\n\n"
        )
        for titre, libelles in groupes:
            corps += titre + "\n" + "\n".join(f"- {libelle}" for libelle in libelles) + "\n\n"
        corps += f"{MARQUEUR_LIEN_DEPOT_PIECES}{url}\n\n"
    else:
        corps += (
            "Afin de poursuivre les opérations sur votre dossier, vous pouvez me transmettre "
            f"vos documents en toute sécurité ici : {url}\n\n"
        )
    corps += (
        "Le dépôt se fait en quelques minutes, depuis un ordinateur ou un téléphone. "
        "N'hésitez pas à me contacter pour toute question.\n\n"
        f"Bien cordialement,\n\n{signature}"
    )
    return {
        "personne_id": str(personne.id),
        "destinataires": [personne.email] if personne.email else [],
        "sujet": SUJET,
        "corps": corps,
        "url": url,
    }
