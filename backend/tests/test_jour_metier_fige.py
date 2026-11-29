"""Minuit ne tombe plus au milieu d'un test.

**Le défaut, mesuré.** Un test qui lit le jour à 23 h 59 et laisse le service
le relire à 00 h 00 compare deux jours différents. Rien dans le code ne bouge :
c'est l'horloge qui passe entre les deux lectures. Sur la suite entière, avec
la bascule forcée entre la première lecture et la suivante, **60 tests
tombaient**. Les rouges sont aléatoires, ne se reproduisent pas le lendemain
matin, et ont déjà coûté une matinée d'enquête sur une régression qui
n'existait pas.

**Le remède** est la fixture `jour_metier_fige` de `conftest.py` : elle appelle
`aujourdhui_paris()` UNE fois au début de chaque test et repose cette valeur
sur `horloge` et sur tous les modules qui ont importé le symbole directement.
Les deux côtés, service et test, lisent alors le même jour du début à la fin.

**Mesure d'après**, suite entière avec la bascule forcée : 5938 verts, zéro
rouge. Fixture neutralisée sur quatre fichiers représentatifs : 26 rouges,
puis 0 une fois restaurée - la garde mord.

Ce fichier tient les trois propriétés dont dépend le remède. Les casser, c'est
rouvrir les 60 rouges intermittents.
"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.routers import leads
from app.services import horloge


class _HorlogeQuiBascule(datetime):
    """Minuit tombe entre la première lecture et la suivante.

    C'est le défaut réel, réduit à sa plus simple expression : le premier appel
    rend 23 h 59 min 59 s heure de Paris, tous les suivants rendent le
    lendemain.
    """

    _premier = True
    _veille = datetime(2026, 9, 4, 21, 59, 59, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):  # noqa: ANN001, ANN206 - meme signature que l'originale
        instant = cls._veille if cls._premier else cls._veille + timedelta(seconds=2)
        cls._premier = False
        return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)


def test_le_jour_ne_bascule_pas_au_milieu_du_test(monkeypatch) -> None:
    """Deux lectures du jour, séparées par minuit, rendent le même jour."""
    monkeypatch.setattr(horloge, "datetime", _HorlogeQuiBascule)
    _HorlogeQuiBascule._premier = True
    premier = horloge.aujourdhui_paris()
    second = horloge.aujourdhui_paris()
    assert premier == second, (
        "l'horloge a bascule entre deux lectures du meme test : la fixture "
        "jour_metier_fige de conftest.py ne s'applique plus"
    )


def test_les_modules_qui_ont_importe_le_symbole_voient_le_meme_jour() -> None:
    """`from ... import aujourdhui_paris` lie la fonction à l'import.

    Reposer la valeur sur le seul module d'origine laisserait les 52 autres sur
    l'ancienne, et la divergence reviendrait par eux. La fixture les parcourt
    tous ; cette garde en vérifie un, pris au hasard du périmètre.
    """
    assert leads.aujourdhui_paris is horloge.aujourdhui_paris
    assert leads.aujourdhui_paris() == horloge.aujourdhui_paris()


def test_avec_un_argument_ce_n_est_plus_une_horloge() -> None:
    """`aujourdhui_paris(x)` convertit, elle ne lit pas l'heure.

    C'est la moitié du contrat que la première écriture de la fixture avait
    perdue : elle rendait le jour figé même quand on lui donnait un instant, et
    l'âge d'une réservation vieille de 47 jours tombait à 0. Un gel qui écrase
    aussi les conversions ne fige pas l'horloge, il efface le passé.
    """
    veille_de_noel = datetime(2025, 12, 24, 23, 30, tzinfo=ZoneInfo("Europe/Paris"))
    assert horloge.aujourdhui_paris(veille_de_noel) == date(2025, 12, 24)
    # Et le lendemain a Paris, alors qu'a Londres il est encore le 24.
    minuit_passe = datetime(2025, 12, 24, 23, 30, tzinfo=timezone.utc)
    assert horloge.aujourdhui_paris(minuit_passe) == date(2025, 12, 25)
