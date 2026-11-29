"""Le bilan imprimé : champs supprimés, libellé des dispositifs, moyens
d'investissement, net estimé."""

from sqlalchemy.orm import Session as SessionSql

from app.models.organisation import Utilisateur
from app.services.rapports import formats
from tests.test_rapport_bilan import _chiffres, _paire, _rendre


def _salaire(net: str = "", brut: str = "") -> dict:
    return {"id": "r1", "titulaire": "personne1", "categorie": "traitements_salaires",
            "libelle": "Salaire", "montant_net": net, "montant_brut": brut}


def _en_tetes_revenus(html: str) -> list[str]:
    """Les en-têtes du tableau des revenus, dans l'ordre."""
    texte = _chiffres(html)
    tableau = texte[texte.index("Net imposable</th>") - 600:]
    tete = tableau[tableau.index("<tr>"):tableau.index("</tr>")]
    return [cellule.split(">")[-1] for cellule in tete.split("</th>")[:-1]]


def test_le_detenteur_en_premiere_colonne_des_revenus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, {"revenus": [_salaire(net="50 000")]})
    assert _en_tetes_revenus(html)[:3] == ["Détenteur", "Libellé", "Catégorie"]


def test_la_residence_fiscale_s_imprime_dans_l_etat_civil(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    fiche = {"personne1": {"nom": "Vasseur", "prenom": "Géraldine", "residenceFiscale": "ue_eee",
                           "residenceFiscaleAutreAdresse": True, "adresseFiscale": "3 via Roma",
                           "codePostalFiscal": "00100", "villeFiscale": "Rome"}}
    html = _rendre(session, utilisateur_dev, fiche)
    assert _paire(html, "Résidence fiscale") == "Union européenne ou EEE, hors France"
    assert _paire(html, "Adresse de résidence fiscale") == "3 via Roma, 00100 Rome"


def test_lieu_de_domicile_et_niveau_d_etudes_ne_s_impriment_plus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Ni l'un ni l'autre n'a plus de champ à l'écran ; une valeur stockée reste en base."""
    fiche = {"personne1": {"nom": "Vasseur", "lieuDomicile": "Annecy", "niveauEtudes": "bac_5"}}
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Lieu de domicile" not in html and "Annecy" not in html
    assert "Niveau d'études" not in html and "Bac + 5" not in html


def test_le_texte_libre_des_dispositifs_porte_le_libelle_de_l_ecran(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    html = _rendre(session, utilisateur_dev, {"dispositifsFiscaux": "Girardin 2024"})
    assert _paire(html, "Autres dispositifs") == "Girardin 2024"
    assert "Dispositifs en cours" not in html


def test_les_moyens_d_investissement_s_impriment_sans_charge_ni_credit(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Les charges sont facultatives ; la capacité d'épargne et l'épargne
    à investir ne dépendent pas d'elles."""
    fiche = {"revenus": [_salaire(net="50 000")], "effortEpargneMensuel": "800",
             "epargneDisponibleInvestir": "30 000"}
    html = _rendre(session, utilisateur_dev, fiche)
    assert "Moyens d&#x27;investissement" in html
    assert _paire(html, "Enveloppe confiée") == "30 000 €"


def test_un_net_estime_ne_s_imprime_plus(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Seules les saisies et les calculs simples. Un net tiré du brut
    par un taux de passage ne s'imprime pas avec une astérisque : un tiret, et le
    total ne compte que les nets saisis."""
    fiche = {"revenus": [
        _salaire(brut="60 000"),
        {"id": "r2", "titulaire": "personne1", "categorie": "rcm_interets",
         "libelle": "Intérêts", "montant_net": "1 000"},
    ]}
    html = _chiffres(_rendre(session, utilisateur_dev, fiche))
    assert "class='estime'" not in html and "Net estimé" not in html
    tableau = html[html.index("Net imposable</th>"):]
    tableau = tableau[:tableau.index("</table>")]
    rangees = tableau.split("<tr")
    salaire = next(r for r in rangees if "Salaire" in r)
    cellules = [c.split(">", 1)[1].split("</td>", 1)[0] for c in salaire.split("<td")[1:]]
    assert cellules[3] == formats.TIRET  # Détenteur, Libellé, Catégorie, Net
    total = next(r for r in rangees if "Total" in r)
    assert "1 000 €" in total and "46 800" not in total
    # « Revenus du foyer » de la situation fiscale lit les mêmes lignes (47 800 € avant).
    assert _paire(html, "Revenus du foyer") == "1 000 €"


def test_les_dons_d_avant_ne_s_impriment_plus_dans_les_charges(
    session: SessionSql, utilisateur_dev: Utilisateur
) -> None:
    """Hors du total des charges (`charges_du_foyer`) : la ligne ne s'imprime
    plus non plus, la colonne s'additionne."""
    html = _rendre(session, utilisateur_dev, {"donsAssociations": "1 000", "salariesDomicile": "3 000"})
    assert "Dons aux associations" not in html
    assert _paire(html, "Employé à domicile") == "3 000 €"
