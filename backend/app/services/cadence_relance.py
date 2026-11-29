"""La cadence des relances, écrite une fois.

Six modules relancent (pièces du portail, questionnaires avant échéance, relance proposée
d'un lien, relance après rendez-vous, rendez-vous de signature, enveloppes) ; chacun avait
écrit ses paliers, son heure et son seuil, le seuil de trois jours deux fois : deux
campagnes du même cabinet finissent par compter les jours différemment au premier
ajustement. Ici, les valeurs et le calcul du palier ;
les modules gardent leurs noms historiques, qui pointent ici.

Ce module ne sait QUE compter des jours : il ne lit aucune base et ne décide pas si le
client a répondu.

Raccourci : le KYC échu se relance tous les 25 jours sans fin de série. Évolution
possible : fin de série et silence sur un événement de plus de 30 jours (question
produit ouverte).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from app.services.horloge import FUSEAU_PARIS

#: L'heure d'envoi d'une relance programmée, Europe/Paris.
HEURE_RELANCE = time(9, 0)
#: Les pièces attendues du portail : une relance, sept jours après la naissance du lien.
PALIERS_PIECES_JOURS: tuple[int, ...] = (7,)
#: Un dépôt du client repousse la relance des pièces d'autant.
REPIT_APRES_DEPOT_JOURS = 7
#: Une relance PROPOSÉE au conseiller (lien de dépôt muet, rendez-vous tenu sans suite) :
#: trois jours pleins, en jours métier Europe/Paris.
SEUIL_PROPOSITION_JOURS = 3


def palier_du(jours_restants: int | None, paliers: tuple[int, ...]) -> int | None:
    """Le palier le PLUS URGENT franchi avant l'échéance, ou None. Un dossier découvert à
    J-12 reçoit le palier de 15 jours, pas celui de 30 puis de 15 ; l'échéance passée
    (`jours_restants` nul ou négatif), rien. Les paliers déjà envoyés sont filtrés par
    l'appelant, qui seul connaît l'historique."""
    if jours_restants is None or jours_restants <= 0:
        return None
    franchis = [p for p in paliers if jours_restants <= p]
    return min(franchis) if franchis else None


def a_l_heure_de_relance(jour: date, decalage_jours: int = 0) -> datetime:
    """Le moment d'une relance : `jour` plus `decalage_jours`, à `HEURE_RELANCE` à Paris."""
    return datetime.combine(jour + timedelta(days=decalage_jours), HEURE_RELANCE, tzinfo=FUSEAU_PARIS)


def prochaine_heure_de_relance(maintenant: datetime, delai: timedelta = timedelta(0)) -> datetime:
    """Le prochain `HEURE_RELANCE` à Paris situé à au moins `delai` de `maintenant` :
    aujourd'hui s'il reste assez de temps, demain sinon."""
    au_plus_tot = maintenant + delai
    jour = au_plus_tot.astimezone(FUSEAU_PARIS).date()
    moment = a_l_heure_de_relance(jour)
    return moment if moment >= au_plus_tot else a_l_heure_de_relance(jour, 1)


#: La fenêtre où un mail AUTOMATIQUE peut partir, heure de Paris. Le cron des
#: échéances tourne à 4h UTC : sans elle, un client recevait son alerte à 5h10. Les gestes
#: humains et les mails de rendez-vous n'y sont pas soumis (`app/envoyer_emails.py`).
HEURE_OUVERTURE_ENVOI = time(8, 0)
HEURE_FERMETURE_ENVOI = time(20, 0)


def fenetre_envoi_ouverte(maintenant: datetime) -> bool:
    """Un mail automatique peut-il partir à cet instant ? Entre 8h et 20h à Paris."""
    heure = maintenant.astimezone(FUSEAU_PARIS).time()
    return HEURE_OUVERTURE_ENVOI <= heure < HEURE_FERMETURE_ENVOI


def seuil_atteint(depuis: date, jour: date, seuil: int = SEUIL_PROPOSITION_JOURS) -> bool:
    """Deux jours MÉTIER comparés, jamais deux instants : lundi, jeudi est à trois jours."""
    return (jour - depuis).days >= seuil
