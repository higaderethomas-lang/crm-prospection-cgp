"""Import de tous les modèles : sans lui, `Base.metadata` est incomplet pour
l'autogénération Alembic. Les noms importés ne sont pas lus : l'import
enregistre la table sur `Base`."""

from app.models.activite import (
    RendezVous,
    Interaction,
    AppelLead,
    EstimationBusiness,
    Potentiel,
)
from app.models.analyse_rdv import (
    AnalyseRdv,
    PropositionTranscript,
)
from app.models.compte_signature import (
    CompteSignature,
    EvenementWebhookSignature,
)
from app.models.conformite_cabinet import (
    Assureur,
    PieceCabinet,
)
from app.models.conformite_etapes import (
    ConformiteEtape,
    DerogationConformite,
)
from app.models.criblage import (
    GelAvoirsRegistre,
    GelAvoirsNom,
    GelAvoirsImport,
    CriblageCorrespondance,
)
from app.models.crm import (
    ImportLot,
    Foyer,
    Personne,
    Opportunite,
    FichePatrimoniale,
    QuestionnaireEnvoi,
    BeneficiaireEffectif,
    OppositionTelephone,
)
from app.models.depot import (
    LienDepot,
    PropositionExtraction,
    SoumissionDepot,
)
from app.models.emails import (
    EmailProgramme,
    TemplateMail,
    ImageSignature,
    CompteGoogle,
)
from app.models.notification import (
    Notification,
)
from app.models.organisation import (
    Utilisateur,
    Reseau,
    Cabinet,
    UtilisateurCabinet,
    RolePersonnalise,
)
from app.models.plateforme import (
    AppelIA,
    ParametrePlateforme,
)
from app.models.reglementaire import (
    DossierReglementaire,
    DocumentGenere,
    SignataireDocument,
    EnveloppeSignature,
    EnveloppeDocument,
    PieceDossier,
)
from app.models.verdicts import (
    VerdictPiece,
)

__all__ = [
    "Potentiel",
    "PieceCabinet",
    "EstimationBusiness",
    "Assureur",
    "AnalyseRdv",
    "AppelIA",
    "AppelLead",
    "BeneficiaireEffectif",
    "Cabinet",
    "CompteGoogle",
    "CompteSignature",
    "ConformiteEtape",
    "CriblageCorrespondance",
    "DerogationConformite",
    "DocumentGenere",
    "DossierReglementaire",
    "EmailProgramme",
    "EnveloppeDocument",
    "EnveloppeSignature",
    "EvenementWebhookSignature",
    "FichePatrimoniale",
    "Foyer",
    "GelAvoirsImport",
    "GelAvoirsNom",
    "GelAvoirsRegistre",
    "ImageSignature",
    "ImportLot",
    "Interaction",
    "LienDepot",
    "Notification",
    "Opportunite",
    "OppositionTelephone",
    "ParametrePlateforme",
    "Personne",
    "PieceDossier",
    "PropositionExtraction",
    "PropositionTranscript",
    "QuestionnaireEnvoi",
    "RendezVous",
    "Reseau",
    "RolePersonnalise",
    "SignataireDocument",
    "SoumissionDepot",
    "TemplateMail",
    "Utilisateur",
    "UtilisateurCabinet",
    "VerdictPiece",
]
