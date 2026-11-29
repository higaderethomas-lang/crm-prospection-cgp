"""Rassembler ce que le document d'entrée en relation imprime.

Le DER parle du cabinet : sa matière est la fiche réglementaire
(`services/fiche_cabinet`) et le nom du client qui atteste l'avoir reçu.

UNE EXCEPTION : les objectifs du client, leur horizon et leur montant
remontent dans le document d'entrée en relation. C'est la seule donnée
patrimoniale que le document porte, et elle est facultative : sans
objectif saisi, la section n'existe pas.
"""

import re
from datetime import date

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet, Utilisateur
from app.services import bilan_foyer
from app.services.assureurs import assureurs_actifs
from app.services.horloge import aujourdhui_paris
from app.services.personnes import nom_affichage_py
from app.services.rapports import der, mentions
from app.services.signataire import signataire_de

# « ..., 75002 Paris » : le code postal puis la commune, en fin d'adresse ;
# « Cedex 09 » tombe, une boîte postale (« BP 12345 ») n'est pas un code.
_VILLE = re.compile(
    r"\b\d{5}\s+([^\d,\n][^,\n]*?)(?:\s+cedex\b.*)?\s*$", re.IGNORECASE
)


def rassembler(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    au: date | None = None,
) -> der.Donnees:
    """Le DER d'une personne, prêt à composer. `au` : la date d'édition."""
    au = au or aujourdhui_paris()
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id
        else utilisateur
    )
    signataire = signataire_de(session, personne)
    return der.Donnees(
        client=der.Client(
            nom=(
                (personne.nom or "").strip()
                if personne.nature == "morale"
                else nom_affichage_py(personne.prenom, personne.nom)
            ),
            signataire=nom_affichage_py(signataire.get("prenom"), signataire.get("nom")),
            qualite=(signataire.get("qualite") or "").strip(),
            # Une seule lecture, celle de `signataire_de`.
            civilite=signataire.get("civilite") or "",
            societe=personne.nature == "morale",
            support_communication=personne.support_communication,
        ),
        conseiller=(
            nom_affichage_py(conseiller.prenom, conseiller.nom) if conseiller else ""
        ),
        cabinet=mentions.depuis_cabinet(cabinet),
        assureurs=(
            tuple(a.nom for a in assureurs_actifs(session, cabinet.id))
            if cabinet is not None
            else ()
        ),
        date_edition=au,
        lieu=ville(cabinet.adresse if cabinet else None),
        # Le bilan COMPOSÉ du foyer : les objectifs sont une clé
        # commune, un membre lit donc ceux du foyer, comme partout ailleurs.
        objectifs=tuple(
            bilan_foyer.objectifs_detailles(
                bilan_foyer.lire_bilan(session, utilisateur, personne)
            )
        ),
    )


def ville(adresse: str | None) -> str:
    """La commune du siège, lue en fin d'adresse (« Fait à Paris »). Vide
    si l'adresse ne se termine pas par un code postal et une ville : le
    document dit alors « Fait le », il ne devine pas."""
    if not adresse:
        return ""
    trouve = _VILLE.search(adresse.strip())
    return trouve.group(1).strip() if trouve else ""
