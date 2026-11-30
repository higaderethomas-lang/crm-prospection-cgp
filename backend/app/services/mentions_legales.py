"""Mentions légales de la signature de mail, composées du CABINET.

Les mentions légales dans les signatures sont une règle réglementaire, et
elles se lisent dans la fiche du cabinet. Elles sont donc
IDENTIQUES pour tous les conseillers d'un même cabinet, et déjà en base
(fiche cabinet) : les faire ressaisir par
chacun produirait N versions divergentes de la même obligation.

CE MODULE N'INVENTE RIEN. Il met en forme ce que le cabinet a renseigné, et
rien d'autre : aucun libellé réglementaire n'est ajouté par défaut, aucun
champ n'est deviné. Un cabinet incomplet donne des mentions incomplètes,
c'est honnête et c'est à lui de compléter sa fiche.

RECALCUL, JAMAIS FIGÉ. Le résultat n'est écrit nulle part : il se recompose
à chaque lecture de la signature, comme le HTML de la signature lui-même
Une RCP renouvelée ou un ORIAS corrigé dans la fiche du cabinet
part dans les signatures de tous ses conseillers sans qu'aucun d'eux ne
touche à ses réglages. Les geler à l'enregistrement produirait
des mentions périmées, recopiées,
qu'il faut aller corriger conseiller par conseiller.

C'est un DÉFAUT, jamais un écrasement : un CGP qui a écrit ses propres
mentions les garde (`templates_mails.signature_resolue`).
"""


import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Cabinet, Utilisateur, UtilisateurCabinet
from app.services.rapports import mentions
from app.services.rapports import formats

# Ce qui DÉCLENCHE la composition. Le nom, la forme juridique et l'adresse
# situent le cabinet mais ne sont pas des mentions légales : un cabinet qui
# n'a que son nom (fiche pas encore remplie) ne doit pas signer les mails de
# ses conseillers d'une ligne
# qui répète son nom. Sans ce seuil, l'héritage produirait du bruit au lieu
# d'une obligation tenue.
CHAMPS_DECLENCHEURS: tuple[str, ...] = (
    "siren",
    "rcs",
    "code_orias",
    "numero_cncef",
    "rcp_assureur",
    "rcp_numero_police",
    "mediateur_nom",
    "mediateur_email",
    "mediateur_site",
)

# Séparateur DANS un paragraphe. Le trait d'union et pas la virgule : une
# adresse en porte déjà (« 12 rue de la Bourse, 75002 Paris ») et on ne
# distinguerait plus la fin d'un champ du milieu d'un autre.
SEPARATEUR = " - "


def _valeur(cabinet: Cabinet, champ: str) -> str:
    return (getattr(cabinet, champ) or "").strip()


def _avec_prefixe(valeur: str, prefixe: str) -> str:
    """« ORIAS n° 12345678 » que la colonne porte « 12345678 » ou déjà
    « ORIAS n° 12345678 ». Ces colonnes sont du texte libre recopié d'un
    document papier (modèle `Cabinet`) : la moitié des fiches portera
    l'étiquette, l'autre non, et « ORIAS n° ORIAS n° 12345678 » se lirait
    dans de vrais mails."""
    if valeur.lower().startswith(prefixe.split()[0].lower()):
        return valeur
    return f"{prefixe} {valeur}"


def _ligne_8_1(cabinet: Cabinet) -> list[str]:
    """La ligne réglementaire du cabinet, celle des documents, plus la CNCEF.

    **LE MÊME CODE QUE LE PIED DU DER** (`rapports/mentions`). Les mentions
    d'en-tête de courrier ET de signature de mail suivent la même règle,
    « quel que soit le support » : le **code NAF**, les **coordonnées**,
    **www.orias.fr** et la **catégorie d'inscription** y figurent. Deux
    compositions du même paragraphe divergeraient au premier champ ajouté :
    il n'y en a qu'une.

    `nom` et JAMAIS `nom_commercial` (migration 0097) : le paragraphe porte
    le SIREN et le RCS, il identifie la personne morale immatriculée. Un nom
    d'usage collé à un numéro d'immatriculation désignerait une entité
    qu'aucun registre ne connaît. `mentions.denomination` lit déjà la raison
    sociale, jamais le nom d'usage.

    L'ADHÉSION CNCEF reste ici : la ligne des documents ne la porte pas
    encore (elle est au modèle, la corriger là-bas touche le pied de tous les
    documents et ne se décide pas au détour de ce module).
    """
    ligne = mentions.ligne_reglementaire(mentions.depuis_cabinet(cabinet))
    segments = [ligne] if ligne else []
    identite = mentions.depuis_cabinet(cabinet)
    if (cncef := _valeur(cabinet, "numero_cncef")) and mentions.est_courtier(identite):
        segments.append(_avec_prefixe(cncef, "CNCEF n°"))
    if identite.agrement_cif:
        segments.append(mentions.association_cif(identite))
    return segments


def _rcp(cabinet: Cabinet) -> list[str]:
    segments: list[str] = []
    if assureur := _valeur(cabinet, "rcp_assureur"):
        segments.append(f"RCP {assureur}")
    if police := _valeur(cabinet, "rcp_numero_police"):
        segments.append(_avec_prefixe(police, "police n°"))
    # La date d'expiration ne sort JAMAIS seule : « valable jusqu'au
    # 31/12/2026 » sans dire de quoi ne veut rien dire.
    if segments and (expiration := formats.date_courte(cabinet.rcp_date_expiration)):
        segments.append(f"valable jusqu'au {expiration}")
    return segments


def _mediation_amf() -> list[str]:
    """Le médiateur du CIF, constant : celui de l'AMF."""
    return [SEPARATEUR.join((mentions.MEDIATEUR_AMF[0][1], mentions.MEDIATEUR_AMF[2][1]))]


def _mediation(cabinet: Cabinet) -> list[str]:
    # Nom, email, site (migration 0138) : l'adresse postale reste au DER, une
    # signature de mail n'a pas la place d'un bloc d'adresse.
    if not mentions.est_courtier(mentions.depuis_cabinet(cabinet)):
        return []
    parties = [
        valeur
        for champ in ("mediateur_nom", "mediateur_email", "mediateur_site")
        if (valeur := _valeur(cabinet, champ))
    ]
    return [f"Médiateur : {SEPARATEUR.join(parties)}"] if parties else []


def composer(cabinet: Cabinet | None) -> str:
    """Les mentions légales de ce cabinet, en TROIS paragraphes séparés par
    une ligne vide (la forme qu'attend `signature_html`) : la ligne réglementaire et
    l'adhésion CNCEF, la RC professionnelle, le médiateur.

    Fonction PURE : elle ne lit ni base ni configuration. Rend "" quand le
    cabinet ne porte aucune mention réglementaire : mieux vaut pas de
    mentions que des mentions qui n'en sont pas."""
    if cabinet is None:
        return ""
    if not any(_valeur(cabinet, champ) for champ in CHAMPS_DECLENCHEURS) and not (
        cabinet.agrement_cif and _valeur(cabinet, "numero_adherent_cif")
    ):
        return ""
    paragraphes = [
        _ligne_8_1(cabinet),
        _rcp(cabinet),
        _mediation(cabinet),
        # Un seul paragraphe de plus, et seulement pour un cabinet CIF.
        _mediation_amf() if cabinet.agrement_cif else [],
    ]
    return "\n\n".join(
        SEPARATEUR.join(segments) for segments in paragraphes if segments
    )


def cabinet_de(session: SessionSql, utilisateur: Utilisateur | None) -> Cabinet | None:
    """Le cabinet dont les mentions valent pour ce conseiller : son
    rattachement le PLUS ANCIEN.

    Le rattachement est un N-N (une assistante mutualisée en a plusieurs,
    `UtilisateurCabinet`) alors que des mentions légales désignent une seule
    entité. Le plus ancien plutôt qu'un tri sur le rôle : c'est
    déterministe, ça ne dépend d'aucune règle métier à maintenir, et un
    utilisateur qui veut signer pour un autre cabinet écrit ses propres
    mentions."""
    if utilisateur is None:
        return None
    return session.execute(
        sa.select(Cabinet)
        .join(UtilisateurCabinet, UtilisateurCabinet.cabinet_id == Cabinet.id)
        .where(UtilisateurCabinet.utilisateur_id == utilisateur.id)
        # `nom` départage deux rattachements posés dans la même seconde :
        # sans lui, deux lectures du même utilisateur pourraient rendre deux
        # cabinets différents.
        .order_by(UtilisateurCabinet.created_at, Cabinet.nom)
        .limit(1)
    ).scalar_one_or_none()


def pour_utilisateur(session: SessionSql, utilisateur: Utilisateur | None) -> str:
    """Les mentions légales héritées par ce conseiller. "" s'il n'est
    rattaché à aucun cabinet, ou si son cabinet n'a rien renseigné."""
    return composer(cabinet_de(session, utilisateur))


# --- Le cabinet qui signe une pièce remise au client ------------------------


def cabinet_de_la_piece(
    session: SessionSql, utilisateur: Utilisateur | None, personne=None
) -> Cabinet | None:
    """Le cabinet dont une pièce porte le nom et les mentions : celui du
    client quand elle en nomme un, sinon celui du conseiller qui la tire.

    Une pièce ne doit pas signer du cabinet du conseiller pour le client
    d'un autre cabinet, quand le bilan et le DER du même rendez-vous portent
    les mentions du cabinet du client. Une pièce sans client (simulation en cours,
    fiche de fonds) est remise par le conseiller, sous son cabinet."""
    if personne is not None and personne.cabinet_id is not None:
        cabinet = session.get(Cabinet, personne.cabinet_id)
        if cabinet is not None:
            return cabinet
    return cabinet_de(session, utilisateur)


def pied_de_la_piece(cabinet: Cabinet | None) -> dict[str, str]:
    """Le nom d'usage et la ligne réglementaire du cabinet, sous les
    clés que lisent les composeurs (`cabinet_nom`, `mentions_cabinet`) ;
    vide sans cabinet, le composeur retombe alors sur son repli."""
    from app.services.reglementaire import nom_usage_cabinet

    if cabinet is None:
        return {}
    return {
        "cabinet_nom": nom_usage_cabinet(cabinet),
        "mentions_cabinet": mentions.ligne_reglementaire(
            mentions.depuis_cabinet(cabinet)
        ),
    }
