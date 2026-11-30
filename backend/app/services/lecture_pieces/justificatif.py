"""Justificatif de domicile lu par motifs de libellés, sans IA ni réseau.

Ce que la pièce doit prouver : QUI habite OÙ, et DEPUIS QUAND le papier
existe. Trois valeurs, lues sur la couche texte d'une facture ou d'une
quittance par des ancres imprimées. La table d'émetteurs est
volontairement NOMINATIVE :
« EDF » est un fait, « fournisseur d'énergie » une interprétation.

Doctrine de refus : **sans adresse, on rend
None.** L'adresse est la seule chose que la pièce établit ; une lecture qui
ne la porte pas n'a aucune valeur pour le contrôle, et conclure sur la
moitié d'une lecture reviendrait à deviner. Même exigence sur l'émetteur :
un PDF quelconque portant un code postal n'est pas un justificatif de
domicile, et le prendre pour tel produirait un verdict `type_inattendu`
faux sur toutes les autres pièces du dossier.

Ce que ce module NE sait PAS lire (assumé) :

- une facture en image (photo, scan sans couche texte) : rien n'arrive
  jusqu'ici, cf. `texte_pdf` ;
- un émetteur absent de la table et qui n'est ni une quittance ni une
  attestation : on ne conclut pas ;
- une attestation d'hébergement : la personne hébergée n'est pas extraite,
  donc l'attestation ressort au nom de l'hébergeant et déclenche
  `piece_tiers`. C'est le comportement voulu : le CGP voit la
  pièce et tranche. Le cas est explicitement nommé dans le texte client.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from app.services.lecture_pieces.communs import _EQUIVALENTS

# Émetteurs de justificatifs, avec la casse sous laquelle on les restitue.
# Un émetteur absent ne bloque rien tant que la pièce est une quittance ou
# une attestation (cf. `_NATURES`).
_EMETTEURS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("EDF", ("edf", "electricite de france")),
    ("Engie", ("engie", "gdf suez")),
    ("TotalEnergies", ("totalenergies", "total energies", "total direct energie")),
    ("Enedis", ("enedis",)),
    ("Orange", ("orange", "livebox")),
    ("SFR", ("sfr",)),
    ("Free", ("free ", "freebox", "free mobile")),
    ("Bouygues Telecom", ("bouygues telecom", "bbox")),
    ("Veolia", ("veolia",)),
    ("Suez", ("suez", "lyonnaise des eaux")),
    ("Saur", ("saur",)),
)

# Les assureurs, consultés SEULEMENT sur une attestation d'assurance
# habitation (cf. le bloc ci-dessous). Nommer l'émetteur est une
# information utile au CGP ; c'est l'ouvrir comme critère d'admission qui
# était faux.
_ASSUREURS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("MAIF", ("maif",)),
    ("MACIF", ("macif",)),
    ("Matmut", ("matmut",)),
    ("MAAF", ("maaf",)),
    ("GMF", ("gmf",)),
    ("AXA", ("axa",)),
    ("Allianz", ("allianz",)),
    ("Groupama", ("groupama",)),
    ("Generali", ("generali",)),
    ("Pacifica", ("pacifica",)),
)

# NE PAS ajouter les assureurs à `_EMETTEURS` (essayé, mesuré, retiré) :
# un assureur émet aussi des relevés d'assurance-vie et des avis d'échéance,
# tous porteurs d'une adresse. Inscrits comme émetteurs, ils font lire
# un relevé Generali comme un justificatif de domicile - exactement le
# verdict `type_inattendu` faux que la tête de module dit d'éviter. C'est la
# NATURE du papier qui l'autorise, jamais la maison qui l'envoie.

# Nature du papier : la tournure imprimée décide. Du plus spécifique au plus
# général. Une quittance ou une attestation vaut justificatif même sans
# émetteur connu : c'est le bailleur ou un particulier qui l'établit.
_NATURES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "attestation_hebergement",
        ("attestation d'hebergement", "attestation d hebergement", "heberge a mon domicile"),
    ),
    ("quittance_loyer", ("quittance de loyer", "quittance loyer", "avis d'echeance de loyer")),
    (
        # Reçue partout comme justificatif de domicile, et
        # l'attestation nomme le logement assuré, donc l'adresse.
        "attestation_assurance_habitation",
        ("attestation d'assurance habitation", "assurance multirisque habitation",
         "attestation d'assurance multirisque", "multirisque habitation"),
    ),
    ("facture_eau", ("facture d'eau", "consommation d'eau", "service de l'eau")),
    (
        "facture_energie",
        ("facture d'electricite", "facture de gaz", "gaz naturel", "electricite", "tarif bleu"),
    ),
    (
        "facture_telecom",
        ("facture internet", "freebox", "bbox", "livebox", "abonnement mobile", "fibre",
         "forfait mobile", "telecom"),
    ),
)

# Natures qui se passent d'émetteur connu (établies par un particulier ou
# un bailleur, pas par une grande entreprise identifiable).
_NATURES_SANS_EMETTEUR = frozenset(
    {
        "quittance_loyer",
        "attestation_hebergement",
        # L'attestation d'assurance habitation NOMME le logement assuré :
        # c'est un justificatif de domicile reçu partout, et son émetteur
        # n'a pas à être connu. Elle entre par sa nature, pas par sa
        # maison (voir le bloc des émetteurs).
        "attestation_assurance_habitation",
    }
)

# Libellés qui introduisent le nom du titulaire. Du plus spécifique au plus
# général : « titulaire du contrat » avant « titulaire », « client » en
# dernier (il ouvre aussi des blocs de référence commerciale).
_ANCRES_TITULAIRE: tuple[str, ...] = (
    "titulaire du contrat", "titulaire de l'abonnement", "titulaire du bail",
    "nom du titulaire", "titulaire", "locataire", "abonne",
    # « souscripteur » et « adherent » : c'est le mot des attestations
    # d'assurance, et sans eux le titulaire ressortirait
    # « Souscripteur Bernard Lefevre », libellé compris, sur la fiche.
    "souscripteur", "adherent", "assure",
    # « reçu de » : la formule d'une quittance de loyer
    # (« déclare avoir reçu de Monsieur Julien Mercier, locataire »). Le
    # candidat se coupe à la virgule, cf. `_titulaire_ancre`.
    "recu de",
    "destinataire", "adresse de facturation", "client",
)

# Libellés qui introduisent la date d'émission. Aucun repli sur « la
# première date du document » : sur une facture, ce serait une date de
# relevé, d'échéance de paiement ou de début de contrat. Sans ancre, la
# date reste nulle et le contrôle sort `date_illisible` : dire « je n'ai
# pas su lire » vaut mieux que dire une date fausse.
_ANCRES_DATE: tuple[str, ...] = (
    "date d'emission", "date d emission", "date de facture", "date de la facture",
    "date d'edition", "date d edition", "date du document", "date de la quittance",
    "facture du", "facture etablie le", "quittance du", "emise le", "emis le",
    "editee le", "edite le", "etablie le", "etabli le", "fait le", "delivre le",
    # « Fait à Bordeaux, le 14 juin 2024 » : la formule de
    # clôture d'une attestation ou d'une quittance. En dernier : une ancre
    # datée explicite gagne toujours sur la formule de clôture.
    "fait a",
)

_MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "decembre": 12,
}

# Code postal français plausible : département 01-95, Corse lue 20, DOM
# 97/98. La règle stricte sur les deux premiers chiffres évite de prendre
# un numéro de client à cinq chiffres pour un code postal.
_RE_CODE_POSTAL = re.compile(r"(?<!\d)((?:0[1-9]|[1-8]\d|9[0-8])\d{3})(?!\d)")

_RE_DATE_CHIFFRES = re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?!\d)")
_RE_DATE_LETTRES = re.compile(r"(?<!\d)(\d{1,2})(?:er)?\s+([a-z]{3,9})\s+(\d{4})(?!\d)")
_RE_DATE_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")

# Mots de voie : ce qui distingue une ligne d'adresse d'une ligne de nom.
_MOTS_VOIE = frozenset(
    {
        "rue", "av", "avenue", "bd", "boulevard", "chemin", "impasse", "allee",
        "place", "route", "quai", "cours", "square", "villa", "sentier", "voie",
        "passage", "residence", "lotissement", "hameau", "lieu", "dit", "batiment",
        "appartement", "appt", "etage", "esplanade", "faubourg", "promenade",
    }
)

_CIVILITES = frozenset({"m", "mr", "mme", "mlle", "monsieur", "madame", "mademoiselle"})

# Mots qui trahissent une PHRASE de document, jamais un nom de personne.
# Un libellé de titulaire lâche - « ... est titulaire du
# contrat multirisque habitation ... » - faisait sortir « multirisque
# habitation référence ci- » comme titulaire, et un titulaire faux déclenche
# un verdict `piece_tiers` BLOQUANT sur une pièce parfaitement valable.
# Aucun de ces mots n'est un patronyme.
_MOTS_NON_NOM = frozenset(
    {
        "attestation", "assurance", "assure", "assuree", "multirisque",
        "habitation", "reference", "contrat", "garantie", "garanties",
        "document", "logement", "police", "periode", "formule", "facture",
        "quittance", "adresse", "domicile", "service", "abonnement",
        "montant", "total", "paiement", "echeance", "releve", "situation",
        "declare", "atteste", "honneur", "soussigne", "demeurant", "present",
        "presente", "consommation", "prelevement", "identifiant",
        # Le bailleur n'est jamais le titulaire du domicile.
        "bailleur",
    }
)

# Les formes de société. PAS dans `_MOTS_NON_NOM` : une
# facture au nom du local professionnel a bien « SELARL Cabinet Dentaire
# Roux » pour titulaire. Ce qui trahit deux colonnes mises à plat, c'est
# la COHABITATION d'une forme de société et d'une civilité sur la même
# ligne (« SCI Bellecour Patrimoine Monsieur Julien Mercier ») : deux
# entités collées, jamais un nom.
_FORMES_SOCIETE = frozenset({"sci", "scpi", "sarl", "sas", "sasu", "selarl", "eurl"})

# Ce qui PRÉCÈDE une voie sans en faire partie (banc de mesure : trois
# documents sur sept) : un libellé de champ collé à sa
# valeur parce que le PDF n'y met pas de saut de ligne, ou un numéro de
# compteur. La fiche recevait « Point de livraison (PDL) : 25 884 471 003
# 552 42 rue de la République » en guise d'adresse, et « demeurant au 27
# cours de l'Intendance ».
_MARQUES_DE_LIBELLE = (
    "adresse", "fourniture", "livraison", "demeurant", "domicilie",
    "titulaire", "client", "reference", "abonne", "compteur",
    # La prose d'une quittance : « bailleur du logement situé
    # 42 rue de la République » gardait la phrase entière en guise de voie.
    "logement", "situe",
)

# Un début de voie à la française : le numéro, son éventuel bis/ter, puis
# un mot. Toutes les occurrences sont cherchées, c'est la DERNIÈRE qui
# compte quand la ligne porte un préfixe parasite.
# `(?<!\d)` : sans lui, le « 9002 lyon » d'un code postal collé à sa ville
# passerait pour un début de voie et couperait l'adresse en plein milieu.
_DEBUT_DE_VOIE = re.compile(r"(?<!\d)\d{1,4}\s*(?:bis|ter|quater)?\s+[a-z]")

# LE COMPLÉMENT D'ADRESSE N'EST PAS UN NOM (vu sur une attestation EDF). Le
# bloc « Warren BUFFETT / LIEU DIT LES CHENES / 12 chemin des Vignes » faisait
# sortir le lieu-dit TITULAIRE (trois mots sans chiffre), et la facture du
# client était refusée comme pièce d'un tiers (`piece_tiers`, bloquant). Ces
# lignes appartiennent à l'adresse : on les saute en remontant vers le nom.
_COMPLEMENT_D_ADRESSE = re.compile(
    r"^\s*(?:(?:lieu[\s-]*dit|dos\s+a\s+dos|batiment|bat\.?|residence|appartement|"
    r"appt\.?|apt\.?|etage|escalier|esc\.?|immeuble|lotissement|hameau|"
    r"chez|c/o|bp|cs|tsa|za|zi|zac)\b|(?:res|imm)\.?(?=\s|$))",
)
# Le complément et la voie sur la même ligne (« Appartement 12, 45 avenue
# Jean Jaures », « ZI des Granges 12 rue de l'Industrie ») : la ligne EST la
# voie, gardée entière. Sans repli par le modèle ici, la ligne sautée
# laisserait l'adresse vide.
_VOIE_DANS_LE_COMPLEMENT = re.compile(
    r"\d{1,4}\s*(?:bis|ter)?\s+(?:rue|avenue|av|boulevard|bd|chemin|impasse|place|"
    r"cours|allee|route|quai|square|voie|passage)\b"
)
# Un complément qui tient lieu de voie quand la commune n'a pas de rue
# (« LIEU DIT LES CHENES / 31790 ... ») ; une boîte postale, jamais.
_COMPLEMENT_QUI_SUFFIT = re.compile(r"^\s*(?:lieu[\s-]*dit|hameau|lotissement|residence|domaine)\b")

# LA DOMICILIATION CHEZ UN TIERS.
# « C/O », « CHEZ », « À l'attention de », « Aux bons soins de » nomment la
# personne qui REÇOIT le courrier, jamais le titulaire. Doctrine
# (`titulaire_ou_rien`) : dans le doute, aucun titulaire plutôt qu'un faux ;
# un titulaire absent ne produit jamais `piece_tiers`. « C/O » et « CHEZ »
# sont aussi des compléments : on remonte au nom imprimé au-dessus. Les
# formules d'attention, elles, arrêtent la remontée sans titulaire : au-dessus
# d'elles, c'est l'en-tête de l'émetteur (« EDF » sortait titulaire).
_CHEZ_UN_TIERS = re.compile(
    r"^\s*(?:c\s*/\s*o\b|chez\s|a\s+l\s*'?\s*att(?:ention)?\b\.?|aux\s+bons\s+soins\b"
    r"|a\s+l\s*'?\s*intention\s+de\b)"
)

# LA COMMUNE DÉLÉGUÉE ENTRE LA VOIE ET LE CODE POSTAL.
# « 23 CHEMIN DES TILLEULS / VILLENEUVE / 74000 ANNECY » : la ligne 5 de la
# norme postale arrêtait la remontée, la voie restait vide et « VILLENEUVE »
# sortait titulaire. Elle n'est complément que collée au code postal, en
# capitales sans chiffre, sous une voie qui s'ouvre sur son numéro.
_LIGNE_DE_COMMUNE_DELEGUEE = re.compile(r"[A-ZÀ-Ý][A-ZÀ-Ý' -]{1,38}")
# Mots qui trahissent un INTITULÉ : une ligne qui en porte n'est pas une
# commune.
_MOTS_DE_LIBELLE = frozenset(
    {
        "adresse", "risque", "assure", "titulaire", "souscripteur", "beneficiaire",
        "logement", "contrat", "periode", "garantie", "type", "formule", "domicile",
        "consommation", "fourniture", "facturation", "locataire", "bailleur", "client",
        "attestation", "assurance", "habitation", "facture", "quittance", "echeancier",
        "avis",
    }
)


@dataclass(frozen=True)
class Justificatif:
    """Ce qu'une lecture aboutie d'un justificatif de domicile porte."""

    emetteur: str | None
    nature: str | None
    titulaire: str | None
    adresse: str | None
    code_postal: str | None
    ville: str | None
    date_document: date | None


def _aplati(texte: str) -> str:
    """Minuscules sans accents, LONGUEUR PRÉSERVÉE caractère par caractère.

    La longueur préservée est le point : un index trouvé sur cette forme
    désigne exactement le même caractère dans le texte d'origine, ce qui
    permet de chercher une ancre sans accent puis de lire la valeur
    accentuée à côté.
    """
    sortie = []
    for caractere in texte.translate(_EQUIVALENTS):
        decompose = unicodedata.normalize("NFD", caractere)
        base = "".join(c for c in decompose if unicodedata.category(c) != "Mn")
        sortie.append((base[:1] or caractere).lower())
    return "".join(sortie)


def _date_fr(brut: str) -> date | None:
    """Une date française (12/03/2026, 12 mars 2026, 2026-03-12) ou None."""
    aplati = _aplati(brut)
    trouve = _RE_DATE_CHIFFRES.search(aplati)
    if trouve:
        jour, mois, annee = (int(g) for g in trouve.groups())
    else:
        trouve = _RE_DATE_LETTRES.search(aplati)
        if trouve and trouve.group(2) in _MOIS:
            jour, mois, annee = (
                int(trouve.group(1)), _MOIS[trouve.group(2)], int(trouve.group(3))
            )
        else:
            trouve = _RE_DATE_ISO.search(aplati)
            if not trouve:
                return None
            annee, mois, jour = (int(g) for g in trouve.groups())
    try:
        return date(annee, mois, jour)
    except ValueError:
        return None


def _emetteur(aplati: str) -> str | None:
    return next(
        (nom for nom, formes in _EMETTEURS if any(f in aplati for f in formes)), None
    )


def _nature(aplati: str) -> str | None:
    return next(
        (code for code, formes in _NATURES if any(f in aplati for f in formes)), None
    )


def _date_document(texte: str, aplati: str) -> date | None:
    """La date qui suit la première ancre d'émission rencontrée."""
    for ancre in _ANCRES_DATE:
        index = aplati.find(ancre)
        if index == -1:
            continue
        # Fenêtre courte : la date suit son libellé. Large, on ramasserait
        # la date de la ligne suivante (échéance de paiement).
        lue = _date_fr(texte[index + len(ancre) : index + len(ancre) + 40])
        if lue is not None:
            return lue
    return None


def _est_une_voie(ligne: str) -> bool:
    """La ligne ressemble-t-elle à une ligne de voie ?"""
    aplati = _aplati(ligne)
    if re.match(r"^\d{1,4}\s*(bis|ter|quater)?[\s,]", aplati):
        return True
    mots = re.findall(r"[a-z]+", aplati)
    return any(mot in _MOTS_VOIE for mot in mots)


def _ville_nettoyee(suite: str) -> str:
    """La ville qui suit le code postal, coupée de ce qui suit la ville.

    Sur une attestation d'hébergement, la phrase continue après l'adresse
    (« ... 33000 Bordeaux, atteste sur l'honneur ») : la ville partait sur
    la fiche avec la moitié de la phrase.
    On coupe à la première ponctuation forte, puis on borne à quatre mots -
    « Saint-Étienne-du-Rouvray » en fait un, « Boulogne sur Mer » trois.
    """
    coupee = re.split(r"[,;.·|]", suite, maxsplit=1)[0]
    mots = coupee.split()
    return " ".join(mots[:4]).strip(" -\t")


def _voie_nettoyee(ligne: str) -> str:
    """La ligne de voie, débarrassée de ce qui la précède sans en faire partie.

    Le PDF d'une facture colle souvent le libellé à sa valeur (« Adresse de
    fourniture 27 cours de l'Intendance ») ou fait suivre un numéro de
    compteur de l'adresse sur la même ligne. Écrite telle quelle sur la
    fiche, la valeur est fausse : ce n'est pas l'adresse du client.

    La coupe se fait au DERNIER début de voie, et **seulement si ce qui
    précède est un préfixe suspect** : un deux-points, un mot de libellé, ou
    une longue suite de chiffres. Sans cette borne, « 1 avenue du 8 Mai
    1945 » se ferait couper à « 8 Mai 1945 » et « Résidence Les Tilleuls, 12
    rue X » perdrait sa résidence - deux pertes pour un gain nul.
    """
    propre = ligne.strip(" ,-\t")
    aplati = _aplati(propre)
    debuts = list(_DEBUT_DE_VOIE.finditer(aplati))
    if not debuts:
        return propre
    debut = debuts[-1].start()
    prefixe = aplati[:debut]
    if not prefixe.strip():
        return propre
    suspect = (
        ":" in prefixe
        or any(marque in prefixe for marque in _MARQUES_DE_LIBELLE)
        or len(re.sub(r"\D", "", prefixe)) >= 5
    )
    return propre[debut:].strip(" ,-\t") if suspect else propre


def _sans_civilite(nom: str) -> str:
    mots = [
        mot
        for mot in nom.replace(".", " ").split()
        if _aplati(mot).strip(".") not in _CIVILITES
    ]
    return " ".join(mots)


def _complement_ou_tiers(ligne: str) -> bool:
    """La ligne est-elle un complément d'adresse ou une domiciliation chez
    un tiers (cf. `_COMPLEMENT_D_ADRESSE`, `_CHEZ_UN_TIERS`) ?"""
    aplati = _aplati(ligne)
    return bool(_COMPLEMENT_D_ADRESSE.match(aplati) or _CHEZ_UN_TIERS.match(aplati))


def _complement_seul(ligne: str) -> bool:
    """Un complément d'adresse qui ne porte pas la voie sur sa ligne."""
    aplati = _aplati(ligne)
    return bool(_COMPLEMENT_D_ADRESSE.match(aplati)) and not _VOIE_DANS_LE_COMPLEMENT.search(aplati)


def _commune_deleguee(lignes: list[str], k: int, index_cp: int) -> bool:
    """La ligne `k` est-elle une commune déléguée (cf. `_LIGNE_DE_COMMUNE_DELEGUEE`) ?"""
    ligne = lignes[k]
    return (
        k == index_cp - 1 and k >= 1
        and bool(_LIGNE_DE_COMMUNE_DELEGUEE.fullmatch(ligne))
        and len(ligne.split()) <= 3
        and not set(re.findall(r"[a-z]+", _aplati(ligne))) & _MOTS_DE_LIBELLE
        and bool(re.match(r"\d{1,4}\b", lignes[k - 1]))
        and _est_une_voie(lignes[k - 1])
    )


def _est_un_nom(ligne: str) -> bool:
    """La ligne ressemble-t-elle à un nom de personne ?

    Volontairement étroit : pas de chiffre (ni numéro de client ni numéro de
    voie), 1 à 5 mots une fois la civilité retirée, et pas un libellé connu.
    Un faux positif ici deviendrait un verdict `piece_tiers` BLOQUANT. Ni
    un complément d'adresse ni une domiciliation chez un tiers n'en sont un
    (`titulaire_ou_rien`).
    """
    if _complement_ou_tiers(ligne):
        return False
    nu = _sans_civilite(ligne).strip()
    if not (3 <= len(nu) <= 60) or any(c.isdigit() for c in nu):
        return False
    if not 1 <= len(nu.split()) <= 5:
        return False
    aplati = _aplati(nu)
    if any(ancre in aplati for ancre in _ANCRES_TITULAIRE):
        return False
    if any(mot in _MOTS_NON_NOM for mot in aplati.split()):
        return False
    # Forme de société ET civilité sur la même ligne : deux colonnes mises
    # à plat (« SCI Bellecour Patrimoine Monsieur Julien Mercier »), pas un
    # nom. Une société SEULE reste un titulaire légitime (local pro).
    mots_ligne = {_aplati(m).strip(".") for m in ligne.replace(".", " ").split()}
    if mots_ligne & _FORMES_SOCIETE and mots_ligne & _CIVILITES:
        return False
    return bool(re.fullmatch(r"[a-z'’\- ]+", aplati))


def _titulaire_ancre(texte: str, aplati: str) -> str | None:
    """Nom qui suit un libellé de titulaire, sur la même ligne ou la suivante.

    Le candidat se COUPE à la première virgule : la prose
    d'une quittance enchaîne « reçu de Monsieur Julien Mercier, locataire,
    la somme... », et sans la coupe la ligne entière échouerait au filtre de
    nom - le titulaire resterait vide sur une pièce qui le nomme.
    """
    for ancre in _ANCRES_TITULAIRE:
        for trouve in re.finditer(re.escape(ancre), aplati):
            suite = texte[trouve.end() : trouve.end() + 80].lstrip(" :\t")
            for candidat in suite.splitlines():
                candidat = candidat.split(",", 1)[0].strip(" :,\t")
                if not candidat:
                    continue  # le nom est sur la ligne d'en dessous
                if _est_un_nom(candidat):
                    return _sans_civilite(candidat)
                break  # première ligne non vide non exploitable : ancre suivante
    return None


# « Je soussigné(e), Madame Martine Delaunay, ... atteste » : la formule
# d'ouverture d'une attestation d'hébergement. La CIVILITÉ est la garde :
# sans elle, « Je soussignée la SCI du Parc » ferait un titulaire d'une
# société. Le nom se coupe à la virgule ou à « née le ».
_SOUSSIGNE_CIVILITE = re.compile(
    r"soussignee?\s*,?\s+((?:monsieur|madame|mademoiselle|m\.|mme|mlle)\s+"
    r"[^,\n]{3,60})",
)

# « Je soussignée la SCI du Parc, bailleur, ... » : la même formule quand
# c'est le BAILLEUR qui parle. Ce nom-là est l'ÉMETTEUR de la quittance,
# jamais son titulaire - le suffixe « bailleur » est la garde.
_SOUSSIGNE_BAILLEUR = re.compile(
    r"soussignee?\s*,?\s+(?:la\s+|le\s+)?([^,\n]{3,60}),\s*bailleur"
)


def _titulaire_soussigne(texte: str, aplati: str) -> str | None:
    """Le nom de la personne qui atteste (« Je soussigné(e), Mme X »)."""
    trouve = _SOUSSIGNE_CIVILITE.search(aplati)
    if not trouve:
        return None
    # Le soussigné BAILLEUR ou PROPRIÉTAIRE n'est jamais le titulaire du
    # domicile : « Je soussigné Monsieur Paul Roux, bailleur, atteste que
    # Madame Claire Petit m'a versé... » nomme celui qui ÉMET la
    # quittance, et la civilité seule le laisserait passer.
    if re.match(r"\s*,?\s*(?:bailleur|proprietaire)", aplati[trouve.end(1):]):
        return None
    candidat = texte[trouve.start(1): trouve.end(1)].strip()
    if _est_un_nom(candidat):
        return _sans_civilite(candidat)
    return None


def _emetteur_bailleur(texte: str, aplati: str) -> str | None:
    """Le bailleur qui signe la quittance, en guise d'émetteur."""
    trouve = _SOUSSIGNE_BAILLEUR.search(aplati)
    if not trouve:
        return None
    return texte[trouve.start(1): trouve.end(1)].strip() or None


def _bloc_adresse(texte: str) -> tuple[str | None, str | None, str | None, str | None]:
    """(titulaire de cartouche, voie, code postal, ville) du bloc destinataire.

    Le repère est le code postal : c'est le seul élément d'une adresse dont
    la forme est certaine. La voie est au-dessus (ou devant), le nom
    encore au-dessus.
    """
    lignes = [ligne.strip() for ligne in texte.splitlines()]
    for index, ligne in enumerate(lignes):
        trouve = _RE_CODE_POSTAL.search(ligne)
        if trouve is None:
            continue
        ville = _ville_nettoyee(ligne[trouve.end() :])
        if not ville and index + 1 < len(lignes):
            # Le PDF replie la prose au milieu de l'adresse : « ...42 rue
            # de la République, 69002 » puis « Lyon, déclare avoir reçu »
            # La ville est en tête de la ligne suivante -
            # SEULEMENT quand le code postal ferme sa ligne, la forme
            # certaine du repli.
            ville = _ville_nettoyee(lignes[index + 1])
        if not ville or any(c.isdigit() for c in ville) or len(ville) > 40:
            continue
        code_postal = trouve.group(1)

        avant = ligne[: trouve.start()].strip(" ,-\t")
        if avant and _est_une_voie(avant):
            voie, index_voie = _voie_nettoyee(avant), index
        else:
            # Les compléments (lieu-dit, résidence, bâtiment, commune
            # déléguée) se sautent : la voie est au-dessus ou au-dessous
            # d'eux. Sans rue, un lieu-dit ou une résidence font l'adresse.
            voie, index_voie, repli = None, index, None
            for remontee in range(index - 1, max(index - 5, -1), -1):
                if not lignes[remontee]:
                    continue
                if _complement_seul(lignes[remontee]) or _commune_deleguee(
                    lignes, remontee, index
                ):
                    index_voie = remontee
                    if repli is None and _COMPLEMENT_QUI_SUFFIT.match(
                        _aplati(lignes[remontee])
                    ):
                        repli = lignes[remontee]
                    continue
                if _est_une_voie(lignes[remontee]):
                    voie, index_voie = _voie_nettoyee(lignes[remontee]), remontee
                break
            if voie is None and repli is not None:
                voie = _voie_nettoyee(repli)

        titulaire = None
        for remontee in range(index_voie - 1, max(index_voie - 5, -1), -1):
            if not lignes[remontee]:
                continue
            if _COMPLEMENT_D_ADRESSE.match(_aplati(lignes[remontee])):
                continue  # « RESIDENCE LES PINS BAT B », « CHEZ DALIO »
            if _CHEZ_UN_TIERS.match(_aplati(lignes[remontee])):
                break  # « A l'attention de ... » : aucun titulaire, jamais l'en-tête
            if _est_un_nom(lignes[remontee]):
                titulaire = _sans_civilite(lignes[remontee])
            else:
                # Deux colonnes mises à plat : « Référence
                # client : 8 802 447 155 Julien Mercier ». Le nom du
                # cartouche est le SUFFIXE après le dernier chiffre, aux
                # mêmes gardes que la ligne entière.
                suffixe = re.split(r"\d", lignes[remontee])[-1].strip(" :,-\t")
                if _est_un_nom(suffixe):
                    titulaire = _sans_civilite(suffixe)
            break
        return titulaire, voie, code_postal, ville
    return None, None, None, None


def lire_justificatif(texte: str) -> Justificatif | None:
    """Justificatif lu, ou None quand on ne conclut pas.

    None dès qu'il manque l'adresse, ou dès que rien ne dit que ce papier
    est un justificatif de domicile (ni émetteur connu, ni quittance, ni
    attestation).
    """
    aplati = _aplati(texte)
    emetteur, nature = _emetteur(aplati), _nature(aplati)
    if emetteur is None and nature not in _NATURES_SANS_EMETTEUR:
        return None
    if emetteur is None and nature == "attestation_assurance_habitation":
        # La nature a déjà admis la pièce ; nommer l'assureur n'est plus un
        # critère, seulement une information de plus pour le conseiller.
        emetteur = next(
            (
                libelle
                for libelle, formes in _ASSUREURS
                if any(forme in aplati for forme in formes)
            ),
            None,
        )

    titulaire_bloc, voie, code_postal, ville = _bloc_adresse(texte)
    if code_postal is None:
        return None

    if emetteur is None and nature == "quittance_loyer":
        # Le bailleur qui signe (« Je soussignée la SCI du Parc,
        # bailleur ») est l'émetteur de la quittance : aucune liste
        # d'émetteurs ne connaîtra jamais toutes les SCI.
        emetteur = _emetteur_bailleur(texte, aplati)

    return Justificatif(
        emetteur=emetteur,
        nature=nature,
        titulaire=_titulaire_ancre(texte, aplati)
        or _titulaire_soussigne(texte, aplati)
        or titulaire_bloc,
        adresse=voie,
        code_postal=code_postal,
        ville=ville,
        date_document=_date_document(texte, aplati),
    )


def propositions_justificatif(lu: Justificatif | None) -> dict[str, str]:
    """Ce qu'un justificatif propose au CGP, aux noms des champs de la fiche.

    Quatre valeurs seulement, et les mêmes que celles que l'OCR proposait
    déjà (`ChampsJustificatifDomicile`) : `ville` et `code_postal` sont des
    champs CIBLES, `adresse` et `date_document` de l'information. Le
    contrat ne bouge pas ; ce qui change est que la RÈGLE les rend, donc
    sans clé, sans réseau et à l'instant du dépôt.

    **Le titulaire n'est pas proposé, et c'est délibéré.** Il sert au
    contrôle de conformité (`piece_tiers`), où l'écart avec la fiche est
    le verdict ; en faire une proposition de nom ferait renommer un client
    par la facture d'électricité de son conjoint.

    Constat qui a motivé cette fonction (banc de mesure) : sept
    justificatifs du corpus, sept adresses lues par la règle, **zéro case
    de la fiche remplie** tant qu'`analyser_sans_reseau` ne connaissait pas
    ce type.
    """
    if lu is None:
        return {}
    champs = {
        "adresse": lu.adresse,
        "ville": lu.ville,
        "code_postal": lu.code_postal,
        "date_document": lu.date_document.isoformat() if lu.date_document else None,
    }
    return {nom: valeur for nom, valeur in champs.items() if valeur}
