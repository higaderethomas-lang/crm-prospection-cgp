import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useParams, useNavigate, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  enregistrerFichePatrimoniale, lireFichePatrimoniale, versionDeLaFiche,
} from "@/lib/api";
import { estFichePerimee, messageErreur, motifDeRefus } from "@/lib/erreurs";
import { BANDEAU_FICHE, ACTIONS_ENTETE_FICHE, TITRE_ENTETE_FICHE } from "@/lib/entete-fiche";
import {
  creerSociete, listerSocietes, rattacherSociete, supprimerSociete,
} from "@/lib/api-base-client";
import { pourcentage, montantEnNombre, euros } from "@/lib/formats";
import { memeSaisie, rienDeSaisi } from "@/lib/saisie-actif";
import { remettreBrouillons, sansBrouillons, type Brouillons } from "@/lib/brouillons-fiche";
import type { FichePatrimoniale as FichePatrimonialeApi } from "@/lib/api-types";
import { isoAujourdhui, noteDateNaissance } from "@/lib/date-locale";
import { libelleFoyer, memeNomDeFamille, nomComplet, nomFamille, prenomAffiche, prepositionDe } from "@/lib/noms";
import { cheminFiche, cheminSociete, origineFiche, suffixeProvenance } from "@/lib/chemins";
import {
  detentionsDe, partsDirectes, quotePartSociete as quotePartDirecte, type RacineDetention,
} from "@/lib/groupe-societes";
import {
  RANGS_EXERCICE, exerciceVierge, type ExerciceSociete,
} from "@/lib/exercices-societe";
import { TableauObjectifs } from "@/components/commun/TableauObjectifs";
import { OBJECTIFS_PERSONNE_PHYSIQUE, objectifVierge, reprendreObjectifs, type LigneObjectif } from "@/lib/objectifs";
import { BlocRevenus } from "@/components/crm/BlocRevenus";
import { BlocRetraite, LigneRetraite } from "@/components/crm/BlocRetraite";
/* Partagés avec BlocRevenus : le bloc des revenus reprend
   le patron des sections de patrimoine. */
import { Field, FieldRow } from "@/components/commun/ChampsFiche";
import { AtelierBilan } from "@/components/crm/AtelierBilan";
import { AtelierDER } from "@/components/crm/AtelierDER";
import { BlocCredits } from "@/components/crm/BlocCredits";
import type {
  DroitsRetraite, PensionRetraite, ProduitRetraite,
} from "@/lib/bilan-retraite";
import {
  crdConnu, creditImmobilierDuBien, detailCredit, estCreditImmobilier, passifDuBilan, pretVierge, projeterCreditsHistoriques,
  repriseDuCreditRestant, typeDeCreditDuBien, type Credit,
} from "@/lib/bilan-credits";
import { creditVierge } from "@/components/crm/BlocCredits";
import { EscalierBareme } from "@/components/crm/EscalierBareme";
import { aideTmiDuBareme, revenuImposableSaisi, tmiDuBareme } from "@/lib/escalier-fiscal";
import {
  MENTION_PROJECTION, decoteDuFoyer, deductionsRetenues, detailDuRevenuImposable, elementsDuDetail, revenuImposableEstime, type ReglageDecote,
} from "@/lib/estimation-impot";
import { attributionDeLaLigne, copieSansVersements, decalerVersementsPer, synchroniserFiche } from "@/lib/versements-per";
import {
  CASES_AUTRE_CHARGE, chargesDuFoyer, montantAutreCharge, precautionProposee, type AutreCharge, type SupportLiquidite,
} from "@/lib/bilan-precaution";
import { useReferentielBilan } from "@/hooks/useBilan";
import {
  lignesDuBilan as lignesRevenusDuBilan, type TrancheBaremeIR, synthese as syntheseDesRevenus,
  type LigneRevenu, type ParametresBilan, type TitulaireRevenu, estRenseigne, regimesDesBiens,
} from "@/lib/bilan-revenus";
import { SchemaGroupeSocietes } from "@/components/crm/SchemaGroupeSocietes";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Input } from "@/components/ui/input";
import { PasserEnProspect } from "@/components/crm/PasserEnProspect";
import ChampMontant from "@/components/commun/ChampMontant";
import { ChampDate } from "@/components/commun/ChampDate";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { SITUATIONS_A_LA_SAISIE, celluleConjoint } from "@/lib/situation-familiale";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  ArrowLeft, BadgePercent, BarChart3, Briefcase, Building2, CalendarCheck, ChartPie, FileCheck, FolderOpen, History, Home, Landmark, Link2, PiggyBank, Plus, Receipt, Scale, Target, TrendingUp, User, Wallet,
} from "lucide-react";
import { GRILLE_FICHE, MenuFiche, RANGEE_FICHE } from "@/components/crm/MenuFiche";
import { PlafondEpargneRetraiteCard } from "@/components/crm/PlafondEpargneRetraiteCard";
import type { SectionBilan } from "@/lib/champs-bilan";
import type { Demarche } from "@/lib/demarches";
import { PilulesSocietesBeneficiaire } from "@/components/crm/PilulesSocietesBeneficiaire";
import { JournalSection } from "@/components/crm/JournalSection";
import {
  DossierReglementaireSection, PastilleConformiteClient,
} from "@/components/crm/DossierReglementaireSection";
import { EnTeteConformite } from "@/components/crm/EnTeteConformite";
import { listeFrancaise } from "@/lib/etat-conformite-client";
import { DriveDocumentsSection } from "@/components/crm/DriveDocumentsSection";
import { BandeauPropositions } from "@/components/crm/BandeauPropositions";
import { BandeauPropositionsPieces } from "@/components/crm/BandeauPropositionsPieces";
import { ValeurDeLAvis } from "@/components/crm/ValeurDeLAvis";
import { LienDepotSection } from "@/components/crm/LienDepotSection";
import { anneesAffichees, cumulPlafonds } from "@/lib/plafonds-retraite";
import { Note } from "@/components/commun/Note";
import { VersionsBilanSignees } from "@/components/crm/VersionsBilanSignees";
import { MentionAValider } from "@/components/commun/MentionAValider";
import { CommentaireBloc } from "@/components/crm/CommentaireBloc";
import { CibleChamp, CiblesBilanContext, focaliserChamp } from "@/components/commun/ChampsManquants";
import { DetailCompletude, IndicateurCirculaire } from "@/components/crm/BadgesPilotageCgp";
import {
  CHAMPS_SECONDE_PERSONNE, cleSecondePersonne, completudeBilan, estCleSecondePersonne,
  type ChampManquant, type SectionCompletude,
} from "@/lib/completude-bilan";
import { ChampAdresse } from "@/components/commun/ChampAdresse";
import { ValeurProposee } from "@/components/commun/ValeurProposee";
import { dejaEnPlaceSousLaCase, mentionVersementsEnPlace, versementsProgrammes } from "@/lib/versements-en-place";
import { detenteursDepuisLEtiquette, lignesRemplies, memeQueLeDepart, REF_ENFANT_SANS_ID } from "@/lib/detenteurs-bien";
import { revenusDuFoyerALaRetraite } from "@/lib/revenus-retraite";
import { RevenusALaRetraite } from "@/components/crm/RevenusALaRetraite";
import {
  revenusDuFoyerCalcules,
} from "@/lib/impot-revenu";
import type { PlafondsParAnnee } from "@/lib/plafonds-retraite";
import { CreditDuBien } from "@/components/crm/CreditDuBien";
import { ORIGINE_BIEN, dateDuCapitalSaisi } from "@/components/crm/FenetreCredit";
import {
  declarantsHandicapesDeLaFiche, formaterParts, foyerADeuxParts, partsCalculeesDeLaFiche, partsDeBaseDuFoyer,
  partsRetenuesDeLaFiche, partsSaisiesLisibles, plafonnementDuQuotient, type ReglagePlafonnement,
} from "@/lib/parts-fiscales";
import { FoyerSituationFamiliale } from "@/components/crm/FoyerSituationFamiliale";
import { BasculeFoyerEntete } from "@/components/crm/BasculeFoyerEntete";
import { ParMembre } from "@/components/crm/foyer/ParMembre";
import { RendezVousDuMembre } from "@/components/crm/foyer/RendezVousDuMembre";
import { MenuActionsFiche } from "@/components/crm/MenuActionsFiche";
import {
  BoutonPresentation, FournisseurPresentation, ecrirePresentation, lirePresentation, useSignalerPresentation,
} from "@/components/commun/ModePresentation";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { EtatVide } from "@/components/commun/EtatVide";
import { useHauteurGardee } from "@/hooks/useHauteurGardee";
import {
  DELAI_REESSAI_MS, DELAI_SAUVEGARDE_MS, IndicateurEnregistrement, type EtatEnregistrement,
} from "@/components/commun/IndicateurEnregistrement";
import type { MembreBilan } from "@/lib/membre-bilan";
import { EtatCivilMembre, etatCivilServi, useFichePropre } from "@/components/crm/foyer/EtatCivilMembre";
import { RetraiteMembre } from "@/components/crm/foyer/RetraiteMembre";
import { BilanConserveCard } from "@/components/crm/BilanConserveCard";
/* Réponses de questionnaires d'avant l'extraction, gardées telles quelles dans
   le bilan stocké (le PUT remplace le JSON entier) : plus aucun écran ne les lit. */
type ReponsesConservees = Record<string, unknown>;
import { clesCrm, useEtatLienDepot } from "@/hooks/useCrm";
import { useAncreSection } from "@/hooks/useAncreSection";
import { EcritureDuDossier, useEcritureDossier } from "@/hooks/useMoi";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { BusinessPotentielSection } from "@/components/crm/BusinessPotentielSection";
import { GesteFoyerContext, invaliderFoyer, useFoyer } from "@/hooks/useFoyer";
import {
  consignerVisiteFiche, lireVisiteFiche, nbPiecesNouvelles,
} from "@/lib/lien-depot-visite";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BandeauAnnulation, useAnnulation } from "@/components/commun/Annulation";
import { SqueletteFiche } from "@/components/commun/Squelettes";
import { fondreApresSquelette } from "@/lib/mouvement";
import { noteRegime, regimesProposes } from "@/lib/regimes-matrimoniaux";
import { ageDepuis } from "@/lib/age";
import { SocietesRattachees } from "@/components/crm/SocietesRattachees";
import { AuditSociete } from "@/components/crm/AuditSociete";
import { AjouterTitreAttribue, LignesTitresAttribues, titreVierge } from "@/components/crm/LignesTitresAttribues";
import { SyntheseGroupeSocietes } from "@/components/crm/SyntheseGroupeSocietes";
import { Champ, RangeeSouple } from "@/components/societe/champs";
import { BlocPlacements, type LignePlacement, type VersementComplementaire } from "@/components/crm/BlocPlacements";
import { EtiquettesDetenteur, type EnfantChoix } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { EtiquetteDetenteur, LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { TotalEtAjoutDuBloc } from "@/components/crm/LigneResume";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { PASTILLE_ETEINTE, PASTILLE_FOCUS, PASTILLE_RETENUE } from "@/lib/pastilles";
import { DetailBien, MODES_DETENTION, type DetailDuBien, type DetenteurBien } from "@/components/crm/DetailBien";
import { SynthesePatrimoine } from "@/components/crm/SynthesePatrimoine";
import { type LignePrevoyance } from "@/components/crm/BlocPrevoyance";
import { moderniserFiche } from "@/lib/fiche-ancienne";
import { amener } from "@/lib/amener";
import { Jauge } from "@/components/crm/Jauge";
import { AnneauPatrimoineFinancier } from "@/components/crm/AnneauPatrimoineFinancier";
import { decouvertFinancier, repartitionFinanciere } from "@/lib/objectifs-r1";
import { capaciteDuFoyer } from "@/lib/moyens-investissement";
import { MoyensInvestissement } from "@/components/crm/MoyensInvestissement";
import { BarresParPersonne, CLASSE_VOLET_BARRES } from "@/components/crm/BarresParPersonne";
import { ListeDispositifs } from "@/components/crm/ListeDispositifs";
import { lignesProposeesDesBiens } from "@/lib/dispositif-bien";
import { plafondDesNiches, sousPlafonnement, totalNiches, type Donation, type LigneDispositif } from "@/lib/bilan-fiscalite";
import { abattementsMicro, blocDuPlacement, decouvertsDuPatrimoine, patrimoineFinancier, repartitionPatrimoine, valeurDActif, type BlocPlacement } from "@/lib/bilan-patrimoine";
import {
  attributionEffectiveDuBien, CLE_ENFANTS, contributionsDuPatrimoineNet, detenteurDeLaListe as detenteurNommeParLaListe,
  partsDesDetenteurs, personneDuDetenteur, sciDuBien, type ResolutionDetenteurs,
} from "@/lib/patrimoine-par-detenteur";
import { detenteursDuFoyer, repartitionAffichable, repartitionParPersonne } from "@/lib/repartition-par-personne";
import {
  COMMUN_A_ATTRIBUER, detenteurApresChangement, detenteurParDefaut, detenteursAutorises, enCommunaute,
  NON_ATTRIBUE, personneDeLOnglet, supportIndividuel,
  cleEnfant, enfantDeLAttribution, estAttributionEnfant, LIBELLE_ENFANTS,
  type AttributionEnfant, type ContexteDetenteur, type NatureDetenue,
} from "@/lib/detenteur";
import { livretEnDouble } from "@/lib/livret-unique";
import { dansLOrdreDuFoyer, dansLOrdreDuFoyerSurPlace, parPosition } from "@/lib/ordre-foyer";

/* ═══════════════════════════════════════════════════════
   TYPES
   ═══════════════════════════════════════════════════════ */

type Civilite = "M." | "Mme" | "";
/* Les situations matrimoniales, élargies. Cinq
   valeurs ne suffisaient pas : ni le
   concubinage, ni une séparation en cours, ni un partenariat étranger
   n'avaient de case, et le conseiller cochait « Célibataire » faute de mieux
   , ce qui fausse le régime matrimonial autant que la transmission.

   ON AJOUTE, ON NE RETIRE JAMAIS : « Pacsé(e) », « Divorcé(e) » et
   « Veuf(ve) » sont déjà stockés sur des fiches. Les remplacer par les
   « Divorcé » et « Veuf » de la liste montrée laisserait un Select sans
   option correspondante sur ces fiches-là, et deux libellés pour la même
   chose sur les autres. Les doublons de la liste sont donc écartés, les
   formes déjà en base font foi. */
type SituationMatrimoniale =
  | "Aucune relation"
  | "Célibataire"
  | "Cohabitation"
  | "Décédé(e)"
  | "Divorce en cours"
  | "Divorcé(e)"
  | "En couple"
  | "Marié(e)"
  | "Pacsé(e)"
  | "Partenariat domestique"
  | "Remarié(e)"
  | "Séparé(e)"
  | "Union civile"
  | "Union libre"
  | "Veuf(ve)"
  | "";

/** Seules ces situations portent un régime matrimonial :
 *  célibataire, union libre, divorcé(e), veuf(ve) et toute autre n'en ont pas,
 *  le champ disparaît et la valeur est vidée. La situation vide reste ouverte
 *  (fiche d'un conjoint dont la situation n'est pas encore saisie). */

const SITUATIONS_AVEC_REGIME = new Set<SituationMatrimoniale>([
  "", "Marié(e)", "Pacsé(e)", "Remarié(e)", "Divorce en cours",
]);

/** Les six situations proposées à la saisie, et la cellule du conjoint
 *  qu'elles ouvrent : `lib/situation-familiale` (partagées avec la fenêtre de
 *  création d'un prospect). */
const SITUATIONS_PROPOSEES = SITUATIONS_A_LA_SAISIE as readonly SituationMatrimoniale[];

function situationsProposees(courante: SituationMatrimoniale): readonly SituationMatrimoniale[] {
  return courante !== "" && !SITUATIONS_PROPOSEES.includes(courante)
    ? [...SITUATIONS_PROPOSEES, courante]
    : SITUATIONS_PROPOSEES;
}

/** Dans l'ordre du menu : alphabétique, comme la liste montrée. */
export const SITUATIONS_MATRIMONIALES: SituationMatrimoniale[] = [
  "Aucune relation",
  "Célibataire",
  "Cohabitation",
  "Décédé(e)",
  "Divorce en cours",
  "Divorcé(e)",
  "En couple",
  "Marié(e)",
  "Pacsé(e)",
  "Partenariat domestique",
  "Remarié(e)",
  "Séparé(e)",
  "Union civile",
  "Union libre",
  "Veuf(ve)",
];

/** Les situations qui décrivent DEUX personnes ensemble aujourd'hui.
 *
 *  Elles commandent l'ouverture du volet conjoint et des attributions : une
 *  fiche « En couple » ou « Union libre » a un ménage à décrire, exactement
 *  comme une fiche mariée. Un divorce EN COURS y est encore (le régime
 *  produit ses effets tant qu'il n'est pas prononcé) alors qu'une
 *  séparation de fait n'y est plus, faute de contrat à liquider. */
const SITUATIONS_EN_COUPLE = new Set<SituationMatrimoniale>([
  "Cohabitation",
  "Divorce en cours",
  "En couple",
  "Marié(e)",
  "Pacsé(e)",
  "Partenariat domestique",
  "Remarié(e)",
  "Union civile",
  "Union libre",
]);
/* Un libellé de `lib/regimes-matrimoniaux.ts`, ou vide. */
type RegimeMatrimonial = string;
type StatutPro = "Salarié(e)" | "TNS" | "Fonctionnaire" | "Dirigeant(e) de société" | "Profession libérale" | "Demandeur d'emploi" | "Retraité(e)" | "Sans activité" | "";
type HorizonPlacement = "Court terme (< 3 ans)" | "Moyen terme (3-8 ans)" | "Long terme (> 8 ans)" | "";
/* Attribution d'une ligne de patrimoine : à qui du foyer appartient ce
   bien, ce placement, ce crédit, cette charge.

   Elle a été genrée (`Monsieur | Madame`), puis POSITIONNELLE (`personne1 |
   personne2`, pour les couples de même sexe). Elle nomme désormais une
   PERSONNE.

   Pourquoi une troisième forme : la position ne disait toujours
   pas QUI. L'attribution vit dans le volet COMMUN du bilan (servi depuis la
   ligne de référence du foyer) ; les deux blocs d'état civil qui seuls
   disaient qui est « personne1 » vivent dans le volet PERSONNEL, propre à
   chaque ligne, et ne peuvent pas être partagés (l'état civil reste
   individuel). Le même octet stocké désignait donc deux
   personnes différentes selon la fiche par laquelle on entrait : un bilan à
   50 000 / 300 000 se lisait « A 50 000, B 300 000 » d'un côté
   et « B 50 000, Personne 2 300 000 » de l'autre.

   La valeur stockée reste une CLÉ OPAQUE à compatibilité ascendante, patron
   déjà appliqué deux fois ici (`{salutation}` -> `{bonjour_prenom}`, la case
   commune des trois cases) :
   - `personne:<identifiant>` et `Commun` sont les seules valeurs ÉCRITES
     dès qu'un foyer nomme ses membres ;
   - `personne1` / `personne2` restent écrites hors foyer (le conjoint saisi
     à la main n'a pas d'identifiant) et LUES pour toujours ;
   - `Monsieur` et `Madame` sont LUES pour toujours, jamais proposées. Elles
     sont dans le JSON des fiches anciennes, et **aucune n'est
     réécrite** : pas de migration du JSONB, aucune valeur perdue ;
   - la traduction vers une identité ne se fait QUE lorsqu'elle est
     certaine. Sinon la valeur reste telle quelle et n'affiche aucune
     pastille sélectionnée : une attribution de patrimoine mal réassignée est
     une faute que personne ne verrait passer. */
type PositionAttribution = "personne1" | "personne2" | "Commun";
type AttributionHeritee = "Monsieur" | "Madame";
/** L'attribution ancrée sur l'identité : `personne:<uuid>`. */
type AttributionMembre = `personne:${string}`;
/* Un contrat au nom d'un enfant, `enfant:<id>` (`lib/detenteur`). */
type Attribution = PositionAttribution | AttributionHeritee | AttributionMembre | AttributionEnfant;
/** Ce que l'écran manipule : la cible RÉSOLUE d'une attribution, dans le
 *  contexte de la fiche ouverte. `Commun`, un membre du foyer, ou l'un des
 *  deux blocs d'état civil quand il n'y a pas de foyer. */
export type CibleAttribution = PositionAttribution | AttributionMembre | AttributionEnfant;

/* Les six charges annuelles du foyer, nommées une fois : le rendu et le
   total lisent la même liste, un champ ajouté ne peut pas être filtré à
   l'écran et compté dans le total. Chacune a son jumeau `...Attribution`. */
type ChampCharge =
  | "impotRevenu" | "taxeFonciere" | "chargesEmprunt"
  | "loyerCharges" | "pensionsAlimentaires" | "autresCharges"
  | "salariesDomicile" | "donsAssociations" | "prevoyanceCharges";

/* ─── Les montants qui se saisissent en TROIS cases ───

   Pour le patrimoine financier (liquidités, comptes courants, effort
   d'épargne mensuel), un foyer saisit trois montants : un par personne et
   un commun.

   Un montant scalaire ne se saisit donc plus en UNE case accompagnée d'une
   pastille d'attribution, mais en TROIS. Hors foyer, une seule case, sans
   pastille : rien ne change.

   FORME STOCKÉE, et c'est le point qui décide de tout : **la case commune
   garde le nom historique** (`liquidites`), deux clés s'AJOUTENT
   (`liquiditesPersonne1`, `liquiditesPersonne2`). Aucun renommage, aucune
   migration du JSONB, aucune fiche existante réécrite, et la somme des
   trois vaut, sur une fiche ancienne, exactement l'ancien scalaire.
   C'est cette invariance qui permet à tous les lecteurs (les tuiles de la
   Base client, le bilan conservé, les totaux de la fiche) de passer à une
   somme sans reprise de données.

   La valeur d'une fiche existante est REPOSITIONNÉE À LA LECTURE dans la
   case que son attribution désigne (`projeterMontantsHerites`), jamais par
   une écriture : ouvrir une fiche ne l'enregistre pas.

   Ce qui garde UNE case : la FISCALITÉ (`impotRevenu`,
   `revenuFiscalReference`, `ifiMontant`) : un couple
   marié ou pacsé fait UNE déclaration, trois cases n'y voudraient rien
   dire. Et les LIGNES de tableau (biens, placements, crédits, sociétés)
   gardent leur pastille : une ligne appartient à quelqu'un, elle ne se
   découpe pas.

   `valorisationSociete` en est SORTIE : le patrimoine
   professionnel est devenu une liste de sociétés, chacune avec sa
   valorisation et son attribution. Ses trois clés restent lues pour
   toujours, elles sont ce qui convertit une fiche ancienne. */
export type ChampTroisCases =
  | "liquidites" | "effortEpargneMensuel" | "epargnePrecaution"
  | "taxeFonciere" | "chargesEmprunt"
  | "loyerCharges" | "pensionsAlimentaires" | "autresCharges"
  | "salariesDomicile" | "donsAssociations" | "prevoyanceCharges";

/** Les trois clés d'un montant, dans l'ordre des cases à l'écran. */
export function casesDuMontant(
  champ: ChampTroisCases,
): [`${ChampTroisCases}Personne1`, `${ChampTroisCases}Personne2`, ChampTroisCases] {
  return [`${champ}Personne1`, `${champ}Personne2`, champ];
}

export const CHAMPS_TROIS_CASES: readonly ChampTroisCases[] = [
  "liquidites", "effortEpargneMensuel", "epargnePrecaution",
  "taxeFonciere", "chargesEmprunt",
  "loyerCharges", "pensionsAlimentaires", "autresCharges",
  "salariesDomicile", "donsAssociations", "prevoyanceCharges",
];

function estTroisCases(champ: string): champ is ChampTroisCases {
  return (CHAMPS_TROIS_CASES as readonly string[]).includes(champ);
}

/* Cinq statuts, ceux qui orientent la vente.
   Les autres valeurs du type restent lues : une fiche qui les porte les
   retrouve dans le menu (`statutsProposes`). */
const STATUTS_PRO_PROPOSES: StatutPro[] = [
  "Salarié(e)", "TNS", "Dirigeant(e) de société", "Demandeur d'emploi", "Retraité(e)",
];

function statutsProposes(courant: StatutPro): StatutPro[] {
  return courant !== "" && !STATUTS_PRO_PROPOSES.includes(courant)
    ? [...STATUTS_PRO_PROPOSES, courant]
    : STATUTS_PRO_PROPOSES;
}

/* LE PATRIMOINE PROFESSIONNEL S'OUVRE SUR CES DEUX STATUTS : l'étiquette
   revient, mais seulement quand l'état civil dit qu'il y a
   une entreprise à étudier. */
const STATUTS_DIRIGEANT_OU_TNS: readonly string[] = ["TNS", "Dirigeant(e) de société"];

/** Un membre du foyer est-il Dirigeant ou TNS ? */
function dirigeantOuTns(statuts: (string | undefined)[]): boolean {
  return statuts.some((statut) => STATUTS_DIRIGEANT_OU_TNS.includes(statut ?? ""));
}

export type PersonneData = {
  civilite: Civilite;
  nom: string;
  nomNaissance: string;
  prenom: string;
  /* Deuxième et troisième prénoms. Un seul
     champ libre plutôt que trois cases : l'état civil français n'en borne
     pas le nombre, et les documents réglementaires les reprennent tels
     qu'ils figurent sur la pièce d'identité, séparés par des virgules. */
  /* LES DEUXIÈME ET TROISIÈME PRÉNOMS NE SE SAISISSENT PLUS (aucun
     partenaire ne les exige). La clé reste dans le
     type, et c'est délibéré : elle est déployée, le PUT renvoie `donnees` en
     ENTIER, et la retirer effacerait au premier enregistrement ce que les
     fiches portent déjà. Elle n'est plus ni affichée ni proposée. */
  autresPrenoms: string;
  dateNaissance: string;
  lieuNaissance: string;
  nationalite: string;
  /* LES DEUX FAITS QUI FONT SORTIR LE LCB-FT : la résidence fiscale hors
     de France et la PPE se
     lisent ICI, dans l'état civil, et le serveur décide seul si le contrôle
     est dû. Ils n'étaient saisis nulle part ailleurs que dans le contrôle
     lui-même, ce qui ne pouvait pas le déclencher. Codes de
     `residenceFiscale` : ceux du questionnaire LCB-FT (`france`, `ue_eee`,
     `hors_ue`), pour que la réponse se pré-remplisse sans traduction.
     « France » par défaut, modifiable ; une fiche
     ancienne restée vide se lit « France » (`assemblerFiche`). */
  residenceFiscale: ResidenceFiscale;
  ppe: boolean;
  /* CONDITIONS PARTICULIÈRES : PPE, handicap,
     tutelle et curatelle se cochent ensemble, en fin d'état civil. Les trois
     derniers sont neufs (la fiche est un document libre, aucune migration). */
  handicap: boolean;
  sousTutelle: boolean;
  sousCuratelle: boolean;
  habilitationFamiliale: boolean;
  pieceIdentite: string;
  numPiece: string;
  telephone: string;
  email: string;
  statutPro: StatutPro;
  profession: string;
  employeur: string;
  secteurActivite: string;
  /* Si « Retraité(e) », et l'âge envisagé pour l'approche retraite et PER. */
  ancienneProfession: string;
  ageDepartRetraite: string;
  /** Pension de retraite estimée (€/an), facultative, d'après Info Retraite. */
  pensionRetraiteEstimee?: string;
  /* LE DOMICILE DE CETTE PERSONNE, vide tant qu'il est celui du foyer
     (des conjoints peuvent habiter deux maisons différentes). */
  lieuDomicile: string;
  /* La résidence fiscale n'a une adresse à elle
     que si la case est cochée ; sinon, c'est le domicile. */
  residenceFiscaleAutreAdresse?: boolean;
  adresseFiscale?: string;
  codePostalFiscal?: string;
  villeFiscale?: string;
  revenuAnnuel: string;
  /* Deux recueils de la procédure IAS : le bilan
     signé vaut KYC, il porte le niveau d'éducation et les contrats
     d'assurance déjà détenus (nature, risques couverts). */
  niveauEtudes: NiveauEtudes;
  assurancesDetenues: string;
};

type NiveauEtudes = "" | "aucun" | "cap_bep" | "bac" | "bac_2" | "bac_3_4" | "bac_5";

type ResidenceFiscale = "france" | "ue_eee" | "hors_ue" | "";

const RESIDENCES_FISCALES: { code: ResidenceFiscale; libelle: string }[] = [
  { code: "france", libelle: "France" },
  { code: "ue_eee", libelle: "Union européenne ou EEE, hors France" },
  { code: "hors_ue", libelle: "Hors Union européenne" },
];

export const defaultPersonne: PersonneData = {
  civilite: "", nom: "", nomNaissance: "", prenom: "", autresPrenoms: "", dateNaissance: "", lieuNaissance: "",
  nationalite: "Française", residenceFiscale: "france", ppe: false, handicap: false, sousTutelle: false, sousCuratelle: false, habilitationFamiliale: false, pieceIdentite: "", numPiece: "", telephone: "", email: "",
  statutPro: "", profession: "", employeur: "", secteurActivite: "", ancienneProfession: "", ageDepartRetraite: "", lieuDomicile: "", revenuAnnuel: "",
  niveauEtudes: "", assurancesDetenues: "",
};

/* UNE PERSONNE RATTACHÉE : un enfant ou un autre proche.
   `anneeNaissance` garde son nom (le bilan imprimé et l'analyse des rendez-vous
   la lisent) et admet désormais une date complète. Les trois dernières clés
   sont absentes des fiches d'avant : facultatives, comme ce qui est stocké. */
export type Enfant = {
  /** Identifiant stable : les donations s'y rattachent sans dépendre du prénom. */
  id?: string;
  prenom: string; anneeNaissance: string; aCharge: boolean;
  lien?: "enfant" | "autre";
  /** Enfant commun, ou d'une précédente union. */
  filiation?: "" | "commun" | "precedente_union";
  handicap?: boolean;
  /** Garde alternée : l'enfant ne compte que pour moitié dans les parts. */
  gardeAlternee?: boolean;
};

/** Le nombre de personnes à charge se calcule depuis la liste. */
function nombrePersonnesACharge(enfants: Enfant[]): number {
  return enfants.filter((e) => e.aCharge).length;
}
/* Une société du patrimoine professionnel. Quand les deux personnes sont
   entrepreneurs, chacune a ses sociétés, et l'on choisit lesquelles sont
   individuelles et lesquelles sont communes.

   MÊME PATRON que `biensImmobiliers`, `placementsFinanciers` et
   `creditsEnCours` : une LIGNE, une attribution, une pastille. Le
   patrimoine professionnel était jusque-là UNE société décrite par des
   champs plats, dont la valorisation se découpait en trois cases, ce qui
   revenait à partager la même boîte entre les deux conjoints. Deux
   entrepreneurs ont deux sociétés, pas une moitié chacun.

   `parts` (le % de détention) reste par société et ne se découpe pas : ce
   n'est pas un montant. */
/* Le type, l'ordre des lignes, les quatre colonnes et leurs deux fonctions
   (`exerciceVierge`, `exercicesDe`) vivent dans `lib/exercices-societe` : la
   fiche société les SAISIT et les lit.
   Une définition par écran avait perdu quatre champs en route (résultat
   courant, IS, BFR, matelas). */

/** La nature RÉELLE d'une société, lue en croisant Kbis, statuts et bilan
 *  (bilan dirigeant). Elle ne se déduit pas de la forme juridique :
 *  une SAS peut être une exploitation comme une holding, et c'est cette
 *  nature-là qui décide de ce qu'on propose. */
export type NatureSociete =
  | "" | "exploitation" | "holding" | "civile" | "coquille" | "osbl";

export type SocietePro = {
  /* Identifiant STABLE de la ligne. L'index du tableau ne peut
     pas jouer ce rôle : il glisse dès qu'une société est supprimée, et la
     fiche société pointerait alors la voisine. Absent sur une ligne
     ancienne : il se pose au moment où on lui ouvre une fiche. */
  id?: string;
  nom: string;
  forme: string;
  valorisation: string;
  /* Le rôle de la personne dans la société. */
  role?: "" | "dirigeant" | "associe";
  /* La fiche d'une société DÉJÀ dans l'outil, rattachée à cette personne : nom,
     forme et valorisation se relisent à sa source (`bilan_foyer`). */
  societeFicheId?: string;
  /* Le % de détention. C'est la « DÉTENTION (%) » du PDF : le champ existait
     déjà, on ne l'a pas dédoublé. */
  parts: string;
  attribution: Attribution;
  /* Volet dirigeant de la société.
     FACULTATIFS DANS LE TYPE, et pas seulement à l'écran : une société
     ancienne ne porte aucune de ces clés, et `FicheData`
     décrit ce qui est STOCKÉ, pas ce qu'on aimerait y trouver. Les rendre
     obligatoires ferait mentir le type sur toutes les fiches existantes. */
  /* CE QUE L'ENTREPRISE FAIT, en clair (son activité). Le menu de nature
     disait la CATÉGORIE de l'entité, jamais son métier : deux SAS de
     bâtiment et de conseil s'y lisaient pareil. */
  activite?: string;
  /* LA NATURE RÉELLE, gardée à côté (« nature à rajouter aussi », même
     jour). Les deux répondent à deux questions différentes, et c'est
     pourquoi elles cohabitent : `activite` dit le métier, `nature` dit ce
     qu'est l'entité pour le conseil. Une SAS peut être une exploitation
     comme une holding, et c'est cette nature-là qui décide de ce qu'on
     propose.

     Elle reste la SEULE source du « est-ce une holding » : le volet holding,
     l'ordre des tableaux de synthèse et la lecture du schéma la lisent tous.
     Une case à cocher en plus aurait permis d'être une exploitation ET une
     holding. */
  nature?: NatureSociete;
  /* PAR QUI ELLE EST DÉTENUE (en direct, ou
     par une autre société de la liste, pour rattacher les sociétés entre
     elles). Vide = en direct par la personne physique ; sinon
     l'`id` d'une AUTRE société de la liste.

     Un identifiant, jamais un nom : renommer une société dans son entête
     casserait le lien, et c'est justement le champ qu'on renomme le plus.
     C'était du texte libre (« préciser laquelle »), que rien ne pouvait
     relier ni dessiner. */
  detenuPar?: string;
  /* LES AUTRES DÉTENTEURS, en parallèle du principal (une SCI détenue
     à 95 % par la holding et à 5 % en direct par la personne physique
     a deux associés). Même forme que
     le lien principal : `detenuPar` vide = en direct, sinon l'`id` d'une
     autre société ; `parts` le pourcentage de CE lien. Le total détenu est
     la somme (`partsTotales`), et c'est lui que la quote-part lit.

     Une liste à côté du couple existant, et non une liste unique qui le
     remplacerait : toutes les fiches portent `detenuPar` / `parts`, et un
     lien unique reste le cas courant. */
  autresDetenteurs?: { detenuPar: string; parts: string }[];
  siret?: string;
  siegeAdresse?: string;
  siegeCodePostal?: string;
  siegeCommune?: string;
  dateCreation?: string;
  dateCloture?: string;
  banquePrincipale?: string;
  exercices?: ExerciceSociete[];
  /* Volet holding : sans objet sur une exploitation, l'écran ne le montre
     que si la nature l'appelle. */
  holdingRevenusCommerciaux?: string;
  holdingRevenusDividendes?: string;
  holdingPartCommerciale?: string;
  /* Ce que la société fait remonter au dirigeant : dividendes, management
     fees, rémunération de mandat, loyers, compte courant. Texte libre, avec
     le point de vigilance du PDF affiché à côté. */
  remontees?: string;
  /* « RÔLE ET RÉMUNÉRATION DU DIRIGEANT DANS CHACUNE ». Ces quatre-là sont
     par SOCIÉTÉ et pas par personne : « un dirigeant peut être TNS sur une entité
     et assimilé salarié sur une autre ». Les poser sur la fiche aurait
     forcé un statut unique là où il y en a deux.

     C'est ce statut qui conditionne le volet retraite et prévoyance, traité
     dans un document séparé : il ne se devine pas, il se saisit. */
  mandatExerce?: string;
  /* QUI TOUCHE LA RÉMUNÉRATION : la rémunération appartient à une
     personne précise, pas au foyer.

     L'`attribution` de la société dit qui en DÉTIENT les parts ; elle ne dit
     pas qui tient le mandat. Une société détenue en commun paie sa
     rémunération à UNE personne, et c'est elle qui la déclare. Les deux
     s'étaient confondus, et toutes les rémunérations remontaient au foyer.
     Vide : on retombe sur l'attribution, faute de mieux. */
  dirigeantTitulaire?: string;
  statutSocialDirigeant?: string;
  remunerationDirigeant?: string;
  dividendesPercus?: string;
};

/* DES AGA ET DES BSPCE : les titres d'une société
   qui n'est pas forcément la sienne (le salarié, le cadre dirigeant). Ils vivent
   au patrimoine personnel, à côté des titres de sociétés, et comptent comme eux
   pour leur valeur estimée (`donnees_bilan.titres_attribues` au serveur). Un
   Dirigeant ou un TNS peut les rattacher à sa propre société : `societeId` est
   alors l'`id` de la ligne `societes[]`, et son nom se lit à jour sur elle. */
/** Le repère d'une société sans `id`, le temps de lui en donner un. */
const RANG_SOCIETE = "rang:";
/* « Autre » : un titre attribué qui n'est ni une AGA ni un BSPCE. */
export type TypeTitreAttribue = "AGA" | "BSPCE" | "Autre";
export const TYPES_TITRE_ATTRIBUE: readonly TypeTitreAttribue[] = ["AGA", "BSPCE", "Autre"];
export type TitreAttribue = {
  id: string;
  /** Vide sur un titre neuf, tant que le type n'est pas choisi dans la fenêtre. */
  type: TypeTitreAttribue | "";
  /** La société émettrice, en clair. */
  societe: string;
  societeId?: string;
  /** Le nombre de titres, facultatif. */
  nombre: string;
  /** La valeur estimée, en euros : c'est elle qui compte au patrimoine. */
  valeur: string;
  attribution: Attribution;
  /** La note du CGP, interne, jamais imprimée. */
  note?: string;
};

/* Les statuts sociaux du dirigeant, PAR SOCIÉTÉ : le mandat compte peu,
   c'est le statut qui compte. Quatre valeurs courtes.

   Les fiches anciennes portent des libellés longs (« TNS (gérant
   majoritaire de SARL/EURL, ...) ») : ils se lisent toujours, par leur
   début (`statutSocialCourt`), et se réécrivent courts à la première
   correction. Aucune reprise de données pour un libellé. */
export const STATUTS_SOCIAUX_DIRIGEANT = [
  "TNS",
  "Assimilé salarié",
  // Ce n'est pas un statut social au sens de
  // la Sécurité sociale, et c'est bien pour ça qu'il doit figurer : le
  // dirigeant qui FACTURE une entité depuis une autre n'y a ni mandat ni
  // rémunération, et sans cette ligne on lui en inventait un.
  "Facturation",
  // Un associé qui ne tire rien de la société : ni rémunération, ni
  // facturation. Le montant n'a alors pas d'objet.
  "Aucun",
] as const;

/** Le statut court d'une valeur stockée, longue ou courte ; la chaîne vide
 *  quand rien n'est saisi ou que la valeur ne se reconnaît pas. */
export function statutSocialCourt(statut: string | undefined): string {
  const propre = (statut ?? "").trim();
  return STATUTS_SOCIAUX_DIRIGEANT.find((s) => propre.startsWith(s)) ?? "";
}

/** LE TYPE DE REVENU se déduit du statut, il ne se choisit pas : sous
 *  facturation, le montant est un montant facturé ; sous TNS ou assimilé
 *  salarié, c'est une rémunération. Sous « Aucun », le montant n'a pas
 *  d'objet.
 *
 *  RIEN TANT QUE LE STATUT N'EST PAS POSÉ : la colonne reste vide, puis se
 *  remplit seule. La cellule rendait
 *  « Rémunération ou facturation » sur toutes les lignes neuves : une
 *  valeur par défaut qui se lit comme une réponse alors qu'elle n'énumère
 *  que les possibles. */
export function typeDeRevenu(statut: string | undefined): string {
  switch (statutSocialCourt(statut)) {
    case "TNS": return "Rémunération de gérance";
    case "Assimilé salarié": return "Salaire de mandataire";
    case "Facturation": return "Montant facturé";
    case "Aucun": return "Aucun revenu";
    default: return "";
  }
}

/* `note`, la note du CGP, interne, jamais imprimée. */
type BienImmobilier = DetailDuBien & { type: string; description: string; valeur: string; creditRestant: string; loyerMensuel: string; attribution: Attribution; note?: string };
type PlacementFinancier = LignePlacement & { attribution: Attribution };
/** Les trois listes de l'étiquette Fiscalité. */
const CLES_DISPOSITIFS = ["dispositifsDeductions", "dispositifsReductions", "dispositifsCredits"] as const;
type CreditEnCours = { type: string; capitalRestant: string; mensualite: string; echeanceFin: string; attribution: Attribution };

export type FicheData = {
  // Foyer
  personne1: PersonneData;
  personne2: PersonneData;
  situationMatrimoniale: SituationMatrimoniale;
  regimeMatrimonial: RegimeMatrimonial;
  /** Date du mariage ou du PACS : saisie
   *  avec le conjoint dès que la situation est « Marié » ou « Pacsé ». */
  dateUnion: string;
  /** Le conjoint PRÉCÉDENT d'une personne divorcée ou veuve.
   *  Champs à part et non `personne2` : le bilan imprime la seconde personne du
   *  foyer, et un ex-conjoint n'en est pas une. */
  ancienConjointNom: string;
  ancienConjointPrenom: string;
  ancienConjointDateNaissance: string;
  enfants: Enfant[];
  personnesACharge: string;
  adresse: string;
  codePostal: string;
  ville: string;
  // Patrimoine
  biensImmobiliers: BienImmobilier[];
  residencePrincipaleLocataire: boolean;
  loyerRP: string;
  placementsFinanciers: PlacementFinancier[];
  /* Trois cases : `liquidites` est la case COMMUNE
     (nom historique, jamais renommé), les deux suivantes celles des
     membres. Même patron pour les sept autres montants de `ChampTroisCases`.
     `liquiditesAttribution` n'est plus écrite : elle reste LUE pour
     toujours, c'est elle qui dit dans quelle case atterrit le montant d'une
     fiche ancienne. */
  liquidites: string;
  liquiditesPersonne1: string;
  liquiditesPersonne2: string;
  liquiditesAttribution: Attribution;
  /* Ce que le client déclare pouvoir épargner par mois. Un FLUX, jamais
     un stock : il n'entre dans aucun total
     de patrimoine. Il se lit en regard de la PP mensuelle déjà placée
     chez nous, pour savoir ce qu'il reste à aller chercher.
     Trois cases, comme les liquidités. Il n'a jamais porté d'attribution
     (la capacité d'investissement est commune par nature), donc rien à
     repositionner : son montant d'hier reste dans la case commune. */
  effortEpargneMensuel: string;
  effortEpargneMensuelPersonne1: string;
  effortEpargneMensuelPersonne2: string;
  /** Le Total foyer saisi à la main (`lib/moyens-investissement`). */
  effortEpargneMensuelFoyer: string;
  /* L'ÉPARGNE DE PRÉCAUTION CONSTITUÉE.
     Un montant saisi, à côté des deux autres.
     Le tableau des supports de liquidités la CALCULAIT, support par support
     et part par part : dix colonnes pour un chiffre que le conseiller
     connaît, et que personne ne remplissait. Ce tableau ne se rend plus ;
     ses clés (`liquiditesSupports`, `precautionCible*`) restent en base et
     ne sont pas purgées, même doctrine que partout ici. */
  epargnePrecaution: string;
  epargnePrecautionPersonne1: string;
  epargnePrecautionPersonne2: string;
  /* Le patrimoine professionnel : une LISTE de sociétés.
     C'est elle, et elle seule, qui porte le patrimoine
     professionnel du foyer.
     Les six clés qui suivent sont l'ANCIENNE forme (une société décrite par
     des champs plats, valorisation en trois cases). Elles ne sont plus
     jamais écrites par cet écran mais restent LUES pour toujours : ce sont
     elles qui convertissent une fiche ancienne en liste
     (`projeterSocietes`), et les garder dans le type empêche
     l'enregistrement de les effacer d'une fiche que personne n'a rouverte. */
  societes: SocietePro[];
  /* Les AGA et BSPCE du patrimoine personnel. */
  titresAttribues: TitreAttribue[];
  /* LA SYNTHÈSE DU GROUPE, une fois pour toutes les sociétés : ces
     éléments suivent la liste des sociétés, ce n'est pas une saisie par
     société.

     Le volet dirigeant décrit UNE personne qui tient
     plusieurs entités : il n'y a qu'un dirigeant, donc qu'une lecture de sa
     situation, qu'une question ouverte et qu'un jeu d'objectifs.

     Les tableaux de synthèse, eux, ne se stockent PAS : ils se déduisent des
     sociétés. Stocker un tableau qu'on recalcule, c'est se donner deux
     vérités qui divergent à la première correction. */
  questionOuverteDirigeant: string;
  /* LES OBJECTIFS SONT DES LIGNES : un
     libellé, un horizon, un montant. Une fiche ancienne porte encore une
     liste de libellés ; `assemblerFiche` la relit, `lib/objectifs`. */
  objectifsEntreprise: LigneObjectif[];
  objectifsEntrepriseCommentaire: string;
  lectureSituation: string;
  fluxIntersocietes: string;
  detientSociete: boolean;
  nomSociete: string;
  formeSociete: string;
  valorisationSociete: string;
  valorisationSocietePersonne1: string;
  valorisationSocietePersonne2: string;
  partsSociete: string;
  societeAttribution: Attribution;
  creditsEnCours: CreditEnCours[];
  /* LES REVENUS PAR CATÉGORIE FISCALE : savoir si c'est traitements et
     salaires, BNC ou BIC compte beaucoup.

     Clé NEUVE : `personne.revenuAnnuel` reste écrit et lu, c'est lui qui
     rend lisibles les fiches anciennes (elles se projettent en une
     ligne de salaire tant qu'aucune n'est saisie). Les lignes DÉRIVÉES
     (rémunérations et dividendes des sociétés, loyers des biens) ne sont
     jamais stockées ici : elles se recalculent depuis leur source. */
  revenus: LigneRevenu[];
  /* LES LIQUIDITÉS EN SUPPORTS, ET L'ÉPARGNE DE PRÉCAUTION.

     Clés NEUVES : les trois cases de `liquidites` restent écrites et
     lues, elles se projettent en supports tant qu'aucun n'est saisi.
     L'affectation est PARTIELLE (un livret n'est pas tout ou rien), et c'est
     le MOBILISABLE qui alimente une proposition, jamais le total. */
  liquiditesSupports: SupportLiquidite[];
  /* LES CRÉDITS COMPLETS.
     `creditsEnCours` reste écrit et lu : ses lignes se projettent en
     crédits INCOMPLETS, sans qu'aucune valeur soit reconstituée. */
  credits: Credit[];
  /* LA RETRAITE. Les DROITS se lisent du relevé de carrière, ils ne se
     recalculent pas : l'âge du taux plein et les trimestres requis
     dépendent de la loi et de la caisse, et changent à chaque réforme. */
  retraiteDroits: DroitsRetraite[];
  retraitePensions: PensionRetraite[];
  retraiteProduits: ProduitRetraite[];
  retraiteCibleMode: string;
  retraiteCibleMontant: string;
  retraiteCibleTauxPct: string;
  retraiteRevenusComplementaires: string;
  precautionCibleMode: "auto" | "manuelle";
  precautionCibleManuelle: string;
  /* Charges foyer. Chacune s'attribuait par une pastille (patrimoine,
     revenus et fiscalité se séparent) ; cinq d'entre elles sont passées à
     trois cases, la pastille en moins. Les REVENUS, eux, sont déjà
     séparés par construction (`personne1.revenuAnnuel` /
     `personne2.revenuAnnuel`).
     `impotRevenu` fait exception et GARDE une case : c'est de la fiscalité,
     et un couple marié ou pacsé fait une déclaration. Sa pastille est
     retirée : l'impôt est celui du foyer fiscal, et
     `impotRevenuAttribution` n'est plus lue à l'écran.
     Les clés `...Attribution` ne sont plus écrites pour les cinq autres,
     elles restent LUES pour repositionner les fiches anciennes. */
  impotRevenu: string;
  impotRevenuAttribution: Attribution;
  taxeFonciere: string;
  taxeFoncierePersonne1: string;
  taxeFoncierePersonne2: string;
  taxeFonciereAttribution: Attribution;
  chargesEmprunt: string;
  chargesEmpruntPersonne1: string;
  chargesEmpruntPersonne2: string;
  chargesEmpruntAttribution: Attribution;
  loyerCharges: string;
  loyerChargesPersonne1: string;
  loyerChargesPersonne2: string;
  loyerChargesAttribution: Attribution;
  pensionsAlimentaires: string;
  pensionsAlimentairesPersonne1: string;
  pensionsAlimentairesPersonne2: string;
  pensionsAlimentairesAttribution: Attribution;
  autresCharges: string;
  autresChargesPersonne1: string;
  autresChargesPersonne2: string;
  autresChargesAttribution: Attribution;
  /** Le libellé de « Autre », en champ libre. */
  autresChargesLibelle: string;
  /** Les lignes « Autre » ajoutées avec le « + ». */
  autresChargesLignes?: AutreCharge[];
  /** Les supports R1 / R2 générés (nom, type, date). */
  /** `lien` : le lien du support généré ; absent pour un support ancien. */
  supportsGeneres?: { id: string; nom: string; type: "R1" | "R2"; date: string; lien?: string }[];
  salariesDomicile: string;
  salariesDomicilePersonne1: string;
  salariesDomicilePersonne2: string;
  salariesDomicileAttribution: Attribution;
  donsAssociations: string;
  donsAssociationsPersonne1: string;
  donsAssociationsPersonne2: string;
  donsAssociationsAttribution: Attribution;
  /** La prévoyance est une ligne des charges récurrentes (€/an). */
  prevoyanceCharges: string;
  prevoyanceChargesPersonne1: string;
  prevoyanceChargesPersonne2: string;
  prevoyanceChargesAttribution: Attribution;
  /** Une ligne par personne (`attribution`), commune au foyer. */
  prevoyances: LignePrevoyance[];
  /* Fiscalité. Seuls les deux champs porteurs d'un MONTANT s'attribuent : le
     revenu fiscal de référence et l'IFI. La TMI est un taux, le nombre de
     parts un compte, les dispositifs du texte libre : les attribuer
     n'aurait aucun sens. Défaut « Commun », qui est la valeur juste pour un
     couple marié ou pacsé (un seul foyer fiscal) ; le partage sert l'année
     d'union ou de séparation, où les deux sont imposés séparément. */
  tmi: string;
  /** Plus à l'écran : lu sur l'avis (bandeau des pièces). Une fiche
   *  sans revenus saisis le lit comme revenus du foyer (grisé, base de l'impôt). */
  revenuFiscalReference: string;
  revenuFiscalReferenceAttribution: Attribution;
  /** « Revenus du foyer » saisis, qui primaient sur
   *  la somme calculée depuis « Revenus ». Plus lus :
   *  le total ne se modifie pas à la main. Gardés en base, jamais détruits. */
  revenusFoyer?: string;
  /** Le revenu imposable de l'avis,
   *  saisi par le CGP, base de l'escalier indicatif du barème. Facultatif :
   *  absent des fiches anciennes. */
  revenuImposable?: string;
  /** Les parts RETENUES, écrites à chaque enregistrement (`partsRetenues`) : la
   *  saisie de l'avis, sinon celles de l'état civil. Lues par le bilan imprimé. */
  nbParts: string;
  /** Les parts de l'avis, saisies par le CGP
   *  (garde alternée, invalidité, parent isolé) ; vide, l'état civil décide.
   *  Facultatif : absent des fiches anciennes. */
  nbPartsSaisi?: string;
  /** Parent isolé : élève seul ses enfants (+0,5 part). Facultatif : absent des fiches d'avant. */
  parentIsole?: boolean;
  /** Le plafond d'épargne retraite, par année (2026 à 2023), saisi à la main. */
  plafondsRetraiteAnnees?: PlafondsParAnnee;
  /** Couple : plafonds du déclarant 2, séparés (enveloppe personnelle). */
  plafondsRetraiteAnneesDeclarant2?: PlafondsParAnnee;
  /** Les blocs sans objet, validés par « Aucun » (immobilier, crédit...). */
  blocsSansObjet?: string[];
  /** Le suivi des démarches (côté CGP, hors bilan imprimé). */
  demarches?: Demarche[];
  ifi: boolean;
  ifiMontant: string;
  ifiMontantAttribution: Attribution;
  /** Contribution sur les hauts revenus, case et montant. Facultatifs : absents des fiches anciennes. */
  cehr?: boolean;
  cehrMontant?: string;
  /* Le texte libre d'avant : il reste lisible sur la fiche qui le porte. */
  dispositifsFiscaux: string;
  /* LES LEVIERS : l'imposition des loyers, les trois
     listes de dispositifs et le cumul des plafonds d'épargne retraite.
     `impotFonciers`, `regimeFonciers`, `impotBic`, `regimeBic` ne sont plus
     écrits ni lus : gardés en base. */
  impotFonciers: string;
  regimeFonciers: "" | "micro" | "reel";
  impotBic: string;
  regimeBic: "" | "micro" | "reel";
  dispositifsDeductions: LigneDispositif[];
  dispositifsReductions: LigneDispositif[];
  dispositifsCredits: LigneDispositif[];
  plafondEpargneRetraite: string;
  /* LES MOYENS D'INVESTISSEMENT, en tête des objectifs : l'épargne que le client
     accepte d'intégrer aux préconisations (la capacité mensuelle est
     `effortEpargneMensuel`). */
  epargneDisponibleInvestir: string;
  /** L'enveloppe de chaque personne ; `epargneDisponibleInvestir`
   *  en est le Total foyer saisi (`lib/moyens-investissement`). */
  epargneDisponibleInvestirPersonne1: string;
  epargneDisponibleInvestirPersonne2: string;
  /** Les donations réalisées, au niveau du foyer. */
  donations: Donation[];
  // Objectifs
  objectifs: LigneObjectif[];
  objectifsPrecisions: string;
  /* `horizonPlacement` N'EST PLUS AFFICHÉ : l'horizon
     vit par ligne, il n'y en a plus un seul pour toute la fiche. Il reste
     dans le type pour que l'enregistrement (remplacement intégral du JSON)
     ne l'efface pas des fiches déjà remplies, comme les questionnaires
     maison, et le bilan l'imprime encore quand aucune ligne ne porte
     d'horizon. */
  horizonPlacement: HorizonPlacement;
  // Questionnaires investisseur : Personne 1
  q1Risque: string;
  q1Connaissances: string;
  q1PerteMax: string;
  q1ExpAssuranceVie: boolean;
  q1ExpPEA: boolean;
  q1ExpImmobilier: boolean;
  q1ExpStructures: boolean;
  q1ExpPE: boolean;
  // Questionnaire investisseur du référentiel : un jeu
  // de réponses par personne. Les clés `q1Risque`/`q2Risque` etc. sous
  // celles-ci sont l'ANCIEN questionnaire maison, remplacé :
  // elles ne sont plus affichées mais restent dans le type pour que
  // l'enregistrement (remplacement intégral du JSON) ne les efface pas des
  // fiches déjà remplies.
  questionnaireRisque1: ReponsesConservees;
  questionnaireRisque2: ReponsesConservees;
  // Questionnaires investisseur : Personne 2 (conjoint)
  q2Risque: string;
  q2Connaissances: string;
  q2PerteMax: string;
  q2ExpAssuranceVie: boolean;
  q2ExpPEA: boolean;
  q2ExpImmobilier: boolean;
  q2ExpStructures: boolean;
  q2ExpPE: boolean;
  // Questionnaires complémentaires : un jeu de réponses par
  // personne, comme le questionnaire de risque. Ils se remplissent dès le
  // R0, avant toute présentation de contrat.
  questionnaireConnaissance1: ReponsesConservees;
  questionnaireConnaissance2: ReponsesConservees;
  questionnaireEsg1: ReponsesConservees;
  questionnaireEsg2: ReponsesConservees;
  // ESG maison, remplacé par `questionnaireEsg*` : plus
  // affiché, gardé dans le type pour que l'enregistrement (remplacement
  // intégral du JSON) ne l'efface pas des fiches déjà remplies.
  esgImportance: string;
  esgExclusions: string[];
  esgPrecisions: string;
  // Le commentaire libre de chaque étiquette.
  commentairePatrimoine: string;
  commentaireCharges: string;
  commentaireRevenus: string;
  commentaireFiscalite: string;
  /** Un commentaire en bas de chaque étiquette, l'état civil compris. */
  commentaireEtatCivil?: string;
  /** Le commentaire du patrimoine professionnel,
   *  seul champ libre de l'étiquette ; ses quatre champs d'avant (`fluxIntersocietes`,
   *  `lectureSituation`, `questionOuverteDirigeant`, `objectifsEntrepriseCommentaire`)
   *  restent stockés, lus en lecture et toujours saisis dans la fiche société. */
  commentairePatrimoinePro?: string;
  /** Les Notes du CGP, en tête du Journal, une seule
   *  note vivante d'un rendez-vous à l'autre. La clé est celle de l'ancien
   *  commentaire du tableau de bord, retiré : il s'y retrouve. */
  commentaireSynthese?: string;
  /** Les « Notes complémentaires » retirées de l'écran le 2026-08 : reprises dans
   *  les Notes du Journal à la lecture (`notesDuJournal`). */
  notes: string;
  // Connaissance client : portrait cumulatif écrit par l'analyse des
  // rendez-vous, corrigeable dans la carte de la section Rendez-vous.
  connaissanceClient: string;
};

export const defaultFiche: FicheData = {
  personne1: { ...defaultPersonne }, personne2: { ...defaultPersonne },
  situationMatrimoniale: "", regimeMatrimonial: "", dateUnion: "", ancienConjointNom: "", ancienConjointPrenom: "", ancienConjointDateNaissance: "", enfants: [], personnesACharge: "",
  adresse: "", codePostal: "", ville: "",
  biensImmobiliers: [], residencePrincipaleLocataire: false, loyerRP: "",
  placementsFinanciers: [], liquidites: "", liquiditesAttribution: "Commun",
  liquiditesPersonne1: "", liquiditesPersonne2: "",
  effortEpargneMensuel: "",
  epargnePrecaution: "", epargnePrecautionPersonne1: "", epargnePrecautionPersonne2: "",
  effortEpargneMensuelPersonne1: "", effortEpargneMensuelPersonne2: "",
  /* Dans `defaultFiche`, sans quoi `rebaserFiche` perdait la frappe pendant un enregistrement. */
  effortEpargneMensuelFoyer: "", epargneDisponibleInvestirPersonne1: "", epargneDisponibleInvestirPersonne2: "",
  societes: [],
  titresAttribues: [],
  questionOuverteDirigeant: "", objectifsEntreprise: [],
  objectifsEntrepriseCommentaire: "", lectureSituation: "",
  fluxIntersocietes: "",
  detientSociete: false, nomSociete: "", formeSociete: "", valorisationSociete: "", partsSociete: "",
  valorisationSocietePersonne1: "", valorisationSocietePersonne2: "",
  societeAttribution: "Commun",
  creditsEnCours: [], revenus: [],
  liquiditesSupports: [], precautionCibleMode: "auto", precautionCibleManuelle: "",
  credits: [],
  retraiteDroits: [], retraitePensions: [], retraiteProduits: [],
  retraiteCibleMode: "taux", retraiteCibleMontant: "", retraiteCibleTauxPct: "",
  retraiteRevenusComplementaires: "",
  impotRevenu: "", taxeFonciere: "", chargesEmprunt: "", loyerCharges: "", pensionsAlimentaires: "", autresCharges: "",
  taxeFoncierePersonne1: "", taxeFoncierePersonne2: "",
  chargesEmpruntPersonne1: "", chargesEmpruntPersonne2: "",
  loyerChargesPersonne1: "", loyerChargesPersonne2: "",
  pensionsAlimentairesPersonne1: "", pensionsAlimentairesPersonne2: "",
  autresChargesPersonne1: "", autresChargesPersonne2: "", autresChargesLibelle: "",
  salariesDomicile: "", salariesDomicilePersonne1: "", salariesDomicilePersonne2: "", salariesDomicileAttribution: "Commun",
  donsAssociations: "", donsAssociationsPersonne1: "", donsAssociationsPersonne2: "", donsAssociationsAttribution: "Commun",
  prevoyanceCharges: "", prevoyanceChargesPersonne1: "", prevoyanceChargesPersonne2: "", prevoyanceChargesAttribution: "Commun",
  prevoyances: [],
  impotRevenuAttribution: "Commun", taxeFonciereAttribution: "Commun",
  chargesEmpruntAttribution: "Commun", loyerChargesAttribution: "Commun",
  pensionsAlimentairesAttribution: "Commun", autresChargesAttribution: "Commun",
  tmi: "", revenuFiscalReference: "", nbParts: "", ifi: false, ifiMontant: "", dispositifsFiscaux: "",
  revenuFiscalReferenceAttribution: "Commun", ifiMontantAttribution: "Commun",
  impotFonciers: "", regimeFonciers: "", impotBic: "", regimeBic: "",
  dispositifsDeductions: [], dispositifsReductions: [], dispositifsCredits: [],
  plafondEpargneRetraite: "", epargneDisponibleInvestir: "", donations: [],
  objectifs: [], objectifsPrecisions: "", horizonPlacement: "",
  commentairePatrimoine: "", commentaireCharges: "", commentaireRevenus: "", commentaireFiscalite: "", commentaireEtatCivil: "", commentairePatrimoinePro: "",
  questionnaireRisque1: {}, questionnaireRisque2: {},
  q1Risque: "", q1Connaissances: "", q1PerteMax: "",
  q1ExpAssuranceVie: false, q1ExpPEA: false, q1ExpImmobilier: false, q1ExpStructures: false, q1ExpPE: false,
  q2Risque: "", q2Connaissances: "", q2PerteMax: "",
  q2ExpAssuranceVie: false, q2ExpPEA: false, q2ExpImmobilier: false, q2ExpStructures: false, q2ExpPE: false,
  questionnaireConnaissance1: {}, questionnaireConnaissance2: {},
  questionnaireEsg1: {}, questionnaireEsg2: {},
  esgImportance: "", esgExclusions: [], esgPrecisions: "",
  notes: "",
  connaissanceClient: "",
};


/* ─── Config constants ─── */
const objectifsList: readonly string[] = OBJECTIFS_PERSONNE_PHYSIQUE;
/* « Autre » reste sur les lignes qui le portent. */
const typesImmobilier = ["Résidence principale", "Résidence secondaire", "Investissement locatif", "SCPI"];
const typesImmobilierProposes = (courant: string) =>
  courant && !typesImmobilier.includes(courant) ? [...typesImmobilier, courant] : typesImmobilier;
/* ─── Helpers ─── */
/* Le lecteur commun : « 850,50 » vaut la même chose ici et dans les calculs. */
const parseNum = (s: string) => montantEnNombre(s);

/** Un montant du bilan : la SOMME de ses trois cases quand il en a trois, sa
 *  case unique sinon. Tous les totaux passent par là : un lecteur qui aurait
 *  gardé `data.liquidites` afficherait la seule part commune, sans rien
 *  dire. Sur une fiche ancienne, les deux cases de membre sont
 *  vides et la somme vaut donc exactement le scalaire d'hier. */
export function sommeDesCases(
  fiche: FicheData, champ: ChampCharge | ChampTroisCases,
): number {
  if (!estTroisCases(champ)) return parseNum(fiche[champ]);
  return casesDuMontant(champ).reduce((total, cle) => total + parseNum(fiche[cle]), 0);
}

/** Au moins une des cases porte quelque chose. Sert à distinguer « rien de
 *  déclaré » (tuile à « - ») d'un montant qui vaut vraiment zéro. */
export function montantRenseigne(
  fiche: FicheData, champ: ChampCharge | ChampTroisCases,
): boolean {
  if (!estTroisCases(champ)) return fiche[champ] !== "";
  return casesDuMontant(champ).some((cle) => fiche[cle] !== "");
}


/* ─── Lire l'attribution : l'identité d'abord, la position à défaut ─── */

/** Un membre que le document du bilan nomme, servi avec la fiche.
 *  Prénom et civilité viennent du CRM, jamais du texte libre du bilan, qui
 *  peut nommer quelqu'un d'autre. */
export type { MembreBilan };

/** De quoi lire une attribution : les membres du FOYER (ordre du foyer,
 *  porteur du bilan en tête, identique des deux côtés) et, à défaut, les
 *  deux blocs d'état civil du bilan. */
export type ContexteAttribution = {
  membres: MembreBilan[];
  personne1: PersonneData;
  personne2: PersonneData;
  /** Les enfants de la fiche, que `enfant:<id>` désigne. Absents : un
   *  contrat d'enfant se lit tel quel, sans vérifier que l'enfant est là. */
  enfants?: readonly Pick<Enfant, "id" | "prenom">[];
};

export function contexteAttribution(
  fiche: FicheData, membres: MembreBilan[] = [],
): ContexteAttribution {
  return { membres, personne1: fiche.personne1, personne2: fiche.personne2, enfants: fiche.enfants };
}

/** Le foyer nomme ses membres : deux personnes réelles, connues du CRM.
 *  Faux sur une fiche seule et sur « marié, conjoint pas au CRM », où
 *  l'écran retombe sur les deux blocs d'état civil. */
function foyerNomme(ctx: ContexteAttribution): boolean {
  return ctx.membres.length >= 2;
}

function cleMembre(personneId: string): AttributionMembre {
  return `personne:${personneId}`;
}

const PREFIXE_MEMBRE = "personne:";

/** La cible que désigne une valeur stockée, dans le contexte de la fiche.
 *  `null` = on ne peut PAS trancher (héritage genré ambigu, membre qui a
 *  quitté le foyer). On ne devine jamais : la valeur reste ce qu'elle est et
 *  n'allume aucune pastille.
 *
 *  Sur un foyer, la résolution ne lit QUE des données de foyer (l'ordre des
 *  membres, leur civilité au CRM) : c'est ce qui la rend identique des deux
 *  côtés. Lire les blocs d'état civil ici les ferait diverger, puisqu'ils
 *  sont propres à chaque ligne. */
export function cibleAttribution(
  valeur: Attribution, ctx: ContexteAttribution,
): CibleAttribution | null {
  // Une ligne écrite sans attribution (le PUT l'accepte) se lit « Commun » :
  // elle faisait planter Charges, Fiscalité et Objectifs.
  // Vide aussi (relevé de placement lu) : « Commun »,
  // plus la civilité « Mme » d'une valeur héritée qu'elle n'est pas.
  if (valeur === "Commun" || !valeur) return "Commun";
  // L'enfant qu'elle nomme, s'il est encore sur la fiche ; jamais un adulte.
  if (estAttributionEnfant(valeur)) {
    if (!ctx.enfants) return valeur;
    return enfantDeLAttribution(valeur, ctx.enfants) ? valeur : null;
  }
  const membres = ctx.membres;
  if (valeur.startsWith(PREFIXE_MEMBRE)) {
    const identifiant = valeur.slice(PREFIXE_MEMBRE.length);
    if (foyerNomme(ctx)) {
      return membres.some((m) => m.personne_id === identifiant)
        ? (valeur as AttributionMembre) : null;
    }
    // Foyer défait : la seule identité encore nommable est celle de la
    // personne dont on lit la fiche, qui est son premier bloc.
    return membres.length === 1 && membres[0].personne_id === identifiant
      ? "personne1" : null;
  }
  if (valeur === "personne1" || valeur === "personne2") {
    // Une position héritée se lit contre la ligne qui PORTE le document :
    // il vit sur celle de la référence, et c'est là que le conseiller l'a
    // saisi dans le cas courant (la référence est le membre qui a un bilan
    // rempli). Le foyer donne cet ordre, les deux fiches lisent le même.
    if (!foyerNomme(ctx)) return valeur;
    return cleMembre(membres[valeur === "personne1" ? 0 : 1].personne_id);
  }
  const cherchee: Civilite = valeur === "Monsieur" ? "M." : "Mme";
  if (foyerNomme(ctx)) {
    const trouves = membres.filter((m) => m.civilite === cherchee);
    return trouves.length === 1 ? cleMembre(trouves[0].personne_id) : null;
  }
  const civilite1 = ctx.personne1.civilite;
  const civilite2 = ctx.personne2.civilite;
  if (civilite1 && civilite1 === civilite2) return null;
  // UN SEUL membre porte la civilité cherchée : c'est lui, et le fait que
  // l'autre n'ait pas renseigné la sienne n'y change rien (exiger les DEUX
  // civilités laissait « Monsieur » non résolu sur toute une fiche dont un
  // seul membre l'avait saisie). Ambigu seulement si les deux la portent, ou
  // si aucun ne la porte.
  const correspond1 = civilite1 === cherchee;
  const correspond2 = civilite2 === cherchee;
  if (correspond1 && correspond2) return null;
  if (correspond1) return "personne1";
  if (correspond2) return "personne2";
  return null;
}

/**
 * L'attribution d'un bien, traduite en TITULAIRE de crédit
 * (`personne1` / `personne2` / `foyer`), dans le contexte de la fiche
 * OUVERTE.
 *
 * Les positions de crédit sont relatives à la fiche qu'on lit (son premier
 * bloc est toujours la personne ouverte), alors qu'un foyer nommé résout
 * ses attributions en `personne:<uuid>` ordonné par le FOYER : la
 * traduction se fait donc par IDENTITÉ (`idFiche`, `idConjoint`), jamais
 * par rang - par rang, un bien du membre non porteur s'inversait sur sa
 * propre fiche. `undefined` quand rien ne tranche : on ne devine jamais,
 * le défaut de l'appelant reste.
 */
export function titulaireDepuisAttribution(
  valeur: Attribution,
  ctx: ContexteAttribution,
  idFiche: string,
  idConjoint: string | null,
): TitulaireRevenu | undefined {
  const cible = cibleAttribution(valeur, ctx);
  if (cible === "Commun") return "foyer";
  if (cible === "personne1" || cible === "personne2") return cible;
  if (cible?.startsWith(PREFIXE_MEMBRE)) {
    const identifiant = cible.slice(PREFIXE_MEMBRE.length);
    if (identifiant === idFiche) return "personne1";
    if (idConjoint !== null && identifiant === idConjoint) return "personne2";
  }
  return undefined;
}

/** Une pastille : la valeur qu'elle écrit, le nom qu'elle porte. */
export type OptionAttribution = { cle: CibleAttribution; libelle: string };

/** Les trois pastilles, dans l'ordre de l'écran : les deux membres puis
 *  « Commun ».
 *
 *  Sur un foyer, les prénoms sont ceux des membres RÉELS et l'ordre est
 *  celui du foyer : les deux fiches montrent la même ligne au même endroit,
 *  et le conjoint ne s'appelle plus « Personne 2 » pendant que le titre écrit
 *  son nom quarante pixels plus haut. Sans foyer, les deux blocs d'état
 *  civil du bilan, qui restent le cas d'usage « marié, conjoint pas au
 *  CRM ». */
function optionsAttribution(ctx: ContexteAttribution): OptionAttribution[] {
  if (foyerNomme(ctx)) {
    return [
      ...ctx.membres.slice(0, 2).map((membre) => ({
        cle: cleMembre(membre.personne_id),
        libelle: prenomAffiche(membre.prenom) || nomFamille(membre.nom),
      })),
      { cle: "Commun" as CibleAttribution, libelle: "Commun" },
    ];
  }
  return [
    { cle: "personne1", libelle: prenomAffiche(ctx.personne1.prenom) || "Personne 1" },
    { cle: "personne2", libelle: prenomAffiche(ctx.personne2.prenom) || "Personne 2" },
    { cle: "Commun", libelle: "Commun" },
  ];
}

/** Les pastilles dans l'ordre FIXE du foyer (`membres_foyer`), « Commun »
 *  en dernier : le même écran depuis la fiche de l'un ou de l'autre, quel
 *  que soit le porteur du bilan. Seul l'ordre change, jamais les valeurs.
 *  Les cases d'un montant à trois cases restent des POSITIONS lues contre
 *  le porteur (`optionsAttribution`) ; seul leur affichage suit cet ordre. */
function optionsDansLOrdreDuFoyer(
  options: OptionAttribution[], ordre: { personne_id: string }[],
): OptionAttribution[] {
  // L'ordre du foyer vit dans un seul helper (`lib/ordre-foyer`).
  return dansLOrdreDuFoyer(
    options,
    (option) => (option.cle.startsWith(PREFIXE_MEMBRE) ? option.cle.slice(PREFIXE_MEMBRE.length) : null),
    ordre,
  );
}

/* `libelleFoyer` (le nom du foyer) vit dans `lib/noms` : les listes du CRM
   nomment le foyer avec la même fonction. */
export { libelleFoyer };

/** QUI détient une société « en direct » : le membre que sa pastille
 *  désigne, ou le foyer entier quand elle est commune, ou quand on ne sait
 *  pas trancher (on ne devine jamais).
 *
 *  Le schéma et le tableau de synthèse partaient
 *  du premier membre, et la société du conjoint se lisait comme la sienne.
 *  Même règle qu'au serveur (`societes_fiche.Detenteurs.racine_de`), pour
 *  que l'écran et le document signé disent la même chose. Hors foyer, la
 *  personne dont on lit la fiche détient tout, comme avant. */
export function racineDetention(
  societe: Pick<SocietePro, "attribution">,
  ctx: ContexteAttribution,
  deuxPersonnes: boolean,
  nomFoyer: string,
): RacineDetention {
  if (!deuxPersonnes) return { cle: "personne1", libelle: nomFoyer, foyer: false, rang: 0 };
  const cible = cibleAttribution(societe.attribution, ctx);
  if (cible === null || cible === "Commun" || estAttributionEnfant(cible)) {
    return { cle: "foyer", libelle: nomFoyer, foyer: true, rang: 2 };
  }
  const options = optionsAttribution(ctx);
  const rang = Math.max(0, options.findIndex((o) => o.cle === cible));
  const membre = foyerNomme(ctx)
    ? ctx.membres.find((m) => cleMembre(m.personne_id) === cible)
    : ctx[cible === "personne2" ? "personne2" : "personne1"];
  const libelle = nomComplet(membre?.prenom, membre?.nom) || options[rang]?.libelle || nomFoyer;
  return { cle: cible, libelle, foyer: false, rang };
}

/** LA QUOTE-PART D'UNE SOCIÉTÉ, pas la société entière : 33 % d'une
 *  société valorisée 2 M comptent pour 33 % x 2 M, pas pour 2 M.
 *
 *  L'écran demande DEUX choses sur chaque ligne (la valorisation de la
 *  société et le pourcentage de détention) et le patrimoine n'en
 *  additionnait qu'une. Un dirigeant minoritaire lisait donc un patrimoine
 *  qui n'est pas le sien, et c'est ce chiffre que les documents
 *  réglementaires reprennent.
 *
 *  `parts` VIDE VAUT 100 % : c'est le cas d'une société détenue seul, où
 *  personne ne pense à écrire « 100 ». Réduire faute de saisie ferait
 *  disparaître un patrimoine réel ; ne pas réduire quand c'est écrit le
 *  gonfle. On suit ce qui est écrit, et rien d'autre. Un pourcentage
 *  aberrant (négatif, au-delà de 100) est traité comme non saisi : mieux
 *  vaut le montant entier qu'un multiple de lui.
 *
 *  UNE FICHE D'AVANT LA LISTE, elle, portait sa valorisation en QUOTE-PART
 *  déjà (les trois cases `valorisationSociete*` disaient ce que le foyer
 *  possède) et `partsSociete` à côté. La projeter puis pondérer réduirait
 *  deux fois. Si une telle fiche apparaît, c'est ici qu'il faudra la
 *  distinguer, pas ailleurs. */
export function quotePartSociete(
  societe: {
    valorisation: string; parts?: string; detenuPar?: string;
    autresDetenteurs?: SocietePro["autresDetenteurs"];
  },
): number {
  /* LA PART EN DIRECT SEULE (les
     détentions ne s'additionnent pas) : la règle vit dans `lib/groupe-societes`, avec le
     schéma et les tableaux qui lisent les mêmes liens. Ce qui est détenu
     via une holding est déjà dans la valorisation de la holding. */
  return quotePartDirecte(societe);
}

/* ─── La lentille de lecture ───
   Une pastille sur une personne estompe ce qui ne lui appartient pas et
   laisse ressortir ce qui est à elle. Rien ne change dans l'affichage :
   c'est un jeu de couleur et d'intensité.

   Donc : ON N'ENLÈVE RIEN, on estompe. Aucune ligne ne disparaît, aucune
   ne se déplace, la mise en page ne bouge pas d'un pixel quand on passe
   d'un membre à l'autre. Conséquence directe et voulue : les totaux
   restent ceux du FOYER, puisque tout reste affiché. Un total filtré
   au-dessus de lignes toutes présentes serait le seul vrai contresens
   possible ici.

   C'est du STYLE, jamais une modification : la vue vit en état d'écran,
   hors de `data`, ne passe par aucun `set()` et ne peut donc pas armer
   l'enregistrement automatique. Un filtre qui écrirait enverrait le bilan
   amputé et effacerait le patrimoine de l'autre membre.

   Le COMMUN reste NET dans les deux vues : un contrat commun appartient
   aussi à la personne qu'on regarde. */
type VueAttribution = CibleAttribution | "foyer";

/** `cible` vient de `cibleAttribution` : `null` = valeur qu'on n'a pas pu
 *  trancher. Elle reste NETTE, jamais estompée : l'estomper affirmerait
 *  « ce n'est pas à cette personne », ce qu'on ne sait pas. */
function estMisEnAvant(
  cible: CibleAttribution | null, vue: VueAttribution,
): boolean {
  return (
    vue === "foyer" || cible === null ||
    cible === vue || cible === "Commun"
  );
}

/** Le style d'une valeur sous la lentille, en une classe.
 *
 *  TROIS niveaux, pour un écart bien visible entre la personne
 *  sélectionnée (en gras) et l'autre (estompée) :
 *
 *  - ce qui est à la personne REGARDÉE ressort ;
 *  - le COMMUN reste net, sans crier : il est à elle aussi, mais pas à elle
 *    seule, et le mettre au même poids effacerait la distinction qu'on vient
 *    de créer ;
 *  - ce qui est à l'AUTRE s'estompe.
 *
 *  Le delta se joue des deux côtés, et le côté sombre ne pouvait plus rien
 *  céder : `opacity-60` et pas moins, estompé ne veut pas dire illisible. À
 *  60 % le texte de premier plan reste au-dessus du seuil de lecture ; en
 *  dessous, les étiquettes secondaires (déjà en `muted-foreground`) passent
 *  sous le contraste minimum. C'est donc le côté clair qui gagne du poids.
 *
 *  `forme` dit ce qu'on habille. Une LIGNE (un prénom et sa case) prend le
 *  gras ET le cadre d'accent sur sa case : comparés côte à côte dans
 *  un navigateur, le gras seul se voyait à peine sur une valeur de quatorze
 *  pixels, le cadre fait le reste du chemin. Une CARTE (un bien, un
 *  placement, une société) prend le même accent en cadre et fond, sans le
 *  gras : une carte entière en gras se lit mal, titre, badges et libellés
 *  criant tous à la fois. Dans les deux cas c'est l'idiome « choisi » déjà
 *  employé ailleurs dans le produit,
 *  pas une couleur inventée pour l'occasion. */
function classeAttenuation(
  cible: CibleAttribution | null,
  vue: VueAttribution,
  forme: "ligne" | "carte" = "ligne",
): string {
  if (!estMisEnAvant(cible, vue)) return "opacity-60";
  // Mise en avant : seulement la personne NOMMÉMENT regardée. Ni la vue du
  // foyer entier (personne n'est regardé en particulier), ni le commun, ni
  // une valeur qu'on n'a pas su trancher (on ne sait pas à qui elle est).
  if (cible === null || vue === "foyer" || cible !== vue) return "";
  return forme === "carte"
    ? "border-accent/60 bg-accent/5"
    : "font-semibold [&_span]:text-foreground [&_input]:border-accent/60";
}

/** Les pastilles d'attribution d'une ligne : TROIS, jamais plus. Les deux
 *  prénoms et « Commun ».
 *
 *  Une valeur héritée qu'on ne sait pas trancher s'affichait en quatrième
 *  pastille, verbatim et non cliquable, pour dire ce que la fiche portait
 *  vraiment. Elle est retirée : une pastille de plus, grise et morte,
 *  sur chaque ligne d'une fiche entière, coûtait plus en bruit qu'elle
 *  n'apportait en franchise, d'autant que le mappage résout désormais le
 *  cas courant (un seul membre a saisi sa
 *  civilité). Ce qui reste non résolu s'affiche simplement sans pastille
 *  sélectionnée : le premier clic écrit une valeur nette. */
/** `enCouple` : sur une fiche SEULE d'une personne en couple (marié,
 *  pacsé... : le cas d'un foyer séparé), une ligne
 *  « Commun » le reste et se lit « en commun », la pastille Commun figée.
 *  Une personne seule hors couple n'a rien à mettre en commun : rien. */
function AttributionBadge({ onChange, deuxPersonnes, enCouple = false, options, cible }: { onChange: (v: CibleAttribution) => void; deuxPersonnes: boolean; enCouple?: boolean; options: OptionAttribution[]; cible: CibleAttribution | null }) {
  // Un seul état « retenu » pour toutes les pastilles (`lib/pastilles`).
  if (!deuxPersonnes) {
    return enCouple && cible === "Commun" ? (
      <span className="px-2 py-0.5 rounded-full text-xs font-medium border border-transparent bg-muted/50 text-muted-foreground">en commun</span>
    ) : null;
  }
  return (
    <div className="flex gap-1">
      {options.map((option) => (
        <button
          key={option.cle}
          type="button"
          // `aria-pressed` : la pastille sélectionnée est ce qui dit à qui
          // est la ligne. Sans lui, elle ne se lit qu'à la couleur.
          aria-pressed={cible === option.cle}
          onClick={() => onChange(option.cle)}
          className={`px-2 py-0.5 rounded-full text-xs font-medium border transition-colors ${PASTILLE_FOCUS} ${cible === option.cle ? PASTILLE_RETENUE : PASTILLE_ETEINTE}`}
        >
          {option.libelle}
        </button>
      ))}
    </div>
  );
}

/** Un montant du bilan, en TROIS LIGNES sur un foyer. Une ligne par membre, une commune, dans cet
 *  ordre. Hors foyer : UNE case, sans pastille, exactement l'écran d'avant.
 *
 *  Trois lignes valent mieux qu'une case et une pastille pour un montant :
 *  un couple ne partage pas un compte courant en tout ou rien, il en a deux
 *  et un joint. La pastille disparaît donc de ces champs : c'est la ligne
 *  qui dit à qui appartient le montant.
 *
 *  **Chaque case se rattache à son membre sans qu'on ait à deviner** : le
 *  prénom est écrit en regard, et le nom accessible de la case porte le
 *  libellé du groupe ET le membre (« Liquidités / Comptes courants (€) -
 *  Marie »). Un montant qu'on ne sait pas rattacher est pire qu'un
 *  montant absent, et compter les cases dans l'ordre du DOM n'est pas
 *  rattacher. Le libellé du groupe, lui, ne se répète pas trois fois : il
 *  est en tête, comme avant.
 *
 *  Hors foyer, une seule case qui additionne ce qu'une case de membre porte
 *  encore : un montant saisi avant un détachement reste affiché et corrigeable.
 *
 *  Chaque ligne s'estompe pour son propre compte sous la lentille : celle de
 *  l'autre membre s'atténue, la commune reste nette (elle appartient aussi à
 *  la personne qu'on regarde). */
/** LES COLONNES DE LA GRILLE : le libellé prend la place, chaque personne a sa
 *  colonne, sur toutes les lignes (dès `sm`, empilé en dessous). */
const COLONNES_MONTANTS = "grid grid-cols-3 items-center gap-x-3 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_repeat(3,9rem)]";
/** La même grille, plus une colonne de geste en bout de ligne (la
 *  corbeille d'une autre charge, après la case Commun). */
const COLONNES_MONTANTS_GESTE = "grid grid-cols-3 items-center gap-x-3 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_repeat(3,9rem)_2.25rem]";

/** L'entrée du menu de chaque rubrique de la complétude du bilan. */
const SECTION_DU_MENU: Partial<Record<string, SectionCompletude>> = {
  "bilan-etat-civil": "etat-civil", "bilan-patrimoine": "patrimoine", "bilan-revenus": "revenus",
  "bilan-charges": "charges", "bilan-fiscalite": "fiscalite", "bilan-objectifs": "objectifs",
};

/** Les champs exigés de l'état civil qui sont au foyer (bloc Situation
 *  familiale) : ils se lisent dans l'onglet de chaque personne. */
const CHAMPS_DU_FOYER: ReadonlySet<string> = new Set(["situationMatrimoniale", "regimeMatrimonial"]);
/** Le seul groupe du menu montré en « Présentation client ». */
const GROUPE_PRESENTATION = "Bilan patrimonial";

/** Une ligne neuve où rien n'a été saisi (son détenteur et son bloc,
 *  posés à l'ajout, ne comptent pas). Elle ne survit pas à la fermeture de sa fenêtre. */
function ligneVierge(ligne: object): boolean {
  return Object.entries(ligne).every(([cle, valeur]) => (
    cle === "attribution" || cle === "bloc" || valeur === "" || valeur == null
    || (Array.isArray(valeur) && valeur.length === 0)
  ));
}

/** LES MONTANTS À TROIS CASES, EN GRILLE : la
 *  grille occupe l'espace libre à droite. Les noms s'écrivent une fois en tête de colonne, et une colonne se lit de haut en
 *  bas : ce qui est à Monsieur, ce qui est à Madame, ce qui est commun.
 *
 *  Hors foyer, une seule case par ligne, sans en-tête ni pastille. */
function GrilleMontants({ lignes, data, set, troisCases, options, ordreColonnes = [0, 1, 2], attenuerCible, avant, periode, colonneGeste = false, children }: {
  /** Une ligne calculée AU-DESSUS des montants (le total des disponibilités). */
  avant?: React.ReactNode;
  /** Une colonne de geste en bout de ligne (`COLONNES_MONTANTS_GESTE`),
   *  vide sur les lignes de la grille, la corbeille sur les lignes ajoutées. */
  colonneGeste?: boolean;
  /** L'unité des montants (« €/an »), écrite en
   *  petit sous chaque nom de colonne ; sans colonnes, dans la case unique.
   *  Dite une fois, les cases des colonnes ne répètent pas le « € ». */
  periode?: string;
  /** `unite` : écrite dans la case, à droite du montant. */
  lignes: { champ: ChampTroisCases; label: string; apres?: React.ReactNode; unite?: string }[];
  data: FicheData;
  set: <K extends keyof FicheData>(cle: K, valeur: FicheData[K]) => void;
  troisCases: (champ: ChampTroisCases) => boolean;
  /** Les options par POSITION (`…Personne1`, `…Personne2`, commune). */
  options: OptionAttribution[];
  /** L'ordre d'AFFICHAGE des trois colonnes, en rangs de `options` : celui
   *  du foyer. Les clés écrites ne changent pas. */
  ordreColonnes?: number[];
  attenuerCible: (cible: CibleAttribution) => string;
  /** Les lignes calculées, sous les montants. */
  children?: React.ReactNode;
}) {
  const aDesColonnes = lignes.some((ligne) => troisCases(ligne.champ));
  /* UNE PERSONNE SEULE, UNE SEULE CASE, mais qui dit
     tout : ce qu'une ancienne saisie par membre porte
     encore s'y additionne, sinon le total du bloc ne se recoupait plus avec ses
     lignes. La corriger range le tout dans la case unique. */
  const valeurUnique = (champ: ChampTroisCases) => {
    const [membre1, membre2] = casesDuMontant(champ);
    return data[membre1] || data[membre2] ? String(sommeDesCases(data, champ)) : data[champ];
  };
  const poserUnique = (champ: ChampTroisCases, montant: string) => {
    const [membre1, membre2] = casesDuMontant(champ);
    if (data[membre1]) set(membre1, "");
    if (data[membre2]) set(membre2, "");
    set(champ, montant);
  };
  const colonnes = colonneGeste ? COLONNES_MONTANTS_GESTE : COLONNES_MONTANTS;
  return (
    <div className="space-y-2">
      {aDesColonnes && (
        <div aria-hidden className={`hidden sm:grid ${colonnes}`}>
          <span />
          {ordreColonnes.map((rang) => options[rang]).filter(Boolean).map((option) => (
            <span key={option.cle} className="min-w-0 pr-3 text-right text-xs font-medium text-muted-foreground">
              <span className="block truncate">{option.libelle}</span>
              {periode && <span className="block font-normal" data-testid="periode-de-colonne">{periode}</span>}
            </span>
          ))}
        </div>
      )}
      {/* Sous les noms des colonnes : au-dessus,
          le total coupait l'en-tête des montants qu'il précède. */}
      {avant}
      {lignes.map(({ champ, label, apres, unite }) => (
        <div key={champ} role="group" aria-label={label} className={colonnes}>
          <div className="col-span-3 flex min-w-0 items-center gap-3 sm:col-span-1">
            <span className="text-sm">{label}</span>
            {apres}
          </div>
          {troisCases(champ) ? ordreColonnes.map((rang) => [casesDuMontant(champ)[rang], rang] as const).map(([cle, rang]) => (
            <div key={cle} className={`min-w-0 space-y-0.5 transition-opacity ${attenuerCible(options[rang].cle)}`}>
              {/* Le prénom est déjà dans le nom accessible de la case. */}
              <span aria-hidden className="typo-micro block truncate sm:hidden">
                {options[rang].libelle}{periode ? ` ${periode}` : ""}
              </span>
              <ChampMontant
                aria-label={`${label} - ${options[rang].libelle}`}
                value={data[cle]}
                onChange={(montant) => set(cle, montant)}
                unite={unite ?? (periode ? null : "€")}
                className="h-9 w-full min-w-0"
              />
            </div>
          )) : (
            <div className="col-span-3 min-w-0 sm:col-span-1 sm:col-start-4">
              <ChampMontant
                aria-label={label}
                value={valeurUnique(champ)}
                onChange={(montant) => poserUnique(champ, montant)}
                unite={unite ?? periode ?? "€"}
                className="h-9 w-full min-w-0"
              />
            </div>
          )}
        </div>
      ))}
      {children}
    </div>
  );
}

/* ─── Navigation sections ─── */
type Section = "bilan-document" | "der-document" | "bilan-etat-civil" | "bilan-patrimoine" | "bilan-patrimoine-pro" | "bilan-charges" | "bilan-revenus" | "bilan-fiscalite" | "bilan-objectifs" | "conformite-client" | "lien-depot" | "rendez-vous" | "journal" | "drive";

/* L'ordre du tableau fait l'ordre du menu :
   Activité en tête, la vie de la relation avant les formulaires. */
export const sidebarSections: {
  id: Section; label: string; icon: React.ElementType; group: string;
}[] = [
  { id: "rendez-vous", label: "Rendez-vous", icon: CalendarCheck, group: "Activité" },
  { id: "journal", label: "Journal", icon: History, group: "Activité" },
  /* PLUS D'ÉTIQUETTE « DÉMARCHES », ni ses relances J+15. Les
     démarches restent dans le bilan (clé `demarches`) et se saisissent dans la
     fenêtre du support R1. */
  /* Plus d'étiquette « Tableau de bord » ;
     son commentaire est devenu les Notes du Journal. */
  { id: "bilan-etat-civil", label: "État civil & Famille", icon: User, group: "Bilan patrimonial" },
  { id: "bilan-patrimoine", label: "Patrimoine personnel", icon: Home, group: "Bilan patrimonial" },
  /* LE PATRIMOINE PROFESSIONNEL a son étiquette. Il ne s'affiche
     que pour un Dirigeant ou un TNS (`dirigeantOuTns`), ou sur une fiche qui
     porte déjà des sociétés, pour qu'aucune ne disparaisse de l'écran. */
  { id: "bilan-patrimoine-pro", label: "Patrimoine professionnel", icon: Briefcase, group: "Bilan patrimonial" },
  /* « CHARGES » JUSTE APRÈS LE PATRIMOINE : le crédit
     se déroule bien par bien avec l'actif, et « Revenus & Charges » est scindé
     en deux étiquettes. */
  /* Revenus avant Charges. */
  { id: "bilan-revenus", label: "Revenus", icon: Landmark, group: "Bilan patrimonial" },
  /* LA RETRAITE A SON ONGLET. Le loger dans « Revenus & Charges » l'aurait
     noyé sous une saisie qui n'a rien à voir : les droits acquis, les
     pensions et les produits d'épargne retraite forment un dossier à part.

     PAS AVANT LA SIGNATURE : pas d'onglet retraite sur la fiche d'un
     prospect. Il ne s'affiche que sur une
     fiche CLIENT : la projection retraite se travaille sur quelqu'un qu'on
     équipe, pas sur un dossier qu'on qualifie. La donnée saisie n'est pas
     perdue pour autant, l'onglet reparaît à la signature. */
  { id: "bilan-fiscalite", label: "Fiscalité", icon: BarChart3, group: "Bilan patrimonial" },
  /* Fiscalité avant Charges ; le
     total des charges reprend l'impôt saisi dans Fiscalité. */
  { id: "bilan-charges", label: "Charges", icon: Receipt, group: "Bilan patrimonial" },
  { id: "bilan-objectifs", label: "Objectifs", icon: Target, group: "Bilan patrimonial" },
  /* LE DOSSIER RÉGLEMENTAIRE EST SCINDÉ EN DEUX : conformité client et
     conformité produit.

     Il portait trois choses de deux natures : ce qui décrit LA PERSONNE
     (questionnaires, DER, bilan, LCB-FT client) et ce qui décrit CE QU'ON
     LUI VEND (une enveloppe par contrat signé, les propositions à envoyer
     en signature). Un seul onglet pour les deux obligeait à faire défiler
     la moitié qui ne concernait pas le geste en cours.

     LES GROUPES SUIVENT LA MÊME COUPE. « Réglementaire » et « Affaires »
     ne disaient pas de quoi ils parlaient : ils disent maintenant DE QUI,
     « Client » d'un côté, « Ventes » de l'autre. Le mot « réglementaire »
     ne désigne rien pour un CGP, tout son métier l'est.

     Plusieurs sections ont fusionné ici au fil du temps (questionnaires
     client, conformité et documents). Les anciennes ancres mènent toutes
     quelque part (`SECTIONS_FUSIONNEES`). */
  /* LE LIEN DE DÉPÔT AVANT LA CONFORMITÉ CLIENT : c'est l'ordre du
     parcours. On ouvre le lien, le client
     dépose ses pièces et remplit ses questionnaires, et la conformité se
     compose de ce qu'il a rendu. L'inverse faisait lire le dossier
     réglementaire avant qu'il ait de quoi être rempli. */
  { id: "lien-depot", label: "Lien de dépôt", icon: Link2, group: "Client" },
  { id: "conformite-client", label: "Conformité client", icon: FileCheck, group: "Client" },
  // UNE SEULE ENTRÉE, pour éviter les redondances. « Business
  //  potentiel » ne nommait que la première étape, « Affaires signées » que
  //  la dernière.
  //  « PROJETS & AFFAIRES » :
  //  « parcours commercial » nommait un cheminement, pas ce qu'on y trouve.
  //  L'onglet contient des projets en cours et des contrats signés, il le
  //  dit. Le mot « parcours commercial » reste dans les comptes rendus et
  //  dans les renvois d'écran, qui sont mis à jour avec lui.
  /* LA CONFORMITÉ PRODUIT SUIT LES VENTES : une enveloppe
     par contrat signé, et les propositions dont le dossier n'est pas encore
     parti. Elle n'a de sens qu'après une vente : la ranger avec le client
     la faisait lire avant qu'il y ait quoi que ce soit dedans. */
  // EN FIN DE FICHE, et il doit y rester :
  // le drive est le dernier écran, celui qu'on ouvre le jour du contrôle
  // pour montrer tout le dossier d'un coup. Le mettre plus haut en ferait
  // un onglet de travail parmi d'autres.
  { id: "drive", label: "Drive", icon: FolderOpen, group: "Documents" },
];

/** Les entrées que CETTE fiche montre : le menu, moins le Patrimoine
 *  professionnel hors dirigeant ou TNS, moins les onglets internes en
 *  « Présentation client ». Fonction pure, testable seule. */
export function sectionsVisiblesDuMenu({
  ongletProfessionnel, presentation,
}: { ongletProfessionnel: boolean; presentation: boolean }) {
  return sidebarSections
    .filter((s) => s.id !== "bilan-patrimoine-pro" || ongletProfessionnel)
    .filter((s) => !presentation || s.group === GROUPE_PRESENTATION);
}

/* Les identifiants de section qui ont fusionné, et où ils
   mènent maintenant. Ils ont circulé : renvois d'un écran à l'autre, ancres,
   signets pris par des CGP. Les laisser tomber sur l'onglet par défaut serait
   une perte silencieuse, alors que leurs deux contenus sont dans le parcours. */
const SECTIONS_FUSIONNEES: Record<string, Section> = {
  /* L'ancien onglet unique : il mène au patrimoine personnel. */
  patrimoine: "bilan-patrimoine",
  "dossier-reglementaire": "conformite-client",
};

/** La section qu'une ancre d'URL désigne, ou `null` si elle n'en désigne
 *  aucune (la fiche garde alors son onglet d'ouverture).
 *
 *  La fiche n'est pas une page à défilement continu mais un sélecteur de
 *  sections mutuellement exclusives : une ancre `id` + `scroll-mt` ne mène
 *  nulle part, la section visée n'existe pas encore dans le DOM. C'est donc
 *  ici, et pas dans le navigateur, que `#quelque-chose` se résout. La Base
 *  client y renvoie avec `#conformite-client`, et `#business-potentiel`
 *  mène désormais au parcours commercial. */
export function sectionDepuisAncre(hash: string): Section | null {
  const id = hash.replace(/^#/, "");
  if (!id) return null;
  return SECTIONS_FUSIONNEES[id]
    ?? (sidebarSections.some((s) => s.id === id) ? (id as Section) : null);
}

/** La « Note antérieure » des Rendez-vous : l'ancienne
 *  note unique du Journal (`commentaireSynthese`) suivie des « Notes
 *  complémentaires » d'avant (`notes`, hors écran). Lecture
 *  seule : plus aucun écran ne l'écrit. */
function notesDuJournal(fiche: { commentaireSynthese?: string; notes?: string }): string {
  const vivante = fiche.commentaireSynthese ?? "";
  const ancienne = fiche.notes ?? "";
  if (ancienne.trim() === "") return vivante;
  return vivante.trim() === "" ? ancienne : `${vivante}\n\n${ancienne}`;
}

/* Les sections de saisie du bilan, que le `fieldset` de lecture seule
   enveloppe. */
const SECTIONS_SAISIES_DU_BILAN = new Set<Section>([
  "bilan-etat-civil", "bilan-patrimoine", "bilan-patrimoine-pro",
  "bilan-charges", "bilan-revenus", "bilan-fiscalite", "bilan-objectifs",
]);

/* Une section du bilan (lib/champs-bilan, vocabulaire des bandeaux de
   propositions) vers l'entrée de menu qui l'affiche : le seul écran qui
   sache faire le chemin, puisqu'il porte l'état de navigation.

   PARTIEL : `SectionBilan` porte aussi les onglets de
   la fiche SOCIÉTÉ, qui n'existent pas dans ce menu-ci. Les exiger
   ici obligerait à inventer une correspondance vers des écrans que cette
   fiche n'a pas. */
const MENU_PAR_SECTION_BILAN: Partial<Record<SectionBilan, Section>> = {
  "etat-civil": "bilan-etat-civil",
  patrimoine: "bilan-patrimoine",
  "revenus-charges": "bilan-revenus",
  charges: "bilan-charges",
  fiscalite: "bilan-fiscalite",
  objectifs: "bilan-objectifs",
  questionnaires: "conformite-client",
};

/* ═══════════════════════════════════════════════════════
   MAIN COMPONENT
   ═══════════════════════════════════════════════════════ */

/** Ce qu'il faut écrire sous le téléphone, ou rien : jumelle de
 *  `services/coordonnees` côté back, qui écarte un numéro portant des
 *  lettres (« poste 12 abc ») au lieu de le poser au CRM. */
function noteTelephone(saisie: string): string | undefined {
  return /\p{L}/u.test(saisie) ? "Numéro non retenu : des lettres s'y trouvent." : undefined;
}

/** Ce qu'il faut écrire sous l'e-mail, ou rien : même règle qu'au serveur,
 *  une adresse sans arobase ne descend pas au CRM. */
function noteEmail(saisie: string): string | undefined {
  return saisie.trim() !== "" && !saisie.includes("@")
    ? "Adresse non retenue : il manque l'arobase."
    : undefined;
}

/** Ce qu'il faut écrire sous le code postal du foyer, ou rien
 *  (« ABCDE » ne doit pas passer sans un mot). Jumelle de
 *  `_MOTIF_CODE_POSTAL` (`services/coordonnees`) : un chiffre au moins,
 *  lettres admises pour les codes étrangers. */
function noteCodePostal(saisie: string): string | undefined {
  const epuree = saisie.trim();
  if (epuree === "") return undefined;
  if (!/\d/.test(epuree)) return "Code postal non retenu : il n'a aucun chiffre.";
  return /^[A-Za-z0-9][A-Za-z0-9 -]{1,9}$/.test(epuree)
    ? undefined
    : "Code postal non retenu : forme inattendue.";
}

/** Ce qu'il faut écrire sous la ville du foyer, ou rien.
 *  Jumelle de `_MOTIF_VILLE` : lettres, chiffres, espaces, tirets,
 *  apostrophes, points et parenthèses. */
function noteVille(saisie: string): string | undefined {
  const epuree = saisie.trim();
  return epuree === "" || /^[\p{L}\p{N}][\p{L}\p{N}\s'’.()-]*$/u.test(epuree)
    ? undefined
    : "Ville non retenue : caractères inattendus.";
}

/** Ce qu'il faut écrire sous l'année de naissance d'un enfant, ou rien
 *  (« abcd » ne doit pas passer sans un mot). Elle ne descend nulle part,
 *  elle s'imprime telle quelle au bilan (« Damien (2010) ») : d'où « à
 *  corriger » et non « non retenue ». Même plage que la date de naissance,
 *  ni à venir ni plus de 120 ans. */
function noteAnneeEnfant(saisie: string): string | undefined {
  const epuree = saisie.trim();
  if (epuree === "") return undefined;
  // Une date complète se juge comme une date de naissance.
  if (epuree.includes("/") || epuree.includes("-")) return noteDateNaissance(epuree);
  /* La date complète, plus l'année seule. Une
     année d'une fiche ancienne reste lue (âge, bilan imprimé) et se signale. */
  return "Date à compléter : JJ/MM/AAAA.";
}

/* ─── PersonneForm ───
   Hissé au niveau module : défini à l'intérieur de FicheClient,
   ce composant était recréé à chaque frappe (nouvelle identité de fonction à
   chaque rendu), React démontait/remontait les <Input>, perte de focus à
   chaque caractère. */
export function PersonneForm({
  person, setPerson, setPersonne: setPersonneProp, adresseDomicile, situationFamiliale, personnesRattachees, rang = "p1",
}: {
  person: PersonneData;
  setPerson: <K extends keyof PersonneData>(f: K, v: PersonneData[K]) => void;
  /** Plusieurs champs d'un coup (autocomplétion d'adresse). Par défaut, un `setPerson` par champ. */
  setPersonne?: (patch: Partial<PersonneData>) => void;
  /* PLUS DE TITRE DE CARTE : il redisait
     l'onglet juste au-dessus (le prénom deux fois) ou l'entrée du menu
     (« État civil & Famille » puis « État civil »). L'onglet ou le menu
     nomme la carte. */
  /** L'adresse (celle du foyer), saisie avec autocomplétion. */
  adresseDomicile?: React.ReactNode;
  /** Le bloc « Situation familiale » du foyer,
   *  le même dans la fiche de chaque personne ; juste au-dessus des enfants,
   *  après « Situations particulières ». */
  situationFamiliale?: React.ReactNode;
  /** « Enfants et personnes rattachées au foyer », tout en bas. */
  personnesRattachees?: React.ReactNode;
  /* Le bloc « Sociétés rattachées » n'est pas dans l'état civil : il est
     dans « Patrimoine professionnel ». */
  /** La seconde personne du couple porte ses propres clés de
   *  complétude (`civilite2`...), et seulement celles que la liste exige d'elle. */
  rang?: "p1" | "p2";
}) {
  const age = ageDepuis(person.dateNaissance);
  const setPersonne = setPersonneProp ?? ((patch: Partial<PersonneData>) => {
    for (const [champ, valeur] of Object.entries(patch)) setPerson(champ as keyof PersonneData, valeur as never);
  });
  const champ = (nom: string): string | undefined => {
    if (rang === "p1") return nom;
    return (CHAMPS_SECONDE_PERSONNE as readonly string[]).includes(nom) ? cleSecondePersonne(nom) : undefined;
  };
  return (
    <Card className="marque-card" data-testid="carte-etat-civil">
      <CardContent className="space-y-4 pt-6">
        <FieldRow>
          <Field label="Civilité" champ={champ("civilite")}>
            <Select value={person.civilite} onValueChange={(v) => setPerson("civilite", v as Civilite)}>
              <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
              <SelectContent><SelectItem value="M.">M.</SelectItem><SelectItem value="Mme">Mme</SelectItem></SelectContent>
            </Select>
          </Field>
          {/* La casse se forme à la sortie du champ
              (« Prénom NOM »), le CGP n'a pas à la corriger. */}
          <Field label="Nom" champ={champ("nom")}><Input value={person.nom} onChange={(e) => setPerson("nom", e.target.value)} onBlur={(e) => setPerson("nom", nomFamille(e.target.value))} className="h-9" /></Field>
          <Field label="Nom de naissance"><Input value={person.nomNaissance} onChange={(e) => setPerson("nomNaissance", e.target.value)} onBlur={(e) => setPerson("nomNaissance", nomFamille(e.target.value))} className="h-9" /></Field>
          <Field label="Prénom" champ={champ("prenom")}><Input value={person.prenom} onChange={(e) => setPerson("prenom", e.target.value)} onBlur={(e) => setPerson("prenom", prenomAffiche(e.target.value))} className="h-9" /></Field>
          {/* LA SAISIE ILLISIBLE SE DIT, ELLE NE SE REFUSE PAS.
              `99/99/9999`, `31/02/2000` et `abc` étaient stockés tels
              quels et le bandeau affichait « Enregistré ».
              Le CGP croyait avoir saisi une date de naissance.

              PAS DE REFUS, et ce n'est pas un oubli : la fiche
              s'enregistre quand même, et une valeur illisible ne
              lève jamais un 422 qui bloquerait tout le bilan pour un caractère.
              Ce qui manquait était le SIGNE, pas la garde.

              LE PRÉDICAT DU SERVEUR, ET LUI SEUL (`noteDateNaissance`, jumelle
              de `services/date_naissance` côté back) : c'est lui qui décide si
              la valeur descend sur `personne.date_naissance`. Deux règles
              auraient divergé au premier format accepté d'un côté et pas de
              l'autre, et elles avaient DÉJÀ divergé : une version
              antérieure s'appuyait sur `dateNaissanceIso` seule, qui ne
              connaît pas le futur. « 3000-12-31 » est un vrai jour du
              calendrier : l'écran se taisait, le serveur la jetait. */}
          <Field
            label={age === null ? "Date de naissance" : `Date de naissance (${age} ans)`}
            note={noteDateNaissance(person.dateNaissance)} champ={champ("dateNaissance")}
          >
            <ChampDate value={person.dateNaissance} onChange={(v) => setPerson("dateNaissance", v)} className="h-9" />
          </Field>
          <Field label="Lieu de naissance" champ={champ("lieuNaissance")}><Input value={person.lieuNaissance} onChange={(e) => setPerson("lieuNaissance", e.target.value)} className="h-9" /></Field>
          <Field label="Nationalité"><Input value={person.nationalite} onChange={(e) => setPerson("nationalite", e.target.value)} className="h-9" /></Field>
        </FieldRow>
        {/* L'ORDRE DES QUESTIONS DU DÉBUT DE BILAN :
            identité, coordonnées, résidence fiscale, situation
            professionnelle, situations particulières, situation familiale
            (juste au-dessus des enfants),
            personnes rattachées au foyer. */}
        <div className="pt-2 border-t">
          <p className="typo-section-title mb-3">Coordonnées</p>
          <FieldRow>
            {/* CE QUE LE CRM NE PRENDRA PAS SE DIT ICI
                (même régime que la date de naissance) : la fiche
                s'enregistre, le miroir vers le CRM écarte la valeur. */}
            <Field label="Téléphone" note={noteTelephone(person.telephone)} champ={champ("telephone")}><Input value={person.telephone} onChange={(e) => setPerson("telephone", e.target.value)} className="h-9" /></Field>
            <Field label="Email" note={noteEmail(person.email)} champ={champ("email")}><Input type="email" value={person.email} onChange={(e) => setPerson("email", e.target.value)} className="h-9" /></Field>
          </FieldRow>
          {/* On n'affiche que l'adresse du domicile (celle du foyer). */}
          {adresseDomicile}
        </div>
        <div className="pt-2 border-t">
          <p className="typo-section-title mb-3">Résidence fiscale</p>
          <FieldRow>
            {/* Avec la PPE, c'est elle qui fait sortir le contrôle LCB-FT. */}
            <Select value={person.residenceFiscale} onValueChange={(v) => setPerson("residenceFiscale", v as ResidenceFiscale)}>
              <SelectTrigger className="h-9 text-sm" aria-label="Résidence fiscale"><SelectValue /></SelectTrigger>
              <SelectContent>{RESIDENCES_FISCALES.map((r) => <SelectItem key={r.code} value={r.code}>{r.libelle}</SelectItem>)}</SelectContent>
            </Select>
            <label className="flex items-center gap-2 text-sm sm:col-span-2">
              <Checkbox
                checked={person.residenceFiscaleAutreAdresse ?? false}
                onCheckedChange={(v) => setPerson("residenceFiscaleAutreAdresse", !!v)}
              />
              Résidence fiscale à une autre adresse
            </label>
          </FieldRow>
          {person.residenceFiscaleAutreAdresse && (
            <div className="mt-3 grid gap-3 sm:grid-cols-[2fr_1fr_1.5fr]" data-testid="adresse-fiscale-autre">
              <Field label="Adresse de résidence fiscale">
                <ChampAdresse
                  valeur={person.adresseFiscale ?? ""} libelle="Adresse de résidence fiscale"
                  surSaisie={(texte) => setPerson("adresseFiscale", texte)}
                  /* Un seul appel : trois `setPerson` de suite repartent de la même
                     fiche figée, et seul le dernier survivrait. */
                  surChoix={(a) => setPersonne({ adresseFiscale: a.adresse, codePostalFiscal: a.codePostal, villeFiscale: a.ville })}
                />
              </Field>
              <Field label="Code postal fiscal" note={noteCodePostal(person.codePostalFiscal ?? "")}><Input aria-label="Code postal fiscal" value={person.codePostalFiscal ?? ""} onChange={(e) => setPerson("codePostalFiscal", e.target.value)} className="h-9" /></Field>
              <Field label="Ville fiscale" note={noteVille(person.villeFiscale ?? "")}><Input aria-label="Ville fiscale" value={person.villeFiscale ?? ""} onChange={(e) => setPerson("villeFiscale", e.target.value)} className="h-9" /></Field>
            </div>
          )}
        </div>
        <div className="pt-2 border-t">
          <p className="typo-section-title mb-3">Situation professionnelle</p>
          <FieldRow>
            <Field label="Statut" champ={champ("statutPro")}>
              <Select value={person.statutPro} onValueChange={(v) => setPerson("statutPro", v as StatutPro)}>
                <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
                <SelectContent>{statutsProposes(person.statutPro).map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
            <Field label="Profession" champ={champ("profession")}><Input value={person.profession} onChange={(e) => setPerson("profession", e.target.value)} className="h-9" /></Field>
            {person.statutPro === "Retraité(e)" && (
              <Field label="Ancienne profession"><Input value={person.ancienneProfession ?? ""} onChange={(e) => setPerson("ancienneProfession", e.target.value)} className="h-9" /></Field>
            )}
            <Field label="Employeur / Entreprise"><Input value={person.employeur} onChange={(e) => setPerson("employeur", e.target.value)} className="h-9" /></Field>
            <Field label="Secteur d'activité"><Input value={person.secteurActivite} onChange={(e) => setPerson("secteurActivite", e.target.value)} className="h-9" /></Field>
            {/* La pension
                estimée et l'âge de départ envisagé se saisissent ensemble dans
                l'étiquette Revenus (`LigneRetraite`), mêmes clés. */}
          </FieldRow>
        </div>
        {/* SITUATIONS PARTICULIÈRES : cas rares, à
            cocher en toute fin de fiche. Le revenu annuel, le niveau d'études
            et les contrats d'assurance détenus ne se saisissent plus ici ;
            leurs valeurs déjà stockées restent en base. */}
        <div className="pt-2 border-t">
          <p className="typo-section-title mb-3">Situations particulières</p>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={person.handicap} onCheckedChange={(v) => setPerson("handicap", !!v)} />
              <span>Personne en situation de handicap</span>
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={person.ppe} onCheckedChange={(v) => setPerson("ppe", !!v)} />
              <span>Personne politiquement exposée</span>
            </label>
            {/* Une seule case, pour un mineur comme
                pour un majeur. Elle s'écrit sur `sousTutelle`, le cas le plus
                exigeant de la garde de signature (un autre adulte doit signer) ;
                les anciennes cases `sousCuratelle` et `habilitationFamiliale`
                restent lues par le serveur, et la case se coche si l'une
                d'elles l'est. */}
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={person.sousTutelle || person.sousCuratelle || (person.habilitationFamiliale ?? false)}
                onCheckedChange={(v) => {
                  setPerson("sousTutelle", !!v);
                  if (!v) {
                    setPerson("sousCuratelle", false);
                    setPerson("habilitationFamiliale", false);
                  }
                }}
              />
              <span>Tutelle / curatelle</span>
            </label>
          </div>
        </div>
        {situationFamiliale}
        {personnesRattachees}
      </CardContent>
    </Card>
  );
}

/** Le bloc d'état civil du conjoint n'a jamais rien reçu. Comparé au défaut
 *  et non champ par champ : le jour où `PersonneData` gagne un champ, la
 *  règle le couvre sans qu'on y pense. */
function blocPersonneVide(personne: PersonneData): boolean {
  return JSON.stringify(personne) === JSON.stringify(defaultPersonne);
}

/** LE TOTAL D'UN BLOC, EN CHIFFRE ET NON EN PASTILLE. Arrondi dans un
 *  badge gris collé au titre (« 1,2M€ »), il
 *  pesait autant qu'une étiquette « Repris de l'audit ». Exact, à droite,
 *  devant le geste d'ajout qui le fait bouger. L'arrondi reste aux tuiles
 *  de synthèse, qui résument, quand le bloc compte. Il est à la
 *  verticale des montants des lignes (`TotalEtAjoutDuBloc`). */
function TotalEtAjout({ total, onAjouter }: { total: number; onAjouter: () => void }) {
  /* `data-ajouter` : le focus y va après la suppression de la dernière ligne du bloc.
     Il reste en « Présentation client ». */
  return (
    <TotalEtAjoutDuBloc total={total !== 0 ? euros(total) : null} ajout={<BoutonAjouter onClick={onAjouter} data-ajouter />} />
  );
}

/** Le conjoint du foyer a SA fiche : c'est elle qui fait foi, et l'écran le
 *  dit au lieu de laisser deux saisies concurrentes sans un mot.
 *  Sans cela, après une bascule de fiche, le conjoint s'écrivait
 *  « Personne 2 » au lieu de son prénom. */
function RenvoiFicheConjoint({ libelle, chemin, quoi }: { libelle: string; chemin: string | null; quoi: string }) {
  return (
    <p className="rounded-md bg-muted/30 p-3 text-xs text-muted-foreground">
      {quoi} : fiche {prepositionDe(libelle)}
      {chemin
        ? <Link to={chemin} className="font-medium text-foreground hover:underline">{libelle}</Link>
        : <span className="font-medium text-foreground">{libelle}</span>}
    </p>
  );
}

/** « PASSER EN PROSPECT » D'UN MEMBRE LEAD, sur l'écran du foyer.
 *  Il est dans l'en-tête, comme pour une
 *  personne seule, nommé par le prénom. `personne` : la personne CRM du
 *  porteur, déjà lue avec la fiche ; à défaut, la ligne propre du membre. */
function PasserEnProspectDuMembre({ membre, personne }: {
  membre: MembreBilan;
  personne?: FichePatrimonialeApi["personne"];
}) {
  const propre = useFichePropre(membre.personne_id, !personne);
  const crm = personne ?? propre.data?.personne;
  if (!crm) return null;
  const prenom = prenomAffiche(membre.prenom) || nomFamille(membre.nom);
  return (
    <PasserEnProspect
      libelle={`Passer ${prenom} en prospect`}
      lead={{
        id: membre.personne_id, prenom: crm.prenom, nom: crm.nom,
        telephone: crm.telephone, email: crm.email,
        conseiller_id: crm.conseiller_id ?? null, conseiller_nom: null,
      }}
    />
  );
}

/* ─── QuestionnaireInvestisseur ───
   Même correction : data/set reçus en props au lieu d'être fermés sur le
   scope de FicheClient. */
/** Fusionne les données chargées (partielles : la fiche peut être vide, ou
 * avoir été enregistrée avant l'ajout d'un champ) sur les valeurs par
 * défaut, comme l'ancien merge avec les fiches fictives. Tant que l'état
 * civil du bilan n'a pas son propre nom/prénom saisi, il part du nom/prénom
 * déjà connu du CRM : le CGP n'a pas à le retaper, et la
 * fiche affiche le bon prospect au lieu de "Nouveau prospect". Nom et
 * prénom vérifiés indépendamment : un formulaire où seul le prénom a été
 * saisi ne doit pas se faire écraser au rechargement suivant. */
/** ISO (YYYY-MM-DD) vers le format du champ du bilan (JJ/MM/AAAA). */
function dateNaissanceEnClair(iso: string | null): string {
  if (!iso) return "";
  const [annee, mois, jour] = iso.split("-");
  return `${jour}/${mois}/${annee}`;
}

/** Les données servies posées sur les valeurs par défaut, sans AUCUN
 * pré-remplissage CRM : la forme du bilan telle que le serveur la connaît.
 * C'est la « distante » du rebase de resynchronisation : y appliquer
 * fusionnerFiche ferait réapparaître un champ pré-rempli qu'on vient
 * d'effacer. */
/** LA FICHE TELLE QUE LE SERVEUR LA SERT. Presque `Partial<FicheData>`,
 *  aux objectifs près : le JSONB en porte DEUX formes
 *  (ancienne liste de libellés, liste de lignes), et le type de
 *  l'écran n'en connaît qu'une. `assemblerFiche` fait la conversion, une
 *  fois, à l'entrée. */
export type FicheStockee =
  Partial<Omit<FicheData, "objectifs" | "objectifsEntreprise">>
  & { objectifs?: unknown; objectifsEntreprise?: unknown };

function assemblerFiche(donnees: FicheStockee): FicheData {
  const fiche: FicheData = { ...defaultFiche, ...donnees } as FicheData;
  fiche.personne1 = { ...defaultPersonne, ...donnees.personne1 };
  fiche.personne2 = { ...defaultPersonne, ...donnees.personne2 };
  /* Une résidence fiscale vide se lit « France »,
     à l'écran comme au prochain enregistrement. */
  if (!fiche.personne1.residenceFiscale) fiche.personne1.residenceFiscale = "france";
  if (!fiche.personne2.residenceFiscale) fiche.personne2.residenceFiscale = "france";
  /* LES OBJECTIFS, DANS LEUR FORME D'AUJOURD'HUI. Une
     fiche ancienne porte une liste de libellés, une analyse de rendez-vous
     peut laisser les deux formes mêlées : l'écran n'en manipule qu'une, et
     la réécrit complète à la première correction. */
  fiche.objectifs = reprendreObjectifs(donnees.objectifs);
  fiche.objectifsEntreprise = reprendreObjectifs(donnees.objectifsEntreprise);
  /* Ce qui a changé de section (taxe foncière, charges d'emprunt,
     contrats d'assurance) est rangé à sa place d'aujourd'hui. */
  /* Les lignes « Versements PER » tenues à jour des PER, sur la fiche
     servie comme sur la locale. */
  return synchroniserFiche(moderniserFiche(fiche));
}

/** L'attribution qui désignait le propriétaire d'un montant AVANT les trois
 *  cases. Le nom n'est pas mécanique : la valorisation de société était
 *  attribuée par le bloc entier, et l'effort d'épargne n'a jamais été
 *  attribué (« la capacité d'investissement est commune par nature »). */
const ATTRIBUTION_HERITEE: Record<ChampTroisCases, keyof FicheData | null> = {
  liquidites: "liquiditesAttribution",
  effortEpargneMensuel: null,
  /* L'épargne de précaution n'a jamais porté d'attribution : elle est
     commune par nature, comme l'effort d'épargne. Le matelas d'un ménage
     n'appartient pas à l'un de ses membres. */
  epargnePrecaution: null,
  taxeFonciere: "taxeFonciereAttribution",
  chargesEmprunt: "chargesEmpruntAttribution",
  loyerCharges: "loyerChargesAttribution",
  pensionsAlimentaires: "pensionsAlimentairesAttribution",
  autresCharges: "autresChargesAttribution",
  salariesDomicile: "salariesDomicileAttribution",
  donsAssociations: "donsAssociationsAttribution",
  prevoyanceCharges: "prevoyanceChargesAttribution",
};

/** Le montant d'une fiche d'AVANT les trois cases, remis dans la case que
 *  son attribution désigne.
 *
 *  Une fiche existante porte un montant unique et une attribution
 *  (`personne1 | personne2 | Commun`, ou l'héritée `Monsieur | Madame`).
 *  Elle doit s'ouvrir sur ce qu'elle dit : un patrimoine attribué à une
 *  personne se lit dans sa case, pas dans la case commune.
 *
 *  Trois règles, dans cet ordre :
 *  - la fiche porte DÉJÀ une clé de membre : elle a été enregistrée avec les
 *    trois cases, il n'y a rien à repositionner. Le test porte sur la
 *    PRÉSENCE de la clé dans le JSON servi, pas sur sa valeur : le front
 *    envoie la forme complète de `FicheData`, les trois cases sont donc là,
 *    fussent-elles vides ;
 *  - l'attribution désigne un membre (`positionAttribution`, héritage genré
 *    compris quand il est certain) : le montant part dans sa case ;
 *  - **toute ambiguïté rend la case COMMUNE** : « Commun », attribution
 *    absente, ou héritage genré qu'on ne sait pas trancher. Le commun est le
 *    seul choix qui n'affirme rien de faux ; envoyer un patrimoine chez un
 *    conjoint au hasard est une faute que personne ne verrait passer.
 *
 *  C'est une LECTURE : rien n'est enregistré. L'état projeté devient
 *  l'instantané « déjà enregistré » de l'autosave, ouvrir une fiche ne la
 *  réécrit donc pas. Le déplacement n'est persisté qu'au premier vrai
 *  enregistrement, et il est à somme constante. */
export function projeterMontantsHerites(
  donnees: FicheStockee, fiche: FicheData,
  ctx: ContexteAttribution = contexteAttribution(fiche),
): void {
  const options = optionsAttribution(ctx);
  for (const champ of CHAMPS_TROIS_CASES) {
    const [cle1, cle2] = casesDuMontant(champ);
    if (donnees[cle1] !== undefined || donnees[cle2] !== undefined) continue;
    if (fiche[champ] === "") continue;
    const cleAttribution = ATTRIBUTION_HERITEE[champ];
    if (cleAttribution === null) continue;
    const cible = cibleAttribution(fiche[cleAttribution] as Attribution, ctx);
    // Le rang de la cible dans les pastilles EST le rang de la case : les
    // deux cases de membre sont celles des deux membres, dans l'ordre du
    // foyer. « Commun » et l'ambigu (rang 2 ou introuvable) ne bougent pas.
    const rang = options.findIndex((option) => option.cle === cible);
    if (rang !== 0 && rang !== 1) continue;
    fiche[rang === 0 ? cle1 : cle2] = fiche[champ];
    fiche[champ] = "";
  }
}

/** Les dix clés d'attribution du bilan et les quatre tableaux dont chaque
 *  ligne en porte une. */
const CLES_ATTRIBUTION = [
  "liquiditesAttribution", "societeAttribution", "impotRevenuAttribution",
  "taxeFonciereAttribution", "chargesEmpruntAttribution",
  "loyerChargesAttribution", "pensionsAlimentairesAttribution",
  "autresChargesAttribution", "revenuFiscalReferenceAttribution",
  "ifiMontantAttribution",
] as const;
const TABLEAUX_ATTRIBUES = [
  "biensImmobiliers", "placementsFinanciers", "creditsEnCours", "societes",
  "prevoyances", "titresAttribues",
] as const;

/** L'attribution d'une fiche existante, ANCRÉE sur l'identité du membre
 *  qu'elle désigne.
 *
 *  Une fiche existante porte des positions (`personne1`, `personne2`) ou
 *  des civilités (`Monsieur`, `Madame`). Les unes comme les autres se
 *  lisaient contre les deux blocs d'état civil du bilan, qui sont
 *  PERSONNELS : le même octet désignait deux personnes différentes selon la
 *  fiche ouverte. Ancrée sur un identifiant, la valeur dit la même chose des
 *  deux côtés, et le dira encore si le porteur du bilan change.
 *
 *  Trois règles, dans cet ordre :
 *  - **pas de foyer nommé, rien ne bouge** : sans membre à désigner, la
 *    position reste la meilleure description disponible (c'est le cas
 *    « marié, conjoint pas au CRM ») ;
 *  - la valeur désigne un membre de façon CERTAINE : elle devient son
 *    identifiant ;
 *  - **toute ambiguïté reste telle quelle** : « Commun », un héritage genré
 *    que les civilités du CRM ne tranchent pas, un membre qui a quitté le
 *    foyer. Rien n'est perdu, rien n'est déplacé chez le mauvais conjoint.
 *
 *  C'est une LECTURE : rien n'est enregistré, même discipline que
 *  `projeterMontantsHerites` et `projeterSocietes`. L'état projeté devient
 *  l'instantané « déjà enregistré » de l'autosave. Et elle ne rejoue pas :
 *  une valeur déjà ancrée se résout en elle-même. */
function projeterAttributions(
  fiche: FicheData, ctx: ContexteAttribution,
): void {
  if (!foyerNomme(ctx)) return;
  const ancrer = (valeur: Attribution): Attribution => {
    const cible = cibleAttribution(valeur, ctx);
    return cible === null || cible === "Commun" ? valeur : cible;
  };
  for (const cle of CLES_ATTRIBUTION) fiche[cle] = ancrer(fiche[cle]);
  for (const cle of TABLEAUX_ATTRIBUES) {
    (fiche[cle] as { attribution: Attribution }[]) = fiche[cle].map(
      (ligne) => ({ ...ligne, attribution: ancrer(ligne.attribution) }),
    );
  }
}

/** Les trois cases de valorisation d'une fiche d'avant la liste, dans
 *  l'ordre : la case du premier membre, celle du second, la commune. */
const CASES_VALORISATION_HERITEES = [
  "valorisationSocietePersonne1",
  "valorisationSocietePersonne2",
  "valorisationSociete",
] as const;

/** Le patrimoine professionnel d'une fiche d'AVANT la liste, converti en
 *  liste de sociétés. Une LECTURE : rien n'est enregistré, même
 *  discipline que `projeterMontantsHerites` juste au-dessus.
 *
 *  Trois contraintes, dans cet ordre, et l'ordre est la spécification :
 *
 *  1. **le total ne bouge pas** : ce qui était compté dans le patrimoine
 *     professionnel l'est toujours, au centime. Le seul lecteur du montant
 *     était la somme des trois cases, elle devient la somme des
 *     valorisations de la liste ;
 *  2. **aucune société n'est inventée** : trois cases remplies ne font pas
 *     trois entreprises, c'est la MÊME, mal modélisée. Une fiche ancienne
 *     donne donc UNE ligne, jamais deux ;
 *  3. **aucun montant ne part chez le mauvais conjoint** : une seule case
 *     remplie dit à qui elle est, plusieurs ne disent plus rien. Dans ce
 *     dernier cas la ligne vaut la SOMME et va en COMMUN, quitte à ce que
 *     le conseiller la corrige : le commun n'affirme rien de faux, quand
 *     une attribution mal réassignée est une faute que personne ne verrait
 *     passer (même doctrine que pour les attributions
 *     et les trois cases).
 *
 *  Ne se joue qu'une fois : le test porte sur la PRÉSENCE de `societes`
 *  dans le JSON servi, pas sur son contenu. Le front envoie la forme
 *  complète de `FicheData`, la clé est donc là dès le premier
 *  enregistrement, fût-elle une liste vide, sans quoi une liste vidée
 *  volontairement se repeuplerait des anciennes clés à chaque ouverture.
 *
 *  Rien de renseigné : rien n'est créé et RIEN N'EST EFFACÉ. `detientSociete`
 *  seul à vrai (case cochée, aucune donnée) ne fait pas une société : la
 *  liste dit désormais ce que la case disait, et la vider ici ferait perdre
 *  le seul témoin d'un bilan par ailleurs vide (`bilan_commun_rempli`). */
/** Une société neuve : les champs d'origine à blanc, et les quatre
 *  colonnes d'exercice déjà posées. */
export function societeVierge(): SocietePro {
  return {
    id: crypto.randomUUID(),
    nom: "", forme: "", valorisation: "", parts: "", attribution: "Commun",
    activite: "", nature: "", detenuPar: "", autresDetenteurs: [], siret: "",
    siegeAdresse: "", siegeCodePostal: "", siegeCommune: "",
    dateCreation: "", dateCloture: "", banquePrincipale: "",
    exercices: RANGS_EXERCICE.map(() => exerciceVierge()),
    holdingRevenusCommerciaux: "", holdingRevenusDividendes: "",
    holdingPartCommerciale: "", remontees: "",
    mandatExerce: "", statutSocialDirigeant: "", dirigeantTitulaire: "",
    remunerationDirigeant: "", dividendesPercus: "",
  };
}

export function projeterSocietes(
  donnees: FicheStockee, fiche: FicheData,
  ctx: ContexteAttribution = contexteAttribution(fiche),
): void {
  if (donnees.societes !== undefined) return;
  const remplies = CASES_VALORISATION_HERITEES.filter(
    (cle) => fiche[cle].trim() !== "",
  );
  const decrite = [fiche.nomSociete, fiche.formeSociete, fiche.partsSociete]
    .some((valeur) => valeur.trim() !== "");
  if (remplies.length === 0 && !decrite) return;
  // Le bloc portait UNE pastille pour toute la société : elle tranche tant
  // qu'aucune case de membre ne le fait, et l'héritage genré qu'on ne sait
  // pas trancher retombe sur le commun.
  const options = optionsAttribution(ctx);
  let attribution: Attribution =
    cibleAttribution(fiche.societeAttribution, ctx) ?? "Commun";
  let valorisation = "";
  if (remplies.length === 1) {
    valorisation = fiche[remplies[0]];
    // Les deux cases de valorisation sont celles des deux membres, dans
    // l'ordre du foyer : la ligne créée nomme le membre, pas le rang.
    if (remplies[0] === "valorisationSocietePersonne1") attribution = options[0].cle;
    if (remplies[0] === "valorisationSocietePersonne2") attribution = options[1].cle;
  } else if (remplies.length > 1) {
    valorisation = String(
      remplies.reduce((total, cle) => total + parseNum(fiche[cle]), 0),
    );
    attribution = "Commun";
  }
  fiche.societes = [{
    nom: fiche.nomSociete, forme: fiche.formeSociete,
    valorisation, parts: fiche.partsSociete, attribution,
  }];
  // Les anciennes clés se vident : elles sont désormais dans la ligne, les
  // laisser les compterait deux fois au premier enregistrement.
  fiche.nomSociete = "";
  fiche.formeSociete = "";
  fiche.partsSociete = "";
  fiche.valorisationSociete = "";
  fiche.valorisationSocietePersonne1 = "";
  fiche.valorisationSocietePersonne2 = "";
  fiche.detientSociete = false;
}

/** Le document servi assemblé sur les défauts, SANS pré-remplissage CRM :
 *  la fiche telle que le serveur la connaît, sans la couche d'affichage.
 *  Ce que l'écran montre passe par `fusionnerFiche`, seul et unique
 *  chemin ; celle-ci sert à raisonner sur le document
 *  nu (projections de lecture, fixtures de test). */
export function ficheDepuisDonnees(
  donnees: FicheStockee, membres: MembreBilan[] = [],
): FicheData {
  const fiche = assemblerFiche(donnees);
  const ctx = contexteAttribution(fiche, membres);
  projeterMontantsHerites(donnees, fiche, ctx);
  projeterSocietes(donnees, fiche, ctx);
  projeterAttributions(fiche, ctx);
  return fiche;
}

/** Les tableaux d'objectifs que le serveur épure de leurs lignes vides à
 *  l'écriture (`bilan_foyer.CLES_TABLEAUX_OBJECTIFS`). */
const CLES_OBJECTIFS_EPUREES: (keyof FicheData)[] = ["objectifs", "objectifsEntreprise"];

const sansLigneVide = (lignes: LigneObjectif[]) =>
  lignes.filter((l) => [l.libelle, l.horizon, l.montant].some((c) => (c ?? "").trim() !== ""));

/** Rebase champ à champ à trois voies, joué au refetch de la fiche : le
 * serveur a pu écrire le bilan pendant que le CGP tapait (analyse d'un
 * rendez-vous, proposition adoptée). Pour chaque clé : intacte
 * localement (locale === base) -> la valeur distante s'applique ; modifiée
 * localement -> la frappe gagne, elle repartira au PUT suivant.
 * personne1/personne2 se comparent champ par champ, les listes en égalité
 * structurelle (une liste retouchée reste locale en bloc). */
export function rebaserFiche(
  base: FicheData, locale: FicheData, distante: FicheData,
): FicheData {
  const fiche: FicheData = { ...distante };
  for (const cle of Object.keys(defaultFiche) as (keyof FicheData)[]) {
    if (cle === "personne1" || cle === "personne2") {
      const personne = { ...distante[cle] };
      for (const champ of Object.keys(defaultPersonne) as (keyof PersonneData)[]) {
        if (locale[cle][champ] !== base[cle][champ]) {
          // `unknown` et non `string` : `ppe` est un booléen, et la fusion
          // recopie la valeur telle quelle.
          (personne as Record<keyof PersonneData, unknown>)[champ] = locale[cle][champ];
        }
      }
      fiche[cle] = personne;
    } else if (Array.isArray(defaultFiche[cle])) {
      if (JSON.stringify(locale[cle]) !== JSON.stringify(base[cle])) {
        (fiche as Record<string, unknown>)[cle] = locale[cle];
      } else if (
        CLES_OBJECTIFS_EPUREES.includes(cle)
        && JSON.stringify(sansLigneVide(locale[cle] as LigneObjectif[]))
          === JSON.stringify(sansLigneVide(distante[cle] as LigneObjectif[]))
      ) {
        /* Le serveur épure les lignes d'objectifs vides à l'écriture : la
           réponse au PUT ne porte donc pas celle qu'on vient d'ajouter, et
           la reprendre la ferait disparaître sous les doigts. Elle ne diffère que par ces lignes : l'écran garde
           la sienne. */
        (fiche as Record<string, unknown>)[cle] = locale[cle];
      }
    } else if (locale[cle] !== base[cle]) {
      (fiche as Record<string, unknown>)[cle] = locale[cle];
    }
  }
  return fiche;
}

/** Le bilan a-t-il DÉJÀ enregistré cette clé ?
 *
 *  La question du pré-remplissage, et elle porte sur la PRÉSENCE de
 *  la clé dans le JSON servi, jamais sur sa valeur : même discipline que les
 *  trois cases et la liste de sociétés. Motif : le
 *  pré-remplissage FIGE au premier enregistrement (un changement ultérieur
 *  côté CRM ne se propage plus à un bilan déjà sauvegardé, seulement aux
 *  bilans encore vierges). À partir de là, c'est le document qui dit
 *  la valeur, fût-elle vide.
 *
 *  C'est ce qui sépare les deux cas que la valeur seule confondait, et le
 *  front envoyant la forme COMPLÈTE de `FicheData` à chaque enregistrement,
 *  la présence est un signal fiable :
 *  - un téléphone que le conseiller a effacé porte sa clé, vide : il ne se
 *    repeuple pas depuis le CRM ;
 *  - un téléphone qu'aucun enregistrement n'a jamais porté n'a pas de clé :
 *    il se pré-remplit, au chargement initial comme à la relecture. */
const jamaisEnregistree = (valeur: unknown) => valeur === undefined;

export function fusionnerFiche(
  donnees: FicheStockee, personneCrm: FichePatrimonialeApi["personne"],
  membres: MembreBilan[] = [],
): FicheData {
  // `assemblerFiche` et non `ficheDepuisDonnees` : le repositionnement des
  // montants hérités se joue UNE fois, et après le pré-remplissage
  // de la civilité juste en dessous. Elle est ce qui tranche une attribution
  // « Monsieur » ; le faire avant la lirait comme ambiguë, et le montant
  // resterait dans la case commune d'une fiche qui nomme son propriétaire.
  const fiche = assemblerFiche(donnees);
  const saisi: Partial<PersonneData> = donnees.personne1 ?? {};
  /* Nom et prénom ne sont pas un pré-remplissage mais un REPLI D'AFFICHAGE :
     ils valent tant que le bilan n'a pas les siens, sur la VALEUR
     et non sur la présence de la clé. Sans eux, la fiche d'un prospect que
     le CRM nomme s'intitule « Nouveau prospect » et sa carte « Personne 1 ».
     Le titre d'une fiche n'est pas un champ qu'on efface : une ligne
     `personne1` vide (écrite par une machine, ou par une sauvegarde partie
     d'un écran fautif) se rattrape ici. Vérifiés indépendamment l'un de
     l'autre : une fiche où seul le prénom est saisi garde son prénom. */
  if (!fiche.personne1.nom) fiche.personne1.nom = personneCrm.nom;
  if (!fiche.personne1.prenom) fiche.personne1.prenom = personneCrm.prenom ?? "";
  // La civilité du CRM pré-remplit celle du bilan. Sans
  // elle, l'attribution d'un bilan tout juste ouvert ne sait pas laquelle des
  // deux personnes est « Monsieur » et retombe sur les deux mots au lieu des
  // prénoms.
  if (jamaisEnregistree(saisi.civilite)
    && (personneCrm.civilite === "M." || personneCrm.civilite === "Mme")) {
    fiche.personne1.civilite = personneCrm.civilite;
  }
  // Tout ce que le CRM connaît déjà pré-remplit le
  // bilan, champ par champ, tant que le bilan n'a jamais enregistré la clé.
  if (jamaisEnregistree(saisi.telephone)) {
    fiche.personne1.telephone = personneCrm.telephone ?? "";
  }
  if (jamaisEnregistree(saisi.email)) fiche.personne1.email = personneCrm.email ?? "";
  // La date de naissance du CRM pré-remplit le bilan ;
  // au PUT, le serveur écrit en miroir la saisie du bilan sur la personne.
  if (jamaisEnregistree(saisi.dateNaissance)) {
    fiche.personne1.dateNaissance = dateNaissanceEnClair(personneCrm.date_naissance);
  }
  // À défaut de profession, le titre du poste : l'import y range la colonne
  // « Profession » d'un fichier, que le bilan ne doit pas perdre.
  if (jamaisEnregistree(saisi.profession)) {
    fiche.personne1.profession = personneCrm.profession || personneCrm.titre_poste || "";
  }
  // L'entreprise du lead : « Employeur / Entreprise » restait vide au
  // bilan d'un lead importé avec sa société.
  if (jamaisEnregistree(saisi.employeur)) {
    fiche.personne1.employeur = personneCrm.entreprise ?? "";
  }
  // L'adresse arrivée par le portail pré-remplit la
  // carte « Coordonnées du foyer » tant que le bilan n'en porte pas.
  if (jamaisEnregistree(donnees.adresse)) fiche.adresse = personneCrm.adresse ?? "";
  if (jamaisEnregistree(donnees.ville)) fiche.ville = personneCrm.ville ?? "";
  if (jamaisEnregistree(donnees.codePostal)) {
    fiche.codePostal = personneCrm.code_postal ?? "";
  }
  if (jamaisEnregistree(donnees.objectifsPrecisions)) {
    fiche.objectifsPrecisions = personneCrm.notes_objectifs ?? "";
  }
  const ctx = contexteAttribution(fiche, membres);
  projeterMontantsHerites(donnees, fiche, ctx);
  // Après la civilité elle aussi : c'est elle qui tranche une
  // `societeAttribution` héritée « Monsieur » sur une fiche ancienne.
  projeterSocietes(donnees, fiche, ctx);
  projeterAttributions(fiche, ctx);
  return fiche;
}


/** Le document servi tel que l'écran le MONTRE : les données du bilan, le
 *  pré-remplissage CRM, les projections de lecture.
 *
 *  UNE SEULE lecture, celle du chargement initial comme celle de toute
 *  relecture (resynchronisation après invalidation : rattachement d'un
 *  conjoint, réassignation de conseiller, analyse de RDV ;
 *  et rejeu d'un 409). C'est leur DIVERGENCE qui vidait l'écran :
 *
 *  - la relecture abandonnait le pré-remplissage dès que `updated_at`
 *    n'était pas nul, c'est-à-dire dès que n'importe quelle écriture avait
 *    touché le bilan, y compris une écriture qui n'a jamais porté d'état
 *    civil (objectifs posés par le seed, dépôt au portail, analyse
 *    de rendez-vous) ;
 *  - `rebaserFiche` fait alors ce pour quoi il est fait : un champ intact
 *    localement prend la valeur distante. Elle était vide, l'écran s'est
 *    vidé, et la sauvegarde automatique s'apprêtait à l'enregistrer.
 *
 *  Le champ volontairement effacé qui motivait ce détour
 *  est désormais tenu par la bonne question, posée une seule fois dans
 *  `fusionnerFiche` : le bilan porte-t-il déjà la CLÉ ? */
export function ficheDistante(reponse: FichePatrimonialeApi): FicheData {
  const fiche = migrerSaisiesDAvant(fusionnerFiche(
    reponse.donnees as FicheStockee,
    reponse.personne,
    // Les membres du bilan viennent avec le document : c'est le seul couple
    // (données, qui elles nomment) qui ne peut pas se désynchroniser.
    (reponse.membres_bilan ?? []) as MembreBilan[],
  ), reponse.donnees as Record<string, unknown> | null | undefined, (reponse.membres_bilan ?? []) as MembreBilan[]);
  return reponse.bilan_partage ? permuterTitulaires(fiche) : fiche;
}

/** Le champ « Liquidités » disparaît, le total
 *  des disponibilités se calcule depuis les lignes du bloc. Ses trois cases
 *  (`liquidites`, `liquiditesPersonne1`, `liquiditesPersonne2`), saisies à côté
 *  des lignes, faisaient un total qui ne venait pas des lignes. Une fiche ancienne
 *  les reprend ici en lignes de disponibilités, une par case remplie, au nom de
 *  la case (membre ou commun), et les cases se vident : le total ne change pas,
 *  et le montant se corrige dans sa ligne. Le serveur additionne cases et
 *  lignes : il lit la même somme avant et après le premier enregistrement. */
const LIBELLE_LIQUIDITES_REPRISES = "Liquidités (ancienne saisie)";
function reprendreLiquiditesEnLignes(fiche: FicheData, membres: MembreBilan[] = []): FicheData {
  const cases = casesDuMontant("liquidites");
  if (cases.every((cle) => montantEnNombre(fiche[cle]) === 0)) return fiche;
  const options = optionsAttribution(contexteAttribution(fiche, membres));
  const lignes: PlacementFinancier[] = cases.flatMap((cle, rang) => (montantEnNombre(fiche[cle]) === 0 ? [] : [{
    type: "", etablissement: "", encours: fiche[cle], dateOuverture: "", bloc: "disponibilites" as const,
    libelle: LIBELLE_LIQUIDITES_REPRISES, attribution: options[rang].cle as Attribution,
  }]));
  return {
    ...fiche, liquidites: "", liquiditesPersonne1: "", liquiditesPersonne2: "",
    placementsFinanciers: [...fiche.placementsFinanciers, ...lignes],
  };
}

/** Le loyer de la résidence
 *  principale et la prévoyance ne se saisissent plus qu'en « Charges ». Une
 *  fiche ancienne les y reprend à l'ouverture, une seule fois : le loyer
 *  mensuel devient une ligne « loyer » à l'année, les cotisations mensuelles
 *  une ligne « prévoyance » à l'année. La fiche enregistrée ensuite porte
 *  `prevoyanceCharges`, ce qui éteint la reprise des prévoyances. */
export function migrerSaisiesDAvant(
  fiche: FicheData, brut: Record<string, unknown> | null | undefined, membres: MembreBilan[] = [],
): FicheData {
  let suivante = reprendreLiquiditesEnLignes(fiche, membres);
  const loyerMensuel = fiche.residencePrincipaleLocataire ? montantEnNombre(fiche.loyerRP) : 0;
  if (loyerMensuel > 0) {
    const dejaSaisi = montantEnNombre(fiche.loyerCharges);
    suivante = {
      ...suivante, loyerCharges: String(dejaSaisi + loyerMensuel * 12),
      residencePrincipaleLocataire: false, loyerRP: "",
    };
  }
  if (brut && !("prevoyanceCharges" in brut)) {
    const annuel = (fiche.prevoyances ?? [])
      .reduce((total, ligne) => total + montantEnNombre(ligne.cotisationMensuelle), 0) * 12;
    if (annuel > 0) suivante = { ...suivante, prevoyanceCharges: String(annuel) };
  }
  return suivante;
}

/** Les listes du volet commun dont chaque ligne nomme son titulaire par
 *  POSITION (`personne1`, `personne2`, ou `foyer`). */
const LISTES_A_TITULAIRE = [
  "revenus", "credits", "retraiteDroits", "retraitePensions",
  "retraiteProduits", "liquiditesSupports",
] as const;

/** Les titulaires des lignes, d'un point de vue à l'autre.
 *
 *  Ces lignes vivent sur la ligne du PORTEUR du bilan, et leurs positions se
 *  lisent contre lui : c'est ainsi que le serveur et le bilan imprimé les
 *  lisent (`bilan_foyer.membres_porteur_en_tete`). L'écran, lui, nomme
 *  `personne1` la personne OUVERTE. Sur la fiche du conjoint, les deux ne
 *  coïncident pas : la gérance du porteur s'y cochait au nom du conjoint,
 *  et une correction écrivait l'inversion en base. La fiche du conjoint
 *  permute donc à la lecture (`ficheDistante`) et à l'écriture
 *  (`versLeBilan`) ; la permutation est sa propre inverse. */
function permuterTitulaires(fiche: FicheData): FicheData {
  const autre = (titulaire: unknown) =>
    titulaire === "personne1" ? "personne2" : "personne1";
  const permutee: Record<string, unknown> = { ...fiche };
  for (const cle of LISTES_A_TITULAIRE) {
    const lignes = (fiche as unknown as Record<string, unknown>)[cle];
    if (!Array.isArray(lignes)) continue;
    permutee[cle] = lignes.map((ligne: { titulaire?: unknown }) =>
      ligne.titulaire === "personne1" || ligne.titulaire === "personne2"
        ? { ...ligne, titulaire: autre(ligne.titulaire) }
        : ligne);
  }
  /* Le bénéficiaire de la rémunération d'une société (« Rémunération versée
     à ») est une position lui aussi, lue contre le porteur par le serveur
     (`bilan_revenus`, `dirigeantTitulaire`) : la gérance du porteur
     s'imprimait encore au nom du conjoint. */
  const societes = (fiche as unknown as Record<string, unknown>).societes;
  if (Array.isArray(societes)) {
    permutee.societes = societes.map((societe: { dirigeantTitulaire?: unknown }) =>
      societe.dirigeantTitulaire === "personne1" || societe.dirigeantTitulaire === "personne2"
        ? { ...societe, dirigeantTitulaire: autre(societe.dirigeantTitulaire) }
        : societe);
  }
  return permutee as unknown as FicheData;
}

/** Les deux fiches d'un rebase, ramenées au point de vue du document servi :
 *  si la fiche a changé de porteur entre-temps (choix du bilan, rattachement),
 *  l'état local est encore dans l'ancien point de vue, et un rebase champ à
 *  champ mêlerait les deux. La permutation étant sa propre inverse, il suffit
 *  de l'appliquer quand les deux drapeaux diffèrent. */
function auPointDeVue(
  fiche: FicheData, partageLocal: boolean | undefined, partageServi: boolean | undefined,
): FicheData {
  return Boolean(partageLocal) === Boolean(partageServi) ? fiche : permuterTitulaires(fiche);
}

/* Les parts de la fiche : la règle vit dans `lib/parts-fiscales`,
   que le bilan imprimé recalcule à l'identique
   (`bilan_fiscalite.parts_retenues`). */
const declarantsHandicapes = (fiche: FicheData, conjointHandicape?: boolean): number =>
  declarantsHandicapesDeLaFiche(fiche, conjointHandicape);
const partsCalculees = (fiche: FicheData, conjointHandicape?: boolean): number =>
  partsCalculeesDeLaFiche(fiche, conjointHandicape);
const partsRetenues = (fiche: FicheData, conjointHandicape?: boolean): number =>
  partsRetenuesDeLaFiche(fiche, conjointHandicape);

/** Le corps du PUT : les titulaires repassent du point de vue de la fiche
 *  ouverte à celui du porteur (`permuterTitulaires`). */
function versLeBilan(
  fiche: FicheData, partage: boolean | undefined, conjointHandicape?: boolean,
): Record<string, unknown> {
  /* Les parts retenues s'écrivent à chaque enregistrement, pour les
     lecteurs du blob (bilan imprimé, analyses). Plus
     d'imposition des loyers écrite, plus rien ne la lisait. */
  const calculee = {
    ...fiche, nbParts: String(partsRetenues(fiche, conjointHandicape)),
    /* Un prêt de bien resté vide (« Crédit en cours » coché, rien saisi) ne
       s'écrit jamais, quel que soit le chemin de fermeture de la fenêtre, ni
       pendant qu'elle est ouverte. */
    ...(fiche.credits ? { credits: fiche.credits.filter((c) => !(c.origine === ORIGINE_BIEN && pretVierge(c))) } : {}),
  };
  return (partage ? permuterTitulaires(calculee) : calculee) as unknown as Record<string, unknown>;
}

/** Titre de la fiche : le nom du CRM est garanti non vide (colonne NOT
 * NULL), le prénom ne l'est pas (import ou saisie rapide sans prénom) : le
 * nom seul suffit à ne pas afficher "Nouveau prospect" à tort.
 *
 * `conjoint` : le membre du FOYER, quand il y en a un. C'est LUI qui fait
 * foi : il désigne une personne réelle du CRM,
 * quand `personne2` du bilan est une saisie libre qui peut la contredire.
 * Le badge de foyer affichait déjà le bon nom pendant que le titre en
 * affichait un autre. Sans foyer, `personne2` reste la source.
 *
 * **Le nom de famille commun ne se suppose jamais**: « Marie & Jean
 * DUPONT » serait faux si le conjoint est Jean MARTIN. Il se compare, normalisé :
 * - noms identiques, ou nom du conjoint inconnu : forme courte,
 *   « Marie & Jean DUPONT » ;
 * - noms différents : les deux en entier, « Marie DUPONT & Jean
 *   MARTIN ». Aucune abréviation : on ne gagne rien à raccourcir un titre
 *   qu'on lit une fois par ouverture de fiche.
 *
 * Conjoint sans prénom : il n'entre dans le titre que si son nom DIFFÈRE
 * (« Marie DUPONT & MARTIN », qui dit quelque chose de vrai).
 * Avec le même nom, il n'y a rien à ajouter qui ne soit une répétition. */
export function nomAffiche(
  fiche: FicheData,
  deuxPersonnes: boolean,
  conjoint?: { prenom?: string | null; nom?: string | null } | null,
): string {
  const { nom, prenom } = fiche.personne1;
  if (!nom) return "Nouveau prospect";
  if (!prenom) return nomFamille(nom);
  const moi = `${prenomAffiche(prenom)} ${nomFamille(nom)}`;
  if (!deuxPersonnes) return moi;
  const autre = conjoint ?? fiche.personne2;
  const autrePrenom = (autre.prenom ?? "").trim();
  const autreNom = (autre.nom ?? "").trim();
  if (memeNomDeFamille(nom, autreNom)) {
    return autrePrenom ? `${prenomAffiche(prenom)} & ${prenomAffiche(autrePrenom)} ${nomFamille(nom)}` : moi;
  }
  return `${moi} & ${nomComplet(autrePrenom, autreNom)}`;
}

/** Un enregistrement refusé pour cause de version périmée, rejoué UNE fois
 *  sur la version fraîche.
 *
 *  La saisie n'est pas perdue et n'est pas non plus imposée : elle est
 *  rebasée, exactement comme à la resynchronisation (`rebaserFiche`), donc
 *  un champ que le conseiller vient de taper gagne, et un champ qu'il n'a
 *  pas touché prend ce que le foyer porte maintenant. Le troisième chemin
 *  possible (lui faire choisir) demanderait un écran, et l'écran a déjà
 *  disparu quand ce chemin sert : c'est celui de la sortie de fiche.
 *
 *  Une seule reprise, jamais de boucle : un second refus signifie qu'un
 *  troisième écrivain est passé entre-temps, et il vaut mieux le dire que
 *  ré-essayer sans fin. */
async function rejouerEnregistrementRefuse(
  personneId: string, base: FicheData, locale: FicheData,
  partageLocal: boolean | undefined, conjointHandicape?: boolean,
): Promise<void> {
  const distante = await lireFichePatrimoniale(personneId);
  const rebasee = rebaserFiche(
    auPointDeVue(base, partageLocal, distante.bilan_partage),
    auPointDeVue(locale, partageLocal, distante.bilan_partage),
    ficheDistante(distante),
  );
  await enregistrerFichePatrimoniale(
    personneId,
    versLeBilan(rebasee, distante.bilan_partage, conjointHandicape),
    { version: versionDeLaFiche(distante), keepalive: true },
  );
}

/* Sauvegarde automatique : `DELAI_SAUVEGARDE_MS` après la dernière frappe,
   `DELAI_REESSAI_MS` après une erreur (`components/commun/IndicateurEnregistrement`). */
/** Une panne qui dure se re-signale, au plus un toast par minute. */
const INTERVALLE_RESIGNAL_MS = 60000;
/** Le corps d'une requête `keepalive` est plafonné à 64 Kio par les
 *  navigateurs, tous envois en vol confondus : marge pour l'enveloppe JSON
 *  (version) et pour une autre requête de la page. */
const PLAFOND_KEEPALIVE_OCTETS = 60_000;

export default function FicheClient() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  // L'ancre est résolue au montage par `sectionDepuisAncre` (au-dessus, avec
  // la table des sections fusionnées) : elle ouvre la section visée, y
  // compris pour les identifiants qui ont fusionné.
  // Par défaut la fiche s'ouvre sur le premier élément du menu : Rendez-vous
  // depuis que l'Activité est en tête. Un hash
  // inconnu retombe sur ce défaut, il n'ouvre jamais une section vide.
  /* Le numéro d'enregistrement de la fiche : il change à chaque écriture
     réussie, et ce qui en dépend (l'atelier du bilan) se recompose. */
  // L'onglet de la personne affichée dans l'état civil (une personne
  // physique par onglet).
  const [ongletPersonne, setOngletPersonne] = useState<"p1" | "p2">("p1");
  /* L'écran d'un foyer : l'onglet d'état civil ouvert est celui d'un MEMBRE,
     état d'écran seulement (nul = le premier membre du foyer). */
  const [ongletMembre, setOngletMembre] = useState<string | null>(null);
  /* La hauteur des onglets d'état civil est gardée au changement d'onglet. */
  const [ongletsRef, garderHauteurOnglets] = useHauteurGardee<HTMLDivElement>();
  /* Le mode « Présentation client » masque ce
     qui est interne avant de tourner l'écran vers le client. Un état
     d'écran : il ne s'écrit jamais dans le bilan. Il survit au passage à une
     autre fiche (conjoint, société, bascule de foyer), qui remonte cet écran :
     il ne se coupe pas devant le client. Mémoire de l'onglet du navigateur. */
  const [presentation, setPresentation] = useState(lirePresentation);
  /* Le rail de l'application se retire aussi. */
  useSignalerPresentation(presentation);
  const basculerPresentation = () => {
    ecrirePresentation(!presentation);
    setPresentation(!presentation);
  };
  /* Le membre dont le bloc de conformité a ouvert l'atelier du DER : le DER
     est personnel, il se fabrique sur lui et non sur la personne de l'URL. */
  const [membreDuDER, setMembreDuDER] = useState<string | null>(null);
  /* La remarque sur une date de naissance attend qu'on quitte le champ ; pendant la
     frappe (« 14/ »), elle reprocherait une saisie qui n'est pas finie. */
  const [datesEnfantsQuittees, setDatesEnfantsQuittees] = useState<ReadonlySet<number>>(() => new Set());
  const [versionFiche, setVersionFiche] = useState(0);
  /* La fiche d'un lead se dit « Lead » et porte
     « Passer en prospect ». */
  const estUnLead = location.pathname.startsWith("/lead/");
  const [activeSection, setActiveSection] = useState<Section>(
    () => sectionDepuisAncre(location.hash) ?? "rendez-vous",
  );
  /* D'OÙ L'ON VIENT quand un atelier renvoie vers une section du bilan
     (« Gérer en détail »). Sans cette mémoire, le conseiller complétait le
     bloc manquant puis devait retrouver son document dans le menu.

     `depuis` est la section visée : le bandeau s'efface dès que le
     conseiller navigue AILLEURS de lui-même, plutôt que de suivre toute la
     fiche jusqu'à ce qu'on pense à le fermer. */
  const [retourAtelier, setRetourAtelier] = useState<
    { atelier: Section; depuis: Section; libelle: string } | null
  >(null);

  /** Quitter un atelier pour la section qui porte le champ manquant, en
   *  retenant le chemin du retour. */
  const allerCompleter = (atelier: Section, libelle: string) =>
    (section: string) => {
      const cible = section as Section;
      setRetourAtelier({ atelier, depuis: cible, libelle });
      allerASection(cible);
    };
  /* ET ELLE SUIT LA NAVIGATION, pas seulement le montage : un renvoi posé
     sur la fiche elle-même (la Conformité produit vers le parcours
     commercial, où le questionnaire de risque se remplit) ne changeait rien,
     l'initialiseur ne rejoue pas. */
  useAncreSection((hash) => sectionDepuisAncre(hash), setActiveSection);

  /**
   * CHANGER D'ONGLET EST UN PAS DE NAVIGATION : précédent et suivant
   * doivent retomber sur le bon onglet.
   *
   * La section était un état LOCAL : l'URL ne bougeait pas d'un onglet à
   * l'autre. Ouvrir une fiche, passer aux Projets, puis à la Conformité
   * produit, puis faire « précédent » ne revenait pas aux Projets : ça
   * QUITTAIT la fiche, et tout le chemin parcouru dedans était perdu.
   *
   * Le hash porte donc la section, et `useAncreSection` ci-dessus la
   * rapplique à chaque pas d'historique, avant comme arrière. `search` est
   * recopiée explicitement : `navigate({hash})` la remettrait à vide, et
   * avec elle `?retour=` (d'où l'on vient) que le bouton Retour lit.
   */
  /* LA SECTION SE POSE ICI, ET PAS SEULEMENT DANS L'URL (sur
     « Générer » du bilan patrimonial, le hash passait bien à
     `#bilan-document` mais l'écran restait sur la Conformité client).

     Pourquoi : ce geste n'écrivait que le hash, comptant sur `useAncreSection`
     pour appliquer la section. Or ce hook passe par `sectionDepuisAncre`, qui
     ne résout QUE les entrées du menu (`sidebarSections`), et les deux
     ATELIERS (`bilan-document`, `der-document`) n'en sont pas. Leur ancre
     rendait donc `null`, « une ancre inconnue ne choisit rien », et le seul
     chemin d'écran vers les deux ateliers ne menait nulle part.

     Poser l'état ici plutôt qu'élargir `sectionDepuisAncre` : cette fonction
     dit ce qu'une URL VENUE DE L'EXTÉRIEUR peut ouvrir, et un atelier n'est
     pas une adresse qu'on partage. Le hook reste utile pour les renvois entre
     onglets ; il applique la même valeur, l'effet est idempotent. */
  /* LA SECTION S'OUVRE PAR SON DÉBUT : le hash
     changeait sans toucher au défilement, et la section suivante s'affichait
     à la hauteur où l'on avait lu la précédente, son titre hors de l'écran.
     Seulement quand le haut du contenu est déjà passé au-dessus : depuis le
     haut de la fiche, l'en-tête reste où il est. */
  const contenuRef = useRef<HTMLDivElement>(null);
  const allerASection = (section: Section) => {
    setActiveSection(section);
    navigate({ hash: `#${section}`, search: location.search });
    const contenu = contenuRef.current;
    // Le cadre qui défile est le `main` de l'AppLayout, sous sa barre : c'est
    // son bord haut qui compte, pas celui de la fenêtre.
    const bordDuCadre = contenu?.closest("main")?.getBoundingClientRect().top ?? 0;
    if (contenu && contenu.getBoundingClientRect().top < bordDuCadre) {
      contenu.scrollIntoView?.({ block: "start" });
    }
  };
  /* Une fiche ouverte SANS ancre n'en avait aucune à retrouver : le premier
     pas en arrière tombait sur une URL que `sectionDepuisAncre` ne résout
     pas, et l'écran ne bougeait pas. On la pose au montage, en REMPLACEMENT
     (aucune entrée d'historique de plus) : tout retour arrière retombe
     désormais sur une section nommée. */
  useEffect(() => {
    if (!location.hash) {
      navigate(
        { hash: `#${activeSection}`, search: location.search },
        { replace: true },
      );
    }
    // Au montage seul : ensuite, c'est `allerASection` qui écrit le hash.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // D'OÙ L'ON VIENT (`?retour=`, vocabulaire fermé de `lib/chemins`). Le
  // bouton faisait un pas d'HISTORIQUE : depuis une
  // fiche rouverte après un passage par un autre écran, ce pas
  // retombait sur cet écran, qui renvoie lui-même ici, et l'aller-retour ne
  // sortait plus. Sans provenance (lien direct, favori, recherche globale),
  // le pas en arrière reste le repli : c'est ce qui approche le mieux, et on
  // ne dégrade pas ce qui marchait.
  const provenance = origineFiche(new URLSearchParams(location.search).get("retour"));
  const revenir = () => {
    if (provenance) navigate(provenance.chemin);
    else navigate(-1);
  };
  const libelleRetour = provenance ? `Retour ${provenance.libelle}` : "Retour";

  // Badge « N pièces reçues » : la visite PRÉCÉDENTE est lue une
  // seule fois au montage (initialiseur), la visite courante est consignée
  // ensuite : le badge reste allumé pendant toute la visite et s'éteint à
  // la suivante, sauf nouveau dépôt entre-temps (lib/lien-depot-visite).
  /* Le champ manquant choisi dans le détail de la complétude. Il se
     rejoint une fois son étiquette affichée (rendu suivant). */
  const [champVise, setChampVise] = useState<string | null>(null);
  const [detailMenuOuvert, setDetailMenuOuvert] = useState(false);
  /* Le focus va au champ rejoint, pas au déclencheur, seulement quand un champ a été choisi. */
  const champChoisiDuMenu = useRef(false);
  useEffect(() => {
    if (!champVise) return;
    // Après le rendu de l'étiquette et la fermeture du détail de complétude.
    const minuterie = window.setTimeout(() => {
      focaliserChamp(champVise);
      setChampVise(null);
    }, 60);
    return () => window.clearTimeout(minuterie);
  }, [champVise, activeSection, ongletPersonne]);
  const foyerQ = useFoyer(id ?? "");
  /* L'ÉCRAN SE CHARGE SUR LE PORTEUR (écran unique) :
     un foyer à deux rend le même écran depuis la fiche de l'un ou de
     l'autre. La fiche patrimoniale se lit et s'écrit sur le porteur du
     bilan, qui la sert sans permutation (`bilan_partage` faux). Unifié =
     au moins deux membres visibles, aucun choix de bilan en attente, et un
     porteur que ce conseiller voit ; sinon la personne de l'URL, comme
     avant. Tout ce qui n'est pas la fiche patrimoniale reste sur `id`. */
  const foyer = foyerQ.data;
  const porteurDuFoyer = foyer?.bilan_personne_id ?? null;
  const unifieSelonLeFoyer = Boolean(
    foyer && id && foyer.membres.length > 0 && !foyer.choix_bilan_requis && porteurDuFoyer
      && (porteurDuFoyer === id || foyer.membres.some((m) => m.id === porteurDuFoyer)),
  );
  /* LA FICHE MONTRÉE EST FIGÉE pour ce montage, dès que le foyer a répondu
     (ou échoué : on reste alors sur l'URL). Un refetch du foyer (retour
     d'onglet, foyer changé ailleurs, erreur puis reprise) ne change jamais
     de personne sous les doigts du conseiller. Seul un geste de foyer fait
     DEPUIS cet écran (`GesteFoyerContext` : rattachement, conjoint créé,
     choix du bilan, détachement) la dégèle, jusqu'à la réponse fraîche du
     foyer ; une erreur à ce moment garde la fiche précédente. Nouvelle URL,
     nouvelle décision. */
  const [fige, setFige] = useState<{ pour: string; idFiche: string; unifie: boolean } | null>(null);
  const [degeleLe, setDegeleLe] = useState<number | null>(null);
  const figeCourant = fige && fige.pour === id ? fige : null;
  const foyerUnifie = figeCourant ? figeCourant.unifie : unifieSelonLeFoyer && !foyerQ.isPending;
  const idFiche: string = figeCourant
    ? figeCourant.idFiche
    : foyerUnifie ? porteurDuFoyer! : (id ?? "");
  useEffect(() => {
    if (!id || foyerQ.isPending) return;
    const decision = {
      pour: id, unifie: unifieSelonLeFoyer, idFiche: unifieSelonLeFoyer ? porteurDuFoyer! : id,
    };
    if (!figeCourant) {
      setFige(decision);
      return;
    }
    if (degeleLe === null || foyerQ.isFetching) return;
    if (foyerQ.errorUpdatedAt >= degeleLe) setDegeleLe(null);
    else if (foyerQ.dataUpdatedAt >= degeleLe) {
      setDegeleLe(null);
      setFige(decision);
    }
  }, [
    id, foyerQ.isPending, foyerQ.isFetching, foyerQ.dataUpdatedAt, foyerQ.errorUpdatedAt,
    unifieSelonLeFoyer, porteurDuFoyer, figeCourant, degeleLe,
  ]);
  const degelerSurGesteFoyer = useCallback(() => setDegeleLe(Date.now()), []);

  const [visitePrecedente] = useState<string | null>(() => lireVisiteFiche(id ?? ""));
  useEffect(() => {
    if (id) consignerVisiteFiche(id);
  }, [id]);
  const etatLienDepot = useEtatLienDepot(id ?? "");
  const nbPiecesRecuesNouvelles = nbPiecesNouvelles(
    etatLienDepot.data,
    visitePrecedente,
  );
  const ficheQ = useQuery({
    queryKey: clesCrm.fichePatrimoniale(idFiche),
    queryFn: () => lireFichePatrimoniale(idFiche),
    // Le foyer d'abord : il dit sur qui la fiche se lit. Le squelette de
    // chargement couvre l'attente ; un foyer en erreur retombe sur l'URL.
    enabled: !!id && !foyerQ.isPending,
    // Formulaire long (~80 champs), édité sur plusieurs minutes : un refetch
    // en arrière-plan (retour d'onglet, etc.) écraserait une saisie en
    // cours si l'état local se resynchronisait dessus. On charge une fois.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  // LE RESPONSABLE CONFORMITÉ LIT LA FICHE, IL NE LA RÉÉCRIT PAS : le
  // serveur refuse de toute façon. Le bilan se
  // lit en champs désactivés, les gestes d'écriture de l'en-tête
  // disparaissent ; le contrôle LCB-FT et les téléchargements restent. Le
  // signal est celui de CE dossier (`peut_ecrire`), `/moi` à
  // défaut : la fiche d'un confrère se lit sans boutons qui échouent en 404.
  // Les sections le lisent par `EcritureDuDossier`, posé autour de la page.
  const ecritureDossier = useEcritureDossier(ficheQ.data?.peut_ecrire);
  /* SAUF À L'OUVERTURE DE L'ONGLET QUESTIONNAIRES (un
     questionnaire rempli s'affichait vide). Une réponse
     arrivée par le portail (canal public, sans invalidation côté CGP)
     n'apparaissait qu'après un rechargement complet. On relit la fiche à
     l'ouverture de l'onglet ; l'effet de fusion ci-dessous rapproche la
     lecture de la saisie en cours, rien ne s'écrase. */
  useEffect(() => {
    if (activeSection === "conformite-client" && idFiche && !foyerQ.isPending) void ficheQ.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSection, idFiche]);

  const [data, setData] = useState<FicheData>(defaultFiche);
  // Un seul chargement initial par personne (pas à chaque changement de
  // référence de ficheQ.data, y compris celui que déclenche notre propre
  // setQueryData après un Enregistrer) : sinon une frappe en cours pendant
  // la sauvegarde serait écrasée par la réponse du PUT.
  const chargeePourId = useRef<string | null>(null);
  /* LA FICHE LUE N'A PAS ENCORE ATTEINT L'ÉCRAN. Le
     chargement pose l'instantané « déjà enregistré »
     avant le rendu de la fiche lue ; si ce rendu lève, `dataRef` garde la
     fiche précédente (la fiche vide, ou celle d'une autre personne) et le
     démontage l'envoyait au serveur : bilan entier effacé. Tant que ce ref
     n'est pas vidé par l'effet qui suit le commit, aucun envoi ne part. */
  const ficheEnRoute = useRef<FicheData | null>(null);
  /* LE POINT DE VUE DE L'ÉTAT LOCAL (`permuterTitulaires`) : posé en même
     temps que lui, à chaque chargement et à chaque rebase, et lu au PUT.
     Le relire dans le cache au moment d'envoyer prenait le drapeau d'un
     document plus récent que la saisie. */
  const partageRef = useRef<boolean | undefined>(undefined);

  useEffect(() => {
    if (!ficheQ.data) return;
    const partageServi = ficheQ.data.bilan_partage;
    if (chargeePourId.current !== idFiche) {
      // `ficheDistante` et pas une lecture à part : le chargement et la
      // relecture doivent lire le même document de la même façon, sinon la
      // seconde efface ce que la première a montré.
      const fusionnee = ficheDistante(ficheQ.data);
      setData(fusionnee);
      ficheEnRoute.current = fusionnee;
      partageRef.current = partageServi;
      chargeePourId.current = idFiche;
      // L'état chargé est l'état « déjà enregistré » : la sauvegarde
      // automatique ne partira qu'à la première vraie frappe.
      derniereEnregistree.current = JSON.stringify(fusionnee);
      return;
    }
    // Même personne, fiche rechargée : le serveur a pu écrire le bilan sans
    // passer par cet écran (analyse d'un rendez-vous, proposition
    // adoptée) et l'invalidation a refait le GET. Rebase champ à champ à
    // trois voies : base = dernier instantané parti au
    // serveur, locale = l'état courant, distante = le GET. Un champ intact
    // localement prend la valeur distante, un champ en cours de saisie la
    // garde (il repartira au PUT). Le document distant se lit par le MÊME
    // chemin que celui du chargement : une relecture plus pauvre que le
    // chargement s'écrirait directement à l'écran.
    const distante = ficheDistante(ficheQ.data);
    const partageLocal = partageRef.current;
    const base: FicheData = derniereEnregistree.current
      ? auPointDeVue(
        JSON.parse(derniereEnregistree.current) as FicheData, partageLocal, partageServi,
      )
      : distante;
    // La base devient la distante : ce qui reste de local non poussé rend
    // l'instantané différent et arme l'autosave normalement. Écrit dans le
    // corps de l'effet, jamais dans l'updater : il doit rester pur (le mode
    // concurrent peut le rejouer).
    derniereEnregistree.current = JSON.stringify(distante);
    partageRef.current = partageServi;
    /* La base est sans les ajouts en cours (l'instantané
       parti) ; la locale aussi, puis l'ajout se repose (`remettreBrouillons`). */
    const brouillons = brouillonsRef.current;
    setData((prev) => {
      const locale = auPointDeVue(prev, partageLocal, partageServi);
      const rebasee = remettreBrouillons(
        rebaserFiche(base, sansBrouillons(locale, brouillons), distante), locale, brouillons,
      );
      return JSON.stringify(rebasee) === JSON.stringify(prev) ? prev : rebasee;
    });
  }, [ficheQ.data, idFiche]);

  /* ─── Sauvegarde automatique ───
     Plus de bouton Enregistrer : tout ce qui s'écrit dans la fiche part
     tout seul. Trois déclencheurs :
     - le débounce : DELAI_SAUVEGARDE_MS après la dernière frappe ;
     - la sortie de la fiche (démontage ou changement de personne) ;
     - l'onglet qui se cache (visibilitychange), meilleur effort avant une
       fermeture du navigateur.
     Garde-fous : jamais deux envois en même temps (une frappe pendant
     l'envoi ré-arme un envoi derrière) ; jamais d'envoi si rien n'a changé
     depuis le dernier parti (comparaison d'instantanés JSON) ; une erreur
     réessaie toute seule (DELAI_REESSAI_MS), signalée une fois. */
  const [etatSauvegarde, setEtatSauvegarde] = useState<EtatEnregistrement>("repos");
  const dataRef = useRef(data);
  /* Les ajouts dont la fenêtre est ouverte
     (`sansBrouillons`), posés plus bas, au rendu, depuis l'état des fenêtres. */
  const brouillonsRef = useRef<Brouillons>({});
  const ficheAEnvoyer = useCallback(() => sansBrouillons(dataRef.current, brouillonsRef.current), []);
  /* Le handicap du conjoint qui a sa fiche, pour les parts
     écrites à l'enregistrement (`versLeBilan`) ; posé plus bas, au rendu. */
  const handicapDuConjointRef = useRef<boolean | undefined>(undefined);
  const handicapVu = useRef<{ autre: string; valeur: boolean } | null>(null);
  // Assignée en effet, jamais pendant le rendu : une
  // écriture de ref en phase de rendu est un effet de bord que le mode
  // concurrent peut rejouer ou jeter ; l'effet court après chaque commit,
  // toujours avant le débounce de 2 s qui la lit.
  useEffect(() => {
    dataRef.current = data;
    if (data === ficheEnRoute.current) ficheEnRoute.current = null;
  });
  // Instantané JSON de la dernière version partie au serveur : le
  // comparateur qui décide s'il y a quelque chose à envoyer. Nul tant que
  // la fiche n'est pas chargée : rien ne part avant la première frappe.
  const derniereEnregistree = useRef<string | null>(null);
  const minuterie = useRef<ReturnType<typeof setTimeout> | null>(null);
  const envoiEnCours = useRef(false);
  // Horodatage du dernier toast d'erreur : une panne qui DURE se
  // re-signale (signalée une seule fois, une longue
  // panne deviendrait silencieuse), sans un toast à chaque réessai de 10 s.
  const { compteRendu, fait, refus } = useCompteRendu();
  const derniereErreurSignaleeLe = useRef(0);
  const sauvegarderRef = useRef<() => void>(() => {});

  /** Un signal qui se répète tant que la cause dure, au plus une fois par
   *  minute : ni un toast par réessai de 10 s, ni un silence de dix
   *  minutes. Le même compteur sert à la panne et au refus de version, un
   *  seul message à la fois à l'écran. */
  const signalerUneFoisParMinute = useCallback(
    (message: string, gravite: "erreur" | "avertissement" = "erreur") => {
      if (Date.now() - derniereErreurSignaleeLe.current <= INTERVALLE_RESIGNAL_MS) {
        return;
      }
      derniereErreurSignaleeLe.current = Date.now();
      /* LE SIGNAL S'ÉCRIT EN TÊTE DE FICHE : en toast muet, une panne
         d'enregistrement ne laissait RIEN à l'écran : la saisie continuait
         de se remplir, personne ne savait qu'elle ne partait plus au serveur.

         LA NUANCE DES DEUX GRAVITÉS TIENT : une panne se lit en rouge, un
         refus de version en ton neutre. `CompteRendu` porte les deux, c'est
         la même distinction que celle du toast d'avant. */
      if (gravite === "erreur") refus(null, message);
      else fait(message);
    },
    [fait, refus],
  );

  const programmerSauvegarde = useCallback((delaiMs: number = DELAI_SAUVEGARDE_MS) => {
    if (minuterie.current) clearTimeout(minuterie.current);
    minuterie.current = setTimeout(() => sauvegarderRef.current(), delaiMs);
  }, []);

  /* La version du document que cet écran a sous les yeux : celle du
     cache, c'est-à-dire du dernier GET ou de la dernière réponse de PUT.
     C'est la seule source juste : l'état local `data` ne porte pas de
     version, et une version reconstruite serait une version inventée. */
  /** Le point de vue de l'état local, celui dans lequel `data` est écrit
   *  (`partageRef`, posé avec lui). */
  const partageEnCache = useCallback(() => partageRef.current, []);
  const versionEnCache = useCallback(() => {
    const servie = queryClient.getQueryData<FichePatrimonialeApi>(
      clesCrm.fichePatrimoniale(idFiche),
    );
    return versionDeLaFiche(
      servie ?? { updated_at: null, bilan_personne_id: null },
    );
  }, [idFiche, queryClient]);

  /* Le bilan d'un foyer est COMMUN : patrimoine, revenus, charges,
     fiscalité et objectifs viennent de la même ligne pour les deux membres.
     Un enregistrement change donc aussi ce que l'AUTRE fiche doit montrer.
     Sans cette invalidation, y revenir resservait l'ancien cache, pour
     toujours : la fiche est chargée en `staleTime: Infinity` (un formulaire
     de quatre-vingts champs édité sur plusieurs minutes ne se fait pas
     écraser par un refetch d'arrière-plan), donc rien ne la rafraîchissait
     jamais. Le conseiller voyait une fiche vide et ressaisissait.

     La fiche COURANTE est exclue, et c'est le point : l'invalider
     déclencherait le refetch que `staleTime: Infinity` interdit justement,
     par-dessus la saisie en cours. */
  const rafraichirLesAutresFiches = useCallback(() => {
    void queryClient.invalidateQueries({
      predicate: (requete) =>
        requete.queryKey[0] === "fiche-patrimoniale" && requete.queryKey[1] !== idFiche,
    });
  }, [idFiche, queryClient]);

  /** `sortie` : la page se cache ou se décharge. L'envoi part alors en `keepalive`, pour que le
   *  rechargement ne l'annule pas, sauf si le corps dépasse le plafond du
   *  navigateur pour ces requêtes : il part alors normalement, et
   *  l'avertissement de `beforeunload` laisse le temps qu'il aboutisse. */
  const sauvegarder = useCallback(async ({ sortie = false }: { sortie?: boolean } = {}) => {
    // Sans la capacité d'écrire, rien ne part : un champ resté
    // hors des `fieldset` ne déclencherait qu'un 403.
    if (!ecritureDossier) return;
    // `chargeePourId` : l'état local est-il celui de CETTE fiche ? Quand le
    // porteur change (rattachement, choix du bilan), il porte encore la
    // fiche d'avant jusqu'au chargement de la nouvelle : rien ne part.
    if (
      !idFiche || envoiEnCours.current || derniereEnregistree.current === null
      || ficheEnRoute.current !== null || chargeePourId.current !== idFiche
    ) return;
    /* Un ajout dont la fenêtre est ouverte ne
       part pas ; l'instantané compare ce qui part, pas l'écran. */
    const aEnvoyer = ficheAEnvoyer();
    const instantane = JSON.stringify(aEnvoyer);
    if (instantane === derniereEnregistree.current) {
      // Rien à envoyer (un ajout en cours, une frappe défaite) : l'indicateur ne tourne pas.
      setEtatSauvegarde((etat) => (etat === "modifie" ? "repos" : etat));
      return;
    }
    envoiEnCours.current = true;
    setEtatSauvegarde("en_cours");
    try {
      const reponse = await enregistrerFichePatrimoniale(
        idFiche, versLeBilan(aEnvoyer, partageEnCache(), handicapDuConjointRef.current),
        {
          version: versionEnCache(),
          ...(sortie && new TextEncoder().encode(instantane).length < PLAFOND_KEEPALIVE_OCTETS
            ? { keepalive: true } : {}),
        },
      );
      derniereEnregistree.current = instantane;
      derniereErreurSignaleeLe.current = 0;
      queryClient.setQueryData(clesCrm.fichePatrimoniale(idFiche), reponse);
      rafraichirLesAutresFiches();
      if (JSON.stringify(ficheAEnvoyer()) !== instantane) {
        // Frappe pendant l'envoi : la suite part au prochain débounce.
        setEtatSauvegarde("modifie");
        programmerSauvegarde();
      } else {
        setEtatSauvegarde("enregistre");
      }
      // CE QUI SUIT LA FICHE SE MET À JOUR TOUT SEUL : l'atelier
      // du bilan lit ce numéro dans sa clé de cache
      // et recompose son verdict et son aperçu. Sans lui, il fallait cliquer
      // « Revérifier » après chaque saisie, et rien ne le disait.
      setVersionFiche((numero) => numero + 1);
    } catch (e) {
      if (estFichePerimee(e)) {
        /* La fiche a changé pendant qu'on la tenait : un rattachement, un
           choix de bilan, l'autre membre du foyer, une écriture serveur.
           Le serveur a REFUSÉ d'écraser, il n'y a donc rien de perdu, mais
           il ne faut pas renvoyer le même document : c'est le refetch qui
           rebase la saisie sur ce que le foyer porte maintenant
           (`rebaserFiche`), et le débounce qui renvoie la fusion. Sans le
           refetch, le même envoi repartirait avec la même version périmée
           et le refus tournerait en boucle. */
        setEtatSauvegarde("modifie");
        signalerUneFoisParMinute(
          "La fiche a changé de son côté (foyer, écriture automatique) : "
          + "elle a été rechargée, votre saisie est conservée et repart.",
          "avertissement",
        );
        void queryClient
          .invalidateQueries({ queryKey: clesCrm.fichePatrimoniale(idFiche) })
          .then(() => programmerSauvegarde());
        return;
      }
      setEtatSauvegarde("erreur");
      // L'indicateur d'en-tête dit l'état en continu (« Enregistrement
      // impossible : nouvel essai automatique », en rouge, sur tous les onglets).
      // Le bandeau générique « Erreur lors
      // de l'enregistrement de la fiche. » le redisait au-dessus de Retour et
      // décalait l'en-tête de 28 px. Il ne parle plus que si le serveur dit
      // POURQUOI (un refus motivé, `motifDeRefus`) : une information de plus.
      const raison = motifDeRefus(e);
      if (raison) signalerUneFoisParMinute(raison);
      programmerSauvegarde(DELAI_REESSAI_MS);
    } finally {
      envoiEnCours.current = false;
    }
  }, [
    idFiche, queryClient, programmerSauvegarde, versionEnCache, partageEnCache,
    signalerUneFoisParMinute, rafraichirLesAutresFiches, ecritureDossier, ficheAEnvoyer,
  ]);
  // Assignée en effet, jamais en phase de rendu : une
  // écriture de ref pendant le rendu est un effet de bord que le mode
  // concurrent peut rejouer ou jeter ; l'effet court après chaque commit,
  // toujours avant qu'un débounce (2 s minimum) ne la lise.
  useEffect(() => {
    sauvegarderRef.current = () => {
      void sauvegarder();
    };
  }, [sauvegarder]);

  // Quitter la fiche enregistre ce qui reste : navigation interne
  // (démontage, changement de personne) en tir direct : le composant
  // disparaît, l'indicateur n'a plus rien à dire. Garde anti-concurrence :
  // si un envoi débounce est déjà en vol, ne pas
  // tirer un second PUT par-dessus (deux écritures concurrentes, la plus
  // vieille pouvait gagner). `keepalive` : le navigateur laisse la
  // requête aboutir même si la page se décharge dans la foulée.
  useEffect(() => {
    return () => {
      if (minuterie.current) clearTimeout(minuterie.current);
      if (
        idFiche &&
        chargeePourId.current === idFiche &&
        !envoiEnCours.current &&
        derniereEnregistree.current !== null &&
        ficheEnRoute.current === null &&
        JSON.stringify(ficheAEnvoyer()) !== derniereEnregistree.current
      ) {
        // Meilleur effort intégral : ni un rejet ni une levée synchrone
        // ne doivent sortir d'un démontage.
        const locale = ficheAEnvoyer();
        const base = JSON.parse(derniereEnregistree.current) as FicheData;
        try {
          void Promise.resolve(
            enregistrerFichePatrimoniale(
              idFiche,
              versLeBilan(locale, partageEnCache(), handicapDuConjointRef.current),
              { version: versionEnCache(), keepalive: true },
            ),
          ).then(
            // Le chemin de la BASCULE : on quitte la fiche de l'un pour celle
            // de l'autre, et c'est l'autre qui doit montrer ce qu'on vient
            // d'écrire. Elle est déjà en train de se monter : l'invalidation
            // la fait recharger au lieu de resservir son cache.
            () => rafraichirLesAutresFiches(),
          ).catch((e) => {
            /* Un refus de version sur CE chemin est le cas du bandeau de
               bascule : on quitte la fiche de l'un pour celle de l'autre,
               et ce qu'on vient de taper part sur une version que le foyer
               n'a plus. Ne pas l'avaler : on relit, on rebase, on renvoie
               une fois. Si ça refuse encore, le conseiller doit le savoir,
               il vient de quitter l'écran qui l'aurait dit. */
            if (!estFichePerimee(e)) {
              // Plus d'écran pour le dire ; le débounce avait déjà réduit
              // la fenêtre à quelques secondes de saisie au pire.
              return;
            }
            return rejouerEnregistrementRefuse(idFiche, base, locale, partageEnCache(), handicapDuConjointRef.current).catch(() => {
              refus(
                null,
                "La fiche que vous venez de quitter a changé entre-temps : "
                + "vos dernières modifications n'ont pas été enregistrées. "
                + "Rouvrez-la pour vérifier.",
              );
            });
          });
        } catch {
          // Même sort qu'un rejet.
        }
      }
    };
    // `versionEnCache` ne change qu'avec `idFiche` : la dépendance ne rejoue
    // aucun nettoyage de plus qu'avant. `refus` est stable (`useCallback`).
  }, [idFiche, versionEnCache, partageEnCache, rafraichirLesAutresFiches, refus, ficheAEnvoyer]);

  /* ONGLET CACHÉ, RECHARGÉ OU FERMÉ.
     Un régime matrimonial choisi puis F5 300 ms après était perdu sans un
     mot : le rechargement ne démonte pas React, et l'envoi de
     `visibilitychange`, parti sans keepalive, était annulé par la page qui
     se déchargeait.

     Deux gestes, parce qu'ils ne couvrent pas la même chose :
     - l'envoi part en keepalive dès que le corps tient sous le plafond du
       navigateur (~64 Ko, une fiche ordinaire en pèse quelques-uns) ;
     - `beforeunload` fait avertir le navigateur tant qu'une saisie n'est
       pas partie ou qu'un envoi est en vol : c'est le seul filet pour une
       fiche trop lourde pour keepalive, et pour l'envoi déjà en route. */
  useEffect(() => {
    const purger = () => {
      if (document.visibilityState === "hidden") void sauvegarder({ sortie: true });
    };
    const avantDeQuitter = (evenement: BeforeUnloadEvent) => {
      const enAttente = derniereEnregistree.current !== null
        && ficheEnRoute.current === null
        && JSON.stringify(ficheAEnvoyer()) !== derniereEnregistree.current;
      if (!enAttente && !envoiEnCours.current) return;
      void sauvegarder({ sortie: true });
      evenement.preventDefault();
      // Les navigateurs qui ne lisent pas `preventDefault` (Chrome ancien).
      evenement.returnValue = "";
    };
    document.addEventListener("visibilitychange", purger);
    window.addEventListener("beforeunload", avantDeQuitter);
    return () => {
      document.removeEventListener("visibilitychange", purger);
      window.removeEventListener("beforeunload", avantDeQuitter);
    };
  }, [sauvegarder, ficheAEnvoyer]);

  const set = <K extends keyof FicheData>(key: K, value: FicheData[K]) => {
    setData((prev) => ({ ...prev, [key]: value }));
    // Le point de passage unique de TOUTES les éditions de la fiche
    // (setP1/setP2, add/remove/update, toggles) : c'est ici que
    // l'enregistrement automatique s'arme.
    setEtatSauvegarde("modifie");
    programmerSauvegarde();
  };

  // Générique sur le champ : `ppe` est un booléen.
  const setP1 = <K extends keyof PersonneData>(field: K, value: PersonneData[K]) =>
    set("personne1", { ...data.personne1, [field]: value });
  const setP2 = <K extends keyof PersonneData>(field: K, value: PersonneData[K]) =>
    set("personne2", { ...data.personne2, [field]: value });

  /* CE QUI OUVRE L'ÉCRAN À DEUX PERSONNES, et rien d'autre : tout ce qui
     concerne un foyer n'apparaît que quand on le précise. Le seul geste qui
     le précise est le rattachement d'un conjoint dans « Situation
     familiale », qui nomme une personne réelle.

     La SITUATION MATRIMONIALE ne le fait plus : cocher « Marié(e) » peuplait
     la fiche d'un « Personne 2 » et d'un « Commun » que personne n'avait
     nommés, sur tout le bilan. Un mariage se déclare sans que le cabinet
     s'occupe du conjoint (une personne peut se dire mariée et être seule
     suivie).

     `deuxPersonnes` et non `isCouple` : le nom disait le mariage, il dit
     maintenant ce qu'il commande vraiment, deux personnes à l'écran.

     RIEN N'EST MASQUÉ POUR AUTANT. Une fiche ancienne saisie à deux
     garde à l'écran ce qu'elle porte déjà, par des gardes LOCALES qui ne
     regardent que leur propre donnée : les trois cases d'un montant dont
     une case de membre est remplie (`troisCases`), le bloc d'état civil du
     conjoint s'il n'est pas vide, son revenu dans le total, ses
     questionnaires s'ils portent des réponses. Un déclencheur global qui
     les rouvrirait toutes ensemble ferait réapparaître « Personne 2 » et
     « Commun » sur toute la fiche pour une seule saisie, ce qu'on veut
     justement éviter.

     Un foyer au CRM suffit, sans que la situation matrimoniale soit
     ressaisie : sinon la fiche du conjoint n'afficherait aucune attribution
     alors que le bilan qu'elle montre en porte. */
  const membresFoyer = foyerQ.data?.membres ?? [];
  const estMarie = SITUATIONS_EN_COUPLE.has(data.situationMatrimoniale);
  const cellule = celluleConjoint(data.situationMatrimoniale);
  // L'onglet de la seconde personne : un conjoint ACTUEL seulement.
  const conjointActuelAttendu = cellule !== null && !cellule.precedent;
  /* Qui le bilan nomme, servi AVEC le document : porteur du bilan en
     tête, ordre du foyer et non de la fiche ouverte. C'est la seule source
     qui dise la même chose des deux côtés. Vide sur un back plus ancien,
     et l'écran retombe alors sur les deux blocs d'état civil, exactement
     comme avant. */
  const membresBilan = (ficheQ.data?.membres_bilan ?? []) as MembreBilan[];
  /* Les mêmes membres dans l'ordre FIXE du foyer (premier membre, puis
     ancienneté) : celui de l'affichage. `membresBilan` reste l'ordre
     d'interprétation des positions héritées. */
  const membresOrdonnes = (ficheQ.data?.membres_foyer ?? []) as MembreBilan[];
  const ctxAttribution = contexteAttribution(data, membresBilan);
  // Les deux membres se nomment PAREIL partout : par leur prénom réel quand
  // le foyer les connaît, par le bloc d'état civil saisi à défaut. Une seule
  // source pour les pastilles, la lentille, les trois cases et les titres de
  // cartes. Les cases d'un
  // montant à trois cases sont des positions lues contre le porteur
  // (`optionsParPosition`) ; pastilles et colonnes s'affichent dans l'ordre
  // du foyer.
  const optionsParPosition = optionsAttribution(ctxAttribution);
  const options = optionsDansLOrdreDuFoyer(optionsParPosition, membresOrdonnes);
  /* Les colonnes des montants à trois cases s'AFFICHENT dans l'ordre du
     foyer, comme les pastilles ; chaque case garde sa clé positionnelle. */
  const ordreColonnes = options.slice(0, 3).map((o) => optionsParPosition.findIndex((p) => p.cle === o.cle));
  const ordreColonnesMontants = ordreColonnes.length === 3 && ordreColonnes.every((r) => r >= 0)
    ? ordreColonnes : [0, 1, 2];
  /* Les propositions (rendez-vous, pièces) vivent sur la personne qui porte
     le rendez-vous ou le document, et le serveur les filtre par personne :
     sur un foyer unifié, un bandeau par membre, dans l'ordre du foyer. */
  /* Les membres de l'écran du foyer, dans l'ordre du foyer ; ceux du bilan
     (porteur en tête) quand `membres_foyer` n'est pas servi, comme le titre. */
  const membresDesOnglets = membresOrdonnes.length >= 2 ? membresOrdonnes : membresBilan;
  const ongletsDuFoyer = foyerUnifie && membresDesOnglets.length >= 2;
  /* Les propositions à arbitrer (« Valider ») sont internes : aucun bandeau
     en « Présentation client ». */
  const personnesDesBandeaux = presentation ? [] : ongletsDuFoyer
    ? membresDesOnglets.map((m) => m.personne_id)
    : [id ?? ""];
  /* Les sections liées à une personne (rendez-vous, journal, affaires,
     questionnaires, dossier réglementaire, lien de dépôt) :
     un bloc par membre sur l'écran du foyer (`ParMembre`), la personne de
     l'URL seule sinon, sans titre, comme avant. */
  const membresDesSections: MembreBilan[] = ongletsDuFoyer
    ? membresDesOnglets
    : [{ personne_id: id ?? "", prenom: null, nom: "", civilite: null, revenu_annuel: "" }];
  /* L'AUTRE MEMBRE de l'écran du foyer (celui qui ne porte pas le bilan) et
     sa ligne propre, celle que son onglet d'état civil lit et écrit : la
     seconde personne de la complétude, son bilan conservé. */
  const autreMembre = ongletsDuFoyer
    ? membresDesOnglets.find((m) => m.personne_id !== idFiche) ?? null
    : null;
  const propreAutre = useFichePropre(autreMembre?.personne_id ?? "", Boolean(autreMembre));
  /* En foyer, le handicap du conjoint vit
     sur SA fiche (son onglet d'état civil) ; il fait sa demi-part. Pas encore
     lu : `personne2` de cette fiche. */
  const handicapDuConjoint = autreMembre && propreAutre.data
    ? Boolean(etatCivilServi(propreAutre.data).handicap) : undefined;
  /* Assignée en effet, comme `dataRef` : le nettoyage de sortie d'une fiche lit
     encore la valeur de CETTE fiche, pas celle de la suivante. */
  useEffect(() => { handicapDuConjointRef.current = handicapDuConjoint; });
  /* Cocher la case sur l'onglet du conjoint n'écrit que SA fiche : les parts du
     bilan du foyer (`nbParts`, lues par l'imprimé) se réécrivent ici. Seul un
     changement chez le MÊME conjoint compte (pas l'arrivée sur une autre fiche). */
  const autreId = autreMembre?.personne_id ?? "";
  useEffect(() => {
    if (handicapDuConjoint === undefined) return;
    const vu = handicapVu.current;
    const parts = String(partsRetenues(dataRef.current, handicapDuConjoint));
    if (vu && vu.autre === autreId && vu.valeur !== handicapDuConjoint
      && dataRef.current.nbParts !== parts) set("nbParts", parts);
    handicapVu.current = { autre: autreId, valeur: handicapDuConjoint };
  }, [handicapDuConjoint, autreId]); // eslint-disable-line react-hooks/exhaustive-deps
  /* Les DEUX sources disent le même foyer, et on prend la première qui
     répond : `membres_bilan` arrive AVEC la fiche (deux membres = un foyer,
     `routers/fiche_patrimoniale._membres_du_bilan`), l'état du foyer arrive
     par un second appel. Lire le seul second faisait apparaître la lentille
     et les pastilles APRÈS coup sur toute fiche de foyer, et retomber
     l'écran entier sur une personne si cet appel échouait. Aucun
     élargissement du déclencheur : ni l'une ni l'autre n'est peuplée sans
     foyer. */
  const deuxPersonnes = membresFoyer.length > 0 || foyerNomme(ctxAttribution);
  // Les cartes d'état civil et les questionnaires sont des clés
  // PERSONNELLES : le premier bloc est toujours celui de la personne dont on
  // lit la fiche, quel que soit son rang dans le foyer.
  const p1Label = prenomAffiche(data.personne1.prenom) || "Personne 1";
  /* Le conjoint : le membre du FOYER quand il y en a un : après
     une bascule de fiche, le conjoint s'écrivait « Personne 2 » au lieu de
     son prénom, parce que le bloc `personne2` n'avait été saisi que sur
     l'autre fiche. Le foyer, lui, connaît le conjoint : c'est lui qui
     nomme. */
  // Contre `idFiche` : le premier bloc est celui de la fiche CHARGÉE.
  const conjointFoyer = membresBilan.find((m) => m.personne_id !== idFiche) ?? null;
  /* Un conjoint du foyer hors de l'écran
     unique (choix du bilan en attente) a sa fiche, qui fait foi (son état civil
     y renvoie) : sa retraite s'y lit et s'y écrit, comme celle de l'autre
     membre, et le bilan imprimé l'y lit (`_etat_civil_des_membres`). */
  const conjointAFiche = autreMembre ?? conjointFoyer;
  const propreConjoint = useFichePropre(conjointFoyer?.personne_id ?? "", Boolean(conjointFoyer) && !autreMembre);
  const retraiteDuConjointHorsEcran = propreConjoint.data ? etatCivilServi(propreConjoint.data) : defaultPersonne;
  /* La seconde personne a-t-elle un écran ? Elle est alors détentrice de
     revenus et a sa pension estimée, comme elle a ses plafonds PER (un
     conjoint saisi sur la fiche, onglet « Conjoint », doit être proposé
     dans « Revenus »). */
  const secondePersonneAffichee = Boolean(conjointFoyer) || deuxPersonnes
    || !blocPersonneVide(data.personne2) || conjointActuelAttendu;
  const p2Label = conjointFoyer
    ? prenomAffiche(conjointFoyer.prenom) || nomFamille(conjointFoyer.nom)
    : prenomAffiche(data.personne2.prenom) || "Personne 2";
  // Le statut ne vit que dans l'état du foyer : sans lui, on nomme
  // le conjoint sans le lier plutôt que de fabriquer une route au hasard.
  // `ordre` contient aussi la personne de l'URL, que le conjoint de la fiche
  // chargée peut être ; `membres` à défaut (back plus ancien).
  const statutConjoint = conjointFoyer
    ? (foyerQ.data?.ordre ?? membresFoyer).find((m) => m.id === conjointFoyer.personne_id)?.statut
    : undefined;
  const cheminConjoint = conjointFoyer && statutConjoint
    ? cheminFiche(statutConjoint, conjointFoyer.personne_id)
    : null;
  /* Le statut d'une personne de l'écran : celui de la route pour la
     personne de l'URL (l'en-tête d'aujourd'hui), celui du foyer pour l'autre. */
  const statutDeLURL = estUnLead ? "lead" : "prospect";
  const statutDuMembre = (personneId: string) => (personneId === id
    ? statutDeLURL
    : (foyerQ.data?.ordre ?? membresFoyer).find((m) => m.id === personneId)?.statut);
  const membreActif = membresDesOnglets.find((m) => m.personne_id === ongletMembre)?.personne_id
    ?? membresDesOnglets[0]?.personne_id ?? null;
  /** L'onglet d'état civil affiché : celui du membre choisi ; rien de choisi,
   *  la personne référente, la première du foyer (plus
   *  d'onglet « Foyer »). */
  const ongletAffiche = membreActif;
  /** Supprimer UN membre depuis son onglet. Celui de l'URL : retour à la
   *  liste, comme la suppression d'une fiche seule. L'autre : la fiche se
   *  relit, le foyer n'a plus que la personne de l'URL. */
  const supprimerMembre = async (personneId: string) => {
    try {
      await supprimerSociete(personneId);
      if (personneId === id) {
        navigate(provenance?.chemin ?? "/crm?tab=prospects");
        return;
      }
      degelerSurGesteFoyer();
      invaliderFoyer(queryClient);
    } catch (e) {
      refus(e, "La fiche n'a pas pu être supprimée.");
    }
  };

  /* PLUS DE FILTRE « METTRE EN AVANT » : chaque ligne
     dit déjà à qui elle est (pastilles Monsieur / Madame / Commun), on n'a
     pas à basculer d'une personne à l'autre. La vue est toujours celle du
     foyer : rien ne s'estompe.
     raccourci: `attenuer` / `attenuerCible` restent branchés et rendent une
     classe vide ; à retirer avec `classeAttenuation` si le filtre ne revient pas. */
  const vueEffective: VueAttribution = "foyer";
  /** La cible d'une valeur stockée, dans le contexte de CETTE fiche : le
   *  foyer quand il nomme ses membres, les deux blocs d'état civil sinon. */
  const cible = (attribution: Attribution) =>
    cibleAttribution(attribution, ctxAttribution);
  /** La seule chose que la vue produit : une classe. Rien n'est retiré du
   *  rendu, rien n'est retiré d'un total. */
  const attenuer = (attribution: Attribution) =>
    classeAttenuation(cible(attribution), vueEffective, "carte");
  // Une cible CONNUE par construction, sans attribution stockée ni
  // résolution : le revenu appartient à la personne dont c'est le revenu, et
  // la case d'un montant à trois cases appartient à la personne dont c'est
  // la case. La lentille n'a rien à deviner dans ces deux cas.
  const attenuerCible = (cibleConnue: CibleAttribution) =>
    classeAttenuation(cibleConnue, vueEffective);
  /* Trois cases dès qu'il y a un foyer, JAMAIS hors foyer : une personne
     seule ne voit ni « personne » ni « commun », on repart sur ce que
     chacun a. Avant : une case de membre encore
     remplie après un détachement gardait ses trois cases, pour qu'un
     montant compté dans les totaux reste visible et corrigeable. Il est
     désormais perdu de vue à l'écran plutôt que ressaisi à trois cases sur
     une fiche solo. La case unique additionne ce qui reste (`GrilleMontants`). */
  const troisCases = (_champ: ChampTroisCases) => deuxPersonnes;
  /* Le détenteur proposé à l'ajout.
     La fiche d'une personne ouverte (onglet Monsieur ou Madame) lui donne ce
     qui est ajouté ; la vue du foyer, le commun. Patrimoine et Revenus n'ont
     pas d'onglet de personne : l'onglet d'état civil CHOISI le fournit.
     - Écran du foyer : le membre de l'onglet AFFICHÉ (`ongletAffiche`) ;
       aucun choisi (`ongletMembre` nul), la personne référente, dont l'onglet
       s'affiche en premier. Il n'y a plus d'onglet « Foyer » :
       l'étiquette « État civil & Famille » remet ce choix à nul. Plus de mention
       « Ajouts au nom de ».
     - Fiche seule, ou d'un membre hors de l'écran du foyer : sa personne, ou
       la seconde quand son onglet (saisie sur cette fiche) est ouvert. */
  /** La personne derrière `personne1` / `personne2` d'une saisie liée à
   *  la fiche chargée (revenus, crédits), pour l'afficher dans l'ordre du foyer. */
  const personneDesPositions = parPosition(idFiche, conjointFoyer?.personne_id);
  /** La position (`personne1` / `personne2`) d'un membre de l'écran, `null` sinon. */
  const positionDuPersonneId = (personneId: string | null): "personne1" | "personne2" | null => (
    personneId === null ? null
      : personneId === idFiche ? "personne1"
        // Écran du foyer : l'autre membre (`membres_foyer`), même sans `membres_bilan`.
        : personneId === (autreMembre ?? conjointFoyer)?.personne_id ? "personne2" : null);
  const secondeOuverte = !ongletsDuFoyer && ongletPersonne === "p2" && secondePersonneAffichee;
  /** La position de la personne de l'onglet affiché ; `null` si ce
   *  membre n'est aucune des deux positions de la fiche. */
  /* L'onglet AFFICHÉ, comme le Patrimoine. */
  const positionOuverte: "personne1" | "personne2" | null = ongletsDuFoyer
    ? positionDuPersonneId(ongletAffiche)
    : secondeOuverte ? "personne2" : "personne1";
  const personnesDetentrices = options.filter((o) => o.cle !== "Commun").map((o) => o.cle);
  const ctxDetenteur: ContexteDetenteur<CibleAttribution> = {
    personnes: personnesDetentrices,
    commun: "Commun",
    /* La personne de l'onglet AFFICHÉ
       (`ongletAffiche`), pas seulement celui qu'on a cliqué ; sans onglet
       choisi, la personne référente (plus d'onglet « Foyer »). Un
       support individuel n'est jamais « Commun » (`detenteurParDefaut`). */
    personneOuverte: ongletsDuFoyer
      ? personneDeLOnglet(personnesDetentrices, ongletAffiche === null ? null
        : options.find((o) => o.cle === cleMembre(ongletAffiche))?.cle ?? positionDuPersonneId(ongletAffiche))
      // Options par position (foyer pas encore nommé) : `personne1` est la fiche.
      : deuxPersonnes ? options.find((o) => (secondeOuverte
        ? o.cle === cleMembre(conjointFoyer?.personne_id ?? "") || o.cle === "personne2"
        : o.cle === cleMembre(id ?? "") || o.cle === "personne1"))?.cle ?? null
      : positionOuverte,
    coupleEnCommunaute: enCommunaute(data.situationMatrimoniale, data.regimeMatrimonial),
  };
  /** Les pastilles d'une ligne, sans « Commun » quand sa nature l'exclut. */
  const optionsPour = (nature: NatureDetenue) => {
    const autorises = detenteursAutorises(ctxDetenteur, nature);
    return options.filter((o) => autorises.includes(o.cle));
  };
  /** Le détenteur d'une ligne dont la nature change (type choisi ou modifié). */
  const detenteurApres = (attribution: Attribution, avant: NatureDetenue, apres: NatureDetenue): Attribution => {
    const actuel = cible(attribution) ?? (attribution as CibleAttribution);
    const suivant = detenteurApresChangement(actuel, ctxDetenteur, avant, apres);
    // Inchangé : la valeur stockée reste à l'octet (une héritée n'est jamais réécrite).
    return suivant === actuel ? attribution : suivant;
  };
  /* Les enfants rattachés, proposés en détenteur
     d'un actif (« Enfant ▾ »). La clé est l'identifiant de l'enfant ; un enfant
     ancien sans identifiant en reçoit un au premier choix. */
  const enfantsProposes: EnfantChoix[] = data.enfants
    .map((enfant, rang) => ({ enfant, rang }))
    .filter(({ enfant }) => (enfant.lien ?? "enfant") === "enfant")
    .map(({ enfant, rang }) => ({
      rang, prenom: prenomAffiche(enfant.prenom) || `Enfant ${rang + 1}`, cle: enfant.id ? cleEnfant(enfant.id) : null,
    }));
  const choisirEnfant = (rang: number): AttributionEnfant => {
    const enfant = data.enfants[rang];
    if (enfant.id) return cleEnfant(enfant.id);
    const id = crypto.randomUUID();
    set("enfants", data.enfants.map((e, i) => (i === rang ? { ...e, id } : e)));
    return cleEnfant(id);
  };
  /** Le nom d'un détenteur résolu : prénom d'un membre, « Commun », prénom d'un enfant. */
  const libelleDeLaCible = (c: CibleAttribution | null): string => {
    if (c === null) return NON_ATTRIBUE;
    if (estAttributionEnfant(c)) return prenomAffiche(enfantDeLAttribution(c, data.enfants)?.prenom ?? "") || "Enfant";
    return options.find((o) => o.cle === c)?.libelle ?? (c === "Commun" ? "Commun" : NON_ATTRIBUE);
  };
  /** Le détenteur d'un actif, en étiquettes, dans sa fenêtre. Fiche
   *  seule : rien à choisir, sauf un enfant (et revenir à la personne). */
  const choixDetenteur = (attribution: Attribution, nature: NatureDetenue, poser: (v: Attribution) => void): ReactNode => {
    const c = cible(attribution);
    const enfants = enfantsProposes;
    if (!deuxPersonnes && enfants.length === 0) {
      return estMarie && c === "Commun"
        ? <EtiquetteDetenteur libelle="en commun" /> : null;
    }
    const proposees = deuxPersonnes ? optionsPour(nature) : options.filter((o) => o.cle === "personne1");
    /* Un ancien « Commun » sur un type devenu individuel
       (PEL, compte-titres) reste stocké et compté tel quel ; aucune
       étiquette ne s'allume, et la fenêtre dit pourquoi. */
    const communDAvant = deuxPersonnes && c === "Commun" && !proposees.some((o) => o.cle === "Commun");
    return (
      <>
        <EtiquettesDetenteur
          options={proposees} enfants={enfants} cible={c}
          surChoix={poser} surEnfant={(rang) => poser(choisirEnfant(rang))}
        />
        {communDAvant && !presentation && (
          <p className="text-xs text-muted-foreground" data-testid="commun-d-avant">
            Enregistré en commun : ce type est individuel, choisissez son détenteur.
          </p>
        )}
      </>
    );
  };
  /** Le détenteur d'un bien que dit sa liste de détenteurs : une personne du
   *  foyer seule, ou le commun quand deux personnes du foyer y sont. Une
   *  société ou une saisie libre ne se traduit pas : l'attribution reste. */
  /** `null` quand la liste ne se traduit pas en détenteur : une société, une
   *  saisie libre, un démembrement (usufruit et nue-propriété ne font pas un
   *  commun) ; les étiquettes restent alors affichées et corrigeables. */
  /* La règle vit dans `lib/patrimoine-par-detenteur`, que
     les barres par détenteur lisent aussi ; une ancienne position
     (`personne1`) s'y résout. */
  const resolutionDesDetenteurs = {
    personnes: personnesDetentrices, cibleDe: (ref: string | undefined) => cible((ref ?? "") as Attribution),
  };
  const detenteurDeLaListe = (bien: Pick<BienImmobilier, "modeDetention">, detenteurs: DetenteurBien[]): Attribution | null =>
    detenteurNommeParLaListe({ modeDetention: bien.modeDetention, detenteurs }, resolutionDesDetenteurs) as Attribution | null;
  const attributionDesDetenteurs = (bien: BienImmobilier, detenteurs: DetenteurBien[]): Attribution =>
    detenteurDeLaListe(bien, detenteurs) ?? bien.attribution;
  /** La ligne de résumé d'un bien à plusieurs détenteurs : leur répartition
   *  (« Marie 50 % · Jean 50 % »), ou le mode de détention tant qu'une part manque. */
  const repartitionDuBien = (bien: BienImmobilier): string => {
    const detenteurs = lignesRemplies(bien.detenteurs ?? []);
    // Le libellé courant d'abord : une personne renommée se relit sous son nouveau nom
    // (une ancienne position `personne1` aussi).
    const nomDe = (d: DetenteurBien) => {
      const personne = personneDuDetenteur(d.ref, resolutionDesDetenteurs) ?? d.ref;
      return options.find((o) => o.cle === personne)?.libelle || (d.nom ?? "").trim() || "Détenteur";
    };
    if (detenteurs.every((d) => (d.part ?? "").trim() !== "")) {
      return detenteurs.map((d) => `${nomDe(d)} ${d.part.trim().replace(/\s*%$/, "")} %`).join(" · ");
    }
    return MODES_DETENTION.find((m) => m.cle === bien.modeDetention)?.libelle ?? "Indivision";
  };
  /** L'étiquette du détenteur retenu, seule, sur la ligne de résumé. */
  const etiquetteDe = (attribution: Attribution): ReactNode => {
    const c = cible(attribution);
    if (c !== null && estAttributionEnfant(c)) return <EtiquetteDetenteur enfant libelle={libelleDeLaCible(c)} />;
    if (!deuxPersonnes) return estMarie && c === "Commun" ? <EtiquetteDetenteur libelle="en commun" /> : null;
    return <EtiquetteDetenteur libelle={libelleDeLaCible(c)} />;
  };
  /** La liste de départ de « Ajouter un détenteur », tirée de l'étiquette
   *  (`detenteursDepuisLEtiquette`) ; la fenêtre et sa fermeture lisent la même. */
  const departDuBien = (bien: BienImmobilier) => detenteursDepuisLEtiquette({
    cible: cible(bien.attribution),
    personnes: options.filter((o) => o.cle !== "Commun").map((o) => ({ cle: String(o.cle), libelle: o.libelle })),
    libelleEnfant: (c) => libelleDeLaCible(c as CibleAttribution),
  });
  /* Le détenteur dit sur la ligne d'un bien. La
     règle des barres (`contributionsDuPatrimoineNet`), des loyers et de
     l'imprimé : des parts exploitables, puis la SCI choisie, puis la liste,
     puis l'attribution du bien ; une SCI pas encore choisie ne dit rien de plus
     que la ligne. En communauté, « Commun » même avec des parts. */
  const etiquetteDuBien = (bien: BienImmobilier): ReactNode => {
    const sci = sciDuBien(bien, data.societes);
    const avecParts = partsDesDetenteurs(bien, resolutionDesDetenteurs, parseNum) !== null;
    if (sci && !avecParts) return etiquetteDe(sci.attribution);
    return detenteurDeLaListe(bien, bien.detenteurs ?? []) !== null && bien.modeDetention !== "communaute"
      ? <EtiquetteDetenteur libelle={repartitionDuBien(bien)} />
      : etiquetteDe(attributionDesDetenteurs(bien, bien.detenteurs ?? []));
  };

  /* `avant` : un bien existant et les crédits, tels qu'à l'ouverture de sa fenêtre
     : « Annuler » les lui rend. */
  /* `pretsNeufs` : les prêts ajoutés dans la fenêtre d'un bien existant, qui
     n'existent qu'à sa fermeture par « Enregistrer ». */
  const [bienOuvert, setBienOuvert] = useState<{
    rang: number; neuf: boolean; avant?: { bien: BienImmobilier; credits: Credit[]; prets: Credit[] };
    pretsNeufs?: string[]; creditRestantRepris?: string;
  } | null>(null);
  /* La ligne de placement dont la fenêtre est ouverte (placements en lignes de résumé). */
  const [placementOuvert, setPlacementOuvert] = useState<{ rang: number; neuf: boolean; avant?: PlacementFinancier } | null>(null);
  /** Le titre attribué (AGA, BSPCE) dont la fenêtre est ouverte, par identifiant. */
  const [titreOuvert, setTitreOuvert] = useState<{ id: string; neuf: boolean; avant?: TitreAttribue } | null>(null);
  /* Un ajout n'existe qu'après
     « Enregistrer » ; derrière sa fenêtre, il n'est donc ni
     dans sa liste (une ligne « Type à choisir ») ni dans les totaux, le bandeau
     et les barres (qui suivaient la valeur tapée). Les mêmes ajouts que ceux que
     l'enregistrement automatique écarte (`sansBrouillons`, `brouillonsRef`).
     La saisie reste dans `data` : la fenêtre la lit et l'écrit, rien ne se perd. */
  const brouillonsDuRendu: Brouillons = {
    ...(bienOuvert?.neuf ? { bien: bienOuvert.rang } : {}),
    ...(bienOuvert && !bienOuvert.neuf && bienOuvert.pretsNeufs?.length ? {
      prets: { ids: bienOuvert.pretsNeufs, rang: bienOuvert.rang, creditRestant: bienOuvert.creditRestantRepris },
    } : {}),
    ...(placementOuvert?.neuf ? { placement: placementOuvert.rang } : {}),
    ...(titreOuvert?.neuf ? { titre: titreOuvert.id } : {}),
  };
  /* Les prêts ajoutés à un bien EXISTANT restent comptés : sa ligne, déjà là, les
     dit (« Crédit · reste X ») ; seul ce qui part au serveur les écarte. */
  const enregistre = sansBrouillons(data, { ...brouillonsDuRendu, prets: undefined });
  // Patrimoine totals. Ils restent ceux du FOYER quelle que soit la vue :
  // rien n'est masqué à l'écran, un total amputé au-dessus de lignes toutes
  // présentes serait faux.
  // Une valeur négative, « - » sur sa ligne, ne se retranche pas.
  const totalImmo = enregistre.biensImmobiliers.reduce((s, b) => s + valeurDActif(b.valeur, parseNum), 0);
  // Trois cases veulent dire une SOMME partout où il y avait un scalaire :
  // `sommeDesCases` est le seul chemin, une lecture directe de
  // `data.liquidites` ne dirait plus que la part commune.
  // Une seule définition (`patrimoineFinancier`), pour le net et les
  // supports R1, placements alternatifs compris. Les
  // Objectifs montent leur anneau sur `repartitionFinanciere`, de même total.
  const totalFinancier = patrimoineFinancier(enregistre.placementsFinanciers, sommeDesCases(data, "liquidites"), parseNum);
  // Le patrimoine professionnel est la somme des VALORISATIONS de la liste.
  // Sur une fiche ancienne, la conversion à la lecture a déjà versé
  // les trois cases dans la ligne : le total est le même, au centime.
  const totalSocietesDetenues = data.societes.reduce((s, x) => s + quotePartSociete(x), 0);
  /* Les AGA et BSPCE comptent dans les titres de
     sociétés pour leur valeur estimée, comme au serveur
     (`donnees_bilan._patrimoine`). */
  const totalTitresAttribues = enregistre.titresAttribues.reduce((s, t) => s + valeurDActif(t.valeur, parseNum), 0);
  const totalSocietes = totalSocietesDetenues + totalTitresAttribues;
  // `totalRevenus` vivait ici, jamais lu par aucun rendu, et son terme central
  // était `parseNum(data.impotRevenu ? "" : "")` : les deux branches rendent la
  // chaîne vide, donc 0 quoi qu'il arrive. Supprimé. Le jour où
  // un écran a besoin d'un total de revenus, il inclura les loyers annualisés
  // (`loyerMensuel * 12`) que ce calcul portait, et l'impôt reste une charge :
  // il est déjà compté dans `syntheseChargesFoyer` juste en dessous.
  /* LES REVENUS PAR CATÉGORIE . Le total du foyer vient de là : les
     lignes saisies et les loyers remontés des biens. Plus de
     repli sur le `revenuAnnuel` de l'état civil, ni
     pendant le chargement du référentiel. */
  const referentielBilan = useReferentielBilan();
  const lignesRevenus = useMemo(() => data.revenus ?? [], [data.revenus]);
  /* LE REVENU DU CONJOINT, LU SUR SA LIGNE : le
     membre du foyer quand il y en a un. Il ne compte plus dans le total ; il
     dit seulement qu'un conjoint existe, à qui attribuer un revenu. */
  const revenuConjoint = foyerNomme(ctxAttribution) && conjointFoyer
    ? conjointFoyer.revenu_annuel
    : data.personne2.revenuAnnuel;
  /* L'ATTRIBUTION D'UNE LIGNE DÉSIGNE UN MEMBRE, PAS UNE POSITION : sans
     cela, tous les titulaires des rémunérations retombaient sur le foyer.

     Une pastille stocke `personne:<uuid>`, qui survit à une bascule
     de fiche : « personne1 » n'est pas la même personne selon la fiche
     ouverte. Les revenus dérivés, eux, raisonnent en POSITIONS. Sans cette
     traduction, toute ligne attribuée à un membre retombait sur « foyer »,
     et le conseiller lisait un titulaire faux. */
  const positionDuMembre = useCallback((attribution: string | undefined): "personne1" | "personne2" | "foyer" => {
    if (attribution === "personne1" || attribution === "personne2") return attribution;
    if (idFiche && attribution === `personne:${idFiche}`) return "personne1";
    if (conjointFoyer && attribution === `personne:${conjointFoyer.personne_id}`) return "personne2";
    return "foyer";
  }, [idFiche, conjointFoyer]);
  /* Chaque PER qui verse tient sa ligne
     « Versements PER » dans les déductions ; règle de recalcul (la saisie du
     CGP prime) dans `lib/versements-per`. Posée à l'ouverture par
     `assemblerFiche` (rien ne passe pour modifié), tenue ici après chaque
     saisie d'un placement, qui arme déjà l'enregistrement. Calculée sur
     l'état précédent : une bascule de fiche ne mêle pas deux fiches. */
  /* La règle des 70 ans lit la date de naissance du
     titulaire, l'attribution traduite en position du foyer. */
  useEffect(() => {
    setData((prev) => synchroniserFiche(prev, undefined, (attribution) => {
      const position = positionDuMembre(attribution);
      return position === "personne1" ? prev.personne1.dateNaissance
        : position === "personne2" ? prev.personne2.dateNaissance : undefined;
    }));
  }, [data.placementsFinanciers, data.personne1.dateNaissance, data.personne2.dateNaissance, positionDuMembre]);
  /** La cible du titulaire lu dans la clé d'une ligne ; `foyer` = attribution vide, lue « Commun ». */
  const cibleDeLaLignePer = (attribution: string) =>
    cible((attribution === "foyer" ? "Commun" : attribution) as Attribution);
  /** Les lignes « Versements PER » dans l'ordre du foyer (référent en
   *  premier, le commun ensuite), sur leurs places ; à l'affichage seulement. */
  const ordreDesVersementsPer = <T extends { ligne: LigneDispositif }>(affichees: T[]) => dansLOrdreDuFoyerSurPlace(
    affichees,
    ({ ligne }) => attributionDeLaLigne(ligne) !== null,
    ({ ligne }) => {
      const cibleDuPer = cibleDeLaLignePer(attributionDeLaLigne(ligne) ?? "");
      if (cibleDuPer === null) return null;
      return cibleDuPer.startsWith("personne:") ? cibleDuPer.slice("personne:".length) : personneDesPositions(cibleDuPer);
    },
    membresOrdonnes,
  );
  /** Les biens, sources des loyers remontés, dont l'attribution est traduite
   *  en position : le calcul partagé (`lib/bilan-revenus`) ne connaît pas le
   *  foyer. Les sociétés ne remontent plus de revenu. */
  const biensPourRevenus = useMemo(
    () => data.biensImmobiliers.map((b) => ({
      ...b,
      /* Un bien « Via une SCI » choisie verse ses loyers
         au détenteur de la SCI (jumelle : `bilan_revenus.lignes_derivees`). */
      attribution: positionDuMembre(attributionEffectiveDuBien(b, data.societes) ?? b.attribution),
      /* La détention du bien, en positions du foyer, pour répartir ses loyers. */
      /* En communauté, le loyer est commun, parts saisies ou
         non (jumelle : `bilan_revenus.repartition_des_detenteurs`). */
      repartition: (b.modeDetention === "communaute" ? [] : b.detenteurs ?? [])
        .filter((d) => d.ref && !d.droit)
        .map((d) => ({ titulaire: positionDuMembre(d.ref as Attribution) as string, part: parseNum(d.part) })),
    })),
    [data.biensImmobiliers, data.societes, positionDuMembre],
  );

  const syntheseRevenus = useMemo(() => {
    const parametres = referentielBilan.data?.parametres as ParametresBilan | undefined;
    if (!parametres) return null;
    // Les saisies et les loyers des biens, rien d'autre.
    // Deux plafonds pour les salaires du « foyer » d'un couple seulement.
    return syntheseDesRevenus(lignesRevenusDuBilan(lignesRevenus, biensPourRevenus), parametres,
      foyerADeuxParts(data.situationMatrimoniale));
  }, [referentielBilan.data, lignesRevenus, biensPourRevenus, data.situationMatrimoniale]);
  /* Les crédits des fiches d'AVANT le bloc, lus dans la forme du jour tant
     qu'aucun crédit neuf n'est saisi : rien n'est reconstitué, rien n'est
     perdu, et le bloc dit ce qui manque. */
  const creditsDuBilan = useMemo(
    () => (data.credits?.length ? data.credits : projeterCreditsHistoriques(data.creditsEnCours)),
    [data.credits, data.creditsEnCours],
  );
  /* Les six charges du foyer : une seule liste, lue par le total comme par
     le rendu, pour qu'un champ ajouté ne puisse pas être filtré à l'écran et
     compté dans le total. `attribution` ne sert plus qu'à `impotRevenu`, la
     seule à garder une case ; sa pastille est retirée. */
  /* UN MONTANT ANCIEN RESTE CORRIGEABLE : son champ a quitté la saisie courante
     mais s'affiche dès qu'il porte une valeur, et ne disparaît plus ensuite (le
     vider pour le retaper ne doit pas démonter la case). */
  const champsDAvant = useRef(new Set<ChampTroisCases>());
  const champDAvantVisible = (champ: ChampTroisCases) => {
    if (sommeDesCases(data, champ) > 0) champsDAvant.current.add(champ);
    return champsDAvant.current.has(champ);
  };
  /* LES CHARGES UTILES À LA PRÉCONISATION: le train de
     vie n'est pas détaillé. L'impôt se saisit dans « Fiscalité », les charges
     déductibles des biens au réel à l'actif. Les taxes
     foncières du foyer, une ligne fixe saisie une fois ; vide, elle reprend à
     l'ouverture les anciennes, saisies sur les biens (`moderniserFiche`). */
  /* Un libellé seul garde aussi l'ancienne ligne « Autre » à l'écran,
     pour la séance (elle ne se démonte pas sous le curseur). */
  if (data.autresChargesLibelle?.trim()) champsDAvant.current.add("autresCharges");
  const CHARGES: { champ: ChampTroisCases; label: string }[] = [
    { champ: "loyerCharges", label: "Loyer" },
    { champ: "taxeFonciere", label: "Taxes foncières" },
    { champ: "salariesDomicile", label: "Employé à domicile" },
    { champ: "prevoyanceCharges", label: "Prévoyance" },
    { champ: "pensionsAlimentaires", label: "Pension alimentaire" },
    /* Plus de ligne fixe « Autre / Précisez »,
       le bouton « + Autre charge » ajoute les lignes libres. Une fiche ancienne
       qui porte un montant ou un libellé dans l'ancienne ligne la retrouve,
       comptée et corrigeable, comme les dons ci-dessous. */
    ...(champDAvantVisible("autresCharges")
      ? [{ champ: "autresCharges" as const, label: "Autre (ancienne saisie)" }] : []),
    /* Les dons ne se saisissent plus ici (ils relèvent de « Fiscalité »).
       Une fiche ancienne qui en porte les retrouve, corrigeables, mais
       hors du total des charges (Fiscalité les reprend en réduction). */
    ...(champDAvantVisible("donsAssociations")
      ? [{ champ: "donsAssociations" as const, label: "Dons aux associations (ancienne saisie, hors total)" }] : []),
  ];
  /* LE CRÉDIT N'EST PAS UNE CHARGE COURANTE : 2 000 EUR de charges et 1 500 EUR de mensualité ne font pas
     3 500 EUR de charges. Le total de la carte compte les charges
     courantes ; la charge d'emprunt se lit à part, depuis le bloc Crédits
     quand il est rempli (mensualités, assurance comprise), depuis l'ancien
     champ sinon, jamais des deux (`lib/bilan-precaution`, même règle
     qu'au serveur). Le taux d'endettement, lui, vit dans le bloc Crédits
     et rapporte la mensualité aux revenus.

     LE LOYER DE LA RÉSIDENCE PRINCIPALE remonte ici depuis le
     patrimoine immobilier, ramené à l'année et compté dans les charges
     courantes : il se saisit là-bas, il ne se ressaisit pas ici. */
  const ficheBrute = data as unknown as Record<string, unknown>;
  const parametresBilan = referentielBilan.data?.parametres as ParametresBilan | undefined;
  /* LE PASSIF DU BLOC CRÉDITS, PAS LES ANCIENNES CASES.
     La tuile « Patrimoine net » sommait `creditsEnCours` et les cases
     `creditRestant` des biens en ignorant la liste `credits` : sur une fiche
     remplie avec le bloc, elle ne déduisait rien et annonçait 411 000 € là
     où le bilan signé dit 224 989 €. Même
     règle qu'au serveur, dans la même fonction (`passifDuBilan`), pour que
     l'écart ne puisse pas revenir. */
  /* Sans le bien neuf ni son prêt, tant que sa fenêtre est ouverte. */
  const creditsEnregistres = enregistre === data ? creditsDuBilan
    : enregistre.credits?.length ? enregistre.credits : projeterCreditsHistoriques(data.creditsEnCours);
  const passifFoyer = passifDuBilan(
    creditsEnregistres, enregistre.biensImmobiliers, parametresBilan,
  );
  const patrimoineNet = totalImmo + totalFinancier + totalSocietes - passifFoyer;
  /* Le même patrimoine net, par détenteur
     (`lib/patrimoine-par-detenteur`) ; la somme des lignes est ce total. Les
     positions d'un crédit sont celles de la fiche ouverte (`idFiche`), celles
     des anciennes cases, celles du porteur (`optionsParPosition`). */
  const resolutionDetenteurs: ResolutionDetenteurs = {
    personnes: personnesDetentrices,
    cibleDe: (attribution) => cible((attribution ?? "") as Attribution),
    cleDePosition: (position) => {
      if (!foyerNomme(ctxAttribution)) return position;
      const personne = personneDesPositions(position);
      return personne ? cleMembre(personne) : null;
    },
    /* Seule et non mariée : rien n'est « en commun » à l'écran (`choixDetenteur`). */
    commun: !deuxPersonnes && !estMarie ? optionsParPosition[0]?.cle : undefined,
  };
  /* Seule : les cases de membre sont à elle ; la case commune va au commun
     (« en commun » d'une personne mariée, à elle sinon, `resolutionDetenteurs`). */
  const liquiditesParDetenteur = casesDuMontant("liquidites").map((cle, rang) => ({
    cle: deuxPersonnes || rang === 2 ? optionsParPosition[rang]?.cle ?? null : optionsParPosition[0]?.cle ?? null,
    montant: parseNum(data[cle]),
  }));
  /** Les lignes d'une répartition par détenteur : les personnes, le commun, les
   *  enfants s'il y a un actif à leur nom. */
  /* Les lignes somment le total AFFICHÉ, à l'euro. */
  const repartitionParDetenteur = (contributions: { cle: string; montant: number }[], totalAffiche: number) => repartitionParPersonne(
    detenteursDuFoyer({
      personnes: options.filter((o) => o.cle !== "Commun"),
      commun: { cle: "Commun", libelle: "Commun" },
      couple: deuxPersonnes,
      enfants: contributions.some((c) => c.cle === CLE_ENFANTS) ? { cle: CLE_ENFANTS, libelle: LIBELLE_ENFANTS } : null,
    }), contributions, NON_ATTRIBUE, totalAffiche);
  const patrimoineParDetenteur = repartitionParDetenteur(contributionsDuPatrimoineNet({
    biens: enregistre.biensImmobiliers,
    placements: enregistre.placementsFinanciers,
    liquidites: liquiditesParDetenteur,
    societes: data.societes.map((societe) => ({ montant: quotePartSociete(societe), attribution: societe.attribution, id: societe.id })),
    titres: enregistre.titresAttribues,
    credits: creditsEnregistres,
    parametres: parametresBilan,
  }, resolutionDetenteurs, parseNum), patrimoineNet);
  /* Le patrimoine financier par détenteur (placements, quatre blocs, et
     anciennes cases) : la somme est `totalFinancier`. */
  const financierParDetenteur = repartitionParDetenteur(contributionsDuPatrimoineNet({
    biens: [], placements: enregistre.placementsFinanciers, liquidites: liquiditesParDetenteur,
    societes: [], titres: [], credits: [],
  }, resolutionDetenteurs, parseNum), totalFinancier);
  /* Récurrentes (taxes foncières
     comprises), emprunts (mensualités x 12 assurance comprise), fiscalité (impôt,
     IFI et CEHR cochés). Une seule fonction, celle que le bilan imprimé suit
     (`bilan_precaution.charges_du_foyer`) ; sa ligne récurrente EST le total de
     la carte « Charges récurrentes » (ses lignes, taxes foncières comprises,
     sans les anciens dons dits « hors total ») : sinon la carte
     disait 1 000 €/an quand la synthèse disait 0. */
  const syntheseChargesFoyer = chargesDuFoyer(ficheBrute, parametresBilan);
  const totalCarteRecurrentes = syntheseChargesFoyer.recurrentes;
  /* Toutes les lignes « Autre », en présentation comme ailleurs. */
  const lignesAutresCharges = data.autresChargesLignes ?? [];
  /* Sans crédit au bloc, l'ancien champ fait encore foi pour le bilan imprimé et
     la précaution : il reste lisible, hors total (règle E4). */
  const chargesEmpruntDAvant = creditsDuBilan.length === 0 && champDAvantVisible("chargesEmprunt");
  /* L'ÉDITEUR DE REVENUS, MONTÉ UNE FOIS. L'onglet « Revenus &
     Charges » et l'atelier du bilan affichent le même : deux montages du
     même composant finiraient par diverger sur une prop, et c'est la donnée
     du client qui en paierait le prix. */
  /* Le lien d'un loyer remonté amène à son bien, ouvert, dans
     « Patrimoine personnel » ; il se rejoint une fois l'étiquette affichée. */
  const [bienVise, setBienVise] = useState<number | null>(null);
  useEffect(() => {
    if (bienVise === null) return;
    const minuterie = window.setTimeout(() => {
      amener(document.getElementById(`bien-${bienVise}`));
      // Le détail du bien s'ouvre dans sa fenêtre.
      ouvrirBien(bienVise);
      setBienVise(null);
    }, 60);
    return () => window.clearTimeout(minuterie);
  }, [bienVise, activeSection]);
  const allerALaSourceDuRevenu = (source: string) => {
    const rang = Number(/^bien:(\d+):/.exec(source)?.[1]);
    if (!Number.isInteger(rang)) return;
    allerASection("bilan-patrimoine");
    setBienVise(rang);
  };
  /* La retraite, un bloc à elle sous les revenus. */
  const editeurRevenus = () => (
    <>
    <BlocRevenus
      surAllerALaSource={allerALaSourceDuRevenu}
      /* La fenêtre d'un revenu se pose hors du `fieldset` de la fiche ;
         sans droit d'écriture, elle s'ouvre pour lire. */
      lectureSeule={!ecritureDossier}
      lignes={lignesRevenus}
      biens={biensPourRevenus}
      personnes={dansLOrdreDuFoyer([
        { cle: "personne1" as const, libelle: p1Label },
        ...(secondePersonneAffichee || revenuConjoint !== ""
          ? [{ cle: "personne2" as const, libelle: p2Label }]
          : []),
      ], (p) => personneDesPositions(p.cle), membresOrdonnes)}
      personneOuverte={positionOuverte}
      referentiel={referentielBilan.data}
      referentielEnErreur={referentielBilan.isError}
      couple={foyerADeuxParts(data.situationMatrimoniale)}
      /* La règle du commun de la répartition par détenteur (`resolutionDetenteurs.commun`). */
      communDuFoyer={deuxPersonnes || estMarie}
      onChange={(lignes) => set("revenus", lignes)}
    />
    <BlocRetraite synthese={revenusRetraite()}>{lignesRetraite()}</BlocRetraite>
    </>
  );
  /* L'âge de départ et la pension de
     chaque personne, rangés sur la personne ; le constat du R1, le bilan
     retraite et le bilan imprimé les lisent là. Une personne = une ligne : en
     foyer, l'autre membre écrit sur SA ligne (`RetraiteMembre`), dans l'ordre
     du foyer ; hors foyer, le conjoint saisi sur cette fiche (volet
     « Conjoint ») écrit `personne2`. */
  const lignesRetraite = () => {
    const porteur = (
      <LigneRetraite
        key="personne1" libelle={p1Label}
        ageDepart={data.personne1.ageDepartRetraite ?? ""} pension={data.personne1.pensionRetraiteEstimee ?? ""}
        surModifier={(patch) => set("personne1", { ...data.personne1, ...patch })}
      />
    );
    if (conjointAFiche) {
      const autre = (
        <RetraiteMembre
          key={conjointAFiche.personne_id} personneId={conjointAFiche.personne_id}
          libelle={prenomAffiche(conjointAFiche.prenom) || nomFamille(conjointAFiche.nom)}
        />
      );
      return membresDesOnglets[0]?.personne_id === conjointAFiche.personne_id ? [autre, porteur] : [porteur, autre];
    }
    if (!secondePersonneAffichee) return [porteur];
    return [
      porteur,
      <LigneRetraite
        key="personne2" libelle={p2Label}
        ageDepart={data.personne2.ageDepartRetraite ?? ""} pension={data.personne2.pensionRetraiteEstimee ?? ""}
        surModifier={(patch) => set("personne2", { ...data.personne2, ...patch })}
      />,
    ];
  };
  /* Sous les pensions, les revenus du foyer à la
     retraite, dès qu'une pension est saisie. Les pensions des lignes affichées
     ci-dessus : en foyer, celle de l'autre membre est lue sur SA ligne. */
  const revenusRetraite = () => {
    const pensions = [
      data.personne1.pensionRetraiteEstimee ?? "",
      ...(autreMembre ? [secondePersonne?.pensionRetraiteEstimee ?? ""]
        : conjointFoyer ? [retraiteDuConjointHorsEcran.pensionRetraiteEstimee ?? ""]
          : secondePersonneAffichee ? [data.personne2.pensionRetraiteEstimee ?? ""] : []),
    ];
    // Les prénoms des lignes ci-dessus, pour dire quelle pension manque.
    const noms = [p1Label, conjointAFiche ? prenomAffiche(conjointAFiche.prenom) || nomFamille(conjointAFiche.nom) : p2Label];
    const retraite = revenusDuFoyerALaRetraite({ details: syntheseRevenus?.details ?? [], pensions, noms });
    return retraite && <RevenusALaRetraite key="revenus-a-la-retraite" {...retraite} />;
  };
  // CRUD helpers
  /* LE NOMBRE DE PERSONNES À CHARGE SE CALCULE DEPUIS LA LISTE.
     Écrit à chaque geste, jamais à la lecture : le bilan imprimé
     et les estimations lisent `personnesACharge`, et une fiche ancienne garde
     le nombre saisi tant que personne ne touche à sa liste. */
  const poserEnfants = (enfants: Enfant[]) => {
    set("enfants", enfants);
    set("personnesACharge", String(nombrePersonnesACharge(enfants)));
  };
  const addEnfant = () => poserEnfants([...data.enfants, { id: crypto.randomUUID(), prenom: "", anneeNaissance: "", aCharge: true, lien: "enfant" }]);
  const removeEnfant = (i: number) => {
    // Les rangs se décalent : une remarque de date ne passe pas à la personne suivante.
    setDatesEnfantsQuittees(new Set());
    poserEnfants(data.enfants.filter((_, idx) => idx !== i));
  };
  const updateEnfant = (i: number, field: keyof Enfant, value: string | boolean) =>
    poserEnfants(data.enfants.map((e, idx) => idx === i ? { ...e, [field]: value } : e));

  /* UN BIEN NEUF S'OUVRE, COMME UN PLACEMENT : replié, « Bien 2 » n'offrait aucun champ, et il fallait
     deviner de cliquer dessus. Il s'ouvre dans sa fenêtre. L'état ouvert suit
     l'index : il se recale à la suppression, sinon c'est le bien voisin qui
     s'ouvrirait. */
  const addBien = () => {
    set("biensImmobiliers", [...data.biensImmobiliers, { type: "", description: "", valeur: "", creditRestant: "", loyerMensuel: "", attribution: detenteurParDefaut(ctxDetenteur, { famille: "bien", type: "" }) }]);
    setBienOuvert({ rang: data.biensImmobiliers.length, neuf: true });
  };
  /* LA CORBEILLE SE RATTRAPE : un bien, un
     placement ou une société retirés partaient d'un coup, et l'enregistrement
     automatique les effaçait deux secondes plus tard sans retour possible.
     L'offre d'annuler s'écrit huit secondes dans la carte ; la ligne revient
     à son rang dans la liste COURANTE (`dataRef`), une saisie faite entre
     les deux n'est pas écrasée. */
  const annulation = useAnnulation();
  const { proposer: proposerAnnulation } = annulation;
  /* Crédits et reprises de loyer désignent un bien par son RANG (`bien:<i>`) :
     sans ce recalage, retirer la RP rattache son crédit au locatif suivant. */
  const decalerRangDeBien = (valeur: string | null | undefined, depuis: number, pas: 1 | -1) => {
    const trouve = /^bien:(\d+)(.*)$/.exec(valeur ?? "");
    if (!trouve) return valeur;
    const rang = Number(trouve[1]);
    if (rang === depuis && pas === -1) return null;
    return `bien:${rang >= depuis ? rang + pas : rang}${trouve[2]}`;
  };
  const recalerSurLesBiens = (
    depuis: number, pas: 1 | -1, retour?: Partial<Record<(typeof CLES_DISPOSITIFS)[number], LigneDispositif[]>>,
  ) => {
    const courant = dataRef.current;
    set("credits", (courant.credits ?? []).map((c) => ({ ...c, bien_id: decalerRangDeBien(c.bien_id, depuis, pas) ?? null })));
    set("revenus", (courant.revenus ?? []).map((r) => (
      r.remplace?.startsWith("bien:") ? { ...r, remplace: decalerRangDeBien(r.remplace, depuis, pas) ?? undefined } : r
    )));
    // Les lignes fiscales confirmées depuis un bien suivent son rang ; celles
    // du bien retiré partent avec lui (restées, elles compteraient sans
    // bien), et reviennent à l'annulation (`retour`). Tout dans le
    // même `set` par liste : deux `set` successifs liraient le même état.
    for (const cle of CLES_DISPOSITIFS) {
      const decalees = (courant[cle] ?? [])
        .filter((l) => !(pas === -1 && l.remplace?.startsWith(`bien:${depuis}:`)))
        .map((l) => (
          l.remplace?.startsWith("bien:") ? { ...l, remplace: decalerRangDeBien(l.remplace, depuis, pas) ?? undefined } : l
        ));
      set(cle, [...decalees, ...(retour?.[cle] ?? [])]);
    }
  };
  const removeBien = (i: number) => {
    const partant = data.biensImmobiliers[i];
    const creditsDuBienRetire = (data.credits ?? []).filter((c) => c.bien_id === `bien:${i}`).map((c) => c.id);
    const lignesFiscalesDuBien = Object.fromEntries(CLES_DISPOSITIFS.map((cle) => [
      cle, (data[cle] ?? []).filter((l) => l.remplace?.startsWith(`bien:${i}:`)),
    ]));
    set("biensImmobiliers", data.biensImmobiliers.filter((_, idx) => idx !== i));
    recalerSurLesBiens(i, -1);
    setBienOuvert((ouvert) => (!ouvert || ouvert.rang === i ? null
      : ouvert.rang > i ? { ...ouvert, rang: ouvert.rang - 1 } : ouvert));
    proposerAnnulation("biens", "Bien supprimé.", () => {
      const liste = dataRef.current.biensImmobiliers;
      set("biensImmobiliers", [...liste.slice(0, i), partant, ...liste.slice(i)]);
      recalerSurLesBiens(i, 1, lignesFiscalesDuBien);
      set("credits", dataRef.current.credits.map((c) => (
        creditsDuBienRetire.includes(c.id) ? { ...c, bien_id: `bien:${i}` } : c
      )));
      // Le rang ouvert reglisse d'un cran.
      setBienOuvert((ouvert) => (ouvert && ouvert.rang >= i ? { ...ouvert, rang: ouvert.rang + 1 } : ouvert));
    });
  };
  /* Depuis l'état COURANT : changer le mode de
     location écrit le mode puis vide le dispositif, dans le même geste. */
  const updateBien = (i: number, field: keyof BienImmobilier, value: string) => {
    setData((prev) => ({
      ...prev,
      biensImmobiliers: prev.biensImmobiliers.map((b, idx) => {
        if (idx !== i) return b;
        // Le type choisi peut changer le détenteur proposé.
        if (field === "type") {
          const attribution = detenteurApres(b.attribution, { famille: "bien", type: b.type }, { famille: "bien", type: value });
          return { ...b, type: value, attribution };
        }
        // Corriger les loyers à l'année retire la saisie au mois : une valeur
        // vidée ne doit pas revenir de l'ancienne clé, ni compter deux fois.
        return field === "loyerAnnuel" ? { ...b, loyerAnnuel: value, loyerMensuel: "" } : { ...b, [field]: value };
      }),
    }));
    setEtatSauvegarde("modifie");
    programmerSauvegarde();
  };

  /* LES BIENS EN LIGNES DE RÉSUMÉ (même geste
     que les placements) : une résidence principale et deux locatifs, et
     l'onglet se lit en descendant. Le détail
     s'ouvre dans la fenêtre du bien. */
  /** Les prêts du bien qui portent une saisie (un prêt resté vide ne compte pas),
   *  lus sur `creditsDuBilan` : les crédits projetés d'une fiche ancienne comptent. */
  const pretsSaisisDuBien = (rang: number, credits: Credit[]) => credits.filter((c) => c.bien_id === `bien:${rang}`
    && !(c.origine === ORIGINE_BIEN && pretVierge(c)));
  const ouvrirBien = (rang: number) => setBienOuvert({
    rang, neuf: false, avant: {
      bien: dataRef.current.biensImmobiliers[rang], credits: dataRef.current.credits ?? [],
      prets: pretsSaisisDuBien(rang, creditsDuBilan),
    },
  });
  /** La fenêtre du bien se ferme ; un bien neuf part sur « Annuler » ou s'il est resté vide,
   *  un bien existant revient sur « Annuler » tel qu'à l'ouverture, ses prêts compris. */
  const fermerBien = (raison: "enregistrer" | "annuler") => {
    const ouvert = bienOuvert;
    setBienOuvert(null);
    if (!ouvert) return;
    // L'ajout enregistré entre dans ce qui part (`sansBrouillons`), même sans autre modification.
    if (ouvert.neuf || ouvert.pretsNeufs?.length) { setEtatSauvegarde("modifie"); programmerSauvegarde(); }
    if (!ouvert.neuf && raison === "annuler" && ouvert.avant) {
      // Rien de touché : rien ne s'écrit.
      const { bien: bienDAvant, credits: creditsDAvant } = ouvert.avant;
      if (dataRef.current.biensImmobiliers[ouvert.rang] !== bienDAvant) {
        set("biensImmobiliers", dataRef.current.biensImmobiliers.map((b, idx) => (idx === ouvert.rang ? bienDAvant : b)));
      }
      if ((dataRef.current.credits ?? []) !== creditsDAvant) set("credits", creditsDAvant);
      return;
    }
    rangerLesPretsDuBien(ouvert.rang);
    /* La ligne de détenteur laissée vide
       (« Ajouter un détenteur » sans rien choisir) ne s'enregistre pas : elle ne
       comptait nulle part, mais revenait vide à la réouverture. Sans elle, une
       liste qui ne dit que l'étiquette d'où elle est partie s'efface (la règle
       du retrait de ligne, `memeQueLeDepart`) : le bien reste à son étiquette. */
    const ferme = dataRef.current.biensImmobiliers[ouvert.rang];
    const remplies = lignesRemplies(ferme?.detenteurs ?? []);
    if (ferme?.detenteurs && remplies.length !== ferme.detenteurs.length) {
      const detenteurs = memeQueLeDepart(remplies, departDuBien(ferme)) ? [] : remplies;
      set("biensImmobiliers", dataRef.current.biensImmobiliers.map((b, idx) => (
        idx === ouvert.rang ? { ...b, detenteurs } : b)));
    }
    if (!ouvert.neuf) return;
    const bien = dataRef.current.biensImmobiliers[ouvert.rang];
    if (!bien) return;
    if (raison === "annuler" || ligneVierge(bien)) {
      set("biensImmobiliers", dataRef.current.biensImmobiliers.filter((_, idx) => idx !== ouvert.rang));
      // Le bien neuf est le dernier : rien ne glisse ; ses lignes fiscales partent avec lui.
      recalerSurLesBiens(ouvert.rang, -1);
      /* Annuler l'ajout annule aussi le crédit saisi dans sa fenêtre : il ne
         reste pas, détaché, dans Charges d'emprunt.
         Un prêt resté vide aussi : `recalerSurLesBiens` lit
         la liste antérieure à `rangerLesPretsDuBien` et le rendait, sans bien. */
      set("credits", (dataRef.current.credits ?? []).filter((c) => c.bien_id !== `bien:${ouvert.rang}`));
    }
  };

  /* À la fermeture de la fenêtre du bien : un prêt resté vide part (la
     case cochée sans rien saisir), et les prêts du bien reprennent son
     détenteur, qui a pu changer dans la fenêtre. */
  const rangerLesPretsDuBien = (rang: number) => {
    const bien = dataRef.current.biensImmobiliers[rang];
    const titulaire = bien ? titulaireDuBien(bien) : undefined;
    const avant = dataRef.current.credits ?? [];
    const apres = avant
      .filter((c) => !(c.bien_id === `bien:${rang}` && c.origine === ORIGINE_BIEN && pretVierge(c)))
      .map((c) => (c.bien_id === `bien:${rang}` && estCreditImmobilier(c) && titulaire !== undefined && c.titulaire !== titulaire
        ? { ...c, titulaire } : c));
    if (apres.length !== avant.length || apres.some((c, k) => c !== avant[k])) set("credits", apres);
  };

  /* LE CRÉDIT D'UN BIEN EST CELUI DU BLOC CRÉDITS: le crédit
     restant d'un bien est connecté au bloc Crédits, en fin d'onglet.

     Dès qu'un crédit désigne le bien (`bien_id`), c'est LUI qui fait foi :
     son capital restant dû est calculé (amortissement reconstitué ou valeur
     saisie), et le champ du bien devient une lecture. Laisser les deux
     saisissables, c'était deux chiffres pour la même dette, qui divergent à
     la première échéance. Tant qu'aucun crédit ne le désigne, le champ
     reste saisi à la main : c'est la reprise la plus fréquente, et le
     bouton « Rattacher un crédit » le convertit sans le retaper. */
  const creditsParBien = useMemo(() => {
    const parametres = referentielBilan.data?.parametres as ParametresBilan | undefined;
    /* `connu` : un crédit rattaché qui ne
       sait pas encore dire son capital restant dû (date de déblocage
       manquante) ne fait pas foi. Le champ du bien reste saisi, et compté
       au passif, tant qu'aucun crédit du bien ne le connaît : sinon la dette
       disparaissait du patrimoine net le temps de compléter le crédit. Même
       règle que `passifDuBilan`. */
    const parBien = new Map<string, { nombre: number; crd: number; connu: boolean; ids: string[] }>();
    if (!parametres) return parBien;
    for (const credit of creditsDuBilan) {
      if (!credit.bien_id) continue;
      const detail = detailCredit(credit, parametres);
      const courant = parBien.get(credit.bien_id) ?? { nombre: 0, crd: 0, connu: false, ids: [] };
      parBien.set(credit.bien_id, {
        ids: [...courant.ids, credit.id],
        nombre: courant.nombre + 1,
        crd: courant.crd + detail.capitalRestantDu,
        connu: courant.connu || crdConnu(credit, detail),
      });
    }
    return parBien;
  }, [creditsDuBilan, referentielBilan.data]);

  /** Le type de crédit qu'appelle un bien (`typeDeCreditDuBien`, partagé avec
   *  la fenêtre d'un crédit). */
  const typeCreditDuBien = typeDeCreditDuBien;

  /** Convertit le crédit restant saisi sur un bien en une VRAIE ligne de
   *  crédit, rattachée à lui. Le montant n'est pas retapé, et le champ du
   *  bien passe en lecture dans la foulée. */
  /* L'attribution d'un bien, traduite en titulaire de crédit (un crédit
     rattaché à un bien d'un seul membre naissait « Les deux »). Délégué à la fonction pure ci-dessous, par
     IDENTITÉ et jamais par rang de foyer : les positions de crédit sont
     relatives à la FICHE ouverte (le premier bloc est celui qu'on lit),
     quand `membresBilan` est en ordre de foyer : résoudre par rang
     inversait le titulaire sur la fiche du membre non porteur. */
  /* Un bien « Via une SCI » choisie, la SCI. */
  const titulaireDuBien = (bien: BienImmobilier): TitulaireRevenu | undefined =>
    titulaireDepuisAttribution(
      attributionEffectiveDuBien(bien, data.societes) ?? bien.attribution, ctxAttribution, idFiche,
      conjointFoyer?.personne_id ?? null,
    );

  /* La fenêtre d'un crédit, au bloc Charges
     d'emprunt comme dans la fenêtre du bien, connaît les biens (pour le menu
     et le libellé généré) et les personnes (pour la répartition, par prénom). */
  const biensDesCredits = data.biensImmobiliers.map((b, i) => ({
    id: `bien:${i}`,
    libelle: b.description || b.type || `Bien ${i + 1}`,
    type: b.type,
    description: b.description,
    titulaire: titulaireDuBien(b),
    detenteurEnfant: (() => {
      const c = cible((attributionEffectiveDuBien(b, data.societes) ?? b.attribution) as Attribution);
      return c !== null && estAttributionEnfant(c) ? libelleDeLaCible(c) : undefined;
    })(),
  }));
  // Le référent en premier dans la répartition d'un crédit.
  const personnesDesCredits = dansLOrdreDuFoyer([
    { cle: "personne1" as const, libelle: p1Label },
    ...(deuxPersonnes ? [{ cle: "personne2" as const, libelle: p2Label }] : []),
  ], (p) => personneDesPositions(p.cle), membresOrdonnes);
  /** Le brouillon d'un crédit neuf sur un bien : le bien choisi, sa répartition
   *  reprise, et le crédit restant d'avant du bien en capital restant dû (sans
   *  quoi l'enregistrement l'effaçait). */
  const creditNeufDuBien = (i: number): Credit => {
    const bien = data.biensImmobiliers[i];
    return repriseDuCreditRestant({
      ...creditVierge(),
      type: typeCreditDuBien(bien.type),
      bien_id: `bien:${i}`,
      titulaire: titulaireDuBien(bien) ?? "foyer",
    }, bien.creditRestant);
  };

  /** Les prêts du bien se saisissent
   *  DANS sa fenêtre, au fil de l'eau comme ses champs. Les prêts immobiliers
   *  rattachés au bien, dans l'ordre de saisie. */
  const pretsDuBien = (i: number) => creditsDuBilan.filter((c) => c.bien_id === `bien:${i}` && estCreditImmobilier(c));
  /** Un prêt neuf sur le bien, qui le suit (`origine`) ; le premier reprend
   *  l'ancien crédit restant du bien, et l'ancien champ se vide : une seule dette. */
  const ajouterPretAuBien = (i: number) => {
    const pret = { ...creditNeufDuBien(i), origine: ORIGINE_BIEN };
    set("credits", [...creditsDuBilan, pret]);
    // Sur un bien existant, le prêt reste un ajout tant que la fenêtre est ouverte.
    const repris = parseNum(data.biensImmobiliers[i]?.creditRestant ?? "") > 0 ? data.biensImmobiliers[i].creditRestant : undefined;
    setBienOuvert((ouvert) => (ouvert && !ouvert.neuf && ouvert.rang === i
      ? { ...ouvert, pretsNeufs: [...(ouvert.pretsNeufs ?? []), pret.id], creditRestantRepris: ouvert.creditRestantRepris ?? repris }
      : ouvert));
    if (repris !== undefined) updateBien(i, "creditRestant", "");
  };
  const majPretDuBien = (id: string, patch: Partial<Credit>) =>
    set("credits", creditsDuBilan.map((c) => (c.id === id ? dateDuCapitalSaisi({ ...c, ...patch }) : c)));
  const retirerPretDuBien = (id: string) => set("credits", creditsDuBilan.filter((c) => c.id !== id));
  const retirerCreditDuBien = (i: number) => {
    set("credits", creditsDuBilan.filter((c) => !(c.bien_id === `bien:${i}` && estCreditImmobilier(c))));
    updateBien(i, "creditRestant", "");
  };

  const rattacherCreditAuBien = (i: number) => {
    const bien = data.biensImmobiliers[i];
    /* `creditsDuBilan` et non `credits` : sur une fiche d'avant, les crédits
       projetés sortiraient du passif dès que la liste cesse d'être vide. */
    set("credits", [...creditsDuBilan, {
      ...creditVierge(),
      type: typeCreditDuBien(bien.type),
      libelle: bien.description || bien.type || `Bien ${i + 1}`,
      bien_id: `bien:${i}`,
      titulaire: titulaireDuBien(bien) ?? "foyer",
      /* Un « 0 » d'avant ne vaut pas un capital saisi : il bloquerait le calcul
         depuis le capital emprunté, et le passif resterait à zéro. */
      capital_restant_du: parseNum(bien.creditRestant ?? "") > 0 ? bien.creditRestant : "",
      // Le jour de Paris, pas celui d'UTC : entre minuit et 2 h,
      // le crédit naissait valorisé la veille.
      date_valorisation: isoAujourdhui(),
    }]);
  };

  /* LES PLACEMENTS EN LIGNES DE RÉSUMÉ : replié, une ligne ne montre que
     le support, le titulaire et l'encours.
     Le détail ne se déplie plus dans la page, il
     s'ouvre dans une fenêtre, une ligne à la fois. Une ligne neuve (« Ajouter »,
     « Dupliquer ») l'ouvre d'office. L'état est repéré par l'index de la ligne,
     comme tout le reste de ce bloc ; il se recale à la suppression et à la
     duplication, sinon c'est la ligne voisine qui s'ouvrirait. `placementOuvert`
     et `titreOuvert` sont déclarés avant les totaux. */
  /* À chaque changement d'étiquette, les blocs
     détaillés (biens, supports, disponibilités) se referment ; le CGP clique
     pour ouvrir le détail d'une ligne. Sur `activeSection` et non dans
     `allerASection` : le retour arrière du navigateur change aussi d'étiquette.
     Les crédits vivent dans le bloc Charges, démonté en quittant l'étiquette. */
  /* Par les vrais chemins de fermeture (le
     lien « 1 crédit rattaché » change d'étiquette, fenêtre ouverte). Un ajout
     non enregistré s'abandonne ; une ligne existante se ferme comme par la
     croix, sa saisie gardée et ses prêts restés vides retirés. */
  useEffect(() => {
    if (bienOuvert) fermerBien(bienOuvert.neuf ? "annuler" : "enregistrer");
    if (placementOuvert) fermerPlacement(placementOuvert.neuf ? "annuler" : "enregistrer");
    if (titreOuvert?.neuf) {
      const id = titreOuvert.id;
      setData((prev) => ({ ...prev, titresAttribues: prev.titresAttribues.filter((t) => t.id !== id) }));
    }
    setTitreOuvert(null);
  }, [activeSection]); // eslint-disable-line react-hooks/exhaustive-deps
  /* Ce que les fenêtres ouvertes n'ont pas encore
     enregistré reste hors de l'enregistrement automatique (`ficheAEnvoyer`).
     Assigné en effet, comme `dataRef`, avant tout débounce. */
  useEffect(() => {
    brouillonsRef.current = brouillonsDuRendu;
  });
  /** Décale l'index ouvert au-dessus de `depuis` : sans ça, retirer la
   *  première ligne ouvrirait celle qui prend sa place. */
  const decalerOuverts = (depuis: number, pas: 1 | -1) =>
    setPlacementOuvert((ouvert) => {
      if (!ouvert) return ouvert;
      if (pas === -1 && ouvert.rang === depuis) return null;
      return ouvert.rang >= depuis ? { ...ouvert, rang: ouvert.rang + pas } : ouvert;
    });

  const addPlacement = (bloc: BlocPlacement) => {
    set("placementsFinanciers", [...data.placementsFinanciers, { type: "", etablissement: "", encours: "", dateOuverture: "", attribution: detenteurParDefaut(ctxDetenteur, { famille: "placement", type: "", bloc }), bloc }]);
    // « Ajouter » ouvre la fenêtre de la ligne neuve.
    setPlacementOuvert({ rang: data.placementsFinanciers.length, neuf: true });
  };
  /** DUPLIQUER (dans un foyer, le livret de
   *  l'un se duplique pour l'autre). La copie se pose
   *  JUSTE APRÈS l'originale et s'ouvre : ce qu'on veut changer d'elle (le
   *  titulaire, l'encours) se voit tout de suite. Le titulaire n'est PAS
   *  deviné : basculer la pastille est un geste, le supposer serait une
   *  écriture que personne n'a demandée. */
  const duplicatePlacement = (i: number) => {
    const original = data.placementsFinanciers[i];
    // Un support individuel en ancien « Commun » ne se recopie pas en commun.
    const nature: NatureDetenue = { famille: "placement", type: original.type, bloc: original.bloc };
    /* Un PER se copie sans ses versements, et les
       lignes « Versements PER » des placements d'après suivent leur rang. */
    // La note est celle du contrat copié ; la copie part sans.
    const copie = copieSansVersements({ ...original, attribution: detenteurApres(original.attribution, nature, nature), note: undefined });
    set("placementsFinanciers", [
      ...data.placementsFinanciers.slice(0, i + 1),
      copie,
      ...data.placementsFinanciers.slice(i + 1),
    ]);
    set("dispositifsDeductions", decalerVersementsPer(data.dispositifsDeductions ?? [], i + 1, 1));
    // La copie, à compléter, s'ouvre dans sa fenêtre ; « Annuler » la retire.
    setPlacementOuvert({ rang: i + 1, neuf: true });
  };
  const removePlacement = (i: number) => {
    const partant = data.placementsFinanciers[i];
    set("placementsFinanciers", data.placementsFinanciers.filter((_, idx) => idx !== i));
    decalerOuverts(i, -1);
    proposerAnnulation(`placements-${blocDuPlacement(partant)}`, "Placement supprimé.", () => {
      const liste = dataRef.current.placementsFinanciers;
      set("placementsFinanciers", [...liste.slice(0, i), partant, ...liste.slice(i)]);
      decalerOuverts(i, 1);
    });
  };
  /** La fenêtre d'un placement se ferme. Une ligne neuve s'en va sur
   *  « Annuler », ou si rien n'y a été saisi : un « Ajouter » sans suite ne
   *  laisse pas de ligne vide. Une ligne neuve sans type
   *  ou sans montant ne s'enregistre pas ; Échap ou la croix l'annulent. */
  const fermerPlacement = (raison: "enregistrer" | "annuler") => {
    const ouvert = placementOuvert;
    setPlacementOuvert(null);
    // Une ligne neuve enregistrée part maintenant.
    if (ouvert?.neuf) { setEtatSauvegarde("modifie"); programmerSauvegarde(); }
    // « Annuler » rend une ligne existante telle qu'à l'ouverture.
    if (ouvert && !ouvert.neuf && raison === "annuler" && ouvert.avant) {
      const avant = ouvert.avant;
      const liste = dataRef.current.placementsFinanciers;
      if (liste[ouvert.rang] !== avant) set("placementsFinanciers", liste.map((p, idx) => (idx === ouvert.rang ? avant : p)));
      return;
    }
    if (!ouvert?.neuf) return;
    const liste = dataRef.current.placementsFinanciers;
    const ligne = liste[ouvert.rang];
    if (ligne && (raison === "annuler" || ligneVierge(ligne))) {
      set("placementsFinanciers", liste.filter((_, idx) => idx !== ouvert.rang));
      // Une copie retirée rend leur rang aux lignes « Versements PER » d'après.
      set("dispositifsDeductions", decalerVersementsPer(dataRef.current.dispositifsDeductions ?? [], ouvert.rang + 1, -1));
    }
  };
  /* Depuis l'état COURANT, pas celui du rendu.
     Décocher « Versements réguliers » écrit deux champs dans le même geste ;
     lue sur `data`, la seconde écriture repartait de la ligne antérieure à la
     première et recochait la case. */
  const updatePlacement = (i: number, field: keyof LignePlacement, value: string | VersementComplementaire[]) => {
    setData((prev) => ({
      ...prev,
      placementsFinanciers: prev.placementsFinanciers.map((p, idx) => {
        if (idx !== i) return p;
        // Le type choisi peut retirer « Commun » ou poser le vrai défaut.
        if (field === "type" && typeof value === "string") {
          /* La ligne garde son bloc : une ligne ancienne sans `bloc` se range par
             son type, et « Autre » la ferait passer des disponibilités
             aux supports financiers. */
          const bloc = p.bloc ?? blocDuPlacement(p);
          const attribution = detenteurApres(
            p.attribution, { famille: "placement", type: p.type, bloc }, { famille: "placement", type: value, bloc },
          );
          return { ...p, type: value, attribution, bloc };
        }
        return { ...p, [field]: value };
      }),
    }));
    setEtatSauvegarde("modifie");
    programmerSauvegarde();
  };

  /* QUELLES SOCIÉTÉS SONT DÉPLIÉES : avec plusieurs sociétés, on les voit
     toutes et on clique sur une pour en dérouler les informations, sinon la
     page serait trop longue. Une fiche société fait une trentaine de
     champs : trois sociétés dépliées, c'est un écran qu'on ne lit plus.

     Repliées à l'arrivée, SAUF celle qu'on vient d'ajouter : on clique sur
     « Ajouter une société » pour la remplir, pas pour la regarder fermée. */
  /* OUVRIR LA FICHE D'UNE SOCIÉTÉ. La ligne
     du bilan reste où elle est : la fiche société ne la remplace pas, elle
     la prolonge. C'est sur elle que passeront les ordres, les contrats et
     la conformité.

     Une ligne ancienne n'a pas d'identifiant : on lui en pose
     un ICI, au clic, et on l'enregistre. Écriture déclenchée par un geste
     explicite, jamais au chargement. */
  const societesLiees = useQuery({
    queryKey: ["personne", idFiche, "societes"],
    queryFn: () => listerSocietes(idFiche),
    enabled: !!idFiche,
  });
  const [creationSociete, setCreationSociete] = useState<number | null>(null);
  const ouvrirFicheSociete = async (rang: number) => {
    const ligne = data.societes[rang];
    if (!ligne || creationSociete !== null) return;
    const nom = ligne.nom.trim();
    if (!nom) {
      refus(null, "Nommez la société avant de lui ouvrir une fiche.");
      return;
    }
    setCreationSociete(rang);
    try {
      let origine = ligne.id;
      if (!origine) {
        origine = crypto.randomUUID();
        remplacerSociete(rang, { ...ligne, id: origine });
      }
      const creee = await creerSociete(idFiche, {
        nom, societe_origine_id: origine,
      });
      await queryClient.invalidateQueries({ queryKey: ["personne", idFiche, "societes"] });
      navigate(lienSociete(creee.personne_id));
    } catch (e) {
      refus(e, "La fiche société n'a pas pu être créée.");
    } finally {
      setCreationSociete(null);
    }
  };
  /** Le chemin d'une fiche société, PORTANT la provenance de cette fiche.
   *
   *  Sans elle, la navigation bouclait (fiche société, fiche dirigeant,
   *  fiche société) sans pouvoir revenir au pipe. La
   *  société doit pouvoir rendre au dirigeant ce qui l'a amené ici, sinon
   *  le bouton retour du dirigeant retombe sur un pas d'historique, qui
   *  revient à la société. */
  const lienSociete = (societeId: string) =>
    `${cheminSociete(societeId)}${suffixeProvenance(location.search)}`;

  /** La fiche de cette ligne du bilan, si elle existe déjà. */
  const ficheDeLaSociete = (ligne: SocietePro) =>
    (societesLiees.data ?? []).find(
      (s) => ligne.id && s.societe_origine_id === ligne.id,
    );

  /* UNE SOCIÉTÉ DÉJÀ DANS L'OUTIL : le serveur pose la ligne
     au bilan. La fiche se relit, sinon le prochain enregistrement l'effacerait. */
  const rattacherSocieteExistante = async (
    societeId: string, corps: { role: string; parts: string },
  ) => {
    setCreationSociete(-1);
    try {
      await rattacherSociete(idFiche, societeId, corps);
      /* Rattachée en dirigeant, une société sans dirigeant le prend : elle rejoint les fiches liées de l'en-tête. */
      await Promise.all([
        ficheQ.refetch(),
        queryClient.invalidateQueries({ queryKey: ["personne", idFiche, "societes"] }),
        // Sa fiche société, gardée en cache, dirait encore « aucun dirigeant ».
        queryClient.invalidateQueries({ queryKey: ["fiche-societe", societeId], exact: true }),
      ]);
      return true;
    } catch (e) {
      refus(e, "La société n'a pas pu être rattachée.");
      return false;
    } finally {
      setCreationSociete(null);
    }
  };
  /* LA CRÉATION SUR PLACE : la dénomination seule, le
     reste du bilan société se complète ensuite. La fiche d'abord : un refus
     du serveur ne laisse pas de ligne orpheline dans le bilan. */
  const creerSocieteRattachee = async (nom: string, attribution: Attribution) => {
    setCreationSociete(-1);
    try {
      const ligne: SocietePro = { ...societeVierge(), id: crypto.randomUUID(), nom, attribution };
      await creerSociete(idFiche, { nom, societe_origine_id: ligne.id });
      await queryClient.invalidateQueries({ queryKey: ["personne", idFiche, "societes"] });
      set("societes", [...dataRef.current.societes, ligne]);
      return true;
    } catch (e) {
      refus(e, "La fiche société n'a pas pu être créée.");
      return false;
    } finally {
      setCreationSociete(null);
    }
  };
  const removeSociete = (i: number) => {
    /* Le lien de détention est rendu à « En direct » chez celles qui
       désignaient la partante : garder l'identifiant d'une société qui
       n'existe plus laisserait un noeud fantôme dans le schéma et une case
       vide dans le tableau, sans que rien ne le dise. */
    const partante = data.societes[i]?.id;
    /* L'ANNULATION REMET LA LIGNE ET SES SEULS LIENS : rendre
       l'ancienne liste entière effaçait ce qui avait été
       saisi ou ajouté pendant les huit secondes. On retient la ligne, et qui
       la désignait (par identifiant de société, rang du lien complémentaire),
       pour ne rétablir que ces liens-là, et seulement s'ils sont restés à
       « En direct » entre-temps. */
    const ligneDeLaPartante = data.societes[i];
    const liensVersLaPartante = partante
      ? data.societes
        .filter((s, idx) => idx !== i && s.id)
        .map((s) => ({
          id: s.id,
          principal: s.detenuPar === partante,
          autres: (s.autresDetenteurs ?? [])
            .map((d, rang) => (d.detenuPar === partante ? rang : -1))
            .filter((rang) => rang >= 0),
        }))
        .filter((l) => l.principal || l.autres.length > 0)
      : [];
    proposerAnnulation("societes", "Société supprimée.", () => {
      const liste = dataRef.current.societes.map((s) => {
        const lien = liensVersLaPartante.find((l) => l.id === s.id);
        if (!lien || !partante) return s;
        const principal = lien.principal && s.detenuPar === "" ? { ...s, detenuPar: partante } : s;
        if (!principal.autresDetenteurs || lien.autres.length === 0) return principal;
        return {
          ...principal,
          autresDetenteurs: principal.autresDetenteurs.map((d, rang) =>
            lien.autres.includes(rang) && d.detenuPar === "" ? { ...d, detenuPar: partante } : d,
          ),
        };
      });
      set("societes", [...liste.slice(0, i), ligneDeLaPartante, ...liste.slice(i)]);
    });
    set("societes", data.societes
      .filter((_, idx) => idx !== i)
      .map((s) => {
        if (!partante) return s;
        const principal = s.detenuPar === partante ? { ...s, detenuPar: "" } : s;
        // Les liens complémentaires suivent la même règle.
        const autres = (principal.autresDetenteurs ?? []).map((d) =>
          d.detenuPar === partante ? { ...d, detenuPar: "" } : d,
        );
        return autres.length > 0 ? { ...principal, autresDetenteurs: autres } : principal;
      }));
  };
  /* La société ENTIÈRE, quand un geste en touche plusieurs champs à la fois :
     le tableau de synthèse éditable (A4) et l'éditeur de détention (A2)
     rendent la ligne corrigée, pas un champ. */
  const remplacerSociete = (i: number, societe: SocietePro) =>
    set("societes", data.societes.map((s, idx) => (idx === i ? societe : s)));

  /* Le menu de CETTE fiche : les onglets réservés aux clients tombent
     ailleurs. Le filtre vit ici et pas dans
     la liste, qui reste le catalogue complet : c'est elle que lisent la
     résolution d'ancre et les tests. Les groupes, eux, se calculent
     dans `MenuFiche` : une seule définition pour les deux fiches. */
  /* « PATRIMOINE PROFESSIONNEL » POUR UN DIRIGEANT OU UN TNS : le statut de l'état civil de cette fiche, et celui du
     conjoint, lu sur SA fiche quand il en a une (`membres_bilan`), sur la
     saisie libre sinon. Une fiche qui porte déjà des sociétés garde
     l'étiquette sans ce statut : elle le dit, rien ne disparaît de l'écran. */
  const statutDirigeantOuTns = dirigeantOuTns([
    data.personne1.statutPro,
    conjointFoyer ? conjointFoyer.statut_pro : data.personne2.statutPro,
  ]);
  const ongletProfessionnel = statutDirigeantOuTns || data.societes.length > 0;
  const sectionsVisibles = sectionsVisiblesDuMenu({ ongletProfessionnel, presentation });
  /* Entré en présentation depuis une section interne (Rendez-vous, le défaut),
     l'écran passe à l'état civil : il ne montre pas au client une section que
     son menu ne propose plus. */
  useEffect(() => {
    const groupe = sidebarSections.find((s) => s.id === activeSection)?.group;
    if (!presentation || !groupe || groupe === GROUPE_PRESENTATION) return;
    // En remplacement : le Retour du navigateur ne ramène pas sur la section quittée, aussitôt renvoyée ici.
    setActiveSection("bilan-etat-civil");
    navigate({ hash: "#bilan-etat-civil", search: location.search }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presentation, activeSection]);
  /* Une ancre vers l'étiquette masquée (signet, « Personne morale » du bouton
     Nouveau client) mène à l'état civil, où le statut se choisit : un écran
     sans entrée de menu ne s'ouvre pas. Une fois, à l'ouverture de la fiche
     posée (la fiche vide du premier rendu rabattrait toute ancre) : retirer la
     dernière société depuis l'étiquette n'en chasse pas, son annulation y est. */
  const ancreProVerifiee = useRef(false);
  useEffect(() => {
    if (data === defaultFiche || ancreProVerifiee.current) return;
    ancreProVerifiee.current = true;
    if (activeSection !== "bilan-patrimoine-pro" || ongletProfessionnel) return;
    setActiveSection("bilan-etat-civil");
    navigate({ hash: "#bilan-etat-civil", search: location.search }, { replace: true });
  }, [data, activeSection, ongletProfessionnel, navigate, location.search]);

  /* Le conjoint du FOYER fait foi pour le titre : c'est une personne réelle
     du CRM, `personne2` du bilan est une saisie libre. Le premier membre
     quand il y en a plusieurs (l'API les rend triés par nom) : un titre ne
     porte pas trois noms. */
  /* Foyer unifié : le titre du foyer, dans son ordre fixe, le même depuis
     la fiche de l'un ou de l'autre (« Joris et Mireille X »). */
  // Unifié, `nomAffiche` en dernier recours seulement (aucun membre servi) :
  // son premier bloc est celui du porteur. `membresBilan` à défaut d'un
  // `membres_foyer` servi.
  const displayName = (foyerUnifie
    && libelleFoyer(membresOrdonnes.length >= 2 ? membresOrdonnes : membresBilan))
    || nomAffiche(data, deuxPersonnes, membresFoyer[0] ?? null);
  /* QUI détient « en direct » chaque société : le membre que sa pastille
     désigne, le foyer si elle est commune. Le
     schéma, le tableau de synthèse et le menu « En direct » lisent tous
     cette règle, la même qu'au serveur. */
  /* Le foyer nommé (deux membres au CRM, ordre du foyer) se dit comme sur
     le document (`libelleFoyer`) ; sans foyer, le titre de la fiche. */
  const nomRacineFoyer = foyerNomme(ctxAttribution)
    ? libelleFoyer(membresOrdonnes.length >= 2 ? membresOrdonnes : ctxAttribution.membres)
    : displayName;
  const racineDe = (societe: SocietePro): RacineDetention =>
    racineDetention(societe, ctxAttribution, deuxPersonnes, nomRacineFoyer);

  /* L'adresse du foyer est le lieu de domicile,
     avec autocomplétion ; le champ s'appelle « Adresse ».
     L'adresse de résidence fiscale ne s'affiche que si la case « Résidence
     fiscale à une autre adresse » est cochée (PersonneForm). */
  const blocAdresseDomicile = (
    /* L'adresse compte complète (adresse, code postal, ville) : le cadre tient les trois. */
    <CibleChamp cle="adresse">
    <div className="mt-3 grid gap-3 sm:grid-cols-[2fr_1fr_1.5fr]">
      <Field label="Adresse">
        <ChampAdresse
          valeur={data.adresse} libelle="Adresse"
          surSaisie={(texte) => set("adresse", texte)}
          surChoix={(a) => setData((prev) => ({ ...prev, adresse: a.adresse, codePostal: a.codePostal, ville: a.ville }))}
        />
      </Field>
      <Field label="Code postal" note={noteCodePostal(data.codePostal)}><Input value={data.codePostal} onChange={(e) => set("codePostal", e.target.value)} className="h-9" /></Field>
      <Field label="Ville" note={noteVille(data.ville)}><Input value={data.ville} onChange={(e) => set("ville", e.target.value)} className="h-9" /></Field>
    </div>
    </CibleChamp>
  );
  /* La personne de CETTE fiche, en attribution : une société créée depuis sa
     fiche lui revient, la pastille se corrige ensuite. */
  const cleP1: Attribution = foyerNomme(ctxAttribution) ? cleMembre(id!) : "personne1";
  /* Sans nombre de parts, une part ne vaut que pour une personne seule : un
     couple lirait une tranche fausse . Celles de l'état
     civil se proposent en grisé ; les retenues sont la saisie, sinon elles. */
  const partsDeLEtatCivil = partsCalculees(data, handicapDuConjoint);
  const partsFiscales = partsRetenues(data, handicapDuConjoint);
  /* Le barème des paramètres : l'escalier indicatif s'y lit. */
  const baremeIR = (parametresBilan?.revenus.bareme_ir_1_part as TrancheBaremeIR[] | undefined) ?? [];
  /* « Revenus du foyer » : le total de la colonne de « Revenus »
     (nets avant impôt et avant abattement), un total calculé et non
     modifiable ; l'ancienne saisie (`revenusFoyer`) n'est plus lue. */
  const revenusFoyerCalcules = revenusDuFoyerCalcules(syntheseRevenus?.details ?? []);
  /* Le revenu imposable estimé, régime de chaque
     revenu appliqué, moins les déductions en cours ; saisi depuis l'avis, la
     saisie sert à l'escalier et à l'impôt estimé. Jamais imprimé. */
  /* Une ligne « Versements PER » ne se déduit que dans la limite du
     plafond disponible de son titulaire, quand ses plafonds sont saisis. Le
     déclarant 1 des plafonds est le porteur du bilan (`membresBilan[0]`). */
  const porteurOuvert = membresBilan.length < 2 || membresBilan[0].personne_id === idFiche;
  const plafondPerDuTitulaire = (attribution: string): number | null => {
    const position = positionDuMembre(attribution);
    if (position === "foyer") return null;
    const declarant1 = (position === "personne1") === porteurOuvert;
    const plafonds = declarant1 ? data.plafondsRetraiteAnnees : secondePersonneAffichee ? data.plafondsRetraiteAnneesDeclarant2 : undefined;
    const saisis = anneesAffichees().some((annee) => (plafonds?.[annee] ?? "").trim() !== "");
    return saisis ? cumulPlafonds(plafonds, parseNum) : null;
  };
  const deductionsDuFoyer = deductionsRetenues(data.dispositifsDeductions ?? [], plafondPerDuTitulaire);
  const revenuImposableEstimeFoyer = revenuImposableEstime(syntheseRevenus?.details ?? [], deductionsDuFoyer);
  /* Le détail de cette estimation, un élément insécable par famille. */
  const detailRevenuImposable = elementsDuDetail(detailDuRevenuImposable(syntheseRevenus?.details ?? [], deductionsDuFoyer));
  const revenuImposableRetenu = revenuImposableSaisi(data.revenuImposable) ?? revenuImposableEstimeFoyer;
  /* Le plafonnement du quotient familial, réglé dans les paramètres du bilan. */
  const plafonnementQuotient = plafonnementDuQuotient(
    {
      situation: data.situationMatrimoniale, enfants: data.enfants, parentIsole: Boolean(data.parentIsole),
      parts: partsFiscales, declarantsHandicapes: declarantsHandicapes(data, handicapDuConjoint),
    },
    parametresBilan?.revenus.plafonnement_quotient_familial as ReglagePlafonnement | undefined,
  );
  /* La décote, celle du couple soumis à imposition commune ou celle d'une
     personne seule (parts de base, `partsDeBaseDuFoyer`). */
  const decoteFoyer = decoteDuFoyer(
    parametresBilan?.revenus.decote as ReglageDecote | undefined,
    partsDeBaseDuFoyer({
      situation: data.situationMatrimoniale, enfants: data.enfants, parts: partsFiscales,
      declarantsHandicapes: declarantsHandicapes(data, handicapDuConjoint),
    }) === 2,
  );
  /* La TMI est celle saisie par
     le CGP depuis l'avis, jamais calculée par l'outil : une erreur de calcul se
     retrouverait dans un document signé. C'est elle, et elle seule, que lisent
     constats, supports, complétude et bilan imprimé
     (`services/bilan_fiscalite.tmi_retenue`). Une valeur ancienne sans signe :
     le menu la proposerait deux fois. */
  const tmiSaisie = /^\d+$/.test(data.tmi ?? "") ? data.tmi.concat("%") : (data.tmi ?? "");
  /* La tranche surlignée par l'escalier (mêmes revenu, parts et plafonnement), en aide seulement. */
  const aideTmi = aideTmiDuBareme(
    tmiSaisie, tmiDuBareme(revenuImposableRetenu, partsFiscales, baremeIR, plafonnementQuotient),
    revenuImposableSaisi(data.revenuImposable) !== null,
  );
  const lignesSousPlafonnement = sousPlafonnement([...(data.dispositifsReductions ?? []), ...(data.dispositifsCredits ?? [])]);
  const niches = totalNiches(lignesSousPlafonnement, sommeDesCases(data, "salariesDomicile"), parseNum);
  const plafondNiches = plafondDesNiches(lignesSousPlafonnement);
  /* Les titres détenus EN DIRECT : ce que le patrimoine personnel affiche. */
  const titresDeSocietes = data.societes.filter((societe) => quotePartSociete(societe) > 0);
  /* Un couple saisi sur UNE fiche (le volet
     « Conjoint », sans foyer au CRM) n'avait qu'une rangée de plafonds PER :
     `deuxPersonnes` ne lit que le foyer. La seconde personne, dès qu'elle a un
     écran, a ses plafonds ; le bilan imprimé en fait autant (`_plafonds_retraite`). */
  const deuxDeclarants = secondePersonneAffichee;
  /* Le nombre de mois réglé ; sans paramètres lus, aucune proposition (0 mois). */
  const moisPrecaution = Number(parametresBilan?.revenus.mois_epargne_precaution ?? 0);
  const precautionGrisee = precautionProposee((syntheseRevenus?.netRecurrent ?? 0), moisPrecaution);
  /* La précaution retenue : la souhaitée SAISIE, même à 0 (un
     choix du client) ; ce que le patrimoine financier en
     dépasse est à réorienter. Comme le bilan
     signé, jamais la proposée, qui reste une aide sous les Disponibilités. */
  const precautionSaisie = (["epargnePrecaution", "epargnePrecautionPersonne1", "epargnePrecautionPersonne2"] as const)
    .some((cle) => estRenseigne(data[cle]));
  const precautionRetenue = precautionSaisie ? sommeDesCases(data, "epargnePrecaution") : null;
  /* L'anneau du patrimoine financier
     (immobilier exclu, `lib/objectifs-r1.ts`) et sa répartition par détenteur ;
     plus de disponibilités mobilisables. Son total est LE patrimoine
     financier (`totalFinancier`), celui du bilan imprimé. */
  const partsFinancieres = repartitionFinanciere(repartitionPatrimoine(
    enregistre.placementsFinanciers, sommeDesCases(data, "liquidites"), totalImmo, totalSocietes, parseNum,
  ));
  /* Les moyens d'investissement, Total foyer saisi sinon Monsieur + Madame
     (`lib/moyens-investissement`) : ce qui fait foi pour la complétude et le R1. */
  const capaciteFoyer = capaciteDuFoyer(data as unknown as Record<string, unknown>, parseNum);
  /* Les versements programmés des supports, rangés comme la capacité :
     par colonne (personne, puis l'ancienne case commune) en foyer, en une seule
     mention hors foyer. Une attribution que rien ne tranche fait sa ligne, « Non attribué ». */
  const versementsEnPlace = (() => {
    const parFoyer = troisCases("effortEpargneMensuel");
    /* Un support individuel resté en « Commun » fait sa ligne,
       « Commun (à attribuer) », comme en Fiscalité. */
    const A_ATTRIBUER = -2;
    /* Les contrats d'enfants, ensemble, sur une ligne « Enfants » : jamais
       dans la colonne d'un adulte. */
    const ENFANTS = -3;
    const rangDe = (p: PlacementFinancier) => {
      if (!parFoyer) return 0;
      // Une attribution vide se lit « Commun », comme la clé `foyer` d'une ligne « Versements PER ».
      const c = cible(p.attribution || "Commun");
      if (c !== null && estAttributionEnfant(c)) return ENFANTS;
      const rang = optionsParPosition.findIndex((o) => o.cle === c);
      return optionsParPosition[rang]?.cle === "Commun" && supportIndividuel(p) ? A_ATTRIBUER : rang;
    };
    const rangs = parFoyer ? [...ordreColonnesMontants, ENFANTS, A_ATTRIBUER, -1] : [0];
    type Versements = {
      cle: string; nom: string; position: "personne1" | "personne2" | null;
      sousLaCase: { texte: string; detail: string } | null; mention: string | null;
    };
    return rangs.flatMap((rang): Versements[] => {
      const versements = versementsProgrammes(data.placementsFinanciers.filter((p) => rangDe(p) === rang), parseNum);
      const nom = !parFoyer ? "" : rang >= 0 ? optionsParPosition[rang]?.libelle ?? ""
        : rang === ENFANTS ? LIBELLE_ENFANTS : rang === A_ATTRIBUER ? COMMUN_A_ATTRIBUER : NON_ATTRIBUE;
      /* La part d'une personne se dit sous
         SA case de capacité (« dont X €/mois déjà en place ») ; le reste (ancienne
         case commune, enfants, à attribuer, non attribué) garde sa ligne. */
      const position = rang === 0 ? "personne1" as const : rang === 1 ? "personne2" as const : null;
      const sousLaCase = position && dejaEnPlaceSousLaCase(versements);
      if (sousLaCase) return [{ cle: String(rang), position, sousLaCase, nom, mention: null }];
      const mention = mentionVersementsEnPlace(versements);
      return mention ? [{ cle: String(rang), position: null, sousLaCase: null, nom, mention }] : [];
    });
  })();
  /* La seconde personne compte quand elle se saisit SUR CETTE FICHE (le
     volet « Conjoint ») ; un conjoint qui a sa propre fiche s'y complète. */
  const secondePersonneIci = !conjointFoyer && (deuxPersonnes || conjointActuelAttendu);
  /* Sur l'écran du foyer, la seconde personne est l'autre membre, lu sur SA
     ligne (son onglet d'état civil) ; tant qu'elle n'est pas lue, ses champs
     comptent vides : l'envoi reste bloqué plutôt que d'ouvrir trop tôt. */
  const secondePersonne = autreMembre
    ? (propreAutre.data ? etatCivilServi(propreAutre.data) : defaultPersonne)
    : secondePersonneIci ? data.personne2 : undefined;
  const completude = completudeBilan({
    personne: data.personne1, adresse: { adresse: data.adresse, codePostal: data.codePostal, ville: data.ville },
    personne2: secondePersonne,
    situationMatrimoniale: data.situationMatrimoniale, regimeMatrimonial: data.regimeMatrimonial,
    nbBiens: data.biensImmobiliers.length,
    nbPlacementsInvestis: data.placementsFinanciers.filter((p) => blocDuPlacement(p) === "investie").length,
    nbEpargneRetraite: data.placementsFinanciers.filter((p) => blocDuPlacement(p) === "retraite").length,
    /* Les titres détenus (part > 0), comme la case « Aucun » du bloc : une société
       à 0 % ne valide pas le bloc et n'en retire pas la case. */
    nbSocietes: titresDeSocietes.length + data.titresAttribues.filter((t) => parseNum(t.valeur) > 0).length,
    /* La TMI saisie. */
    tmi: tmiSaisie,
    /* Plus d'impôt calculé ; seul l'impôt saisi (ou validé
       depuis l'avis) rend le champ complet. */
    impotRevenu: montantRenseigne(data, "impotRevenu") ? data.impotRevenu : "",
    /* « 0 » est une réponse, comme l'impôt : un retraité sans capacité d'épargne atteint les 100 %. */
    capaciteEpargne: capaciteFoyer.total !== null,
    nbObjectifs: data.objectifs.filter((o) => o.libelle.trim() !== "").length,
    blocsSansObjet: data.blocsSansObjet ?? [],
  });
  /* Un clic sur un champ manquant bascule sur son étiquette (et, pour
     l'état civil, sur l'onglet de la personne dont le champ manque) ; le champ
     est rejoint au rendu suivant. */
  const allerAuChampManquant = (manquant: ChampManquant) => {
    const section = Object.entries(SECTION_DU_MENU).find(([, rubrique]) => rubrique === manquant.section)?.[0];
    if (!section) return;
    if (manquant.section === "etat-civil") {
      const seconde = estCleSecondePersonne(manquant.cle);
      setOngletPersonne(seconde ? "p2" : "p1");
      // Écran du foyer : la seconde personne est l'autre membre que le porteur.
      /* La situation et le régime sont dans l'onglet de chaque
         personne ; l'onglet ouvert les montre, il ne change pas. */
      if (ongletsDuFoyer && !CHAMPS_DU_FOYER.has(manquant.cle)) {
        setOngletMembre(membresDesOnglets.find((m) => (m.personne_id === idFiche) !== seconde)?.personne_id ?? null);
      }
    }
    allerASection(section as Section);
    setChampVise(manquant.cle);
  };
  /** Les blocs d'actifs restés vides. Plus de
   *  case « Aucun » ni de bouton ; `blocsSansObjet` reste
   *  stocké, sans effet. */
  const blocVide = (bloc: BlocPlacement) => data.placementsFinanciers.every((p) => blocDuPlacement(p) !== bloc);
  const blocsPatrimoineVides = ([
    ["immobilier", data.biensImmobiliers.length === 0],
    ["disponibilites", blocVide("disponibilites") && sommeDesCases(data, "liquidites") === 0],
    ["placementsInvestis", blocVide("investie")],
    ["epargneRetraite", blocVide("retraite")],
    ["placementsAlternatifs", blocVide("alternatifs")],
    ["titresSocietes", titresDeSocietes.length === 0 && data.titresAttribues.length === 0],
  ] as const).filter(([, vide]) => vide).map(([bloc]) => bloc as string);
  /** Un bloc d'actifs resté
   *  vide vaut « rien à déclarer », sans clic ; il le dit, en gris, et la
   *  complétude ne le réclame plus. Plus de bouton « Rien d'autre à déclarer ». */
  const rienADeclarer = (bloc: string) => blocsPatrimoineVides.includes(bloc) && (
    /* L'état vide commun de la fiche, avec son texte propre. */
    <EtatVide texte="Rien à déclarer" testId="rien-a-declarer" />
  );
  /** Le détenteur d'un livret, pour le comparer. Fiche seule : la
   *  personne, même en « Commun » ; couple : `null` pour un ancien commun. */
  const detenteurDuLivret = (ligne: PlacementFinancier): string | null => {
    const c = cible(ligne.attribution);
    if (c === null) return null;
    if (estAttributionEnfant(c)) return c;
    // Une ligne `personne2` restée d'un ancien couple ne se compare pas.
    if (!deuxPersonnes) return c === "personne2" ? null : "personne1";
    return c === "Commun" ? null : c;
  };
  const alerteLivret = (rang: number): string | null => {
    const type = livretEnDouble(data.placementsFinanciers, rang, detenteurDuLivret);
    if (type === null) return null;
    const qui = detenteurDuLivret(data.placementsFinanciers[rang]) as CibleAttribution;
    // Fiche seule : le prénom de la personne, quelle que soit la clé stockée.
    const nom = !deuxPersonnes && !estAttributionEnfant(qui)
      ? options.find((o) => o.cle !== "Commun")?.libelle ?? NON_ATTRIBUE : libelleDeLaCible(qui);
    return `${nom} a déjà un ${type}.`;
  };
  const proprietesPlacements = (bloc: BlocPlacement) => ({
    bloc,
    alerte: alerteLivret,
    placements: data.placementsFinanciers,
    ouvert: placementOuvert,
    enNombre: parseNum,
    classeLigne: (ligne: PlacementFinancier) => attenuer(ligne.attribution),
    detenteur: (ligne: PlacementFinancier, rang: number) => choixDetenteur(
      ligne.attribution, { famille: "placement", type: ligne.type, bloc: ligne.bloc },
      (v) => updatePlacement(rang, "attribution" as keyof LignePlacement, v),
    ),
    etiquette: (ligne: PlacementFinancier) => etiquetteDe(ligne.attribution),
    surOuvrir: (rang: number) => setPlacementOuvert({ rang, neuf: false, avant: dataRef.current.placementsFinanciers[rang] }),
    surFermer: fermerPlacement,
    surMaj: updatePlacement,
    surDupliquer: duplicatePlacement,
    surSupprimer: removePlacement,
    surAjouter: () => addPlacement(bloc),
    lectureSeule: !ecritureDossier,
  });
  /* LES SOCIÉTÉS DU FOYER, TOUTES : une seule liste dans
     « Patrimoine professionnel », chacune avec sa
     pastille.  */
  const blocSocietes = () => {
    return (
      <div className="space-y-3">
        <BandeauAnnulation annulation={annulation} zone="societes" />
        <SocietesRattachees
          societes={data.societes}
          rangs={data.societes.map((_, rang) => rang)}
          nomDirect={(societe) => racineDe(societe).libelle}
          cheminFicheDe={(societe) => {
            if (societe.societeFicheId) return lienSociete(societe.societeFicheId);
            const fiche = ficheDeLaSociete(societe);
            return fiche ? lienSociete(fiche.id) : null;
          }}
          creationEnCours={creationSociete !== null}
          onRemplacer={remplacerSociete}
          onCreer={(nom) => creerSocieteRattachee(nom, cleP1)}
          personneId={idFiche}
          onRattacher={rattacherSocieteExistante}
          onOuvrir={(rang) => void ouvrirFicheSociete(rang)}
          onRetirer={removeSociete}
          pastille={(rang, societe) => (
            <AttributionBadge
              onChange={(v) => remplacerSociete(rang, { ...societe, attribution: v })}
              deuxPersonnes={deuxPersonnes} enCouple={estMarie} options={options} cible={cible(societe.attribution)}
            />
          )}
          /* QUI TOUCHE LA RÉMUNÉRATION : distinct de la pastille, qui dit qui
             détient les parts. */
          complement={deuxPersonnes ? (rang, societe) => (
            <Field label="Rémunération versée à">
              <Select
                value={societe.dirigeantTitulaire || "attribution"}
                onValueChange={(v) => remplacerSociete(rang, { ...societe, dirigeantTitulaire: v === "attribution" ? "" : v })}
              >
                <SelectTrigger className="h-9 text-sm" aria-label={`Rémunération de ${societe.nom || `la société ${rang + 1}`} versée à`}><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="attribution">Comme la détention</SelectItem>
                  <SelectItem value="personne1">{p1Label}</SelectItem>
                  <SelectItem value="personne2">{p2Label}</SelectItem>
                </SelectContent>
              </Select>
            </Field>
          ) : undefined}
          details={(rang, societe) => (
            <AuditSociete
              societe={societe} toujoursOuvert={!ecritureDossier}
              onChange={(corrigee) => remplacerSociete(rang, corrigee)}
            />
          )}
        />
      </div>
    );
  };

  /* LA SITUATION FAMILIALE
     appartient au foyer et se lit dans la fiche de CHAQUE personne, juste
     après son identité, dans cet ordre : situation, date de l'union, régime,
     parts et personnes à charge (calculés). Une seule donnée (le bilan du
     foyer), modifiable des deux côtés. Plus d'onglet « Foyer » ni de carte du
     conjoint (« Ouvrir la fiche ») : l'onglet du conjoint en tient lieu.
     `avecConjointASaisir` : la cellule du conjoint qui n'a pas encore sa fiche
     (nom, prénom, naissance) et les gestes du foyer (créer sa fiche, rattacher
     un contact, choisir le bilan) ; faux dans l'onglet de la seconde personne
     saisie sur la fiche, qui EST ce conjoint. Le conjoint précédent (divorcé,
     veuf) est une donnée du foyer : il se lit des deux côtés. */
  const blocSituationFamiliale = (avecConjointASaisir: boolean): ReactNode => (
    <div className="pt-2 border-t" data-testid="situation-familiale">
      <p className="typo-section-title mb-3">Situation familiale</p>
      <div className="space-y-4">
        <FieldRow>
          <Field label="Situation matrimoniale" champ="situationMatrimoniale">
            <Select value={data.situationMatrimoniale} onValueChange={(v) => {
              set("situationMatrimoniale", v as SituationMatrimoniale);
              if (!SITUATIONS_AVEC_REGIME.has(v as SituationMatrimoniale)) set("regimeMatrimonial", "");
            }}>
              {/* Vide tant que rien n'est choisi. */}
              <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
              <SelectContent>
                {situationsProposees(data.situationMatrimoniale).map((s) => (
                  <SelectItem key={s} value={s}>{s}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          {/* La date de l'union suit la situation, sur la
              ligne du foyer (elle vivait dans la carte du conjoint). */}
          {cellule && (
            <Field label={cellule.date} note={noteDateNaissance(data.dateUnion)}>
              <ChampDate value={data.dateUnion} onChange={(v) => set("dateUnion", v)} className="h-9" />
            </Field>
          )}
          {/* Le régime suit la situation. Une
              situation vide reste ouverte : la fiche d'un conjoint
              qu'on vient de créer n'en porte pas encore. */}
          {SITUATIONS_AVEC_REGIME.has(data.situationMatrimoniale) && (
            <Field label="Régime matrimonial" note={noteRegime(data.situationMatrimoniale, data.regimeMatrimonial)} champ="regimeMatrimonial">
              <Select value={data.regimeMatrimonial} onValueChange={(v) => set("regimeMatrimonial", v as RegimeMatrimonial)}>
                {/* Le libellé seul dans le champ fermé : sans enfant
                    explicite, Radix y recopie l'item entier, aide
                    comprise (patron de `SelecteurSignataire`). */}
                <SelectTrigger className="h-9 text-sm"><SelectValue>{data.regimeMatrimonial || undefined}</SelectValue></SelectTrigger>
                <SelectContent>
                  {regimesProposes(data.situationMatrimoniale, data.regimeMatrimonial).map((r) => (
                    <SelectItem key={r.libelle} value={r.libelle}>
                      {r.libelle}
                      {r.aide && <span className="ml-2 text-xs text-muted-foreground">{r.aide}</span>}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          )}
          <Field label="Nombre de parts (calculé)">
            <p className="flex h-9 items-center text-sm font-medium tabular-nums" data-testid="parts-calculees">{formaterParts(partsDeLEtatCivil)}</p>
          </Field>
          <Field label="Personnes à charge (calculé)">
            <p className="flex h-9 items-center text-sm font-medium tabular-nums">
              {data.enfants.length > 0 ? nombrePersonnesACharge(data.enfants) : (data.personnesACharge || "0")}
            </p>
          </Field>
          {!estMarie && data.enfants.some((e) => e.aCharge) && (
            <label className="flex items-center gap-1.5 text-sm">
              <Checkbox checked={data.parentIsole ?? false} onCheckedChange={(v) => set("parentIsole", !!v)} aria-label="Parent isolé" />
              Parent isolé
            </label>
          )}
        </FieldRow>

        {/* LA CELLULE VIVANTE : tout sauf célibataire
            ouvre la cellule du conjoint (nom, prénom, date de naissance). Le
            conjoint ACTUEL est celui de l'onglet de la seconde personne : une
            seule donnée, deux endroits ; une fois sa fiche créée ou rattachée,
            son onglet fait foi et la cellule s'efface. Le conjoint
            PRÉCÉDENT (divorcé, veuf) s'écrit à part. Rien ne bloque
            l'enregistrement. */}
        {cellule && (cellule.precedent || (avecConjointASaisir && !conjointFoyer)) && (
          <div className="space-y-3 rounded-md border bg-muted/20 p-3">
            <p className="text-xs font-medium text-muted-foreground">{cellule.titre}</p>
            <FieldRow>
              {cellule.precedent ? (
                <>
                  <Field label="Nom"><Input value={data.ancienConjointNom} onChange={(e) => set("ancienConjointNom", e.target.value)} className="h-9 uppercase" /></Field>
                  <Field label="Prénom"><Input value={data.ancienConjointPrenom} onChange={(e) => set("ancienConjointPrenom", e.target.value)} className="h-9" /></Field>
                  <Field label="Date de naissance" note={noteDateNaissance(data.ancienConjointDateNaissance)}><ChampDate value={data.ancienConjointDateNaissance} onChange={(v) => set("ancienConjointDateNaissance", v)} className="h-9" /></Field>
                </>
              ) : (
                <>
                  <Field label="Nom" note={data.personne2.nom.trim() === "" ? "À renseigner" : undefined}><Input value={data.personne2.nom} onChange={(e) => setP2("nom", e.target.value)} onBlur={(e) => setP2("nom", nomFamille(e.target.value))} aria-label="Nom du conjoint" className="h-9" /></Field>
                  <Field label="Prénom" note={data.personne2.prenom.trim() === "" ? "À renseigner" : undefined}><Input value={data.personne2.prenom} onChange={(e) => setP2("prenom", e.target.value)} onBlur={(e) => setP2("prenom", prenomAffiche(e.target.value))} aria-label="Prénom du conjoint" className="h-9" /></Field>
                  <Field label="Date de naissance" note={data.personne2.dateNaissance.trim() === "" ? "À renseigner" : noteDateNaissance(data.personne2.dateNaissance)}><ChampDate value={data.personne2.dateNaissance} onChange={(v) => setP2("dateNaissance", v)} aria-label="Date de naissance du conjoint" className="h-9" /></Field>
                </>
              )}
            </FieldRow>
          </div>
        )}

        {/* Le foyer : associer une personne DÉJÀ dans la base
            ou créer la fiche du conjoint. La fiche naît de la cellule de l'union
            ci-dessus (nom, prénom, date de naissance, et l'e-mail et le
            téléphone de l'onglet du conjoint) par la route de création du
            foyer ; elle entre alors au foyer et son onglet apparaît. Sur
            l'écran du foyer, le conjoint a son onglet : le bloc ne le répète
            pas (« Séparer le foyer » est dans le menu « … »). */}
        {avecConjointASaisir && (
          <FoyerSituationFamiliale
            personneId={id!}
            /* Union en cours sur l'écran du foyer : le conjoint a son onglet.
               Hors union, la liste des membres (qui porte le bilan, retrait)
               reste lisible, comme dans l'ancien onglet « Foyer ». */
            conjointEnOnglet={Boolean(ongletsDuFoyer && cellule && !cellule.precedent)}
            conjoint={conjointActuelAttendu && !conjointFoyer ? {
              civilite: data.personne2.civilite, nom: data.personne2.nom, prenom: data.personne2.prenom,
              dateNaissance: data.personne2.dateNaissance,
              email: data.personne2.email, telephone: data.personne2.telephone,
            } : null}
          />
        )}
        {/* Plus de bloc « Donations réalisées » ; le
            CGP les note dans les Notes du Journal. Les lignes anciennes
            restent stockées (`donations`) et le bilan imprimé les lit encore. */}
      </div>
    </div>
  );

  /* LES PERSONNES RATTACHÉES : prénom, date de
     naissance, âge calculé, lien, filiation, à charge, garde
     alternée, handicap (abattement spécifique en donation et succession).
     Tout en bas de la fiche de chaque personne, une
     ligne par personne, sans fiche détaillée ; « Ajouter » et non « Ajouter
     un enfant » (un ascendant ou une autre personne peut être rattaché).
     Le bouton plein, l'ajout se voit. */
  const blocPersonnesRattachees = (): ReactNode => (
    <div className="pt-2 border-t" data-testid="personnes-rattachees">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="typo-section-title">Enfants et personnes rattachées au foyer</p>
        <Button size="sm" className="h-8 text-xs" onClick={addEnfant} aria-label="Ajouter à Enfants et personnes rattachées au foyer">
          <Plus className="h-3.5 w-3.5 mr-1" />Ajouter
        </Button>
      </div>
      {data.enfants.length > 0 && (
        <div className="space-y-2">
          {data.enfants.map((enfant, i) => {
            const noteAnnee = noteAnneeEnfant(enfant.anneeNaissance);
            const age = ageDepuis(enfant.anneeNaissance);
            const lien = enfant.lien ?? "enfant";
            return (
              <div key={i} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2 p-2 rounded-md border bg-background">
                  <Input value={enfant.prenom} onChange={(e) => updateEnfant(i, "prenom", e.target.value)} placeholder="Prénom" aria-label={`Prénom de la personne ${i + 1}`} className="h-8 text-sm min-w-32 flex-1" />
                  <ChampDate value={enfant.anneeNaissance} onChange={(v) => updateEnfant(i, "anneeNaissance", v)} onBlur={() => setDatesEnfantsQuittees((s) => new Set(s).add(i))} title="Date de naissance" aria-label={`Date de naissance de la personne ${i + 1}`} className="h-8 text-sm w-32" />
                  <span className="w-10 text-xs tabular-nums text-muted-foreground">{age === null ? "" : `${age}\u00a0ans`}</span>
                  <Select value={lien} onValueChange={(v) => updateEnfant(i, "lien", v)}>
                    <SelectTrigger className="h-8 w-24 text-sm" aria-label={`Lien de la personne ${i + 1}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="enfant">Enfant</SelectItem>
                      <SelectItem value="autre">Autre</SelectItem>
                    </SelectContent>
                  </Select>
                  {/* Le menu reste vide ; son nom est écrit devant, comme « À charge ». */}
                  {lien === "enfant" && (
                    <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      Filiation
                      <Select value={enfant.filiation ?? ""} onValueChange={(v) => updateEnfant(i, "filiation", v)}>
                        <SelectTrigger className="h-8 w-40 text-sm text-foreground" aria-label={`Filiation de la personne ${i + 1}`}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="commun">Enfant commun</SelectItem>
                          <SelectItem value="precedente_union">Précédente union</SelectItem>
                        </SelectContent>
                      </Select>
                    </label>
                  )}
                  {/* « À charge » en premier, avant
                      « Garde alternée » et « Handicap ». */}
                  <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Checkbox checked={enfant.aCharge} onCheckedChange={(v) => updateEnfant(i, "aCharge", !!v)} aria-label={`Personne ${i + 1} à charge`} />
                    À charge
                  </label>
                  {lien === "enfant" && (
                    <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <Checkbox checked={enfant.gardeAlternee ?? false} onCheckedChange={(v) => updateEnfant(i, "gardeAlternee", !!v)} aria-label={`Personne ${i + 1} en garde alternée`} />
                      Garde alternée
                    </label>
                  )}
                  <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Checkbox checked={enfant.handicap ?? false} onCheckedChange={(v) => updateEnfant(i, "handicap", !!v)} aria-label={`Personne ${i + 1} en situation de handicap`} />
                    Handicap
                  </label>
                  <CorbeilleConfirmee libelle={`Supprimer ${enfant.prenom || `la personne ${i + 1}`}`} question="Supprimer cette personne ?" surConfirmer={() => removeEnfant(i)} />
                </div>
                {/* Une année seule d'une fiche d'avant se signale d'emblée ; une saisie en cours, une fois le champ quitté. */}
                {noteAnnee && (datesEnfantsQuittees.has(i) || /^\d{4}$/.test(enfant.anneeNaissance.trim())) && (
                  <p role="status" className="typo-erreur-champ">{noteAnnee}</p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  // `foyerQ.isPending` : la fiche attend le foyer pour savoir sur qui se
  // lire, elle n'est pas encore partie (`isLoading` reste faux).
  if (ficheQ.isLoading || (!!id && foyerQ.isPending)) {
    /* Sans tuiles : la fiche chargée n'en a pas. */
    return <SqueletteFiche tuiles={false} />;
  }
  if (ficheQ.isError) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-24 text-center">
        <p className="text-sm text-muted-foreground">{messageErreur(ficheQ.error, "Erreur lors du chargement de la fiche.")}</p>
        {/* RÉESSAYER À CÔTÉ DE LA SORTIE : une
            panne passagère ne laissait que le retour, et il fallait rouvrir
            la fiche depuis la liste pour retenter. */}
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button size="sm" onClick={() => void ficheQ.refetch()}>Réessayer</Button>
          <Button variant="outline" size="sm" onClick={revenir}>{libelleRetour}</Button>
        </div>
      </div>
    );
  }
  /* UNE SOCIÉTÉ A SA FICHE : ouverte
     ici par un ancien lien, elle montrait état civil, parts et régime
     matrimonial. Elle rejoint sa fiche société, provenance comprise. */
  if (ficheQ.data?.personne.nature === "morale" && id) {
    return <Navigate to={`${cheminSociete(id)}${suffixeProvenance(location.search)}`} replace />;
  }

  return (
    <GesteFoyerContext.Provider value={degelerSurGesteFoyer}>
    <EcritureDuDossier.Provider value={ecritureDossier}>
    <FournisseurPresentation actif={presentation}>
    {/* Sur `lg`, une grille : le bandeau pleine largeur, puis le menu à
        gauche du contenu (détail dans `MenuFiche`). */}
    <div ref={fondreApresSquelette} className={GRILLE_FICHE}>
      {/* CE QUI N'A PAS PU SE FAIRE SUR CETTE FICHE. En tête et
          non dans une section : ces cinq refus portent sur la fiche entière,
          son enregistrement automatique, l'ouverture d'une fiche société, sa
          suppression. Le plus grave est le premier : la saisie continue de
          se remplir alors que plus rien ne part au serveur. */}
      <CompteRendu valeur={compteRendu} className="mb-3" />
      {/* Header. Trois étages, pour ne pas tout compacter à gauche :
          retour ; nom + statut à gauche et actions calées à droite sur la
          même ligne ; puis les rattachements (conseiller, foyer, sociétés)
          en UNE rangée sous un filet, au lieu de quatre lignes empilées.
          Les actions tombaient au milieu parce que l'indicateur
          d'enregistrement, vide mais large de 11rem, fermait la rangée à
          droite : il passe devant les boutons, aligné à droite.
          Marge doublée sous l'en-tête : le bandeau et
          la partie Activité / contenu se lisent comme deux zones. Le
          bandeau prend toute la largeur et un
          filet le ferme (`BANDEAU_FICHE`). */}
      <header className={BANDEAU_FICHE}>
      {/* Sortie nommée, en clair au-dessus du titre. */}
      <Button
        variant="ghost"
        size="sm"
        onClick={revenir}
        aria-label={libelleRetour}
        className="-ml-2 mb-1 h-8 gap-1.5 text-xs text-muted-foreground"
      >
        <ArrowLeft className="h-4 w-4" />
        {libelleRetour}
      </Button>
        {/* `min-w-0` SUR LES DEUX NIVEAUX, et c'est indispensable : un item flex ne descend pas sous la taille de son
            contenu sans lui, et `break-words` ne s'applique alors jamais. Le
            défaut ne se voit qu'avec un nom INSÉCABLE : un nom long à espaces
            se replie déjà tout seul. Mesuré à 1440 px sur un nom de 270
            caractères sans espace : la rangée faisait 4435 px pour 1332
            disponibles, et le titre sortait à 4519 px d'un viewport de 1440,
            masquant tout ce qui est à sa droite. */}
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
          {/* Le nom d'abord, les actions passent dessous s'il ne tient pas (`lib/entete-fiche`). */}
          <div className={TITRE_ENTETE_FICHE}>
            <h1 className="typo-page-title min-w-0 break-words">
              {displayName}
            </h1>
            {/* PROSPECT OU CLIENT, À CÔTÉ DU NOM (en pastille) : la
                fiche société le disait (« Client · SAS »), la fiche personne
                non ; or c'est ce statut qui décide des onglets offerts
                (Retraite notamment). Même idiome que la
                fiche société. */}
            {/* Plus de statut ni d'étape sous
                le nom, le bilan se partage à l'écran avec le client. Ils restent
                dans la liste des clients, Rendez-vous et Journal. Étendu à la
                personne seule : sa pastille et son badge
                « étape · RDV » sont retirés aussi, pas seulement en présentation. */}
          </div>
          <div className={ACTIONS_ENTETE_FICHE}>
          {/* Plus de bouton Enregistrer :
              la fiche s'enregistre toute seule, l'indicateur dit où elle en
              est. Visible sur TOUS les onglets : un
              enregistrement en attente ou en échec concerne la fiche, pas
              l'onglet depuis lequel on la regarde ; conditionné à la
              section, il disparaissait au premier changement d'onglet en
              pleine panne. aria-live : un lecteur d'écran entend les
              transitions.
              SA PLACE EST GARDÉE AU REPOS : monté et
              démonté à chaque frappe, il poussait les boutons de l'en-tête
              d'une quarantaine de pixels, deux fois par enregistrement. Vide,
              il occupe la même largeur ; et la région vivante existe avant sa
              première phrase, condition pour qu'elle soit annoncée. */}
          <IndicateurEnregistrement etat={etatSauvegarde} />
          {/* Un seul interrupteur, en haut de la fiche. */}
          <BoutonPresentation actif={presentation} surBasculer={basculerPresentation} />
          {/* « Séparer le foyer » est passé dans le menu « … ». */}
          {/* PLUS DE BOUTONS « BUSINESS » NI « SUPPORTS » EN TÊTE :
              la fiche sert à l'étude, au KYC et à l'historique ; les actions
              commerciales se font dans le pipe, où le déplacement vers R1 ou
              R2 ouvre la création du business. */}
          {/* Le geste qui fait d'un lead un prospect. Statut interne :
              rien en « Présentation client ». */}
          {ecritureDossier && !presentation && estUnLead && ficheQ.data && !ongletsDuFoyer && (
            <PasserEnProspect
              lead={{
                id: id!, prenom: ficheQ.data.personne.prenom, nom: ficheQ.data.personne.nom,
                telephone: ficheQ.data.personne.telephone, email: ficheQ.data.personne.email,
                conseiller_id: ficheQ.data.personne.conseiller_id ?? null, conseiller_nom: null,
              }}
            />
          )}
          {/* UNE FICHE CRÉÉE PAR ERREUR SE SUPPRIME, physique comprise.
              Elle ne se supprimait que pour
              les sociétés, au motif qu'une fiche physique porte un
              historique : vrai d'un client, faux d'un lead saisi deux fois
              ou d'un prospect créé sur un mauvais nom, qui restaient à vie.

              LE BOUTON NE DEVINE RIEN. Le serveur refuse dès que la fiche
              porte une trace opposable, dirige une société ou porte le
              bilan d'un foyer ; c'est lui qui explique, et son message
              remonte tel quel. Un bouton qui essaierait de prédire le refus
              se tromperait, et cacherait le geste quand il est permis.
              La CAPACITÉ, elle, ne se devine pas : `/moi` la sert. */}
          {/* Sur l'écran du foyer, « Passer en prospect » quitte
              l'onglet du lead pour l'en-tête, nommé par son prénom. */}
          {ecritureDossier && !presentation && ongletsDuFoyer && membresDesOnglets
            .filter((m) => statutDuMembre(m.personne_id) === "lead")
            .map((m) => (
              <PasserEnProspectDuMembre key={m.personne_id} membre={m} personne={m.personne_id === idFiche ? ficheQ.data?.personne : undefined} />
            ))}
          {/* LE MENU « … » : séparer le
              foyer, changer de conseiller, supprimer. Interne : rien en
              « Présentation client ».
              Supprimer : LE MENU NE DEVINE RIEN. Le serveur
              refuse dès que la fiche porte une trace opposable, dirige une
              société ou porte le bilan d'un foyer ; c'est lui qui explique,
              et son message remonte tel quel. La CAPACITÉ, elle, ne se
              devine pas : `/moi` la sert. */}
          {id && !presentation && (
            <MenuActionsFiche
              membres={(ongletsDuFoyer ? membresDesOnglets : membresDesSections).map((m) => ({
                personneId: m.personne_id,
                prenom: ongletsDuFoyer ? prenomAffiche(m.prenom) || nomFamille(m.nom) : null,
                conseillerConnu: m.personne_id === idFiche ? ficheQ.data?.personne.conseiller_id ?? null : undefined,
              }))}
              separerDepuis={ecritureDossier && ongletsDuFoyer ? id : null}
              suppressions={!ecritureDossier ? [] : ongletsDuFoyer
                ? membresDesOnglets.map((m) => ({
                  personneId: m.personne_id,
                  libelle: `Supprimer ${prenomAffiche(m.prenom) || nomFamille(m.nom)}`,
                  nom: nomComplet(m.prenom, m.nom),
                  note: "Le foyer est d'abord séparé : l'autre membre garde ses éléments du bilan et les éléments communs.",
                }))
                : [{
                  personneId: id,
                  libelle: "Supprimer la fiche",
                  /* LA SEULE FICHE QUI PART : le titre
                     nommait le couple, alors que le conjoint garde sa fiche. */
                  nom: nomAffiche(data, false),
                }]}
              /* Celui de l'URL : retour d'où l'on vient ; l'autre
                 membre : la fiche se relit sur une personne seule. */
              surSupprimer={supprimerMembre}
            />
          )}
          </div>
        </div>
        {/* Les rattachements, en une rangée de trois blocs : conseiller,
            foyer, sociétés. Un bloc sans donnée ne rend rien (`empty:hidden`
            pour celui des sociétés). Le trait vertical entre deux blocs ne
            vient qu'à partir de 1280 px, où le bloc des sociétés prend le
            reste de la ligne (`xl:flex-1`) et replie ses pilules en lui-même :
            aucun bloc ne passe à la ligne, donc aucun trait en début de
            ligne. En dessous, un simple écart. */}
        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-3 empty:hidden xl:gap-x-0 xl:[&>*+*]:border-l xl:[&>*+*]:border-border/60 xl:[&>*+*]:pl-6 xl:[&>*]:pr-6">
        {/* L'affectation se change pour TOUT statut,
            depuis le menu « … » de l'en-tête, comme sur l'écran du foyer. */}
        {/* Deux fiches, jamais une
            fusion, mais une bascule facile de l'une à l'autre. En tête
            de fiche pour rester atteignable depuis toutes les sections,
            pas seulement depuis « Situation familiale ». Muette sans
            foyer. */}
        {!ongletsDuFoyer && (
          <BasculeFoyerEntete
            personneId={id!}
            section={activeSection}
            onChoisirLeBilan={() => allerASection("bilan-etat-civil")}
          />
        )}
        {/* LES SOCIÉTÉS, À CÔTÉ DU FOYER : comme on clique sur la fiche de
            l'autre personne du foyer, on clique sur les fiches des
            sociétés, tout en haut, puis on revient à sa fiche personnelle.

            En tête et non dans l'onglet Patrimoine professionnel : c'est
            une bascule entre fiches, elle doit rester atteignable depuis
            toutes les sections. Muette tant qu'aucune société n'a de
            fiche : une ligne du bilan n'en est pas une. */}
        {/* UNE RANGÉE, pas des pilules posées dans le flux du bloc : avec
            8 px entre deux pilules, pour un gabarit de 32 px de haut et
            12 px de rembourrage, les deux se lisaient comme un seul
            bloc. La rangée porte `flex-wrap` et un `gap` qui vaut pour
            toute la rangée plutôt qu'une marge à répéter sur chaque
            pilule. Elle partage un bloc avec les
            pilules de bénéficiaire effectif, troisième bloc de la rangée
            des rattachements. */}
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-3 empty:hidden xl:flex-1">
        {(societesLiees.data ?? []).length > 0 && (
          <div className="flex flex-wrap items-center gap-3">
            {(societesLiees.data ?? []).map((societe) => (
              <Button
                key={societe.id}
                variant="outline"
                size="sm"
                className="h-8 max-w-full gap-1.5 text-xs"
                title={societe.nom}
                onClick={() => navigate(lienSociete(societe.id))}
              >
                {/* L'icône et le nom, plus de « Société 1 ». */}
                <Building2 className="h-3.5 w-3.5" />
                <span className="min-w-0 truncate font-medium">{societe.nom}</span>
              </Button>
            ))}
          </div>
        )}
        {/* L'AUTRE lien vers une société : celui-ci
            n'est pas la direction mais la conformité. Deux rangées et
            non une seule : les confondre ferait lire un bénéficiaire
            effectif comme un dirigeant.

            Le dirigeant naît bénéficiaire effectif de sa société par
            construction : sans filtre, elle apparaît dans
            les deux rangées. `idsSocietesDirigees` retire de celle-ci
            ce que la rangée du dessus montre déjà. */}
        {/* Une rangée par membre sur l'écran du foyer : chacun est
            bénéficiaire effectif pour lui-même, et la pilule le nomme. */}
        {membresDesSections.map((membre) => (
          <PilulesSocietesBeneficiaire
            key={membre.personne_id}
            personneId={membre.personne_id}
            prenom={ongletsDuFoyer ? prenomAffiche(membre.prenom) || nomFamille(membre.nom) : undefined}
            idsSocietesDirigees={(societesLiees.data ?? []).map((s) => s.id)}
            onOuvrir={(societeId) => navigate(lienSociete(societeId))}
          />
        ))}
        </div>
        </div>
      </header>

      {/* Layout: Sidebar + Content. En colonne sous lg : le sélecteur de
          section mobile (lg:hidden, pleine largeur) et le contenu doivent
          s'empiler, pas se partager la ligne (sinon le contenu
          est écrasé à 2 px en 375 px). */}
      <div className={RANGEE_FICHE}>
        {/* Le menu vit dans `MenuFiche` : la fiche
            société porte le même, et deux copies auraient divergé. Les deux
            pastilles restent ICI, elles tiennent à des requêtes de cette
            fiche.
            LE MENU RESTE À L'ÉCRAN : collé dans le
            cadre qui défile, sous le bandeau ; plus haut que l'écran, il
            colle par le bas, Drive en vue. `MenuFiche`
            porte sa colonne et son collage. */}
        <MenuFiche
          sections={sectionsVisibles}
          active={activeSection}
          onChange={(section) => {
            /* L'étiquette « État civil & Famille »
               ouvre toujours la fiche de la personne référente (la première du
               foyer, la fiche chargée hors foyer). */
            if (section === "bilan-etat-civil") {
              setOngletMembre(null);
              setOngletPersonne("p1");
            }
            allerASection(section);
          }}
          /* La complétude du bilan dans le menu de gauche,
             en indicateur circulaire, à la taille de la pastille de l'en-tête. */
          enteteDeGroupe={(groupe) =>
            /* La complétude est interne, rien en « Présentation client ». */
            groupe === "Bilan patrimonial" && !presentation ? (
              /* Au clic, le pourcentage par rubrique et ce qui manque.
                 C'est le SEUL endroit de la
                 complétude, la pastille de l'en-tête est retirée. */
              <Popover open={detailMenuOuvert} onOpenChange={setDetailMenuOuvert}>
                <PopoverTrigger asChild>
                  <button
                    type="button" className="flex items-center rounded-full"
                    title="Voir ce qui manque" data-testid="completude-menu"
                    aria-label={`Bilan complété à ${completude.global} %, voir ce qui manque`}
                  >
                    <IndicateurCirculaire pct={completude.global} />
                  </button>
                </PopoverTrigger>
                <PopoverContent className="w-80 text-sm" align="start" side="right" onCloseAutoFocus={(e) => {
                  if (champChoisiDuMenu.current) e.preventDefault();
                  champChoisiDuMenu.current = false;
                }}>
                  {/* Chaque champ manquant mène à lui. */}
                  <DetailCompletude
                    completude={completude}
                    surChoisir={(m) => {
                      champChoisiDuMenu.current = true;
                      setDetailMenuOuvert(false);
                      allerAuChampManquant(m);
                    }}
                  />
                </PopoverContent>
              </Popover>
            ) : null
          }
          badge={(id) => {
            /* Le pourcentage de chaque rubrique du bilan encore incomplète. */
            const rubrique = SECTION_DU_MENU[id];
            return rubrique && !presentation && completude.parSection[rubrique] < 100 ? (
              <span
                className="ml-auto shrink-0 text-xs tabular-nums text-muted-foreground"
                data-testid={`completude-${rubrique}`}
              >
                {completude.parSection[rubrique]}&nbsp;%
              </span>
            ) : id === "lien-depot" && nbPiecesRecuesNouvelles > 0 ? (
              /* Le badge « pièces reçues » se voit dès l'ouverture de la
                 fiche, pas seulement une fois le bloc ouvert. */
              <Badge
                variant="outline"
                className="ml-auto shrink-0 border-accent/30 bg-accent/10 text-accent"
              >
                {nbPiecesRecuesNouvelles}
              </Badge>
            ) : null;
          }}
        />

        {/* Content */}
        {/* Les champs indispensables portent leur cible, que les liens du
            détail de complétude rejoignent ; aucun surlignage. */}
        <CiblesBilanContext.Provider value={true}>
        <div ref={contenuRef} className="flex-1 min-w-0 space-y-6 lg:col-start-2">

          {/* LE RETOUR VERS L'ATELIER D'OÙ L'ON VIENT : depuis un bilan
              patrimonial ou un DER, « Gérer en détail » doit permettre de
              revenir sur la bonne page.

              « Gérer en détail » quitte l'atelier pour la section du bilan
              qui porte le champ manquant, et personne ne retenait d'où l'on
              venait : le conseiller complétait son bloc, puis cherchait son
              document dans le menu. Le bandeau le ramène là, et disparaît
              dès qu'il change de section de lui-même. */}
          {retourAtelier && retourAtelier.depuis !== activeSection && (
            <Button
              variant="outline"
              size="sm"
              className="gap-2"
              onClick={() => {
                allerASection(retourAtelier.atelier);
                setRetourAtelier(null);
              }}
            >
              <ArrowLeft className="h-4 w-4" />
              Revenir au {retourAtelier.libelle}
            </Button>
          )}

          {/* LES SIX SECTIONS DU BILAN, en lecture seule sans la capacité
              d'écrire le dossier : un `fieldset` désactivé éteint
              d'un coup chaque champ, menu et bouton natif qu'il contient,
              sans recopier la règle dans cent champs. Aucun enregistrement
              automatique ne part donc d'un responsable conformité. Ses
              bascules de dépli étant éteintes avec le reste, les biens,
              placements et sociétés s'ouvrent tous pour lui (`ouvert`). */}
          <fieldset
            disabled={!ecritureDossier}
            // `hidden` hors du bilan : vide, il prendrait sa marge de pile.
            hidden={!SECTIONS_SAISIES_DU_BILAN.has(activeSection)}
            className="min-w-0"
          >
          {/* LA VRAIE CAUSE de la ligne vide : dans
              Chrome, un enfant inséré DIRECTEMENT dans un `fieldset` (le bandeau
              du patrimoine qui apparaît avec la première valeur) pendant qu'un
              texte change sous une requête de conteneur (le montant de la
              ligne), dans la même image, laisse la grille de la ligne sans
              boîte (`getClientRects()` vide) jusqu'au rechargement. Reproduit
              dans Chromium 151 sur une page nue (fieldset, conteneur, grille) ;
              sans animation en jeu. Un enveloppant nu sous le `fieldset` reçoit
              les insertions : le défaut disparaît. */}
          <div className="space-y-6" data-pile-bilan>
          {/* ═══ ÉTAT CIVIL ═══ */}
          {activeSection === "bilan-etat-civil" && (
            <>
              {/* Les propositions issues des rendez-vous s'arbitrent
                  en tête de la section où vit le champ (même montage sur
                  les six sections du bilan). Celles issues des
                  pièces déposées suivent la même règle, dans une carte
                  distincte juste dessous (sources et actions différentes,
                  aucune fusion). */}
              {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="etat-civil" />)}
              {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="etat-civil" />)}
              {/* Nommée dès qu'une SECONDE carte d'état civil s'affiche en
                  dessous, foyer ou pas : « État civil » puis « Gisèle »
                  ne dirait pas laquelle est la sienne, les deux en sont. */}
              {/* UNE PERSONNE PHYSIQUE PAR ONGLET : le
                  conjoint n'est plus la seconde moitié du bilan de la première
                  personne. Quand le foyer le connaît, sa fiche fait foi et
                  l'onglet y renvoie ; la saisie libre reste affichée tant
                  qu'elle porte quelque chose. L'onglet de la seconde personne
                  s'ouvre aussi dès que la situation est « Marié » ou « Pacsé ». */}
              {/* L'ÉCRAN DU FOYER : un
                  onglet par membre, dans l'ordre du foyer, qui bascule SUR
                  PLACE (ni URL ni fiche ne changent). Le porteur se saisit
                  dans la fiche chargée (`personne1`), l'autre sur sa ligne
                  (`EtatCivilMembre`) ; `personne2` ne s'écrit plus. */}
              {ongletsDuFoyer && membreActif ? (
                /* La page garde sa hauteur et sa position au changement
                   d'onglet (`useHauteurGardee`), le contenu entre en fondu. */
                <Tabs key="onglets-foyer" ref={ongletsRef} value={ongletAffiche ?? undefined} onValueChange={(v) => { garderHauteurOnglets(); setOngletMembre(v); }}>
                  {/* Un onglet par personne, rien
                      d'autre (ni « Foyer » ni « Enfants ») ; ce qui est au foyer se
                      lit dans la fiche de chacune. */}
                  <TabsList>
                    {membresDesOnglets.map((m) => (
                      /* Choisir l'onglet affiché d'office le choisit aussi
                         (Radix ne signale pas un onglet déjà affiché). */
                      <TabsTrigger key={m.personne_id} value={m.personne_id} onClick={() => setOngletMembre(m.personne_id)}>
                        {prenomAffiche(m.prenom) || nomFamille(m.nom)}
                      </TabsTrigger>
                    ))}
                  </TabsList>
                  {membresDesOnglets.map((m) => {
                    const porteur = m.personne_id === idFiche;
                    return (
                      <TabsContent key={m.personne_id} value={m.personne_id} className="mt-3 motion-safe:animate-fade-in">
                        {porteur ? (
                          <PersonneForm
                            person={data.personne1} setPerson={setP1} setPersonne={(patch) => set("personne1", { ...data.personne1, ...patch })}
                            adresseDomicile={blocAdresseDomicile}
                            situationFamiliale={blocSituationFamiliale(true)}
                            personnesRattachees={blocPersonnesRattachees()}
                          />
                        ) : (
                          <EtatCivilMembre
                            personneId={m.personne_id} adresseDomicile={blocAdresseDomicile}
                            situationFamiliale={blocSituationFamiliale(true)}
                            personnesRattachees={blocPersonnesRattachees()}
                          />
                        )}
                        {/* Plus de barre « Conseiller · étape · RDV ·
                            Supprimer » sous l'état civil. Conseiller et
                            suppression : menu « … » de l'en-tête ; étape et
                            RDV : Rendez-vous et Journal. */}
                      </TabsContent>
                    );
                  })}
                </Tabs>
              ) : conjointFoyer || deuxPersonnes || !blocPersonneVide(data.personne2)
                || conjointActuelAttendu ? (
                <Tabs key="onglets-personne" ref={ongletsRef} value={ongletPersonne} onValueChange={(v) => {
                  // Un conjoint connu du foyer a sa propre fiche : l'onglet y
                  // mène directement, sans message à recliquer.
                  // Plus de « conjoint saisi sur cette fiche » : une
                  // saisie ancienne reste en base, sa fiche fait foi.
                  if (v === "p2" && cheminConjoint) {
                    navigate({ pathname: cheminConjoint, hash: `#${activeSection}` });
                    return;
                  }
                  garderHauteurOnglets();
                  setOngletPersonne(v as "p1" | "p2");
                }}>
                  <TabsList>
                    <TabsTrigger value="p1">{p1Label}</TabsTrigger>
                    {/* Sans prénom connu, l'onglet dit le lien (« Conjoint »,
                        « Partenaire »), jamais « Personne 2 ». */}
                    <TabsTrigger value="p2">
                      {conjointFoyer || data.personne2.prenom.trim() !== "" ? p2Label
                        : data.situationMatrimoniale === "Pacsé(e)" ? "Partenaire"
                          : data.situationMatrimoniale === "Union libre" ? "Concubin(e)" : "Conjoint"}
                    </TabsTrigger>
                  </TabsList>
                  <TabsContent value="p1" className="mt-3 motion-safe:animate-fade-in">
                    <PersonneForm
                      person={data.personne1} setPerson={setP1} setPersonne={(patch) => set("personne1", { ...data.personne1, ...patch })}
                      adresseDomicile={blocAdresseDomicile}
                      situationFamiliale={blocSituationFamiliale(true)}
                      personnesRattachees={blocPersonnesRattachees()}
                    />
                  </TabsContent>
                  <TabsContent value="p2" className="mt-3 space-y-6 motion-safe:animate-fade-in">
                    {conjointFoyer ? (
                      <>
                        <RenvoiFicheConjoint
                          libelle={p2Label}
                          chemin={cheminConjoint}
                          quoi="État civil"
                        />
                      </>
                    ) : (
                      /* La seconde personne du couple porte ses propres
                         clés (`civilite2`...) et se marque comme la première. */
                      <PersonneForm
                        rang="p2"
                        person={data.personne2} setPerson={setP2} setPersonne={(patch) => set("personne2", { ...data.personne2, ...patch })}
                        /* Le même bloc chez le conjoint, sans la cellule qui le saisit lui-même. */
                        situationFamiliale={blocSituationFamiliale(false)}
                        personnesRattachees={blocPersonnesRattachees()}
                      />
                    )}
                  </TabsContent>
                </Tabs>
              ) : (
                <PersonneForm
                  person={data.personne1} setPerson={setP1} setPersonne={(patch) => set("personne1", { ...data.personne1, ...patch })} adresseDomicile={blocAdresseDomicile}
                  situationFamiliale={blocSituationFamiliale(true)}
                  personnesRattachees={blocPersonnesRattachees()}
                />
              )}

              {/* Un seul commentaire, en bas de l'étiquette. */}
              <CommentaireBloc valeur={data.commentaireEtatCivil ?? ""} surMaj={(v) => set("commentaireEtatCivil", v)} />
            </>
          )}

          {/* ═══ PATRIMOINE ═══ */}
          {activeSection === "bilan-patrimoine" && (
            <>
              {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="patrimoine" />)}
              {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="patrimoine" />)}
              {/* Le bilan affiché est celui d'un autre membre du
                  foyer, et cette fiche en portait un avant le rattachement.
                  Il n'est ni supprimé ni réécrit, seulement mis de côté. */}
              {ficheQ.data?.bilan_partage && ficheQ.data?.bilan_propre_rempli && (
                <BilanConserveCard personneId={id!} />
              )}
              {/* L'écran du foyer se lit sur le porteur (`bilan_partage` faux) :
                  le bilan conservé est celui de l'autre membre, dans son bloc. */}
              {autreMembre && propreAutre.data?.bilan_propre_rempli && (
                <ParMembre membres={membresDesSections} filtre={(m) => m.personne_id === autreMembre.personne_id}>
                  {(membre) => <BilanConserveCard personneId={membre.personne_id} />}
                </ParMembre>
              )}
              <SynthesePatrimoine
                parts={repartitionPatrimoine(
                  enregistre.placementsFinanciers, sommeDesCases(data, "liquidites"),
                  totalImmo, totalSocietes, parseNum,
                )}
                valeurNette={patrimoineNet}
                parDetenteur={patrimoineParDetenteur}
                /* Un découvert compte dans les crédits affichés. */
                passif={passifFoyer + decouvertsDuPatrimoine(
                  enregistre.placementsFinanciers, sommeDesCases(data, "liquidites"),
                  totalImmo, totalSocietes, parseNum,
                )}
              />
              {/* Plus de mention « Ajouts au nom de » ;
                  les étiquettes de la fenêtre disent et changent le détenteur. */}
              {/* Immobilier */}
              <Card className="marque-card">
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="typo-card-title flex items-center gap-2">
                      <Building2 className="h-4 w-4 text-accent" />Patrimoine immobilier
                    </CardTitle>
                    {/* LE VERBE NU : sur la ligne du titre
                        « Patrimoine immobilier », qui porte déjà l'objet.
                        Même forme que le « Ajouter » du bloc Enfants. */}
                    <TotalEtAjout total={totalImmo} onAjouter={addBien} />
                  </div>
                </CardHeader>
                <CardContent className="space-y-2">
                  <BandeauAnnulation annulation={annulation} zone="biens" />
                  {rienADeclarer("immobilier")}
                  {/* Une ligne par bien, lecture
                      descendante. Le nom, en petit le type et le détenteur retenu ;
                      un crédit rattaché, en gris dessous, avec son établissement et
                      son capital restant dû (les mensualités sont dans Charges
                      d'emprunt) ; à droite la valeur, seule en gras. Un clic ouvre
                      la fenêtre du bien ; corbeille, pas de « Dupliquer ». */}
                  {data.biensImmobiliers.map((bien, i) => {
                    // Le bien neuf, dans sa fenêtre, n'est pas encore à la liste.
                    if (bienOuvert?.neuf && bienOuvert.rang === i) return null;
                    const creditLie = creditsParBien.get(`bien:${i}`);
                    const detteDuBien = creditLie?.connu ? creditLie.crd : parseNum(bien.creditRestant);
                    const nom = bien.description || bien.type || `Bien ${i + 1}`;
                    const preteur = creditImmobilierDuBien(creditsDuBilan, i)?.preteur?.trim();
                    /* Plusieurs prêts, « 2 crédits · reste X € »
                       (le capital restant dû total) ; un seul, son établissement. */
                    const plusieurs = (creditLie?.nombre ?? 0) > 1;
                    return (
                      <LigneActif
                        key={i} id={`bien-${i}`} nom={nom} titre={nom}
                        sousTitre={bien.description && bien.type ? bien.type : undefined}
                        /* En communauté, le bien est « Commun »
                           même avec des parts saisies, comme dans les barres. */
                        etiquette={etiquetteDuBien(bien)}
                        montant={parseNum(bien.valeur) > 0 ? euros(parseNum(bien.valeur))
                          : <span className="font-normal text-muted-foreground">-</span>}
                        complement={(creditLie || detteDuBien > 0) && (
                          <p className="flex items-center gap-1.5 text-xs text-muted-foreground" data-testid="credit-de-la-ligne">
                            <Landmark aria-hidden className="h-3 w-3 shrink-0" />
                            <span className="truncate">
                              {plusieurs ? `${creditLie!.nombre} crédits` : ["Crédit", preteur].filter(Boolean).join(" ")}
                              {detteDuBien > 0 ? ` · reste ${euros(detteDuBien)}` : " · à compléter"}
                            </span>
                          </p>
                        )}
                        note={bien.note}
                        classe={attenuer(bien.attribution)}
                        surOuvrir={() => ouvrirBien(i)}
                        surSupprimer={() => removeBien(i)}
                      />
                    );
                  })}
                </CardContent>
                {bienOuvert && data.biensImmobiliers[bienOuvert.rang] && (() => {
                  const i = bienOuvert.rang;
                  const bien = data.biensImmobiliers[i];
                  const creditLie = creditsParBien.get(`bien:${i}`);
                  const nom = bien.description || bien.type || `Bien ${i + 1}`;
                  const choixDuDetenteur = choixDetenteur(bien.attribution, { famille: "bien", type: bien.type }, (v) => updateBien(i, "attribution", v));
                  const pretsEcrits = bienOuvert.neuf ? [] : pretsSaisisDuBien(i, creditsDuBilan)
                    .filter((c) => !(bienOuvert.pretsNeufs ?? []).includes(c.id));
                  return (
                    <FenetreActif
                      titre={bienOuvert.neuf ? "Ajouter : Patrimoine immobilier" : `Patrimoine immobilier : ${nom}`}
                      idLigne={`bien-${i}`} neuf={bienOuvert.neuf} lectureSeule={!ecritureDossier}
                      surFermer={fermerBien}
                      surSupprimer={() => {
                        const ajoutes = bienOuvert.pretsNeufs ?? [];
                        setBienOuvert(null);
                        removeBien(i);
                        // Un prêt ajouté dans la fenêtre part avec le bien.
                        if (ajoutes.length > 0) {
                          setData((prev) => ({ ...prev, credits: (prev.credits ?? []).filter((c) => !ajoutes.includes(c.id)) }));
                        }
                      }}
                      /* Le type et la valorisation saisis ; la note, en bas. */
                      manquants={{ type: bien.type.trim() === "", montant: (bien.valeur ?? "").trim() === "" }}
                      /* Un prêt ou un champ saisi (neuf), une modification (existant). */
                      aPerdre={bienOuvert.neuf
                        ? !rienDeSaisi(bien, ["attribution", "type"]) || pretsSaisisDuBien(i, creditsDuBilan).length > 0
                        : bienOuvert.avant !== undefined && !(memeSaisie(bien, bienOuvert.avant.bien)
                          && memeSaisie(pretsSaisisDuBien(i, creditsDuBilan), bienOuvert.avant.prets))}
                      note={{ valeur: bien.note ?? "", surMaj: (v) => updateBien(i, "note", v) }}
                    >
                      <DetailBien
                        bien={{
                          ...bien,
                          /* Une fiche d'avant portait le loyer au mois : il se
                             lit à l'année jusqu'à sa première correction. */
                          loyerAnnuel: bien.loyerAnnuel
                            || (parseNum(bien.loyerMensuel) > 0 ? String(parseNum(bien.loyerMensuel) * 12) : ""),
                        }}
                        valeurEnTete
                        abattements={parametresBilan ? abattementsMicro(parametresBilan) : undefined}
                        /* Le régime de droit se lit sur le foyer. */
                        regimeParDefaut={regimesDesBiens(biensPourRevenus, lignesRevenus)[i]}
                        /* Les détenteurs se choisissent dans le foyer : ses
                           personnes, puis ses sociétés rattachées. */
                        choixDetenteurs={[
                          ...options.filter((o) => o.cle !== "Commun").map((o) => ({ cle: String(o.cle), libelle: o.libelle })),
                          /* Les enfants, comme l'étiquette
                             « Enfant ▾ » ; un enfant sans identifiant en reçoit un au choix. */
                          ...enfantsProposes.map((e) => ({ cle: e.cle ?? `${REF_ENFANT_SANS_ID}${e.rang}`, libelle: e.prenom })),
                          ...data.societes.filter((societe) => societe.nom.trim() !== "")
                            .map((societe) => ({ cle: `societe:${societe.id}`, libelle: societe.nom })),
                        ]}
                        detenteursDeDepart={departDuBien(bien)}
                        surMaj={(champ, valeur) => updateBien(i, champ as keyof BienImmobilier, valeur)}
                        /* Une seule source de la propriété : une
                           liste de détenteurs nomme aussi le détenteur du bien (une
                           personne seule, ou le commun à deux), que les étiquettes
                           masquées ne peuvent plus contredire. */
                        surDetenteurs={(saisis) => {
                          const detenteurs = saisis.map((d) => (d.ref?.startsWith(REF_ENFANT_SANS_ID)
                            ? { ...d, ref: choisirEnfant(Number(d.ref.slice(REF_ENFANT_SANS_ID.length))) } : d));
                          set("biensImmobiliers", data.biensImmobiliers.map((b, idx) => (
                            idx === i ? { ...b, detenteurs, attribution: attributionDesDetenteurs(b, detenteurs) } : b)));
                        }}
                        /* Les étiquettes du détenteur, que la fenêtre pose sous la
                           valorisation avec « + Ajouter un détenteur » dessous ; une liste de
                           détenteurs qui nomme le détenteur les remplace. */
                        etiquettesDetenteur={detenteurDeLaListe(bien, bien.detenteurs ?? []) === null ? choixDuDetenteur : null}
                        champsDuBien={(detenteur) => (<>
                        {/* Type, valorisation à date,
                            détenteur sur la première ligne, comme la fenêtre des
                            supports ; puis désignation et le reste. Une liste de
                            détenteurs avec leurs parts remplace les étiquettes. */}
                        <Champ label="Type">
                          <Select value={bien.type} onValueChange={(v) => updateBien(i, "type", v)}>
                            <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
                            <SelectContent>{typesImmobilierProposes(bien.type).map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}</SelectContent>
                          </Select>
                        </Champ>
                        <Champ label="Valorisation à date">
                          <ChampMontant value={bien.valeur ?? ""} className="h-9" unite="€" onChange={(v) => updateBien(i, "valeur", v)} />
                        </Champ>
                        {detenteur}
                        <Champ label="Désignation"><Input value={bien.description} onChange={(e) => updateBien(i, "description", e.target.value)} className="h-9" /></Champ>
                        </>)}
                        /* La case « Crédit en cours » et les prêts
                           du bien, DANS sa fenêtre. Le prêt est
                           RATTACHÉ au bien (même ligne que le bloc Charges d'emprunt). */
                        sectionCredit={(
                          <CreditDuBien
                            nomDuBien={nom}
                            bien={biensDesCredits[i]}
                            credits={pretsDuBien(i)}
                            biens={biensDesCredits}
                            personnes={personnesDesCredits}
                            detteDAvant={!creditLie && parseNum(bien.creditRestant) > 0}
                            /* Le lien compte les prêts écrits ; un
                               prêt resté vide ou ajouté dans cette fenêtre n'est pas encore dans Charges. */
                            lien={pretsEcrits.length > 0 && creditLie && (
                              <Link
                                to={{ hash: "#bilan-charges", search: location.search }}
                                state={{ creditsAOuvrir: pretsEcrits.map((c) => c.id) }}
                                className="text-xs text-primary hover:underline"
                                title="Les crédits se lisent aussi dans « Charges »"
                              >
                                {pretsEcrits.length === 1 ? "1 crédit rattaché" : `${pretsEcrits.length} crédits rattachés`}
                              </Link>
                            )}
                            surAjouter={() => ajouterPretAuBien(i)}
                            surMaj={majPretDuBien}
                            surRetirer={retirerPretDuBien}
                            surRetirerTout={() => retirerCreditDuBien(i)}
                          />
                        )}
                      />
                    </FenetreActif>
                  );
                })()}
              </Card>

              {/* LES QUATRE BLOCS FINANCIERS : une seule
                  liste d'actifs noyait l'épargne de précaution dans l'épargne
                  investie, qui est au coeur du discours commercial. */}
              {/* Le compte courant n'est plus exigé, le bloc n'est plus une cible de complétude. */}
              <BlocPlacements
                {...proprietesPlacements("disponibilites")} icone={<Wallet className="h-4 w-4 text-accent" />}
                /* Vide : une fiche ancienne reprend ses cases en lignes à l'ouverture. */
                montantHorsLignes={sommeDesCases(data, "liquidites")}
                /* Le total en gras en haut à droite,
                   comme les autres blocs ; sous les lignes, la précaution. */
                pied={(
                  <div className="space-y-2 border-t pt-4">
                    {/* L'épargne de précaution souhaitée,
                        UN montant pour le foyer, se saisit ici, sous les lignes ; les
                        Objectifs la relisent. Même clé `epargnePrecaution` : la case
                        unique additionne une ancienne saisie par membre, et la
                        corriger range le tout dans la case du foyer (`GrilleMontants`). */}
                    {/* La cible du lien « Saisir l'épargne de précaution » des Objectifs. */}
                    <CibleChamp cle="epargnePrecaution">
                    <GrilleMontants
                      lignes={[{ champ: "epargnePrecaution", label: "Épargne de précaution souhaitée" }]}
                      data={data} set={set} troisCases={() => false} options={optionsParPosition} attenuerCible={attenuerCible}
                    />
                    </CibleChamp>
                    {/* 6 mois de revenus, en grisé, tant que rien n'est convenu. */}
                    {precautionGrisee !== null && !precautionSaisie && (
                      <ValeurProposee
                        libelle={`épargne de précaution (${moisPrecaution} mois de revenus)`} valeur={euros(precautionGrisee)}
                        onValider={() => set("epargnePrecaution", String(precautionGrisee))}
                      />
                    )}
                  </div>
                )}
              >
                <BandeauAnnulation annulation={annulation} zone="placements-disponibilites" />
                {/* Un bloc vide dit « Rien à déclarer », sans clic. */}
                {rienADeclarer("disponibilites")}
              </BlocPlacements>
              <BlocPlacements {...proprietesPlacements("investie")} icone={<TrendingUp className="h-4 w-4 text-accent" />}>
                <BandeauAnnulation annulation={annulation} zone="placements-investie" />
                {rienADeclarer("placementsInvestis")}
              </BlocPlacements>
              <BlocPlacements {...proprietesPlacements("retraite")} icone={<PiggyBank className="h-4 w-4 text-accent" />}>
                <BandeauAnnulation annulation={annulation} zone="placements-retraite" />
                {rienADeclarer("epargneRetraite")}
              </BlocPlacements>
              <BlocPlacements {...proprietesPlacements("alternatifs")} icone={<Landmark className="h-4 w-4 text-accent" />}>
                <BandeauAnnulation annulation={annulation} zone="placements-alternatifs" />
                {rienADeclarer("placementsAlternatifs")}
              </BlocPlacements>

              {/* LES TITRES DE SOCIÉTÉS : alimentés
                  depuis le bilan société, jamais ressaisis, et seulement ce
                  qui est détenu EN DIRECT : la société portée par une holding
                  est dans la valorisation de la holding. */}
              {/* Vide ou non, la même carte que les autres blocs : même titre,
                  même marge sous le titre. */}
              <Card className="marque-card">
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="typo-card-title flex items-center gap-2">
                      <Briefcase className="h-4 w-4 text-accent" />Titres de sociétés
                    </CardTitle>
                    {/* « Ajouter » en haut à droite, comme les blocs de placements :
                        on y choisit AGA, BSPCE ou Autre. */}
                    {/* Le total à la verticale des montants des lignes.
                        Un titre neuf, dans sa fenêtre,
                        n'est pas encore au bloc : ni « 0 € » ni sa valeur au total
                        derrière la fenêtre, et pas de ligne (`LignesTitresAttribues`). */}
                    <TotalEtAjoutDuBloc
                      total={titresDeSocietes.length > 0 || enregistre.titresAttribues.length > 0 ? euros(totalSocietes) : null}
                      ajout={(
                        <AjouterTitreAttribue onAjouter={() => {
                          /* La règle commune du détenteur proposé (onglet affiché, la
                             référente sinon) ; un titre attribué n'est jamais commun. */
                          const neuf = titreVierge(detenteurParDefaut(ctxDetenteur, { famille: "titre" }));
                          set("titresAttribues", [...data.titresAttribues, neuf]);
                          // Le titre neuf s'ouvre dans sa fenêtre.
                          setTitreOuvert({ id: neuf.id, neuf: true });
                        }} />
                      )}
                    />
                  </div>
                </CardHeader>
                <CardContent className="space-y-2">
                  {/* Vide : comme les autres blocs ; le bloc reste non exigé. */}
                  {rienADeclarer("titresSocietes")}
                  {/* La même ligne que les autres blocs.
                      Une société détenue en direct se saisit dans son bilan société :
                      la ligne mène au Patrimoine professionnel, sans « Dupliquer » ni
                      corbeille (on n'y retire pas une société). La part directe en petit,
                      comme le bilan imprimé ; « - » quand aucune n'est saisie. */}
                  {titresDeSocietes.map((societe) => {
                    const parts = partsDirectes(societe);
                    const part = parts === null ? null
                      : detentionsDe(societe).some((d) => !d.detenuPar && d.parts.trim() !== "")
                        ? pourcentage(parts, Number.isInteger(parts) ? 0 : 2) : "-";
                    return (
                      <LigneActif
                        key={societe.id ?? societe.nom} id={`societe-${societe.id ?? societe.nom}`}
                        nom={societe.nom || "Société"} titre={societe.nom || "Société"}
                        sousTitre={part ? `Détention ${part}` : undefined}
                        etiquette={etiquetteDe(societe.attribution)}
                        montant={euros(quotePartSociete(societe))}
                        classe={attenuer(societe.attribution)}
                        surOuvrir={() => allerASection("bilan-patrimoine-pro")}
                      />
                    );
                  })}
                  {/* LES AGA ET BSPCE : saisis ici, d'une
                      société qui n'est pas forcément la sienne. Un Dirigeant ou
                      un TNS peut les rattacher à sa propre société. */}
                  <LignesTitresAttribues
                    titres={data.titresAttribues}
                    /* Une société ancienne (ou convertie des
                       champs plats, `projeterSocietes`) n'a pas d'`id` : elle
                       s'offre par son rang, et en reçoit un au rattachement. */
                    societesPropres={statutDirigeantOuTns
                      ? data.societes.map((s, rang) => ({ id: s.id ?? `${RANG_SOCIETE}${rang}`, nom: s.nom }))
                      : null}
                    onChange={(titres) => {
                      const sansId = titres.find((t) => t.societeId?.startsWith(RANG_SOCIETE));
                      if (!sansId) return set("titresAttribues", titres);
                      const rang = Number(sansId.societeId!.slice(RANG_SOCIETE.length));
                      const nouvelId = crypto.randomUUID();
                      set("societes", data.societes.map((s, i) => (i === rang ? { ...s, id: nouvelId } : s)));
                      set("titresAttribues", titres.map((t) => (t.societeId === sansId.societeId ? { ...t, societeId: nouvelId } : t)));
                    }}
                    classeLigne={(titre) => attenuer(titre.attribution)}
                    /* AGA et BSPCE : attribués à un salarié ou un dirigeant, jamais
                       à un enfant ; pas d'« Enfant ▾ ». */
                    detenteur={(rang, titre) => deuxPersonnes ? (
                      <EtiquettesDetenteur
                        options={options} enfants={[]} cible={cible(titre.attribution)}
                        surChoix={(v) => set("titresAttribues", data.titresAttribues.map((t, i) => (i === rang ? { ...t, attribution: v } : t)))}
                        surEnfant={() => {}}
                      />
                    ) : null}
                    etiquette={(titre) => etiquetteDe(titre.attribution)}
                    ouvert={titreOuvert} surOuvrir={setTitreOuvert}
                    surFermer={() => {
                      if (titreOuvert?.neuf) { setEtatSauvegarde("modifie"); programmerSauvegarde(); }
                      setTitreOuvert(null);
                    }}
                    lectureSeule={!ecritureDossier}
                  />
                </CardContent>
              </Card>
              <CommentaireBloc valeur={data.commentairePatrimoine} surMaj={(v) => set("commentairePatrimoine", v)} />
            </>
          )}

          {/* ═══ PATRIMOINE PROFESSIONNEL ═══
              Onglet à part : toutes les questions professionnelles sont
              dans l'onglet professionnel. Il porte l'ÉTUDE DU DIRIGEANT,
              une fiche par société, la
              synthèse du groupe, la lecture de la situation et les objectifs
              de l'entreprise. Tout y est facultatif.

              Les sociétés se créent ou
              se rattachent à une fiche déjà dans l'outil (`SocietesRattachees`),
              le bilan société édite les mêmes lignes, et la rémunération comme
              les dividendes se saisissent dans Revenus. */}
          {activeSection === "bilan-patrimoine-pro" && (
            <>
            {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="patrimoine" />)}
            {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="patrimoine" />)}

            {/* Des sociétés sans statut qui ouvre l'étiquette : elle reste,
                pour qu'aucune ne disparaisse de l'écran, et le dit. */}
            {!statutDirigeantOuTns && data.societes.length > 0 && (
              <p className="rounded-md border border-[hsl(var(--marque-warning,38_92%_50%))]/40 bg-muted/40 px-3 py-2 text-xs">
                L'état civil n'indique ni Dirigeant ni TNS. Les sociétés de cette fiche restent ici et comptent au patrimoine ;
                {" "}le statut se choisit dans « État civil & Famille ».
              </p>
            )}

            <Card className="marque-card">
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <CardTitle className="typo-card-title flex items-center gap-2">
                    <Briefcase className="h-4 w-4 text-accent" />Sociétés
                  </CardTitle>
                  {data.societes.length > 0 && (
                    <span className="text-base font-semibold tabular-nums">{euros(totalSocietesDetenues)}</span>
                  )}
                </div>
              </CardHeader>
              <CardContent>
                {blocSocietes()}
              </CardContent>
            </Card>

            {/* LA SYNTHÈSE, UNE FOIS POUR TOUT LE GROUPE.
                Le schéma attend deux
                sociétés : une boîte sous une autre ne dessine aucun groupe. */}
            {data.societes.length >= 1 && (
              <Card className="marque-card">
                <CardHeader className="pb-2">
                  <CardTitle className="typo-card-title flex items-center gap-2">
                    <Briefcase className="h-4 w-4 text-accent" />Synthèse et statut du dirigeant
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-6">
                  <SyntheseGroupeSocietes
                    societes={data.societes}
                    racineDe={racineDe}
                    onChange={remplacerSociete}
                    sansMontants
                  />
                  {data.societes.length >= 2 && (
                    <div className="space-y-2">
                      <p className="typo-section-title">Schéma de détention</p>
                      <SchemaGroupeSocietes societes={data.societes} racineDe={racineDe} />
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Plus d'objectifs de
                l'entreprise séparés de ceux du foyer, ils se saisissent dans
                Objectifs. L'étiquette s'en tient aux sociétés, à la synthèse,
                au statut du dirigeant et au commentaire. Les lignes déjà
                saisies (`objectifsEntreprise`) restent stockées. */}
            {/* Plus de bloc qui relisait les anciens textes (projets à 3-5 ans,
                lecture de la situation, flux entre sociétés, objectifs de
                l'entreprise). Les clés restent en base
                (`questionOuverteDirigeant`, `lectureSituation`,
                `fluxIntersocietes`, `objectifsEntreprise`,
                `objectifsEntrepriseCommentaire`) ; jamais imprimées, elles se
                lisent encore dans le bilan de la société. */}
            <CommentaireBloc valeur={data.commentairePatrimoinePro ?? ""} surMaj={(v) => set("commentairePatrimoinePro", v)} />
            </>
          )}

          {/* ═══ CHARGES ═══ (étiquette scindée de « Revenus & Charges ») */}
          {activeSection === "bilan-charges" && (
            <>
              {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="charges" />)}
              {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="charges" />)}
              {/* LES CRÉDITS COMPLETS. Ils
                  REMPLACENT les quatre anciens champs : capital emprunté,
                  taux, durée, date de déblocage, nature, assurance,
                  garantie. Le capital restant dû et la mensualité s'en
                  déduisent, l'endettement et l'échéancier aussi. Les lignes
                  anciennes sont reprises telles quelles, marquées incomplètes,
                  sans qu'aucune valeur soit inventée. */}
              <BlocCredits
                credits={creditsDuBilan}
                lectureSeule={!ecritureDossier}
                creditsAOuvrir={(location.state as { creditsAOuvrir?: string[] } | null)?.creditsAOuvrir}
                biens={biensDesCredits}
                /* Les biens dont le crédit n'est PAS dans le bloc : le
                   rattachement se propose aussi là où le manque se voit. */
                biensARattacher={data.biensImmobiliers
                  .map((b, i) => ({ bien: b, i }))
                  .filter(({ bien, i }) =>
                    parseNum(bien.creditRestant) > 0
                    && !creditsParBien.has(`bien:${i}`))
                  .map(({ bien, i }) => ({
                    id: `bien:${i}`,
                    libelle: bien.description || bien.type || `Bien ${i + 1}`,
                    montant: parseNum(bien.creditRestant),
                  }))}
                onRattacher={(id) =>
                  rattacherCreditAuBien(Number(id.slice("bien:".length)))}
                personnes={personnesDesCredits}
                referentiel={referentielBilan.data}
                revenus={{
                  netRecurrent: syntheseRevenus?.netRecurrent ?? 0,
                  netLocatif: syntheseRevenus?.netLocatif ?? 0,
                  brutLocatif: syntheseRevenus?.brutLocatif ?? 0,
                  pensionsVersees: sommeDesCases(data, "pensionsAlimentaires"),
                }}
                onChange={(credits) => set("credits", credits)}
              />

              <Card className="marque-card">
                <CardHeader className="pb-2">
                  <CardTitle className="typo-card-title flex items-center gap-2">
                    <Receipt className="h-4 w-4 text-accent" />
                    Charges récurrentes
                    {/* Le total exact, à droite : celui
                        des seules charges récurrentes, les
                        lignes de la carte ; l'impôt et les charges des biens se
                        lisent dans « Charges annuelles du foyer ». */}
                    {totalCarteRecurrentes > 0 && (
                      <span className="ml-auto text-base font-semibold tabular-nums">{euros(totalCarteRecurrentes)}<span className="text-xs font-normal text-muted-foreground">/an</span></span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <GrilleMontants
                    lignes={[
                      ...CHARGES.map((charge) => ({
                        ...charge,
                        apres: charge.champ === "autresCharges" ? (
                          <Input
                            value={data.autresChargesLibelle ?? ""} placeholder="Précisez" aria-label="Précisez l'autre charge"
                            onChange={(e) => set("autresChargesLibelle", e.target.value)} className="h-8 w-44 min-w-0 text-sm"
                          />
                        ) : undefined,
                      })),
                      ...(chargesEmpruntDAvant
                        ? [{ champ: "chargesEmprunt" as const, label: "Charges d'emprunt (annuel)" }] : []),
                    ]}
                    data={data} set={set} troisCases={troisCases} options={optionsParPosition} ordreColonnes={ordreColonnesMontants} attenuerCible={attenuerCible}
                    periode="€/an" colonneGeste
                  >
                    {/* Un « + » pour ajouter autant de
                        lignes « Autre » que nécessaire, en présentation
                        aussi. Sur la grille des
                        lignes prédéfinies, trois montants (Monsieur, Madame, Commun ;
                        `montant`, l'ancienne clé, est la case commune), puis la
                        corbeille en bout de ligne. Hors foyer, une case qui additionne. */}
                    {lignesAutresCharges.length > 0 && lignesAutresCharges.map((ligne, rang) => {
                        const nom = `Montant de l'autre charge ${rang + 1}`;
                        const poser = (champs: Partial<AutreCharge>) => set("autresChargesLignes",
                          (data.autresChargesLignes ?? []).map((l) => (l.id === ligne.id ? { ...l, ...champs } : l)));
                        return (
                          <div key={ligne.id} className={COLONNES_MONTANTS_GESTE} data-testid="autre-charge-ajoutee">
                            <div className="col-span-3 min-w-0 sm:col-span-1">
                              <Input
                                value={ligne.libelle} placeholder="Précisez" aria-label={`Libellé de l'autre charge ${rang + 1}`}
                                onChange={(e) => poser({ libelle: e.target.value })}
                                className="h-9 min-w-0 w-full text-sm"
                              />
                            </div>
                            {troisCases("loyerCharges") ? ordreColonnesMontants.map((position) => {
                              const cle = CASES_AUTRE_CHARGE[position];
                              const option = optionsParPosition[position];
                              return (
                                <div key={cle} className={`min-w-0 space-y-0.5 transition-opacity ${attenuerCible(option.cle)}`}>
                                  <span aria-hidden className="typo-micro block truncate sm:hidden">{option.libelle} €/an</span>
                                  {/* En colonnes, l'unité est sous les noms, une fois. */}
                                  <ChampMontant
                                    aria-label={`${nom} - ${option.libelle}`} unite={null} className="h-9 w-full min-w-0"
                                    value={ligne[cle] ?? ""} onChange={(m) => poser({ [cle]: m })}
                                  />
                                </div>
                              );
                            }) : (
                              <div className="col-span-3 min-w-0 sm:col-span-1 sm:col-start-4">
                                {/* Une ligne répartie avant un détachement se lit en un total ;
                                    corrigée, elle se range dans la case unique. */}
                                <ChampMontant
                                  aria-label={`${nom} (€/an)`} placeholder="€/an" className="h-9 w-full min-w-0"
                                  value={ligne.montantPersonne1 || ligne.montantPersonne2 ? String(montantAutreCharge(ligne)) : ligne.montant}
                                  onChange={(m) => poser({ montant: m, montantPersonne1: "", montantPersonne2: "" })}
                                />
                              </div>
                            )}
                            <div className="col-span-3 flex justify-end sm:col-span-1">
                              <CorbeilleConfirmee
                                className="h-9 w-9" libelle={`Supprimer l'autre charge ${rang + 1}`} question="Supprimer cette charge ?"
                                surConfirmer={() => set("autresChargesLignes", (data.autresChargesLignes ?? []).filter((l) => l.id !== ligne.id))}
                              />
                            </div>
                          </div>
                        );
                      })}
                  </GrilleMontants>
                  {/* Le bouton reste en « Présentation client ». */}
                  <BoutonAjouter
                    aria-label="Ajouter une autre charge"
                    onClick={() => set("autresChargesLignes", [...(data.autresChargesLignes ?? []), { id: crypto.randomUUID(), libelle: "", montant: "" }])}
                  >
                    Autre charge
                  </BoutonAjouter>
                  {/* Plus de rappel de l'impôt ni
                      des charges des biens ici ; le détail vit dans « Charges
                      annuelles du foyer », juste en dessous. */}
                </CardContent>
              </Card>
              {/* La synthèse du foyer, tout en bas de l'étiquette. */}
              <Card className="marque-card" data-testid="synthese-charges">
                <CardHeader className="pb-2">
                  <CardTitle className="typo-card-title flex items-center gap-2">
                    <Receipt className="h-4 w-4 text-accent" /><Note texte="Total annuel : charges récurrentes (taxes foncières comprises, le total du bloc du même nom), emprunts (mensualités assurance comprise, sur 12 mois) et fiscalité reprise de l'étiquette Fiscalité (impôt sur le revenu, IFI, contribution sur les hauts revenus). Les frais réels des biens loués ne sont pas comptés ici : ce sont surtout les intérêts d'emprunt et la taxe foncière, déjà dans Emprunts et Taxes foncières ; ils ne jouent que sur le revenu imposable. Un coût de bien qui n'est compté nulle part ailleurs (copropriété, gestion, assurance) se saisit en « Autre charge »."><span tabIndex={0}>Charges annuelles du foyer</span></Note>
                    <span className="ml-auto text-base font-semibold tabular-nums" data-testid="total-charges-foyer">{euros(syntheseChargesFoyer.total)}<span className="text-xs font-normal text-muted-foreground">/an</span></span>
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-1 text-sm">
                  {/* Les trois libellés,
                      sans précision entre parenthèses (la note du titre les dit) ;
                      chaque montant dit son unité. */}
                  {([
                    ["Charges récurrentes", syntheseChargesFoyer.recurrentes],
                    ["Emprunts", syntheseChargesFoyer.emprunts],
                    ["Fiscalité", syntheseChargesFoyer.fiscales],
                  ] as const).map(([libelle, montant]) => (
                    <p key={libelle} className="flex justify-between gap-3">
                      <span className="text-muted-foreground">{libelle}</span>
                      <span className="shrink-0 tabular-nums">{euros(montant)}<span className="text-xs text-muted-foreground">/an</span></span>
                    </p>
                  ))}
                </CardContent>
              </Card>
              <CommentaireBloc valeur={data.commentaireCharges} surMaj={(v) => set("commentaireCharges", v)} />
            </>
          )}

          {activeSection === "bilan-revenus" && (
            <>
              {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="revenus-charges" />)}
              {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="revenus-charges" />)}
              {/* LE BLOC DES REVENUS PAR CATÉGORIE FISCALE. Il
                  REMPLACE le récapitulatif en lecture seule
                  qui se contentait de relire `revenuAnnuel` sur chaque
                  fiche : un montant global ne dit ni la fiscalité, ni les
                  leviers, ni les produits éligibles. La saisie se fait ici,
                  en tableau. Le revenu annuel
                  brut ne se saisit plus dans l'état civil : c'est ICI qu'il
                  vit. Les montants déjà stockés dans l'ancien champ s'y
                  projettent encore. */}
              {editeurRevenus()}
              {/* Seuls les loyers des biens remontent
                  ici ; la rémunération et les dividendes du bilan société ne
                  remontent plus, le CGP les saisit. */}

              <CommentaireBloc valeur={data.commentaireRevenus} surMaj={(v) => set("commentaireRevenus", v)} />
            </>
          )}

          {/* ═══ FISCALITÉ ═══ */}
          {activeSection === "bilan-fiscalite" && (
            <>
            {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="fiscalite" />)}
            {/* L'arbitrage de ce que les pièces proposent vient d'abord :
                le plafond PER se lit ensuite, en regard de la TMI, du RFR
                et des parts, qui viennent du MÊME avis. */}
            {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="fiscalite" />)}
            {/* Une seule rubrique, la situation fiscale ET l'impôt sur le revenu. */}
            <Card className="marque-card">
              <CardHeader className="pb-2">
                <CardTitle className="typo-card-title flex items-center gap-2"><BarChart3 className="h-4 w-4 text-accent" /><Note texte="Revenus du foyer : le total de la colonne de « Revenus », non modifiable. Revenu imposable : estimé (projection non contractuelle) tant que celui de l'avis n'est pas saisi. TMI, nombre de parts et impôt se reprennent de l'avis d'imposition ; les parts sont proposées en grisé depuis la situation familiale."><span tabIndex={0}>Situation fiscale et impôt sur le revenu</span></Note></CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <RangeeSouple>
                  {/* La somme des revenus saisis, un total qui ne se modifie pas à la
                      main. La clé exigée par la complétude reste
                      `revenuFiscalReference`, elle porte ce montant. */}
                  {/* L'unité est dans le montant, pas au libellé :
                      un montant annuel, « €/an » comme dans Revenus. */}
                  <Field label="Revenus du foyer" champ="revenuFiscalReference">
                    <p className="flex h-9 items-center text-sm tabular-nums text-muted-foreground" data-testid="revenus-foyer">
                      {/* Un déficit se dit, comme au bilan imprimé. */}
                      {revenusFoyerCalcules !== 0 ? <>{euros(revenusFoyerCalcules)}<span className="text-xs">/an</span></> : "-"}
                    </p>
                  </Field>
                  {/* Revenu imposable, TMI, parts
                      et impôt se suivent, tous repris de l'avis d'imposition. Le
                      revenu imposable est la base de l'escalier du barème. */}
                  <div className="space-y-1.5">
                    <Field label="Revenu imposable">
                      <ChampMontant
                        value={data.revenuImposable ?? ""} onChange={(montant) => set("revenuImposable", montant)}
                        placeholder={revenuImposableEstimeFoyer !== null ? euros(revenuImposableEstimeFoyer) : "€"} className="h-9 w-full" unite="€/an"
                      />
                    </Field>
                    {/* Sans saisie, l'estimation en grisé et sa mention. */}
                    {revenuImposableSaisi(data.revenuImposable) === null && revenuImposableEstimeFoyer !== null && (
                      <>
                        {/* Le détail du calcul, régime de chaque bien appliqué. */}
                        {detailRevenuImposable.length > 0 && (
                          <p className="text-xs leading-relaxed text-muted-foreground" data-testid="detail-revenu-imposable">
                            {detailRevenuImposable.map((element, rang) => (
                              <span key={rang}>{rang > 0 && " "}<span className="whitespace-nowrap">{element}</span></span>
                            ))}
                          </p>
                        )}
                        {/* Le montant estimé se lit
                            une fois, en grisé dans la case ; la mention du détail reste,
                            sans le redire. */}
                        {/* Une saisie qui ne se lit pas (« abc ») reste
                            dans la case et cache l'estimation qui sert : la mention le dit. */}
                        <MentionAValider testId="revenu-imposable-estime">
                          {String(data.revenuImposable ?? "").trim() !== ""
                            ? <>Saisie non retenue : estimé à {euros(revenuImposableEstimeFoyer)}/an, {MENTION_PROJECTION}</>
                            : <>Estimé, {MENTION_PROJECTION}</>}
                        </MentionAValider>
                      </>
                    )}
                    <ValeurDeLAvis personneId={id!} champ="revenuImposable" actuelle={data.revenuImposable ?? ""} libelle="revenu imposable" onValider={(v) => set("revenuImposable", v)} />
                  </div>
                  {/* La TMI saisie, jamais calculée. */}
                  <div className="space-y-1.5">
                    <Field label="TMI" champ="tmi">
                      <Select value={tmiSaisie} onValueChange={(v) => set("tmi", v)}>
                        <SelectTrigger className="h-9 text-sm" aria-label="TMI"><SelectValue /></SelectTrigger>
                        {/* La valeur portée reste dans le menu : un Select ne montre
                            jamais vide ce que la base porte. */}
                        {/* Les tranches du barème des paramètres, plus une liste recopiée.
                            La valeur reste le code stocké (« 11% ») ; le libellé
                            s'écrit à la française (« 11 % »). */}
                        <SelectContent>{[...new Set([...baremeIR.map((t) => String(t.taux_pct) + "%"), ...(tmiSaisie ? [tmiSaisie] : [])])].map((t) => (
                          <SelectItem key={t} value={t}>{Number.isFinite(parseFloat(t)) ? pourcentage(parseFloat(t), 0) : t}</SelectItem>
                        ))}</SelectContent>
                      </Select>
                    </Field>
                    {/* La tranche que le barème
                        surligne, en aide ; le champ reste vide tant qu'on ne
                        saisit pas la TMI de l'avis. */}
                    {/* TMI vide, l'aide dit « à valider ». */}
                    {aideTmi && <MentionAValider testId="aide-tmi" aValider={tmiSaisie === ""}>{aideTmi}</MentionAValider>}
                    <ValeurDeLAvis personneId={id!} champ="tmi" actuelle={data.tmi ?? ""} libelle="TMI" montant={false} onValider={(v) => set("tmi", v)} />
                  </div>
                  {/* Les parts de l'état civil en
                      grisé, confirmées ou corrigées avec l'avis (garde alternée,
                      invalidité, parent isolé). Sans « (quotient familial) ». */}
                  <div className="space-y-1.5">
                    <Field label="Nombre de parts">
                      <Input
                        value={data.nbPartsSaisi ?? ""} onChange={(e) => set("nbPartsSaisi", e.target.value)}
                        placeholder={formaterParts(partsDeLEtatCivil)} inputMode="decimal"
                        className="h-9 tabular-nums" data-testid="parts-fiscalite"
                      />
                    </Field>
                    {/* Les parts en grisé ne sont qu'une proposition. */}
                    {!partsSaisiesLisibles(data.nbPartsSaisi) && (
                      <MentionAValider testId="parts-a-valider">
                        {/* « 0 », « 60 » ou des lettres restent dans la
                            case ; les parts qui servent, celles de l'état civil, se disent. */}
                        {String(data.nbPartsSaisi ?? "").trim() !== ""
                          ? `Saisie non retenue : ${formaterParts(partsDeLEtatCivil)} part${partsDeLEtatCivil >= 2 ? "s" : ""} d'après la situation familiale`
                          : "D'après la situation familiale"}
                      </MentionAValider>
                    )}
                    <ValeurDeLAvis personneId={id!} champ="nbPartsSaisi" actuelle={data.nbPartsSaisi ?? ""} libelle="nombre de parts" montant={false} onValider={(v) => set("nbPartsSaisi", v)} />
                  </div>
                  {/* Plus de pastilles sous l'impôt,
                      toujours celui du foyer fiscal (`impotRevenuAttribution` n'est
                      plus lue). */}
                  <div className="space-y-1.5">
                    {/* L'impôt saisi dit d'où il
                        vient ; l'estimé, sous le barème, garde son propre libellé.
                        « Impôt sur le revenu (avis
                        d'imposition) » passait sur deux lignes et descendait son
                        champ de 24 px sous ceux de la rangée ; un libellé d'une ligne. */}
                    <Field label="Impôt de l'avis" champ="impotRevenu">
                      <ChampMontant
                        value={data.impotRevenu} onChange={(montant) => set("impotRevenu", montant)}
                        placeholder="€" className="h-9 w-full" unite="€/an"
                      />
                    </Field>
                    {/* Plus d'impôt calculé en grisé ;
                        l'impôt vient de l'avis d'imposition ou d'une saisie. */}
                    <ValeurDeLAvis personneId={id!} champ="impotRevenu" actuelle={data.impotRevenu ?? ""} libelle="impôt sur le revenu" onValider={(v) => set("impotRevenu", v)} />
                  </div>
                </RangeeSouple>
                {/* Le détail de la fiscalité payée quitte ce bloc. Ici :
                    l'escalier du barème, depuis le revenu imposable saisi (clé
                    `revenuImposable`), sinon estimé, et les parts retenues
                    (`partsRetenues`) ; l'impôt estimé en dessous. */}
                <EscalierBareme
                  revenuImposable={revenuImposableRetenu} plafonnement={plafonnementQuotient}
                  revenuSaisi={revenuImposableSaisi(data.revenuImposable) !== null}
                  parts={partsFiscales} tranches={baremeIR} tmiSaisie={data.tmi}
                  annee={parametresBilan?.revenus.bareme_ir_annee as number | undefined}
                  decote={decoteFoyer}
                />
              </CardContent>
            </Card>
            {/* Situation, dispositifs, plafonds PER,
                situations particulières (le calcul de l'impôt et les revenus
                du patrimoine ne sont plus dans cette étiquette). Une seule
                liste, un « Ajouter » par ligne. Salariés à domicile et anciens dons
                remontent de « Charges » : ils ouvrent un crédit ou une réduction
                d'impôt. */}
            <Card className="marque-card">
              <CardHeader className="pb-2">
                <CardTitle className="typo-card-title flex items-center gap-2"><BadgePercent className="h-4 w-4 text-accent" />Déductions, réductions et crédits d'impôt</CardTitle>
              </CardHeader>
              <CardContent className="space-y-6">
                <ListeDispositifs
                  /* Ces lignes sont celles du foyer
                     fiscal, sans le prénom d'une personne (même sous la ligne
                     « Versements PER »). */
                  lignes={{
                    deduction: data.dispositifsDeductions ?? [],
                    reduction: data.dispositifsReductions ?? [],
                    credit: data.dispositifsCredits ?? [],
                  }}
                  ordonner={ordreDesVersementsPer}
                  repris={[
                    ...(sommeDesCases(data, "donsAssociations") > 0
                      ? [{ libelle: "Dons aux associations", montant: sommeDesCases(data, "donsAssociations") }] : []),
                    ...(sommeDesCases(data, "salariesDomicile") > 0
                      ? [{ libelle: "Employé à domicile", montant: sommeDesCases(data, "salariesDomicile") }] : []),
                  ]}
                  proposees={lignesProposeesDesBiens(data.biensImmobiliers, [
                    ...(data.dispositifsDeductions ?? []), ...(data.dispositifsReductions ?? []), ...(data.dispositifsCredits ?? []),
                  ], parseNum, lignesRevenus)}
                  onChange={(lignes) => {
                    set("dispositifsDeductions", lignes.deduction);
                    set("dispositifsReductions", lignes.reduction);
                    set("dispositifsCredits", lignes.credit);
                  }}
                />
                <Jauge libelle="Plafonnement global des niches fiscales" consomme={niches} plafond={plafondNiches} />
                {/* Le texte libre d'avant reste lisible et corrigeable. */}
                {(data.dispositifsFiscaux ?? "").trim() !== "" && (
                  <Field label="Autres dispositifs">
                    <Textarea value={data.dispositifsFiscaux} onChange={(e) => set("dispositifsFiscaux", e.target.value)} rows={3} className="text-sm" />
                  </Field>
                )}
              </CardContent>
            </Card>
            {/* Les plafonds PER, un bloc par déclarant nommé par son
                prénom. Le déclarant 1 est le porteur du bilan (clés jamais permutées),
                d'où l'ordre de `membresBilan` quand le foyer en a deux. Le
                référent (premier membre du foyer) s'affiche en premier. */}
            <PlafondEpargneRetraiteCard
              personneId={id!}
              plafonds={data.plafondsRetraiteAnnees}
              surPlafonds={(plafonds) => set("plafondsRetraiteAnnees", plafonds)}
              nom1={membresBilan.length > 1 ? prenomAffiche(membresBilan[0].prenom) || "Déclarant 1" : p1Label}
              mutualisation={foyerADeuxParts(data.situationMatrimoniale)}
              secondEnPremier={membresBilan.length > 1 && dansLOrdreDuFoyer(
                [membresBilan[0], membresBilan[1]], (m) => m.personne_id, membresOrdonnes,
              )[0] === membresBilan[1]}
              {...(deuxDeclarants ? {
                nom2: membresBilan.length > 1 ? prenomAffiche(membresBilan[1].prenom) || "Déclarant 2" : p2Label,
                plafonds2: data.plafondsRetraiteAnneesDeclarant2,
                surPlafonds2: (plafonds: PlafondsParAnnee) => set("plafondsRetraiteAnneesDeclarant2", plafonds),
              } : {})}
            />
            {/* Les deux cases sur la ligne du
                titre, sans bloc à dérouler ; chaque case n'ouvre ses champs que cochée. */}
            <Card className="marque-card" data-testid="situations-particulieres">
              <CardHeader className={data.ifi || data.cehr ? "pb-2" : ""}>
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                  <CardTitle className="typo-card-title flex items-center gap-2"><Scale aria-hidden className="h-4 w-4 text-accent" />Situations particulières</CardTitle>
                  {/* Le libellé coche aussi la case (`<label>`, comme les cases de
                      l'état civil) : la cible n'est plus la seule case de 16 px. */}
                  <label className="flex cursor-pointer items-center gap-2">
                    <Checkbox checked={data.ifi} onCheckedChange={(v) => set("ifi", !!v)} aria-label="Assujetti à l'IFI" />
                    <span className="text-sm">Assujetti à l'IFI</span>
                  </label>
                  <label className="flex cursor-pointer items-center gap-2">
                    <Checkbox checked={data.cehr ?? false} onCheckedChange={(v) => set("cehr", !!v)} aria-label="Contribution sur les hauts revenus" />
                    <span className="text-sm">Contribution sur les hauts revenus</span>
                  </label>
                </div>
              </CardHeader>
              {(data.ifi || data.cehr) && (
                <CardContent className="space-y-3">
                  {data.ifi && (
                    <div className={`flex flex-wrap items-center gap-3 p-3 rounded-lg bg-muted/30 transition-opacity ${attenuer(data.ifiMontantAttribution)}`}>
                      <span className="text-sm">Impôt sur la fortune immobilière</span>
                      <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2">
                        <ChampMontant value={data.ifiMontant} onChange={(montant) => set("ifiMontant", montant)} placeholder="€" aria-label="Montant IFI" className="h-9 text-sm w-36" unite="€/an" />
                        <ValeurDeLAvis personneId={id!} champ="ifiMontant" actuelle={data.ifiMontant ?? ""} libelle="IFI" onValider={(v) => set("ifiMontant", v)} />
                        <AttributionBadge onChange={(v) => set("ifiMontantAttribution", v)} deuxPersonnes={deuxPersonnes} enCouple={estMarie} options={options} cible={cible(data.ifiMontantAttribution)} />
                      </div>
                    </div>
                  )}
                  {data.cehr && (
                    <div className="flex flex-wrap items-center gap-3 p-3 rounded-lg bg-muted/30">
                      <span className="text-sm">Montant de la contribution</span>
                      <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2">
                        <ChampMontant value={data.cehrMontant ?? ""} onChange={(montant) => set("cehrMontant", montant)} placeholder="€" aria-label="Montant de la contribution sur les hauts revenus" className="h-9 text-sm w-36" unite="€/an" />
                      </div>
                    </div>
                  )}
                </CardContent>
              )}
            </Card>
            <CommentaireBloc valeur={data.commentaireFiscalite} surMaj={(v) => set("commentaireFiscalite", v)} />
            </>
          )}

          {/* ═══ OBJECTIFS ═══ */}
          {activeSection === "bilan-objectifs" && (
            <>
            {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="objectifs" />)}
            {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="objectifs" />)}
            {/* 1. Les objectifs
                du client ; 2. le patrimoine financier ; 3. les moyens
                d'investissement ; 4. le commentaire. */}
            <Card className="marque-card">
              <CardHeader className="pb-2">
                {/* « Ajouter » dans l'en-tête, comme les autres blocs. */}
                <div className="flex items-center justify-between gap-3">
                  <CardTitle className="typo-card-title flex items-center gap-2"><Target className="h-4 w-4 text-accent" />Objectifs du client</CardTitle>
                  <BoutonAjouter aria-label="Ajouter un objectif" onClick={() => set("objectifs", [...data.objectifs, objectifVierge()])} />
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {/* UN TABLEAU, PLUS DES CASES : tous les objectifs en colonne,
                    chacun avec son horizon :
                    priorité, objectif, horizon ; plus de « Montant envisagé »
                    (un montant déjà saisi reste stocké et imprimé). */}
                <CibleChamp cle="objectifs">
                <TableauObjectifs
                  lignes={data.objectifs}
                  onChange={(lignes) => set("objectifs", lignes)}
                  propositions={objectifsList}
                  sansMontant
                />
                </CibleChamp>
              </CardContent>
            </Card>
            {/* Le patrimoine financier
                (total en en-tête ; tout hors immobilier, placements
                alternatifs compris). À gauche l'anneau par catégorie, à droite les
                barres par détenteur ; dessous, la précaution
                calibrée, telle que saisie, sans soustraction (le CGP fait le
                calcul). Rien de déclaré : « - ». */}
            <Card className="marque-card" data-testid="patrimoine-financier-r1">
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-3">
                  <CardTitle className="typo-card-title flex items-center gap-2"><ChartPie className="h-4 w-4 text-accent" />Patrimoine financier</CardTitle>
                  <span className="text-base font-semibold tabular-nums" data-testid="total-patrimoine-financier">
                    {totalFinancier > 0 ? euros(totalFinancier) : "-"}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {partsFinancieres.length > 0 && (
                  <div className="grid gap-6 lg:grid-cols-2">
                    <AnneauPatrimoineFinancier parts={partsFinancieres} decouvert={decouvertFinancier(partsFinancieres, totalFinancier)} />
                    {repartitionAffichable(financierParDetenteur) && (
                      <div className={`self-center ${CLASSE_VOLET_BARRES}`}>
                        <BarresParPersonne
                          repartition={financierParDetenteur} titre="Répartition par détenteur"
                          testId="financier-par-detenteur"
                        />
                      </div>
                    )}
                  </div>
                )}
                <p className="border-t border-border/60 pt-3 text-sm" data-testid="precaution-calibree">
                  Épargne de précaution calibrée avec le client :{" "}
                  <span className="font-medium tabular-nums" title="Se saisit dans Patrimoine personnel, sous le total des disponibilités bancaires">
                    {precautionRetenue === null || precautionRetenue < 0 ? "-" : `${euros(precautionRetenue)} (à conserver)`}
                  </span>
                </p>
              </CardContent>
            </Card>
            {/* 3. Les moyens d'investissement. La capacité d'épargne
                se définit avec le client, elle ne se calcule pas ;
                aucun montant pré-rempli, le Total foyer
                seul montre l'addition en indication. */}
            <Card className="marque-card" data-testid="moyens-investissement">
              <CardHeader className="pb-2">
                <CardTitle className="typo-card-title flex items-center gap-2"><PiggyBank className="h-4 w-4 text-accent" />Moyens d'investissement</CardTitle>
              </CardHeader>
              <CardContent>
                <CibleChamp cle="effortEpargneMensuel">
                <MoyensInvestissement
                  fiche={data as unknown as Record<string, unknown>}
                  poser={(cle, valeur) => set(cle as keyof FicheData, valeur as never)}
                  personnes={deuxPersonnes
                    ? ordreColonnesMontants.filter((rang) => rang < 2).map((rang) => ({
                      position: rang === 0 ? "personne1" as const : "personne2" as const,
                      libelle: optionsParPosition[rang]?.libelle ?? "",
                    }))
                    : [{ position: "personne1" as const, libelle: optionsParPosition[0]?.libelle ?? "" }]}
                  patrimoineFinancier={totalFinancier}
                  dejaEnPlace={Object.fromEntries(versementsEnPlace.flatMap(({ position, sousLaCase }) => (
                    position && sousLaCase ? [[position, sousLaCase]] : [])))}
                  versementsEnPlace={versementsEnPlace.flatMap(({ cle, nom, mention }) => (mention ? [
                    /* Les versements programmés des
                       supports, calculés ; ceux qu'aucune case ne porte. */
                    <p key={cle} className="text-xs text-muted-foreground" data-testid="versements-en-place">
                      {nom ? `${nom} : ` : ""}{mention}
                    </p>,
                  ] : []))}
                />
                </CibleChamp>
              </CardContent>
            </Card>
            {/* 4. Le commentaire. Il reprend la clé des anciennes
                « Précisions sur les objectifs » (`objectifsPrecisions`) : le texte
                déjà saisi reste visible et corrigeable, le bilan l'imprime sous
                les objectifs comme avant, l'analyse de rendez-vous y écrit. */}
            <CommentaireBloc valeur={data.objectifsPrecisions} surMaj={(v) => set("objectifsPrecisions", v)} />
            </>
          )}
          </div>
          </fieldset>

          {/* ═══ CONFORMITÉ CLIENT ═══ */}
          {/* ═══ L'ATELIER DU BILAN À SIGNER ═══
              Il écrit dans la fiche par le `set` de la fiche : même
              enregistrement automatique, même verrou optimiste. L'atelier
              n'a pas d'état à lui, il ne peut donc pas diverger. */}
          {activeSection === "bilan-document" && (
            <AtelierBilan
              /* Le bilan du foyer se fabrique sur celui qui le porte :
                 la même ligne que celle du dossier. */
              personneId={idFiche}
              onRetour={() => allerASection("conformite-client")}
              valeurs={data as unknown as Record<string, unknown>}
              poser={(cle, valeur) => set(cle as keyof FicheData, valeur as never)}
              editeurRevenus={editeurRevenus()}
              objectifsProposes={objectifsList}
              onAllerA={allerCompleter("bilan-document", "bilan patrimonial")}
              versionFiche={versionFiche}
            />
          )}

          {/* ═══ L'ATELIER DU DER ═══
              Même patron que l'atelier du bilan, en plus simple : le DER ne
              porte aucun texte de jugement, sa matière vient de la fiche du
              CABINET (corrigée ailleurs, Mon cabinet). Ni carte de titre ni
              bloc objectifs : l'aperçu et le
              geste suffisent. */}
          {activeSection === "der-document" && (
            <AtelierDER
              /* Le DER du membre dont le bloc l'a ouvert ; l'URL à défaut
                 (ancre ouverte directement). */
              personneId={membreDuDER ?? id!}
              onRetour={() => allerASection("conformite-client")}
              versionFiche={versionFiche}
            />
          )}

          {activeSection === "conformite-client" && (
            <div id="conformite-client" className="scroll-mt-20 space-y-6">
              {/* Les propositions à arbitrer de la section (questionnaires,
                  pièces), au-dessus de la conformité. La checklist du parcours
                  est retirée ; son API reste
                  servie, plus aucun écran ne la lit. */}
              {personnesDesBandeaux.map((p) => <BandeauPropositions key={p} personneId={p} section="questionnaires" />)}
              {personnesDesBandeaux.map((p) => <BandeauPropositionsPieces key={p} personneId={p} section="questionnaires" />)}
              {/* Le titre
                  « Conformité client » et sa marque, une fois ; puis, par
                  personne, la carte Documents (bandeau d'état et envoi en
                  signature, lignes DER, bilan, LCB-FT), la carte
                  Questionnaires (qui suit les documents), et sur
                  le porteur les versions du bilan parties en signature.

                  UN FOYER, UN ONGLET PAR PERSONNE (les onglets de l'état
                  civil, même état `ongletMembre`) : chacun son bandeau et son
                  envoi, une pastille de couleur qui dit son état. Le bilan du
                  foyer se prépare dans l'onglet de son porteur ;
                  dans l'autre, sa ligne le dit et « Voir chez ... » y bascule.
                  Les membres ne s'empilent plus (`ParMembre`). */}
              {(() => {
                const prenomDe = (m: MembreBilan) => prenomAffiche(m.prenom) || nomFamille(m.nom);
                const porteur = membresDesSections.find((m) => m.personne_id === idFiche);
                const signatairesFoyer = ongletsDuFoyer ? listeFrancaise(membresDesSections.map(prenomDe)) : undefined;
                const propsDe = (membre: MembreBilan) => {
                  const ailleurs = membre.personne_id !== idFiche;
                  return {
                    personneId: membre.personne_id,
                    /* Un bilan par foyer : sa ligne à fabriquer
                       dans l'onglet du porteur seulement. */
                    bilanAilleurs: ailleurs,
                    bilanChez: ongletsDuFoyer && ailleurs && porteur
                      ? { porteurId: idFiche, prenom: prenomDe(porteur), voir: () => setOngletMembre(idFiche) }
                      : undefined,
                    /* La garde de l'envoi. Le bandeau dit ce qui
                       manque, la ligne du bilan le pourcentage et les champs ;
                       la phrase elle-même ne s'affiche plus. */
                    envoiBloque: completude.global < 100
                      ? ailleurs
                        ? `Bilan complété à ${completude.global} % : complétez-le avant l'envoi en signature.`
                        : "Complétez le bilan avant l'envoi en signature."
                      : undefined,
                    completude,
                    duFoyer: ongletsDuFoyer,
                  };
                };
                const blocDe = (membre: MembreBilan) => (
                  <div className="space-y-5">
                    <DossierReglementaireSection
                      {...propsDe(membre)}
                      sansEnTete={ongletsDuFoyer}
                      allerAuBilan={() => allerASection("bilan-document")}
                      allerAuDER={() => {
                        setMembreDuDER(membre.personne_id);
                        allerASection("der-document");
                      }}
                      nomPersonne={ongletsDuFoyer ? nomComplet(membre.prenom, membre.nom) : displayName}
                      surChoisirManquant={allerAuChampManquant}
                      signatairesFoyer={signatairesFoyer}
                    />
                    {/* Une seule fois, sur le porteur : le bilan est celui du foyer. */}
                    {!presentation && (!ongletsDuFoyer || membre.personne_id === idFiche) && (
                      <VersionsBilanSignees personneId={idFiche} />
                    )}
                  </div>
                );
                if (!ongletsDuFoyer) return blocDe(membresDesSections[0]);
                const actif = membresDesSections.find((m) => m.personne_id === ongletMembre)?.personne_id
                  ?? membresDesSections[0]?.personne_id;
                return (
                  <section aria-label="Conformité client" className="space-y-4">
                    <EnTeteConformite titre="Conformité client" />
                    <Tabs value={actif} onValueChange={setOngletMembre}>
                      <TabsList aria-label="Personnes du foyer">
                        {membresDesSections.map((m) => (
                          <TabsTrigger key={m.personne_id} value={m.personne_id} onClick={() => setOngletMembre(m.personne_id)} className="gap-2">
                            <PastilleConformiteClient {...propsDe(m)} />
                            {prenomDe(m)}
                          </TabsTrigger>
                        ))}
                      </TabsList>
                      {membresDesSections.map((m) => (
                        <TabsContent key={m.personne_id} value={m.personne_id} className="mt-4 motion-safe:animate-fade-in">
                          {blocDe(m)}
                        </TabsContent>
                      ))}
                    </Tabs>
                  </section>
                );
              })()}
            </div>
          )}

          {/* ═══ LIEN DE DÉPÔT ═══ */}
          {/* Même `fieldset` que le bilan : chaque geste du lien
              est une écriture du dossier. */}
          {activeSection === "lien-depot" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0">
              <ParMembre membres={membresDesSections}>
                {(membre) => (
                  <LienDepotSection
                    personneId={membre.personne_id}
                    visitePrecedente={visitePrecedente}
                    onVoirDossier={() => allerASection("drive")}
                  />
                )}
              </ParMembre>
            </fieldset>
          )}

          {/* Les rendez-vous et le portrait s'écrivent : `fieldset` désactivé
              sans la capacité, comme le bilan. */}
          {activeSection === "rendez-vous" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-6">
              {/* PLUS DE CARTE « CONNAISSANCE CLIENT » :
                  doublon du commentaire de chaque
                  rendez-vous. La clé reste dans le bilan, non affichée. */}
              {/* PAS DE BOUTON « DÉBRIEF » : chaque ligne de `RendezVousSection`
                  porte son propre « Ajouter un compte rendu », qui
                  écrit par le même PATCH et sur le rendez-vous
                  qu'on choisit, pas seulement sur le dernier honoré. Un
                  bouton à part serait un second chemin, plus étroit, vers le
                  même champ. */}
              <ParMembre membres={membresDesSections}>
              {(membre) => (
              <RendezVousDuMembre
                personneId={membre.personne_id}
                /* Le conseiller de CE membre : celui de la fiche chargée pour
                   le porteur, sa ligne propre pour l'autre. */
                conseillerConnu={membre.personne_id === idFiche
                  ? ficheQ.data?.personne.conseiller_id ?? null
                  : undefined}
                /* L'ancienne note unique du Journal, lue en
                   tête sans s'éditer. Elle vit dans le bilan : une fois, dans
                   le bloc du porteur. */
                noteAnterieure={membre.personne_id === idFiche && !presentation ? notesDuJournal(data) : ""}
              />
              )}
              </ParMembre>
              {/* LE BUSINESS POTENTIEL DU PIPE, saisi à la main : ce que le
                  conseiller pense vendre. La même modale que la carte du
                  kanban et la liste Prospects. Un lead n'en a pas : il entre
                  d'abord dans le pipe. */}
              {!presentation && (
                <ParMembre membres={membresDesSections} filtre={(m) => statutDuMembre(m.personne_id) !== "lead"}>
                  {(membre) => (
                    <BusinessPotentielSection clientId={membre.personne_id} ecriture={ecritureDossier} />
                  )}
                </ParMembre>
              )}
              {/* Le parcours réglementaire n'est pas dans cet onglet mais dans
                  « Dossier réglementaire » : il suit
                  les rendez-vous R0/R1/R2, mais c'est du réglementaire. */}
            </fieldset>
          )}
          {activeSection === "journal" && (
            <div className="space-y-6">
              {/* LE JOURNAL RESTE AUTOMATIQUE ET RÉGLEMENTAIRE : mails, pièces, étapes, exportable en cas de
                  contrôle. Le bloc « Notes » en est parti :
                  le CGP commente chaque rendez-vous, l'ancienne note se lit
                  en tête des Rendez-vous. */}
              <ParMembre membres={membresDesSections}>
                {(membre) => <JournalSection personneId={membre.personne_id} />}
              </ParMembre>
            </div>
          )}

          {/* ═══ DRIVE ═══
              Le dernier écran de la fiche : tout le dossier rassemblé, sans
              rien stocker de nouveau. En cas de contrôle, on montre tous les
              documents stockés à un seul endroit. Il porte les PIÈCES, donc
              le renvoi des propositions de lecture vers la
              section du bilan qui les arbitre. */}
          {/* `allerALaSection` est déclarée par `DriveDocumentsSection`, et
              câblée sur la table `MENU_PAR_SECTION_BILAN`. Sans elle,
              `PiecesDossierSection` rend ses boutons de renvoi
              sous `{allerALaSection && ...}`, donc la fiche CLIENT n'en
              afficherait aucun quand la fiche SOCIÉTÉ, elle, les affiche.
              Les sections que ce menu ne porte pas
              (celles de la fiche société) ne renvoient nulle part plutôt que
              vers un écran qui n'existe pas ici. */}
          {activeSection === "drive" && (
            <div className="min-w-0 space-y-6">
            {/* Les pièces et documents vivent sur leur personne : un bloc
                par membre, comme les autres sections par personne. */}
            <ParMembre membres={membresDesSections}>
              {(membre) => (
                <DriveDocumentsSection
                  personneId={membre.personne_id}
                  allerALaSection={(section) => {
                    const cible = MENU_PAR_SECTION_BILAN[section];
                    if (cible) allerASection(cible);
                  }}
                />
              )}
            </ParMembre>
            </div>
          )}

        </div>
        </CiblesBilanContext.Provider>
      </div>
    </div>
    </FournisseurPresentation>
    </EcritureDuDossier.Provider>
    </GesteFoyerContext.Provider>
  );
}
