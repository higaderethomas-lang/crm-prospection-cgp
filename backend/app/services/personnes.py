"""Périmètre de visibilité, filtres d'équipe et cabinet de rattachement.
Toute requête sur `personne` passe par ici.
"""

import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by
from sqlalchemy.orm import Session as SessionSql, aliased
from sqlalchemy.sql import Select

from app.auth import (
    ECRITURE_DU_DOSSIER_EN_COURS,
    MESSAGE_ECRITURE_DOSSIER,
    ROLES_QUI_ECRIVENT_LE_CABINET,
    cabinets_visibles,
)
from app.erreurs import ErreurApi, introuvable
from app.models.crm import Personne
from app.models.organisation import (
    Cabinet,
    Reseau,
    Utilisateur,
    UtilisateurCabinet,
    porte_la_conformite,
)
from app.services.horloge import heure_paris_sql
from app.services.noms import nom_famille, prenom_affiche

# Alias dédié : `personne.conseiller_id` et d'autres colonnes pointent vers
# `utilisateur`, une jointure nommée évite l'ambiguïté quand elles cohabitent.
Conseiller = aliased(Utilisateur, name="conseiller")

def _prenom_affiche_sql(prenom: sa.ColumnElement) -> sa.ColumnElement:
    """`prenom_affiche` en SQL. Pas `initcap` : Postgres y coupe sur toute
    ponctuation (« a.b » -> « A.B »), le front sur l'espace, le tiret et
    l'apostrophe seulement. Chaque partie ou séparateur est relu dans
    l'ordre et recollé, blancs multiples ramenés à une espace. Un prénom nul
    reste nul (aucune partie, `string_agg` rend NULL) ; un prénom vide reste
    vide."""
    prenom = sa.func.regexp_replace(_rogne(prenom), r"\s+", " ", "g", type_=sa.Text)
    parties = (
        sa.func.regexp_matches(prenom, "[^ '’-]+|[ '’-]", "g")
        .table_valued(sa.column("partie", ARRAY(sa.Text)), with_ordinality="rang")
        .render_derived()
    )
    partie = parties.c.partie[1]
    recollee = sa.func.upper(sa.func.left(partie, 1), type_=sa.Text) + sa.func.lower(
        sa.func.substr(partie, 2), type_=sa.Text
    )
    agregat = sa.select(
        sa.func.string_agg(recollee, aggregate_order_by(sa.literal(""), parties.c.rang))
    ).scalar_subquery()
    return sa.func.coalesce(agregat, prenom, type_=sa.Text)


def _rogne(texte: sa.ColumnElement) -> sa.ColumnElement:
    """Rognage de tout blanc de bord, comme `str.strip()` et `trim()` du
    front : `btrim` n'ôte que l'espace."""
    return sa.func.regexp_replace(texte, r"^\s+|\s+$", "", "g", type_=sa.Text)


def _nom_famille_sql(nom: sa.ColumnElement) -> sa.ColumnElement:
    """`nom_famille` en SQL : capitales, blancs ramenés à une espace,
    particule de tête (de, d', du, des) en minuscules s'il y a un mot
    après. Un nom nul reste nul."""
    valeur = sa.func.regexp_replace(_rogne(nom), r"\s+", " ", "g", type_=sa.Text)
    particule = sa.func.substring(
        valeur, r"(?i)^(?:de|du|des) (?=\S)|^d['’](?=\S)", type_=sa.Text
    )
    avec_particule = sa.func.lower(particule, type_=sa.Text) + sa.func.upper(
        sa.func.substr(valeur, sa.func.length(particule) + 1), type_=sa.Text
    )
    return sa.func.coalesce(avec_particule, sa.func.upper(valeur), type_=sa.Text)


def nom_affichage(prenom: sa.ColumnElement, nom: sa.ColumnElement) -> sa.ColumnElement:
    """Nom d'utilisateur dénormalisé "Prénom NOM", famille en majuscules
    et prénom capitalisé (cf. frontend noms.ts) : appliqué à la source parce que le
    front reçoit la chaîne jointe et ne peut pas y retrouver la frontière
    prénom/nom (prénoms et noms composés)."""
    return _prenom_affiche_sql(prenom) + " " + _nom_famille_sql(nom)


def nom_affichage_py(prenom: str | None, nom: str | None) -> str:
    """Pendant Python de `nom_affichage`, pour les réponses de création qui
    tiennent l'utilisateur en main plutôt qu'une jointure."""
    return f"{prenom_affiche(prenom)} {nom_famille(nom)}".strip()


CONSEILLER_NOM = nom_affichage(Conseiller.prenom, Conseiller.nom).label(
    "conseiller_nom"
)


def joindre_conseiller(requete: Select) -> Select:
    """Jointure externe (le conseiller est nullable) qui rend `CONSEILLER_NOM`
    utilisable en sélection comme en tri."""
    return requete.outerjoin(Conseiller, Personne.conseiller_id == Conseiller.id)


def non_archivee() -> sa.ColumnElement[bool]:
    """Une fiche active : ni supprimée, ni archivée par la suppression.
    Une fiche archivée portait des traces
    opposables : elle reste en base, hors de tout outil du conseiller.

    Posé par le périmètre (`restreindre_aux_cabinets`,
    `restreindre_au_perimetre`) sur TOUTE requête qui le traverse, donc sur
    toute liste, recherche ou ouverture par identifiant (404). Les requêtes
    hors périmètre (passages de nuit, pot commun) le posent elles-mêmes.
    Les tableaux de CA et d'historique le lèvent (`avec_archivees=True`) :
    une affaire signée reste comptée.

    Raccourci : ni désarchivage ni purge automatique à cinq ans. Évolution
    possible : un écran de conformité qui liste les archivées et les purge échues."""
    return Personne.archivee_le.is_(None)


def restreindre_aux_cabinets(
    requete: Select,
    cabinets: list[uuid.UUID] | None,
    conseiller_id: uuid.UUID | None = None,
    *,
    avec_archivees: bool = False,
) -> Select:
    """Le `where` du périmètre, quand l'appelant tient DÉJÀ la liste des
    cabinets visibles. `None` = aucune restriction. Les fiches
    archivées en sont exclues (`non_archivee`), sauf `avec_archivees`.

    Une seule raison d'appeler celle-ci plutôt que `restreindre_au_perimetre` :
    `cabinets_visibles` coûte une requête, et un écran qui borne plusieurs
    sous-requêtes du même appel la paierait autant de fois (Base client :
    population, clés de recherche, résolution du bilan de foyer). Le `where`
    reste écrit ici, à un seul endroit.

    `conseiller_id` **resserre au portefeuille d'une personne**
    et se cumule avec les cabinets. Le passer est le geste des appelants qui
    tiennent déjà leur périmètre : `perimetre_personnes` le calcule pour eux.
    """
    if not avec_archivees:
        requete = requete.where(non_archivee())
    if cabinets is not None:
        requete = requete.where(Personne.cabinet_id.in_(cabinets))
    if conseiller_id is not None:
        # **Le sien, ET ce qui n'est à personne.** Un lead qui entre n'a pas
        # encore de conseiller : le borner au seul portefeuille le rendrait
        # invisible de tout le monde, et le pipe de prospection travaille
        # justement sur ces lignes-là. Sans cette exception,
        # `POST /prospects` rendait 404 sur la personne qu'il venait de créer.
        requete = requete.where(
            sa.or_(
                Personne.conseiller_id == conseiller_id,
                Personne.conseiller_id.is_(None),
            )
        )
    return requete


def conseiller_impose(
    session: SessionSql, utilisateur: Utilisateur
) -> uuid.UUID | None:
    """L'identifiant auquel un utilisateur est borné dans SON cabinet, ou nul
    s'il voit tout le périmètre que `cabinets_visibles` lui rend.

    **Le cabinet n'est pas la maille de la confidentialité, le portefeuille
    l'est** : le conseiller voit ses clients à lui, le cabinet voit tous les
    clients du cabinet. Un CGP ne montre pas son
    portefeuille à son confrère de bureau ; c'est le fond du métier, pas un
    réglage d'écran.

    La hiérarchie était **déjà tout entière dans le modèle**, elle n'était
    simplement pas lue :

    - `admin_groupe` : tout le groupe ;
    - `responsable_reseau` : les cabinets de son réseau, tous conseillers
      confondus - c'est le « référent » ;
    - rattaché autrement que comme `conseiller` (**titulaire**, `assistante`,
      `responsable_conformite`), ou conseiller qui cumule la conformité
      (drapeau du rattachement) : tout son cabinet en LECTURE ; en écriture,
      le périmètre se lit cabinet par cabinet (`perimetre_d_ecriture`), et
      la conformité n'y ouvre rien. Le titulaire est le patron, l'assistante
      monte ses dossiers ;
    - `conseiller` : **ses seuls clients**.

    **Le titulaire se lit sur le rattachement**, plus sur
    `cabinet.titulaire_id` : la copie n'est qu'alignée sur lui. Lue seule,
    elle pouvait donner tout le cabinet à un utilisateur qui n'était que
    conseiller dans les réglages du même cabinet.

    Un utilisateur titulaire d'un cabinet et conseiller dans un autre voit donc
    tout le premier : le cas est rare mais il se tranche du bon côté, celui du
    droit le plus large que son rôle lui donne quelque part.
    """
    if utilisateur.role_global in ("admin_groupe", "responsable_reseau"):
        return None
    rattachements = session.execute(
        sa.select(
            UtilisateurCabinet.role, porte_la_conformite().label("conformite")
        ).where(UtilisateurCabinet.utilisateur_id == utilisateur.id)
    ).all()
    roles = {r.role for r in rattachements}
    # Un rôle qui ouvre le cabinet suffit : on ne cumule pas les restrictions.
    # Le cumul `responsable_conformite` d'un rattachement l'ouvre comme le
    # rôle du même nom (sinon un conseiller qui cumule la conformité ne
    # verrait rien du cabinet).
    if roles - {"conseiller"} or any(r.conformite for r in rattachements):
        return None
    return utilisateur.id


def perimetre_personnes(
    session: SessionSql, utilisateur: Utilisateur
) -> tuple[list[uuid.UUID] | None, uuid.UUID | None]:
    """Le périmètre complet d'un utilisateur : ses cabinets, et le conseiller
    auquel il est borné dedans. À passer tel quel à `restreindre_aux_cabinets`.

    Les deux se calculent ensemble parce qu'ils se lisent ensemble : borner aux
    cabinets sans borner au portefeuille laisse voir les clients des confrères,
    ce qu'un CGP ne doit jamais pouvoir faire.

    Sous une écriture gardée, le couple ne sait pas dire « tout B, et mon
    portefeuille dans A » : il rend alors un périmètre PLUS ÉTROIT ou égal
    au périmètre d'écriture exact (les cabinets écrits, bornés au
    portefeuille dès qu'un seul ne s'écrit pas en entier). L'exact est
    `restreindre_au_perimetre`, que les écritures appellent.
    """
    if session.info.get(ECRITURE_DU_DOSSIER_EN_COURS):
        entiers, portefeuille = perimetre_d_ecriture(session, utilisateur)
        if entiers is None:
            return None, None
        return entiers + portefeuille, utilisateur.id if portefeuille else None
    return (
        cabinets_visibles(session, utilisateur),
        conseiller_impose(session, utilisateur),
    )


def perimetre_d_ecriture(
    session: SessionSql, utilisateur: Utilisateur
) -> tuple[list[uuid.UUID] | None, list[uuid.UUID]]:
    """Ce que l'utilisateur ÉCRIT, cabinet par cabinet : les cabinets écrits en entier (`None` : sans restriction),
    et ceux où il n'écrit que son portefeuille et les non attribués.

    **Le droit se lit sur le rattachement au cabinet du dossier**, jamais
    sur l'utilisateur entier : responsable conformité du cabinet A et
    titulaire du cabinet B, il écrivait tout A, parce que le seul rôle de B
    levait la borne partout. Par cabinet :

    - titulaire ou assistante (`ROLES_QUI_ECRIVENT_LE_CABINET`) : entier ;
    - conseiller, cumul conformité ou non : son portefeuille ;
    - responsable conformité sans autre rôle : rien.

    Un rôle groupe écrit ce qu'il voit (`cabinets_visibles`), inchangé."""
    if utilisateur.role_global is not None:
        return cabinets_visibles(session, utilisateur), []
    rattachements = session.execute(
        sa.select(UtilisateurCabinet.cabinet_id, UtilisateurCabinet.role).where(
            UtilisateurCabinet.utilisateur_id == utilisateur.id
        )
    ).all()
    entiers = [r.cabinet_id for r in rattachements if r.role in ROLES_QUI_ECRIVENT_LE_CABINET]
    portefeuille = [r.cabinet_id for r in rattachements if r.role == "conseiller"]
    return entiers, portefeuille


def condition_d_ecriture(
    session: SessionSql, utilisateur: Utilisateur
) -> sa.ColumnElement[bool]:
    """Le `where` du périmètre d'écriture sur `personne` : l'unique
    traduction de `perimetre_d_ecriture`, pour la garde des écritures
    (`restreindre_au_perimetre`) comme pour le signal servi à l'écran
    (`personne_ecrivable`). Deux copies finiraient par dire deux choses."""
    entiers, portefeuille = perimetre_d_ecriture(session, utilisateur)
    if entiers is None:
        return sa.true()
    return sa.or_(
        Personne.cabinet_id.in_(entiers),
        sa.and_(
            Personne.cabinet_id.in_(portefeuille),
            sa.or_(
                Personne.conseiller_id == utilisateur.id,
                Personne.conseiller_id.is_(None),
            ),
        ),
    )


def restreindre_au_perimetre(
    session: SessionSql,
    requete: Select,
    utilisateur: Utilisateur,
    *,
    avec_archivees: bool = False,
) -> Select:
    """Borne une requête sur `personne` au périmètre de l'utilisateur. Hors
    périmètre, la ligne n'existe pas : l'appelant renverra 404, jamais 403.

    Sous une écriture gardée (`auth.ecriture_du_dossier`), c'est le
    périmètre d'ÉCRITURE, cabinet par cabinet (`condition_d_ecriture`).

    Une fiche archivée est hors périmètre (`non_archivee`) ;
    `avec_archivees` la garde, pour les seuls tableaux de CA et
    d'historique."""
    if session.info.get(ECRITURE_DU_DOSSIER_EN_COURS):
        requete = requete.where(condition_d_ecriture(session, utilisateur))
        return requete if avec_archivees else requete.where(non_archivee())
    cabinets, conseiller = perimetre_personnes(session, utilisateur)
    return restreindre_aux_cabinets(
        requete, cabinets, conseiller, avec_archivees=avec_archivees
    )


def personne_ecrivable(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> bool:
    """Le serveur accepterait-il d'écrire le dossier de CETTE personne ? Le
    `where` même de la garde (`condition_d_ecriture`), qui couvre aussi la
    capacité de `auth.ecrit_les_dossiers` : un rattachement qui n'écrit
    rien n'y laisse passer aucune ligne. Servi sur les fiches
    (`peut_ecrire`) : un conseiller qui lit le
    dossier d'un confrère n'y voit plus de boutons qui échouent en 404."""
    return (
        session.execute(
            sa.select(Personne.id).where(
                Personne.id == personne_id, condition_d_ecriture(session, utilisateur)
            )
        ).first()
        is not None
    )


def peut_figer_lcbft(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> bool:
    """Qui fige un contrôle LCB-FT ou statue une correspondance de gel :
    qui peut ÉCRIRE
    ce dossier (`personne_ecrivable`, la condition de la garde des
    écritures), ou qui porte la conformité (rôle ou cumul) SUR LE CABINET DU
    DOSSIER, la conformité faisant le LCB-FT. Servi tel quel à l'écran
    (`peut_controler_lcbft`) : il n'offre le geste qu'à qui le serveur
    l'accepte."""
    if personne_ecrivable(session, utilisateur, personne.id):
        return True
    return session.execute(
        sa.select(UtilisateurCabinet.utilisateur_id).where(
            UtilisateurCabinet.utilisateur_id == utilisateur.id,
            UtilisateurCabinet.cabinet_id == personne.cabinet_id,
            porte_la_conformite(),
        )
    ).first() is not None


def exiger_le_droit_de_figer_lcbft(
    session: SessionSql, utilisateur: Utilisateur, personne: Personne
) -> None:
    """`peut_figer_lcbft`, en garde : tout autre lecteur (conseiller qui lit
    son cabinet en entier parce qu'il est titulaire ou conformité ailleurs)
    reçoit le 404 des autres écritures. La lecture seule laissait figer un
    contrôle, ou lever un gel, sur le dossier d'un confrère."""
    if not peut_figer_lcbft(session, utilisateur, personne):
        raise introuvable("Personne introuvable.")


def colonne_peut_ecrire(
    session: SessionSql, utilisateur: Utilisateur
) -> sa.ColumnElement[bool]:
    """`personne_ecrivable` en colonne, pour les listes du CRM (leads,
    prospects, kanban, clients) : le même `where`
    que la garde, évalué ligne à ligne dans la requête de la liste, sans une
    lecture par ligne. Le responsable conformité qui cumule un portefeuille
    lit tout le cabinet ; ses gestes de ligne ne valent que là où il écrit."""
    return sa.case(
        (condition_d_ecriture(session, utilisateur), sa.true()), else_=sa.false()
    ).label("peut_ecrire")


def personne_du_perimetre(
    session: SessionSql,
    utilisateur: Utilisateur,
    personne_id: uuid.UUID,
    verrouiller: bool = False,
) -> Personne:
    """La personne visée par un chemin, si elle est du périmètre ; 404 sinon,
    jamais 403 (pas d'oracle d'existence).

    La garde commune : recopiée dans chaque routeur, une copie qui dérive
    ouvre le dossier d'un autre cabinet. `verrouiller` pose un verrou de ligne (`FOR UPDATE`), pour les
    écritures qui lisent puis posent une valeur dépendante de la lecture.
    Les routeurs l'importent, et `tests/test_garde_personne_du_perimetre.py`
    refuse toute nouvelle copie."""
    requete = restreindre_au_perimetre(
        session, sa.select(Personne).where(Personne.id == personne_id), utilisateur
    )
    if verrouiller:
        requete = requete.with_for_update()
    personne = session.execute(requete).scalar_one_or_none()
    if personne is None:
        raise introuvable("Personne introuvable.")
    return personne


def personne_visible(
    session: SessionSql, utilisateur: Utilisateur, personne_id: uuid.UUID
) -> bool:
    """La même borne que `personne_du_perimetre`, sans lever : pour la garde
    d'un objet porté par une personne (potentiel, questionnaire), qui doit
    répondre hors périmètre avec SON message d'inconnu, jamais avec celui de
    la personne, sinon le message trahit que l'objet existe."""
    requete = restreindre_au_perimetre(
        session, sa.select(Personne.id).where(Personne.id == personne_id), utilisateur
    )
    return session.execute(requete).scalar_one_or_none() is not None


def appliquer_filtres_equipe(
    requete: Select,
    conseiller_id: uuid.UUID | None = None,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
) -> Select:
    """Barre Responsable / Cabinet / Conseiller : cumulables, en
    intersection."""
    if conseiller_id is not None:
        requete = requete.where(Personne.conseiller_id == conseiller_id)
    if cabinet_id is not None:
        requete = requete.where(Personne.cabinet_id == cabinet_id)
    if reseau_id is not None:
        requete = requete.where(
            Personne.cabinet_id.in_(
                sa.select(Cabinet.id).where(Cabinet.reseau_id == reseau_id)
            )
        )
    return requete


def appliquer_filtres_equipe_auteur(
    requete: Select,
    auteur: sa.ColumnElement | sa.orm.InstrumentedAttribute,
    conseiller_id: uuid.UUID | None = None,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
) -> Select:
    """La barre d'équipe lue sur l'AUTEUR d'un geste, pas sur le
    conseiller de la personne : un appel compte pour le CGP qui l'a passé. Cabinet et réseau : ceux de ses
    rattachements. Un geste sans auteur sort dès qu'un filtre est posé."""
    if conseiller_id is not None:
        requete = requete.where(auteur == conseiller_id)
    if cabinet_id is not None:
        requete = requete.where(
            auteur.in_(
                sa.select(UtilisateurCabinet.utilisateur_id).where(
                    UtilisateurCabinet.cabinet_id == cabinet_id
                )
            )
        )
    if reseau_id is not None:
        requete = requete.where(
            auteur.in_(
                sa.select(UtilisateurCabinet.utilisateur_id)
                .join(Cabinet, Cabinet.id == UtilisateurCabinet.cabinet_id)
                .where(Cabinet.reseau_id == reseau_id)
            )
        )
    return requete


def verifier_filtres_equipe(
    session: SessionSql,
    utilisateur: Utilisateur,
    cabinet_id: uuid.UUID | None = None,
    reseau_id: uuid.UUID | None = None,
) -> None:
    """Un cabinet ou un réseau de la barre d'équipe hors périmètre, ou
    inexistant : 404, comme tout identifiant hors périmètre.

    **Plus 200 et des zéros** : le filtre
    s'appliquait en intersection sans être confronté au périmètre, et le
    responsable de réseau qui ouvrait le lien d'un autre réseau lisait un CRM
    vide, indiscernable d'un réseau sans activité. Rien ne fuyait, mais rien ne
    disait non plus que le filtre était étranger. Un réseau est du périmètre
    s'il est offert par `GET /referentiel/reseaux` (`condition_reseau_visible`) :
    son responsable filtre sur son réseau même vide, et lit des zéros."""
    # Sans filtre, aucune requête : le budget des tuiles se mesure.
    if cabinet_id is None and reseau_id is None:
        return
    cabinets = cabinets_visibles(session, utilisateur)
    if cabinet_id is not None:
        requete = sa.select(Cabinet.id).where(Cabinet.id == cabinet_id)
        if cabinets is not None:
            requete = requete.where(Cabinet.id.in_(cabinets))
        if session.execute(requete).first() is None:
            raise introuvable("Cabinet introuvable.")
    if reseau_id is not None:
        requete = sa.select(Reseau.id).where(
            Reseau.id == reseau_id, condition_reseau_visible(cabinets, utilisateur)
        )
        if session.execute(requete).first() is None:
            raise introuvable("Réseau introuvable.")


def condition_reseau_visible(
    cabinets: list[uuid.UUID] | None, utilisateur: Utilisateur
) -> sa.ColumnElement[bool]:
    """Les réseaux du périmètre : ceux des cabinets visibles, UNION ceux dont
    l'utilisateur est responsable (un réseau sans cabinet resterait sinon
    invisible pour son propre responsable). Une seule définition pour le
    référentiel (`GET /referentiel/reseaux`) et la barre d'équipe :
    l'écart rendait 404 sur un réseau que le référentiel offrait."""
    if cabinets is None:
        return sa.true()
    condition = Reseau.id.in_(
        sa.select(Cabinet.reseau_id).where(Cabinet.id.in_(cabinets))
    )
    if utilisateur.role_global == "responsable_reseau":
        condition = sa.or_(condition, Reseau.responsable_id == utilisateur.id)
    return condition


def colonnes_funnel_prospection() -> list[sa.ColumnElement]:
    """Compteurs du funnel, partagés entre le bandeau et l'analytics.
    Population : `statut_lead IS NOT NULL` (les promus restent comptés)."""
    return [
        sa.func.count().label("leads"),
        sa.func.count(sa.case((Personne.statut_lead != "nouveau", 1))).label(
            "appeles"
        ),
        sa.func.count(
            sa.case(
                (
                    Personne.statut_lead.in_(
                        (
                            "a_rappeler",
                            "rdv_pris",
                            "pas_interesse",
                            "hors_cible",
                            "opposition",
                        )
                    ),
                    1,
                )
            )
        ).label("decroches"),
        sa.func.count(sa.case((Personne.statut_lead == "rdv_pris", 1))).label(
            "rdv_pris"
        ),
    ]


def valider_periode(date_debut: date | None, date_fin: date | None) -> None:
    """Bornes de période des stats et séries analytics.
    Paramètres de requête : 400 `parametre_invalide`."""
    if date_debut is not None and date_fin is not None and date_debut > date_fin:
        raise ErreurApi(
            "parametre_invalide",
            "date_debut doit précéder date_fin.",
            400,
            {"date_debut": "doit précéder date_fin"},
        )


def appliquer_periode(
    requete: Select,
    colonne: sa.ColumnElement | sa.orm.InstrumentedAttribute,
    date_debut: date | None,
    date_fin: date | None,
) -> Select:
    """Bornes inclusives ; les timestamptz sont comparés au jour près, au
    jour de PARIS (`heure_paris_sql`)."""
    jour = sa.func.date(heure_paris_sql(colonne))
    if date_debut is not None:
        requete = requete.where(jour >= date_debut)
    if date_fin is not None:
        requete = requete.where(jour <= date_fin)
    return requete


def _cabinet_de_creation(
    session: SessionSql,
    utilisateur: Utilisateur,
    cabinet_id: uuid.UUID | None,
    conseiller_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Cabinet de rattachement d'une personne à créer.

    Fourni : il doit être visible, sinon 404. Absent : l'unique cabinet du
    périmètre visible ; à plusieurs, le cabinet unique du conseiller désigné
    s'il n'en a qu'un de visible (sans cette déduction, tout
    compte multi-cabinets prenait un 409 dès que le formulaire n'envoyait
    pas de cabinet) ; sinon 409 `cabinet_ambigu`.

    Le défaut se lit sur le périmètre, pas sur `utilisateur_cabinet` : un
    responsable de réseau sans rattachement direct a bien un cabinet par défaut
    quand son réseau n'en compte qu'un, et un rattachement direct hors périmètre
    ne peut pas produire une personne invisible pour son créateur.

    LES CANDIDATS SONT LES CABINETS ACTIFS DU PÉRIMÈTRE, jamais tout le
    périmètre. Un cabinet désactivé reste VISIBLE - ses dossiers
    doivent continuer de s'ouvrir - mais il ne reçoit plus de créations, et
    la même règle vaut pour la déduction depuis le conseiller. Sans cette symétrie, un conseiller rattaché à un cabinet
    actif et à un désactivé prenait un 409 sans issue : `/referentiel/cabinets`
    ne sert que les actifs, l'écran en voyait donc UN et cachait son
    sélecteur pendant que le périmètre en comptait DEUX. Le référentiel et le
    défaut comptent désormais la même chose.
    """
    cabinets = cabinets_visibles(session, utilisateur)
    if cabinet_id is not None:
        if cabinets is not None and cabinet_id not in cabinets:
            raise introuvable("Cabinet introuvable.")
        existe = session.execute(
            sa.select(Cabinet.id).where(Cabinet.id == cabinet_id)
        ).scalar_one_or_none()
        if existe is None:
            raise introuvable("Cabinet introuvable.")
        return cabinet_id

    # Admin de groupe (`cabinets is None`) : périmètre sans restriction, tous
    # les cabinets actifs sont candidats. Les autres : les actifs de leur
    # périmètre. Une seule requête pour les deux cas.
    requete_actifs = sa.select(Cabinet.id).where(Cabinet.statut == "actif")
    if cabinets is not None:
        requete_actifs = requete_actifs.where(Cabinet.id.in_(cabinets))
    cabinets = list(session.execute(requete_actifs).scalars())
    if len(cabinets) == 1:
        return cabinets[0]
    if not cabinets:
        raise ErreurApi(
            "cabinet_requis",
            "Aucun cabinet de rattachement : préciser cabinet_id.",
            409,
        )
    if conseiller_id is not None:
        rattachements = rattachements_du_conseiller(session, conseiller_id, cabinets)
        # Jamais de déduction vers un cabinet inactif : les rattachements
        # survivent à la désactivation, et l'UI (référentiel filtré actif)
        # ne pourrait ni l'afficher ni le corriger.
        actifs = (
            set(
                session.execute(
                    sa.select(Cabinet.id).where(
                        Cabinet.id.in_(rattachements), Cabinet.statut == "actif"
                    )
                ).scalars()
            )
            if rattachements
            else set()
        )
        # Un seul cabinet actif visible chez le conseiller : la désignation
        # vaut rattachement. A plusieurs (ou zéro), rien n'est tranché.
        if len(actifs) == 1:
            return next(iter(actifs))
    raise ErreurApi(
        "cabinet_ambigu",
        "Plusieurs cabinets de rattachement : préciser cabinet_id.",
        409,
    )


def resoudre_cabinet(
    session: SessionSql,
    utilisateur: Utilisateur,
    cabinet_id: uuid.UUID | None,
    conseiller_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Le cabinet d'une personne à créer (`_cabinet_de_creation`), que
    l'utilisateur doit ÉCRIRE pour ce conseiller (`verifier_ecriture_du_cabinet`) :
    le cabinet visible ne suffit pas, responsable conformité du cabinet A
    on y lit, on n'y crée pas."""
    cabinet = _cabinet_de_creation(session, utilisateur, cabinet_id, conseiller_id)
    verifier_ecriture_du_cabinet(session, utilisateur, cabinet, conseiller_id)
    return cabinet


def verifier_ecriture_du_cabinet(
    session: SessionSql,
    utilisateur: Utilisateur,
    cabinet_id: uuid.UUID,
    conseiller_id: uuid.UUID | None,
) -> None:
    """Sous une écriture gardée, un dossier ne se pose dans un cabinet (création,
    affectation) que si l'utilisateur y écrit, pour ce conseiller : le cabinet
    entier (titulaire, assistante), ou son portefeuille et le non attribué
    (conseiller). 403 `acces_interdit` sinon, avant toute écriture : le
    cabinet est visible, c'est une capacité."""
    if not session.info.get(ECRITURE_DU_DOSSIER_EN_COURS):
        return
    niveau = niveau_d_ecriture(*perimetre_d_ecriture(session, utilisateur), cabinet_id)
    if niveau == "cabinet":
        return
    if niveau == "portefeuille":
        if conseiller_id in (None, utilisateur.id):
            return
        raise ErreurApi("acces_interdit", MESSAGE_AFFECTATION_HORS_PORTEFEUILLE, 403)
    raise ErreurApi("acces_interdit", MESSAGE_ECRITURE_DOSSIER, 403)


def niveau_d_ecriture(
    entiers: list[uuid.UUID] | None, portefeuille: list[uuid.UUID], cabinet_id: uuid.UUID
) -> str | None:
    """Ce que `perimetre_d_ecriture` ouvre dans CE cabinet : `cabinet`
    (entier), `portefeuille` (pour soi ou sans conseiller), nul (rien). Lu
    par la garde de création (`verifier_ecriture_du_cabinet`) et servi par
    `GET /referentiel/cabinets` (`ecriture`), pour que le menu des modales
    de création ne propose que ce que la garde accepte."""
    if entiers is None or cabinet_id in entiers:
        return "cabinet"
    if cabinet_id in portefeuille:
        return "portefeuille"
    return None


def rattachements_du_conseiller(
    session: SessionSql, conseiller_id: uuid.UUID, cabinets: list[uuid.UUID] | None
) -> set[uuid.UUID]:
    """Cabinets de rattachement du conseiller, bornés au périmètre quand il
    est restreint (`cabinets` None = sans restriction). Partagé entre
    `verifier_conseiller_visible` et la déduction de `resoudre_cabinet`
    (deux copies de la même requête finissent par dériver l'une de
    l'autre)."""
    requete = sa.select(UtilisateurCabinet.cabinet_id).where(
        UtilisateurCabinet.utilisateur_id == conseiller_id
    )
    if cabinets is not None:
        requete = requete.where(UtilisateurCabinet.cabinet_id.in_(cabinets))
    return set(session.execute(requete).scalars())


MESSAGE_AFFECTATION_HORS_PORTEFEUILLE = (
    "Un conseiller n'affecte un dossier qu'à lui-même : l'affectation à un "
    "confrère est réservée au titulaire et à l'assistante du cabinet."
)


def verifier_conseiller_visible(
    session: SessionSql, utilisateur: Utilisateur, conseiller_id: uuid.UUID | None
) -> None:
    """Un conseiller désigné (filtre d'équipe ou affectation) doit exister et
    être rattaché à un cabinet du périmètre visible, sinon 404 : sans ce
    contrôle, un identifiant d'un autre réseau serait accepté en silence.

    Pour un admin de groupe (périmètre sans restriction), l'existence suffit.
    """
    if conseiller_id is None:
        return
    # EN ÉCRITURE, UN PORTEFEUILLE NE S'AFFECTE QU'À SOI : le conseiller qui cumule la conformité voit
    # ses confrères dans les sélecteurs (lecture du cabinet) et créait un
    # prospect dans leur portefeuille, puis lisait 404 sur la ligne qu'il
    # venait de créer. Le trou valait pour tout conseiller, par l'API.
    # Ici, sans cabinet : qui n'écrit AUCUN cabinet en entier n'affecte qu'à
    # lui. Le cabinet de la cible tranche ensuite (`verifier_ecriture_du_cabinet`).
    if session.info.get(ECRITURE_DU_DOSSIER_EN_COURS) and conseiller_id != utilisateur.id:
        entiers, _ = perimetre_d_ecriture(session, utilisateur)
        if entiers is not None and not entiers and utilisateur.role_global is None:
            raise ErreurApi("acces_interdit", MESSAGE_AFFECTATION_HORS_PORTEFEUILLE, 403)
    existe = session.execute(
        sa.select(Utilisateur.id).where(Utilisateur.id == conseiller_id)
    ).scalar_one_or_none()
    if existe is None:
        raise introuvable("Conseiller introuvable.")
    cabinets = cabinets_visibles(session, utilisateur)
    if cabinets is None:
        return
    if not rattachements_du_conseiller(session, conseiller_id, cabinets):
        raise introuvable("Conseiller introuvable.")


def valider_conseiller_pour_personne(
    session: SessionSql,
    utilisateur: Utilisateur,
    conseiller_id: uuid.UUID | None,
    cabinet_id: uuid.UUID,
) -> None:
    """Garde COMMUNE des affectations de conseiller (une seule validation,
    jamais deux copies) : le conseiller doit être visible du demandeur (404
    sinon) ET rattaché au cabinet de la personne (409
    `conseiller_hors_cabinet` sinon : affecté à un cabinet voisin du même
    réseau, il ne verrait jamais son propre client). None (désassignation) passe toujours."""
    verifier_conseiller_visible(session, utilisateur, conseiller_id)
    verifier_ecriture_du_cabinet(session, utilisateur, cabinet_id, conseiller_id)
    if conseiller_id is not None and not rattachements_du_conseiller(
        session, conseiller_id, {cabinet_id}
    ):
        raise ErreurApi(
            "conseiller_hors_cabinet",
            "Ce conseiller n'est pas rattaché au cabinet de cette personne.",
            409,
        )
