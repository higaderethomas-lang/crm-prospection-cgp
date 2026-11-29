"""Le rapprochement du criblage : normalisation, noms à indexer, écartement.

CE QUE CE FICHIER TIENT. Le registre national des gels n'expose **aucun
endpoint de recherche par nom** : le rapprochement se fait forcément chez
nous, et c'est donc nous qui répondons de ses faux négatifs. Deux règles le
gouvernent, et elles tirent en sens opposé :

- **RATISSER LARGE** : un gel manqué est une infraction. Alias, ordre
  nom/prénom, accents, particules, tout doit se rapprocher.
- **NE JAMAIS CONCLURE SEUL** : plus du quart des personnes physiques du
  registre n'ont pas de date de naissance EXPLOITABLE (mesuré sur un
  fichier de 4 632 : 3 402 dates utilisables, 73 %). Rien ne départage
  un homonyme automatiquement.

D'où la doctrine testée ici : **la date de naissance ÉCARTE, elle ne confirme
jamais.** Deux dates connues et différentes retirent la correspondance ; une
date manquante d'un côté la laisse debout, à lever par un humain.

Formes de données recopiées du flux réel (`derniere-publication-flux-json`).
"""

from datetime import date

import pytest

from app.services import criblage


# Un registre tel que le Trésor le rend, réduit à ce que le rapprochement lit.
def _registre(
    id_registre: int = 4240,
    nature: str = "Personne physique",
    nom: str = "CLEMENT",
    prenoms: tuple[str, ...] = ("Serge Andrew",),
    alias: tuple[str, ...] = ("Сет Эндрю КЛАРМАН",),
    naissance: tuple[str, str, str] | None = ("20", "10", "1976"),
) -> dict:
    detail = []
    if prenoms:
        detail.append(
            {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": p} for p in prenoms]}
        )
    if alias:
        detail.append(
            {
                "TypeChamp": "ALIAS",
                "Valeur": [{"Alias": a, "Commentaire": ""} for a in alias],
            }
        )
    if naissance:
        jour, mois, annee = naissance
        detail.append(
            {
                "TypeChamp": "DATE_DE_NAISSANCE",
                "Valeur": [
                    {"Jour": jour, "Mois": mois, "Annee": annee, "Commentaire": ""}
                ],
            }
        )
    return {
        "IdRegistre": id_registre,
        "Nature": nature,
        "Nom": nom,
        "RegistreDetail": detail,
    }


# --- La normalisation, règle unique des deux côtés -------------------------


@pytest.mark.parametrize(
    "brut,attendu",
    [
        ("CLEMENT", "clement"),
        ("Müller", "muller"),
        ("Éric", "eric"),
        ("  DE   LA   TOUR  ", "de la tour"),
        ("Ben-Ali", "ben ali"),
        ("O'BRIEN", "o brien"),
        ("Jean-Pierre  Dupont", "jean pierre dupont"),
    ],
)
def test_la_normalisation_ecrase_casse_accents_et_ponctuation(
    brut: str, attendu: str
) -> None:
    """Une seule règle, appliquée à l'indexation ET à la recherche. Deux
    règles qui divergeraient d'un caractère feraient rater des gels sans que
    rien ne le dise."""
    assert criblage.normaliser(brut) == attendu


def test_la_normalisation_ne_casse_pas_un_alphabet_non_latin() -> None:
    """Un tiers des alias du registre sont en cyrillique ou en arabe. Les
    translittérer serait inventer ; on les garde tels quels, en minuscules :
    ils ne se rapprocheront que d'une saisie dans le même alphabet, ce qui est
    déjà mieux que de les perdre."""
    assert criblage.normaliser("КЛАРМАН") == "кларман"


def test_une_chaine_vide_ne_produit_pas_de_nom() -> None:
    assert criblage.normaliser("") == ""
    assert criblage.normaliser("   -  ") == ""


# --- Ce que l'import indexe ------------------------------------------------


def test_le_nom_seul_et_le_nom_complet_sont_tous_deux_indexes() -> None:
    """Le registre ne donne pas de forme canonique : « CLEMENT » et
    « CLEMENT Serge Andrew » doivent tous deux se rapprocher, sinon
    une fiche sans prénom saisi rate son gel."""
    noms = {n.nom_normalise for n in criblage.noms_a_indexer(_registre())}

    assert "clement" in noms
    assert "clement serge andrew" in noms


def test_les_deux_ordres_nom_prenom_sont_indexes() -> None:
    """Le registre écrit « NOM Prénom », les fiches du CRM saisissent souvent
    l'inverse. Indexer les deux ordres coûte une ligne et évite un faux
    négatif silencieux."""
    noms = {n.nom_normalise for n in criblage.noms_a_indexer(_registre())}

    assert "serge andrew clement" in noms


def test_les_alias_sont_indexes_et_marques_comme_tels() -> None:
    """Un alias qui se rapproche n'a pas la même force qu'un nom officiel :
    l'écran doit pouvoir le dire au conseiller qui lève la correspondance."""
    noms = criblage.noms_a_indexer(_registre())
    alias = [n for n in noms if n.source == "alias"]

    assert alias
    assert "кларман" in " ".join(n.nom_normalise for n in alias)


def test_un_registre_sans_prenom_ni_alias_indexe_quand_meme_son_nom() -> None:
    """Le cas des personnes morales et des navires : 1 907 et 39 lignes du
    fichier, sans prénom."""
    morale = _registre(
        nature="Personne morale", nom="DELAUNAY SARL", prenoms=(), alias=(),
        naissance=None,
    )

    noms = {n.nom_normalise for n in criblage.noms_a_indexer(morale)}

    # Cherchée sans sa forme juridique.
    assert noms == {"delaunay"}


def test_chaque_nom_indexe_porte_son_registre_et_sa_nature() -> None:
    """Sans eux, une correspondance ne saurait pas quoi montrer au conseiller
    ni sur quelle ligne du registre pointer."""
    noms = criblage.noms_a_indexer(_registre())

    assert all(n.registre_id == 4240 for n in noms)
    assert all(n.nature == "Personne physique" for n in noms)


# --- Ce que la recherche demande -------------------------------------------


def test_la_recherche_interroge_les_deux_ordres_et_le_nom_seul() -> None:
    """Symétrique de l'indexation : les mêmes formes des deux côtés, sinon la
    règle ne se rencontre jamais."""
    cherches = set(criblage.noms_a_chercher("Clement", "Serge Andrew"))

    assert "clement" in cherches
    assert "clement serge andrew" in cherches
    assert "serge andrew clement" in cherches


def test_une_personne_sans_prenom_cherche_son_nom_seul() -> None:
    assert set(criblage.noms_a_chercher("SAS Famille", None)) == {"sas famille"}


def test_un_nom_vide_ne_cherche_rien() -> None:
    """Sinon une fiche à demi remplie criblerait la chaîne vide et
    rapprocherait tout le registre."""
    assert criblage.noms_a_chercher("", None) == []
    assert criblage.noms_a_chercher("  ", "  ") == []


# --- Les formes juridiques d'une personne morale ---------------------------


def test_une_societe_cherche_son_nom_sans_sa_forme_juridique() -> None:
    """La forme juridique se retire du nom cherché. La forme écrite reste
    cherchée aussi : un miroir indexé avec l'ancienne règle la porte
    encore jusqu'au prochain import."""
    cherches = criblage.noms_a_chercher("SCI Acme Holding", None, morale=True)

    assert "acme" in cherches
    assert "sci acme holding" in cherches


def test_une_societe_dont_le_nom_n_est_que_forme_garde_son_nom() -> None:
    """Retirer toutes les formes ne laisserait rien à chercher : la société
    passerait « aucune correspondance » sans avoir été criblée."""
    assert criblage.noms_a_chercher("Holding SAS", None, morale=True) == ["holding sas"]


def test_une_entree_morale_du_registre_s_indexe_sans_sa_forme() -> None:
    registre = _registre(
        nature="Personne morale", nom="ACME Llc", prenoms=(), alias=("ACME Group Ltd",),
        naissance=None,
    )

    formes = {(i.nom_normalise, i.source) for i in criblage.noms_a_indexer(registre)}

    # Une graphie déjà indexée ne l'est pas deux fois : l'alias épuré se
    # confond avec le nom.
    assert formes == {("acme", "nom")}


def test_une_entree_physique_du_registre_garde_tous_ses_mots() -> None:
    registre = _registre(nom="SA", prenoms=("Pascal",), alias=(), naissance=None)

    assert "sa" in {i.nom_normalise for i in criblage.noms_a_indexer(registre)}


# --- La date de naissance écarte, elle ne confirme jamais ------------------


def test_deux_dates_connues_et_differentes_ecartent_la_correspondance() -> None:
    assert criblage.ecartee_par_les_dates(date(1980, 5, 3), [date(1976, 10, 20)]) is True


def test_deux_dates_egales_n_ecartent_pas() -> None:
    assert criblage.ecartee_par_les_dates(date(1976, 10, 20), [date(1976, 10, 20)]) is False


def test_une_date_manquante_cote_registre_n_ecarte_jamais() -> None:
    """LE test qui compte : plus du quart des personnes physiques du
    registre n'ont pas de date exploitable (1 230 sur 4 632 dans un
    fichier mesuré). Écarter faute de date reviendrait à ne pas les cribler."""
    assert criblage.ecartee_par_les_dates(date(1980, 5, 3), []) is False


def test_une_date_manquante_cote_client_n_ecarte_jamais() -> None:
    assert criblage.ecartee_par_les_dates(None, [date(1976, 10, 20)]) is False


def test_deux_dates_manquantes_n_ecartent_pas() -> None:
    assert criblage.ecartee_par_les_dates(None, []) is False


def test_une_date_du_registre_qui_concorde_suffit_a_garder() -> None:
    """Il suffit qu'une confirme, il
    faut que toutes écartent."""
    dates = [date(1950, 2, 1), date(1976, 10, 20)]

    assert criblage.ecartee_par_les_dates(date(1976, 10, 20), dates) is False
    assert criblage.ecartee_par_les_dates(date(1980, 5, 3), dates) is True


def test_toutes_les_dates_completes_se_lisent_dans_le_detail() -> None:
    registre = _registre()
    registre["RegistreDetail"][-1]["Valeur"] += [
        {"Jour": "", "Mois": "", "Annee": "1951"},
        {"Jour": "1", "Mois": "2", "Annee": "1950"},
    ]

    assert criblage.dates_de_naissance(registre) == [date(1976, 10, 20), date(1950, 2, 1)]


# --- La date lue dans le registre ------------------------------------------


def test_la_date_de_naissance_se_lit_dans_le_detail() -> None:
    assert criblage.date_de_naissance(_registre()) == date(1976, 10, 20)


def test_un_registre_sans_date_de_naissance_en_rend_aucune() -> None:
    assert criblage.date_de_naissance(_registre(naissance=None)) is None


def test_une_date_partielle_du_registre_ne_se_devine_pas() -> None:
    """Le registre publie parfois une année seule. Compléter au 1er janvier
    fabriquerait une date qui écarterait ensuite un vrai gel."""
    partielle = _registre(naissance=("", "", "1976"))

    assert criblage.date_de_naissance(partielle) is None


def test_une_date_aberrante_ne_fait_pas_tomber_l_import() -> None:
    """Le registre est une source externe : une valeur illisible se saute, elle
    n'interrompt pas le rafraîchissement des 6 578 lignes."""
    assert criblage.date_de_naissance(_registre(naissance=("32", "13", "1976"))) is None


# --- La lecture du flux ----------------------------------------------------


def test_les_registres_se_lisent_dans_l_enveloppe_du_flux() -> None:
    """Forme réelle : `{"Publications": {"DatePublication": ...,
    "PublicationDetail": [...]}}`."""
    flux = {
        "Publications": {
            "DatePublication": "2026-08-22T07:37:40.7868624+02:00",
            "PublicationDetail": [_registre(), _registre(id_registre=99)],
        }
    }

    assert criblage.date_de_publication(flux) == date(2026, 8, 22)
    assert [r["IdRegistre"] for r in criblage.registres(flux)] == [4240, 99]


def test_un_flux_qui_n_a_pas_la_forme_attendue_est_refuse() -> None:
    """Une source externe qui change de forme doit ARRÊTER l'import, jamais le
    laisser vider la table en silence : un registre vidé, c'est un criblage
    qui rend « aucune correspondance » sur tout le portefeuille."""
    with pytest.raises(ValueError):
        criblage.registres({"autre_chose": []})
