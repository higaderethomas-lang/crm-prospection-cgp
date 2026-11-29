"""L'ORIAS : le registre public des intermédiaires en assurance, lu au geste.

Sans lui, la conformité du cabinet ne lirait que l'attestation déposée : un
cabinet radié du registre, ou dont la COA a été supprimée, resterait conforme
tant que son papier tient. Le registre est PUBLIC et sans
compte ; la recherche simple de la page d'accueil n'a pas de captcha.

CE QUE LE SITE EXPOSE :
  1. `GET /` pose un cookie de session et un jeton de formulaire
     (`SYNCHRONIZER_TOKEN`) : sans eux, la recherche répond 403 ;
  2. `POST /home/resultSearch` (`valueSaisie` = n° ORIAS ou SIREN) rend un
     tableau HTML : n° ORIAS, statut (INSCRIT, RADIE), SIREN, dénomination,
     catégories (« SUPPRIMÉ » en rouge) ;
  3. `GET /home/showIntermediaire/<SIREN>` rend la fiche datée.

LE PIÈGE DE LA PAGE DE DÉTAIL : un SIREN qui n'est pas au registre ne rend
pas une erreur mais un GABARIT (un intermédiaire « radié » imaginaire, n°
ORIAS vide). C'est la ligne du tableau qui dit qu'un intermédiaire existe ;
un détail dont le n° ORIAS ne correspond pas est ignoré.

SOBRIÉTÉ : trois requêtes, au GESTE seulement (validation de l'attestation
ORIAS), jamais en masse ni dans un cron. Un ORIAS muet ne bloque rien : la
validation passe, l'incident est journalisé.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import asdict, dataclass, field

import httpx

from app.services.horloge import aujourdhui_paris

journal = logging.getLogger(__name__)

URL_ORIAS = "https://www.orias.fr"
DELAI_S = 10.0
_ENTETES = {
    # Le site sert la même page à tout navigateur ; un agent nu reçoit parfois un refus.
    "User-Agent": "Mozilla/5.0 (compatible; registre-intermediaires)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "fr-FR,fr;q=0.9",
}

#: Transport httpx : les tests y branchent un `MockTransport` (conftest le
#: coupe pour tous, aucun test ne sort sur le réseau).
TRANSPORT: httpx.BaseTransport | None = None

INSCRIT = "inscrit"
RADIE = "radie"
SUPPRIME = "supprime"
INTROUVABLE = "introuvable"


class OriasIndisponible(Exception):
    """L'ORIAS n'a pas répondu, ou pas comme attendu : rien n'est conclu."""


class OriasIntrouvable(Exception):
    """Le registre ne connaît pas ce numéro."""


@dataclass(frozen=True)
class CategorieOrias:
    code: str
    libelle: str
    statut: str  # `inscrit` | `supprime`
    date: str | None = None  # AAAA-MM-JJ : inscription, ou suppression

    @property
    def active(self) -> bool:
        return self.statut == INSCRIT


@dataclass(frozen=True)
class InscriptionOrias:
    numero: str
    siren: str
    denomination: str | None
    statut: str  # `inscrit` | `radie`
    consulte_le: str
    categories: tuple[CategorieOrias, ...] = field(default_factory=tuple)
    detail_lu: bool = False

    @property
    def codes_actifs(self) -> tuple[str, ...]:
        return tuple(c.code for c in self.categories if c.active)

    def en_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def depuis_dict(cls, brut: dict) -> InscriptionOrias:
        categories = tuple(
            CategorieOrias(**{k: c.get(k) for k in CategorieOrias.__dataclass_fields__})
            for c in brut.get("categories") or []
            if isinstance(c, dict)
        )
        return cls(
            numero=str(brut.get("numero") or ""),
            siren=str(brut.get("siren") or ""),
            denomination=brut.get("denomination"),
            statut=str(brut.get("statut") or ""),
            consulte_le=str(brut.get("consulte_le") or ""),
            categories=categories,
            detail_lu=bool(brut.get("detail_lu")),
        )


# --- Lecture des pages (fonctions pures) -------------------------------------


def _chiffres(texte: str | None) -> str:
    # `str` : un numéro envoyé en nombre par l'API ne doit pas lever.
    return re.sub(r"\D", "", str(texte or ""))


def _texte(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _date_iso(texte: str | None) -> str | None:
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", texte or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def jeton(page: str) -> str | None:
    """Le jeton du formulaire de recherche de la page d'accueil, ou None."""
    m = re.search(r'name="SYNCHRONIZER_TOKEN"\s+value="([^"]+)"', page)
    return m.group(1) if m else None


@dataclass(frozen=True)
class LigneResultat:
    numero: str
    statut: str
    siren: str
    denomination: str | None
    categories: tuple[CategorieOrias, ...]


def lignes_resultat(page: str) -> list[LigneResultat]:
    """Les intermédiaires FRANÇAIS du tableau de résultats (ceux qui ont une
    fiche de détail ; les intermédiaires européens notifiés n'en ont pas)."""
    lignes = []
    for rangee in re.findall(r'<tr class="col-2 shadow.*?</tr>', page, re.S):
        if not re.search(r"showIntermediaire/(\d{9})", rangee):
            continue
        cellules = re.findall(r"<td[^>]*>(.*?)</td>", rangee, re.S)
        if len(cellules) < 5:
            continue
        categories = []
        for bloc in re.findall(r"<div>(.*?)</div>", cellules[4], re.S):
            m = re.search(r'title="([^"]*)"[^>]*>\s*([A-Z]+)\s*</a>', bloc)
            if not m:
                continue
            categories.append(
                CategorieOrias(
                    code=m.group(2),
                    libelle=html.unescape(m.group(1)) or m.group(2),
                    statut=SUPPRIME if "SUPPRIM" in bloc.upper() else INSCRIT,
                )
            )
        statut = _texte(cellules[1]).upper()
        lignes.append(
            LigneResultat(
                numero=_texte(cellules[0]),
                statut=RADIE if statut.startswith("RADI")
                else INSCRIT if statut.startswith("INSCRIT") else statut.lower(),
                siren=_chiffres(_texte(cellules[2])),
                denomination=_texte(cellules[3]) or None,
                categories=tuple(categories),
            )
        )
    return lignes


def categories_detail(page: str) -> tuple[CategorieOrias, ...]:
    """Les catégories de la fiche de détail, datées (inscription ou suppression)."""
    debut = page.find("Catégories d")
    if debut < 0:
        return ()
    categories = []
    for morceau in re.split(r'<div class="leftSideResult">', page[debut:])[1:]:
        m = re.match(
            r'\s*<div class="item">\s*([A-Z]+)\s*<i[^>]*></i>\s*<div class="infoBulle">(.*?)</div>',
            morceau, re.S,
        )
        etat = re.search(r'<div class="item\s+withBorder">(.*?)</div>', morceau, re.S)
        if m and etat:
            texte_etat = _texte(etat.group(1))
            categories.append(
                CategorieOrias(
                    code=m.group(1),
                    libelle=_texte(m.group(2)) or m.group(1),
                    statut=SUPPRIME if texte_etat.lower().startswith("supprim") else INSCRIT,
                    date=_date_iso(texte_etat),
                )
            )
    return tuple(categories)


def numero_du_detail(page: str) -> str:
    m = re.search(r'<span class="label">\s*N° Orias\s*</span>\s*<span>(.*?)</span>', page, re.S)
    return _texte(m.group(1)) if m else ""


def alertes_cabinet(inscription: InscriptionOrias | None, agrements) -> list[str]:
    """Raisons de non-conformité que le registre donne au cabinet. Seule la
    COA se contrôle (l'application ne gère que COA et carte T, la carte T n'est
    pas au registre de l'ORIAS). `inscription` None : rien de lu, rien à dire.
    « Radié » exige le statut RADIE ou des catégories lues
    toutes supprimées ; aucune catégorie lue (balisage du site changé) ne
    conclut rien, la raison est opposable et non une alerte interne."""
    if inscription is None:
        return []
    toutes_supprimees = bool(inscription.categories) and not inscription.codes_actifs
    if inscription.statut == RADIE or toutes_supprimees:
        return [f"Registre ORIAS : n° {inscription.numero} radié du registre"]
    if "coa" in agrements and inscription.categories and "COA" not in inscription.codes_actifs:
        return [
            f"Registre ORIAS : catégorie COA absente au registre (le n° {inscription.numero} "
            f"porte {', '.join(inscription.codes_actifs)})"
        ]
    return []


# --- La source ---------------------------------------------------------------


def consulter(numero: str) -> InscriptionOrias:
    """L'inscription d'un intermédiaire, par son n° ORIAS (8 chiffres), son
    SIREN (9) ou son SIRET (14, ramené au SIREN). `ValueError` sur une autre
    forme, `OriasIntrouvable` si le registre ne le connaît pas,
    `OriasIndisponible` s'il ne répond pas."""
    nu = _chiffres(numero)
    if len(nu) == 14:
        nu = nu[:9]
    if len(nu) not in (8, 9):
        raise ValueError("Un numéro ORIAS a 8 chiffres, un SIREN 9, un SIRET 14.")
    try:
        with httpx.Client(
            transport=TRANSPORT, timeout=DELAI_S, headers=_ENTETES, follow_redirects=True
        ) as client:
            accueil = client.get(f"{URL_ORIAS}/")
            cle = jeton(accueil.text) if accueil.status_code < 400 else None
            if not cle:
                raise OriasIndisponible("formulaire de recherche absent")
            resultats = client.post(
                f"{URL_ORIAS}/home/resultSearch",
                data={"SYNCHRONIZER_TOKEN": cle, "SYNCHRONIZER_URI": "/", "valueSaisie": nu},
                headers={"Referer": f"{URL_ORIAS}/"},
            )
            if resultats.status_code >= 400:
                raise OriasIndisponible(f"recherche refusée ({resultats.status_code})")
            cle_ligne = "numero" if len(nu) == 8 else "siren"
            ligne = next(
                (l for l in lignes_resultat(resultats.text) if getattr(l, cle_ligne) == nu), None
            )
            if ligne is None:
                raise OriasIntrouvable(nu)
            detail = client.get(f"{URL_ORIAS}/home/showIntermediaire/{ligne.siren}")
    except httpx.HTTPError as exc:
        raise OriasIndisponible(type(exc).__name__) from exc
    categories, detail_lu = ligne.categories, False
    # Le gabarit d'un SIREN inconnu ne se lit pas (cf. l'en-tête).
    if detail.status_code < 400 and numero_du_detail(detail.text) == ligne.numero:
        lues = categories_detail(detail.text)
        if lues:
            categories, detail_lu = lues, True
    return InscriptionOrias(
        numero=ligne.numero,
        siren=ligne.siren,
        denomination=ligne.denomination,
        statut=ligne.statut,
        consulte_le=aujourdhui_paris().isoformat(),
        categories=categories,
        detail_lu=detail_lu,
    )


def lecture_au_registre(numero: str | None) -> dict | None:
    """Ce qui se range dans `valeurs["registre_orias"]` de la pièce : l'
    inscription lue, ou `{"statut": "introuvable", ...}` ; None quand il n'y a
    rien à lire (numéro absent ou mal formé) ou que l'ORIAS est muet
    (journalisé, rien n'est bloqué)."""
    try:
        return consulter(numero or "").en_dict()
    except ValueError:
        return None
    except OriasIntrouvable:
        return {
            "statut": INTROUVABLE, "numero": _chiffres(numero),
            "consulte_le": aujourdhui_paris().isoformat(),
        }
    except OriasIndisponible as exc:
        journal.warning("registre_orias: indisponible (%s)", exc)
        return None


def inscription_rangee(valeurs: dict) -> InscriptionOrias | None:
    """L'inscription rangée dans les valeurs d'une pièce validée, ou None
    (rien de lu, ou numéro introuvable).
    raccourci: un numéro introuvable se range sans raison de non-conformité
    (la raison serait opposable, et un numéro mal lu puis validé la déclencherait). Upgrade : raison
    « introuvable au registre » une fois tranché."""
    brut = valeurs.get("registre_orias")
    if not isinstance(brut, dict) or brut.get("statut") not in (INSCRIT, RADIE):
        return None
    return InscriptionOrias.depuis_dict(brut)
