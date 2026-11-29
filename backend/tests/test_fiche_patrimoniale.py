"""Bilan patrimonial : une ligne JSON par personne."""

import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as SessionSql

from app.models.crm import FichePatrimoniale, Personne
from tests.socle import ID_UTILISATEUR_DEV
from app.services.horloge import aujourdhui_paris
from tests.factories import make_cabinet, make_lead, make_personne, version_lue


def test_lire_fiche_absente_renvoie_forme_vide(
    client: TestClient, session: SessionSql
) -> None:
    """Pas de 404 : la fiche "vide" est l'état par défaut d'une personne
    existante, pas une absence de ressource."""
    personne = make_lead(session, nom="Bertin", prenom="Henri")
    corps = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale")
    assert corps.status_code == 200
    reponse = corps.json()
    assert reponse["donnees"] == {}
    assert reponse["updated_at"] is None
    assert reponse["personne"]["nom"] == "BERTIN"
    assert reponse["personne"]["prenom"] == "Henri"


def test_l_etat_civil_de_la_fiche_descend_sur_la_ligne_crm(
    client: TestClient, session: SessionSql
) -> None:
    """L'identité corrigée au bilan descend sur la ligne CRM.

    La règle inverse (le nom du CRM ne vient jamais du JSON de la fiche,
    pour qu'un nom d'usage saisi au bilan ne fige pas l'affichage) a un
    coût : un prénom corrigé sur la fiche, et la carte du pipe continue
    d'afficher l'ancien, sans moyen de le rectifier depuis l'écran où on
    le lit.

    La fiche est l'endroit où le conseiller corrige une identité, et une
    identité fausse qui survit à sa correction finit sur un bulletin de
    souscription. Elle descend donc, et elle ÉCRASE : seule exception à la
    règle « le bilan pose, il n'écrase jamais ».

    Ce que la règle inverse protégeait, et qui est le prix assumé : un nom
    d'usage saisi au bilan remplace maintenant le nom du CRM. Si le cas
    remonte, la sortie propre est un champ « nom d'usage » distinct, pas le
    retour à deux identités qui divergent en silence."""
    personne = make_lead(session, nom="Lambert", prenom="Pascal")
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"nom": "Lambert-Fontaine"}},
        },
    )
    corps = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    assert corps["personne"]["nom"] == "LAMBERT-FONTAINE"
    # Le prénom, lui, n'était pas dans la charge utile : rien ne l'écrase.
    assert corps["personne"]["prenom"] == "Pascal"
    assert corps["donnees"]["personne1"]["nom"] == "Lambert-Fontaine"


def test_enregistrer_puis_relire(client: TestClient, session: SessionSql) -> None:
    personne = make_lead(session)
    donnees = {
        "personne1": {"nom": "Simon", "prenom": "Marie"},
        "enfants": [{"prenom": "Léa", "anneeNaissance": "2008", "aCharge": True}],
        "objectifs": ["Préparer la retraite"],
    }
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": donnees}
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["donnees"] == donnees
    assert corps["updated_at"] is not None

    relue = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    assert relue["donnees"] == donnees

    fiche = session.get(FichePatrimoniale, personne.id)
    assert fiche is not None
    assert fiche.donnees == donnees


def test_une_ligne_d_objectif_vide_ne_s_ecrit_pas(
    client: TestClient, session: SessionSql
) -> None:
    """Le bouton « + » pose une ligne vide,
    l'écran la garde le temps qu'on la remplisse, le serveur ne l'écrit pas.
    Même règle que les supports et les dettes de la fiche société. Un montant
    saisi avant le libellé, lui, reste : c'est une saisie en cours."""
    personne = make_lead(session)
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {
                "objectifs": [
                    {"libelle": "Préparer la retraite", "horizon": "5 ans",
                     "montant": "50000"},
                    {"libelle": "", "horizon": "", "montant": ""},
                    {"libelle": "", "horizon": "", "montant": "100000"},
                ],
            },
        },
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["donnees"]["objectifs"] == [
        {"libelle": "Préparer la retraite", "horizon": "5 ans", "montant": "50000"},
        {"libelle": "", "horizon": "", "montant": "100000"},
    ]


def test_enregistrer_remplace_integralement(
    client: TestClient, session: SessionSql
) -> None:
    """PUT, pas PATCH : le front envoie l'objet complet à chaque
    sauvegarde."""
    personne = make_lead(session)
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"notes": "premiere version", "objectifs": ["A"]},
        },
    )
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"notes": "nouvelle version"},
        },
    )
    assert reponse.json()["donnees"] == {"notes": "nouvelle version"}


def test_fiche_patrimoniale_hors_perimetre_404(
    client: TestClient, session: SessionSql
) -> None:
    autre_cabinet = make_cabinet(session)
    personne = make_lead(session, cabinet_id=autre_cabinet.id)
    reponse = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale")
    assert reponse.status_code == 404
    assert reponse.json()["erreur"]["code"] == "introuvable"

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": {}}
    )
    assert reponse.status_code == 404


def test_fiche_patrimoniale_personne_inconnue_404(
    client: TestClient, session: SessionSql
) -> None:
    reponse = client.get(f"/api/v1/personnes/{uuid.uuid4()}/fiche-patrimoniale")
    assert reponse.status_code == 404


def test_fiche_patrimoniale_trop_volumineuse_422(
    client: TestClient, session: SessionSql
) -> None:
    personne = make_lead(session)
    enorme = {"notes": "x" * (600 * 1024)}
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": enorme}
    )
    assert reponse.status_code == 422
    assert reponse.json()["erreur"]["code"] == "champs_invalides"


def test_fiche_patrimoniale_supprimee_avec_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """ON DELETE CASCADE : pas de ligne orpheline si la personne disparaît."""
    personne = make_lead(session)
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": {"notes": "x"}},
    )
    session.delete(personne)
    session.flush()
    assert session.get(FichePatrimoniale, personne.id) is None


def test_personne_resume_porte_les_champs_crm_pour_prefill(
    client: TestClient, session: SessionSql
) -> None:
    """Les données déjà saisies au CRM (coordonnées,
    ville, profession, notes de création du prospect) arrivent dans le
    résumé, le CGP n'a pas à les retaper dans le bilan."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    personne.civilite = "Mme"
    personne.telephone = "06 47 82 15 93"
    personne.email = "g.vasseur@exemple.com"
    personne.adresse = "12 rue de la Bourse"
    personne.ville = "Lyon"
    personne.code_postal = "69002"
    personne.profession = "Médecin"
    personne.entreprise = "Clinique du Parc"
    personne.titre_poste = "Chirurgienne"
    personne.notes_objectifs = "Préparer la retraite, horizon 15 ans"
    personne.date_naissance = date(1986, 5, 12)
    session.flush()

    corps = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    assert corps["personne"] == {
        # La fiche société retrouve son dirigeant et son
        # bloc de qualification par ces quatre-là. Nuls sur une physique.
        "id": str(personne.id),
        "nature": "physique",
        # Le statut décide du segment d'URL de la fiche du dirigeant quand
        # on y revient depuis une société.
        "statut": "lead",
        "dirigeant_id": None,
        "societe_origine_id": None,
        "signataire_id": None,
        "nom": "VASSEUR",
        "prenom": "Géraldine",
        # La civilité pré-remplit `personne1.civilite`, seule clé qui
        # permette à l'attribution d'afficher les prénoms des deux membres.
        "civilite": "Mme",
        "telephone": "06 47 82 15 93",
        "email": "g.vasseur@exemple.com",
        "adresse": "12 rue de la Bourse",
        "ville": "Lyon",
        "code_postal": "69002",
        "profession": "Médecin",
        # L'entreprise du lead pré-remplit l'employeur du bilan.
        "entreprise": "Clinique du Parc",
        # RF-CGP-6 : la colonne « Profession » d'un import tombe dans le
        # titre du poste ; il pré-remplit la profession d'un bilan vide.
        "titre_poste": "Chirurgienne",
        "notes_objectifs": "Préparer la retraite, horizon 15 ans",
        "date_naissance": "1986-05-12",
        "conseiller_id": str(ID_UTILISATEUR_DEV),
    }


def test_le_resume_sert_le_signataire_de_la_societe(
    client: TestClient, session: SessionSql
) -> None:
    """Le sélecteur de signataire doit afficher qui
    signe DÉJÀ après un rechargement, et le signataire peut être le
    dirigeant, qui ne figure pas dans la liste des bénéficiaires effectifs :
    `est_signataire` sur celle-ci ne suffit pas. C'est ici, sur le bloc
    `personne` de la fiche patrimoniale de la SOCIÉTÉ, qu'il le retrouve."""
    dirigeant = make_personne(session, nom="Lambert", prenom="Pascal")
    societe = Personne(
        cabinet_id=dirigeant.cabinet_id,
        conseiller_id=dirigeant.conseiller_id,
        statut="prospect",
        nature="morale",
        nom="Bellerive Gestion",
        dirigeant_id=dirigeant.id,
        signataire_id=dirigeant.id,
    )
    session.add(societe)
    session.flush()

    corps = client.get(f"/api/v1/personnes/{societe.id}/fiche-patrimoniale").json()
    assert corps["personne"]["signataire_id"] == str(dirigeant.id)


def test_miroir_email_telephone_pose_sans_ecraser(
    client: TestClient, session: SessionSql
) -> None:
    """Miroir coordonnées (cas : email ajouté au bilan d'une prospect R-1,
    qui doit redescendre sur la ligne CRM qui sert aux envois) : même règle
    que la date de naissance, le bilan pose sur
    une colonne VIDE, il n'écrase jamais une valeur posée par un AUTRE
    canal entre-temps.

    CORRIGER UNE VALEUR DÉJÀ POSÉE PAR LE BILAN LUI-MÊME EST AUTRE CHOSE
    (cas : email changé dans le bilan, qui doit redescendre sur le mail de
    confirmation de RDV alors que la colonne n'est plus vide). Le bilan
    compare sa PROPRE valeur
    précédente à la nouvelle : une correction du conseiller redescend,
    une valeur posée ailleurs entre-temps reste protégée (test suivant)."""
    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    personne.email = None
    personne.telephone = None
    session.flush()

    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": {"personne1": {
            "email": "b.guillot@exemple.fr", "telephone": "06 11 22 33 44",
        }}},
    )
    session.expire_all()
    assert personne.email == "b.guillot@exemple.fr"
    assert personne.telephone == "06 11 22 33 44"

    # UNE VRAIE CORRECTION, DANS LE BILAN LUI-MÊME : la valeur change par
    # rapport à ce que CE bilan portait la fois précédente, elle redescend.
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"email": "autre@exemple.fr"}},
        },
    )
    session.expire_all()
    assert personne.email == "autre@exemple.fr"


def test_correction_du_telephone_et_de_l_adresse_redescend_comme_l_email(
    client: TestClient, session: SessionSql
) -> None:
    """« Corriger une valeur que le bilan avait posée » vaut aussi pour le
    téléphone et l'adresse, pas seulement l'e-mail : sinon le bilan imprimé
    et la liste donneraient deux numéros et deux adresses au même client."""
    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    personne.telephone = None
    personne.adresse = None
    personne.ville = None
    personne.code_postal = None
    session.flush()

    def ecrire(telephone: str, adresse: str, ville: str, code_postal: str) -> None:
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
            json={**version_lue(client, personne.id), "donnees": {
                "personne1": {"telephone": telephone},
                "adresse": adresse, "ville": ville, "codePostal": code_postal,
            }},
        )
        assert reponse.status_code == 200, reponse.text
        session.expire_all()

    ecrire("06 00 00 00 00", "3 place de l'Opéra", "Paris", "75009")
    assert personne.telephone == "06 00 00 00 00"
    assert personne.adresse == "3 place de l'Opéra"

    ecrire("07 11 22 33 44", "8 quai d'Orsay", "Bordeaux", "33000")
    assert personne.telephone == "07 11 22 33 44"
    assert (personne.adresse, personne.ville, personne.code_postal) == (
        "8 quai d'Orsay", "Bordeaux", "33000",
    )

    # Une valeur posée par un AUTRE canal reste protégée tant que le bilan
    # ne change pas la sienne (même règle que l'e-mail).
    personne.telephone = "01 99 99 99 99"
    personne.ville = "Lyon"
    session.flush()
    ecrire("07 11 22 33 44", "8 quai d'Orsay", "Bordeaux", "33000")
    assert personne.telephone == "01 99 99 99 99"
    assert personne.ville == "Lyon"


def test_une_date_de_naissance_corrigee_au_bilan_redescend(
    client: TestClient, session: SessionSql
) -> None:
    """La date corrigée à la main au bilan ne doit pas rester ancienne sur la
    colonne que le criblage des gels compare au registre et
    que le rapport LCB-FT imprime. Même règle que les coordonnées : le bilan
    corrige ce qu'il avait posé, jamais ce qu'un autre canal a écrit."""
    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    personne.date_naissance = None
    session.flush()

    def ecrire(valeur: str) -> None:
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
            json={**version_lue(client, personne.id), "donnees": {
                "personne1": {"dateNaissance": valeur},
            }},
        )
        assert reponse.status_code == 200, reponse.text
        session.expire_all()

    ecrire("12/05/1986")
    assert personne.date_naissance == date(1986, 5, 12)

    ecrire("21/05/1986")
    assert personne.date_naissance == date(1986, 5, 21)

    # Une date posée par un AUTRE canal reste protégée tant que le bilan ne
    # change pas la sienne.
    personne.date_naissance = date(1986, 6, 1)
    session.flush()
    ecrire("21/05/1986")
    assert personne.date_naissance == date(1986, 6, 1)

    # Une saisie illisible puis une date valide : la correction redescend,
    # même sur une colonne posée ailleurs (même règle que le téléphone).
    ecrire("32/13/1986")
    assert personne.date_naissance == date(1986, 6, 1)
    ecrire("22/05/1986")
    assert personne.date_naissance == date(1986, 5, 22)


def test_une_correction_apres_une_saisie_refusee_redescend(
    client: TestClient, session: SessionSql
) -> None:
    """« 07 99 88 77 6x » (refusé, CRM inchangé) puis « 07 12 12 12 12 » :
    la correction doit redescendre. La valeur précédente du bilan, épurée,
    vaut None, et la règle « le bilan corrige ce qu'il avait posé » ne
    reconnaîtrait plus rien. Une
    saisie refusée est le conseiller en train de taper ce champ : la
    première valeur valide qui suit redescend."""
    personne = make_lead(session, nom="Dumas", prenom="Roger")
    personne.telephone = None
    personne.code_postal = None
    session.flush()

    def ecrire(telephone: str, code_postal: str) -> None:
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
            json={**version_lue(client, personne.id), "donnees": {
                "personne1": {"telephone": telephone}, "codePostal": code_postal,
            }},
        )
        assert reponse.status_code == 200, reponse.text
        session.expire_all()

    ecrire("07 99 88 77 66", "33000")
    assert (personne.telephone, personne.code_postal) == ("07 99 88 77 66", "33000")

    ecrire("07 99 88 77 6x", "3300\n0")
    assert (personne.telephone, personne.code_postal) == ("07 99 88 77 66", "33000")

    ecrire("07 12 12 12 12", "33100")
    assert (personne.telephone, personne.code_postal) == ("07 12 12 12 12", "33100")


def test_un_code_postal_sans_chiffre_ne_descend_pas(
    client: TestClient, session: SessionSql
) -> None:
    """« ABCDE » saisi au code postal du foyer. Le portail le refuse, le
    miroir du bilan ne doit pas le poser au CRM : la garde s'appelle sous la
    clé de la colonne (`code_postal`), pas sous celle du bilan
    (`codePostal`), que `services/coordonnees` ne connaît pas."""
    personne = make_lead(session, nom="Dumas", prenom="Roger")
    personne.code_postal = None
    session.flush()

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": {"codePostal": "ABCDE"}},
    )

    assert reponse.status_code == 200, reponse.text
    session.expire_all()
    assert personne.code_postal is None


def test_un_telephone_avec_des_lettres_ne_descend_pas(
    client: TestClient, session: SessionSql
) -> None:
    """« +33 6 00 00 00 00 poste 12 abc » ne se pose pas tel quel au CRM.
    Un numéro qui porte une lettre est
    inexploitable (`services/coordonnees.py`), comme un e-mail sans arobase :
    la fiche s'enregistre et garde la saisie, la colonne ne bouge pas, et
    l'écran le dit sous le champ."""
    from app.services.coordonnees import coordonnee_inexploitable

    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    personne.telephone = None
    session.flush()

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={**version_lue(client, personne.id), "donnees": {"personne1": {
            "telephone": "+33 6 00 00 00 00 poste 12 abc",
        }}},
    )

    assert reponse.status_code == 200
    session.expire_all()
    assert personne.telephone is None
    assert coordonnee_inexploitable("telephone", "06 11 22 33 44") is False
    assert coordonnee_inexploitable("telephone", "+33 (0)6 11-22.33.44") is False


def test_miroir_email_protege_une_valeur_posee_par_un_autre_canal(
    client: TestClient, session: SessionSql
) -> None:
    """Le cas d'origine (bilan resté ouvert avec une valeur pré-remplie,
    écrasant un email arrivé entre-temps par un autre canal, import de lead
    par exemple) reste protégé : SEUL un
    changement DANS le bilan lui-même redescend, jamais une simple
    resoumission de ce que le bilan portait déjà."""
    personne = make_lead(session, nom="Tessier", prenom="Jacques")
    personne.email = None
    session.flush()

    corps = {**version_lue(client, personne.id), "donnees": {"personne1": {
        "email": "j.tessier@exemple.fr",
    }}}
    client.put(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale", json=corps)
    session.expire_all()
    assert personne.email == "j.tessier@exemple.fr"

    # UN AUTRE CANAL POSE UNE VALEUR PLUS FRAÎCHE PENDANT QUE LE BILAN,
    # LUI, N'A PAS BOUGÉ.
    personne.email = "arrive-par-ailleurs@exemple.fr"
    session.flush()

    # LE BILAN RESOUMET LA MÊME VALEUR QU'IL PORTAIT DÉJÀ (l'écran rouvert,
    # pas retouché, autosave) : aucune correction du conseiller ici, la
    # valeur plus fraîche posée par l'autre canal ne doit pas être écrasée.
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"email": "j.tessier@exemple.fr"}},
        },
    )
    session.expire_all()
    assert personne.email == "arrive-par-ailleurs@exemple.fr"


def test_miroirs_identite_faux_laisse_la_ligne_crm_intacte(
    client: TestClient, session: SessionSql
) -> None:
    """La fiche SOCIÉTÉ écrit le document du dirigeant
    pour ses exercices sans montrer nulle part son état civil. Une
    frappe sur un chiffre d'affaires réappliquait sinon le `personne1` lu
    dix minutes plus tôt : nom et prénom ÉCRASÉS, coordonnées
    reposées, donc une correction faite ailleurs entre-temps annulée.

    `miroirs_identite: false` dit d'où vient l'écriture. Le document, lui,
    s'enregistre normalement."""
    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    personne.email = None
    session.flush()

    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "miroirs_identite": False,
            "donnees": {
                "personne1": {
                    "nom": "Autre", "prenom": "Quelqu'un", "email": "x@exemple.fr",
                },
                "societes": [{"id": "s1", "exercices": [{"chiffreAffaires": "10"}]}],
            },
        },
    )
    session.expire_all()
    # La ligne CRM n'a pas bougé, aucun des six miroirs n'a joué.
    assert (personne.nom, personne.prenom) == ("GUILLOT", "Bruno")
    assert personne.email is None
    # Le document, lui, est bien enregistré.
    corps = client.get(f"/api/v1/personnes/{personne.id}/fiche-patrimoniale").json()
    assert corps["donnees"]["societes"][0]["exercices"][0]["chiffreAffaires"] == "10"


def test_miroirs_identite_par_defaut_vrai(
    client: TestClient, session: SessionSql
) -> None:
    """Le drapeau est un opt-out : un client qui ne l'envoie pas garde le
    comportement par défaut, miroir d'identité compris."""
    personne = make_lead(session, nom="Guillot", prenom="Bruno")
    session.flush()

    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"nom": "Guillot-Doucet", "prenom": "Bruno"}},
        },
    )
    session.expire_all()
    assert personne.nom == "GUILLOT-DOUCET"


def test_email_du_bilan_repare_la_file_du_rdv_planifie(
    client: TestClient, session: SessionSql
) -> None:
    """Le cas exact : prospect R-1 sans email, RDV planifié,
    donc AUCUN mail programmé (sans email, rien, sans erreur). L'email qui
    arrive par le bilan doit réparer la file : le
    rappel de veille naît, avec le bon destinataire. Et rejouer
    l'enregistrement ne double rien."""
    from datetime import timedelta

    from app.models.emails import EmailProgramme
    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    personne, opportunite = make_prospect_avec_opportunite(
        session, nom="Perrin", prenom="Maurice", etape="r_moins_1"
    )
    personne.email = None
    make_rendez_vous(
        session, opportunite, date_prevue=aujourdhui_paris() + timedelta(days=5)
    )
    session.flush()

    for _ in range(2):
        client.put(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
            json={
                **version_lue(client, personne.id),
                "donnees": {"personne1": {"email": "m.perrin@exemple.fr"}},
            },
        )
    rappels = (
        session.query(EmailProgramme)
        .filter_by(personne_id=personne.id, type="rappel_veille")
        .all()
    )
    assert len(rappels) == 1
    assert rappels[0].statut == "en_attente"
    assert rappels[0].destinataire == "m.perrin@exemple.fr"


def test_miroir_refuse_les_valeurs_inexploitables_sans_bloquer_la_fiche(
    client: TestClient, session: SessionSql
) -> None:
    """Le miroir réutilise les gardes du canal public
    (format, refus des retours à la ligne, bornes). Une valeur
    inexploitable ne se pose PAS sur `personne` et ne répare pas la file ;
    la fiche s'enregistre quand même sans erreur, le bilan garde sa
    saisie libre."""
    from datetime import timedelta

    from app.models.emails import EmailProgramme
    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    cas = (
        {"email": "pas-un-email"},
        {"email": "a@exemple.fr\nBcc: voleur@exemple.fr"},
        {"telephone": "0" * 250},
    )
    for donnees_personne1 in cas:
        personne, opportunite = make_prospect_avec_opportunite(
            session, nom="Picard", prenom="Cyril"
        )
        personne.email = None
        personne.telephone = None
        make_rendez_vous(
            session, opportunite, date_prevue=aujourdhui_paris() + timedelta(days=5)
        )
        session.flush()
        reponse = client.put(
            f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
            json={
                **version_lue(client, personne.id),
                "donnees": {"personne1": donnees_personne1},
            },
        )
        assert reponse.status_code == 200, reponse.text
        session.expire_all()
        assert personne.email is None
        assert personne.telephone is None
        assert (
            session.query(EmailProgramme).filter_by(personne_id=personne.id).count()
            == 0
        )
        # La fiche, elle, garde la saisie telle quelle.
        assert reponse.json()["donnees"]["personne1"] == donnees_personne1


def test_email_du_bilan_repare_sur_le_dernier_rdv_du_pipe_jamais_un_appel(
    client: TestClient, session: SessionSql
) -> None:
    """Un appel consigné (rendez-vous libre) ne
    doit jamais absorber la réparation de la file. Appel à J+2 + bilan à
    J+10 : le rappel re-né vise le bilan (dernier RDV DU PIPE, même
    sélection que le report et le no-show), pas l'appel."""
    from datetime import timedelta

    from app.models.emails import EmailProgramme
    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    personne, opportunite = make_prospect_avec_opportunite(
        session, nom="Fabre", prenom="Patrick", etape="r0"
    )
    personne.email = None
    rdv_pipe = make_rendez_vous(
        session,
        opportunite,
        type="bilan_patrimonial",
        date_prevue=aujourdhui_paris() + timedelta(days=10),
    )
    make_rendez_vous(
        session, opportunite, type="appel", date_prevue=aujourdhui_paris() + timedelta(days=2)
    )
    session.flush()

    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"email": "p.fabre@exemple.fr"}},
        },
    )
    rappels = (
        session.query(EmailProgramme)
        .filter_by(personne_id=personne.id, type="rappel_veille")
        .all()
    )
    assert len(rappels) == 1
    assert rappels[0].rendez_vous_id == rdv_pipe.id


def test_email_du_bilan_rdv_aujourdhui_sans_rappel(
    client: TestClient, session: SessionSql
) -> None:
    """RDV aujourd'hui : plus de veille possible, rien à programmer, pas
    d'erreur. (Pour un RDV demain, la file des mails rattrape : rappel
    programmé immédiatement, comportement du report réutilisé tel quel.)"""
    from app.models.emails import EmailProgramme
    from tests.factories import make_prospect_avec_opportunite, make_rendez_vous

    personne, opportunite = make_prospect_avec_opportunite(
        session, nom="Tessier", prenom="Jacques", etape="r_moins_1"
    )
    personne.email = None
    make_rendez_vous(session, opportunite, date_prevue=aujourdhui_paris())
    session.flush()

    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"personne1": {"email": "j.tessier@exemple.fr"}},
        },
    )
    assert reponse.status_code == 200
    assert (
        session.query(EmailProgramme).filter_by(personne_id=personne.id).count()
        == 0
    )


def test_l_adresse_du_bilan_se_pose_sur_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """Miroir : l'adresse saisie dans « Coordonnées du
    foyer » descend sur la colonne, comme l'email et le téléphone. Sans ce
    miroir, elle resterait invisible partout ailleurs
    (portail, documents réglementaires).

    À la RACINE du document, pas sous `personne1` : dans la fiche
    l'adresse est celle du FOYER."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    session.flush()
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"adresse": "  12 rue de la Bourse  "},
        },
    )
    session.expire_all()
    assert personne.adresse == "12 rue de la Bourse"


def test_l_adresse_du_bilan_n_ecrase_jamais_celle_deja_posee(
    client: TestClient, session: SessionSql
) -> None:
    """Le bilan POSE, il n'écrase pas : le portail écrit la même colonne et
    là c'est le client qui fait foi. Deux canaux, deux régimes."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    personne.adresse = "8 avenue des Clients"
    session.flush()
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"adresse": "12 rue de la Bourse"},
        },
    )
    session.expire_all()
    assert personne.adresse == "8 avenue des Clients"


def test_une_adresse_inexploitable_ne_bloque_pas_l_enregistrement(
    client: TestClient, session: SessionSql
) -> None:
    """Mêmes gardes que le canal public (retours à la ligne, bornes) : une
    valeur douteuse ne se pose pas, et la fiche s'enregistre quand même.
    Le bilan garde sa saisie libre."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    session.flush()
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"adresse": "12 rue\nde la Bourse"},
        },
    )
    assert reponse.status_code == 200
    session.expire_all()
    assert personne.adresse is None
    assert reponse.json()["donnees"]["adresse"] == "12 rue\nde la Bourse"


def test_la_ville_et_le_code_postal_du_bilan_se_posent_sur_la_personne(
    client: TestClient, session: SessionSql
) -> None:
    """La carte « Coordonnées du foyer » écrit `ville` et `codePostal` dans
    le JSON : ils redescendent sur la ligne CRM comme `adresse`, à côté
    d'eux dans la même carte.

    Sinon le portail rouvrirait « Vérifiez vos coordonnées » avec l'adresse
    préremplie et ces deux cases vides, et ce serait la soumission du
    CLIENT qui finirait par remplir `personne.ville`."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    session.flush()
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {
                "adresse": "12 rue de la Bourse",
                "ville": "  Lyon  ",
                "codePostal": " 69002 ",
            },
        },
    )
    session.expire_all()
    assert (personne.ville, personne.code_postal) == ("Lyon", "69002")


def test_la_ville_et_le_code_postal_du_bilan_n_ecrasent_jamais(
    client: TestClient, session: SessionSql
) -> None:
    """Le miroir POSE, il n'écrase jamais : ces deux
    colonnes suivent l'adresse, elles ne s'en écartent pas. Le portail
    public écrit les mêmes, et là c'est le client qui fait foi."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    personne.ville = "Vienne"
    personne.code_postal = "38200"
    session.flush()
    client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"ville": "Lyon", "codePostal": "69002"},
        },
    )
    session.expire_all()
    assert (personne.ville, personne.code_postal) == ("Vienne", "38200")


def test_une_ville_inexploitable_ne_bloque_pas_l_enregistrement(
    client: TestClient, session: SessionSql
) -> None:
    """Mêmes gardes que le canal public que pour l'adresse : une valeur
    multi-ligne ne se pose pas, et la fiche s'enregistre quand même avec sa
    saisie libre intacte."""
    personne = make_lead(session, nom="Vasseur", prenom="Géraldine")
    session.flush()
    reponse = client.put(
        f"/api/v1/personnes/{personne.id}/fiche-patrimoniale",
        json={
            **version_lue(client, personne.id),
            "donnees": {"ville": "Lyon\nBcc: fraude@exemple.fr"},
        },
    )
    assert reponse.status_code == 200
    session.expire_all()
    assert personne.ville is None
    assert reponse.json()["donnees"]["ville"] == "Lyon\nBcc: fraude@exemple.fr"


def test_parcours_de_vente_pour_le_badge_de_la_fiche(
    client: TestClient, session: SessionSql
) -> None:
    """L'étape du parcours et la date du prochain rendez-vous."""
    from tests.factories import make_prospect_avec_opportunite

    personne, _ = make_prospect_avec_opportunite(
        session, etape="r1", date_prochain_rdv=date(2026, 12, 1)
    )
    corps = client.get(f"/api/v1/personnes/{personne.id}/parcours-vente").json()
    assert corps == {"etape": "r1", "statut": "prospect", "date_prochain_rdv": "2026-12-01"}


