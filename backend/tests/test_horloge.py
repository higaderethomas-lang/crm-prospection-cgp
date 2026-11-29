"""Horloge métier (`services/horloge.py`) : le jour courant du produit se
lit en Europe/Paris, jamais dans le fuseau du serveur (UTC en prod)."""

from datetime import date, datetime, timezone

from app.services import horloge


def test_aujourdhui_paris_dans_la_fenetre_ou_utc_est_encore_hier(monkeypatch):
    # 22h30 UTC un 14 août = déjà le 15 août à Paris (UTC+2 l'été) : la
    # fenêtre exacte où date.today() (UTC) rendrait la veille.
    fige = datetime(2026, 8, 14, 22, 30, tzinfo=timezone.utc)

    class DatetimeFige(datetime):
        @classmethod
        def now(cls, tz=None):
            return fige.astimezone(tz) if tz else fige.replace(tzinfo=None)

    monkeypatch.setattr(horloge, "datetime", DatetimeFige)
    assert horloge.aujourdhui_paris().isoformat() == "2026-08-15"


def test_aujourdhui_paris_en_journee(monkeypatch):
    fige = datetime(2026, 8, 14, 12, 0, tzinfo=timezone.utc)

    class DatetimeFige(datetime):
        @classmethod
        def now(cls, tz=None):
            return fige.astimezone(tz) if tz else fige.replace(tzinfo=None)

    monkeypatch.setattr(horloge, "datetime", DatetimeFige)
    assert horloge.aujourdhui_paris().isoformat() == "2026-08-14"


# --- La garde « date de signature future », UNE seule -----------------------


def test_une_date_future_est_refusee():
    import pytest

    from app.erreurs import ErreurApi

    with pytest.raises(ErreurApi) as leve:
        horloge.refuser_date_future(date(2099, 1, 1), "date_signature")
    assert leve.value.code == "champs_invalides"
    assert leve.value.http_status == 422
    assert leve.value.details == {"date_signature": "date future"}


def test_le_jour_de_paris_n_est_pas_du_futur_quand_utc_est_encore_hier(monkeypatch):
    """22h30 UTC le 14 = le 15 à Paris. La garde bornait sur `date.today()`,
    donc sur UTC : un conseiller qui datait du 15 à 00h30 se voyait refuser
    sa propre journée."""
    fige = datetime(2026, 8, 14, 22, 30, tzinfo=timezone.utc)

    class DatetimeFige(datetime):
        @classmethod
        def now(cls, tz=None):
            return fige.astimezone(tz) if tz else fige.replace(tzinfo=None)

    monkeypatch.setattr(horloge, "datetime", DatetimeFige)
    horloge.refuser_date_future(date(2026, 8, 15), "date_signature")


def test_les_deux_routeurs_appellent_la_meme_garde():
    """Sept lignes byte-identiques vivaient dans `reglementaire.py` et dans
    `enveloppes_signature.py`, la seconde hors de la doctrine de ce module."""
    import inspect

    from app.routers import enveloppes_signature, reglementaire

    for module in (reglementaire, enveloppes_signature):
        source = inspect.getsource(module)
        assert "La date de signature ne peut pas être dans le futur." not in source
        assert "refuser_date_future" in source
