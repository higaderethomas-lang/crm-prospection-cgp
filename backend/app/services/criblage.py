"""Le rapprochement du criblage LCB-FT.

Ce module est PUR : il ne connaît ni la base, ni le réseau. Il dit deux
choses, et une seule règle les relie.

**Ce qu'on indexe** (`noms_a_indexer`, appelé par l'import) et **ce qu'on
cherche** (`noms_a_chercher`, appelé au criblage). Les deux passent par
`normaliser` : deux règles de normalisation qui divergeraient d'un caractère
feraient rater des gels sans que rien ne le dise, et un gel manqué est une
infraction.

**LA DATE DE NAISSANCE ÉCARTE, ELLE NE CONFIRME JAMAIS.** Mesuré sur le
fichier réel du registre : 3 950 des 4 632 personnes physiques portent
le champ, mais 548 de ces dates sont partielles ou aberrantes - seules 3 402
sont exploitables, soit **73 %**. Écarter faute de date reviendrait à ne pas
cribler le quart restant. Deux dates connues et différentes retirent la
correspondance ; tout le reste la laisse debout, à lever par un humain.

**AUCUN ENDPOINT DE RECHERCHE PAR NOM** côté Trésor : le rapprochement se
fait forcément ici, et c'est donc nous qui répondons de ses faux négatifs.
D'où le ratissage large - nom seul, nom complet dans les deux ordres, alias.

**LE RAPPROCHEMENT EST APPROCHÉ** : en plus de l'égalité, une distance d'édition
de 1 sur les formes d'au moins 5 caractères (`levenshtein_less_equal`,
extension `fuzzystrmatch`, migration 0161). Le calibrage est MESURÉ, pas
supposé - banc sur le miroir réel (25 122 formes) :

- égalité stricte : 0/200 fautes d'une lettre rattrapées ;
- distance <= 1 : 200/200 rattrapées, UNE correspondance de plus sur
  40 patronymes français courants (4 contre 3) ;
- distance <= 2 : 72 correspondances sur les mêmes 40 - inutilisable, le
  coût est humain (chaque correspondance de plus est une levée de plus) ;
- coût : 7,3 ms par forme cherchée en scan complet, ~22 ms par criblage.

Le plancher de 5 caractères tient les noms courts à l'égalité : « Roux »
muté d'une lettre n'est plus le même nom, le rapprocher inventerait.

Plafond qui RESTE, et il est documenté au banc : « Muhammad » contre
« Mohamed » est à distance 3, hors de portée d'un seuil raisonnable. Ce
cas-là passe par les alias translittérés que le Trésor publie (4 345 ALIAS
indexés), ou par un prestataire de screening - pas par un seuil qu'on
relâcherait à l'aveugle.
"""

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterator

import sqlalchemy as sa
from sqlalchemy.orm import Session as SessionSql

from app.models.criblage import (
    CriblageCorrespondance,
    GelAvoirsImport,
    GelAvoirsNom,
    GelAvoirsRegistre,
)
from app.models.crm import BeneficiaireEffectif, Personne
from app.services.horloge import aujourdhui_paris
from app.services.normalisation_identite import FORMES_JURIDIQUES

# Au-delà, le miroir est PÉRIMÉ et le criblage rend « indisponible ». Le
# Trésor publie quasi quotidiennement et le cron tourne tous les jours : une
# semaine sans import réussi n'est pas un creux de publication, c'est une
# panne de notre côté, et le dire vaut mieux que de cribler contre une liste
# dont on ne répond plus.
JOURS_AVANT_PEREMPTION = 7

# Les `TypeChamp` du flux que le rapprochement lit. Le registre en publie
# vingt et un ; les autres (motifs, fondement juridique, adresses, passeport)
# servent à l'écran ou à rien, pas au rapprochement.
CHAMP_PRENOM = "PRENOM"
CHAMP_ALIAS = "ALIAS"
CHAMP_NAISSANCE = "DATE_DE_NAISSANCE"


@dataclass(frozen=True)
class NomIndexe:
    """Une forme sous laquelle un registre peut se rapprocher."""

    registre_id: int
    nature: str
    nom_normalise: str
    # « nom » ou « alias ». Un alias qui se rapproche n'a pas la même force
    # qu'un nom officiel, et l'écran doit pouvoir le dire au conseiller qui
    # lève la correspondance.
    source: str


def normaliser(texte: str | None) -> str:
    """La règle unique, des deux côtés du rapprochement.

    Casse, accents, ponctuation et espaces multiples s'écrasent. Les
    alphabets non latins passent en minuscules et RESTENT tels quels : un
    tiers des alias du registre sont en cyrillique ou en arabe, et les
    translittérer serait inventer. Ils ne se rapprocheront que d'une saisie
    dans le même alphabet, ce qui vaut mieux que de les perdre.
    """
    if not texte:
        return ""
    # NFD puis retrait des diacritiques : « Müller » et « Muller » doivent se
    # rencontrer. `casefold` et non `lower` : il traite les cas que `lower`
    # laisse passer (le ß allemand, entre autres).
    decompose = unicodedata.normalize("NFD", texte).casefold()
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    # Toute ponctuation devient une espace : « Ben-Ali », « Ben Ali » et
    # « O'Brien » ne doivent pas dépendre du signe employé.
    lettres = [
        c if (c.isalnum() or c.isspace()) else " " for c in sans_accents
    ]
    return " ".join("".join(lettres).split())


def sans_formes_juridiques(forme: str) -> str:
    """Une forme déjà `normaliser`-ée, privée de ses formes juridiques
    (« sci acme holding » -> « acme »). Pour un nom MORAL seulement :
    « Sa » est aussi un patronyme, le retirer d'une personne physique la
    viderait.

    Table `_FORMES_JURIDIQUES` : sans ce retrait, « SCOP MERCIER TRADING » ne
    rendait AUCUNE correspondance contre la même société gelée. Un nom qui n'est
    que forme (« Holding SAS ») se garde entier : vidé, il ne chercherait
    plus rien.
    """
    mots = [mot for mot in forme.split() if mot not in FORMES_JURIDIQUES]
    return " ".join(mots) if mots else forme


def _est_morale(nature: str | None) -> bool:
    """La nature d'une entrée du registre (« Personne morale ») ou d'une
    fiche du CRM (« morale »)."""
    return "morale" in normaliser(nature).split()


def _valeurs(registre: dict, type_champ: str) -> list[dict]:
    for detail in registre.get("RegistreDetail") or []:
        if detail.get("TypeChamp") == type_champ:
            return detail.get("Valeur") or []
    return []


def _prenoms(registre: dict) -> list[str]:
    return [
        v.get("Prenom", "") for v in _valeurs(registre, CHAMP_PRENOM) if v.get("Prenom")
    ]


def noms_a_indexer(registre: dict) -> list[NomIndexe]:
    """Toutes les formes sous lesquelles ce registre doit se rapprocher.

    Le registre ne donne aucune forme canonique : « CLEMENT » et « CLEMENT
    Serge » doivent tous deux se rapprocher, sinon une fiche du CRM sans
    prénom saisi rate son gel. Et les DEUX ORDRES, parce que le
    registre écrit « NOM Prénom » quand les fiches saisissent souvent
    l'inverse : indexer les deux coûte une ligne et évite un faux négatif
    silencieux.
    """
    registre_id = registre.get("IdRegistre")
    nature = registre.get("Nature", "")
    # Une entité MORALE s'indexe sans ses formes juridiques, nom et alias :
    # « ACME LLC » au registre et « SCI ACME » au CRM se rencontrent sur
    # « acme » (`sans_formes_juridiques`, symétrique de `noms_a_chercher`).
    epurer = sans_formes_juridiques if _est_morale(nature) else (lambda f: f)
    nom = epurer(normaliser(registre.get("Nom")))

    formes: list[tuple[str, str]] = []
    if nom:
        formes.append((nom, "nom"))
        for prenom in _prenoms(registre):
            prenom_normalise = normaliser(prenom)
            if not prenom_normalise:
                continue
            formes.append((f"{nom} {prenom_normalise}", "nom"))
            formes.append((f"{prenom_normalise} {nom}", "nom"))

    for valeur in _valeurs(registre, CHAMP_ALIAS):
        alias = epurer(normaliser(valeur.get("Alias")))
        if alias:
            formes.append((alias, "alias"))

    # Dédoublonnage en gardant l'ordre : un registre publie parfois deux fois
    # la même graphie, et une contrainte d'unicité côté base refuserait
    # l'import entier pour ça.
    vues: set[tuple[str, str]] = set()
    indexes: list[NomIndexe] = []
    for forme, source in formes:
        if forme in vues:
            continue
        vues.add(forme)
        indexes.append(
            NomIndexe(
                registre_id=registre_id,
                nature=nature,
                nom_normalise=forme,
                source=source,
            )
        )
    return indexes


def noms_a_chercher(
    nom: str | None, prenom: str | None, morale: bool = False
) -> list[str]:
    """Les formes qu'une personne du CRM interroge. Symétrique exacte de
    `noms_a_indexer` : les mêmes formes des deux côtés, sinon la règle ne se
    rencontre jamais.

    Un nom vide ne cherche RIEN. Sans cette garde, une fiche à demi remplie
    criblerait la chaîne vide et rapprocherait le registre entier.

    Une société (`morale`) cherche son nom sans ses formes juridiques
    (`sans_formes_juridiques`), ET son nom tel qu'écrit : un miroir indexé
    avec les formes les garde jusqu'au prochain import, et
    la forme écrite ne coûte qu'une ligne de plus à l'égalité.
    """
    nom_normalise = normaliser(nom)
    prenom_normalise = normaliser(prenom)
    if not nom_normalise:
        return []
    if morale:
        epure = sans_formes_juridiques(nom_normalise)
        return list(dict.fromkeys([epure, nom_normalise]))
    if not prenom_normalise:
        return [nom_normalise]
    return [
        nom_normalise,
        f"{nom_normalise} {prenom_normalise}",
        f"{prenom_normalise} {nom_normalise}",
    ]


def date_de_naissance(registre: dict) -> date | None:
    """La date du registre, ou `None`.

    Une date PARTIELLE ne se devine pas : le registre publie parfois une
    année seule, et la compléter au 1er janvier fabriquerait une date qui
    écarterait ensuite un vrai gel. Une valeur aberrante se saute plutôt que
    d'interrompre le rafraîchissement des 6 578 lignes : c'est une source
    externe. Les deux cas réunis représentent environ une date publiée sur
    huit.
    """
    dates = dates_de_naissance(registre)
    return dates[0] if dates else None


def dates_de_naissance(registre: dict) -> list[date]:
    """TOUTES les dates complètes et valides du registre, dans l'ordre publié.

    Un registre aux identités multiples publie plusieurs dates ; ne lire que
    la première écartait un vrai gel dont la date concordait avec la seconde
    (cf. `ecartee_par_les_dates`). Mêmes exclusions que `date_de_naissance` :
    une date partielle ne se devine pas, une aberrante se saute.
    """
    dates: list[date] = []
    for valeur in _valeurs(registre, CHAMP_NAISSANCE):
        jour, mois, annee = (
            valeur.get("Jour"),
            valeur.get("Mois"),
            valeur.get("Annee"),
        )
        if not (jour and mois and annee):
            continue
        try:
            dates.append(date(int(annee), int(mois), int(jour)))
        except (TypeError, ValueError):
            continue
    return dates


def ecartee_par_les_dates(
    date_personne: date | None, dates_registre: list[date]
) -> bool:
    """La date ÉCARTE, elle ne confirme jamais.

    Vrai seulement si les DEUX côtés sont connus et diffèrent. Une date
    manquante d'un côté laisse la correspondance debout : 15 % des personnes
    physiques du registre n'en portent pas, et écarter faute de date
    reviendrait à ne pas les cribler du tout.

    PLUSIEURS DATES AU REGISTRE : « il suffit qu'une confirme, il faut que
    toutes écartent ». Ne comparer que la première date publiée écarterait un
    vrai gel dont la seconde concorde.
    """
    if date_personne is None or not dates_registre:
        return False
    return all(date_personne != d for d in dates_registre)


def date_de_publication(flux: dict) -> date | None:
    """La date que le Trésor estampille sur sa publication, sans l'heure : le
    cron ne compare que des jours."""
    horodatage = ((flux or {}).get("Publications") or {}).get("DatePublication")
    if not isinstance(horodatage, str) or len(horodatage) < 10:
        return None
    try:
        return date.fromisoformat(horodatage[:10])
    except ValueError:
        return None


def registres(flux: dict) -> Iterator[dict]:
    """Les lignes du flux, dans son enveloppe réelle.

    Une forme inattendue LÈVE plutôt que de rendre une liste vide. Une source
    externe qui change de forme doit arrêter l'import, jamais le laisser vider
    la table en silence : un registre vidé, c'est un criblage qui rend
    « aucune correspondance » sur tout le portefeuille, et personne ne le
    verrait.
    """
    publications = (flux or {}).get("Publications")
    if not isinstance(publications, dict):
        raise ValueError(
            "Flux du registre des gels inattendu : clé « Publications » absente."
        )
    detail = publications.get("PublicationDetail")
    if not isinstance(detail, list):
        raise ValueError(
            "Flux du registre des gels inattendu : « PublicationDetail » "
            "n'est pas une liste."
        )
    return iter(detail)


# --- Le miroir en base ------------------------------------------------------


def dernier_import(session: SessionSql) -> GelAvoirsImport | None:
    """Le dernier rafraîchissement réussi, ou `None` si le miroir n'a jamais
    été chargé."""
    return session.execute(
        sa.select(GelAvoirsImport)
        .order_by(GelAvoirsImport.importe_le.desc(), GelAvoirsImport.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def registre_utilisable(session: SessionSql) -> bool:
    """Le miroir dit-il quelque chose de fiable aujourd'hui.

    Jamais chargé, ou chargé il y a plus d'une semaine : non. C'est cette
    fonction qui fait rendre « indisponible » plutôt que « aucune
    correspondance », et la distinction est tout l'enjeu - la seconde est un
    feu vert, la première un aveu d'ignorance.
    """
    dernier = dernier_import(session)
    if dernier is None:
        return False
    age = aujourdhui_paris() - dernier.importe_le
    return age <= timedelta(days=JOURS_AVANT_PEREMPTION)


#: Au-delà de cette chute du nombre de registres d'un import au suivant, le
#: flux est refusé. Le Trésor retire des personnes une à une, au fil des
#: levées de sanctions ; une liste qui perd plus de la moitié de ses lignes
#: d'une publication à l'autre est un flux tronqué, pas une amnistie.
CHUTE_MAXIMALE_REGISTRES = 0.5


def refuser_une_liste_inexploitable(session: SessionSql, nb_registres: int) -> None:
    """Lève `ValueError` sur une liste qu'on ne doit pas poser, AVANT toute
    suppression.

    « UNE LISTE QU'ON NE SAIT PAS LIRE N'EST PAS UNE LISTE. » Un flux de la
    bonne forme mais sans un registre à poser (`PublicationDetail: []`, lignes
    sans `IdRegistre`) viderait le miroir et écrirait la trace du jour : le
    registre redeviendrait « utilisable » et tout le portefeuille passerait
    « aucune correspondance » contre rien. La chute de plus de moitié
    (`CHUTE_MAXIMALE_REGISTRES`) ferme le même trou pour un flux tronqué en
    route.
    """
    if nb_registres == 0:
        raise ValueError(
            "Flux du registre des gels inexploitable : aucun registre à poser."
        )
    dernier = dernier_import(session)
    if dernier is not None and nb_registres < dernier.nb_registres * (
        1 - CHUTE_MAXIMALE_REGISTRES
    ):
        raise ValueError(
            "Flux du registre des gels suspect : "
            f"{nb_registres} registres contre {dernier.nb_registres} au dernier "
            "import, chute de plus de moitié."
        )


def remplacer_le_registre(session: SessionSql, flux: dict) -> GelAvoirsImport:
    """Remplace le miroir par la publication reçue.

    REMPLACE, n'empile pas : une personne retirée de la liste par le Trésor
    ne doit plus se rapprocher chez nous.

    LE FLUX EST VALIDÉ AVANT LA MOINDRE SUPPRESSION. `registres` lève sur une
    forme inattendue, et il est appelé en premier : sans cet ordre, une source
    qui change de forme viderait la table puis échouerait, laissant un
    criblage qui rend « aucune correspondance » sur tout le portefeuille.
    Même ordre pour une liste vide ou tronquée
    (`refuser_une_liste_inexploitable`).
    """
    lignes = list(registres(flux))
    publication = date_de_publication(flux) or aujourdhui_paris()

    registres_a_poser = []
    noms_a_poser = []
    for ligne in lignes:
        id_registre = ligne.get("IdRegistre")
        if id_registre is None:
            continue
        registres_a_poser.append(
            {
                "id_registre": id_registre,
                "nature": ligne.get("Nature", ""),
                "nom": ligne.get("Nom", ""),
                "date_naissance": date_de_naissance(ligne),
                "detail": ligne,
            }
        )
        noms_a_poser.extend(
            {
                "id_registre": id_registre,
                "nom_normalise": indexe.nom_normalise,
                "source": indexe.source,
            }
            for indexe in noms_a_indexer(ligne)
        )

    refuser_une_liste_inexploitable(session, len(registres_a_poser))

    # EN MASSE, et en DEUX temps. Les deux temps parce que la table fille
    # porte une clé étrangère : l'unité de travail de SQLAlchemy ne garantit
    # pas l'ordre parent/enfant dans un même flush quand aucune relation ne
    # les lie. En masse parce que c'est plus de 6 500 registres et 25 000 noms toutes
    # les nuits : autant d'objets ORM coûteraient des minutes là où deux
    # `INSERT` multi-lignes coûtent des secondes.
    session.execute(sa.delete(GelAvoirsRegistre))
    session.execute(sa.insert(GelAvoirsRegistre), registres_a_poser)
    if noms_a_poser:
        session.execute(sa.insert(GelAvoirsNom), noms_a_poser)

    trace = GelAvoirsImport(
        publication_le=publication,
        importe_le=aujourdhui_paris(),
        nb_registres=len(registres_a_poser),
    )
    session.add(trace)
    session.flush()
    return trace


# --- Le criblage d'une personne --------------------------------------------

# Les quatre états du criblage, dont le moteur LCB-FT n'en lit qu'un ; leur
# ordre de gravité est `_ORDRE_DES_ETATS`, plus bas.
ETAT_INDISPONIBLE = "indisponible"
ETAT_RETENUE = "correspondance_retenue"
ETAT_A_LEVER = "correspondance_a_lever"
ETAT_AUCUNE = "aucune_correspondance"


def cribler(session: SessionSql, personne: Personne) -> str:
    """Crible une personne, écrit les correspondances neuves, rend l'état.

    L'état alimente la réponse `gel_avoirs` du questionnaire LCB-FT, qui en
    fait un couperet. Les quatre valeurs sont celles du référentiel
    `services/lcbft.CRIBLAGE` : elles ne se recopient pas ailleurs.

    UNE CORRESPONDANCE DÉJÀ STATUÉE NE SE RÉÉCRIT PAS. Le portefeuille est
    re-criblé à chaque publication ; sans cette règle, une levée serait
    annulée chaque nuit et le conseiller relèverait les mêmes homonymes tous
    les jours.
    """
    if not registre_utilisable(session):
        return ETAT_INDISPONIBLE

    cherches = noms_a_chercher(
        personne.nom, personne.prenom, morale=personne.nature == "morale"
    )
    if cherches:
        _poser_les_correspondances(session, personne, cherches)

    return etat_des_correspondances(session, personne) or ETAT_AUCUNE


def etat_des_correspondances(session: SessionSql, personne: Personne) -> str | None:
    """Ce que les correspondances DÉJÀ POSÉES disent, sans toucher au registre.

    **ELLE SURVIT À LA PÉREMPTION DU MIROIR**, et c'est tout son intérêt. Les
    correspondances sont copiées, jamais pointées (`models/criblage`) : ce que
    le dernier criblage a trouvé reste en base quand le miroir se remplace,
    vieillit ou disparaît. Une panne de cron rend `cribler` « indisponible »,
    elle n'efface pas ce qu'on savait la veille.

    Rend `None` quand elle ne sait rien : aucune correspondance, ou toutes
    levées par un humain. C'est une ABSENCE, pas un feu vert - `cribler` la
    traduit en « aucune correspondance » parce qu'il vient, lui, d'interroger
    un registre utilisable ; `lcbft_controle` ne le peut pas.
    """
    statuts = set(
        session.execute(
            sa.select(CriblageCorrespondance.statut).where(
                CriblageCorrespondance.personne_id == personne.id
            )
        ).scalars()
    )
    if "retenue" in statuts:
        return ETAT_RETENUE
    if "a_lever" in statuts:
        return ETAT_A_LEVER
    return None


# --- La société et les personnes qui la portent -----------------------------

# Du plus anodin au plus grave. « Indisponible » passe sous une correspondance
# connue : une correspondance à lever en dit plus qu'un aveu d'ignorance.
_ORDRE_DES_ETATS = (ETAT_AUCUNE, ETAT_INDISPONIBLE, ETAT_A_LEVER, ETAT_RETENUE)


def personnes_liees(session: SessionSql, personne: Personne) -> list[Personne]:
    """Les personnes qui portent une société : ses bénéficiaires effectifs
    (table `beneficiaire_effectif`) et son dirigeant (`dirigeant_id`). Vide
    pour une personne physique.

    UN GEL S'ÉTEND À LA SOCIÉTÉ QUE LA PERSONNE GELÉE DÉTIENT (lignes
    directrices DG Trésor-ACPR du 16/03/2026, § 141) : cribler la seule
    dénomination laissait passer la société d'un bénéficiaire effectif gelé.
    dénomination laisserait passer la société d'un bénéficiaire effectif gelé.

    TOUTE LIGNE DE LA TABLE COMPTE, quote-part connue ou non : la table ne
    porte que des bénéficiaires désignés, et aucun seuil ne les filtre (le
    doute élargit).
    """
    if personne.nature != "morale":
        return []
    ids = list(
        session.execute(
            sa.select(BeneficiaireEffectif.personne_id).where(
                BeneficiaireEffectif.societe_id == personne.id
            )
        ).scalars()
    )
    if personne.dirigeant_id is not None:
        ids.append(personne.dirigeant_id)
    ids = [i for i in dict.fromkeys(ids) if i != personne.id]
    if not ids:
        return []
    return list(
        session.execute(
            sa.select(Personne)
            .where(Personne.id.in_(ids))
            .order_by(Personne.nom, Personne.prenom, Personne.id)
        ).scalars()
    )


def le_plus_grave(
    etats: list[tuple[str | None, Personne]],
) -> tuple[str | None, Personne | None]:
    """(état, personne qui le porte) le plus grave d'une liste ; les `None`
    (rien de su) ne comptent pas."""
    retenu: tuple[str | None, Personne | None] = (None, None)
    for etat, personne in etats:
        if etat is None:
            continue
        if retenu[0] is None or _ORDRE_DES_ETATS.index(etat) > _ORDRE_DES_ETATS.index(
            retenu[0]
        ):
            retenu = (etat, personne)
    return retenu


def etat_des_correspondances_liees(
    session: SessionSql, personne: Personne
) -> tuple[str | None, Personne | None]:
    """`etat_des_correspondances` de la personne et, pour une société, de
    ses bénéficiaires effectifs et de son dirigeant (`personnes_liees`) : le
    plus grave, et qui le porte. Lecture seule."""
    return le_plus_grave(
        [
            (etat_des_correspondances(session, cible), cible)
            for cible in (personne, *personnes_liees(session, personne))
        ]
    )


def criblage_retenu(
    session: SessionSql, personne: Personne
) -> tuple[str, bool, Personne]:
    """(état, registre périmé, personne qui porte l'état) : ce qu'un contrôle
    LCB-FT retient du criblage.

    Crible la personne et, pour une société, ses bénéficiaires effectifs et
    son dirigeant (`personnes_liees`) ; l'état retenu est le plus grave. Les
    liées sont criblées ICI même quand le cron les saute (un lead n'est pas
    criblé la nuit, `rafraichir_gels_avoirs.STATUTS_CRIBLES`) : le contrôle
    de la société ne doit pas dépendre du statut de ses associés.

    Registre périmé : chacune retombe sur sa dernière correspondance connue
    (`etat_des_correspondances`) ; l'état est vide quand rien n'a jamais été
    su, et c'est à l'appelant de le dire.
    """
    etats: list[tuple[str | None, Personne]] = []
    perime = False
    for cible in (personne, *personnes_liees(session, personne)):
        etat: str | None = cribler(session, cible)
        if etat == ETAT_INDISPONIBLE:
            perime = True
            etat = etat_des_correspondances(session, cible)
        etats.append((etat, cible))
    etat, porteur = le_plus_grave(etats)
    return etat or "", perime, porteur or personne


#: En deçà, l'égalité seule : un nom de 4 lettres muté d'une lettre n'est
#: plus le même nom, le rapprocher inventerait (banc décrit en tête).
LONGUEUR_MINIMALE_APPROCHEE = 5

#: `levenshtein_less_equal` de Postgres refuse au-delà de 255 caractères ;
#: la forme la plus longue du miroir réel en fait 198, la garde est une
#: assurance, pas un cas connu.
_PLAFOND_LEVENSHTEIN = 255


def _poser_les_correspondances(
    session: SessionSql, personne: Personne, cherches: list[str]
) -> None:
    # L'égalité d'abord, la distance ensuite (en tête de module : rattrapage
    # 200/200 pour une correspondance de plus). `levenshtein_less_equal` et
    # non `levenshtein` : elle s'arrête de compter au seuil, le scan des
    # 25 122 formes reste sous 10 ms par forme cherchée.
    conditions = [GelAvoirsNom.nom_normalise.in_(cherches)]
    for forme in cherches:
        if not LONGUEUR_MINIMALE_APPROCHEE <= len(forme) <= _PLAFOND_LEVENSHTEIN:
            continue
        conditions.append(
            sa.and_(
                sa.func.length(GelAvoirsNom.nom_normalise)
                <= _PLAFOND_LEVENSHTEIN,
                sa.func.levenshtein_less_equal(
                    GelAvoirsNom.nom_normalise, forme, 1
                )
                <= 1,
            )
        )
    trouvees = session.execute(
        sa.select(GelAvoirsNom, GelAvoirsRegistre)
        .join(
            GelAvoirsRegistre,
            GelAvoirsRegistre.id_registre == GelAvoirsNom.id_registre,
        )
        .where(sa.or_(*conditions))
    ).all()

    deja = set(
        session.execute(
            sa.select(CriblageCorrespondance.id_registre).where(
                CriblageCorrespondance.personne_id == personne.id
            )
        ).scalars()
    )
    publication = dernier_import(session)
    for indexe, registre in trouvees:
        if registre.id_registre in deja:
            continue
        # Toutes les dates publiées, relues dans le détail déjà en base : la
        # colonne `date_naissance` ne porte que la première.
        if ecartee_par_les_dates(
            personne.date_naissance, dates_de_naissance(registre.detail or {})
        ):
            continue
        deja.add(registre.id_registre)
        session.add(
            CriblageCorrespondance(
                personne_id=personne.id,
                id_registre=registre.id_registre,
                # COPIÉ : le miroir se remplace, la preuve reste.
                nom_registre=registre.nom,
                source=indexe.source,
                publication_le=(
                    publication.publication_le if publication else aujourdhui_paris()
                ),
            )
        )
    session.flush()


def statuer(
    session: SessionSql,
    correspondance: CriblageCorrespondance,
    statut: str,
    utilisateur_id,
    motif: str,
) -> CriblageCorrespondance:
    """Un humain lève ou retient. Le motif est exigé par la base : une levée
    sans motif ne se relit pas, et c'est elle qu'un contrôleur viendra lire.
    """
    correspondance.statut = statut
    correspondance.statue_par = utilisateur_id
    correspondance.statue_le = datetime.now(timezone.utc)
    correspondance.motif = motif
    session.flush()
    return correspondance
