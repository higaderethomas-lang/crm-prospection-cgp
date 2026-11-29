"""Service du dossier réglementaire : rendu des gabarits (Jinja2 sandboxé),
cycle de vie des documents générés."""

import queue
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from jinja2 import ChainableUndefined, TemplateError
from playwright.sync_api import sync_playwright
from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as SessionSql

from app.erreurs import ErreurApi
from app.models.crm import Personne
from app.models.organisation import Cabinet, Utilisateur
from app.models.reglementaire import (
    DocumentGenere,
    DossierReglementaire,
)
from app.services import navigateur as navigateur_du_produit
from app.services import (
    bilan_foyer,
    bilan_revenus,
    fiche_cabinet,
    montants,
    societes_fiche,
    stockage_documents,
)
from app.services.noms import nom_famille, prenom_affiche
from app.services.rapports import formats
from app.services.signataire import signataire_de
from app.services.horloge import aujourdhui_paris
from app.services.personnes import personne_visible

_ENVIRONNEMENT = SandboxedEnvironment(autoescape=True, undefined=ChainableUndefined)


def rendre_gabarit(contenu: str, variables: dict[str, Any]) -> str:
    """Rendu Jinja2 en environnement sandboxé (jamais de code Python
    arbitraire exécutable - le contenu d'un template vient d'un admin, pas
    d'un développeur). Autoescape HTML actif. Une variable absente rend
    une chaîne vide plutôt que de lever : "on génère toujours, on signale
    ce qui manque". `ChainableUndefined` (plutôt que l'Undefined
    par défaut) : un dossier réglementaire ou un cabinet incomplet expose
    des variables imbriquées (`dossier.mission.nature`) où un niveau
    intermédiaire peut manquer - l'Undefined par défaut lève dès qu'on
    chaîne un attribut sur un Undefined, ChainableUndefined laisse la
    chaîne se propager jusqu'au bout et rendre une chaîne vide."""
    gabarit = _ENVIRONNEMENT.from_string(contenu)
    return gabarit.render(**variables)


def _rendre_gabarit_ou_422(contenu: str, variables: dict[str, Any]) -> str:
    """Un gabarit cassé est une erreur de saisie d'admin, pas un bug de l'API.
    `TemplateSyntaxError` (une accolade en trop) et
    `UndefinedError` résiduel remontaient jusqu'au filet de `app/erreurs.py`
    et sortaient en 500 opaque sur `POST /documents-reglementaires` : un seul
    admin cassait la génération pour tous les CGP sans message exploitable.
    `TemplateError` est la base commune des deux.

    `SecurityError` (évasion de sandbox) n'est volontairement pas rattrapée :
    ce n'est pas une faute de frappe, elle doit rester bruyante."""
    try:
        return rendre_gabarit(contenu, variables)
    except TemplateError as exc:
        raise ErreurApi(
            "gabarit_invalide",
            f"Gabarit du document invalide : {exc}.",
            422,
            {"contenu": str(exc), "ligne": getattr(exc, "lineno", None)},
        ) from exc


# Le rendu est la couche de présentation d'un document remis au client : les
# valeurs y arrivent déjà formatées à la française (dates JJ/MM/AAAA,
# montants « 250 000,00 € », libellés humains pour les enums), le gabarit
# n'a rien à calculer. Les valeurs machine restent l'affaire de l'API.

def _texte(valeur: Any) -> str:
    """Jamais la chaîne littérale « None » dans un document remis."""
    return "" if valeur is None else str(valeur)


def _montant_fr(valeur: Decimal | None) -> str:
    return "" if valeur is None else formats.euros(valeur, centimes=True)


def nom_usage_cabinet(cabinet: Cabinet | None) -> str:
    """Le nom sous lequel ce cabinet se présente : son nom commercial s'il en
    a un, sa raison sociale sinon.

    Le blanc vaut l'absence : l'API normalise déjà le vide en nul
    (`TexteOptionnel`, schémas administration), un seed ou un correctif SQL
    non. Un document remis au client qui imprimerait un nom de cabinet vide
    est la seule sortie inacceptable, le repli se décide donc ici.
    """
    if cabinet is None:
        return ""
    return (cabinet.nom_commercial or "").strip() or (cabinet.nom or "")


_montant = montants.depuis_saisie


def _pourcentage(valeur: str) -> str:
    propre = (valeur or "").strip()
    if not propre:
        return ""
    return propre if propre.endswith("%") else f"{propre} %"


def _total_des_parts(liens: list[dict[str, str]]) -> str:
    """La somme des parts de plusieurs liens, en texte comme une saisie :
    « 100 » pour 95 + 5, « 33,5 » quand il faut une décimale, vide si
    aucune part n'est saisie (« pas dit » n'est pas zéro)."""
    saisies = [societes_fiche.part_saisie(lien["parts"]) for lien in liens if lien["parts"].strip()]
    if not saisies:
        return ""
    total = sum(saisies)
    return str(int(total)) if total == int(total) else f"{formats.demi_superieur(total, 2):.2f}".rstrip("0").replace(".", ",")


def detenteurs_du_foyer(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne | None
) -> societes_fiche.Detenteurs:
    """Les racines « en direct » d'une fiche : la personne, puis les autres
    membres visibles de son foyer (porteur en tête, même ordre que
    `donnees_bilan._membres`)."""
    if personne is None:
        return societes_fiche.SANS_DETENTEUR
    autres = (
        [
            membre
            for membre in bilan_foyer.membres_visibles(session, utilisateur, personne.foyer_id)
            if membre.id != personne.id
        ]
        if personne.foyer_id
        else []
    )
    return societes_fiche.Detenteurs.des_membres(
        [(str(p.id), p.prenom or "", p.nom or "") for p in [personne, *autres]]
    )


def part_directe_auditee(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    societe: Personne,
    personne: Personne,
) -> Decimal | None:
    """La part que l'audit du dirigeant donne à `personne` EN DIRECT dans
    `societe`, ou None.

    Le dirigeant naît bénéficiaire effectif sans part (`creer_societe`) :
    sans cette lecture, une société « Détention : 100 % » en direct
    afficherait « 0 % du capital couvert ». Ce que l'audit sait se LIT ici,
    jamais recopié sur la liaison : une part saisie sur la liaison prime, et
    l'audit corrigé reste la seule source. None quand la ligne de détention ne
    désigne pas EXACTEMENT cette personne (holding, société commune au foyer,
    conjoint hors périmètre : on ne devine jamais), et quand le dirigeant est
    hors du périmètre de l'utilisateur."""
    if not societe.dirigeant_id or not societe.societe_origine_id:
        return None
    if utilisateur is not None and not personne_visible(
        session, utilisateur, societe.dirigeant_id
    ):
        return None
    dirigeant = session.get(Personne, societe.dirigeant_id)
    if dirigeant is None:
        return None
    lignes = bilan_foyer.lire_bilan(session, utilisateur, dirigeant).get("societes")
    ligne = next(
        (
            s for s in (lignes if isinstance(lignes, list) else [])
            if isinstance(s, dict) and s.get("id") == societe.societe_origine_id
        ),
        None,
    )
    if ligne is None:
        return None
    # L'ATTRIBUTION DÉSIGNE CE MEMBRE, ou personne d'autre ne peut détenir.
    # `racine_de` rend le seul membre VISIBLE quel que soit l'attribution :
    # conjoint hors périmètre, la société « Commun » serait imputée au
    # dirigeant. Sans foyer, « Commun » et « personne1 »
    # sont le dirigeant seul.
    attribution = str(ligne.get("attribution") or "")
    designe = attribution == f"{societes_fiche.PREFIXE_MEMBRE}{personne.id}" or (
        dirigeant.foyer_id is None
        and personne.id == dirigeant.id
        and attribution in ("", "Commun", "personne1")
    )
    if not designe:
        return None
    parts = [
        Decimal(str(societes_fiche.part_saisie(lien["parts"])))
        for lien in societes_fiche.detentions(ligne)
        if not lien["detenuPar"] and lien["parts"].strip()
    ]
    total = sum(parts, Decimal(0)) if parts else None
    return total if total is not None and 0 <= total <= 100 else None


def synthese_societes(
    fiche: dict[str, Any],
    personne: Personne | None,
    detenteurs: societes_fiche.Detenteurs | None = None,
) -> dict[str, Any]:
    """Les deux tableaux de l'onglet Patrimoine professionnel, en données :
    détention (société, forme, part, détenue par, valorisation) et mandat
    (mandat, statut, rémunération, dividendes), plus les totaux. Holdings
    d'abord, comme à l'écran (`lib/groupe-societes`).

    `detenteurs` : les membres du foyer, pour nommer QUI détient « en
    direct » (la société du conjoint ne doit pas se dire « En direct » au nom
    du porteur quelle que soit son `attribution`). Sans eux, la personne
    seule."""
    societes = [s for s in (fiche.get("societes") or []) if isinstance(s, dict)]
    par_id = {s.get("id"): s for s in societes if s.get("id")}
    if detenteurs is None:
        detenteurs = (
            societes_fiche.Detenteurs.des_membres(
                [(str(personne.id), personne.prenom or "", personne.nom or "")]
            )
            if personne is not None
            else societes_fiche.SANS_DETENTEUR
        )

    def nommer(lien: dict[str, str], racine: societes_fiche.Detenteur) -> str:
        detenteur = par_id.get(lien["detenuPar"]) if lien["detenuPar"] else None
        if detenteur:
            return (detenteur.get("nom") or "").strip()
        return f"En direct{f' ({racine.libelle})' if racine.libelle else ''}"

    lignes = []
    for s in sorted(societes, key=lambda s: 0 if s.get("nature") == "holding" else 1):
        # TOUS les liens de détention : un seul se
        # nomme tel quel, plusieurs se nomment chacun avec sa part, et la
        # part détenue est leur TOTAL (« 95 % holding + 5 % direct »).
        liens = societes_fiche.detentions(s)
        racine = detenteurs.racine_de(s)
        if len(liens) == 1:
            detenue_par = nommer(liens[0], racine)
            part_detenue = liens[0]["parts"].strip()
        else:
            detenue_par = " · ".join(
                f"{nommer(lien, racine)} {_pourcentage(lien['parts'])}".strip() for lien in liens
            )
            part_detenue = _total_des_parts(liens)
        lignes.append(
            {
                "nom": (s.get("nom") or "").strip(),
                "forme": (s.get("forme") or "").strip(),
                "activite": (s.get("activite") or "").strip(),
                "nature": (s.get("nature") or "").strip(),
                "part_detenue": part_detenue,
                # La part EN DIRECT, celle que la quote-part lit ;
                # vide sans lien direct.
                "part_directe": (
                    _total_des_parts([lien for lien in liens if not lien["detenuPar"]])
                    if any(not lien["detenuPar"] for lien in liens) else None
                ),
                # La même part en NOMBRE, sans l'arrondi à deux décimales du
                # texte : la quote-part de la ligne imprimée la lit, pour
                # valoir ce que le total du tableau compte (sinon 33,333 %
                # s'imprimait 999 900 EUR sur la ligne et 999 990 EUR dans le
                # total).
                "part_directe_nombre": societes_fiche.part_directe(s),
                "detenue_par": detenue_par,
                "societeFicheId": s.get("societeFicheId"),
                "valorisation": _montant(s.get("valorisation")),
                "mandat": (s.get("mandatExerce") or "").strip(),
                "statut_social": (s.get("statutSocialDirigeant") or "").strip(),
                # Sous « Aucun », un montant resté dans la case ne compte
                # pas : même règle que les revenus du bilan.
                "remuneration": _montant(s.get("remunerationDirigeant"))
                if not bilan_revenus.sans_revenu_de_dirigeant(s.get("statutSocialDirigeant"))
                else 0.0,
                "dividendes": _montant(s.get("dividendesPercus")),
            }
        )
    return {
        "nombre": len(lignes),
        "lignes": lignes,
        "valorisation_totale": sum(l["valorisation"] for l in lignes),
        "remuneration_totale": sum(l["remuneration"] for l in lignes),
        "dividendes_totaux": sum(l["dividendes"] for l in lignes),
    }


def variables_de_rendu(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne_id: uuid.UUID,
    personne: Personne | None,
) -> dict[str, Any]:
    """Tout ce que le dossier client sait déjà, prêt pour le gabarit :
    coordonnées de la personne, cabinet, conseiller courant, dossier
    réglementaire, fiche patrimoniale et date du jour. Une source absente
    rend des chaînes vides, jamais une erreur (« on génère toujours, on
    signale ce qui manque »)."""
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne else None
    dossier = session.get(DossierReglementaire, personne_id)
    # Le bilan RÉSOLU du foyer et pas la ligne propre : sur un
    # membre non référent, tout gabarit qui lit `fiche.*` imprimerait un
    # bilan vide dans un document opposable en cas de contrôle.
    fiche = (
        bilan_foyer.lire_bilan(session, utilisateur, personne)
        if personne is not None
        else {}
    )
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne and personne.conseiller_id
        else None
    )
    # Le nom de famille EN CAPITALES dans les documents. Tous les ecrans du
    # produit le font deja a l'affichage (`frontend/src/lib/noms.ts` : le
    # stockage reste verbatim) ; les gabarits, eux, imprimaient la colonne
    # telle quelle. Un document sortait donc « Lefevre » quand l'ecran d'a
    # cote disait « LEFEVRE ». Meme regle partout, et la regle vit a
    # l'affichage : le stockage garde sa casse d'ecriture, qui est la seule
    # dont on puisse revenir.
    def _capitales(valeur: str | None) -> str:
        return (valeur or "").upper()

    # « Prénom NOM », particule de tête en minuscules,
    # pour une personne physique ; la raison sociale d'une morale reste en
    # capitales seules.
    def _nom_de(cible: Any) -> str:
        if cible is None:
            return ""
        return _capitales(cible.nom) if cible.nature == "morale" else nom_famille(cible.nom)

    _signataire = (
        signataire_de(session, personne, fiche)
        if personne is not None
        else {"personne_id": "", "nom": "", "prenom": "", "email": "", "qualite": ""}
    )
    variables: dict[str, Any] = {
        "personne_id": str(personne_id),
        # `nom` et `prenom` au premier niveau : vocabulaire des premiers
        # gabarits, conservé.
        "nom": _nom_de(personne),
        "prenom": prenom_affiche(personne.prenom) if personne else "",
        "personne": {
            "civilite": _texte(personne.civilite) if personne else "",
            "nom": _nom_de(personne),
            "prenom": prenom_affiche(personne.prenom) if personne else "",
            "email": _texte(personne.email) if personne else "",
            "telephone": _texte(personne.telephone) if personne else "",
            "ville": _texte(personne.ville) if personne else "",
            "code_postal": _texte(personne.code_postal) if personne else "",
            "profession": _texte(personne.profession) if personne else "",
        },
        # Le groupe de sociétés du dirigeant, prêt à imprimer : le bilan remis
        # au client porte le groupe. `fiche.societes` reste la matière brute ;
        # ceci est la synthèse que l'écran montre, calculée une fois ici.
        "synthese_societes": synthese_societes(
            fiche, personne, detenteurs_du_foyer(session, utilisateur, personne)
        ),
        # Qui signe : la personne elle-même, ou pour une
        # société le signataire désigné, sinon son dirigeant. Même source que
        # l'envoi en signature (`signataire_de`) : le document et la demande
        # nomment la même personne.
        "signataire": {
            **_signataire,
            # Repli de `signataire_de` : la société elle-même, raison sociale.
            "nom": (
                _capitales(_signataire["nom"])
                if personne is not None and personne.nature == "morale"
                and _signataire["personne_id"] == str(personne.id)
                else nom_famille(_signataire["nom"])
            ),
            "prenom": prenom_affiche(_signataire["prenom"]),
        },
        "cabinet": {
            # Les clés sont le vocabulaire des gabarits,
            # les colonnes lues sont les canoniques du modèle cabinet
            # (code_orias, rcp_*).
            #
            # `nom` = le nom d'USAGE, `raison_sociale` = la dénomination
            # légale. Le nom d'usage
            # reste porté par la clé `nom` plutôt que par une troisième clé :
            # c'est celle que nomment les gabarits déjà publiés, et un gabarit
            # en base ne doit ni rendre du vide ni continuer d'imprimer la
            # raison sociale une fois le nom commercial saisi. Les deux
            # valeurs restent atteignables, ce qu'un simple écrasement de
            # `nom` aurait interdit.
            "nom": nom_usage_cabinet(cabinet),
            "raison_sociale": (cabinet.nom or "") if cabinet else "",
            # Groupés à l'impression, comme le pied des documents
            # (`rapports.mentions.depuis_cabinet`).
            "numero_orias": formats.orias(cabinet.code_orias or "") if cabinet else "",
            "rcs": (cabinet.rcs or "") if cabinet else "",
            "assureur_rc_pro": (cabinet.rcp_assureur or "") if cabinet else "",
            "police_rc_pro": (cabinet.rcp_numero_police or "") if cabinet else "",
            "adresse": (cabinet.adresse or "") if cabinet else "",
            "mediateur_nom": (cabinet.mediateur_nom or "") if cabinet else "",
            # La fiche DER (migration 0138) : ce que le document
            # d'entrée en relation imprime en plus. Le médiateur se décrit
            # par une adresse, un email et un site ; `mediateur_contact`
            # n'existe plus.
            **{
                cle: (getattr(cabinet, cle) or "") if cabinet else ""
                for cle in (
                    "forme_juridique", "code_naf", "site_internet",
                    "telephone", "email", "numero_cncef", "categorie_courtier",
                    "liens_financiers", "garantie_financiere_assureur",
                    "garantie_financiere_numero",
                    "remuneration_precision", "reclamation_adresse",
                    "reclamation_email", "reclamation_responsable",
                    "reclamation_procedure_url", "mediateur_adresse",
                    "mediateur_email", "mediateur_site", "rgpd_responsable",
                    "rgpd_dpo",
                )
            },
            "siren": formats.siren(cabinet.siren or "") if cabinet else "",
            "capital_social": (
                _montant_fr(cabinet.capital_social)
                if cabinet and cabinet.capital_social is not None
                else ""
            ),
            "niveau_conseil": (
                str(cabinet.niveau_conseil)
                if cabinet and cabinet.niveau_conseil is not None
                else ""
            ),
            "encaisse_des_fonds": bool(cabinet.encaisse_des_fonds) if cabinet else False,
            # Un gabarit publié lit `{{cabinet.mode_remuneration}}`, une
            # valeur de l'enum : la clé reste, servie par le PREMIER des
            # modes retenus (migration 0146, la liste fait foi). Les gabarits
            # qui veulent les dire tous passeront par le DER, qui est composé.
            "mode_remuneration": fiche_cabinet.modes_remuneration(cabinet)[0],
        },
        "conseiller": {
            "nom": _capitales(conseiller.nom) if conseiller else "",
            "prenom": conseiller.prenom if conseiller else "",
            "email": conseiller.email if conseiller else "",
        },
        # **`dossier` est servi, et il n'est REMPLISSABLE NULLE PART** : aucun
        # écran ne saisit le dossier réglementaire. L'API reste servie,
        # cette clé reste injectée, et un gabarit qui écrit
        # `{{ dossier.mission.nature }}` rend donc une chaîne vide sur tout
        # dossier réel.
        #
        # La clé ne se retire pas pour autant : elle fait partie des
        # variables de gabarit, un administrateur a pu l'écrire dans
        # un modèle publié, et la retirer ferait lever le rendu.
        "dossier": dossier.donnees if dossier else {},
        "fiche": fiche,
        # Le jour de PARIS : sans lui, un DER généré entre minuit et 02h
        # sortirait daté de la veille.
        "date_du_jour": formats.date_courte(aujourdhui_paris()),
    }
    return variables


STATUTS_ACTIFS = ("brouillon", "finalise", "envoye_signature")

MESSAGE_DOCUMENT_ACTIF = (
    "Un document de ce type est déjà en cours pour cette personne."
)


def _document_actif(
    session: SessionSql, personne_id: uuid.UUID, type_document: str
) -> uuid.UUID | None:
    """Id du document actif de ce type pour cette personne, s'il existe : la
    même clé que l'index `uq_document_genere_actif`."""
    return session.execute(
        sa.select(DocumentGenere.id)
        .where(
            DocumentGenere.personne_id == personne_id,
            DocumentGenere.type == type_document,
            DocumentGenere.statut.in_(STATUTS_ACTIFS),
        )
        .limit(1)
    ).scalar_one_or_none()


def _verrouiller_le_foyer(session: SessionSql, foyer_id: uuid.UUID) -> None:
    """Verrou consultatif de transaction sur le foyer, relâché au commit :
    les créations de bilan d'un même foyer se suivent. La clé tient dans un
    `bigint` signé, tirée de l'identifiant du foyer."""
    cle = foyer_id.int & 0x7FFF_FFFF_FFFF_FFFF
    session.execute(sa.select(sa.func.pg_advisory_xact_lock(cle)))


def refuser_doublon_actif(
    session: SessionSql, personne_id: uuid.UUID, type_document: str
) -> None:
    """Un seul document actif par type et par personne. Le front propose
    "Générer" sans savoir qu'un document du même type est déjà en cours :
    deux DER actifs, c'est une pile de brouillons dans la liste et un doute
    sur lequel fait foi.

    `refuse` et `signe` sont des fins de course, elles ne bloquent pas : le
    front propose "nouvelle version", et un DER signé il y a deux ans se
    refait quand la situation change.

    Chemin rapide : cette lecture rend le 409 sans attendre la violation de
    `uq_document_genere_actif` (0015), qui est la vraie garantie - un SELECT
    suivi d'un INSERT n'est pas atomique, deux POST concurrents passent tous
    les deux ici.
    """
    existant = _document_actif(session, personne_id, type_document)
    if existant is not None:
        raise ErreurApi(
            "document_actif_existant",
            MESSAGE_DOCUMENT_ACTIF,
            409,
            {"document_id": str(existant)},
        )


def exiger_fiche_cabinet_complete(session: SessionSql, personne: Personne | None) -> None:
    """Le DER est bloqué tant que la fiche du cabinet est incomplète :
    un document
    d'entrée en relation qui imprime « À compléter » à la place du médiateur
    ou de l'ORIAS n'est pas un DER. 409 `cabinet_incomplet`, la liste des
    manques en `details.manquants`, dans l'ordre du document."""
    cabinet = (
        session.get(Cabinet, personne.cabinet_id)
        if personne is not None and personne.cabinet_id is not None
        else None
    )
    manques = fiche_cabinet.manquants_du_cabinet(session, cabinet)
    if not manques:
        return
    n = len(manques)
    raise ErreurApi(
        "cabinet_incomplet",
        f"La fiche du cabinet est incomplète : {n} information"
        f"{'s manquent' if n > 1 else ' manque'} (Mon cabinet).",
        409,
        {"manquants": [asdict(manque) for manque in manques]},
    )


def creer_document_genere(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne_id: uuid.UUID,
    type_document: str,
    genere_par: uuid.UUID | None,
    contenu_html: str | None = None,
    composer: Callable[[], str] | None = None,
) -> DocumentGenere:
    """`composer` : la mise en page d'un
    document COMPOSÉ (bilan, DER), appelée ICI, après les gardes bon marché
    (ancrage, périmètre, doublon actif, fiche cabinet). Évaluée en argument
    par le routeur, la composition lançait Chromium avant qu'un doublon ne
    rende son 409, et le 409 `cabinet_incomplet` passait devant le 422
    d'ancrage. Le résultat vaut `contenu_html` fourni.

    `contenu_html` fourni = le contenu ne vient PAS d'un gabarit : aucune
    `template_version` n'est alors attachée."""
    personne = session.get(Personne, personne_id)
    bilan_du_foyer = (
        type_document == "bilan_patrimonial"
        and personne is not None and personne.foyer_id is not None
    )
    if bilan_du_foyer:
        # Le verrou AVANT la lecture : deux POST simultanés
        # depuis les deux fiches lisaient tous les deux « aucun bilan », et
        # l'index unique, par personne, ne les départage pas.
        _verrouiller_le_foyer(session, personne.foyer_id)
    refuser_doublon_actif(session, personne_id, type_document)

    # UN SEUL BILAN PAR FOYER : le
    # bilan est commun, son document aussi. Celui d'un autre membre,
    # en cours, rend le même 409 que le doublon de la personne.
    if bilan_du_foyer:
        for membre_id in bilan_foyer.autres_membres_du_bilan(
            session, utilisateur, personne
        ):
            refuser_doublon_actif(session, membre_id, type_document)
    if type_document == "der":
        exiger_fiche_cabinet_complete(session, personne)
    if composer is not None:
        contenu_html = composer()

    contenu_html = contenu_html or ""

    document = DocumentGenere(
        personne_id=personne_id,
        type=type_document,
        contenu_html=contenu_html,
        genere_par=genere_par,
    )
    session.add(document)
    try:
        session.commit()
    except IntegrityError:
        # Deux POST concurrents : les deux ont passé `refuser_doublon_actif`
        # (SELECT puis INSERT, pas atomique), l'index unique partiel
        # `uq_document_genere_actif` (0015) tranche ici. Même code d'erreur
        # que la garde, le front ne voit aucune différence.
        session.rollback()
        existant = _document_actif(session, personne_id, type_document)
        if existant is None:
            # Violation d'une autre contrainte : jamais maquillée en 409.
            raise
        raise ErreurApi(
            "document_actif_existant",
            MESSAGE_DOCUMENT_ACTIF,
            409,
            {"document_id": str(existant)},
        ) from None
    session.refresh(document)
    return document


_BALISES_HTML = re.compile(r"<[^>]*>")


def _refuser_contenu_vide(contenu_html: str) -> None:
    """Un document sans texte ne se finalise pas.
    Sans ce garde-fou, un clic sur "Finaliser" avant d'avoir rien tapé fige
    un PDF blanc pour toujours : aucune route ne repasse un document en
    `brouillon`. Même code d'erreur que le refus du PATCH sur un contenu vide
    (422 `champs_invalides`, `TexteNonVide` dans schemas/reglementaire.py).

    raccourci: le texte visible est mesuré en retirant les balises, sans
    parser le HTML. Plafond : un document dont tout le contenu serait porté
    par des balises (une image seule, un tableau vide) serait refusé à tort.
    L'éditeur riche du front ne produit pas ce cas aujourd'hui ; à revoir le
    jour où il insère des images.
    """
    texte = _BALISES_HTML.sub("", contenu_html).replace("&nbsp;", " ")
    if not texte.replace("\xa0", " ").strip():
        raise ErreurApi(
            "champs_invalides",
            "Un document vide ne peut pas être finalisé.",
            422,
            {"contenu_html": "aucun texte à rendre"},
        )


def _imprimer(pw, page_complete: str) -> bytes:
    """Un document, dans un Chromium à lui, sur le fil d'impression.

    **Le navigateur n'est pas réutilisé d'un document à l'autre**, et c'est
    délibéré : deux documents servis ici appartiennent à deux clients
    différents, et un processus partagé est une surface d'état commun (cache,
    stockage, fuite mémoire cumulée) qu'aucune mesure ne sait
    borner. Ce qui est mis en réserve est le **driver Playwright**, pas le
    navigateur : c'est lui qui coûte, environ 172 des 302 ms d'un document
    (`start_pw`), contre 63 ms au lancement du navigateur.

    **Le lancement lui-même vit dans `services/navigateur.py`**, avec les
    options du produit : ce sont les MÊMES que celles sous lesquelles
    `rapports/pagination.py` a mesuré les blocs, et un document composé pour un
    moteur puis imprimé par un autre se coupe ailleurs qu'où on l'a mesuré
    (`test_moteur_de_rendu` refuse tout autre point de lancement).
    """
    with navigateur_du_produit.page_imprimee_du_pilote(pw, page_complete) as page:
        # `prefer_css_page_size` : le format du PDF suit le `@page` du
        # document. Sans lui, Playwright imprime sur du
        # **US Letter**, sa valeur par défaut, et ignore le `size: A4` que
        # `rapports/charte.py` déclare : les documents composés sortiraient
        # à 215,9 x 279,4 mm, remis à l'échelle de 94 % pour tenir, avec des
        # bandes blanches sur du papier A4.
        #
        # Les documents SANS `@page` (ceux de l'éditeur riche) ne changent
        # pas : faute de règle CSS, l'option retombe sur le format par
        # défaut, exactement comme avant.
        return page.pdf(print_background=True, prefer_css_page_size=True)


# Au-delà, l'atelier est tenu pour perdu et le document repart sur un fil neuf.
# Le plus lourd des documents (l'annexe réglementaire complète) s'imprime en
# moins de trois secondes sur la box : cette borne n'est pas un délai de rendu,
# c'est la limite au-delà de laquelle un fil ne rend visiblement plus la main.
# Sans elle, un driver mort au mauvais moment ne lève pas, il **attend** - une
# lecture sur un tuyau que plus personne n'alimente - et la requête HTTP reste
# pendue, le fil unique avec elle, donc tous les documents suivants aussi.
DELAI_IMPRESSION = 120


def _boucle_impression(travaux: "queue.Queue") -> None:
    """Le fil de réserve : un driver Playwright ouvert une fois, puis les
    documents à la file.

    L'API sync de Playwright est liée au fil qui l'a créée : un driver partagé
    entre les fils du pool d'uvicorn lèverait au premier appel croisé. D'où le
    fil unique.

    Le driver s'ouvre **dans** la boucle et sa panne se répond au demandeur :
    ouvert à côté, un `playwright install` non rejoué après une reconstruction
    d'image laisserait un demandeur attendre une réponse que personne n'écrit.
    """
    pw = None
    ouverture: BaseException | None = None
    try:
        pw = sync_playwright().start()
    except BaseException as exc:  # noqa: BLE001 - rendue telle quelle au demandeur
        ouverture = exc
    while True:
        page_complete, reponse = travaux.get()
        try:
            if ouverture is not None:
                raise ouverture
            reponse.put(("ok", _imprimer(pw, page_complete)))
        except BaseException as exc:  # noqa: BLE001 - le demandeur décide
            reponse.put(("erreur", exc))


# Un seul fil, donc un seul Chromium à la fois : c'est aussi la file d'attente
# qu'un petit serveur réclame (peu de vCPU partagés avec d'autres services).
# Quatre documents demandés en même temps s'y suivent
# au lieu de se disputer les cœurs. Créé à la première impression, pas à
# l'import : un test qui ne rend aucun PDF ne démarre aucun navigateur.
#
# **Un fil à nous, en démon, et non un `ThreadPoolExecutor`** :
# celui-ci enregistre ses fils dans un `atexit` qui les **joint** à l'extinction
# de l'interpréteur, sans égard au drapeau démon. Un fil bloqué dans un driver
# mort retiendrait donc le processus indéfiniment : `uvicorn` afficherait
# « Waiting for background tasks to complete » et n'en sortirait pas, toutes
# routes confondues. En production c'est un redéploiement qui ne se termine
# pas. Un fil démon ne retient rien : le processus part, le fil part avec lui.
_travaux: "queue.Queue | None" = None
# Sérialise le renouvellement : deux requêtes qui échouent en même temps ne
# doivent pas fabriquer deux ateliers, dont un serait aussitôt orphelin avec
# son driver.
_verrou_atelier = threading.Lock()


def _atelier() -> "queue.Queue":
    """La file de l'atelier courant, ouverte à la première impression."""
    global _travaux
    with _verrou_atelier:
        if _travaux is None:
            _travaux = _ouvrir_atelier()
        return _travaux


def _ouvrir_atelier() -> "queue.Queue":
    travaux: queue.Queue = queue.Queue()
    threading.Thread(
        target=_boucle_impression, args=(travaux,), name="pdf", daemon=True
    ).start()
    return travaux


def _renouveler_atelier(mort: "queue.Queue") -> "queue.Queue":
    """Remplace l'atelier qui ne répond plus, une seule fois.

    Le premier arrivé le remplace ; les suivants, qui présentent la même file
    `mort` alors que le global a déjà changé, repartent avec le neuf sans rien
    créer. L'ancien fil n'est ni attendu ni tué : il est démon, donc il ne
    retient plus rien, et personne ne lui parle plus.
    """
    global _travaux
    with _verrou_atelier:
        if _travaux is mort:
            _travaux = _ouvrir_atelier()
        return _travaux


def _imprimer_sur(travaux: "queue.Queue", page_complete: str) -> bytes:
    reponse: queue.Queue = queue.Queue(maxsize=1)
    travaux.put((page_complete, reponse))
    etat, valeur = reponse.get(timeout=DELAI_IMPRESSION)
    if etat == "erreur":
        raise valeur
    return valeur


def rendre_pdf(contenu_html: str) -> bytes:
    """Chromium headless. Page shell minimale
    (encodage, pas de marge exotique) : le contenu du document porte déjà
    sa propre mise en forme (rédigée dans l'éditeur riche du front).

    **Une panne du driver se répare toute seule, au document suivant.** Le fil
    d'impression met un driver Playwright en réserve, et cette réserve a un
    prix caché : un driver mort (OOM sur le serveur, `playwright install` non
    rejoué après une reconstruction d'image) le serait pour tout le processus.
    Chaque impression de l'application (bilan, DER, lettre de mission, LCB-FT,
    portail de dépôt) rendrait alors 500 jusqu'au redémarrage du conteneur.

    D'où la reprise : un échec - ou un silence de plus de `DELAI_IMPRESSION` -
    jette l'atelier et retente **une fois** sur un neuf. Une seule, parce
    qu'une panne durable (driver absent de l'image) doit rendre une erreur au
    client et non faire tourner l'API en rond. Le coût du filet est nul quand
    tout va bien, et un rendu de plus quand le document lui-même est en cause.
    """
    page_complete = f"<!doctype html><html><head><meta charset='utf-8'></head><body>{contenu_html}</body></html>"
    travaux = _atelier()
    try:
        return _imprimer_sur(travaux, page_complete)
    except Exception:
        # Sans discriminer la cause : un driver mort se présente sous plusieurs
        # visages (`Error` de Playwright si le handle est mort,
        # `TargetClosedError` si le transport a été coupé, `queue.Empty` s'il
        # ne répond plus du tout), et la liste n'en serait jamais close. Un
        # atelier neuf est bon marché ; se tromper de diagnostic sur cette
        # liste coûte tous les PDF de l'application.
        return _imprimer_sur(_renouveler_atelier(travaux), page_complete)


def finaliser_document(
    session: SessionSql, document: DocumentGenere
) -> DocumentGenere:
    """Fige le contenu et rend le PDF.

    Stratégie d'écriture : UPDATE conditionnel (optimiste), pas de verrou de
    ligne. Le rendu Playwright puis l'écriture du PDF prennent plusieurs
    secondes ; un `SELECT ... FOR UPDATE` tenu
    pendant ce temps immobilise une connexion du pool sur un appel réseau
    (pool par défaut : 5 + 10 overflow, quinze finalisations simultanées
    suffisent à mettre TOUTE l'API en `QueuePool limit`), et surtout il ne
    protège pas ce qu'on croyait : il sérialise l'UPDATE d'un PATCH
    concurrent sans lui faire re-vérifier sa précondition, si bien que le
    PATCH s'appliquerait quand même après le commit du statut : document
    `finalise` avec un `contenu_html` réécrit, PDF désynchronisé.

    Ici, rien n'est tenu pendant le rendu : la précondition (statut
    `brouillon` ET contenu inchangé depuis la lecture) vit dans le `WHERE` de
    l'UPDATE final, évaluée par Postgres au moment de l'écriture. Un PATCH en
    vol change `contenu_html` -> le `WHERE` ne matche plus -> 409, et le
    document reste `brouillon`, refinalisable.
    """
    contenu_rendu = document.contenu_html
    document_id = document.id
    if document.statut != "brouillon":
        # Pré-check à bas coût : évite un rendu Playwright inutile sur le cas
        # courant (double-clic sur "Finaliser"). Il n'est pas la garantie,
        # seul le `WHERE` de l'UPDATE l'est : `document` peut être une lecture
        # périmée si une autre requête a committé entre-temps.
        raise ErreurApi(
            "statut_invalide",
            "Seul un document en brouillon peut être finalisé.",
            409,
        )
    _refuser_contenu_vide(contenu_rendu)
    # Rien de la base n'est tenu pendant le rendu et l'écriture : ce `commit()`
    # ferme la transaction de lecture ouverte par `_document_du_perimetre` et
    # rend la connexion au pool avant les quelques secondes de Chromium et
    # l'écriture du PDF. Rien n'est en attente d'écriture à ce
    # point (le chemin d'appel n'a fait que des SELECT), il ne valide donc
    # rien : c'est la fin d'une transaction en lecture, pas une écriture.
    session.commit()
    pdf = rendre_pdf(contenu_rendu)
    resultat = session.execute(
        sa.update(DocumentGenere)
        .where(
            DocumentGenere.id == document_id,
            DocumentGenere.statut == "brouillon",
            DocumentGenere.contenu_html == contenu_rendu,
        )
        .values(statut="finalise", finalise_le=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount == 0:
        # Document finalisé ou édité entre la lecture et ici : on sort sans
        # avoir rien téléversé. La clé de stockage est partagée (`{id}.pdf`) :
        # une écriture ici écraserait le PDF du gagnant par un
        # rendu que plus personne ne réclame.
        raise ErreurApi(
            "statut_invalide",
            "Le document a été modifié ou finalisé pendant la finalisation.",
            409,
        )
    # Stockage APRÈS l'UPDATE gagnant, AVANT le commit : `enregistrer_pdf` peut
    # échouer (disque plein, droits, volume absent). Committer d'abord laisserait
    # un document `finalise` sans
    # PDF stocké - bloqué en permanence, aucune route ne repasse un document
    # en `brouillon`. Ici l'échec annule la finalisation.
    try:
        stockage_documents.enregistrer_pdf(document_id, pdf)
    except Exception:
        # Rollback explicite plutôt que compter sur la fermeture de la session
        # par la dépendance FastAPI : la garantie "reste brouillon" appartient
        # à cette fonction, pas à son appelant.
        session.rollback()
        raise
    session.commit()
    session.refresh(document)
    return document
