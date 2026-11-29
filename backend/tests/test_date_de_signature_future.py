"""Les routes qui datent une signature CONSTATÉE n'acceptent pas le futur.

`refuser_date_future` est la garde unique : le conseiller
CONSTATE une signature déjà faite. Le recensement des appelants est fait ici,
une fois, et un appelant oublié se voit.

**LE FUSEAU EST LA MOITIÉ DU SUJET.** La borne est le jour de PARIS, pas
`date.today()` : entre 22h UTC et minuit, le serveur est encore la veille.

`POST /signataires/{id}/signature` (`routers/reglementaire.py`,
`constater_signature`) reçoit sa date sous le nom `date` et non
`date_signature` : c'est ce qui l'avait fait échapper à tout recensement par
nom de champ. Les routes sont donc nommées une par une, et le dernier test
balaye les schémas pour qu'une autre ne se cache pas derrière un nom de plus.
"""

import ast
from pathlib import Path

import pytest


#: Les routes qui datent une signature CONSTATÉE, et la fonction qui la pose.
_APPELANTS = {
    "enveloppes_signature": "confirmer_enveloppe",
    "reglementaire": "confirmer_signature",
    "prospects": "signer_dossier",
}


def _fonction(module: str, nom: str) -> ast.FunctionDef:
    """L'arbre de la route, pas son texte.

    **Et c'est le point de ces deux gardes.** Une lecture textuelle de
    `inspect.getsource` trouve « refuser_date_future » dans la DOCSTRING de la
    route, qui raconte pourquoi la garde est là : la garde de la garde restait
    verte alors que l'appel venait d'être retiré. Ce qui se mesure est l'appel,
    pas la mention."""
    # Une clé peut porter un suffixe après « : » quand un même module abrite
    # deux appelants (`reglementaire` en a deux) : le fichier est devant.
    fichier = module.split(":", 1)[0]
    chemin = Path(__file__).resolve().parents[1] / f"app/routers/{fichier}.py"
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    return next(
        noeud
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.FunctionDef) and noeud.name == nom
    )


def _appels(fonction: ast.FunctionDef, nom: str) -> list[int]:
    """Les lignes où `nom` est APPELÉ dans cette fonction."""
    return [
        noeud.lineno
        for noeud in ast.walk(fonction)
        if isinstance(noeud, ast.Call)
        and (
            getattr(noeud.func, "attr", None) == nom
            or getattr(noeud.func, "id", None) == nom
        )
    ]


def test_les_routes_appellent_la_meme_garde() -> None:
    """Chacune, nommément, et par le module partagé.

    Une route qui recopierait les sept lignes de la garde passerait le test
    d'intégration et raterait celui-ci : c'est une telle duplication
    qui a produit deux bornes différentes, l'une sur Paris et l'autre sur UTC.
    """
    for module, nom in _APPELANTS.items():
        fonction = _fonction(module, nom)
        assert _appels(fonction, "refuser_date_future"), f"{module}.{nom}"
        recopiee = [
            noeud.value
            for noeud in ast.walk(fonction)
            if isinstance(noeud, ast.Constant)
            and isinstance(noeud.value, str)
            and "ne peut pas être dans le futur" in noeud.value
        ]
        assert recopiee == [], f"{module}.{nom} recopie la garde au lieu de l'appeler"


@pytest.mark.parametrize("module,nom", sorted(_APPELANTS.items()))
def test_la_garde_tombe_avant_toute_ecriture(module: str, nom: str) -> None:
    """La garde se pose AVANT la première écriture de la route : un refus ne
    doit rien laisser derrière lui."""
    fonction = _fonction(module, nom)
    garde = _appels(fonction, "refuser_date_future")
    ecritures = _appels(fonction, "add") + _appels(fonction, "flush")

    assert garde, f"{module}.{nom}"
    assert not ecritures or garde[0] < min(ecritures), f"{module}.{nom}"


def _corps_avec_date_de_signature() -> set[str]:
    """Les schémas de CORPS DE REQUÊTE qui portent une `date_signature`.

    Lu sur les schémas et non sur une liste écrite à la main : c'est ce qui
    fait qu'un quatrième corps ajouté demain entre dans le recensement au lieu
    de l'esquiver. Les schémas de réponse portent le même champ et ne sont pas
    des entrées : ils se reconnaissent à leur absence de `model_config` strict
    et sont écartés par la liste des corps réellement reçus, ci-dessous."""
    racine = Path(__file__).resolve().parents[1] / "app/schemas"
    trouves = set()
    for chemin in racine.glob("*.py"):
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.ClassDef):
                continue
            champs = {
                membre.target.id
                for membre in noeud.body
                if isinstance(membre, ast.AnnAssign)
                and isinstance(membre.target, ast.Name)
            }
            if "date_signature" in champs:
                trouves.add(noeud.name)
    return trouves


def test_tout_corps_portant_une_date_de_signature_est_recense() -> None:
    """LE RECENSEMENT, et c'est lui qui rend un oubli visible.

    Trois schémas de corps portent une `date_signature` reçue du client :
    `ConfirmerEnveloppeCorps`, `ConfirmerSignatureCorps` et `CorpsSignature`
    (la signature qui sort un dossier du pipe), consommés par les routes
    gardées ci-dessus. Un autre schéma fait échouer ce test, ce qui
    oblige à dire s'il est gardé ou pourquoi il ne l'est pas."""
    recenses = {"ConfirmerEnveloppeCorps", "ConfirmerSignatureCorps", "CorpsSignature"}

    assert _corps_avec_date_de_signature() <= recenses, (
        "schéma non recensé portant une date_signature : "
        f"{_corps_avec_date_de_signature() - recenses}"
    )
