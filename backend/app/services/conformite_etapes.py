"""Conformité du parcours de prospection : le référentiel des documents exigés par
étape.

Le référentiel vit ici, en code, pas en base : c'est une règle du parcours,
pas une saisie. Seule l'entrée en relation (`r0`) porte une checklist :
`r_moins_1` n'a rien à faire signer, et le bilan de la découverte (`r1`) se
signe par l'enveloppe de conformité client, il ne se coche pas.

Plus aucun code n'écrit de `DerogationConformite` : les dérogations déjà en
base restent lues telles quelles (fiche, journal)."""

# Documents à faire signer après le rendez-vous de chaque étape. L'ordre des
# tuples est l'ordre d'affichage.
#
# Le libellé est la CLÉ de stockage (`conformite_etape.document`) :
# « Entrée en Relation (EER) » ne se renomme pas, `LIBELLES_RAPPEL` le dit
# « DER » à l'écran et dans les mails.
DOCUMENTS_PAR_ETAPE: dict[str, tuple[str, ...]] = {
    "r0": ("Entrée en Relation (EER)", "RLAB1"),
}

# --- La ligne de rappel du mail de rendez-vous -----------------------------
#
# Affichée au conseiller sous « Préparer le mail » (une par étape de RDV). Le
# libellé d'AFFICHAGE diverge de la clé de stockage à dessein.
LIBELLES_RAPPEL: dict[str, str] = {
    "Entrée en Relation (EER)": "DER",
    "RLAB1": "RLAB1",
}


def libelle_rappel(cle: str) -> str:
    return LIBELLES_RAPPEL[cle]


# Les lignes LITTÉRALES, pas une composition : la ponctuation du rappel est du
# texte d'écran, pas une règle. RLAB1 n'y est pas : la case se déduit du
# contrôle LCB-FT (`CASES_DERIVEES`), que le conseiller fige et signe seul.
LIGNES_RAPPEL_MAIL: dict[str, str] = {
    "r0": "À faire signer suite au RDV : DER",
}


def lignes_rappel_mail() -> dict[str, str]:
    """Les lignes du rappel de mail de RDV, par étape."""
    return dict(LIGNES_RAPPEL_MAIL)


def ligne_rappel_mail(etape: str) -> str:
    return LIGNES_RAPPEL_MAIL[etape]


# --- La case DÉRIVÉE du contrôle LCB-FT ------------------------------------
#
# `RLAB1` serait, cochée par le conseiller lui-même, une case que rien ne vérifie.
# Le contrôle LCB-FT existant pour de bon (réponses figées, score figé, engagement
# horodaté), la case s'en DÉDUIT et ne s'écrit plus : le POST la refuse
# (`case_derivee`).
CASES_DERIVEES: dict[str, str] = {
    # case de la checklist -> modèle de contrôle qui la satisfait
    "RLAB1": "lcbft_client",
}
