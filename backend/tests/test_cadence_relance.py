"""La cadence des relances, écrite une fois."""

from datetime import date, datetime, timedelta, timezone

from app.services import cadence_relance as c


def test_le_palier_le_plus_urgent_franchi():
    assert c.palier_du(31, (30, 15, 10)) is None
    assert c.palier_du(30, (30, 15, 10)) == 30
    assert c.palier_du(12, (30, 15, 10)) == 15
    assert c.palier_du(3, (30, 15, 10)) == 10


def test_rien_a_l_echeance_ni_apres():
    assert c.palier_du(0, (30, 15, 10)) is None
    assert c.palier_du(-5, (30, 15, 10)) is None
    assert c.palier_du(None, (30, 15, 10)) is None


def test_trois_jours_metier():
    assert not c.seuil_atteint(date(2026, 10, 26), date(2026, 10, 28))
    assert c.seuil_atteint(date(2026, 10, 26), date(2026, 10, 29))


def test_l_heure_de_relance_est_celle_de_paris():
    moment = c.a_l_heure_de_relance(date(2026, 10, 31), 7)
    assert (moment.date(), moment.hour, str(moment.tzinfo)) == (date(2026, 11, 7), 9, "Europe/Paris")


def _utc(*parties):
    return datetime(*parties, tzinfo=timezone.utc)


def test_la_prochaine_heure_de_relance_laisse_le_delai():
    """Hiver, Paris = UTC+1. À 6h Paris, 9h du jour ; à 8h30 avec une heure de
    délai, 9h du lendemain ; sans délai, 9h du jour."""
    une_heure = timedelta(hours=1)
    assert c.prochaine_heure_de_relance(_utc(2026, 11, 4, 5, 0), une_heure) == _utc(2026, 11, 4, 8, 0)
    assert c.prochaine_heure_de_relance(_utc(2026, 11, 4, 7, 30), une_heure) == _utc(2026, 11, 5, 8, 0)
    assert c.prochaine_heure_de_relance(_utc(2026, 11, 4, 7, 30)) == _utc(2026, 11, 4, 8, 0)


def test_la_fenetre_d_envoi_est_celle_de_paris():
    """8h-20h à Paris : 03:00 UTC (4h) fermée, 08:00 UTC (9h) ouverte, 19:30 UTC
    (20h30) fermée ; en été (UTC+2), 06:30 UTC vaut 8h30 et ouvre."""
    assert not c.fenetre_envoi_ouverte(_utc(2026, 11, 4, 3, 0))
    assert c.fenetre_envoi_ouverte(_utc(2026, 11, 4, 8, 0))
    assert not c.fenetre_envoi_ouverte(_utc(2026, 11, 4, 19, 30))
    assert c.fenetre_envoi_ouverte(_utc(2026, 7, 4, 6, 30))


def test_les_modules_lisent_la_cadence():
    from app.services import relance_apres_rdv, relance_proposee, relances_pieces

    assert relances_pieces.PALIERS_RELANCE_JOURS is c.PALIERS_PIECES_JOURS
    assert relance_proposee.SEUIL_JOURS == relance_apres_rdv.SEUIL_JOURS == c.SEUIL_PROPOSITION_JOURS
