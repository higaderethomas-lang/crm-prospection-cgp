/**
 * Hooks React Query du périmètre CRM.
 *
 * - `clesCrm` est la seule source des clés de cache du périmètre : plus
 *   aucun littéral partagé entre fichiers ("crm-db-leads" était connu de
 *   CRM.tsx et de LeadDetailDrawer, "prospects"/"kanban" de trois).
 * - Les invalidations croisées (un geste d'écriture, les listes qui en
 *   dépendent) sont déclarées ici, jamais dans les écrans.
 * - Les toasts restent aux écrans. Le
 *   même geste porte des messages différents selon l'écran (désarchivage,
 *   changement de statut, fiche), et les modales gardent leur try/catch
 *   autour de `mutateAsync`.
 */
import {
  keepPreviousData,
  type QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  agirSurPropositionTranscript,
  analyserAudioRendezVous,
  analyserTranscriptPdfRendezVous,
  analyserTranscriptRendezVous,
  listerPropositionsExtraction,
  listerPropositionsTranscript,
  annulerDernierAppelLead,
  enregistrerAppelLead,
  listerAppelsLead,
  ajouterInteraction,
  annulerRendezVous,
  changerEtape,
  creerLead,
  creerPotentiels,
  kanban,
  listerPotentiels,
  modifierPotentiel,
  signerProspect,
  supprimerPotentiel,
  creerProspect,
  declarerNoShow,
  importerLeads,
  lireMailJournal,
  listerInteractions,
  listerJournal,
  listerLeads,
  listerProspects,
  listerRendezVousPersonne,
  modifierCommentaireRendezVous,
  modifierLead,
  reassignerConseiller,
  mettreEnPauseProspect,
  perdreProspect,
  promouvoirLead,
  reactiverProspect,
  rechercherCrm,
  referentielCabinets,
  referentielConseillers,
  referentielReseaux,
  renommerRendezVous,
  reporterRdv,
  reporterRendezVous,
  statsProspection,
  type ParametresKanban,
  type ParametresListerAffaires,
  type ParametresListerClients,
  type ParametresListerLeads,
  type ParametresListerProspects,
  type ParametresStatsClients,
} from "@/lib/api";
import { ApiError } from "@/lib/api-core";
import { supprimerSociete as supprimerPersonne } from "@/lib/api-base-client";
import { clesEnvoisQuestionnaires } from "@/hooks/useEnvoisQuestionnaires";
import {
  accepterPropositionPiece,
  analyserPiece,
  listerPropositionsPieces,
  refuserPropositionPiece,
  retyperPiece,
  definirPiecesDemandees,
  envoyerRelanceApresRdv,
  envoyerRelanceProposee,
  etatLienDepot,
  etatRelanceApresRdv,
  etatRelanceProposee,
  genererLienDepot,
  piecesDemandees,
  revoquerLienDepot,
} from "@/lib/api-lien-depot";
import type {
  ActionPropositionTranscript,
  ChangerEtapeCorps,
  CreerPotentielsCorps,
  PatchPotentielCorps,
  SignerProspectCorps,
  EnregistrerAppelCorps,
  CreerLeadCorps,
  CreerProspectCorps,
  ElementRendezVous,
  FiltresEquipe,
  ImporterLeadsCorps,
  ListeElements,
  Periode,
  MotifNonHonore,
  IssuePerte,
  MotifPerte,
  PatchLeadCorps,
  PromouvoirLeadCorps,
} from "@/lib/api-types";

/* ─── Clés de cache ─── */

const avec = (base: readonly unknown[], param?: unknown): readonly unknown[] =>
  param === undefined ? base : [...base, param];

export const clesCrm = {
  /** Partagée avec AnalyticsCRM et BaseClient : valeur historique conservée
   *  pour que les trois écrans continuent de se servir du même cache. */
  referentielsEquipe: () => ["referentiels-equipe"] as const,
  referentielConseillers: () => ["crm", "referentiel-conseillers"] as const,
  referentielAssureurs: () => ["crm", "referentiel-assureurs"] as const,
  leads: (params?: ParametresListerLeads) => avec(["crm", "leads"], params),
  statsProspection: (filtres?: FiltresEquipe) => avec(["crm", "stats-prospection"], filtres),
  prospects: (params?: ParametresListerProspects) => avec(["crm", "prospects"], params),
  /** « Mes rendez-vous de la semaine » du Tableau de bord. */
  rendezVousAVenir: (params?: FiltresEquipe & { jours?: number }) =>
    avec(["crm", "rendez-vous-a-venir"], params),
  /** Le bloc « En attente de documents » du Tableau de bord.
   *  La chaîne « Nouveaux dépôts » n'a plus d'écran : retirée du front,
   *  l'endpoint back reste. */
  depotsEnAttente: (filtres?: Pick<FiltresEquipe, "conseiller_id">) =>
    avec(["crm", "depots-en-attente"], filtres),
  /** Sous le préfixe `prospects` : le badge suit les mêmes invalidations. */
  badgeProspects: (params: ParametresListerProspects) =>
    ["crm", "prospects", "badge", params] as const,
  kanban: (params?: ParametresKanban) => avec(["crm", "kanban"], params),
  potentiels: (personneId?: string) => avec(["crm", "potentiels"], personneId),
  clients: (params?: ParametresListerClients) => avec(["crm", "clients"], params),
  statsClients: (params?: ParametresStatsClients) => avec(["crm", "stats-clients"], params),
  affaires: (params?: ParametresListerAffaires) => avec(["crm", "affaires"], params),
  affaireDetail: (affaireId: string | null) => ["crm", "affaire-detail", affaireId] as const,
  /** Le PRÉFIXE des détails d'affaire, sans en désigner un. Ce qui crée une
   *  affaire ne sait pas laquelle : la contre-signature d'une enveloppe la
   *  fait naître côté serveur (`cycle_signature.naitre_affaire`), et le
   *  tiroir ouvert derrière doit relire. */
  affairesDetails: () => ["crm", "affaire-detail"] as const,
  statsAffaires: (filtres?: FiltresEquipe & Periode) => avec(["crm", "stats-affaires"], filtres),
  /** Signatures produit en cours. */
  affairesEnCours: (filtres?: FiltresEquipe & Periode) => avec(["crm", "affaires-en-cours"], filtres),
  /** La famille client en vol : même préfixe `crm`, les
   *  invalidations de signature la rafraîchissent avec le reste. */
  documentsClientEnSignature: (filtres?: FiltresEquipe) =>
    avec(["crm", "documents-client-en-signature"], filtres),
  rendezVous: (personneId: string) => ["crm", "rendez-vous", personneId] as const,
  /** Propositions issues des transcripts (à confirmer, conflits). */
  propositionsTranscript: (personneId: string) =>
    ["crm", "propositions-transcript", personneId] as const,
  propositionsExtraction: (personneId: string) =>
    ["crm", "propositions-extraction", personneId] as const,
  /** Sans personneId : le préfixe entier, pour les gestes qui touchent le
   *  journal sans connaître la personne (invalidation des affaires). */
  journal: (personneId?: string, page?: number) =>
    avec(avec(["crm", "journal"], personneId), page),
  /** Le contenu d'un mail du journal, lu au clic sur sa ligne. Hors
   *  du préfixe ["crm","journal"] volontairement : un mail parti ne change
   *  plus, aucune invalidation du journal n'a de raison de le relire. */
  mailJournal: (personneId: string, mailId: string) =>
    ["crm", "journal-mail", personneId, mailId] as const,
  interactions: (personneId: string) => ["crm", "interactions", personneId] as const,
  /** Le journal d'appels d'un lead. */
  appelsLead: (leadId: string) => ["crm", "appels-lead", leadId] as const,
  recherche: (terme: string) => ["crm", "recherche", terme] as const,
  dossierReglementaire: (personneId: string) =>
    ["crm", "dossier-reglementaire", personneId] as const,
  /** Les conditions de la mission CIF du client, avec le statut CIF de
   *  son cabinet (qui décide si la lettre CIF et la RTO se proposent). */
  missionCif: (personneId: string) => ["crm", "mission-cif", personneId] as const,
  piecesDossier: (personneId: string) => ["crm", "pieces-dossier", personneId] as const,
  /** État du lien de dépôt de la personne (chemin du vivant compris). */
  lienDepot: (personneId: string) => ["crm", "lien-depot", personneId] as const,
  /** Migration 0147 : le choix du CGP parmi le référentiel de pièces. */
  piecesDemandees: (personneId: string) =>
    ["crm", "pieces-demandees", personneId] as const,
  /** Propositions issues de la lecture des pièces déposées. */
  propositionsPieces: (personneId: string) =>
    ["crm", "propositions-pieces", personneId] as const,
  /** La relance de pièces proposée au CGP, en tête du journal. */
  relanceProposee: (personneId: string) =>
    ["crm", "relance-proposee", personneId] as const,
  /** La relance d'après-rendez-vous, au même endroit. */
  relanceApresRdv: (personneId: string) =>
    ["crm", "relance-apres-rdv", personneId] as const,
  /** Bilan patrimonial. Valeur historique (sans préfixe "crm")
   *  conservée : la fiche et son autosave partagent ce cache depuis
   *  l'origine, la changer l'aurait invalidé pour rien. */
  fichePatrimoniale: (personneId: string) =>
    ["fiche-patrimoniale", personneId] as const,
  documentsReglementaires: (personneId: string) =>
    ["crm", "documents-reglementaires", personneId] as const,
  /** Conformité : hooks dans useConformite.ts, clés ici
   *  (source unique des clés du périmètre). */
  statsConformite: (filtres?: FiltresEquipe) => avec(["crm", "stats-conformite"], filtres),
  /** Le lot du conseiller connecté retrouvé au montage de l'app
   *  (poller applicatif). Ne PAS confondre avec etatLotEnrichissement
   *  ci-dessous : celui-ci ne fait que lire, jamais la requête qui tourne
   *  toutes les 3 s. */
  lotActifEnrichissement: () => ["crm", "enrichissement", "lot-actif"] as const,
  /** L'état d'UN lot précis - c'est cette requête, et elle seule,
   *  qui écrit (lance les paquets, résout les résultats). */
  etatLotEnrichissement: (lotId: string) =>
    ["crm", "enrichissement", "lot", lotId] as const,
};

/* ─── Invalidations croisées ─── */
/* Un geste d'écriture invalide par préfixe : toutes les variantes de
   paramètres (filtres d'équipe, pagination, tri) d'une même liste. */

function useInvaliderCrm() {
  const qc = useQueryClient();
  const invalider = (...cles: readonly (readonly unknown[])[]) => {
    cles.forEach((cle) => qc.invalidateQueries({ queryKey: cle }));
  };
  return {
    /** Écriture sur un lead : la liste et les stats de prospection bougent. */
    leads: () =>
      invalider(clesCrm.leads(), clesCrm.statsProspection()),
    /** Écriture sur le pipe : liste Prospects (et son badge) et kanban. */
    pipe: () => invalider(clesCrm.prospects(), clesCrm.kanban()),
    /** Perte ou réactivation : le pipe et les stats de prospection. */
    pipeEtStats: () =>
      invalider(clesCrm.prospects(), clesCrm.kanban(), clesCrm.statsProspection()),
    /** Pause : comme la perte, PLUS l'agenda - c'est le seul geste
     *  du pipe qui y écrit une ligne (la relance). */
    pause: () =>
      invalider(
        clesCrm.prospects(), clesCrm.kanban(), clesCrm.statsProspection(),
        clesCrm.rendezVousAVenir(),
      ),
    /** Potentiel écrit : ses agrégats vivent sur la liste et le kanban. */
    potentiels: (personneId: string) =>
      invalider(clesCrm.potentiels(personneId), clesCrm.prospects(), clesCrm.kanban()),
    /** Signature : le prospect sort du pipe, tout l'aval bouge.
     *
     *  LA CONTRE-SIGNATURE ÉLECTRONIQUE PASSE PAR ICI, pour que tout se
     *  mette à jour sans recharger. Sans elle, `EnveloppeEnCours` et le
     *  wizard invalidaient les documents, les enveloppes et les propositions, mais
     *  jamais les affaires. Or c'est à cet instant que le serveur crée
     *  l'affaire (`services/cycle_signature.naitre_affaire`) et pose sa
     *  conformité - le contrat signé n'apparaissait donc sous « Affaires
     *  signées » qu'au rechargement de la page, et le tiroir ouvert
     *  derrière montrait un état de conformité périmé.
     *
     *  `personneId` sert au seul cache qui en porte un, les documents
     *  réglementaires ; le reste s'invalide par préfixe. */
    signature: (personneId?: string) =>
      invalider(
        clesCrm.kanban(), clesCrm.prospects(), clesCrm.clients(),
        clesCrm.statsClients(), clesCrm.affaires(), clesCrm.statsAffaires(),
        clesCrm.potentiels(),
        // Une affaire de plus = 5 documents attendus de plus.
        clesCrm.statsConformite(),
        // Le tiroir d'affaire et la section « Signatures en cours ».
        clesCrm.affairesDetails(), clesCrm.affairesEnCours(),
        // La naissance d'une affaire écrit au journal.
        clesCrm.journal(),
        ...(personneId ? [clesCrm.documentsReglementaires(personneId)] : []),
        // Les questionnaires portent l'état de LEUR pièce : sans eux, la carte
        // « Remplis » resterait « Envoyé en signature » jusqu'au rechargement
        // pendant que le DER passe à « Signé ».
        ...(personneId ? [clesEnvoisQuestionnaires(personneId)] : []),
      ),
    /** Le journal fusionne les événements d'affaire : il suit.
     *  Sans personneId ici, tout le préfixe part. */
    affaires: () =>
      invalider(clesCrm.affaires(), clesCrm.statsAffaires(), clesCrm.journal()),
    /** Une interaction est une source du journal : il suit. */
    interactions: (personneId: string) =>
      invalider(clesCrm.interactions(personneId), clesCrm.journal(personneId)),
  };
}

/**
 * Ce qu'une signature change, exposé aux écrans du cycle de signature
 * électronique (`EnveloppeEnCours`, `EnveloppeSignatureWizard`).
 *
 * UN SEUL ENDROIT QUI SAIT. Chaque écran du cycle listait ses
 * propres invalidations, et aucun ne connaissait les affaires : une
 * contre-signature laissait le CRM en arrière d'un contrat. Le jour où un
 * troisième écran conclut une signature, il n'a plus à deviner la liste.
 */
export function useInvaliderSignature() {
  const inv = useInvaliderCrm();
  return inv.signature;
}

/* ─── Référentiels ─── */

export function useReferentielsEquipe() {
  return useQuery({
    queryKey: clesCrm.referentielsEquipe(),
    queryFn: async () => {
      const [conseillers, cabinets, reseaux] = await Promise.all([
        referentielConseillers(), referentielCabinets(), referentielReseaux(),
      ]);
      return {
        conseillers: conseillers.elements,
        cabinets: cabinets.elements,
        reseaux: reseaux.elements,
      };
    },
  });
}

export function useReferentielConseillers(actif = true) {
  return useQuery({
    queryKey: clesCrm.referentielConseillers(),
    queryFn: async () => (await referentielConseillers()).elements,
    enabled: actif,
  });
}

/* ─── Leads ─── */

/* LA LISTE PRÉCÉDENTE RESTE À L'ÉCRAN PENDANT QUE LA SUIVANTE ARRIVE.
   Sans elle, chaque page, tri, filtre
   ou frappe de recherche changeait la clé : le tableau de 25 lignes se
   repliait sur une ligne « Chargement… », la pagination disparaissait et
   les compteurs d'onglet passaient à « - », puis tout se redéployait.
   L'écran atténue ce qu'il montre tant que `isPlaceholderData` est vrai :
   il ne fait jamais passer l'ancienne réponse pour la nouvelle. */
const GARDER_PRECEDENTE = { placeholderData: keepPreviousData } as const;

export function useLeads(params: ParametresListerLeads, actif = true) {
  return useQuery({
    queryKey: clesCrm.leads(params),
    queryFn: () => listerLeads(params),
    enabled: actif,
    ...GARDER_PRECEDENTE,
  });
}

export function useStatsProspection(
  filtres: FiltresEquipe & Periode & { base?: "cohorte" | "activite" } = {},
  actif = true,
) {
  return useQuery({
    queryKey: clesCrm.statsProspection(filtres),
    queryFn: () => statsProspection(filtres),
    enabled: actif,
    ...GARDER_PRECEDENTE,
  });
}

export function useCreerLead() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: (corps: CreerLeadCorps) => creerLead(corps),
    onSuccess: () => inv.leads(),
  });
}

export function useImporterLeads() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: (corps: ImporterLeadsCorps) => importerLeads(corps),
    onSuccess: () => inv.leads(),
  });
}

export function useModifierLead() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; corps: PatchLeadCorps }) =>
      modifierLead(id, corps),
    onSuccess: () => inv.leads(),
  });
}

/** Le journal d'appels d'un lead, du plus récent au plus ancien. */
export function useAppelsLead(leadId: string | null, actif = true) {
  return useQuery({
    queryKey: clesCrm.appelsLead(leadId ?? ""),
    queryFn: () => listerAppelsLead(leadId as string),
    enabled: actif && !!leadId,
  });
}

/** Enregistrer un appel. Il change le statut, la relance et
 *  l'archivage du lead, et il compte dans les tuiles : la liste, les stats et
 *  le journal de CE lead bougent ensemble. */
export function useEnregistrerAppel() {
  const inv = useInvaliderCrm();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; corps: EnregistrerAppelCorps }) =>
      enregistrerAppelLead(id, corps),
    onSuccess: (_lead, { id }) => {
      inv.leads();
      qc.invalidateQueries({ queryKey: clesCrm.appelsLead(id) });
    },
  });
}

/** « Annuler la dernière action » : supprime le dernier appel, le serveur
 *  recalcule l'état du lead depuis le précédent. */
export function useAnnulerDernierAppel() {
  const inv = useInvaliderCrm();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => annulerDernierAppelLead(id),
    onSuccess: (_lead, id) => {
      inv.leads();
      qc.invalidateQueries({ queryKey: clesCrm.appelsLead(id) });
    },
  });
}

/** Supprimer un LEAD saisi par erreur, depuis l'onglet des leads.
 *
 *  LA MÊME ROUTE que la suppression de fiche (`DELETE /personnes/{id}`) :
 *  un lead EST une personne, et lui en donner une seconde aurait
 *  fait deux jeux de garde-fous à tenir d'accord. Le serveur refuse (409)
 *  dès qu'elle porte une trace opposable ; le message remonte tel quel.
 *
 *  `inv.leads()` invalide aussi les stats de prospection : un lead supprimé
 *  qui y resterait compté ferait chercher une ligne qui n'existe plus. */
export function useSupprimerLead() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: (id: string) => supprimerPersonne(id),
    onSuccess: () => inv.leads(),
  });
}

export function usePromouvoirLead() {
  const inv = useInvaliderCrm();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; corps: PromouvoirLeadCorps }) =>
      promouvoirLead(id, corps),
    onSuccess: (_reponse, { id }) => {
      inv.leads();
      inv.pipe();
      /* LE RENDEZ-VOUS DE LA FICHE. La promotion crée une ligne
         d'agenda, et depuis que la conversion se fait AUSSI depuis la
         fiche, la section « Rendez-vous » est sous les yeux du conseiller au
         moment du geste : mesuré au navigateur, elle restait sur « Aucun
         rendez-vous pour l'instant » alors qu'il venait d'en poser un, et il
         fallait recharger la page. Depuis la liste, l'écran ne la montrait
         pas : rien ne l'avait donc jamais dit. */
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(id) });
      /* « Passer en prospect » reste sur la même fiche (même
         identifiant) ; le badge d'étape et l'état de pipe se relisent. */
      qc.invalidateQueries({ queryKey: ["parcours-vente", id] });
      qc.invalidateQueries({ queryKey: clesCrm.potentiels(id) });
    },
  });
}

export function useInteractions(personneId: string | null, actif = true) {
  return useQuery({
    queryKey: clesCrm.interactions(personneId ?? ""),
    queryFn: () => listerInteractions(personneId as string),
    enabled: actif && !!personneId,
  });
}

export function useAjouterInteraction() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ personneId, texte }: { personneId: string; texte: string }) =>
      ajouterInteraction(personneId, { texte }),
    onSuccess: (_donnee, { personneId }) => inv.interactions(personneId),
  });
}

/* ─── Prospects et pipe ─── */

export function useProspects(params: ParametresListerProspects, actif = true) {
  return useQuery({
    queryKey: clesCrm.prospects(params),
    queryFn: () => listerProspects(params),
    enabled: actif,
    ...GARDER_PRECEDENTE,
  });
}

export function useBadgeProspects(params: ParametresListerProspects, actif: boolean) {
  return useQuery({
    queryKey: clesCrm.badgeProspects(params),
    queryFn: () => listerProspects(params),
    enabled: actif,
    ...GARDER_PRECEDENTE,
  });
}

export function useKanban(params: ParametresKanban = {}, actif = true) {
  return useQuery({
    queryKey: clesCrm.kanban(params),
    queryFn: () => kanban(params),
    enabled: actif,
    ...GARDER_PRECEDENTE,
  });
}

export function usePotentiels(personneId: string | null | undefined) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: clesCrm.potentiels(personneId ?? ""),
    queryFn: () => listerPotentiels(personneId as string),
    enabled: !!personneId,
    // Un 404 dit « personne hors périmètre ou inexistante » : le rejouer ne
    // change rien. Les autres échecs gardent la règle du client de requêtes.
    retry: (echecs, erreur) => {
      if (erreur instanceof ApiError && erreur.status === 404) return false;
      const regle = qc.getDefaultOptions().queries?.retry ?? 3;
      if (typeof regle === "function") return regle(echecs, erreur);
      return typeof regle === "number" ? echecs < regle : regle;
    },
  });
}

export function useCreerProspect() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: (corps: CreerProspectCorps) => creerProspect(corps),
    onSuccess: () => inv.pipe(),
  });
}

export function useChangerEtape() {
  const inv = useInvaliderCrm();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; corps: ChangerEtapeCorps }) =>
      changerEtape(id, corps),
    onSuccess: (_donnee, { id }) => {
      inv.pipe();
      // Le journal de la personne suit l'avancée.
      qc.invalidateQueries({ queryKey: clesCrm.journal(id) });
    },
  });
}

export function useReporterRdv() {
  const qc = useQueryClient();
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, dateRdv, heureRdv }: { id: string; dateRdv: string; heureRdv: string | null }) =>
      reporterRdv(id, { date_rdv: dateRdv, heure_rdv: heureRdv }),
    /* Le report écrit une ligne au journal
       et nomme le nouveau rendez-vous « bis » : la fiche suit le pipe. */
    onSuccess: (_r, { id }) => {
      inv.pipe();
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(id) });
      qc.invalidateQueries({ queryKey: clesCrm.journal(id) });
      qc.invalidateQueries({ queryKey: clesCrm.rendezVousAVenir() });
    },
  });
}

export function useDeclarerNoShow() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, motif }: { id: string; motif: MotifNonHonore }) =>
      declarerNoShow(id, { motif }),
    onSuccess: () => inv.pipe(),
  });
}

export function useReactiverProspect() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: (id: string) => reactiverProspect(id),
    onSuccess: () => inv.pipeEtStats(),
  });
}

export function usePerdreProspect() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, motif, issue, commentaire }: {
      id: string; motif: MotifPerte; issue: IssuePerte; commentaire: string;
    }) => perdreProspect(id, { motif, issue, commentaire }),
    onSuccess: () => inv.pipeEtStats(),
  });
}

// La pause sort du pipe comme la perte, elle invalide donc
// exactement les mêmes vues (liste, kanban, totaux, agenda).
export function useMettreEnPauseProspect() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, dateRelance }: { id: string; dateRelance: string }) =>
      mettreEnPauseProspect(id, { date_relance: dateRelance }),
    onSuccess: () => inv.pause(),
  });
}

/** Rsign : le dossier est marqué signé et sort du pipe. La fiche se relit
 *  (badge d'étape, journal, potentiels). */
export function useSignerProspect() {
  const inv = useInvaliderCrm();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; corps: SignerProspectCorps }) =>
      signerProspect(id, corps),
    onSuccess: (_donnee, { id }) => {
      inv.pipeEtStats();
      qc.invalidateQueries({ queryKey: clesCrm.potentiels(id) });
      qc.invalidateQueries({ queryKey: clesCrm.journal(id) });
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(id) });
      qc.invalidateQueries({ queryKey: ["parcours-vente", id] });
    },
  });
}

/* ─── Business potentiel ─── */

export function useCreerPotentiels() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ personneId, corps }: { personneId: string; corps: CreerPotentielsCorps }) =>
      creerPotentiels(personneId, corps),
    onSuccess: (_donnee, { personneId }) => inv.potentiels(personneId),
  });
}

export function useModifierPotentiel() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id, corps }: { id: string; personneId: string; corps: PatchPotentielCorps }) =>
      modifierPotentiel(id, corps),
    onSuccess: (_donnee, { personneId }) => inv.potentiels(personneId),
  });
}

export function useSupprimerPotentiel() {
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ id }: { id: string; personneId: string }) => supprimerPotentiel(id),
    onSuccess: (_donnee, { personneId }) => inv.potentiels(personneId),
  });
}

/* ─── Fiche : rendez-vous, journal, dossier réglementaire ─── */

export function useRendezVousPersonne(personneId: string) {
  return useQuery({
    queryKey: clesCrm.rendezVous(personneId),
    queryFn: () => listerRendezVousPersonne(personneId),
  });
}

/** Le report d'une ligne de la fiche. Il écrit une
 *  ligne au journal et déplace le prochain rendez-vous du pipe : les deux
 *  bougent avec l'historique. */
export function useReporterRendezVous(personneId: string) {
  const qc = useQueryClient();
  const inv = useInvaliderCrm();
  return useMutation({
    mutationFn: ({ rdvId, dateRdv, heureRdv }: { rdvId: string; dateRdv: string; heureRdv: string | null }) =>
      reporterRendezVous(rdvId, { date_rdv: dateRdv, heure_rdv: heureRdv }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(personneId) });
      qc.invalidateQueries({ queryKey: clesCrm.journal(personneId) });
      qc.invalidateQueries({ queryKey: clesCrm.rendezVousAVenir() });
      inv.pipe();
    },
  });
}

/**
 * La ligne renvoyée par le PATCH est écrite dans le cache avant
 * l'invalidation : sans ça, la liste garde l'ancien texte le temps du
 * rechargement et une réouverture immédiate rouvre l'éditeur sur la
 * valeur d'avant.
 */
export function useModifierCommentaireRdv(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rdvId, commentaire }: { rdvId: string; commentaire: string | null }) =>
      modifierCommentaireRendezVous(rdvId, commentaire),
    onSuccess: (majour) => {
      qc.setQueryData<ListeElements<ElementRendezVous>>(
        clesCrm.rendezVous(personneId),
        (ancien) =>
          ancien && {
            ...ancien,
            elements: ancien.elements.map((e) => (e.id === majour.id ? majour : e)),
          },
      );
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(personneId) });
    },
  });
}

/* Même patron que `useModifierCommentaireRdv` : la ligne renvoyée par le PATCH est écrite dans le cache
   avant l'invalidation. */
export function useRenommerRendezVous(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rdvId, titre }: { rdvId: string; titre: string | null }) =>
      renommerRendezVous(rdvId, titre),
    onSuccess: (majour) => {
      qc.setQueryData<ListeElements<ElementRendezVous>>(
        clesCrm.rendezVous(personneId),
        (ancien) =>
          ancien && {
            ...ancien,
            elements: ancien.elements.map((e) => (e.id === majour.id ? majour : e)),
          },
      );
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(personneId) });
    },
  });
}

/* Idem, pour l'annulation manuelle d'un rendez-vous hors pipe :
   aucune suppression, le back pose `annule`. */
export function useAnnulerRendezVous(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (rdvId: string) => annulerRendezVous(rdvId),
    onSuccess: (majour) => {
      qc.setQueryData<ListeElements<ElementRendezVous>>(
        clesCrm.rendezVous(personneId),
        (ancien) =>
          ancien && {
            ...ancien,
            elements: ancien.elements.map((e) => (e.id === majour.id ? majour : e)),
          },
      );
      qc.invalidateQueries({ queryKey: clesCrm.rendezVous(personneId) });
    },
  });
}

/** La réassignation touche toutes les listes scopées conseiller
 *  (leads, prospects, kanban, clients, base client) et la fiche. */
export function useReassignerConseiller(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (conseillerId: string | null) =>
      reassignerConseiller(personneId, conseillerId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fiche-patrimoniale", personneId] });
      qc.invalidateQueries({ queryKey: ["crm"] });
      qc.invalidateQueries({ queryKey: ["base-client"] });
    },
  });
}

/* ─── Analyse IA des rendez-vous ─── */

/**
 * Le back écrit tout lui-même au fil de l'analyse (résumé appendu au compte
 * rendu du rendez-vous, bilan patrimonial, propositions en attente) : au
 * succès, rien n'est posé dans le cache, on invalide les lectures et tout se
 * recharge.
 */
function invaliderApresAnalyse(qc: QueryClient, personneId: string) {
  qc.invalidateQueries({ queryKey: clesCrm.rendezVous(personneId) });
  // Toutes les fiches : l'écran d'un foyer montre celle du porteur, pas
  // forcément celle de la personne du rendez-vous.
  qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
  qc.invalidateQueries({ queryKey: clesCrm.propositionsTranscript(personneId) });
}

export function useAnalyserTranscriptRdv(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rdvId, transcript }: { rdvId: string; transcript: string }) =>
      analyserTranscriptRendezVous(personneId, rdvId, transcript),
    onSuccess: () => invaliderApresAnalyse(qc, personneId),
  });
}

export function useAnalyserAudioRdv(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rdvId, fichier }: { rdvId: string; fichier: File }) =>
      analyserAudioRendezVous(personneId, rdvId, fichier),
    onSuccess: () => invaliderApresAnalyse(qc, personneId),
  });
}

export function useAnalyserTranscriptPdfRdv(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ rdvId, fichier }: { rdvId: string; fichier: File }) =>
      analyserTranscriptPdfRendezVous(personneId, rdvId, fichier),
    onSuccess: () => invaliderApresAnalyse(qc, personneId),
  });
}

export function usePropositionsTranscript(personneId: string) {
  return useQuery({
    queryKey: clesCrm.propositionsTranscript(personneId),
    queryFn: () => listerPropositionsTranscript(personneId),
    enabled: !!personneId,
  });
}

/** Les champs extraits des pièces déposées de la personne. */
export function usePropositionsExtraction(personneId: string) {
  return useQuery({
    queryKey: clesCrm.propositionsExtraction(personneId),
    queryFn: () => listerPropositionsExtraction(personneId),
    enabled: !!personneId,
  });
}

/** Adopter ou confirmer écrit le bilan côté serveur : la fiche suit. */
export function useActionPropositionTranscript(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      propositionId, action,
    }: { propositionId: string; action: ActionPropositionTranscript }) =>
      agirSurPropositionTranscript(propositionId, action),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.propositionsTranscript(personneId) });
      // Toutes les fiches, comme `invaliderApresAnalyse`. Sur une société,
      // la fiche et ses bénéficiaires effectifs suivent (une confirmation de
      // bénéficiaire crée une fiche et sa liaison).
      qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
      qc.invalidateQueries({ queryKey: ["fiche-societe"] });
      qc.invalidateQueries({ queryKey: ["societe"] });
    },
  });
}

export function useJournal(personneId: string, page: number, parPage: number) {
  return useQuery({
    queryKey: clesCrm.journal(personneId, page),
    queryFn: () => listerJournal(personneId, { page, par_page: parPage }),
  });
}

/**
 * Le contenu d'un mail du journal, lu SEULEMENT au clic (`mailId`
 * nul tant que rien n'est ouvert). C'est tout l'intérêt de l'endpoint
 * dédié : la liste ne transporte pas vingt-cinq corps de mail par page.
 *
 * `staleTime: Infinity` : un mail parti est figé, le relire ne rendrait
 * jamais autre chose.
 */
export function useMailJournal(personneId: string, mailId: string | null) {
  return useQuery({
    queryKey: clesCrm.mailJournal(personneId, mailId ?? ""),
    queryFn: () => lireMailJournal(personneId, mailId as string),
    enabled: mailId !== null,
    staleTime: Infinity,
  });
}

/* ─── Relance de pièces proposée au CGP ─── */
/* Pas de staleTime : l'état se recalcule au montage de la fiche, comme
   celui du lien de dépôt. Aucun signal serveur n'existe (un dépôt du
   client éteint la proposition sans rien pousser au front). */

export function useRelanceProposee(personneId: string) {
  return useQuery({
    queryKey: clesCrm.relanceProposee(personneId),
    queryFn: () => etatRelanceProposee(personneId),
    enabled: !!personneId,
  });
}

/** Le clic « Envoyer la relance » : le mail est posé dans la file des envois.
 *  La proposition disparaît (relecture de l'état) et le journal montrera
 *  le mail envoyé : les deux sont invalidés. */
export function useEnvoyerRelanceProposee(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => envoyerRelanceProposee(personneId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.relanceProposee(personneId) });
      qc.invalidateQueries({ queryKey: clesCrm.journal(personneId) });
    },
  });
}

/** La relance d'après-rendez-vous. Le serveur dit s'il y a lieu de
 *  relancer et rend le mail tout prêt, comme la relance de pièces. */
export function useRelanceApresRdv(personneId: string) {
  return useQuery({
    queryKey: clesCrm.relanceApresRdv(personneId),
    queryFn: () => etatRelanceApresRdv(personneId),
    enabled: !!personneId,
  });
}

/** Le clic « Envoyer la relance » d'après-rendez-vous. Invalide AUSSI les
 *  rendez-vous : la proposition se calcule sur eux, et une replanification
 *  faite dans un autre onglet doit faire disparaître l'encart. */
export function useEnvoyerRelanceApresRdv(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => envoyerRelanceApresRdv(personneId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.relanceApresRdv(personneId) });
      qc.invalidateQueries({ queryKey: clesCrm.journal(personneId) });
    },
  });
}

/* ─── Lien de dépôt de pièces ─── */
/* Pas de staleTime : l'état du lien et le badge se rafraîchissent au
   retour sur la fiche par le refetch au montage, aucun signal serveur
   n'existe (le badge « pièces reçues » se déduit des dates). */

export function useEtatLienDepot(personneId: string) {
  return useQuery({
    queryKey: clesCrm.lienDepot(personneId),
    queryFn: () => etatLienDepot(personneId),
    enabled: !!personneId,
  });
}

/** Obtenir ou créer (POST) : rend le lien vivant
 *  tel quel, n'en crée un que s'il n'y en a aucun. `renouveler: true` :
 *  révoque et remplace (bouton Renouveler, geste explicite). Le jeton est
 *  relisible ensuite via le GET d'état (chemin), invalidé ici. */
export function useGenererLienDepot(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (options: { renouveler?: boolean } = {}) =>
      genererLienDepot(personneId, options),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.lienDepot(personneId) });
    },
  });
}

export function useRevoquerLienDepot(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => revoquerLienDepot(personneId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesCrm.lienDepot(personneId) });
    },
  });
}

/** Le choix du CGP parmi le référentiel de pièces (migration 0147). */
export function usePiecesDemandees(personneId: string) {
  return useQuery({
    queryKey: clesCrm.piecesDemandees(personneId),
    queryFn: () => piecesDemandees(personneId),
    enabled: !!personneId,
  });
}

/** Fige le choix : invalide aussi le lien de dépôt, dont
 *  `pieces_manquantes` suit la même source (`relances_pieces.
 *  attendues_manquantes`) - sans quoi le bloc de la fiche resterait sur
 *  l'ancien calcul jusqu'au prochain montage. */
export function useDefinirPiecesDemandees(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pieces: string[]) => definirPiecesDemandees(personneId, pieces),
    onSuccess: (donnees) => {
      qc.setQueryData(clesCrm.piecesDemandees(personneId), donnees);
      qc.invalidateQueries({ queryKey: clesCrm.lienDepot(personneId) });
    },
  });
}

/* ─── Propositions issues des pièces déposées ─── */

/** Nommer une pièce déposée sans type : elle devient analysable.
 *  Invalide la liste des pièces, dont le libellé métier vient du serveur. */
export function useRetyperPiece(personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ pieceId, typePiece }: { pieceId: string; typePiece: string }) =>
      retyperPiece(pieceId, typePiece),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm"] });
      qc.invalidateQueries({ queryKey: clesCrm.piecesDossier(personneId) });
    },
  });
}

/** Les propositions issues de la lecture des pièces, TOUS statuts : le
 *  bandeau filtre lui-même sur `proposee` et sur sa section. Pas de
 *  staleTime : le refetch au montage suffit, l'analyse d'une pièce n'émet
 *  aucun signal serveur. */
export function usePropositionsPieces(personneId: string) {
  return useQuery({
    queryKey: clesCrm.propositionsPieces(personneId),
    queryFn: () => listerPropositionsPieces(personneId),
    enabled: !!personneId,
  });
}

/** Lance la lecture d'une pièce. Les verdicts de conformité et les
 *  propositions naissent du même appel : on invalide les deux (la pièce
 *  porte ses verdicts, la personne ses propositions). */
export function useAnalyserPiece(_personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pieceId: string) => analyserPiece(pieceId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm"] });
      // Toutes les fiches, comme `invaliderApresAnalyse`.
      qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
    },
  });
}

/**
 * Accepter ou refuser une proposition de pièce.
 *
 * Accepter un champ CIBLE écrit une colonne de `personne` (nom, prénom,
 * date de naissance, ville, code postal) : ce n'est pas qu'un champ du
 * bilan, c'est l'identité qui s'affiche dans toutes les listes CRM. D'où
 * l'invalidation large (le préfixe « crm » couvre les propositions
 * elles-mêmes et le compteur de la section des pièces).
 */
export function useActionPropositionPiece(_personneId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      propositionId, action,
    }: { propositionId: string; action: "accepter" | "refuser" }) =>
      action === "accepter"
        ? accepterPropositionPiece(propositionId)
        : refuserPropositionPiece(propositionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["crm"] });
      // Toutes les fiches, comme `invaliderApresAnalyse`.
      qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
    },
  });
}

/* ─── Recherche globale ─── */

export function useRechercheCrm(terme: string, actif: boolean) {
  return useQuery({
    queryKey: clesCrm.recherche(terme),
    queryFn: () => rechercherCrm(terme),
    enabled: actif && terme.length > 0,
  });
}
