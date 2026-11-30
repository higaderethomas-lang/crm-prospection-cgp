"""Analyse IA des rendez-vous.

Un transcript de RDV (collé, ou transcrit de l'audio par Voxtral) alimente
le bilan patrimonial (`fiche_patrimoniale.donnees`, forme FicheData du
front) : champs factuels, patrimoine en listes, questionnaire investisseur,
connaissance client, résumé du compte rendu.

DEUX PIPELINES, choisis sur `personne.nature`. Une fiche société ne stocke pas un bilan de
particulier : elle a un objet social, un régime fiscal, une trésorerie et des dettes, là où
une physique a un état civil, un foyer et des placements. Verser l'un dans l'autre écrirait
un état civil dans une société, et son miroir d'identité la renommerait. Les règles, elles,
sont les mêmes des deux côtés.

Doctrine : seule la parole du CLIENT compte ; l'IA écrit les champs
vides et trace tout (`proposition_transcript`) ; un champ occupé d'une
autre valeur devient un conflit que le CGP tranche, jamais un écrasement ;
les montants ne sont jamais convertis par le modèle, l'annualisation est
faite en code.

Un BÉNÉFICIAIRE EFFECTIF fait exception à « l'IA écrit les champs vides » :
ce n'est pas une case du JSONB mais une personne du CRM, reliée par table.
L'analyse le PROPOSE, la confirmation le crée.
"""

from app.services.analyse_rdv.application import (
    appliquer_analyse,
    appliquer_analyse_societe,
)
from app.services.analyse_rdv.extraction import (
    Extracteurs,
    ExtracteursSociete,
    extracteurs_mistral,
    extracteurs_societe_mistral,
    extraire_tout,
    extraire_tout_societe,
)

__all__ = [
    "Extracteurs",
    "ExtracteursSociete",
    "appliquer_analyse",
    "appliquer_analyse_societe",
    "extracteurs_mistral",
    "extracteurs_societe_mistral",
    "extraire_tout",
    "extraire_tout_societe",
]
