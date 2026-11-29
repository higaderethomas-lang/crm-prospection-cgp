"""Le RÉSUMÉ imprimable d'un contrôle LCB-FT client figé.

Repris du CRM d'origine, réduit au seul questionnaire gardé ici : le contrôle
LCB-FT client (`lcbft_client`), un `questionnaire_envoi` de famille `client`
que le conseiller remplit, dont il répond et auquel il s'engage. Les
questionnaires investisseur (connaissance, durabilité, risque) sont hors
périmètre.

À LA CHARTE COMMUNE : gabarit `.page`, `.corps`, `.pied`, blocs insécables, une
réponse par bloc pour que la coupure de feuille tombe entre deux réponses.

RENDU À LA DEMANDE, RIEN N'EST STOCKÉ : le PDF se déduit entièrement de la
ligne figée (réponses, score, engagement), donc il est le même à chaque fois.

LES LIBELLÉS VIENNENT DU RÉFÉRENTIEL DU JOUR, les RÉPONSES de la ligne figée.
Un code que le référentiel ne connaît plus s'imprime tel quel plutôt que de
disparaître.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from html import escape

from app.services import horloge, lcbft, lcbft_controle
from app.services.lcbft_modeles import MODELE_CLIENT
from app.services.rapports import charte, formats, mentions, pagination
from app.services.rapports.charte import ENCRE_TEXTE, GRIS, GRIS_FILET
from app.services.rapports.mentions import IdentiteCabinet
from app.services.rapports.pagination import Bloc, Section

# Le pied porte les mentions du cabinet sous la ligne du document, comme le
# bilan : deux lignes de 6,2 pt, la feuille perd autant de hauteur utile.
RESERVE_PIED_MENTIONS_MM = 7.5

# Mêmes mots que l'écran : le conseiller reconnaît dans le document ce qu'il
# vient de valider.
LIBELLES_MODELE = {MODELE_CLIENT: "Contrôle LCB-FT client"}

#: Le nom de fichier, en mots et non en code technique.
BASE_NOM_DE_FICHIER = {MODELE_CLIENT: "controle-lcb-ft-client"}

SOUS_TITRE_CONTROLE = (
    "Contrôle du conseiller. Toute modification des réponses passe par un "
    "nouveau contrôle."
)


def _libelle_reponse(index: dict[str, str], code) -> str:
    """Le libellé d'un code, ou le code lui-même s'il a quitté le
    référentiel. Jamais rien : une réponse donnée ne s'efface pas d'un
    document parce que la question a changé."""
    if code is None or code == "":
        return "-"
    if isinstance(code, bool):
        return "Oui" if code else "Non"
    return index.get(str(code), str(code))


def _montant(valeur) -> str:
    """Un montant saisi, en euros ; tel quel s'il ne se lit pas comme un
    nombre (une réponse donnée ne s'efface pas)."""
    if valeur is None or valeur == "" or isinstance(valeur, bool):
        return _libelle_reponse({}, valeur)
    try:
        return formats.euros(float(valeur))
    except (TypeError, ValueError):
        return str(valeur)


def lignes_lisibles(reponses: dict | None) -> list[tuple[str, str]]:
    """Les réponses d'un contrôle LCB-FT, question par question, lisibles.

    TOUTES LES QUESTIONS du référentiel du contrôle (`lcbft.QUESTIONS`), y
    compris celles hors saisie : ce sont elles qui font mordre les couperets,
    un résumé qui les tairait ne justifierait pas son propre niveau."""
    reponses = reponses or {}
    index = {
        q["cle"]: {code: libelle for code, libelle in q["options"]}
        for q in lcbft.QUESTIONS
    }
    return [
        (
            q["question"],
            _montant(reponses.get(q["cle"]))
            if q["type"] == "montant"
            else _libelle_reponse(index[q["cle"]], reponses.get(q["cle"])),
        )
        for q in lcbft.QUESTIONS
        if q["cle"] in reponses
    ]


@dataclass(frozen=True)
class Engagement:
    """Ce que le conseiller a DÉCIDÉ sur le contrôle figé : le niveau retenu,
    son motif, et qui s'y est engagé, quand. Le score ne porte que le calcul."""

    niveau_retenu: str | None
    retenu_motif: str | None
    engage_par: str
    engage_le: str


def engagement_de(session, envoi) -> Engagement:
    """L'engagement du contrôle, prêt à imprimer."""
    from app.models.organisation import Utilisateur
    from app.services.personnes import nom_affichage_py

    auteur = session.get(Utilisateur, envoi.valide_par) if envoi.valide_par else None
    instant = envoi.engagement_le or envoi.valide_le
    return Engagement(
        niveau_retenu=envoi.niveau_retenu,
        retenu_motif=envoi.retenu_motif,
        engage_par=nom_affichage_py(auteur.prenom, auteur.nom) if auteur else "",
        engage_le=date_validation(instant) if instant else "",
    )


def conclusion(score: dict | None, engagement: Engagement | None) -> list[tuple[str, str]]:
    """Ce que le contrôle CONCLUT, en tête du document : un niveau de
    vigilance et les cas du mémo qui l'ont imposé.

    LE NIVEAU QUI FAIT FOI EST CELUI QUE LE CONSEILLER A RETENU
    (`lcbft_controle.niveau_qui_fait_foi`). Le calcul reste imprimé quand il
    diffère, et il le dit."""
    if not score:
        return []
    calcule = score.get("niveau")
    retenu = engagement.niveau_retenu if engagement else None
    niveau = lcbft_controle.niveau_qui_fait_foi(retenu, calcule)
    lignes = [(
        "Niveau de vigilance",
        lcbft.LIBELLES_NIVEAU.get(niveau, str(niveau or "-")),
    )]
    if retenu and retenu != calcule:
        lignes.append((
            "Niveau calculé par l'outil",
            lcbft.LIBELLES_NIVEAU.get(calcule, str(calcule or "-")),
        ))
        lignes.append(("Motif du niveau retenu", engagement.retenu_motif or "-"))
    motifs = [
        str(c.get("libelle") or c.get("motif") or "")
        for c in score.get("couperets") or []
    ]
    if motifs:
        lignes.append(("Motifs retenus", ", ".join(m for m in motifs if m)))
    if "visio_requise" in score:
        lignes.append((
            "Visioconférence requise",
            "Oui" if score.get("visio_requise") else "Non",
        ))
    if engagement and engagement.engage_par:
        lignes.append((
            "Engagement",
            f"Engagé par {engagement.engage_par}"
            + (f" le {engagement.engage_le}" if engagement.engage_le else ""),
        ))
    return lignes


FEUILLE_DU_QUESTIONNAIRE = f"""
/* Une réponse par ligne réglée : la coupure de feuille tombe entre deux
   réponses, et la question garde toute sa largeur. */
.reponse {{ display: flex; align-items: baseline; gap: 6mm; padding: 1mm 0;
            border-bottom: 0.4pt solid {GRIS_FILET}; font-size: 8.2pt;
            line-height: 1.45; }}
.reponse-question {{ flex: 1.35; color: {GRIS}; }}
.reponse-valeur {{ flex: 1; color: {ENCRE_TEXTE}; }}
.reponse.fort .reponse-question, .reponse.fort .reponse-valeur {{
            font-weight: 600; color: {ENCRE_TEXTE}; }}
.corps-suite .filet-or.court {{ margin-bottom: var(--e2); }}
"""

#: Ce que la liaison sous le filet de suite ajoute à `HAUTEUR_TITRE_SUITE_MM`
#: (de `--e1 - --e3` à `--e2`), réservé à la répartition des feuilles.
SUPPLEMENT_FILET_SUITE_MM = (
    charte.ESPACEMENT["e2"] - (charte.ESPACEMENT["e1"] - charte.ESPACEMENT["e3"])
)


def styles() -> str:
    """Un seul jeu de styles, pour la mesure comme pour l'impression."""
    return charte.feuille(FEUILLE_DU_QUESTIONNAIRE)


#: Un trait d'union qui ouvre un nombre (« -15 % »), pas celui d'un mot.
_MOINS_DEVANT_UN_NOMBRE = re.compile(r"(?<!\w)-(?=\d)")


def _ligne(question: str, reponse: str, fort: bool = False) -> str:
    """Une question et sa réponse, liées à leurs signes."""
    classe = "reponse fort" if fort else "reponse"

    def lier(texte: str) -> str:
        return formats.lier_au_signe(_MOINS_DEVANT_UN_NOMBRE.sub("−", texte))

    return (
        f"<div class='{classe}'>"
        f"<span class='reponse-question'>{lier(escape(question))}</span>"
        f"<span class='reponse-valeur'>{lier(escape(reponse))}</span></div>"
    )


def date_validation(valide_le: datetime) -> str:
    """Le jour de validation TEL QU'IL S'IMPRIME, à l'heure du cabinet, en
    date longue comme les autres documents."""
    return formats.date_longue(horloge.date_paris(valide_le))


def construire_html(
    modele: str,
    nom_client: str,
    valide_le: str,
    reponses: dict,
    score: dict | None,
    *,
    cabinet: IdentiteCabinet | None = None,
    engagement: Engagement | None = None,
) -> str:
    """Le résumé, en HTML à la charte, prêt pour `reglementaire.rendre_pdf`.

    `cabinet` : le cabinet du client, dont le pied porte le nom et les
    mentions."""
    titre = LIBELLES_MODELE.get(modele, modele)
    tete_conclusion = conclusion(score, engagement)
    lignes = lignes_lisibles(reponses)
    ligne_mentions = mentions.ligne_reglementaire(cabinet) if cabinet else ""
    reserve = RESERVE_PIED_MENTIONS_MM if ligne_mentions else 0.0
    nom_cabinet = (cabinet.nom_usage if cabinet else "") or ""

    garde = Bloc(
        html=f"<h1 class='titre'>{escape(titre)}</h1>"
        f"<p class='sous-titre'>{escape(SOUS_TITRE_CONTROLE)}</p>"
        "<div class='filet-or'></div>"
    )
    blocs: list[Bloc] = []
    if tete_conclusion:
        # Le titre soudé à sa première ligne : un intitulé seul en bas de
        # feuille n'annonce rien.
        blocs.append(
            Bloc(html="<h2 class='section'>Conclusion</h2>"
                 + _ligne(*tete_conclusion[0], fort=True))
        )
        blocs += [Bloc(html=_ligne(g, d, fort=True)) for g, d in tete_conclusion[1:]]
    if lignes:
        blocs.append(
            Bloc(html="<h2 class='section'>Réponses</h2>" + _ligne(*lignes[0]))
        )
        blocs += [Bloc(html=_ligne(g, d)) for g, d in lignes[1:]]
    else:
        blocs.append(
            Bloc(html="<h2 class='section'>Réponses</h2>"
                 "<p class='texte'>Aucune réponse enregistrée.</p>")
        )

    mesuree = pagination.mesurer([Section(titre, "", [garde] + blocs)], styles())[0]
    tete, reste = _couper(mesuree.blocs, pagination.HAUTEUR_UTILE_GARDE_MM - reserve)
    suivantes = (
        pagination.repartir(
            [Section(titre, "", reste)],
            hauteur_utile_mm=pagination.HAUTEUR_UTILE_MM
            - pagination.HAUTEUR_TITRE_SUITE_MM
            - SUPPLEMENT_FILET_SUITE_MM
            - reserve,
        )
        if reste
        else []
    )

    total = 1 + len(suivantes)
    pages = [
        "<article class='page'>"
        "<div class='bandeau'>"
        "<div class='bandeau-client'>"
        "<span class='bandeau-label'>Établi pour</span>"
        f"<span class='bandeau-nom'>{escape(nom_client)}</span>"
        f"<span class='bandeau-date'>{escape(valide_le)}</span>"
        "</div></div>"
        f"<div class='corps'>{''.join(bloc.html for bloc in tete)}</div>"
        f"{_pied(titre, valide_le, 1, total, nom_cabinet, ligne_mentions)}</article>"
    ]
    for numero, feuille in enumerate(suivantes, start=2):
        serrage = (
            f" style='zoom:{feuille.compression:.4f}'"
            if feuille.compression < 1
            else ""
        )
        pages.append(
            "<article class='page'>"
            f"<header class='entete'><span>{escape(titre)}</span>"
            f"<span class='entete-titre'>{escape(nom_client)}</span></header>"
            f"<div class='corps corps-suite'{serrage}>"
            f"<h1 class='titre-suite'>{escape(titre)} (suite)</h1>"
            f"<div class='filet-or court'></div>{feuille.html}</div>"
            f"{_pied(titre, valide_le, numero, total, nom_cabinet, ligne_mentions)}</article>"
        )

    return formats.lier_ponctuation(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>{escape(titre)}</title>{styles()}"
        f"</head><body>{''.join(pages)}</body></html>"
    )


def construire_html_envoi(session, envoi) -> str:
    """LE résumé d'un contrôle figé : nom du client, cabinet et engagement
    lus sur la ligne."""
    from app.models.crm import Personne
    from app.models.organisation import Cabinet
    from app.services.personnes import nom_affichage_py

    personne = session.get(Personne, envoi.personne_id)
    cabinet = (
        session.get(Cabinet, personne.cabinet_id)
        if personne is not None and personne.cabinet_id
        else None
    )
    return construire_html(
        envoi.modele,
        nom_affichage_py(personne.prenom, personne.nom) if personne else "-",
        date_validation(envoi.valide_le),
        envoi.reponses or {},
        envoi.score,
        cabinet=mentions.depuis_cabinet(cabinet) if cabinet else None,
        engagement=engagement_de(session, envoi),
    )


def nom_de_fichier_envoi(session, envoi) -> str:
    """« controle-lcb-ft-client-guillaume-renard-2026-10-19.pdf » : le client et
    le jour de validation à Paris, comme le DER."""
    from app.models.crm import Personne
    from app.services.personnes import nom_affichage_py

    personne = session.get(Personne, envoi.personne_id)
    return formats.nom_de_fichier(
        BASE_NOM_DE_FICHIER.get(envoi.modele, f"questionnaire-{envoi.modele}"),
        nom_affichage_py(personne.prenom, personne.nom) if personne else None,
        horloge.date_paris(envoi.valide_le),
    )


def _couper(blocs: list[Bloc], hauteur_mm: float) -> tuple[list[Bloc], list[Bloc]]:
    """Ce qui tient sur la garde, et ce qui déborde."""
    tenus: list[Bloc] = []
    restante = hauteur_mm
    for rang, bloc in enumerate(blocs):
        if tenus and bloc.hauteur_mm > restante:
            return tenus, blocs[rang:]
        tenus.append(bloc)
        restante -= bloc.hauteur_mm
    return tenus, []


def _pied(
    titre: str,
    valide_le: str,
    numero: int,
    total: int,
    nom_cabinet: str = "",
    ligne_mentions: str = "",
) -> str:
    """Le pied : le cabinet du client, le document, sa date ; et dessous les
    mentions du cabinet."""
    ligne = " · ".join(
        p for p in (nom_cabinet, titre, f"validé le {valide_le}") if p
    )
    dessous = f"<br />{escape(ligne_mentions)}" if ligne_mentions else ""
    return (
        f"<footer class='pied'><span class='pied-mentions'>{escape(ligne)}"
        f"{dessous}</span>"
        f"<span>{numero} / {total}</span></footer>"
    )
