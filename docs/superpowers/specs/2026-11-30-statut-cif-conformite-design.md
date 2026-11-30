# Statut libre du cabinet et conformité CIF

Date : 2026-11-30. Statut : soumis à validation.

## Intention

Le CRM a été construit pour un cabinet COA (courtier en assurance) seul. Il
devient l'outil de l'offre Charlie Club : chaque CGP l'installe chez lui et doit
pouvoir déclarer librement ses statuts. Le premier statut à ajouter est CIF
(conseiller en investissements financiers). Il doit être couvert de bout en bout
pour la conformité du cabinet et pour les documents d'entrée en relation du
client.

Sources métier :
- `Evolve DOCS/Conformité CGP par statut (1).pdf` : obligations par statut,
  tableau récapitulatif et contrôles.
- `Evolve DOCS/Conformité CNCEF/*.docx` : kit CNCEF 2026 (DER multistatuts,
  lettre de mission CIF, convention RTO).

## Objectifs

1. **Statuts libres.** Le titulaire déclare et modifie à tout moment ses
   statuts dans « Mon cabinet ». Il peut choisir CIF, COA (ou MA / MIA) et
   carte T, seuls ou cumulés.
2. **Conformité du cabinet CIF.** La liste annuelle des pièces s'enrichit d'un
   bloc CIF quand le statut est déclaré :
   - attestation ORIAS catégorie CIF ;
   - adhésion à une association agréée AMF (CNCEF Patrimoine, CNCGP,
     ANACOFI-CIF, La Compagnie des CGP-CIF) et fiche de renseignements
     annuelle ;
   - programme d'activité CIF ;
   - RC Pro couvrant le CIF (seuils 150 000 € par sinistre et 300 000 € par an) ;
   - formation continue de 7 h par an et par personne ;
   - attestation de non-maniement de fonds (un CIF ne peut pas recevoir de
     fonds).
3. **DER multistatuts.** Le DER affiche chaque statut déclaré avec ses propres
   mentions :
   - catégorie ORIAS ;
   - association ;
   - médiateur : médiateur de l'AMF pour le CIF, Médiation de l'Assurance pour
     le COA ;
   - pour le CIF, conseil indépendant ou non indépendant ;
   - partenaires avec lien significatif ;
   - RC Pro ;
   - réclamations ;
   - usage de l'IA.
4. **Lettre de mission unique qui s'adapte.** Les articles CIF s'ajoutent quand
   le cabinet est CIF :
   - nature du conseil, indépendant ou non ;
   - coût de la prestation et rémunérations (honoraires, commissions,
     rétrocessions) ;
   - durée ;
   - suivi périodique ou non ;
   - références CMF L.541-1 et suivants, RG AMF.

   Les références au Code des assurances n'apparaissent que si le cabinet est
   COA.
5. **Convention RTO.** C'est un nouveau document client
   (réception-transmission d'ordres). Il n'est proposé qu'à un cabinet CIF et
   reste facultatif pour chaque client. Il est signé par les deux parties via
   le circuit existant (Yousign).
6. **Mentions partout.** Les pieds de page des documents et la mention ORIAS
   (`rapports/mentions.py`) se composent à partir des statuts déclarés, au lieu
   de « en qualité de courtier d'assurance » écrit en dur. Les mentions de la
   signature mail (`mentions_legales.py`) suivent la même règle.

## Hors périmètre

- La déclaration d'adéquation CIF, l'information sur les frais ex ante et ex
  post, le questionnaire profil investisseur (SRI, durabilité).
- Le statut IOBSP.
- Les gabarits personnels du CGP (sa propre lettre de mission, sa RTO, son
  DER). C'est le **projet 2**, conçu après celui-ci. Les documents de ce projet
  restent les modèles par défaut quand le CGP n'a rien déposé.

## Anti-objectifs

- Recopier mot pour mot le kit CNCEF. Le dépôt est public et le kit est réservé
  aux adhérents. Les textes sont rédigés par nous, à partir des obligations
  réglementaires.
- Casser un cabinet COA existant. Un cabinet COA seul doit produire des
  documents identiques à aujourd'hui, au mot près, sauf corrections voulues.

## Contraintes

- Les types de documents sont un enum Postgres
  (`models/reglementaire.py`, migration 0001). Ajouter `convention_rto` demande
  une migration `ALTER TYPE … ADD VALUE`.
- Le contenu des documents est construit en Python
  (`services/rapports/<doc>.py` et `donnees_<doc>.py`). Le rendu passe par
  HTML puis PDF avec Playwright.
- Les tests figent les phrases des documents (`lisible()`,
  `documents_de_reference.py`, `test_charte_documents.py`). Les deux tests
  front qui figent « pas de CIF » sont à réécrire :
  - `declaration-agrements.test.tsx` ;
  - `ma-conformite.test.tsx`.
- La conformité du cabinet est pilotée par des tables :
  - `conformite_cabinet/mappage.py` : `AGREMENTS`, seuils, `PIECES` ;
  - l'ordre des blocs dans `evaluation.py` ;
  - `statuts_couverts` dans `validation.py`.

  On ajoute une clé `cif` partout.

## Approches envisagées

- **A. Un seul jeu de documents qui s'adapte aux statuts (retenue).** Un DER
  multistatuts, une lettre de mission qui ajoute ses articles CIF, une
  convention RTO séparée et facultative. Le client signe une seule lettre de
  mission. C'est cohérent avec la règle « le document le plus exigeant gagne »
  quand le cabinet cumule les statuts.
- B. Des documents séparés par statut (lettre de mission IAS et lettre de
  mission CIF). Écartée : deux signatures pour un même client, des doublons, et
  plus de travail dans le circuit de signature.
- C. Un module CIF à part. Écartée : la conformité du cabinet est déjà pilotée
  par statut, il suffit d'ajouter une clé.

Choix de Thomas : A.

## Décisions prises avec Thomas

- Statuts au choix : CIF, COA / MA / MIA, carte T.
- Le titulaire modifie ses statuts lui-même, dans « Mon cabinet », à tout
  moment. La restriction actuelle à l'administrateur du groupe
  (`CHAMPS_ADMIN_GROUPE`, `PUT /cabinets/{id}/agrements`) est levée pour le
  titulaire.
- Un changement de statut fait passer « à mettre à jour » les DER **et** les
  lettres de mission déjà signés. Changements concernés : cocher ou décocher un
  statut, changer d'association, passer du conseil indépendant au non
  indépendant ou l'inverse. C'est **un signal, sans blocage** : le document
  apparaît dans le suivi des signatures, et le CGP le refait signer quand il
  revoit le client.
- Conditions de mission CIF (honoraires ou commissions, montant, durée, suivi
  périodique oui ou non) : **des valeurs par défaut réglées dans « Mon
  cabinet », ajustables pour chaque client** au moment de générer la lettre de
  mission. Les valeurs retenues pour un client sont conservées avec son
  document.
- La convention RTO est réservée aux cabinets CIF et facultative par client.

## Décisions du constructeur (proposées, à vérifier en relecture)

- **Pièces du cabinet.** Les pièces communes à tous les statuts deviennent
  exigées dès qu'il y a CIF ou COA : ORIAS, RC Pro, association, Kbis,
  classification LCB-FT, réclamations, conflits d'intérêts, RGPD, procédures.
  Aujourd'hui elles ne le sont que pour le COA. On réutilise les pièces
  existantes avec une condition « CIF ou COA », sans créer de doublons
  `orias_cif` ou `rc_pro_cif`. Le CIF ajoute ses pièces propres : programme
  d'activité, 7 h de formation, adhésion à une association agréée AMF,
  non-maniement de fonds (qui rejoint la pièce `garantie_financiere`
  existante).
- **Droit de modifier les statuts.** Le titulaire et l'admin peuvent les
  modifier, pas l'assistant, parce que c'est une déclaration réglementaire.
  Seuls les champs d'agrément sont déverrouillés ; `nom` et `statut` restent
  tels quels.
- **MA / MIA.** Ils restent sélectionnables comme aujourd'hui, sans texte
  propre aux agents. Les documents conservent la formulation courtier.

- **Modèle du cabinet.**
  - `agrement_cif` (booléen) ;
  - association CIF et numéro d'adhérent CIF, distincts de l'association
    assurance, parce qu'un cabinet peut adhérer à deux associations ;
  - `conseil_cif_independant` (booléen) ;
  - les champs RC Pro existants valent pour tous les statuts, avec un contrôle
    des seuils CIF.
- **Combinaisons permises.** Au moins un statut parmi CIF et COA / MA / MIA. La
  carte T seule n'ouvre pas les documents CIF ni IAS.
- **Lecture IA des pièces.** Elle reconnaît désormais les libellés AMF / CIF au
  lieu de les jeter (`lecture.py`).
- **Vérification au registre ORIAS.** Elle cherche aussi la catégorie CIF
  (`registre_orias.py`, fixtures déjà présentes).
- **Personne morale.** Le DER, la lettre de mission et la convention RTO gèrent
  un client personne physique, un foyer et une personne morale, comme le font
  déjà le DER et la lettre de mission actuels.
- **Rémunération RTO.** Option « pas de rémunération par le client » ou
  « honoraires », réglée au niveau du cabinet. Le barème est saisi dans « Mon
  cabinet » en champs structurés (libellé, montant ou taux) et imprimé en
  annexe.
- **Démo.** Le cabinet de démonstration devient CIF + COA, pour montrer les deux
  statuts.

## Laissé au constructeur

- Le nommage exact des champs et des routes, et le découpage des migrations.
- La manière de marquer un DER « à mettre à jour » : réutiliser un mécanisme de
  version existant s'il y en a un.
- La mise en page de la convention RTO, en suivant la charte des documents
  existants.
