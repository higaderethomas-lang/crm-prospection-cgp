"""Le rapport de vigilance LCB-FT du CLIENT, composé (`TYPE_RAPPORT_LCB_FT`).

La fiche de vigilance à l'entrée en relation et pendant la relation
(articles L. 561-4-1 et suivants du Code monétaire et financier) : identité
vérifiée, criblage du registre national des gels, statut PPE déclaratif, le
contrôle interne (`services/lcbft`, dix-neuf points) et la conclusion
de vigilance. Comme le DER : composée en code, jamais un gabarit.

CE DOCUMENT NE DÉCIDE RIEN : il IMPRIME ce que le dernier contrôle figé a
conclu (`lcbft_controle.niveau_effectif`, lu, jamais recalculé) et ce que
le registre des gels dit au jour de l'édition. Ce qui manque se dit en
toutes lettres (« information non renseignée à ce jour », « aucun contrôle figé »),
jamais un blanc ni une invention - un rapport de vigilance qui affirme sans
savoir est pire qu'un rapport qui avoue.

C'est le CONSEILLER qui signe, seul : le contrôle LCB-FT est un contrôle
interne dont il répond (`lcbft_controle`, règle 2), pas une déclaration du
client. Question ouverte : le client doit-il contresigner ?
"""

from html import escape

from app.services import lcbft
from app.services.rapports import blocs, charte, couverture, formats, mentions, pagination
from app.services.rapports.donnees_lcb_ft import (
    Controle, Criblage, DonneesClient, PersonneLiee,
)
from app.services.rapports.pagination import Bloc, Section

TITRE = "Rapport de vigilance LCB-FT"
RESERVE_PIED_MENTIONS_MM = 7.5

# Mêmes règles locales que le DER et le mandat (tableaux de texte, listes
# avec retrait) ; dupliquées plutôt qu'importées, les documents composés
# restent chacun autonomes (règle de `mandat_arbitrage.FEUILLE_MANDAT`).
FEUILLE_LCBFT = f"""
.paires td:first-child {{ width: 34%; color: {charte.GRIS}; vertical-align: top; }}
.paires td.valeur {{ text-align: left; font-weight: 400; }}
.liste-lcbft {{ margin-left: 5mm; font-size: 8.2pt; line-height: 1.5; }}
.liste-lcbft li {{ margin-bottom: var(--e1); }}
"""

# L'accord suit le nom : sans lui, « Nationalité Non
# renseigné » se lirait sur chaque rapport. Le féminin pour la nationalité, la
# résidence, la pièce, la déclaration, l'origine des fonds ; le masculin pour
# le numéro de contrat, l'assureur, le produit.
NON_RENSEIGNE = "Non renseigné à ce jour"
NON_RENSEIGNEE = "Non renseignée à ce jour"


def styles() -> str:
    """Un seul jeu de styles, pour la mesure comme pour l'impression (règle
    de `charte.styles`, comme le DER)."""
    return charte.feuille(couverture.FEUILLE_COUVERTURE, FEUILLE_LCBFT)


def _t(valeur: str) -> str:
    return escape(valeur or "", quote=False)


def _p(texte: str, classe: str = "") -> str:
    attribut = f" class='{classe}'" if classe else ""
    return f"<p{attribut}>{texte}</p>"


def liste(items: list[str]) -> str:
    return "<ul class='liste-lcbft'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


# ==========================================================================
# LES BLOCS PARTAGÉS AVEC LE RAPPORT D'AFFAIRE
# ==========================================================================


def paragraphe_criblage(criblage: Criblage, au_sujet: str) -> str:
    """Le criblage du registre national des gels, daté et honnête.

    `au_sujet` : « du client » ou « à la date de l'opération », le seul mot
    qui change entre les deux documents."""
    date_registre = (
        f"registre national des gels des avoirs (direction générale du "
        f"Trésor), miroir chargé le {formats.date_longue(criblage.registre_du)}"
        if criblage.registre_du is not None
        else "registre national des gels des avoirs (direction générale du Trésor)"
    )
    if not criblage.etat:
        indisponible = (
            "n'a pas été rafraîchi depuis plus de sept jours"
            if criblage.registre_du is not None
            else "n'a jamais été chargé"
        )
        return _p(
            f"Le criblage {au_sujet} n'a pas pu être réalisé : le {date_registre} "
            f"{indisponible}, et aucune correspondance antérieure n'est "
            "connue. Ce point reste à vérifier ; l'absence de criblage ne vaut "
            "jamais absence de correspondance."
        )
    libelle = dict(lcbft.CRIBLAGE).get(criblage.etat, criblage.etat)
    phrase = (
        f"Criblage {au_sujet} au {date_registre} : "
        f"<strong>{_t(libelle.lower())}</strong>."
    )
    if criblage.perime:
        phrase += (
            " Le registre n'a pas été rafraîchi depuis plus de sept jours : "
            "l'état imprimé est celui du dernier criblage connu."
        )
    if criblage.etat == "correspondance_a_lever":
        phrase += (
            " Une correspondance est en cours d'examen : elle doit être levée "
            "ou retenue avant toute exécution."
        )
    if criblage.etat == "correspondance_retenue":
        phrase += (
            " Une correspondance est RETENUE : les obligations de gel des "
            "avoirs s'appliquent immédiatement et aucune opération ne "
            "s'exécute."
        )
    return _p(phrase)


def blocs_controle(controle: Controle | None, controle_du: bool, objet: str) -> list[Bloc]:
    """Le contrôle figé, imprimé : réponses libellées, couperets, score et
    niveau qui fait foi. Sans contrôle, le document le dit - « dû et
    absent » ne se lit pas comme « rien ne l'exige ».

    `objet` : « client » ou « de l'opération », pour les phrases."""
    # **Le compte se relève, il ne se recopie pas** : un compte écrit en dur
    # (« 17 points de contrôle ») divergerait du contrôle (19 points) et du
    # tableau imprimé, sur le seul chiffre du document qu'un contrôleur peut
    # vérifier d'un coup d'oeil. Il dit ce que la feuille montre.
    entete = blocs.section(
        f"Le contrôle LCB-FT {objet}",
        # « figé » est le mot de l'outil, pas celui du client : le contrôle est
        # ARRÊTÉ.
        "procédure interne du groupe"
        + (f", {len(controle.reponses)} points" if controle else ""),
    )
    if controle is None:
        if controle_du:
            # Le contrôle CLIENT est dû à l'entrée en relation, pour tout le
            # monde.
            raison = (
                "qu'il est dû dès l'entrée en relation"
                if objet == "client"
                else "qu'un cas du référentiel interne l'exige"
            )
            corps = _p(
                f"Aucun contrôle LCB-FT {objet} n'a été arrêté à ce jour, alors "
                f"{raison} : « pas de RLAB, pas "
                "d'exécution ». Le contrôle doit être rempli et arrêté avant "
                "toute exécution."
            )
        else:
            corps = _p(
                f"Aucun contrôle LCB-FT {objet} n'a été arrêté à ce jour. Aucun "
                "cas du référentiel interne ne l'exige en l'état du dossier ; "
                "la vigilance constante demeure, et tout élément nouveau "
                "déclenche le contrôle."
            )
        return [Bloc(html=entete + corps)]
    reponses = blocs.paires(list(controle.reponses), _t)
    tenu = _p(
        f"Contrôle arrêté le {formats.date_longue(controle.fige_le)}"
        + (f" par {_t(controle.engage_par)}, qui s'y engage" if controle.engage_par else "")
        + " :"
    )
    resultat = ""
    if controle.couperets:
        resultat += _p(
            "Cas du référentiel interne relevés, dont chacun emporte à lui "
            "seul le niveau de vigilance :"
        ) + liste([_t(c) for c in controle.couperets])
    if controle.detail_score:
        resultat += _p(
            f"Points d'attention retenus au barème (score {controle.score} "
            f"sur un seuil de {controle.seuil_renforcee}) :"
        ) + liste([_t(d) for d in controle.detail_score])
    else:
        resultat += _p(
            f"Aucun point d'attention au barème (score {controle.score} sur "
            f"un seuil de {controle.seuil_renforcee})."
        )
    niveau = _p(
        "Niveau de vigilance calculé : "
        f"<strong>{_t(lcbft.LIBELLES_NIVEAU.get(controle.niveau_calcule, controle.niveau_calcule))}</strong>."
    )
    if controle.niveau_retenu and controle.niveau_retenu != controle.niveau_calcule:
        niveau += _p(
            "Niveau retenu par le conseiller : "
            f"<strong>{_t(lcbft.LIBELLES_NIVEAU.get(controle.niveau_retenu, controle.niveau_retenu))}</strong>"
            + (f", au motif suivant : {_t(controle.retenu_motif)}." if controle.retenu_motif else ".")
        )
    return [
        Bloc(html=entete + tenu),
        Bloc(html=reponses),
        Bloc(html=resultat + niveau),
    ]


def bloc_conclusion(controle: Controle | None, objet: str) -> Bloc:
    """La conclusion et les mesures de vigilance appliquées, déduites du
    NIVEAU QUI FAIT FOI - jamais recalculées ici."""
    entete = blocs.section("Conclusion et mesures de vigilance")
    if controle is None:
        return Bloc(html=entete + _p(
            "En l'absence de contrôle arrêté, aucune conclusion n'est tirée : "
            "ce rapport constate l'état du dossier à sa date d'édition, il ne "
            "vaut pas contrôle."
        ))
    niveau = controle.niveau_effectif
    if niveau == "refus_propose":
        corps = _p(
            "Le contrôle propose le <strong>refus d'accompagnement</strong> : "
            "ni avancée, ni "
            "signature, ni exécution tant qu'un nouveau contrôle n'a pas "
            "conclu autrement ou qu'une décision n'a pas été prise par le "
            "responsable de la conformité. L'examen d'une déclaration de "
            "soupçon auprès de TRACFIN est apprécié conformément aux articles "
            "L. 561-15 et suivants du Code monétaire et financier."
        )
    elif niveau == "renforcee":
        mesures = [
            "collecte de justificatifs complémentaires, notamment sur "
            "l'origine des fonds et du patrimoine ;",
            "examen renforcé de la cohérence des opérations avec la "
            "connaissance actualisée du client ;",
            "suivi rapproché de la relation d'affaires pendant toute sa durée.",
        ]
        if controle.visio_requise:
            mesures.insert(0, (
                "entretien en visioconférence obligatoire avant toute "
                "souscription (entrée en relation à distance) ;"
            ))
        corps = _p(
            "Des mesures de <strong>vigilance complémentaire ou renforcée</strong> "
            "sont appliquées (articles L. 561-10 et L. 561-10-1 du Code monétaire "
            "et financier) :"
        ) + liste(mesures)
    else:
        corps = _p(
            f"Aucun élément relevé au contrôle {objet} ne caractérise un "
            "soupçon de blanchiment de capitaux ou de financement du "
            "terrorisme. La <strong>vigilance normale</strong> s'applique : "
            "actualisation des "
            "éléments de connaissance pendant toute la durée de la relation "
            "d'affaires, et examen de toute opération inhabituelle (article "
            "L. 561-5-1 du Code monétaire et financier)."
        )
    return Bloc(html=entete + corps)


# ==========================================================================
# LES SECTIONS DU RAPPORT CLIENT
# ==========================================================================


def _lignes_morale(donnees: DonneesClient) -> list[tuple[str, str]]:
    """L'identification d'une personne MORALE :
    dénomination, forme, immatriculation, siège - ce que
    l'audit du dirigeant porte, et rien d'une personne physique."""
    lignes: list[tuple[str, str]] = [
        ("Dénomination", _t(donnees.client_nom)),
        (
            "Forme juridique",
            _t(donnees.forme_juridique) if donnees.forme_juridique else NON_RENSEIGNEE,
        ),
        ("SIRET", _t(donnees.siret) if donnees.siret else NON_RENSEIGNE),
        ("Siège", _t(donnees.siege or donnees.adresse) or NON_RENSEIGNE),
    ]
    if donnees.activite:
        lignes.append(("Activité", _t(donnees.activite)))
    return lignes


def _section_cadre(donnees: DonneesClient) -> Section:
    if donnees.morale:
        lignes = _lignes_morale(donnees)
    else:
        lignes = [("Client", _t(donnees.client_nom))]
        if donnees.date_naissance is not None:
            lignes.append(("Date de naissance", _t(formats.date_longue(donnees.date_naissance))))
        lignes.append((
            "Nationalité", _t(donnees.nationalite) if donnees.nationalite else NON_RENSEIGNEE,
        ))
        lignes.append((
            "Résidence fiscale",
            _t(donnees.residence_fiscale) if donnees.residence_fiscale else NON_RENSEIGNEE,
        ))
        if donnees.adresse:
            lignes.append(("Adresse", _t(donnees.adresse)))
        if donnees.profession:
            lignes.append(("Profession", _t(donnees.profession)))
    if donnees.conseiller:
        lignes.append(("Conseiller en charge du dossier", _t(donnees.conseiller)))
    return Section(
        titre="Identification du client",
        detail="",
        blocs=[
            Bloc(html=(
                f"<h1 class='titre'>{_t(TITRE)}</h1>"
                "<div class='filet-or'></div>"
                + _p(
                    "Le présent rapport constate les diligences de lutte contre "
                    "le blanchiment de capitaux et le financement du terrorisme "
                    "accomplies à l'égard du client désigné ci-dessous, en "
                    "application des articles L. 561-4-1 et suivants du Code "
                    "monétaire et financier et du référentiel interne du groupe.",
                    "intro",
                )
            )),
            Bloc(html=blocs.section("Identification du client") + blocs.paires(lignes, _t)),
        ],
    )


def _part(personne: PersonneLiee) -> str:
    """La part détenue, ou son absence dite : nulle tant qu'elle n'est pas
    connue (`beneficiaire_effectif.part_detenue`), jamais un zéro."""
    if personne.part_detenue is None:
        return "Part détenue non renseignée à ce jour"
    # Ses décimales gardées : 24,60 % ne s'arrondit pas au seuil de 25 % qui
    # fait le bénéficiaire effectif.
    return f"{formats.pourcent_court(personne.part_detenue)} du capital"


def _section_personnes_liees(donnees: DonneesClient) -> Section:
    """Le représentant légal et les bénéficiaires effectifs d'une personne
    morale : leur identification est due avec celle de la société
    (articles L. 561-5 et R. 561-7 du Code monétaire et financier)."""
    representant = donnees.representant
    ligne_representant = (
        _t(representant.nom)
        + (
            f", {_t(formats.minuscule_initiale(representant.qualite))}"
            if representant.qualite and representant.qualite != "Représentant légal"
            else ""
        )
        if representant is not None
        else NON_RENSEIGNE
    )
    if donnees.beneficiaires:
        beneficiaires = blocs.paires(
            [(b.nom, _t(_part(b))) for b in donnees.beneficiaires], _t
        )
    else:
        beneficiaires = _p(
            "Aucun bénéficiaire effectif n'est rattaché à la société à ce jour. "
            "Leur identification est due avant l'entrée en relation d'affaires "
            "(articles L. 561-5 et R. 561-7 du Code monétaire et financier)."
        )
    return Section(
        titre="Représentant légal et bénéficiaires effectifs",
        detail="",
        blocs=[
            Bloc(html=(
                blocs.section("Représentant légal")
                + blocs.paires([("Représentant légal", ligne_representant)], _t)
            )),
            Bloc(html=blocs.section("Bénéficiaires effectifs") + beneficiaires),
        ],
    )


def _section_identite(donnees: DonneesClient) -> Section:
    if donnees.morale:
        piece = (
            _p(
                "Pièce retenue pour la vérification de l'identité de la "
                "société : extrait Kbis déposé au dossier."
            )
            if donnees.kbis_depose
            else _p(
                f"Extrait Kbis : {NON_RENSEIGNE.lower()}. La vérification de "
                "l'identité de la personne morale sur un extrait "
                "d'immatriculation est due avant l'entrée en relation "
                "d'affaires (article L. 561-5 du Code monétaire et financier)."
            )
        )
        return Section(
            titre="Vérification de l'identité",
            detail="",
            blocs=[Bloc(html=blocs.section("Vérification de l'identité") + piece)],
        )
    if donnees.piece_identite:
        piece = _p(
            "Pièce retenue pour la vérification d'identité : "
            f"{_t(donnees.piece_identite)}."
        )
    else:
        piece = _p(
            f"Pièce d'identité retenue : {NON_RENSEIGNEE.lower()}. La "
            "vérification de l'identité sur un document officiel en cours de "
            "validité est due avant l'entrée en relation d'affaires (article "
            "L. 561-5 du Code monétaire et financier)."
        )
    verification = ""
    # Par la clé stable du contrôle (`Controle.identite_verifiee`), jamais en
    # scannant les libellés : une reformulation de la question dans
    # `lcbft.QUESTIONS` ne doit pas faire disparaître cette phrase en silence.
    if donnees.controle is not None and donnees.controle.identite_verifiee:
        verification = _p(
            "Pièce d'identité en cours de validité vérifiée au "
            f"contrôle : {_t(donnees.controle.identite_verifiee.lower())}."
        )
    return Section(
        titre="Vérification de l'identité",
        detail="",
        blocs=[Bloc(html=(
            blocs.section("Vérification de l'identité") + piece + verification
        ))],
    )


def _ppe_morale(donnees: DonneesClient) -> str:
    """La PPE d'une personne morale se lit sur les personnes physiques qui la
    détiennent ou la représentent, chacune par sa déclaration."""
    personnes: list[PersonneLiee] = list(donnees.beneficiaires)
    if donnees.representant is not None and donnees.representant.personne_id not in {
        b.personne_id for b in personnes
    }:
        personnes.append(donnees.representant)
    lignes = [
        (
            p.nom,
            _t(f"{p.ppe}, selon sa déclaration")
            if p.ppe
            else f"Déclaration {NON_RENSEIGNEE.lower()}",
        )
        for p in personnes
    ]
    html = _p(
        "Une personne morale n'a pas de statut de personne politiquement "
        "exposée : il s'apprécie sur les personnes physiques qui la "
        "détiennent ou la contrôlent, ses bénéficiaires effectifs et son "
        "représentant légal."
    ) + (blocs.paires(lignes, _t) if lignes else "")
    if donnees.ppe_declare:
        html += _p(
            "Réponse du contrôle LCB-FT de la société : "
            f"{_t(donnees.ppe_declare)}."
        )
    return html


def _section_criblage_et_ppe(donnees: DonneesClient) -> Section:
    if donnees.morale:
        ppe = _ppe_morale(donnees)
    elif donnees.ppe_declare:
        ppe = _p(
            "Statut de personne politiquement exposée, déclaré par le client : "
            f"{_t(donnees.ppe_declare)}."
        )
    else:
        ppe = _p(
            "Statut de personne politiquement exposée : déclaration "
            f"{NON_RENSEIGNEE.lower()}."
        )
    ppe += _p(
        "Le statut de personne politiquement exposée (articles L. 561-10 et "
        "R. 561-18 du Code monétaire et financier) est déclaratif : il est "
        "recueilli auprès du client et actualisé pendant la relation, sans "
        "recours à un prestataire de vérification externe."
    )
    return Section(
        titre="Gels des avoirs et personnes politiquement exposées",
        detail="",
        blocs=[
            Bloc(html=(
                blocs.section("Criblage du registre national des gels")
                + paragraphe_criblage(donnees.criblage, "du client")
            )),
            Bloc(html=(
                blocs.section("Personne politiquement exposée") + ppe
            )),
        ],
    )


def _section_controle(donnees: DonneesClient) -> Section:
    return Section(
        titre="Le contrôle LCB-FT client",
        detail="",
        blocs=blocs_controle(donnees.controle, donnees.controle_du, "client"),
    )


def _section_conclusion(donnees: DonneesClient) -> Section:
    fait = (
        f"Fait à {_t(donnees.lieu)}, le {_t(formats.date_longue(donnees.date_edition))}"
        if donnees.lieu
        else f"Fait le {_t(formats.date_longue(donnees.date_edition))}"
    )
    signature = couverture.cases_signature([("Le conseiller", donnees.conseiller)])
    return Section(
        titre="Conclusion et signature",
        detail="",
        blocs=[
            bloc_conclusion(donnees.controle, "client"),
            Bloc(html=(
                # Le conseiller signe sous son nom, juste dessous : le redire
                # en tête du bloc ne servait à rien.
                ("" if donnees.conseiller else _p("Rapport établi par le cabinet"))
                + _p(f"{fait}.", "mention-legale")
                + signature
            )),
        ],
    )


# ==========================================================================
# LE DOCUMENT
# ==========================================================================


def _couverture(donnees: DonneesClient) -> str:
    ligne = f"Établi le {formats.date_longue(donnees.date_edition)}"
    if donnees.conseiller:
        ligne += f" par {donnees.conseiller}"
    return couverture.pleine_page(
        sur_titre="Vigilance LCB-FT",
        titre_html="Rapport de vigilance<br /><em>LCB-FT</em>",
        nom=donnees.client_nom,
        meta_html=f"{_t(ligne)}<br />{_t(donnees.cabinet.nom_usage)}",
        pied=(
            "Lutte contre le blanchiment de capitaux et le financement du "
            "terrorisme, articles L. 561-4-1 et suivants du Code monétaire "
            "et financier"
        ),
    )


def _envelopper(
    corps: str,
    numero: int,
    total: int,
    donnees: DonneesClient,
    titre_entete: str,
    suite: bool = False,
    compression: float = 1.0,
) -> str:
    """Une feuille intérieure : en-tête courant, corps, pied portant les
    mentions du cabinet et le numéro de page (même patron que
    `der._envelopper`)."""
    rappel = (
        f"<h1 class='titre-suite'>{_t(titre_entete)} (suite)</h1>"
        "<div class='filet-or court'></div>"
        if suite
        else ""
    )
    serrage = f" style='zoom:{compression:.4f}'" if compression < 1 else ""
    return (
        "<article class='page'>"
        f"<header class='entete'><span>{_t(TITRE)}</span>"
        f"<span class='entete-titre'>{_t(titre_entete)}</span></header>"
        f"<div class='corps corps-suite'{serrage}>{rappel}{corps}</div>"
        "<footer class='pied'>"
        f"<span class='pied-mentions'>{_t(mentions.ligne_reglementaire(donnees.cabinet))}</span>"
        f"<span>{numero} / {total}</span></footer>"
        "</article>"
    )


def construire_html(donnees: DonneesClient) -> str:
    """Le rapport complet, prêt pour `services/reglementaire.rendre_pdf`.

    La couverture ouvre, la conclusion et la signature du conseiller
    ferment ; entre les deux, l'identité, le criblage et le contrôle
    s'enchaînent et se répartissent à la mesure, comme le DER.
    """
    sections = [
        _section_cadre(donnees),
        *([_section_personnes_liees(donnees)] if donnees.morale else []),
        _section_identite(donnees),
        _section_criblage_et_ppe(donnees),
        _section_controle(donnees),
        _section_conclusion(donnees),
    ]
    feuilles = pagination.repartir(
        pagination.mesurer(sections, styles()),
        hauteur_utile_mm=pagination.HAUTEUR_UTILE_MM - RESERVE_PIED_MENTIONS_MM,
        enchainer=True,
    )
    total = len(feuilles) + 1
    pages = [_couverture(donnees)]
    for index, feuille in enumerate(feuilles, start=2):
        pages.append(
            _envelopper(
                feuille.html, index, total, donnees,
                titre_entete=feuille.titre, suite=feuille.suite,
                compression=feuille.compression,
            )
        )
    # La ponctuation du document ENTIER, couverture et en-têtes courants
    # compris : la mesure a déjà lié celle des blocs (`pagination.mesurer`),
    # et repasser dessus ne change rien - la fonction est idempotente. Ce
    # sont les parties qui ne passent pas par la mesure qui la réclament.
    return formats.lier_ponctuation(
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>{_t(TITRE)}</title>{styles()}</head>"
        f"<body>{''.join(pages)}</body></html>"
    )
