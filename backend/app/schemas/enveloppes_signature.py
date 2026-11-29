"""Les corps de l'enveloppe de signature."""

import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class SignataireEnveloppe(BaseModel):
    """Un CLIENT signataire : toujours une personne du CRM (le client, un
    membre de son foyer, le signataire désigné d'une société). Le
    conseiller n'est jamais dans cette liste : résolu côté serveur, il
    signe chaque document en premier."""

    personne_id: uuid.UUID
    nom: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=320)
    ] | None = None


class DocumentEnveloppe(BaseModel):
    """Un document et QUI le signe parmi les clients de l'enveloppe
    (`personne_id`). Absent : tous."""

    document_id: uuid.UUID
    signataires: list[uuid.UUID] | None = None


class CorpsEnveloppe(BaseModel):
    nom: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    expire_le: date | None = None
    signataires: list[SignataireEnveloppe] = Field(min_length=1)
    documents: list[DocumentEnveloppe] = Field(min_length=1)


class ConfirmerEnveloppeCorps(BaseModel):
    date_signature: date
