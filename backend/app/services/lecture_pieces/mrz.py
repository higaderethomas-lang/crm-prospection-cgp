"""Bande MRZ d'une pièce d'identité : décodage AVEC les clés de contrôle.

La MRZ (zone de lecture automatique, norme ICAO 9303) est le seul endroit
d'une pièce d'identité qui soit à la fois normalisé et auto-vérifiant :
chaque champ porte sa clé de contrôle, et la ligne entière porte une clé
composite. C'est ce qui rend la lecture SÛRE sans IA et sans réseau, donc
utilisable à l'instant du dépôt.

**Les clés sont TOUTES vérifiées.** Sans elles, un caractère mal océrisé
(le `0`/`O`, le `1`/`I` et le `<`/`c` sont les confusions classiques)
produit une date de naissance ou d'expiration FAUSSE, indiscernable d'une
bonne. Ici, une MRZ dont les clés ne tombent pas juste est refusée en bloc :
on ne conclut pas, l'IA prendra le relais. Une pièce d'identité périmée
refusée au dépôt ne peut pas l'être sur une date devinée.

Deux formats décodés :

- **TD1**, 3 lignes de 30 caractères : la carte nationale d'identité
  française du format carte bancaire (modèle 2021), les titres de séjour.
- **TD3**, 2 lignes de 44 caractères : les passeports.

Ce que ce module NE sait PAS lire (assumé) :

- l'ancienne CNI française cartonnée (modèle 1995-2021) : sa bande fait
  2 lignes de 36 caractères, format national hors ICAO, avec ses propres
  clés. Rien n'en est lu, `lire_mrz` rend None ;
- **TD2** (2 lignes de 36 ICAO), pas rencontré sur les pièces françaises ;
- une MRZ dont le numéro de document déborde dans la zone optionnelle
  (clé de contrôle à `<`) : le débordement n'est pas reconstitué, la clé
  ne se vérifie pas, on ne conclut pas ;
- tout ce qui n'est pas dans la bande : lieu de naissance, nom d'usage,
  adresse, date de délivrance. La MRZ est normalisée mais avare.

**Seule dépendance hors stdlib : `services.horloge.aujourdhui_paris`** (`date.today()`
interdit dans le code métier, cf. tête de `horloge.py`), pour lever l'ambiguïté de siècle
d'une date à deux chiffres (19xx/20xx) sur le fuseau de Paris plutôt que celui du serveur.
Ce module reste sans IA et sans réseau : cet import ne remonte que jusqu'à `app.erreurs`
(`fastapi`), jamais vers un client réseau ou un modèle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from app.services.horloge import aujourdhui_paris

# Une ligne de MRZ n'emploie que les capitales, les chiffres et le caractère
# de remplissage. Les longueurs sont testées de la plus longue à la plus
# courte : sur une ligne TD3 de 44, il ne faut pas ne capturer que 30.
_LIGNE_MRZ = re.compile(r"[A-Z0-9<]{44}|[A-Z0-9<]{36}|[A-Z0-9<]{30}")

_POIDS = (7, 3, 1)


@dataclass(frozen=True)
class Mrz:
    """État civil lu dans une bande MRZ dont TOUTES les clés sont justes."""

    format: str  # "TD1" | "TD3" | "CNI1995"
    type_document: str  # "cni" | "passeport" | "titre_sejour" | "autre"
    nom: str | None
    prenoms: str | None
    date_naissance: date | None
    date_expiration: date | None
    numero_document: str | None
    nationalite: str | None
    sexe: str | None


def _valeur(caractere: str) -> int:
    """Valeur ICAO d'un caractère : 0-9, A=10..Z=35, remplissage = 0."""
    if caractere == "<":
        return 0
    if caractere.isdigit():
        return int(caractere)
    if "A" <= caractere <= "Z":
        return ord(caractere) - ord("A") + 10
    # Caractère hors alphabet MRZ : la ligne n'est pas une MRZ valide. On
    # rend une valeur impossible à obtenir par la somme pour que la clé
    # tombe faux plutôt que de lever.
    return -1000


def cle_controle(champ: str) -> int:
    """Clé de contrôle ICAO 9303 d'un champ : poids 7-3-1 cycliques, modulo 10."""
    return sum(_valeur(c) * _POIDS[i % 3] for i, c in enumerate(champ)) % 10


def cle_juste(champ: str, cle: str) -> bool:
    """La clé annoncée correspond-elle au champ ?

    Une clé à `<` (non renseignée) est refusée : c'est précisément le cas où
    l'on ne peut rien vérifier. Seule exception admise par la norme et gérée
    par l'appelant : le numéro personnel non utilisé d'un TD3.
    """
    if len(cle) != 1 or not cle.isdigit():
        return False
    return cle_controle(champ) == int(cle)


def _date_mrz(aammjj: str, futur: bool, aujourdhui: date) -> date | None:
    """AAMMJJ -> date. `futur` : une date d'expiration est au XXIe siècle.

    Pour une date de naissance, le siècle se choisit sur la seule règle
    disponible dans une MRZ : une date à venir n'est pas une naissance.
    """
    if not re.fullmatch(r"\d{6}", aammjj):
        return None
    aa, mm, jj = int(aammjj[:2]), int(aammjj[2:4]), int(aammjj[4:6])
    if futur:
        annee = 2000 + aa
    else:
        annee = 2000 + aa if 2000 + aa <= aujourdhui.year else 1900 + aa
    try:
        return date(annee, mm, jj)
    except ValueError:
        return None


def _nom_prenoms(champ: str) -> tuple[str | None, str | None]:
    """« SURNAME<<GIVEN<NAMES<<< » -> (« SURNAME », « GIVEN NAMES »)."""
    partie_nom, _, partie_prenoms = champ.partition("<<")
    nom = " ".join(p for p in partie_nom.split("<") if p) or None
    prenoms = " ".join(p for p in partie_prenoms.split("<") if p) or None
    return nom, prenoms


def _type_td1(code: str) -> str:
    if code.startswith("ID"):
        return "cni"
    if code.startswith(("IR", "AR")):
        return "titre_sejour"
    return "autre"


def _lire_td1(lignes: list[str], aujourdhui: date) -> Mrz | None:
    """Carte au format ID-1 : 3 lignes de 30 (CNI 2021, titre de séjour)."""
    l1, l2, l3 = lignes[0], lignes[1], lignes[2]

    numero_brut = l1[5:14]
    if not cle_juste(numero_brut, l1[14]):
        return None
    naissance_brute, expiration_brute = l2[0:6], l2[8:14]
    if not cle_juste(naissance_brute, l2[6]):
        return None
    if not cle_juste(expiration_brute, l2[14]):
        return None
    # Clé composite (ICAO 9303-5, table 4) : elle lie les trois lignes entre
    # elles. Sans elle, deux MRZ de deux pièces différentes recollées
    # passeraient les clés de champ une à une.
    composite = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    if not cle_juste(composite, l2[29]):
        return None

    nom, prenoms = _nom_prenoms(l3)
    return Mrz(
        format="TD1",
        type_document=_type_td1(l1[0:2]),
        nom=nom,
        prenoms=prenoms,
        date_naissance=_date_mrz(naissance_brute, futur=False, aujourdhui=aujourdhui),
        date_expiration=_date_mrz(expiration_brute, futur=True, aujourdhui=aujourdhui),
        numero_document=numero_brut.replace("<", "") or None,
        nationalite=l2[15:18].replace("<", "") or None,
        sexe=l2[7] if l2[7] in ("M", "F") else None,
    )


def _lire_td3(lignes: list[str], aujourdhui: date) -> Mrz | None:
    """Livret au format ID-3 : 2 lignes de 44 (passeport)."""
    l1, l2 = lignes[0], lignes[1]

    numero_brut = l2[0:9]
    if not cle_juste(numero_brut, l2[9]):
        return None
    naissance_brute, expiration_brute = l2[13:19], l2[21:27]
    if not cle_juste(naissance_brute, l2[19]):
        return None
    if not cle_juste(expiration_brute, l2[27]):
        return None
    # Numéro personnel : facultatif. Non renseigné, la norme admet une clé à
    # `<` comme à `0` (9303-4). Renseigné, la clé se vérifie.
    personnel, cle_personnel = l2[28:42], l2[42]
    if set(personnel) != {"<"} or cle_personnel not in ("<", "0"):
        if not cle_juste(personnel, cle_personnel):
            return None
    composite = l2[0:10] + l2[13:20] + l2[21:43]
    if not cle_juste(composite, l2[43]):
        return None

    nom, prenoms = _nom_prenoms(l1[5:])
    return Mrz(
        format="TD3",
        type_document="passeport" if l1.startswith("P") else "autre",
        nom=nom,
        prenoms=prenoms,
        date_naissance=_date_mrz(naissance_brute, futur=False, aujourdhui=aujourdhui),
        date_expiration=_date_mrz(expiration_brute, futur=True, aujourdhui=aujourdhui),
        numero_document=numero_brut.replace("<", "") or None,
        nationalite=l2[10:13].replace("<", "") or None,
        sexe=l2[20] if l2[20] in ("M", "F") else None,
    )


def _lire_cni_1995(lignes: list[str], aujourdhui: date) -> Mrz | None:
    """Ancienne CNI française cartonnée : 2 lignes de 36, format NATIONAL.

    Ce n'est pas de l'ICAO : ni TD2 ni rien de la norme 9303. C'est le
    format français du modèle 1995, resté en circulation - une carte
    délivrée à un majeur entre 2004 et 2013 a vu sa validité portée de 10 à
    15 ans, donc les dernières ne s'éteignent qu'en 2028. C'est la pièce
    d'identité d'une part importante des clients, et rien ne la lisait.

    **Spécification vérifiée sur DEUX exemples publiés indépendants**
    (l'article « Carte nationale d'identité en France » de Wikipédia, et le
    générateur de dcode.fr), dont les TROIS clés de contrôle se reproduisent
    à l'identique par l'algorithme 7-3-1 ci-dessus. C'est l'ancrage externe
    qu'exige la doctrine du module : fabriquer une bande avec le code qui la
    vérifie ne prouverait que sa propre cohérence.

        Ligne 1 (36)  ID FRA | nom sur 25 | département et organisme sur 6
        Ligne 2 (36)  numéro sur 12 | clé | prénoms sur 14 |
                      naissance AAMMJJ | clé | sexe | clé finale

    La clé finale porte sur la PREMIÈRE LIGNE ENTIÈRE suivie des 35 premiers
    caractères de la seconde. Les deux exemples le confirment ; l'un d'eux
    seul ne l'aurait pas fait (sa ligne 1 pèse un multiple de 10 et la
    couverture restreinte y donnait la même clé).

    **Ce que cette bande NE porte PAS, et qu'on ne déduit pas** : la date
    d'expiration. Elle est imprimée sur la carte, pas encodée. On pourrait
    l'inférer des quatre premiers chiffres du numéro (AAMM de délivrance)
    plus dix ou quinze ans - et ce serait une faute : l'allongement de cinq
    ans ne vaut que pour les cartes délivrées à un MAJEUR entre le
    2004-01-02 et le 2013-12-31, ce que la bande ne dit pas. Une expiration
    déduite ferait refuser au dépôt une carte parfaitement valable. Le
    champ reste nul, et aucun verdict d'expiration n'est rendu.
    """
    l1, l2 = lignes[0], lignes[1]
    if not l1.startswith("IDFRA"):
        return None

    numero_brut = l2[0:12]
    if not cle_juste(numero_brut, l2[12]):
        return None
    naissance_brute = l2[27:33]
    if not cle_juste(naissance_brute, l2[33]):
        return None
    if not cle_juste(l1 + l2[0:35], l2[35]):
        return None

    return Mrz(
        format="CNI1995",
        type_document="cni",
        nom=" ".join(p for p in l1[5:30].split("<") if p) or None,
        prenoms=" ".join(p for p in l2[13:27].split("<") if p) or None,
        date_naissance=_date_mrz(naissance_brute, futur=False, aujourdhui=aujourdhui),
        date_expiration=None,
        numero_document=numero_brut.replace("<", "") or None,
        # La bande ne porte pas la nationalité : « FRA » y désigne le pays
        # ÉMETTEUR. C'est la même chose pour une CNI française, et ce n'en
        # est pas moins une déduction - une CNI n'est délivrée qu'à un
        # national, donc elle est juste, et elle est écrite ici plutôt que
        # laissée au hasard d'une lecture de zone imprimée.
        nationalite="FRA",
        sexe=l2[34] if l2[34] in ("M", "F") else None,
    )


def lire_mrz(texte: str, aujourdhui: date | None = None) -> Mrz | None:
    """MRZ décodée du texte, ou None si aucune bande ne se vérifie.

    None n'est pas un échec technique, c'est un refus de conclure : pas de
    bande, format inconnu, ou une clé de contrôle qui tombe faux. Toutes les
    combinaisons plausibles de lignes sont essayées (un texte de PDF peut
    porter d'autres suites de capitales qui ressemblent à une ligne MRZ) :
    la première qui vérifie TOUTES ses clés est retenue.
    """
    aujourdhui = aujourdhui or aujourdhui_paris()
    lignes = _LIGNE_MRZ.findall(texte.upper())
    if len(lignes) < 2:
        return None

    td1 = [ligne for ligne in lignes if len(ligne) == 30]
    for depart in range(len(td1) - 2):
        lue = _lire_td1(td1[depart : depart + 3], aujourdhui)
        if lue is not None:
            return lue

    td3 = [ligne for ligne in lignes if len(ligne) == 44]
    for depart in range(len(td3) - 1):
        lue = _lire_td3(td3[depart : depart + 2], aujourdhui)
        if lue is not None:
            return lue

    # L'ancienne CNI française EN DERNIER : ses lignes de 36 sont le format
    # le moins normé des trois, et ses clés sont les seules à ne pas venir de
    # l'ICAO. Un TD1 ou un TD3 valable ne doit jamais lui échoir.
    cni = [ligne for ligne in lignes if len(ligne) == 36]
    for depart in range(len(cni) - 1):
        lue = _lire_cni_1995(cni[depart : depart + 2], aujourdhui)
        if lue is not None:
            return lue

    return None
