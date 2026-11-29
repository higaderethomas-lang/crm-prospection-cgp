"""SIREN et ORIAS s'impriment groupés, quelle que soit la saisie.

Le PATCH range SIREN et
ORIAS en chiffres seuls, si bien qu'un cabinet saisi après la règle lisait
« SIREN 812345676 » et « ORIAS 20123456 » dans ses documents, quand les
cabinets du seed lisaient « 793 214 665 » et « 19 000 042 ». Le format est
celui de l'affichage, pas du stockage : on groupe à l'impression, et une
valeur qui n'a pas le compte de chiffres (texte libre d'avant la règle) sort
telle quelle.
"""

from app.models.organisation import Cabinet
from app.services.rapports import formats, mentions


def test_le_siren_se_groupe_en_trois_fois_trois() -> None:
    assert formats.siren("812345676") == "812 345 676"
    assert formats.siren("812 345 676") == "812 345 676"
    assert formats.siren("ABC") == "ABC"
    assert formats.siren("") == ""


def test_l_orias_se_groupe_en_deux_trois_trois() -> None:
    assert formats.orias("20123456") == "20 123 456"
    assert formats.orias("19 000 042") == "19 000 042"
    assert formats.orias("x") == "x"


def test_les_documents_impriment_les_numeros_groupes() -> None:
    cabinet = Cabinet(nom="Cabinet Sauvage", siren="812345676", code_orias="20123456")
    identite = mentions.depuis_cabinet(cabinet)
    assert mentions.immatriculation(identite) == "SIREN 812 345 676"
    assert mentions.numero_orias(identite) == "20 123 456"
    assert "ORIAS sous le n° 20 123 456" in mentions.orias(identite)


def test_le_prefixe_saisi_ne_bloque_pas_le_groupement() -> None:
    cabinet = Cabinet(nom="Cabinet Sauvage", code_orias="ORIAS n° 20123456")
    assert mentions.numero_orias(mentions.depuis_cabinet(cabinet)) == "20 123 456"
