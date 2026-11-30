"""Gardes des coordonnées écrites sur `personne` (email, téléphone,
ville, code postal).

Nées au portail public (`_coordonnees_valides` du routeur depot),
partagées avec le miroir du bilan patrimonial : deux canaux écrivent ces
colonnes, une seule définition de l'exploitable. Le refus de \r et \n
n'est pas cosmétique : ces valeurs ressortiront un jour dans des en-têtes
de mail (destinataire), une injection SMTP différée se coupe à l'entrée.
"""

import re
import unicodedata

from app.schemas.adresses_mail import MOTIF_EMAIL
from app.services.date_naissance import date_naissance_retenue

LONGUEUR_MAX = 200

# LES FORMES : le portail ne
# cherchait qu'une arobase, et rangeait `jean@`, `ivan caron@mail`, un
# téléphone `abc`, un code postal `ABCDE` et une ville `<b>Lyon</b> 🏙️` sur
# la personne, quand l'API du conseiller refusait déjà le même e-mail.
# L'e-mail suit la forme UNIQUE d'`AdresseMail` (`schemas/adresses_mail.py`),
# pas une seconde écriture. Les trois autres attrapent la faute de frappe,
# pas la norme : un téléphone ne porte que des signes de numérotation
# (étranger compris ; sa vraisemblance plus bas), un code postal porte un chiffre
# (les codes étrangers ont des lettres : `L-1150`, `SW1A 1AA`), une ville
# s'écrit en lettres, chiffres (« Paris 15e »), espaces, tirets, apostrophes,
# points et parenthèses. L'adresse reste libre : seules ses limites communes
# s'appliquent.
_MOTIF_TELEPHONE = re.compile(r"^\+?[\d\s.\-()/]+$")
_MOTIF_CODE_POSTAL = re.compile(r"^(?=.*\d)[A-Za-z0-9][A-Za-z0-9 \-]{1,9}$")
_MOTIF_VILLE = re.compile(r"^[^\W_]([^\W_]|[\s'’.\-()])*$")


# LA VRAISEMBLANCE, après la forme. Six chiffres
# faisaient un téléphone, « 00 00 00 00 00 », « 00000 » et « 96000 »
# passaient. Un numéro français a dix chiffres et commence par 0 (pas 00) ;
# un numéro international (+ ou 00) en a 8 à 15 hors zéros de tête ; jamais
# un seul chiffre répété. Un code postal de cinq chiffres doit nommer un
# département : ni 00, ni 96, ni 970 ou 979, ni 981 à 985. Les codes
# étrangers (lettres, ou autre longueur que cinq chiffres) gardent la seule
# règle de forme.


def _telephone_invraisemblable(valeur: str) -> bool:
    chiffres = re.sub(r"\D", "", valeur)
    if valeur.strip().startswith("+") or chiffres.startswith("00"):
        ok = 8 <= len(chiffres.lstrip("0")) <= 15
    else:
        ok = len(chiffres) == 10 and chiffres[0] == "0" and chiffres[1] != "0"
    return not ok or len(set(chiffres.lstrip("0"))) <= 1


def _code_postal_invraisemblable(valeur: str) -> bool:
    if not re.fullmatch(r"\d{5}", valeur):
        return False
    departement = int(valeur[:2])
    return (
        departement in (0, 96)
        or (departement == 97 and valeur[2] not in "12345678")
        or (departement == 98 and valeur[2] not in "06789")
    )


def _forme_fausse(champ: str, epuree: str) -> bool:
    """Vrai si la valeur (non vide, rognée) n'a pas la forme de son champ,
    ou n'est pas vraisemblable (téléphone, code postal)."""
    if champ == "email":
        return not MOTIF_EMAIL.match(epuree)
    if champ == "telephone":
        return not _MOTIF_TELEPHONE.match(epuree) or _telephone_invraisemblable(epuree)
    if champ == "code_postal":
        return not _MOTIF_CODE_POSTAL.match(epuree) or _code_postal_invraisemblable(epuree)
    if champ == "ville":
        return not _MOTIF_VILLE.match(epuree)
    return False


def coordonnee_inexploitable(champ: str, valeur: object) -> bool:
    """Vrai pour une valeur à REFUSER (422 au portail, ignorée par le
    miroir du bilan) : type faux, démesurée, multi-ligne, ou hors de la
    forme de son champ (`_forme_fausse`). Une valeur vide ou blanche (sans
    retour à la ligne) n'est pas inexploitable : elle est simplement ignorée,
    une valeur vide n'efface rien.

    La lettre dans un téléphone (« +33 6 00 00
    00 00 poste 12 abc » était posé tel quel au CRM, et c'est ce numéro que
    les mails et les documents reprennent) tombe sous la même forme."""
    if (
        not isinstance(valeur, str)
        or len(valeur.strip()) > LONGUEUR_MAX
        or "\r" in valeur
        or "\n" in valeur
    ):
        return True
    epuree = valeur.strip()
    return bool(epuree) and _forme_fausse(champ, epuree)


def coordonnee_epuree(champ: str, valeur: object) -> str | None:
    """La valeur prête à poser sur `personne`, ou None si vide ou
    inexploitable (mêmes gardes que le portail)."""
    if not isinstance(valeur, str) or coordonnee_inexploitable(champ, valeur):
        return None
    return valeur.strip() or None


# CE QU'UNE PIÈCE A LU NE SE PROPOSE QUE S'IL EST VRAISEMBLABLE (un RIB lu
# « Titulaire du compte » pris pour un nom, par exemple). Déterministe, sans
# modèle : un doute écarte la valeur, jamais ne la corrige. Ce qui est écarté
# n'est pas perdu, la pièce reste au dossier et le conseiller saisit. Le
# prénom usuel est déjà séparé des autres à la lecture
# (`lecture_pieces.etat_civil`).
_LIBELLES = frozenset({
    "nom", "prenom", "prenoms", "nom d'usage", "nom de naissance", "adresse", "titulaire",
    "titulaire du compte", "domicile", "code postal", "ville", "commune", "date", "ne le",
    "nee le", "profession", "telephone", "email", "courriel", "non renseigne", "inconnu",
})
# L'apostrophe typographique aussi : une lecture de pièce la rend aussi
# souvent que la droite (« D’Alembert »).
_RE_LETTRES_NOM = re.compile(r"^[^\W\d_]+(?:[ '’\-.][^\W\d_]+)*\.?$")
# Arrondissement : « Paris 15e », « PARIS 16E », « Paris 16 ».
_RE_COMMUNE = re.compile(
    r"^[^\W\d_]+(?:[ '’\-][^\W\d_]+)*(?: \d{1,2}(?:e|er|eme)?)?$", re.IGNORECASE
)
_RE_BOITE = re.compile(r"\b(?:bp|cs|tsa|case postale|boite postale|cedex)\b")


def _sans_diacritiques(texte: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c)
    )


def _plie(texte: str) -> str:
    return re.sub(r"\s+", " ", _sans_diacritiques(texte).lower()).strip(" .:")


def _lettres(texte: str) -> int:
    return sum(1 for c in texte if c.isalpha())


def _nom_invraisemblable(valeur: str) -> bool:
    return (
        _plie(valeur) in _LIBELLES
        or _lettres(valeur) < 2
        or not _RE_LETTRES_NOM.match(valeur)
        or len(valeur) > 60
    )


def _commune_invraisemblable(valeur: str) -> bool:
    plie = _plie(valeur)
    return (
        plie in _LIBELLES
        or _lettres(valeur) < 2
        or bool(_RE_BOITE.search(plie))
        or not _RE_COMMUNE.match(_sans_diacritiques(valeur).strip())
    )


def lecture_invraisemblable(champ: str, valeur: object) -> bool:
    """Vrai si une valeur LUE sur une pièce, pour l'un des champs d'état
    civil ou d'adresse de `personne` (nom, prénom, ville, code postal, date
    de naissance), ne doit pas être proposée au conseiller. Les autres
    champs ne sont pas jugés ici : faux."""
    if champ not in ("nom", "prenom", "ville", "code_postal", "date_naissance"):
        return False
    texte = valeur.strip() if isinstance(valeur, str) else ""
    if not texte:
        return True
    if champ in ("nom", "prenom"):
        return _nom_invraisemblable(texte)
    if champ == "ville":
        return _commune_invraisemblable(texte)
    if champ == "code_postal":
        return coordonnee_inexploitable("code_postal", texte)
    return date_naissance_retenue(texte) is None
