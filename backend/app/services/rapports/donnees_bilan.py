"""Ce que la base doit rendre pour imprimer le bilan patrimonial.

La règle tient en une phrase : **on appelle les services du bloc 9, on ne
recalcule rien.** Ce sont eux que l'écran appelle ; un document qui referait
les additions finirait par contredire la fiche que le client a sous les yeux
au même moment.

Deux calculs seulement vivent ici, parce qu'ils n'existent nulle part côté
serveur et qu'ils sont dans `FicheClient.tsx` :

- **les totaux de patrimoine** (immobilier, financier, professionnel, net),
  miroir des totaux du front ;
- **le passif**, qui n'en est pas exactement le miroir, et le commentaire de
  `_passif` dit pourquoi.
"""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session as SessionSql

from app.models.crm import Personne
from app.models.organisation import Cabinet, Utilisateur
from app.services import (
    bilan_credits,
    bilan_foyer,
    bilan_precaution,
    bilan_retraite,
    bilan_revenus,
    moyens_investissement,
    parametres_bilan,
    parametres_plateforme,
    reglementaire,
    societes_fiche,
)
from app.services.montants import depuis_saisie, est_renseigne
from app.services.noms import nom_famille, prenom_affiche
from app.services.rapports import bilan, formats, mentions
from app.services.horloge import aujourdhui_paris


PREFIXE_BIEN = "bien:"


def rassembler(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    au: date | None = None,
) -> bilan.Donnees:
    """Le bilan d'une personne, résolu et prêt à imprimer.

    `au` est la date d'arrêté ET la date d'édition : un capital restant dû
    vieillit, et deux exemplaires du même bilan tirés à deux heures
    différentes ne doivent pas porter deux chiffres.
    """
    # **L'heure de Paris, pas celle du serveur.** `date.today()`
    # rend le fuseau de la machine, UTC en production : entre minuit heure de
    # Paris et minuit UTC, le bilan patrimonial remis au client porterait la
    # date de la VEILLE - en date d'arrete comme en date d'edition, et jusque
    # dans le nom du fichier telecharge. `services/horloge.py` interdit
    # `date.today()` dans le code metier pour exactement ce motif
    # (`test_bilan_apercu` le garde).
    au = au or aujourdhui_paris()
    # Le bilan RÉSOLU du foyer, jamais la ligne propre : sur un
    # membre non référent, la ligne propre est vide et le document le
    # serait aussi.
    fiche = bilan_foyer.lire_bilan(session, utilisateur, personne)
    cabinet = session.get(Cabinet, personne.cabinet_id) if personne.cabinet_id else None
    parametres = parametres_bilan.fusionner(
        cabinet.parametres_bilan if cabinet else None,
        parametres_plateforme.lire_surcharges(session),
    )
    membres = _membres(session, utilisateur, personne)
    fiche = _etat_civil_des_membres(session, utilisateur, fiche, personne, membres)
    fiche = _ancrer_attributions_genrees(fiche, membres)

    revenus = bilan_revenus.synthese(
        fiche, parametres, [str(membre.personne_id) for membre in membres]
    )
    # La méthode bancaire ajoute les pensions versées aux charges : même
    # lecture que l'écran.
    credits = bilan_credits.synthese(
        fiche,
        {**revenus, "pensions_versees": _somme_des_cases(fiche, "pensionsAlimentaires")},
        parametres, au=au,
    )
    precaution = bilan_precaution.synthese(fiche, parametres, revenus)
    retraite = bilan_retraite.synthese(
        fiche, revenus, parametres,
        membres=[str(membre.personne_id) for membre in membres],
    )
    identite = _identite(session, personne, cabinet, membres, au)
    # QUI détient « en direct » : le membre que l'attribution de la société
    # désigne, pas le premier du foyer.
    societes = reglementaire.synthese_societes(
        fiche, personne, bilan.detenteurs_de(identite)
    )

    return bilan.Donnees(
        identite=identite,
        fiche=fiche,
        parametres=parametres,
        patrimoine=_patrimoine(fiche, credits),
        revenus=revenus,
        credits=credits,
        precaution=precaution,
        retraite=retraite,
        societes=societes,
        objectifs=tuple(bilan_foyer.objectifs_detailles(fiche)),
        capacite_epargne=_capacite_epargne(fiche),
        manques=_manques(fiche, membres),
    )


# --- Qui ------------------------------------------------------------------


def _membres(
    session: SessionSql, utilisateur: Utilisateur | None, personne: Personne
) -> tuple[bilan.Membre, ...]:
    """Le foyer, LE PORTEUR DU BILAN EN TÊTE, comme l'écran
    (`bilan_foyer.membres_porteur_en_tete`).

    C'est l'ordre que `bilan_revenus.titulaire_depuis_attribution` attend :
    il rend `personne1` pour le premier, `personne2` pour le second, et les
    positions héritées du volet commun se lisent contre la ligne de la
    référence, où elles ont été saisies. Placer en tête la personne d'où
    l'on tire le document inverserait, depuis le conjoint, tous les revenus
    et les placements du couple.
    """
    reference = bilan_foyer.resoudre(session, utilisateur, personne)
    return tuple(
        bilan.Membre(personne_id=p.id, nom=p.nom or "", prenom=p.prenom or "", civilite=p.civilite or "")
        for p in bilan_foyer.membres_porteur_en_tete(reference) or [personne]
    )


# Les attributions que l'écran ancre à l'ouverture (`CLES_ATTRIBUTION`,
# `TABLEAUX_ATTRIBUES`, `FicheClient.tsx`).
_CLES_ATTRIBUTION: tuple[str, ...] = (
    "liquiditesAttribution", "societeAttribution", "impotRevenuAttribution",
    "taxeFonciereAttribution", "chargesEmpruntAttribution",
    "loyerChargesAttribution", "pensionsAlimentairesAttribution",
    "autresChargesAttribution", "revenuFiscalReferenceAttribution",
    "ifiMontantAttribution",
)
_TABLEAUX_ATTRIBUES: tuple[str, ...] = (
    "biensImmobiliers", "placementsFinanciers", "creditsEnCours", "societes",
    "prevoyances", "titresAttribues",
)
_CIVILITE_GENREE = {"Monsieur": "M.", "Madame": "Mme"}


def _cible_genree(valeur: Any, membres: tuple[bilan.Membre, ...]) -> Any:
    """La cible d'une attribution genrée ancienne
    (« Monsieur », « Madame ») sur un foyer nommé (deux membres au CRM), même
    règle que l'écran (`cibleAttribution` puis `projeterAttributions`,
    `FicheClient.tsx`) : le SEUL membre de cette civilité au CRM,
    `personne:<id>`. Ambigu (aucun, ou les deux), ou foyer non nommé : la valeur
    reste et se compte au foyer (`bilan_revenus.titulaire_depuis_attribution`),
    comme les revenus de l'écran (`positionDuMembre`) ; on ne devine jamais."""
    cherchee = _CIVILITE_GENREE.get(valeur) if isinstance(valeur, str) else None
    if cherchee is None or len(membres) < 2:
        return valeur
    trouves = [m for m in membres if m.civilite == cherchee]
    return f"{bilan_revenus.PREFIXE_MEMBRE}{trouves[0].personne_id}" if len(trouves) == 1 else valeur


def _ancrer_attributions_genrees(fiche: dict[str, Any], membres: tuple[bilan.Membre, ...]) -> dict[str, Any]:
    """Une fiche ancienne porte « Monsieur » / « Madame ».
    Sur un foyer nommé, l'écran les résout par la civilité du CRM à l'ouverture
    (`projeterAttributions`) : bien, loyer et barre chez Madame. Sans cette
    résolution, le document les compterait au foyer (« Commun »). Résolues ici
    une fois, avant tout calcul, chaque module du document lit la même
    personne que l'écran. Une copie : la fiche stockée ne change pas."""
    copie = dict(fiche)
    for cle in _CLES_ATTRIBUTION:
        if cle in copie:
            copie[cle] = _cible_genree(copie[cle], membres)
    for cle in _TABLEAUX_ATTRIBUES:
        lignes = copie.get(cle)
        if isinstance(lignes, list):
            copie[cle] = [
                {**ligne, "attribution": _cible_genree(ligne.get("attribution"), membres)}
                if isinstance(ligne, dict) and "attribution" in ligne else ligne
                for ligne in lignes
            ]
    return copie


# Les colonnes de la ligne CRM qui comblent un bloc d'état civil encore vide :
# (clé du bloc, colonne de `personne`).
_ETAT_CIVIL_DEPUIS_LE_CRM: tuple[tuple[str, str], ...] = (
    ("nom", "nom"),
    ("prenom", "prenom"),
    ("telephone", "telephone"),
    ("email", "email"),
    ("profession", "profession"),
    # L'entreprise du lead.
    ("employeur", "entreprise"),
    # La civilité, même ordre que `signataire.civilite_de` : la fiche
    # d'abord, la ligne CRM à défaut. Elle accorde « Né(e) le ».
    ("civilite", "civilite"),
)


def _bloc_etat_civil(bloc: Any, ligne_crm: Personne) -> dict[str, Any]:
    """Le bloc d'état civil d'un membre, ce que sa fiche n'a pas encore pris
    à sa ligne CRM.

    La fiche se pré-remplit à l'écran depuis la ligne CRM, mais seulement
    une fois ouverte et enregistrée : une conjointe créée par « Créer un
    contact » avec son téléphone et son e-mail s'imprimerait « Téléphone -
    Courriel - » tant que personne n'a ouvert sa fiche. Ce qui est saisi au
    bilan prime toujours ; la colonne ne
    comble qu'une case vide."""
    bloc = dict(bloc) if isinstance(bloc, dict) else {}
    for cle, colonne in _ETAT_CIVIL_DEPUIS_LE_CRM:
        valeur = getattr(ligne_crm, colonne)
        if valeur and not str(bloc.get(cle) or "").strip():
            bloc[cle] = valeur
    if ligne_crm.date_naissance and not str(bloc.get("dateNaissance") or "").strip():
        bloc["dateNaissance"] = ligne_crm.date_naissance.isoformat()
    return bloc


# L'état civil qu'un membre a pu recevoir sur la fiche de SON CONJOINT
# (« Conjoint saisi sur cette fiche », `FicheClient`) et que le document
# imprime : les champs descriptifs, ni l'identité (la ligne CRM la donne), ni
# le revenu (l'écran le lit sur la ligne du membre seule, `membres_bilan`).
#
# LES FAITS LCB-FT EN SONT AUSSI : la
# résidence fiscale, la pièce d'identité et la PPE du conjoint se saisissent
# sur cette même carte, et le rapport LCB-FT comme le déclenchement de son
# contrôle lisent ce bloc (`etats_civils_vus_de`). Sans eux, le rapport du
# second membre dirait « non renseignée » ce que la fiche du foyer porte.
# Le bilan n'en imprime aucun : rien ne change sur le document.
_ETAT_CIVIL_SAISI_CHEZ_LE_CONJOINT: tuple[str, ...] = (
    "lieuNaissance",
    "nationalite",
    "profession",
    "statutPro",
    "employeur",
    "secteurActivite",
    "niveauEtudes",
    "assurancesDetenues",
    "telephone",
    "email",
    "residenceFiscale",
    "pieceIdentite",
    "numPiece",
)


def _completer_depuis_le_conjoint(
    bloc: dict[str, Any], saisi_chez_le_conjoint: Any, membre: Personne
) -> dict[str, Any]:
    """Les cases encore vides du bloc d'un membre, comblées par le bloc que
    son conjoint porte à son nom (la fiche de l'un montre et laisse modifier
    le lieu de naissance, l'employeur et le niveau d'études de l'autre ; sans
    ce complément, le bilan imprimerait des tirets).

    SA fiche prime toujours. Le bloc ne comble que s'il nomme ce membre (même
    prénom) : une saisie d'avant le rattachement peut décrire quelqu'un
    d'autre, et lui prêter son état civil serait pire qu'un tiret."""
    if not isinstance(saisi_chez_le_conjoint, dict):
        return bloc
    prenom_saisi = str(saisi_chez_le_conjoint.get("prenom") or "").strip().casefold()
    if not prenom_saisi or prenom_saisi != (membre.prenom or "").strip().casefold():
        return bloc
    bloc = dict(bloc)
    for cle in _ETAT_CIVIL_SAISI_CHEZ_LE_CONJOINT:
        valeur = saisi_chez_le_conjoint.get(cle)
        if valeur and not str(bloc.get(cle) or "").strip():
            bloc[cle] = valeur
    # La PPE est un booléen à `false` avant toute saisie : une case décochée
    # sur sa fiche ne dit pas « non » (`lcbft_declenchement.prefill_client`),
    # elle ne masque donc pas la PPE cochée à son nom chez le conjoint.
    if saisi_chez_le_conjoint.get("ppe") is True:
        bloc["ppe"] = True
    return bloc


def _etat_civil_des_membres(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    fiche: dict[str, Any],
    personne: Personne,
    membres: tuple[bilan.Membre, ...],
) -> dict[str, Any]:
    """Les deux blocs d'état civil du document, CHACUN DEPUIS SA FICHE, dans
    l'ordre des membres (le porteur du bilan en tête, `_membres`).

    Lire les deux blocs de la fiche OUVERTE ne suffit pas : le premier est
    bien celui de la personne, mais le second (« Personne 2 ») n'est plus
    saisi quand le conjoint a sa propre fiche. Depuis l'un, le bloc de
    l'autre serait vide, et depuis l'autre le foyer perdrait le revenu du
    premier (« Revenus nets du foyer 0 € », capacité d'épargne négative),
    son `revenuAnnuel` vivant dans SON état civil.

    Sur un foyer, le bloc de chaque membre est donc le premier bloc de SA
    fiche, lu par le même chemin que l'écran (`lire_bilan`) : les revenus
    déclarés (plus projetés par `bilan_revenus`),
    l'identité et les coordonnées
    sont les mêmes des deux portes, et ce sont ceux que `membres_bilan` sert
    à l'écran (`_revenu_annuel`, routeur de la fiche). Ses cases vides se
    comblent par sa ligne CRM, puis par ce que son conjoint a saisi à son nom
    (`_completer_depuis_le_conjoint`). Hors foyer, le bloc « Personne 2 »
    reste celui du bilan : c'est le cas « marié, conjoint pas au CRM ».

    La famille (situation, régime, enfants) reste personnelle au stockage
    (`bilan_foyer`) ; le document imprime celle du porteur, sinon celle de
    l'autre membre (`_FAMILLE_DU_FOYER`)."""
    fiche = dict(fiche)
    if len(membres) < 2:
        fiche["personne1"] = _bloc_etat_civil(fiche.get("personne1"), personne)
        return fiche
    rangs = []
    for membre in membres[:2]:
        if membre.personne_id == personne.id:
            rangs.append((personne, fiche))
            continue
        ligne_crm = session.get(Personne, membre.personne_id)
        if ligne_crm is None:
            # Membre disparu entre deux lectures : le document retombe sur
            # la personne seule, son bloc toujours comblé par sa ligne CRM.
            fiche["personne1"] = _bloc_etat_civil(fiche.get("personne1"), personne)
            return fiche
        rangs.append((ligne_crm, bilan_foyer.lire_bilan(session, utilisateur, ligne_crm)))
    # Tous les blocs se calculent AVANT d'être posés : la fiche de la
    # personne ouverte est l'une des deux lues.
    blocs = [
        _completer_depuis_le_conjoint(
            _bloc_etat_civil(sa_fiche.get("personne1"), ligne_crm),
            rangs[1 - rang][1].get("personne2"),
            ligne_crm,
        )
        for rang, (ligne_crm, sa_fiche) in enumerate(rangs)
    ]
    fiche["personne1"], fiche["personne2"] = blocs
    # LA FAMILLE DU COUPLE, la même des deux portes : elle reste PERSONNELLE
    # au stockage (`bilan_foyer`), mais le document est celui du foyer, signé
    # par les deux. Sinon, depuis le conjoint, il imprimerait « Situation
    # matrimoniale - / Enfants - » quand celui du porteur dit « Marié(e) »,
    # deux enfants.
    # Ce que le porteur a saisi, sinon ce que l'autre membre a saisi.
    for cle in _FAMILLE_DU_FOYER:
        fiche[cle] = next(
            (sa_fiche[cle] for _, sa_fiche in rangs if _renseigne(sa_fiche.get(cle))),
            fiche.get(cle),
        )
    return fiche


def etats_civils_vus_de(
    session: SessionSql,
    utilisateur: Utilisateur | None,
    personne: Personne,
    fiche: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(SON bloc d'état civil, celui de son conjoint), lus par la règle du
    bilan du couple (`_etat_civil_des_membres`) : la même des deux portes.

    Le rapport LCB-FT et le déclenchement de son contrôle ne lisent pas
    `personne1` du bilan quelle que soit la personne : sur un foyer, le
    second membre y lirait sa propre fiche, vide quand son état civil est
    saisi chez le porteur (« Nationalité non renseignée » sur le rapport,
    `prefill: {}` sur le contrôle, alors que le bilan imprime tout). Une
    seule lecture par membre, celle du document du foyer.

    `fiche` : le bilan de la personne déjà lu (`lire_bilan`), pour ne pas le
    relire. Hors foyer, le conjoint est le bloc « Personne 2 » de la fiche."""
    if fiche is None:
        fiche = bilan_foyer.lire_bilan(session, utilisateur, personne)
    membres = _membres(session, utilisateur, personne)
    rangs = [membre.personne_id for membre in membres[:2]]
    if len(membres) >= 2 and personne.id not in rangs:
        # Troisième membre visible : le document ne le nomme pas, il garde
        # ses deux blocs, le sien comblé par sa ligne CRM.
        conjoint = fiche.get("personne2")
        return (
            _bloc_etat_civil(fiche.get("personne1"), personne),
            conjoint if isinstance(conjoint, dict) else {},
        )
    blocs = _etat_civil_des_membres(session, utilisateur, fiche, personne, membres)
    sien, conjoint = blocs.get("personne1"), blocs.get("personne2")
    if len(membres) >= 2 and rangs[1] == personne.id:
        sien, conjoint = conjoint, sien
    return (
        sien if isinstance(sien, dict) else {},
        conjoint if isinstance(conjoint, dict) else {},
    )


#: Les clés de la situation familiale que le bilan d'un couple imprime.
_FAMILLE_DU_FOYER: tuple[str, ...] = (
    "situationMatrimoniale",
    "regimeMatrimonial",
    "enfants",
    "personnesACharge",
)


def _renseigne(valeur: Any) -> bool:
    if isinstance(valeur, (list, dict)):
        return bool(valeur)
    return bool(str(valeur or "").strip())


def _identite(
    session: SessionSql,
    personne: Personne,
    cabinet: Cabinet | None,
    membres: tuple[bilan.Membre, ...],
    au: date,
) -> bilan.Identite:
    conseiller = (
        session.get(Utilisateur, personne.conseiller_id)
        if personne.conseiller_id
        else None
    )
    return bilan.Identite(
        foyer=_libelle_foyer(membres),
        membres=membres,
        conseiller=(
            f"{conseiller.prenom or ''} {(conseiller.nom or '').upper()}".strip()
            if conseiller
            else ""
        ),
        cabinet=reglementaire.nom_usage_cabinet(cabinet),
        date_edition=au,
        mentions_cabinet=mentions.ligne_reglementaire(mentions.depuis_cabinet(cabinet)),
        adresse_cabinet=mentions.depuis_cabinet(cabinet).adresse,
    )


def _libelle_foyer(membres: tuple[bilan.Membre, ...]) -> str:
    """« Géraldine et Pierre VASSEUR » quand le nom est le même, les deux noms
    complets sinon. La règle vit dans `societes_fiche.libelle_foyer` : la
    racine « foyer » du schéma de détention nomme le foyer
    comme la couverture."""
    return societes_fiche.libelle_foyer([(m.prenom, m.nom) for m in membres])


# --- Combien --------------------------------------------------------------


def _somme_des_cases(fiche: dict[str, Any], champ: str) -> float:
    """Les trois cases d'un montant : la commune et celle de chaque
    membre. Lire le scalaire seul ne rendrait plus que la part commune."""
    return sum(
        depuis_saisie(fiche.get(cle)) for cle in bilan_foyer.cases_du_montant(champ)
    )


def _quote_part_societe(societe: dict[str, Any]) -> float:
    """La valorisation pondérée par la part détenue, comme
    `quotePartSociete` du front. Une part hors ]0 ; 100] laisse la
    valorisation entière : c'est une saisie qu'on ne sait pas interpréter,
    pas une raison de réduire le patrimoine."""
    valorisation = depuis_saisie(societe.get("valorisation"))
    # LA PART DÉTENUE EN DIRECT, ELLE SEULE : les niveaux ne s'additionnent
    # pas. Ce que le foyer détient VIA une holding est déjà dans la
    # valorisation de cette holding : le compter encore ici additionnerait la
    # holding et ses filiales. Une société détenue seulement par une holding
    # ne pèse donc rien de plus ; un lien direct sans pourcentage saisi vaut
    # la société entière.
    part = societes_fiche.part_directe(societe)
    if part is None:
        return 0.0
    # Une société RATTACHÉE (`societeFicheId`) porte la valorisation de toute
    # la société, celle d'associés compris : sans part dite, on ne la lui
    # prête pas entière.
    if not part and societe.get("societeFicheId"):
        return 0.0
    if part <= 0 or part > 100:
        return valorisation
    return valorisation * part / 100.0


def titres_attribues(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    """Les AGA et BSPCE saisis au patrimoine personnel.
    Ils comptent dans les titres de sociétés pour leur valeur estimée, comme
    `titresAttribues` à l'écran (`totalSocietes`, `FicheClient.tsx`)."""
    return [
        titre for titre in (fiche.get("titresAttribues") or [])
        if isinstance(titre, dict)
    ]


def _biens(fiche: dict[str, Any]) -> list[dict[str, Any]]:
    return [b for b in (fiche.get("biensImmobiliers") or []) if isinstance(b, dict)]


def biens_finances_par_le_bloc(
    fiche: dict[str, Any], credits: dict[str, Any]
) -> set[str]:
    """Les biens (`bien:<rang>` dans `_biens`) dont la dette se lit au bloc
    crédits, leur case `creditRestant` ignorée (`_passif`) : un même prêt,
    un seul montant."""
    return {
        credit.get("bien_id")
        for credit, ligne in zip(
            bilan_credits.credits_du_bilan(fiche), credits["lignes"], strict=True
        )
        if credit.get("bien_id")
        and (
            ligne["capital_restant_du_force"]
            or ligne["capital_restant_du_calcule"] is not None
        )
    }


def _passif(fiche: dict[str, Any], credits: dict[str, Any]) -> float:
    """Le passif du foyer, sans compter deux fois la même dette.

    Deux endroits portent une dette immobilière :

    - le BLOC CRÉDITS (9.1), tenu à jour, qui recalcule le capital restant dû
      depuis le capital initial, le taux et la date - c'est lui qui fait foi ;
    - le champ `creditRestant` d'un BIEN, forme d'avant le bloc, que le front
      propose justement de rattacher à un crédit (« biens dont le crédit
      n'est PAS dans le bloc », `FicheClient.tsx`).

    La règle suit ce rattachement : un bien dont un crédit porte le `bien_id`
    a sa dette dans le bloc, sa case est ignorée. Un bien dont aucun crédit
    ne parle garde la sienne, sinon une fiche remplie à l'ancienne sortirait
    un patrimoine net gonflé de toute sa dette.

    Même règle à l'écran (`patrimoineNet`, FicheClient.tsx), crédits du bloc compris.
    """
    # UN CRÉDIT QUI NE CONNAÎT PAS SON CAPITAL RESTANT DÛ NE FINANCE RIEN.
    # Rattaché à la maison mais sans date de déblocage, il compterait 0 au
    # passif ET éteindrait la dette saisie sur le bien : le patrimoine net
    # gagnerait la dette entière tant que la date manque. Le bien n'est
    # financé par le bloc que si l'un des
    # crédits qui le désignent connaît son capital restant dû, saisi ou
    # calculable (capital, durée, taux et date de déblocage lisible). Même
    # règle à l'écran (`passifDuBilan`, `frontend/src/lib/bilan-credits.ts`).
    finances = biens_finances_par_le_bloc(fiche, credits)
    orphelines = sum(
        depuis_saisie(bien.get("creditRestant"))
        for rang, bien in enumerate(_biens(fiche))
        if f"{PREFIXE_BIEN}{rang}" not in finances
    )
    return float(credits["passif_total"]) + orphelines


def _patrimoine(fiche: dict[str, Any], credits: dict[str, Any]) -> bilan.Patrimoine:
    # Une valeur négative, un tiret sur sa ligne, ne se retranche pas.
    immobilier = sum(bilan_precaution.valeur_d_actif(bien.get("valeur")) for bien in _biens(fiche))
    # La définition unique, la même qu'à l'écran : placements alternatifs
    # compris ; ils n'ont pas de poche à part.
    financier = bilan_precaution.patrimoine_financier(fiche)
    professionnel = sum(
        _quote_part_societe(societe)
        for societe in (fiche.get("societes") or [])
        if isinstance(societe, dict)
    ) + sum(bilan_precaution.valeur_d_actif(titre.get("valeur")) for titre in titres_attribues(fiche))
    passif = _passif(fiche, credits)

    # L'anneau montre le patrimoine BRUT par famille : y porter le net
    # ferait une part négative quand la dette dépasse le bien, ce qu'un
    # anneau ne sait pas dessiner. Le passif se lit en chiffre à côté.
    poches = tuple(
        bilan.Poche(libelle=libelle, montant=montant)
        for libelle, montant in (
            ("Immobilier", immobilier),
            # Le nom de l'écran.
            ("Patrimoine financier", financier),
            ("Titres de sociétés", professionnel),
        )
        if montant > 0
    )
    # RIEN DE SAISI N'EST PAS ZÉRO : une fiche vide affiche « - » dans ses
    # tuiles, son bilan ne doit pas imprimer « Patrimoine net 0 € ». Même
    # règle que `bilanRempli.net` de l'écran
    # (`FicheClient.tsx`), crédits du bloc 9.1 compris.
    renseigne = bool(
        _biens(fiche)
        or fiche.get("placementsFinanciers")
        or any(
            est_renseigne(fiche.get(cle))
            for cle in bilan_foyer.cases_du_montant("liquidites")
        )
        or fiche.get("societes")
        or titres_attribues(fiche)
        or bilan_credits.credits_du_bilan(fiche)
    )
    return bilan.Patrimoine(
        immobilier=immobilier,
        financier=financier,
        professionnel=professionnel,
        passif=passif,
        net=immobilier + financier + professionnel - passif,
        poches=poches,
        renseigne=renseigne,
        # Les disponibilités sont tout le bloc « Disponibilités bancaires » (comptes ET
        # livrets), comme le sous-total de l'écran (`bilan-patrimoine.ts`) ; sinon un
        # Livret A ajouté resterait hors du « dont disponibilités ».
        liquidites=_somme_des_cases(fiche, "liquidites") + sum(
            depuis_saisie(placement.get("encours"))
            for placement in (fiche.get("placementsFinanciers") or [])
            if isinstance(placement, dict) and bilan_precaution.bloc_du_placement(placement) == "disponibilites"
        ),
    )


def _capacite_epargne(fiche: dict[str, Any]) -> float | None:
    """Ce que le foyer peut mettre de côté chaque année : la capacité
    DÉFINIE AVEC LE CLIENT (« Capacité d'épargne mensuelle », trois cases),
    pas calculée, multipliée par douze.

    Une seule capacité par document : sinon la synthèse du bilan imprimerait
    la capacité définie, et d'autres sections la soustraction revenus moins
    charges moins crédits, deux chiffres pour une même question.

    **Nul quand aucune case n'est renseignée** ; « 0 » est une réponse
    et s'imprime « 0 € ». Le Total foyer de l'écran, saisi à la main sinon
    Monsieur + Madame
    (`moyens_investissement`)."""
    mensuelle = moyens_investissement.capacite_mensuelle_du_foyer(fiche)
    return None if mensuelle is None else 12 * mensuelle


# --- Ce qui manque --------------------------------------------------------

# L'ordre est celui du rendez-vous : on ne fait pas remonter une clause
# bénéficiaire avant de savoir ce que le client gagne.
# Ni les revenus ni les charges ne manquent : une personne sans revenu saisi
# n'a pas de revenu, et la complétude de l'écran (`lib/completude-bilan.ts`)
# ne les exige pas. Un bloc d'actifs vide vaut « rien à déclarer » : le
# patrimoine financier et l'immobilier ne manquent pas, comme à l'écran.
_ATTENDUS: tuple[tuple[str, str], ...] = (
    ("objectifs", "Objectifs du client"),
)


# L'état civil que tout membre imprimé doit porter : sinon « Le bilan est
# complet » sortirait avec, pour la conjointe, « Né(e) le - / Nationalité - ».
# Profession et employeur restent libres :
# un retraité ou un indépendant n'en a pas toujours.
_ETAT_CIVIL_ATTENDU: tuple[str, ...] = ("dateNaissance", "nationalite")


def _etat_civil_a_completer(
    fiche: dict[str, Any], membres: tuple[bilan.Membre, ...]
) -> bilan.Manque | None:
    """Les membres dont le bloc d'état civil est incomplet, LES MÊMES que
    ceux que le document imprime (`bilan._section_etat_civil`) : le
    porteur, puis le conjoint du foyer ou celui saisi sur la fiche."""
    personne2 = fiche.get("personne2") or {}
    blocs = [(fiche.get("personne1") or {}, membres[0] if membres else None)]
    if len(membres) > 1 or personne2.get("nom"):
        blocs.append((personne2, membres[1] if len(membres) > 1 else None))
    incomplets = []
    for bloc, membre in blocs:
        if all(str(bloc.get(cle) or "").strip() for cle in _ETAT_CIVIL_ATTENDU):
            continue
        nom = membre.affichage if membre else " ".join(
            part for part in (
                prenom_affiche(str(bloc.get("prenom") or "")),
                nom_famille(str(bloc.get("nom") or "")),
            ) if part
        )
        incomplets.append(formats.de(nom) if nom else "du client")
    if not incomplets:
        return None
    return bilan.Manque(cle="etat_civil", libelle=f"État civil {' et '.join(incomplets)}")


def _manques(
    fiche: dict[str, Any],
    membres: tuple[bilan.Membre, ...] = (),
) -> tuple[bilan.Manque, ...]:
    """Ce que le bilan n'a pas encore, nommé comme l'écran le nomme.

    **Ne sort jamais sur le document signé** : c'est l'aperçu de travail du
    conseiller qui le pose. Il se
    calcule ici parce que c'est ici qu'on tient la fiche entière.

    « Vide » se lit sur la SAISIE, pas sur un total à zéro (même doctrine
    que la base client). Un bloc d'actifs vide ne manque pas.
    """
    rempli = {
        "objectifs": bool(bilan_foyer.objectifs_du_bilan(fiche)),
    }
    etat_civil = _etat_civil_a_completer(fiche, membres)
    return ((etat_civil,) if etat_civil else ()) + tuple(
        bilan.Manque(cle=cle, libelle=libelle)
        for cle, libelle in _ATTENDUS
        if not rempli[cle]
    )
