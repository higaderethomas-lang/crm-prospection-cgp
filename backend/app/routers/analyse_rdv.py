"""Analyse IA des rendez-vous : transcript collé, transcript PDF, audio.

Traitement SYNCHRONE (une file d'attente serait l'étape suivante si les
enregistrements longs se multiplient). L'IA prime et il n'y a pas de filet
déterministe : sans clé Mistral, les analyses répondent 409
`mistral_non_configure`, comme l'OCR des pièces.
"""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

import sqlalchemy as sa
from fastapi import APIRouter, File, UploadFile

from app.auth import ECRITURE_DU_DOSSIER, UtilisateurDep
from app.db import SessionDep
from app.erreurs import ErreurApi, introuvable
from app.models.activite import RendezVous
from app.models.analyse_rdv import AnalyseRdv, PropositionTranscript
from app.models.crm import BeneficiaireEffectif, Opportunite, Personne
from app.models.organisation import Cabinet, Utilisateur
from app.schemas.analyse_rdv import (
    CorpsActionProposition,
    CorpsAnalyseTranscript,
    ListePropositionsTranscript,
    ReponseActionProposition,
    ReponseAnalyse,
    ReponseAnalyseAudio,
)
from app.services import analyse_rdv as service
from app.services import bilan_foyer, mistral_ocr
from app.services.ia import fabrique
from app.services.analyse_rdv.application import (
    CHAMP_BENEFICIAIRE,
    Application,
    appendre_resume,
    champ_vide,
    champ_vise,
    cle_ecartee,
    ecrire_champ,
    retirer_si_intacte,
    valeur_typee,
)
from app.services.analyse_rdv.ancrage import sans_coordonnees_de_tiers
from app.services.analyse_rdv.extraction import sans_accents
from app.services.analyse_rdv.texte_pdf import extraire_texte_pdf
from app.services.date_naissance import date_naissance_retenue
from app.services.personnes import personne_du_perimetre, restreindre_au_perimetre

router = APIRouter(dependencies=ECRITURE_DU_DOSSIER)

# Garde de taille des dépôts (audio et transcript PDF) : jamais une lecture
# en mémoire sans borne. 25 Mo couvrent une heure de RDV compressé comme un gros export PDF.
TAILLE_MAX_FICHIER_OCTETS = 25 * 1024 * 1024
_BLOC_OCTETS = 1024 * 1024

# Types audio acceptés, tranchés sur les octets d'en-tête (magic bytes,
# souple : le content-type déclaré vient du client). Local à l'analyse :
# l'allowlist du portail (`securite_fichiers`) reste PDF/JPEG/PNG.
_SIGNATURES_AUDIO: list[tuple[bytes, int, str]] = [
    (b"ID3", 0, "audio/mpeg"),  # mp3 avec tag
    (b"RIFF", 0, "audio/wav"),
    (b"OggS", 0, "audio/ogg"),
    (b"\x1a\x45\xdf\xa3", 0, "audio/webm"),  # EBML : webm/mkv
    (b"ftyp", 4, "audio/mp4"),  # m4a/mp4
]


def _detecter_type_audio(entete: bytes) -> str | None:
    for prefixe, position, mime in _SIGNATURES_AUDIO:
        if entete[position : position + len(prefixe)] == prefixe:
            return mime
    # mp3 sans tag ID3 : trame MPEG nue (11 bits de synchro à 1).
    if len(entete) >= 2 and entete[0] == 0xFF and (entete[1] & 0xE0) == 0xE0:
        return "audio/mpeg"
    return None


def _rdv_du_perimetre(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    rendez_vous_id: uuid.UUID,
) -> RendezVous:
    """Le rendez-vous, s'il appartient bien à CETTE personne et que la
    personne est du périmètre : sinon 404, jamais 403."""
    requete = restreindre_au_perimetre(
        session,
        sa.select(RendezVous)
        .join(Opportunite, RendezVous.opportunite_id == Opportunite.id)
        .join(Personne, Opportunite.personne_id == Personne.id)
        .where(
            RendezVous.id == rendez_vous_id,
            Opportunite.personne_id == personne_id,
        ),
        utilisateur,
    )
    rdv = session.execute(requete).scalar_one_or_none()
    if rdv is None:
        raise introuvable("Rendez-vous introuvable.")
    return rdv


async def _lire_fichier_borne(
    fichier: UploadFile, quoi: str, message_vide: str
) -> bytes:
    """Lecture par blocs sous la garde des 25 Mo : 413 au-delà, 422 si vide."""
    contenu = bytearray()
    while bloc := await fichier.read(_BLOC_OCTETS):
        contenu.extend(bloc)
        if len(contenu) > TAILLE_MAX_FICHIER_OCTETS:
            raise ErreurApi(
                "fichier_trop_lourd",
                f"{quoi} est trop lourd (maximum "
                f"{TAILLE_MAX_FICHIER_OCTETS // (1024 * 1024)} Mo).",
                413,
            )
    if not contenu:
        raise ErreurApi(
            "champs_invalides", message_vide, 422, {"fichier": "requis"}
        )
    return bytes(contenu)


def _exiger_mistral() -> None:
    if not mistral_ocr.configure():
        raise ErreurApi(
            "mistral_non_configure",
            "L'analyse de rendez-vous n'est pas activée : enregistrez la clé "
            "Mistral dans Réglages.",
            409,
        )


def _extracteurs() -> service.Extracteurs:
    """Couture d'injection : les tests la remplacent par des stubs, jamais
    un appel réseau dans la suite."""
    return service.extracteurs_mistral()


def _extracteurs_societe() -> service.ExtracteursSociete:
    """Même couture, pour le pipeline PERSONNE MORALE."""
    return service.extracteurs_societe_mistral()


def _analyser_et_persister(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    rendez_vous_id: uuid.UUID,
    transcript: str,
) -> dict:
    """Extraction (réseau, transaction refermée avant) puis application au
    bilan, résumé appendu au compte rendu, propositions tracées."""
    # Referme la transaction AVANT les allers-retours réseau (plusieurs
    # dizaines de secondes avec les retries) : même pattern que l'OCR des
    # pièces, jamais une connexion du pool tenue pendant un appel externe.
    #
    # QUEL PIPELINE, décidé AVANT le réseau sur la nature de la personne.
    # Une fiche société ne stocke pas un
    # bilan de particulier : lui appliquer l'extraction des physiques y
    # écrivait un état civil, et le miroir d'identité renommait ensuite la
    # société avec le nom de qui parlait.
    morale = personne_du_perimetre(
        session, utilisateur, personne_id
    ).nature == "morale"
    session.commit()
    try:
        resultat = (
            service.extraire_tout_societe(transcript, _extracteurs_societe())
            if morale
            else service.extraire_tout(transcript, _extracteurs())
        )
    except mistral_ocr.ErreurMistral as exc:
        # Panne du fournisseur, pas un bug de l'API : rejouable tel quel.
        raise ErreurApi(
            "analyse_indisponible",
            "L'analyse est momentanément indisponible. Réessayez.",
            503,
        ) from exc

    # L'application se fait sur la fiche DU MOMENT, relue après le réseau
    # (jamais sur un instantané antérieur), par le chemin d'écriture unique
    # du bilan qui la verrouille et résout le
    # foyer. Ce qui est appliqué et ce qui entre en CONFLIT se juge donc
    # sur le bilan que le conseiller a sous les yeux : lu sur la ligne
    # propre d'un conjoint, tout champ paraissait vide, l'analyse écrivait
    # par-dessus le bilan du couple et l'API répondait « appliqué » au
    # sujet d'une valeur que l'écran contredisait.
    rdv = session.get(RendezVous, rendez_vous_id)
    if rdv is None:
        raise introuvable("Rendez-vous introuvable.")
    personne = personne_du_perimetre(session, utilisateur, personne_id)
    # Le téléphone ou l'e-mail du conseiller ou du cabinet n'est pas celui du
    # client, ni une coordonnée dont la phrase nomme un tiers.
    telephones, emails = _coordonnees_du_cabinet(session, utilisateur, personne)
    sans_coordonnees_de_tiers(resultat.champs, telephones, emails)
    # UNE VALEUR ÉCARTÉE NE REVIENT PAS : un audio redéposé ne réécrit pas
    # les valeurs que le conseiller avait écartées. Lues AVANT d'appliquer : la déduplication plus bas ne regarde
    # que les propositions pendantes, et l'écriture aurait déjà eu lieu.
    ecartees = {
        (champ_vise(champ), cle_ecartee(valeur))
        for champ, valeur in session.execute(
            sa.select(PropositionTranscript.champ, PropositionTranscript.valeur).where(
                PropositionTranscript.personne_id == personne_id,
                PropositionTranscript.statut == "ecartee",
            )
        ).all()
    }
    beneficiaires: list[dict] = []
    with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
        if morale:
            societe = service.appliquer_analyse_societe(
                ecriture.donnees, resultat, ecartees
            )
            beneficiaires = societe.beneficiaires
            # `patrimoine_ajoute` compte ici les LIGNES DE TABLEAU
            # complétées : une société n'ajoute pas d'items de patrimoine,
            # elle remplit un référentiel fixe.
            application = Application(
                donnees=ecriture.donnees,
                propositions=societe.propositions,
                patrimoine_ajoute=societe.lignes_completees,
                connaissance_client=societe.connaissance_client,
            )
        else:
            application = service.appliquer_analyse(
                ecriture.donnees, resultat, ecartees
            )
    rdv.commentaire = appendre_resume(rdv.commentaire, resultat.resume)

    # Idempotence du re-dépôt : une proposition a_confirmer ou conflit
    # identique (même champ, même valeur proposée) à une proposition encore
    # PENDANTE de la même personne ne se recrée pas (rejouer le même
    # transcript ne double pas la liste à trancher).
    pendantes = {
        (champ_vise(champ), valeur)
        for champ, valeur in session.execute(
            sa.select(PropositionTranscript.champ, PropositionTranscript.valeur)
            .where(
                PropositionTranscript.personne_id == personne_id,
                PropositionTranscript.statut.in_(("a_confirmer", "conflit")),
            )
        ).all()
    }
    propositions = [
        p
        for p in application.propositions
        if p.statut == "applique" or (p.champ, p.valeur) not in pendantes
    ]

    analyse = AnalyseRdv(
        rendez_vous_id=rendez_vous_id,
        personne_id=personne_id,
        transcript=transcript,
        resume=resultat.resume or None,
        cree_par=utilisateur.id,
    )
    session.add(analyse)
    session.flush()
    lignes = [
        PropositionTranscript(
            analyse_id=analyse.id,
            personne_id=personne_id,
            champ=p.champ,
            valeur=p.valeur,
            citation=p.citation,
            certitude=p.certitude,
            statut=p.statut,
            valeur_actuelle=p.valeur_actuelle,
        )
        for p in propositions
    ]
    # LES BÉNÉFICIAIRES EFFECTIFS : proposés, jamais appliqués. Un
    # bénéficiaire n'est pas une case du JSONB mais une PERSONNE du CRM,
    # reliée par table, avec sa conformité et sa pièce d'identité à
    # réclamer. La créer sans que personne l'ait voulu ferait entrer au CRM
    # un homonyme ou un prénom mal transcrit. `a_confirmer` parce que le
    # geste attendu est exactement celui-là : confirmer, et c'est la
    # confirmation qui crée (`_creer_beneficiaire_propose`).
    #
    # Même idempotence que les autres : un même bénéficiaire encore pendant
    # ne se represente pas au re-dépôt du transcript.
    for item in beneficiaires:
        if (CHAMP_BENEFICIAIRE, item["valeur"]) in pendantes:
            continue
        if (CHAMP_BENEFICIAIRE, cle_ecartee(item["valeur"])) in ecartees:
            # Un bénéficiaire écarté ne revient pas, même garde que les valeurs.
            continue
        lignes.append(
            PropositionTranscript(
                analyse_id=analyse.id,
                personne_id=personne_id,
                champ=CHAMP_BENEFICIAIRE,
                valeur=item["valeur"],
                valeur_json=item["charge"],
                certitude="suppose",
                statut="a_confirmer",
            )
        )
    session.add_all(lignes)
    session.flush()
    session.commit()

    return {
        "analyse_id": analyse.id,
        "resume": resultat.resume,
        "connaissance_client": application.connaissance_client,
        "champs_appliques": [
            {
                "champ": ligne.champ,
                "valeur": ligne.valeur,
                "certitude": ligne.certitude,
                "citation": ligne.citation,
            }
            for ligne in lignes
            if ligne.statut == "applique"
        ],
        "a_confirmer": [
            {
                "proposition_id": ligne.id,
                "champ": ligne.champ,
                "valeur": ligne.valeur,
                "certitude": ligne.certitude,
                "citation": ligne.citation,
            }
            for ligne in lignes
            if ligne.statut == "a_confirmer"
        ],
        "conflits": [
            {
                "proposition_id": ligne.id,
                "champ": ligne.champ,
                "valeur_actuelle": ligne.valeur_actuelle,
                "valeur_proposee": ligne.valeur,
                "certitude": ligne.certitude,
                "citation": ligne.citation,
            }
            for ligne in lignes
            if ligne.statut == "conflit"
        ],
        "patrimoine_ajoute": application.patrimoine_ajoute,
        "passages_perdus": resultat.passages_perdus,
    }


def _coordonnees_du_cabinet(
    session: SessionDep, utilisateur: UtilisateurDep, personne: Personne
) -> tuple[set[str], set[str]]:
    """(téléphones, e-mails) du cabinet de la personne, de son conseiller et de
    l'utilisateur qui analyse : aucun n'est une coordonnée du client."""
    telephones: set[str] = set()
    emails: set[str] = set()
    sources = [session.get(Cabinet, personne.cabinet_id), utilisateur]
    if personne.conseiller_id is not None:
        sources.append(session.get(Utilisateur, personne.conseiller_id))
    for source in sources:
        if source is None:
            continue
        if source.telephone:
            telephones.add(source.telephone)
        if source.email:
            emails.add(source.email)
    return telephones, emails


@router.post(
    "/personnes/{personne_id}/rendez-vous/{rendez_vous_id}/analyse-transcript",
    response_model=ReponseAnalyse,
)
def analyser_transcript(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    rendez_vous_id: uuid.UUID,
    corps: CorpsAnalyseTranscript,
) -> dict:
    """Un transcript collé alimente le bilan patrimonial et le compte rendu
    du rendez-vous. Synchrone."""
    _rdv_du_perimetre(session, utilisateur, personne_id, rendez_vous_id)
    _exiger_mistral()
    return _analyser_et_persister(
        session, utilisateur, personne_id, rendez_vous_id, corps.transcript
    )


@router.post(
    "/personnes/{personne_id}/rendez-vous/{rendez_vous_id}/analyse-transcript-pdf",
    response_model=ReponseAnalyseAudio,
)
async def analyser_transcript_pdf(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    rendez_vous_id: uuid.UUID,
    fichier: UploadFile = File(...),
) -> dict:
    """Les transcripts de visio arrivent souvent en PDF (Teams, Zoom,
    Tactiq). Extraction de la
    couche texte en LOCAL (pdfplumber, zéro réseau), puis même chaîne que
    le transcript collé. Même enveloppe de réponse que l'audio : le
    transcript extrait est rendu au front."""
    _rdv_du_perimetre(session, utilisateur, personne_id, rendez_vous_id)
    _exiger_mistral()

    contenu = await _lire_fichier_borne(fichier, "Le PDF", "Fichier PDF vide.")
    if not contenu.startswith(b"%PDF"):
        raise ErreurApi(
            "type_fichier_refuse",
            "Ce fichier n'est pas un PDF : déposez le transcript en PDF, "
            "texte (.txt, .md, .vtt), ou l'audio du rendez-vous.",
            415,
        )
    transcript = extraire_texte_pdf(contenu)
    if not transcript:
        raise ErreurApi(
            "pdf_sans_texte",
            "Ce PDF ne contient pas de texte lisible (document scanné ?) : "
            "déposez un export texte du transcript, ou l'audio du rendez-vous.",
            422,
        )
    reponse = _analyser_et_persister(
        session, utilisateur, personne_id, rendez_vous_id, transcript
    )
    return {**reponse, "transcript": transcript}


@router.post(
    "/personnes/{personne_id}/rendez-vous/{rendez_vous_id}/analyse-audio",
    response_model=ReponseAnalyseAudio,
)
async def analyser_audio(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
    rendez_vous_id: uuid.UUID,
    fichier: UploadFile = File(...),
) -> dict:
    """Un enregistrement de rendez-vous est transcrit par Voxtral (UE) puis
    suit la même chaîne que le transcript collé.

    L'audio n'est PAS conservé : le transcript et le résumé suffisent, et
    stocker l'enregistrement rouvrirait le dossier RGPD (durée,
    minimisation).
    """
    _rdv_du_perimetre(session, utilisateur, personne_id, rendez_vous_id)
    _exiger_mistral()

    contenu = await _lire_fichier_borne(fichier, "L'enregistrement", "Fichier audio vide.")
    mime = _detecter_type_audio(bytes(contenu[:16]))
    if mime is None:
        raise ErreurApi(
            "type_fichier_refuse",
            "Ce type de fichier n'est pas accepté : envoyez un enregistrement "
            "audio (MP3, M4A, WAV, OGG ou WebM).",
            415,
        )

    # Transaction refermée avant le réseau, comme pour l'extraction.
    session.commit()
    try:
        # Le conseiller attend : un seul appel, au budget d'un long enregistrement.
        with fabrique.appels_bornes(*fabrique.BUDGET_TRANSCRIPTION_AUDIO):
            transcript = mistral_ocr.ClientMistral().transcrire(
                bytes(contenu), mime, fichier.filename or "audio"
            )
    except mistral_ocr.ErreurMistral as exc:
        if exc.statut == 400:
            # Voxtral refuse l'audio : enregistrement vide, trop court, muet
            # ou corrompu. Une 422 claire plutôt qu'une 500 opaque.
            raise ErreurApi(
                "audio_illisible",
                "Transcription impossible : l'enregistrement est vide, trop "
                "court ou inaudible. Réenregistrez ou déposez un transcript.",
                422,
            ) from exc
        raise ErreurApi(
            "analyse_indisponible",
            "La transcription est momentanément indisponible. Réessayez.",
            503,
        ) from exc
    if not transcript:
        raise ErreurApi(
            "audio_illisible",
            "Transcription impossible : l'enregistrement est vide, trop "
            "court ou inaudible. Réenregistrez ou déposez un transcript.",
            422,
        )

    reponse = _analyser_et_persister(
        session, utilisateur, personne_id, rendez_vous_id, transcript
    )
    return {**reponse, "transcript": transcript}


@router.get(
    "/personnes/{personne_id}/propositions-transcript",
    response_model=ListePropositionsTranscript,
)
def lister_propositions_transcript(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    personne_id: uuid.UUID,
) -> dict:
    """Ce qui attend le CGP (a_confirmer et conflit
    seulement : les propositions traitées ne s'affichent plus)."""
    personne_du_perimetre(session, utilisateur, personne_id)
    lignes = session.execute(
        sa.select(PropositionTranscript, RendezVous.date_prevue)
        .join(AnalyseRdv, PropositionTranscript.analyse_id == AnalyseRdv.id)
        .join(RendezVous, AnalyseRdv.rendez_vous_id == RendezVous.id)
        .where(
            PropositionTranscript.personne_id == personne_id,
            PropositionTranscript.statut.in_(("a_confirmer", "conflit")),
        )
        .order_by(AnalyseRdv.cree_le.desc(), PropositionTranscript.id)
    ).all()
    return {
        "elements": [
            {
                "id": proposition.id,
                "champ": champ_vise(proposition.champ),
                "valeur": proposition.valeur,
                "valeur_actuelle": proposition.valeur_actuelle,
                "citation": proposition.citation,
                "certitude": proposition.certitude,
                "statut": proposition.statut,
                "date_rdv": date_prevue,
            }
            for proposition, date_prevue in lignes
        ]
    }


# Ce que chaque action exige comme statut de départ.
def _creer_beneficiaire_propose(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    societe: Personne,
    charge: dict,
) -> None:
    """Confirmer un bénéficiaire effectif entendu, c'est le CRÉER.

    Les bénéficiaires passent par des propositions à trancher, comme les
    pièces, jamais en écriture directe. L'analyse n'a donc rien écrit ; le geste du conseiller fait naître, dans
    UNE SEULE transaction, la personne physique et sa liaison - exactement
    ce que fait le bouton « ajouter un bénéficiaire » de la fiche, dont ce
    chemin reprend les règles au mot près (statut prospect, hors pipe,
    cabinet et conseiller de la société, `lieuNaissance` par le chemin
    d'écriture unique du bilan).

    IDEMPOTENT SUR LE NOM : un même bénéficiaire confirmé deux fois (deux
    rendez-vous qui le citent, un transcript redéposé) ne fait pas deux
    fiches. La comparaison est normalisée, comme partout ici.
    """
    nom = str(charge.get("nom") or "").strip()
    if not nom:
        return
    prenom = str(charge.get("prenom") or "").strip() or None
    deja = session.execute(
        sa.select(Personne.id)
        .join(BeneficiaireEffectif, BeneficiaireEffectif.personne_id == Personne.id)
        .where(BeneficiaireEffectif.societe_id == societe.id)
    ).scalars().all()
    for identifiant in deja:
        existante = session.get(Personne, identifiant)
        if existante is None:
            continue
        if sans_accents(existante.nom) == sans_accents(nom) and sans_accents(
            existante.prenom or ""
        ) == sans_accents(prenom or ""):
            return
    beneficiaire = Personne(
        cabinet_id=societe.cabinet_id,
        conseiller_id=societe.conseiller_id,
        statut="prospect",
        nature="physique",
        nom=nom,
        prenom=prenom,
        date_naissance=_date_entendue(charge.get("date_naissance")),
    )
    session.add(beneficiaire)
    session.flush()
    lieu = str(charge.get("lieu_naissance") or "").strip()
    if lieu:
        # Chemin d'écriture UNIQUE du bilan, comme la création
        # manuelle : `lieuNaissance` est une clé PERSONNELLE, elle doit
        # atterrir sur la ligne propre du bénéficiaire.
        with bilan_foyer.ecrire_bilan(
            session, utilisateur, beneficiaire
        ) as ecriture:
            ecriture.donnees["personne1"] = {"lieuNaissance": lieu}
    session.add(
        BeneficiaireEffectif(
            societe_id=societe.id,
            personne_id=beneficiaire.id,
            part_detenue=_part_entendue(charge.get("part_detenue")),
        )
    )


def _date_entendue(valeur) -> date | None:
    """Une date dite en rendez-vous (JJ/MM/AAAA) vers une vraie date, ou
    None : une date bancale ne bloque pas la création d'un bénéficiaire,
    elle se retape sur sa fiche.

    Une naissance à venir (« 12/04/3000 » entendu dans un compte rendu) ne
    descend pas sur `personne.date_naissance`, la colonne que le criblage des
    gels et sanctions compare aux registres et que le rapport LCB-FT
    imprime : elle est illisible comme une autre, au critère des deux autres
    chemins (`services/date_naissance`)."""
    return date_naissance_retenue(valeur)


def _part_entendue(valeur) -> Decimal | None:
    """Un pourcentage entendu vers la colonne `part_detenue`, ou None.

    Hors bornes, on préfère NE RIEN poser : un zéro affirmerait une absence
    de détention (commentaire de la colonne), et un 150 % passerait pour
    une saisie. Le conseiller corrigera sur la fiche.
    """
    texte = str(valeur or "").strip().replace("%", "").replace(",", ".").strip()
    if not texte:
        return None
    try:
        part = Decimal(texte)
    except (InvalidOperation, ValueError):
        return None
    return part if Decimal(0) < part <= Decimal(100) else None


_STATUT_REQUIS = {"adopter": ("conflit",), "confirmer": ("a_confirmer",),
                  "ecarter": ("a_confirmer", "conflit")}
_STATUT_APRES = {"adopter": "adoptee", "confirmer": "confirmee", "ecarter": "ecartee"}
_TRAITES = ("adoptee", "ecartee", "confirmee")


@router.post(
    "/propositions-transcript/{proposition_id}",
    response_model=ReponseActionProposition,
)
def traiter_proposition_transcript(
    session: SessionDep,
    utilisateur: UtilisateurDep,
    proposition_id: uuid.UUID,
    corps: CorpsActionProposition,
) -> dict:
    """Adopter (conflit : la valeur orale entre au bilan),
    confirmer (a_confirmer : la valeur déjà écrite est validée), écarter
    (conflit : rien ne bouge ; a_confirmer : la valeur que l'analyse avait
    écrite est retirée si le champ la porte encore telle quelle)."""
    # Verrouillée (FOR UPDATE) : deux actions concurrentes se sérialisent,
    # la seconde voit le statut déjà changé et répond 409 deja_traitee.
    proposition = session.execute(
        restreindre_au_perimetre(
            session,
            sa.select(PropositionTranscript)
            .join(Personne, PropositionTranscript.personne_id == Personne.id)
            .where(PropositionTranscript.id == proposition_id)
            .with_for_update(of=PropositionTranscript),
            utilisateur,
        )
    ).scalar_one_or_none()
    if proposition is None:
        raise introuvable("Proposition introuvable.")
    if proposition.statut in _TRAITES:
        raise ErreurApi(
            "deja_traitee", "Cette proposition a déjà été traitée.", 409
        )
    if proposition.statut not in _STATUT_REQUIS[corps.action]:
        raise ErreurApi(
            "action_invalide",
            f"L'action « {corps.action} » ne s'applique pas à une "
            f"proposition « {proposition.statut} ».",
            409,
        )
    # Le bilan visé est celui du FOYER, jamais la ligne de la
    # personne : la valeur adoptée doit apparaître là où le conseiller la
    # cherche, et celle qu'on écarte se retirer d'où elle a été écrite.
    personne = personne_du_perimetre(session, utilisateur, proposition.personne_id)
    if proposition.champ == CHAMP_BENEFICIAIRE:
        # UN BÉNÉFICIAIRE EFFECTIF N'EST PAS UNE CASE DU BILAN : rien
        # n'a été écrit, il n'y a donc rien à retirer si on l'écarte, et
        # confirmer ne valide pas une valeur - ça CRÉE la personne et sa
        # liaison. Passer par le chemin commun écrirait
        # `beneficiairesEffectifs` à la racine du JSONB de la société,
        # c'est-à-dire une clé que rien ne lit et que personne ne pourrait
        # plus corriger.
        if corps.action == "confirmer" and proposition.valeur_json:
            _creer_beneficiaire_propose(
                session, utilisateur, personne, proposition.valeur_json
            )
    elif corps.action == "adopter" or (
        # Une proposition `a_confirmer` ancienne sur `nbParts` avait été
        # écrite dans la valeur retenue, que l'écran réécrit ; confirmer
        # l'écrit enfin sur la clé saisie.
        corps.action == "confirmer"
        and champ_vise(proposition.champ) != proposition.champ
    ):
        with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
            vise = champ_vise(proposition.champ)
            # Confirmer une pastille ancienne n'écrase pas des parts saisies
            # depuis : case vide seulement.
            if corps.action == "adopter" or champ_vide(ecriture.donnees, vise):
                ecrire_champ(
                    ecriture.donnees, vise,
                    valeur_typee(proposition.champ, proposition.valeur),
                )
    elif corps.action == "ecarter" and proposition.statut == "a_confirmer":
        # L'analyse avait ÉCRIT cette valeur (a_confirmer = écrit, pastille
        # front) : écarter la retire si le champ la porte encore telle
        # quelle ; modifiée entre-temps, la correction du CGP prime. Rien
        # n'est réécrit quand le champ a bougé : le bloc rend le bilan
        # inchangé, et `ecrire_bilan` n'émet alors aucun UPDATE.
        with bilan_foyer.ecrire_bilan(session, utilisateur, personne) as ecriture:
            retirer_si_intacte(
                ecriture.donnees, proposition.champ, proposition.valeur
            )
    proposition.statut = _STATUT_APRES[corps.action]
    proposition.traite_le = datetime.now(timezone.utc)
    proposition.traite_par = utilisateur.id
    session.commit()
    return {"id": proposition.id, "statut": proposition.statut}
