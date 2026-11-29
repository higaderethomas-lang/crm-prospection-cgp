"""Les relances de démarches à J+15 sont RETIRÉES : l'étiquette
« Démarches » quitte la fiche, plus aucune relance ne se crée. Les démarches
déjà saisies restent dans le bilan (clé `demarches`), non affichées ; les
relances déjà posées restent en base, hors de la cloche (leur lien menait à
la section retirée).

Gardes d'absence : un retour du service ou de son déclenchement à la lecture
de la cloche fait tomber ces tests."""
import importlib

import pytest


TYPE_RETIRE = "relance_demarche"


def _demarche_echue() -> dict:
    return {
        "id": "dem-1", "type": "rachat", "actif": "Assurance vie Assureur Exemple",
        "etablissement": "Assureur Exemple", "montant": "20000",
        "dateLancement": "2020-01-01", "statut": "attente_fonds",
    }


def test_le_service_de_relance_n_existe_plus() -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.services.relance_demarches")

