# Statut libre et conformité CIF : plan de mise en œuvre

> **Pour les agents :** sous-skill requis : superpowers:subagent-driven-development
> (ou superpowers:executing-plans). Les étapes se suivent en cases à cocher.

**Objectif :** un cabinet déclare librement ses statuts (CIF, COA / MA / MIA,
carte T), et peut les modifier dans « Mon cabinet ». Un cabinet CIF reçoit sa
conformité cabinet, un DER multistatuts, une lettre de mission qui s'adapte et
une convention RTO.

**Architecture :** on ajoute une clé `cif` aux tables qui pilotent déjà la
conformité du cabinet (`conformite_cabinet/mappage.py`). Les documents restent
composés en Python (`services/rapports/`). Un cabinet sans CIF suit exactement le
chemin de code d'aujourd'hui. La convention RTO devient un nouveau type de
`document_genere`.

**Stack :** FastAPI, SQLAlchemy 2, Alembic, Postgres 16, pytest ; React,
TypeScript, TanStack Query, Vitest.

**Spec :** `docs/superpowers/specs/2026-11-30-statut-cif-conformite-design.md`

## Contraintes globales

- **Non-régression COA.** Si `agrement_cif` est faux, le HTML du DER, de la
  lettre de mission et des pieds de page doit rester identique à aujourd'hui,
  octet pour octet. Les tests existants (`test_rapport_der*.py`,
  `test_rapport_lettre_mission.py`, `test_charte_documents.py`) passent sans
  être modifiés.
- **Textes.** Aucun passage du kit CNCEF n'est recopié. On rédige nos propres
  phrases, à partir des obligations réglementaires (CMF L.541-1 et suivants,
  RG AMF livre III, DOC-2006-23).
- **Seuils CIF.**
  - RC Pro : 150 000 € par sinistre et 300 000 € par an.
  - Formation : 7 h par personne et par année civile.
  - Garantie financière : un CIF ne peut pas recevoir de fonds, donc
    l'attestation de non-maniement est toujours exigée.
- **Médiateur CIF.** Médiateur de l'AMF, Autorité des marchés financiers,
  17 place de la Bourse, 75082 Paris Cedex 02,
  www.amf-france.org/fr/le-mediateur.
- **Associations CIF admises.** `cncef` (CNCEF Patrimoine), `cncgp`,
  `anacofi`, `compagnie_cgp_cif`, `autre`.
- **Modifier les statuts.** Réservé au titulaire du cabinet et à
  `admin_groupe`, jamais à l'assistante.
- **Isolement.** On travaille sur la branche `feat/statut-cif`, dans un
  worktree, parce qu'une autre session commite sur `main`. Avant la migration,
  prendre le prochain numéro libre (`ls backend/alembic/versions`) : au
  moment de rédiger, c'est `0004`.
- **Tests.**
  - Backend : `cd backend && unset NODE_OPTIONS && uv run pytest -q`, puis
    `uv run ruff check .`.
  - Front : `cd frontend && npm run typecheck && npm run lint && npm test`.

## Points de vigilance en relecture

1. **Cabinet COA existant sans aucune modification.** Le DER, la lettre de
   mission, le pied de page et la liste de conformité restent inchangés. Test
   dédié : Task 3, `test_der_coa_seul_inchange`.
2. **Cabinet CIF seul, sans COA.** La lettre de mission ne cite jamais le Code
   des assurances. Le DER ne parle ni de courtier ni de catégorie a/b/c. La
   conformité exige quand même le socle commun. Tests en Task 2 et Task 4.
3. **Le CIF est décoché alors que des conventions RTO existent.** On ne peut
   plus en générer de nouvelle (refus 422). Les conventions déjà signées
   restent lisibles. Test en Task 5.
4. **L'assistante tente de modifier les statuts.** Elle reçoit un 403, mais
   peut toujours éditer le reste de la fiche. Test en Task 1.
5. **Le dossier client n'a pas de `mission_cif`.** La lettre de mission prend
   les valeurs par défaut du cabinet. Si le cabinet n'en a pas non plus, la
   lettre est refusée (`fiche_cabinet_incomplete`) et jamais imprimée avec des
   trous. Test en Task 4.

---

### Task 1 : Statut CIF du cabinet (modèle, migration, déclaration)

**Fichiers :**
- Créer : `backend/alembic/versions/0004_statut_cif.py`.
- Modifier :
  - `backend/app/models/organisation.py` (classe `Cabinet`) ;
  - `backend/app/models/reglementaire.py` (enum `TYPE_DOCUMENT_REGLEMENTAIRE`) ;
  - `backend/app/schemas/reglementaire.py` ;
  - `backend/app/routers/conformite_cabinet.py` (`_CHAMPS_CABINET`,
    `CorpsAgrements`, `declarer_agrements`) ;
  - `backend/app/schemas/cabinet.py` (`FicheCabinet`, `CabinetPatch`).
- Test : `backend/tests/test_statut_cif.py`.

**Interfaces produites :**
- Nouvelles colonnes de `Cabinet` :
  - `agrement_cif: bool` (défaut faux) ;
  - `association_cif: str | None` (même enum `ASSOCIATION_PROFESSIONNELLE`) ;
  - `numero_adherent_cif: str | None` ;
  - `conseil_cif_independant: bool | None` ;
  - `conditions_mission_cif: dict | None` (JSONB, clés `mode_remuneration`
    parmi `honoraires` / `commissions` / `mixte`, `honoraires_montant: str`,
    `duree_mois: int`, `suivi_periodique: bool`) ;
  - `rto_remuneration: str | None` (`aucune` | `honoraires`) ;
  - `rto_bareme: list` (JSONB, défaut `[]`, éléments
    `{libelle: str, montant: str}`) ;
  - `statuts_modifies_le: datetime | None`.
- L'enum `type_document_reglementaire` gagne `convention_rto` (migration :
  `ALTER TYPE … ADD VALUE IF NOT EXISTS`, avec un `autocommit_block`). La
  descente supprime les colonnes et laisse la valeur d'enum.
- `CorpsAgrements` gagne `agrement_cif`, `association_cif`,
  `numero_adherent_cif` et `conseil_cif_independant`.
- `statuts_modifies_le` est posé à maintenant quand l'un de ces champs change
  par rapport à la base : `agrement_cif`, `agrement_coa`, `agrement_carte_t`,
  `association`, `association_cif`, `conseil_cif_independant`.
  `agrements_declares_le` garde son comportement actuel.

- [ ] **Step 1 : écrire les tests qui échouent** (`test_statut_cif.py`)
  - `test_declarer_cif_seul` : un PUT `/api/v1/cabinets/{id}/agrements` avec
    `agrement_cif=True`, `agrement_coa=False`, `association_cif="cncef"`,
    `conseil_cif_independant=False`, `encaisse_des_fonds=False` donne 200. La
    réponse contient `cabinet.agrement_cif is True` et la base est à jour.
  - `test_cif_exige_association_et_independance` : avec `agrement_cif=True`
    sans `association_cif` ni `conseil_cif_independant`, on obtient 422 et
    `details` contient les deux clés.
  - `test_cif_refuse_encaissement` : `agrement_cif=True` et
    `encaisse_des_fonds=True` donnent 422 sur `encaisse_des_fonds`.
  - `test_aucun_statut_principal_refuse` : CIF et COA tous les deux faux, avec
    carte T vraie, donnent 422 sur `agrement_cif`.
  - `test_assistante_ne_modifie_pas_les_statuts` : 403 pour l'assistante, 200
    pour le titulaire.
  - `test_statuts_modifies_le` : posé quand on coche CIF, inchangé quand on
    renvoie la même déclaration.
- [ ] **Step 2 : lancer les tests.** Commande :
  `uv run pytest tests/test_statut_cif.py -q`. Attendu : échec.
- [ ] **Step 3 : implémenter la migration, le modèle, le corps et les
  règles.** Pour la porte de modification des statuts, utiliser
  `est_titulaire(session, utilisateur.id, cabinet.id)` ou
  `role_global == "admin_groupe"`, à la place de `peut_ecrire_cabinet`, dans
  `declarer_agrements` uniquement. Le message est « Statuts réservés au
  titulaire du cabinet. ». Exposer les nouveaux champs dans `_CHAMPS_CABINET`
  et dans `FicheCabinet`. `CabinetPatch` accepte `conditions_mission_cif`,
  `rto_remuneration` et `rto_bareme`, qui restent modifiables par le
  titulaire et l'assistante.
- [ ] **Step 4 : relancer les tests et la migration.** Commandes :
  `uv run alembic upgrade head`, puis le fichier de test, puis
  `uv run pytest tests/test_conformite_cabinet*.py tests/test_cabinet.py -q`.
  Attendu : succès. Si un test existant suppose que l'assistante déclare les
  agréments, l'adapter.
- [ ] **Step 5 : commit** `Statut CIF du cabinet : modèle et déclaration`.

### Task 2 : Conformité du cabinet CIF

**Fichiers :**
- Modifier :
  - `backend/app/services/conformite_cabinet/mappage.py` ;
  - `backend/app/services/conformite_cabinet/evaluation.py` (`LIBELLES_BLOCS`,
    `_ORDRE_BLOCS`, contrôle ORIAS) ;
  - `backend/app/services/conformite_cabinet/validation.py`
    (`statuts_couverts`) ;
  - `backend/app/services/conformite_cabinet/lecture.py` (ne plus jeter les
    libellés AMF / CIF) ;
  - `backend/app/services/registre_orias.py` (catégorie CIF).
- Test : `backend/tests/test_conformite_cabinet_cif.py`.

**Interfaces :**
- Consomme : `Cabinet.agrement_cif` (Task 1).
- Produit :
  - `AGREMENTS = ("cif", "coa", "carte_t")` ;
  - `SEUILS_RC_PRO["cif"] = (150_000, 300_000)` ;
  - `HEURES_FORMATION["cif"] = 7` ;
  - le bloc `cif`, libellé « CIF », placé entre `socle` et `coa` ;
  - une nouvelle pièce `programme_activite`, « Programme d'activité CIF »,
    `{"cif": _toujours}`, échéance `permanente`.
- Pièces communes : la condition `_COA` est remplacée par
  `_CIF_OU_COA = {"cif": _toujours, "coa": _toujours}`. Pour
  `garantie_financiere`, ajouter `"cif": _toujours`, qui couvre la
  non-détention de fonds. Pour `formation`, ajouter `"cif": _toujours`. Pour
  `adhesion_association`, `{"cif": _toujours, "coa": _toujours}`.
- `bloc_de` range une pièce commune dans le premier agrément exigeant, dans
  l'ordre de `AGREMENTS`. C'est voulu : un cabinet CIF + COA voit l'ORIAS sous
  CIF.

- [ ] **Step 1 : tests qui échouent.**
  - `test_cif_seul_exige_le_socle` : un cabinet `agrement_cif=True`,
    `agrement_coa=False` exige `attestation_orias`, `rc_pro`,
    `classification_lcbft`, `kbis`, `programme_activite`,
    `garantie_financiere` et `formation`.
  - `test_rc_pro_seuils_cif` : une RC lue à 100 000 / 300 000 produit la
    raison « 100 000 € < 150 000 € » avec la mention CIF.
  - `test_formation_cif_7h` : 7 h, c'est conforme ; 6 h, ce ne l'est pas.
  - `test_orias_sans_categorie_cif` : des catégories lues `["coa"]` sur un
    cabinet CIF + COA produisent « Attestation ORIAS : catégorie CIF
    absente ».
  - `test_coa_seul_liste_inchangee` : la liste des codes exigés d'un cabinet
    COA seul est égale à la liste figée avant le changement (la recopier
    depuis la sortie actuelle de `pieces_exigees`).
- [ ] **Step 2 : lancer les tests.** Attendu : échec.
- [ ] **Step 3 : implémenter.** Le message ORIAS suit le même modèle pour
  chaque agrément détenu (`cif`, `coa`). `registre_orias.alertes_cabinet`
  vérifie aussi la catégorie CIF, en s'appuyant sur les fixtures
  `detail_cif.html` et `resultats_cif.html`.
- [ ] **Step 4 : relancer.** Commande :
  `uv run pytest tests/test_conformite_cabinet*.py tests/test_registre_orias*.py -q`.
  Attendu : succès.
- [ ] **Step 5 : commit** `Conformité du cabinet CIF`.

### Task 3 : Mentions et DER multistatuts

**Fichiers :**
- Modifier :
  - `backend/app/services/rapports/mentions.py` (`IdentiteCabinet`,
    `depuis_cabinet`, `orias`) ;
  - `backend/app/services/rapports/der.py` (`_section_intermediaire`,
    `_section_fourniture`, `_section_remuneration`, `_section_reclamation`) ;
  - `backend/app/services/mentions_legales.py` (ligne ORIAS de la signature
    mail) ;
  - `backend/app/services/fiche_cabinet.py` (`EXIGES` : si CIF, ajouter
    `association_cif`, `numero_adherent_cif`, `conseil_cif_independant`).
- Test : `backend/tests/test_rapport_der_cif.py`.

**Interfaces :**
- `IdentiteCabinet` gagne, toutes avec une valeur par défaut :
  - `agrement_coa: bool = True` ;
  - `agrement_cif: bool = False` ;
  - `association_cif: str = ""` ;
  - `numero_adherent_cif: str = ""` ;
  - `conseil_cif_independant: bool | None = None`.

  Le défaut `agrement_coa = True` garde le comportement d'aujourd'hui pour les
  cabinets qui n'ont rien déclaré.
- Nouvelle fonction `qualites(identite) -> str` dans `mentions.py` :
  - sans CIF, elle renvoie `QUALITE_COURTIER` (inchangé) ;
  - CIF + COA : « en qualité de courtier d'assurance et de conseiller en
    investissements financiers » ;
  - CIF seul : « en qualité de conseiller en investissements financiers ».

  `orias()` utilise `qualites()`.
- Constante `MEDIATEUR_AMF: tuple[tuple[str, str], ...]`, avec les paires
  Médiateur, Adresse et Site internet, valeurs tirées des contraintes globales.
- `LIBELLES_ASSOCIATION_CIF` : `cncef` → « CNCEF Patrimoine », `cncgp` →
  « CNCGP », `anacofi` → « ANACOFI-CIF », `compagnie_cgp_cif` →
  « La Compagnie des CGP-CIF », `autre` → « association agréée ».

- [ ] **Step 1 : tests qui échouent.** Suivre le motif de
  `test_rapport_der.py` (`_cabinet(session, **overrides)` et `lisible(html)`).
  - `test_der_coa_seul_inchange` : le HTML du DER d'un cabinet COA avec
    `agrement_cif=False` est égal à l'instantané pris avant le changement.
    Le générer une fois sur la branche avant toute modification, puis le
    stocker dans `tests/fixtures/der_coa_reference.html`.
  - `test_der_cif_coa` : le texte contient « conseiller en investissements
    financiers », « CNCEF Patrimoine, association agréée par l'Autorité des
    marchés financiers », le numéro d'adhérent, « conseil non indépendant »,
    « Médiateur de l'AMF » et « 17 place de la Bourse ». Il contient toujours
    « courtier d'assurance ».
  - `test_der_cif_seul` : pas de « courtier d'assurance », pas de
    « catégorie », pas de « Médiation de l'Assurance ».
  - `test_der_cif_independant` : il contient « conseil indépendant » et une
    phrase qui dit que les rémunérations de tiers sont reversées
    intégralement au client.
  - `test_pied_de_page_cif` : `orias()` renvoie la qualité double.
- [ ] **Step 2 : lancer les tests.** Attendu : échec, sauf l'instantané.
- [ ] **Step 3 : implémenter.** Quand CIF, le DER ajoute :
  - le statut CIF avec l'association et le numéro ;
  - la nature du conseil : indépendant (aucune rémunération de tiers
    conservée, tout est reversé) ou non indépendant (rétrocessions possibles,
    annoncées au client) ;
  - une ligne médiateur AMF en plus du médiateur du cabinet.

  Sans CIF, aucune branche nouvelle n'est empruntée.
- [ ] **Step 4 : relancer.** Commande :
  `uv run pytest tests/test_rapport_der*.py tests/test_mentions_legales.py tests/test_charte_documents.py tests/test_fiche_cabinet.py -q`.
  Attendu : succès.
- [ ] **Step 5 : commit** `DER multistatuts et mentions CIF`.

### Task 4 : Lettre de mission qui s'adapte au CIF

**Fichiers :**
- Modifier :
  - `backend/app/services/rapports/donnees_lettre_mission.py` ;
  - `backend/app/services/rapports/lettre_mission.py` (`_section_objet`,
    `_section_statuts`, `_section_information_conseil`,
    `_section_remuneration`, `_section_fonds`, `_section_duree`,
    `_section_signatures`) ;
  - `backend/app/routers/reglementaire.py` (refus si conditions absentes).
- Test : `backend/tests/test_rapport_lettre_mission_cif.py`.

**Interfaces :**
- `donnees_lettre_mission.Donnees` gagne `mission_cif: ConditionsMissionCif | None`,
  une dataclass gelée avec `mode_remuneration`, `honoraires_montant`,
  `duree_mois` et `suivi_periodique`.
- Résolution des conditions : `DossierReglementaire.donnees["mission_cif"]`
  (le dossier du client) d'abord, puis `Cabinet.conditions_mission_cif`, puis
  `None`.
- Si le cabinet est CIF et que la résolution donne `None`, la génération
  renvoie `ErreurApi("fiche_cabinet_incomplete", …, 422)` avec
  `details = {"conditions_mission_cif": "requises pour un cabinet CIF"}`.

- [ ] **Step 1 : tests qui échouent.**
  - `test_lm_coa_seul_inchangee` : instantané HTML, même méthode qu'en Task 3,
    stocké dans `tests/fixtures/lm_coa_reference.html`.
  - `test_lm_cif_seul_sans_code_des_assurances` : « Code des assurances »
    absent ; « L. 541-1 du Code monétaire et financier » et « Règlement
    général de l'AMF » présents.
  - `test_lm_cif_coa_cite_les_deux`.
  - `test_lm_conditions_du_client_priment` : un dossier avec
    `honoraires_montant="1 500 € HT"` sur un cabinet par défaut à
    « 900 € HT » imprime « 1 500 € HT ».
  - `test_lm_cif_sans_conditions_refusee` : POST de génération de
    `lettre_mission`, réponse 422 `fiche_cabinet_incomplete`.
  - `test_lm_suivi_periodique` : `suivi_periodique=False` imprime une phrase
    qui dit qu'aucun suivi périodique n'est prévu.
- [ ] **Step 2 : lancer les tests.** Attendu : échec.
- [ ] **Step 3 : implémenter.** Articles CIF à écrire :
  - la nature du conseil, indépendant ou non ;
  - la prestation (analyse de la situation, recommandation personnalisée) ;
  - le coût, selon le mode retenu, avec la mention des rétrocessions si le
    conseil n'est pas indépendant ;
  - la durée en mois ;
  - le suivi périodique ;
  - l'interdiction de recevoir des fonds, sauf la rémunération.

  Les références au Code des assurances sont conditionnées à `agrement_coa`.
- [ ] **Step 4 : relancer.** Commande :
  `uv run pytest tests/test_rapport_lettre_mission*.py tests/test_charte_documents.py -q`.
  Attendu : succès.
- [ ] **Step 5 : commit** `Lettre de mission adaptée au CIF`.

### Task 5 : Convention RTO

**Fichiers :**
- Créer :
  - `backend/app/services/rapports/convention_rto.py` (sur le modèle de
    `lettre_mission.py` : dataclass `Donnees`, sections,
    `construire_html(donnees) -> str`) ;
  - `backend/app/services/rapports/donnees_convention_rto.py`
    (`rassembler(session, utilisateur, personne) -> Donnees`).
- Modifier :
  - `backend/app/routers/reglementaire.py` (`TYPE_CONVENTION_RTO`,
    `_convention_rto_compose`, entrée dans `DOCUMENTS_COMPOSES`) ;
  - `backend/app/services/signature_electronique.py` (`LIBELLES_DOCUMENT`) ;
  - `backend/app/services/enveloppe_signature.py` (comme `lettre_mission` dans
    les ensembles de types, **pas** dans `ATTENDUS`) ;
  - `backend/app/services/drive_client.py` et
    `backend/app/services/journal.py` (libellés) ;
  - `backend/tests/documents_de_reference.py` (`html_convention_rto` dans
    `SUR_UTILISATEUR`).
- Test : `backend/tests/test_rapport_convention_rto.py`.

**Interfaces :**
- Le type s'appelle `"convention_rto"` et son libellé est « Convention de
  réception-transmission d'ordres ».
- La composition est refusée si le cabinet du conseiller n'a pas
  `agrement_cif` : `ErreurApi("statut_cif_requis", "La convention RTO est
  réservée aux cabinets CIF.", 422)`.

- [ ] **Step 1 : tests qui échouent.**
  - `test_rto_cabinet_cif` : le texte contient les parties (client personne
    physique, ou personne morale avec son représentant), « réception et
    transmission d'ordres », le contenu d'un ordre (identité du client, sens
    de l'opération, instrument, quantité ou montant, signature), la
    conservation de 5 ans, « Médiateur de l'AMF », et la rémunération selon
    `rto_remuneration`. Avec `honoraires`, le barème est imprimé en annexe.
  - `test_rto_refusee_sans_cif` : 422 `statut_cif_requis`.
  - `test_rto_personne_morale` : la raison sociale et le représentant sont
    imprimés.
  - `test_rto_charte` : couvert par l'ajout dans `documents_de_reference`
    (`test_charte_documents.py`).
  - `test_rto_hors_attendus` : un foyer sans RTO n'est pas incomplet dans
    l'enveloppe de signature.
- [ ] **Step 2 : lancer les tests.** Attendu : échec.
- [ ] **Step 3 : implémenter.** Sections :
  - parties ;
  - objet ;
  - modalités de transmission ;
  - contenu des ordres ;
  - conditions de réception et de prise en charge ;
  - engagements du conseiller ;
  - engagements du client ;
  - rémunération ;
  - enregistrement et traçabilité ;
  - durée et résiliation ;
  - réclamations et médiation ;
  - données personnelles ;
  - droit applicable ;
  - signatures ;
  - annexe barème, si honoraires.
- [ ] **Step 4 : relancer.** Commande :
  `uv run pytest tests/test_rapport_convention_rto.py tests/test_charte_documents.py tests/test_enveloppe_signature.py -q`.
  Attendu : succès.
- [ ] **Step 5 : commit** `Convention RTO pour les cabinets CIF`.

### Task 6 : Documents « à mettre à jour » après un changement de statut

**Fichiers :**
- Modifier :
  - `backend/app/schemas/reglementaire.py` (`ElementDocumentGenere.a_mettre_a_jour: bool = False`) ;
  - le point où la liste des documents d'une personne est construite (routeur
    `reglementaire.py`) ;
  - `backend/app/routers/suivi_signatures.py` (une section ou un drapeau
    `a_mettre_a_jour`).
- Test : `backend/tests/test_documents_a_mettre_a_jour.py`.

**Interfaces :**
- `a_mettre_a_jour = type in ("der", "lettre_mission") and statut == "signe"
  and cabinet.statuts_modifies_le is not None and signé avant
  statuts_modifies_le`. On compare `finalise_le` à `statuts_modifies_le`. Le
  calcul se fait à la lecture et rien n'est stocké. C'est un signal sans
  blocage.

- [ ] **Step 1 : tests qui échouent.**
  - `test_der_signe_puis_cif_coche` donne `a_mettre_a_jour` vrai.
  - `test_der_signe_apres_changement` donne faux.
  - `test_rapport_lcb_ft_jamais` donne faux.
  - `test_envoi_signature_non_bloque` : un nouvel envoi de signature reste
    possible.
  - `test_suivi_signatures_liste_a_mettre_a_jour`.
- [ ] **Step 2 : lancer les tests.** Attendu : échec.
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : relancer.** Commande :
  `uv run pytest tests/test_documents_a_mettre_a_jour.py tests/test_suivi_signatures*.py -q`.
  Attendu : succès.
- [ ] **Step 5 : commit** `DER et lettre de mission à mettre à jour après un changement de statut`.

### Task 7 : Écrans (Mon cabinet, déclaration, documents client)

**Fichiers :**
- Modifier :
  - `frontend/src/lib/api-conformite-cabinet.ts` et
    `frontend/src/lib/api-administration.ts` (types des nouveaux champs) ;
  - `frontend/src/lib/api-reglementaire.ts` et
    `frontend/src/lib/api-types.ts` (`convention_rto`, `a_mettre_a_jour`) ;
  - `frontend/src/components/conformite-cabinet/DeclarationAgrements.tsx` ;
  - `frontend/src/pages/MonCabinet.tsx` ;
  - `frontend/src/components/administration/ModalInfosCabinet.tsx` ;
  - `frontend/src/components/crm/DocumentsConformiteClient.tsx`,
    `DossierReglementaireSection.tsx` et `DriveDocumentsSection.tsx` ;
  - `frontend/src/pages/SuiviSignatures.tsx`.
- Tests :
  - réécrire `frontend/src/test/declaration-agrements.test.tsx` et
    `frontend/src/test/ma-conformite.test.tsx` (aujourd'hui ils figent
    « pas de CIF ») ;
  - créer `frontend/src/test/statut-cif.test.tsx`.

**Comportement :**
- `DeclarationAgrements` : une case CIF. Cochée, elle affiche l'association
  CIF (les 5 valeurs), le numéro d'adhérent et le choix « Conseil
  indépendant / non indépendant ». « Encaisse des fonds » est désactivé et
  décoché quand CIF est coché.
- `MonCabinet` :
  - `AGREMENTS` gagne `{ cle: "agrement_cif", libelle: "CIF" }` en premier ;
  - un bouton « Modifier mes statuts » rouvre la déclaration, visible
    seulement pour le titulaire ou l'admin (un rôle disponible côté front,
    sinon s'appuyer sur la réponse 403) ;
  - un bandeau rappelle que modifier ses statuts fait repasser les DER et
    lettres de mission signés « à mettre à jour ».
- `ModalInfosCabinet`, visible si CIF : une section « Mission CIF » avec les
  conditions par défaut (mode, montant, durée, suivi) et une section
  « Convention RTO » (rémunération, barème en lignes libellé et montant).
- Documents client :
  - la convention RTO est proposée seulement si le cabinet est CIF ;
  - un badge « À mettre à jour » s'affiche si `a_mettre_a_jour` ;
  - un formulaire « Conditions de la mission » (pré-rempli avec les valeurs du
    cabinet) écrit `dossier.donnees.mission_cif` avant la génération de la
    lettre de mission, si le cabinet est CIF.

- [ ] **Step 1 : tests qui échouent.**
  - La déclaration CIF affiche l'association et l'indépendance.
  - « Modifier mes statuts » est absent pour l'assistante.
  - La convention RTO est absente pour un cabinet COA seul.
  - Le badge « À mettre à jour » s'affiche.
- [ ] **Step 2 : lancer les tests.** Commande :
  `npx vitest run src/test/statut-cif.test.tsx src/test/declaration-agrements.test.tsx src/test/ma-conformite.test.tsx`.
  Attendu : échec.
- [ ] **Step 3 : implémenter.**
- [ ] **Step 4 : relancer.** Commande :
  `npm run typecheck && npm run lint && npm test`. Attendu : succès, et lint
  sans erreur.
- [ ] **Step 5 : commit** `Écrans du statut CIF`.

### Task 8 : Démo, documentation et vérification complète

**Fichiers :**
- Modifier :
  - `backend/app/seed_demo.py` : le cabinet de démo devient CIF + COA, avec
    association CIF `cncef`, un numéro d'adhérent fictif, conseil non
    indépendant, des conditions de mission par défaut et une RTO
    `honoraires` avec deux lignes de barème ;
  - `README.md`, section « Ce que fait l'application » : statuts libres CIF /
    COA / carte T, convention RTO ;
  - `backend/ROUTES.txt`, si une route change.
- [ ] **Step 1 :** `uv run python -m app.seed_demo` sur une base neuve, puis
  `tests/test_seed_demo.py`.
- [ ] **Step 2 :** suite complète backend et front (commandes des contraintes
  globales). Attendu : tout vert.
- [ ] **Step 3 :** lancer l'application, déclarer CIF dans « Mon cabinet »,
  générer un DER, une lettre de mission et une convention RTO pour un
  prospect de démo, et vérifier le rendu PDF.
- [ ] **Step 4 :** commit `Démo CIF + COA et documentation`.
