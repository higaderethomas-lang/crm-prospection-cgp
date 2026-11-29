import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useFiltresEquipeUrl } from "@/hooks/useFiltresEquipeUrl";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { format } from "date-fns";
import {
  Search, Calendar, Upload, UserPlus, ArrowRight, ArrowLeft,
  Users, PhoneCall, CalendarCheck, CalendarClock, Loader2,
  ArchiveRestore, MoreVertical, XCircle,
  AlarmClock, CalendarX, PauseCircle, PlayCircle, UserRound,
  CheckCircle2, Zap,
} from "lucide-react";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { BarreFiltresEquipe } from "@/components/crm/BarreFiltresEquipe";
import { AjouterLeadModal } from "@/components/crm/AjouterLeadModal";
import { ImportLeadsModal } from "@/components/crm/ImportLeadsModal";
import { StatutLeadMenu } from "@/components/crm/StatutLeadMenu";
import { BasculeVueLeads, type VueLeadsCrm } from "@/components/crm/BasculeVueLeads";
import { FiltreProspects, type EtapeFiltreProspects } from "@/components/crm/FiltreProspects";
import { MoveStepModal } from "@/components/crm/MoveStepModal";
import { NoShowModal } from "@/components/crm/NoShowModal";
import { PauseModal } from "@/components/crm/PauseModal";
import { PerteModal } from "@/components/crm/PerteModal";
import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { ProspectionStats } from "@/components/crm/ProspectionStats";
import { SelecteurPeriode } from "@/components/crm/SelecteurPeriode";
import { PERIODES_CRM, plagePeriodeCrm, type PeriodeCrm } from "@/lib/analytics";
import { RelanceModal } from "@/components/crm/RelanceModal";
import { ReporterRdvModal } from "@/components/crm/ReporterRdvModal";
import {
  ETAPES_AVEC_BUSINESS, couleurEtape, descriptionEtape,
  etapeAdjacente, filtrerParPalier, libelleCourtEtape, reperesConseillers, sommePotentiels,
  type PalierDossier,
} from "@/lib/pipe";
import { PipeBusinessStats } from "@/components/crm/PipeBusinessStats";
import { LegendeTailleDossier, ProspectCard } from "@/components/crm/ProspectCard";
import { StepSummary } from "@/components/crm/StepSummary";
import { ApercuEtapePipe } from "@/components/crm/ApercuEtapePipe";
import { ModaleBusinessPotentiel } from "@/components/crm/BusinessPotentielSection";
import { SignatureDossierModal } from "@/components/crm/SignatureDossierModal";
import { Skeleton } from "@/components/ui/skeleton";
import { messageErreur } from "@/lib/erreurs";
import { PastilleEtape } from "@/components/crm/PastilleEtape";
import { BadgePerdu } from "@/components/crm/BadgePerdu";
import { LigneErreur } from "@/components/crm/LigneErreur";
import { LigneChargement } from "@/components/crm/LigneChargement";
import { MarqueSociete } from "@/components/crm/MarqueSociete";
import { TelephoneAvecPays } from "@/components/crm/TelephoneAvecPays";
import { EntreeDansLePipe } from "@/components/crm/EntreeDansLePipe";
import { LeadDetailDrawer } from "@/components/crm/LeadDetailDrawer";
import { AddProspectModal } from "@/components/crm/AddProspectModal";
import { TablePagination, PAGE_SIZE } from "@/components/crm/TablePagination";
import { SortableHead, type SortState } from "@/components/crm/SortableHead";
import BandeauRefus, { refusChargement } from "@/components/commun/BandeauRefus";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { dateCourte, dateHeureParis, dateMoyenne, euros, heureCourte, jourDeParis, montantCompact, nombreGroupe } from "@/lib/formats";
import { ilYa, resultatAppel } from "@/lib/statuts-lead";
import {
  type ParametresListerLeads, type ParametresListerProspects,
  type TriLeads, type TriProspects,
} from "@/lib/api";
import {
  useBadgeProspects, useChangerEtape, useCreerLead,
  useDeclarerNoShow, useImporterLeads, useKanban,
  useLeads, useMettreEnPauseProspect, useModifierLead, usePerdreProspect,
  usePromouvoirLead, useProspects, useReactiverProspect,
  useReferentielsEquipe, useReporterRdv, useSignerProspect,
  useStatsProspection,
} from "@/hooks/useCrm";
import {
  ETAPES_ORDRE,
  type CreerLeadCorps, type EtapeOpportunite,
  type ImporterLeadsLigne, type Lead,
  type IssuePerte, type MotifNonHonore, type MotifPerte, type Ordre, type OriginePersonne,
  type Prospect,
} from "@/lib/api-types";
import { nomComplet, nomDeLigne } from "@/lib/noms";
import {
  CELLULE_EXTENSIBLE, GOUTTIERE_DE_LISTE, GOUTTIERE_DE_LISTE_DENSE, LIGNE_DE_LISTE, LIGNE_SECONDAIRE, TEXTE_EXTENSIBLE,
} from "@/lib/densite-listes";
import { PastilleConseiller } from "@/components/crm/PastilleConseiller";
import { useEcritureDossier, useMoi } from "@/hooks/useMoi";
import { cheminFicheDepuis } from "@/lib/chemins";
import { isoAujourdhui } from "@/lib/date-locale";

/* Les valeurs du filtre Prospects qui ne désignent pas une étape du pipe :
   elles ne partent jamais dans `etape`, elles ont leur propre
   paramètre serveur. */
type FiltreHorsEtape = Exclude<EtapeFiltreProspects, EtapeOpportunite>;
const CLE_PERIODE_CRM = "crm.periode";
function periodeMemorisee(): string | null {
  try {
    return window.localStorage.getItem(CLE_PERIODE_CRM);
  } catch {
    return null;
  }
}
function memoriserPeriode(valeur: PeriodeCrm): void {
  try {
    window.localStorage.setItem(CLE_PERIODE_CRM, valeur);
  } catch {
    // Stockage indisponible : la période vaut pour la visite.
  }
}

/** Les onglets de « CRM & prospection ». */
const ONGLETS_CRM = ["leads", "prospects", "pipe"] as const;

const FILTRES_HORS_ETAPE: FiltreHorsEtape[] = [
  "all", "perdus", "en_pause", "hors_pipe", "signes",
];
const estFiltreHorsEtape = (f: EtapeFiltreProspects): f is FiltreHorsEtape =>
  (FILTRES_HORS_ETAPE as EtapeFiltreProspects[]).includes(f);

/* Celles qui désignent une population HORS du pipe. Elles commandent deux
   choses : la vue par défaut les masque (`actifs`), et le bandeau de
   business potentiel se tait, parce qu'il ne porte que le pipe `en_cours`
   et décrirait un autre périmètre que la liste affichée dessous. */
const FILTRES_HORS_PIPE: EtapeFiltreProspects[] = [
  "perdus", "en_pause", "hors_pipe", "signes",
];
const estFiltreHorsPipe = (f: EtapeFiltreProspects) => FILTRES_HORS_PIPE.includes(f);

/* CE QUI EST À L'ÉCRAN PENDANT QU'ARRIVE LA SUITE : la réponse précédente reste en place, atténuée, au lieu
   d'un tableau replié sur « Chargement… ». L'atténuation dit « en cours de
   mise à jour » sans rien faire bouger. */
function attenuation(q: { isPlaceholderData: boolean }) {
  return cn("transition-opacity duration-150", q.isPlaceholderData && "opacity-60");
}

/* LE COMPTEUR D'ONGLET, UNE SEULE DÉFINITION : la pastille était recopiée quatre fois en ligne, et « Pipe
   commercial » était le seul onglet sans compte. Le pipe compte ses cartes
   en cours (`kanban.totaux.nb_prospects`). */
function CompteurOnglet({ valeur }: { valeur: number | undefined }) {
  return (
    <span className="ml-1 h-5 min-w-[20px] rounded-full bg-foreground/10 flex items-center justify-center text-xs font-semibold px-1.5">
      {valeur == null ? "-" : nombreGroupe(valeur, 0)}
    </span>
  );
}

// Tri serveur : la clé de SortableHead EST le nom du champ triable.
function triServeur<T extends string>(sort: SortState): { tri?: T; ordre?: Ordre } {
  return sort ? { tri: sort.key as T, ordre: sort.dir } : {};
}

// Une mutation peut faire passer le total sous la page courante (archivage
// depuis la page 2, signature...) : on redescend sur la dernière page servie.
function useClampPage(total: number | undefined, page: number, setPage: (p: number) => void) {
  useEffect(() => {
    if (total == null) return;
    const dernierePage = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (page > dernierePage) setPage(dernierePage);
  }, [total, page, setPage]);
}


/* ═══════════════════════════════════════════════════════════
   MAIN COMPONENT
   ═══════════════════════════════════════════════════════════ */

/**
 * La date de la prochaine action d'un lead (RDV pris ou relance), avec ce qui
 * dit si elle est passée.
 *
 * L'heure vient du JOURNAL (`dernier_appel.date_prevue`). Mais la modale de
 * relance reprogramme par `date_relance` sans écrire d'appel : quand le jour
 * de `date_relance` n'est plus celui de la date prévue, c'est elle, plus
 * récente, qui fait foi (sans heure).
 */
function prochaineDate(lead: Lead): { iso: string; avecHeure: boolean; enRetard: boolean } | null {
  if (lead.statut_lead !== "rdv_pris" && lead.statut_lead !== "a_rappeler") return null;
  // Une date prévue n'est celle du statut que si elle vient du bon appel.
  const bonAppel = lead.dernier_appel?.resultat === (lead.statut_lead === "rdv_pris" ? "rdv" : "a_relancer");
  const prevue = bonAppel ? (lead.dernier_appel?.date_prevue ?? null) : null;
  if (prevue && !(lead.statut_lead === "a_rappeler" && lead.date_relance && jourDeParis(new Date(prevue)) !== lead.date_relance)) {
    return { iso: prevue, avecHeure: true, enRetard: new Date(prevue).getTime() < Date.now() };
  }
  if (lead.statut_lead === "a_rappeler" && lead.date_relance) {
    return { iso: lead.date_relance, avecHeure: false, enRetard: lead.date_relance < isoAujourdhui() };
  }
  return null;
}

/** La société d'un lead : sa holding ou société saisie,
 *  ou, pour un lead qui EST une société (jeu des KPIs), sa raison sociale en
 *  capitales. Elle se lisait dans la colonne Dirigeant. */
function societeDuLead(lead: Pick<Lead, "nature" | "nom" | "entreprise">): string | null {
  if (lead.entreprise) return lead.entreprise;
  return lead.nature === "morale" ? (lead.nom ?? "").toLocaleUpperCase("fr-FR") || null : null;
}

/** « Pris le » sur deux lignes : la date, puis l'heure en gris.
 *  « 26/11/2026 à 14h30 » d'un tenant imposait 105 px à la colonne. */
function DateSurHeure({ valeur }: { valeur: string }) {
  const [jour, heure] = dateHeureParis(valeur).split(" à ");
  return (
    <>
      <span className="block">{jour}</span>
      {heure && <span className="block text-muted-foreground">{heure}</span>}
    </>
  );
}

export default function CRM() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [rechercheDifferee, setRechercheDifferee] = useState("");
  // Onglet actif dans l'URL (?tab=) : "retour arrière" depuis une fiche
  // (navigate(-1)) retrouve l'onglet quitté, pas toujours Leads par défaut.
  const [searchParams, setSearchParams] = useSearchParams();
  /* « clients » (Clients signés) n'existe plus : un lien ancien
     retombe sur Leads au lieu d'un écran vide. */
  const ongletDemande = searchParams.get("tab");
  const activeTab = ongletDemande && (ONGLETS_CRM as readonly string[]).includes(ongletDemande)
    ? ongletDemande
    : "leads";
  /* La FUSION, et non le remplacement : `setSearchParams({ tab })`
     reecrivait la chaine entiere, ce qui effacerait le perimetre d'equipe -
     desormais dans l'adresse lui aussi - au premier clic d'onglet. */
  const setActiveTab = (tab: string) =>
    setSearchParams(
      (courants) => {
        const suivants = new URLSearchParams(courants);
        suivants.set("tab", tab);
        return suivants;
      },
      { replace: true },
    );
  /* « Mes leads » ou « Pot commun » à la place du filtre par statut. */
  const [vueLeads, setVueLeads] = useState<VueLeadsCrm>("mes_leads");
  /* LA PÉRIODE DES ONGLETS : tuiles ET
     listes, « Tout » par défaut. Dans l'ADRESSE comme l'onglet : le retour
     d'une fiche la retrouve. Leads par arrivée du lead, Prospects et Pipe
     par entrée dans le pipe. */
  /* Et dans le NAVIGATEUR : le retour d'une fiche
     passe par un chemin fixe (`/crm?tab=...`) qui n'emporte pas `?periode=`.
     La dernière période choisie reste donc posée jusqu'à ce que l'utilisateur en change. */
  const periodeDemandee = searchParams.get("periode") ?? periodeMemorisee();
  const periode: PeriodeCrm = periodeDemandee && (PERIODES_CRM as readonly string[]).includes(periodeDemandee)
    ? (periodeDemandee as PeriodeCrm)
    : "tout";
  const setPeriode = (valeur: PeriodeCrm) => {
    memoriserPeriode(valeur);
    setSearchParams(
      (courants) => {
        const suivants = new URLSearchParams(courants);
        if (valeur === "tout") suivants.delete("periode");
        else suivants.set("periode", valeur);
        return suivants;
      },
      { replace: true },
    );
  };
  // Les chaînes ne changent qu'au changement de jour : clés de cache stables.
  const plage = plagePeriodeCrm(periode, new Date());
  /* `?etape=` : le pipe valorisé du tableau de bord ouvre la liste filtrée
     sur l'étape cliquée. */
  const [etapeFiltre, setEtapeFiltre] = useState<EtapeFiltreProspects>(() => {
    const etape = searchParams.get("etape");
    return etape && (ETAPES_ORDRE as string[]).includes(etape) ? (etape as EtapeOpportunite) : "all";
  });
  const [importOpen, setImportOpen] = useState(false);
  const [ajoutLeadOpen, setAjoutLeadOpen] = useState(false);
  const [rdvLead, setRdvLead] = useState<Lead | null>(null);
  const [detailLead, setDetailLead] = useState<Lead | null>(null);
  const [leadEnCours, setLeadEnCours] = useState<string | null>(null);
  const [relanceLead, setRelanceLead] = useState<Lead | null>(null);
  const [reportProspect, setReportProspect] = useState<Prospect | null>(null);
  const [noShowProspect, setNoShowProspect] = useState<Prospect | null>(null);
  const [perteProspect, setPerteProspect] = useState<Prospect | null>(null);
  const [pauseProspect, setPauseProspect] = useState<Prospect | null>(null);
  const [addProspectOpen, setAddProspectOpen] = useState(false);
  const [moveStepData, setMoveStepData] = useState<{ prospectId: string; direction: "forward" | "backward" } | null>(null);
  // L'id de la carte en cours de glissement, le temps du drag ; rien n'est
  // jamais réordonné en local, la carte « revient à sa place » parce
  // qu'aucune liste n'a bougé tant que la modale n'est pas confirmée.
  const [draggedProspectId, setDraggedProspectId] = useState<string | null>(null);
  // La colonne sous le pointeur, et la carte qui vient de changer d'étape,
  // signalée 1,2 s dans sa nouvelle colonne pour que l'œil la retrouve.
  const [colonneSurvolee, setColonneSurvolee] = useState<EtapeOpportunite | null>(null);
  const [carteDeplaceeId, setCarteDeplaceeId] = useState<string | null>(null);
  // Le palier choisi dans la légende sous le kanban.
  const [palierFiltre, setPalierFiltre] = useState<PalierDossier | null>(null);
  useEffect(() => {
    if (!carteDeplaceeId) return;
    const t = setTimeout(() => setCarteDeplaceeId(null), 1200);
    return () => clearTimeout(t);
  }, [carteDeplaceeId]);
  const [signProspect, setSignProspect] = useState<Prospect | null>(null);
  // Les boutons Business de la liste ET du kanban ouvrent LA modale de
  // business potentiel de la fiche : une seule pour toute l'application.
  const [bpProspect, setBpProspect] = useState<string | null>(null);
  // Avant le périmètre d'adresse : il y confronte ses identifiants.
  const referentielsQ = useReferentielsEquipe();

  /* Le perimetre vit dans l'ADRESSE, comme l'onglet : un rechargement le
     remettait a « Tous » sans que rien ne change a l'ecran. Une seule definition pour les trois ecrans qui montent la
     barre de filtres. */
  const {
    reseauId, cabinetId, conseillerId,
    setReseauId, setCabinetId, setConseillerId,
    filtres: filtresEquipe,
    pret: pretEquipe,
  } = useFiltresEquipeUrl(referentielsQ);

  // Pagination par tableau (serveur)
  const [pageLeads, setPageLeads] = useState(1);
  const [pageProspects, setPageProspects] = useState(1);

  // Tris par tableau (serveur : la clé de tri EST le nom du champ)
  const [sortLeads, setSortLeads] = useState<SortState>(null);
  const [sortProspects, setSortProspects] = useState<SortState>(null);

  // raccourci : debounce 300 ms de la recherche pour ne pas requêter à chaque
  // frappe ; à remplacer par une recherche déclenchée si le volume l'impose.
  useEffect(() => {
    const t = setTimeout(() => setRechercheDifferee(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const recherche = rechercheDifferee || undefined;
  /* Un filtre d'équipe posé compte comme un filtre pour l'état vide :
     « importez vos contacts » s'affichait sous le
     filtre d'un confrère qui en avait des dizaines. */
  const filtreEquipeActif =
    reseauId !== "all" || cabinetId !== "all" || conseillerId !== "all";

  /* LE TRI RAMÈNE EN PAGE 1, comme la recherche et les filtres. Il n'y
     était pas : sur 27 leads, en page 2 (« 26-27 sur
     27 »), un clic sur le tri Nom laissait à « Page 2 / 2 ». L'utilisateur
     voyait les deux DERNIERS du nouvel ordre, jamais le début - c'est-à-dire
     exactement l'inverse de ce qu'il vient de demander en triant.

     Une seule remise à zéro pour les deux listes, comme pour la recherche :
     les onglets se rechargent de toute façon en changeant, et quatre effets
     séparés diraient la même chose quatre fois. */
  useEffect(() => {
    setPageLeads(1); setPageProspects(1);
  }, [
    rechercheDifferee, conseillerId, cabinetId, reseauId, periode,
    sortLeads, sortProspects,
  ]);

  /* ── Référentiels d'équipe ── */

  /* CE QUE LE DERNIER GESTE A FAIT. Les gestes de cette
     page (enrichir un lot, simuler, changer un statut, réactiver) rendaient
     compte par `toastErreur`, qui est muet. Pas sur la ligne :
     le geste part d'une ligne de tableau, où il n'y a la place ni pour une
     phrase ni pour un cadre.

     DANS LA BARRE D'ACTIONS DE L'ONGLET, ET NON PLUS EN TÊTE D'ÉCRAN : en
     tête, la phrase s'écrivait hors de
     l'écran dès que la liste avait défilé, et elle ne s'effaçait jamais. Un
     geste neuf efface le compte rendu du précédent ; un succès s'efface
     seul après 6 s, un refus reste jusqu'au geste suivant. */
  const { compteRendu, fait, refus, effacer } = useCompteRendu();
  // Un seul état pour deux barres d'actions (Leads, Prospects) : changer
  // d'onglet l'efface, sinon un refus des Leads reparaîtrait à côté du filtre
  // des Prospects, sans rapport avec ce qui est affiché.
  useEffect(() => { effacer(); }, [activeTab, effacer]);
  useEffect(() => {
    if (compteRendu?.ton !== "fait") return;
    const t = setTimeout(effacer, 6000);
    return () => clearTimeout(t);
  }, [compteRendu, effacer]);

  /* ── Leads ── */

  const paramsLeads: ParametresListerLeads = {
    ...filtresEquipe,
    page: pageLeads,
    par_page: PAGE_SIZE,
    // Les leads actifs, les siens ou ceux du pot commun.
    archive: false,
    vue: vueLeads === "tous" ? undefined : vueLeads,
    recherche,
    ...plage,
    ...triServeur<TriLeads>(sortLeads),
  };

  const leadsQ = useLeads(paramsLeads, pretEquipe);

  /* Source du compteur de l'onglet Leads (`nb_actifs`) : il compte les leads
     ARRIVÉS dans la période, comme la liste. */
  const statsProspectionQ = useStatsProspection({ ...filtresEquipe, ...plage }, pretEquipe);

  /* ── Prospects et pipe ── */

  const paramsProspects: ParametresListerProspects = {
    ...filtresEquipe,
    page: pageProspects,
    par_page: PAGE_SIZE,
    etape: estFiltreHorsEtape(etapeFiltre) ? undefined : etapeFiltre,
    perdus: etapeFiltre === "perdus" || undefined,
    en_pause: etapeFiltre === "en_pause" || undefined,
    hors_pipe: etapeFiltre === "hors_pipe" || undefined,
    signes: etapeFiltre === "signes" || undefined,
    // Perdus, mis en pause, hors pipe et signés quittent la vue par défaut : ils
    // ne se voient qu'en cliquant sur leur filtre. Le masquage est
    // SERVEUR : filtrer la page à l'écran mentirait sur le total et
    // sur les pages suivantes.
    //
    // Une RECHERCHE lève le masque : chercher quelqu'un par son nom est un
    // geste ciblé, et un CRM qui répond « aucun résultat » sur une personne
    // qu'il détient est cassé. La ligne porte son badge, elle ne peut pas
    // être prise pour une affaire vivante.
    actifs: (!recherche && !estFiltreHorsPipe(etapeFiltre)) || undefined,
    recherche,
    ...plage,
    ...triServeur<TriProspects>(sortProspects),
  };

  const prospectsQ = useProspects(paramsProspects, pretEquipe);

  // Badge de l'onglet Prospects : total serveur de la vue par défaut de
  // la liste, pas totaux.nb_prospects du kanban qui ne compte que le pipe
  // en_cours et désaccordait le badge de la liste affichée derrière. Cette
  // vue écarte perdus et mis en pause : le badge porte le
  // MÊME `actifs` que la liste, sinon il annoncerait des lignes que l'écran
  // ne montre plus.
  // Vue par défaut (pas de filtre d'étape ni de recherche) : prospectsQ
  // porte déjà ce total, la requête dédiée ne se déclenche que si la liste
  // est filtrée, sinon elle dupliquerait prospectsQ à chaque invalidation
  // "prospects".
  const badgeProspectsVueDefaut = etapeFiltre === "all" && !recherche;
  const paramsBadgeProspects: ParametresListerProspects = {
    ...filtresEquipe, ...plage, par_page: 1, actifs: true,
  };
  const badgeProspectsQ = useBadgeProspects(paramsBadgeProspects, pretEquipe && !badgeProspectsVueDefaut);
  const totalBadgeProspects = badgeProspectsVueDefaut
    ? prospectsQ.data?.total
    : badgeProspectsQ.data?.total;

  const paramsKanban = { ...filtresEquipe, ...plage, recherche };
  const kanbanQ = useKanban(paramsKanban, pretEquipe);

  useClampPage(leadsQ.data?.total, pageLeads, setPageLeads);
  useClampPage(prospectsQ.data?.total, pageProspects, setPageProspects);

  const leads = leadsQ.data?.elements ?? [];
  const prospects = prospectsQ.data?.elements ?? [];
  const stats = statsProspectionQ.data;
  const totauxPipe = kanbanQ.data?.totaux;
  const cartesDuPipe = kanbanQ.data?.etapes.flatMap((c) => c.cartes) ?? [];
  const reperes = reperesConseillers(referentielsQ.data?.conseillers ?? [], cartesDuPipe);
  /* Les initiales et la teinte du conseiller sur « Tous les leads » : celles
     des cartes du pipe. */
  const reperesLeads = reperesConseillers(referentielsQ.data?.conseillers ?? [], [...cartesDuPipe, ...leads]);
  /* ── Mutations (invalidations croisées : hooks/useCrm.ts) ── */

  const creerLeadM = useCreerLead();
  const importerLeadsM = useImporterLeads();
  const moiQ = useMoi();
  // Sans la capacité d'écrire les dossiers (responsable conformité),
  // le CRM se lit : ni ajout, ni import, ni geste de ligne.
  const ecritureDossier = useEcritureDossier();
  // Un geste de LIGNE suit le droit sur CE dossier, servi par la liste :
  // le conseiller qui cumule la conformité lit tout le
  // cabinet, il n'écrit que son portefeuille. `/moi` à défaut.
  const ecritLaLigne = (ligne: { peut_ecrire?: boolean }) => ligne.peut_ecrire ?? ecritureDossier;
  const modifierLeadM = useModifierLead();
  const promouvoirLeadM = usePromouvoirLead();
  const changerEtapeM = useChangerEtape();
  const reporterRdvM = useReporterRdv();
  const noShowM = useDeclarerNoShow();
  const reactiverM = useReactiverProspect();
  const perdreM = usePerdreProspect();
  const pauseM = useMettreEnPauseProspect();
  const signerM = useSignerProspect();

  /* ── Handlers ── */

  const handleCreerLead = async (corps: CreerLeadCorps) => {
    await creerLeadM.mutateAsync(corps);
  };

  const handleImportLeads = async (
    origine: OriginePersonne, lignes: ImporterLeadsLigne[],
    conseillerId: string, cabinetId?: string,
  ) => {
    effacer();
    return importerLeadsM.mutateAsync({
      origine, lignes, conseiller_id: conseillerId, cabinet_id: cabinetId,
    });
  };

  // La colonne Conseiller ne vit que sur « Tous les leads ».
  const avecConseiller = vueLeads === "tous";
  const nbColonnesLeads = 9 + (avecConseiller ? 1 : 0);
  /* LE STATUT DÉCOULE DE L'APPEL (journal) : plus de
     liste déroulante de statuts, donc plus de confirmation d'archivage ici.
     « Hors cible » et « Opposition » se confirment dans le formulaire du menu
     de la pastille (`StatutLeadMenu`). */

  const handleConfirmRelance = async (leadId: string, dateRelance: string | null) => {
    await modifierLeadM.mutateAsync({ id: leadId, corps: { date_relance: dateRelance } });
    setRelanceLead(null);
  };

  const handleReporterRdv = async (
    prospectId: string, dateRdv: string, heureRdv: string | null,
  ) => {
    await reporterRdvM.mutateAsync({ id: prospectId, dateRdv, heureRdv });
    setReportProspect(null);
  };

  const handleNoShow = async (prospectId: string, motif: MotifNonHonore) => {
    await noShowM.mutateAsync({ id: prospectId, motif });
    setNoShowProspect(null);
  };

  const handleReactiver = async (prospectId: string) => {
    setLeadEnCours(prospectId);
    effacer();
    try {
      await reactiverM.mutateAsync(prospectId);
    } catch (e) {
      refus(e, "Erreur lors de la réactivation.");
    } finally {
      setLeadEnCours(null);
    }
  };

  const handleConfirmPerte = async (
    prospectId: string, motif: MotifPerte, issue: IssuePerte, commentaire: string,
  ) => {
    await perdreM.mutateAsync({ id: prospectId, motif, issue, commentaire });
    setPerteProspect(null);
  };

  // La date de relance part telle quelle (le champ date du navigateur
  // rend déjà du AAAA-MM-JJ, le format attendu par l'API).
  const handleConfirmPause = async (prospectId: string, dateRelance: string) => {
    await pauseM.mutateAsync({ id: prospectId, dateRelance });
    setPauseProspect(null);
  };

  const handlePlanifierRDV = async (
    leadId: string, dateRDV: string, heureRDV: string | null, etape: EtapeOpportunite,
  ) => {
    await promouvoirLeadM.mutateAsync({
      id: leadId,
      corps: { date_rdv: dateRDV, heure_rdv: heureRDV, etape },
    });
    setRdvLead(null);
    setActiveTab("prospects");
  };

  // Carte relue à chaque rendu : après une saisie de business, la modale
  // d'étape voit le potentiel rafraîchi sans être refermée.
  const trouverProspect = (id: string): Prospect | null =>
    cartesDuPipe.find(p => p.id === id)
    ?? prospects.find(p => p.id === id)
    ?? null;

  const handleMoveStep = (prospectId: string, direction: "forward" | "backward") => {
    setMoveStepData({ prospectId, direction });
  };

  // État résiduel du drag : si la carte traînée est démontée pendant le drag
  // (relecture du kanban), son onDragEnd ne part jamais et draggedProspectId
  // reste collé. Dès que l'id traîné ne correspond plus à aucune carte
  // connue, on le remet à zéro.
  useEffect(() => {
    if (draggedProspectId && !trouverProspect(draggedProspectId)) {
      setDraggedProspectId(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kanbanQ.data, draggedProspectId]);

  // Le drop n'écrit jamais rien directement : il ouvre la même modale que
  // les boutons (règles métier, confirmation, motif au recul).
  const directionDepuisDrag = (cible: EtapeOpportunite): "forward" | "backward" | null => {
    if (!draggedProspectId) return null;
    const source = trouverProspect(draggedProspectId)?.etape;
    return source ? etapeAdjacente(source, cible) : null;
  };

  const handleColonneDragOver = (e: React.DragEvent<HTMLDivElement>, cible: EtapeOpportunite) => {
    if (!directionDepuisDrag(cible)) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
  };

  const handleColonneDrop = (e: React.DragEvent<HTMLDivElement>, cible: EtapeOpportunite) => {
    e.preventDefault();
    const id = draggedProspectId;
    const direction = directionDepuisDrag(cible);
    setDraggedProspectId(null);
    setColonneSurvolee(null);
    if (id && direction) handleMoveStep(id, direction);
  };

  const handleSign = (prospectId: string) => {
    const carte = trouverProspect(prospectId);
    if (carte) setSignProspect(carte);
  };

  /* Le dossier en Rsign est marqué signé et sort du pipe ; il se retrouve
     sous le filtre « Signés » de la liste Prospects. En cas de refus on
     laisse remonter : la modale reste ouverte et le dit. */
  const handleSignature = async (prospectId: string, dateSignature: string, commentaire: string | null) => {
    await signerM.mutateAsync({ id: prospectId, corps: { date_signature: dateSignature, commentaire } });
    setSignProspect(null);
    fait("Dossier signé : il est sorti du pipe (filtre « Signés » des Prospects).");
  };

  // Le passage d'étape ne transporte plus que le rendez-vous :
  // ni confirmation de business potentiel ni forçage de conformité, les
  // gardes serveur qui les lisaient sont tombées.
  const handleConfirmMoveStep = async (
    prospectId: string, etapeCible: EtapeOpportunite, dateRDV: Date,
    heureRDV: string | null, commentaire: string | null,
    confirmationManuelleEnvoyee: boolean,
  ) => {
    await changerEtapeM.mutateAsync({
      id: prospectId,
      corps: {
        etape_cible: etapeCible,
        date_rdv: format(dateRDV, "yyyy-MM-dd"),
        heure_rdv: heureRDV,
        commentaire,
        confirmation_manuelle_envoyee: confirmationManuelleEnvoyee,
      },
    });
    setMoveStepData(null);
    setCarteDeplaceeId(prospectId);
  };

  /* CE QUI N'A PAS PU ÊTRE CHARGÉ, EN TÊTE D'ÉCRAN.
     Les onze chargements de cette page signalaient leur échec par
     `useToastErreur`, et aucun Toaster n'est monté :
     une panne rendait des listes vides et des compteurs à zéro, que rien ne
     distinguait d'un portefeuille sans lead. Le bandeau les rassemble, et
     dédoublonne : une coupure réseau les fait tomber ensemble. */
  const refusChargements = refusChargement([
    [referentielsQ.error, "Erreur de chargement des référentiels d'équipe."],
    [leadsQ.error, "Erreur de chargement des leads."],
    [statsProspectionQ.error, "Erreur de chargement des statistiques de prospection."],
    [prospectsQ.error, "Erreur de chargement des prospects."],
    [kanbanQ.error, "Erreur de chargement du pipe."],
  ]);

  return (
    <div className="space-y-6">
      <BandeauRefus messages={refusChargements} />
      <div className="flex flex-col gap-4">
        <div className="flex items-start justify-between flex-wrap gap-4">
          <div>
            {/* Le nom du menu : « CRM / prospection » ici,
                « CRM & prospection » dans la barre latérale. */}
            <h1 className="typo-page-title">CRM & prospection</h1>
          </div>
          <div className="flex items-center gap-3">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input placeholder="Rechercher…" aria-label="Rechercher dans le CRM" value={search} onChange={(e) => setSearch(e.target.value)} className="pl-9 w-64" />
            </div>
          </div>
        </div>
        {/* Masquée pour qui ne voit que son portefeuille : filtrer sur un confrère ne rendait que des
            zéros, et l'état vide annonçait une base vide. Et absente tant
            que le rôle n'est pas connu : une
            conseillère la voyait paraître puis disparaître. Même règle sur
            la base client et la conformité. */}
        {moiQ.data && !moiQ.data.borne_au_portefeuille && <BarreFiltresEquipe
          reseaux={referentielsQ.data?.reseaux ?? []}
          cabinets={referentielsQ.data?.cabinets ?? []}
          conseillers={referentielsQ.data?.conseillers ?? []}
          reseauId={reseauId}
          cabinetId={cabinetId}
          conseillerId={conseillerId}
          onReseauChange={setReseauId}
          onCabinetChange={setCabinetId}
          onConseillerChange={setConseillerId}
        />}
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        {/* LE SÉLECTEUR DE PÉRIODE SUR LA LIGNE DES ONGLETS : il vivait au-dessus des trois tuiles de prospection,
            seul sur sa ligne, et poussait tout l'onglet Leads d'un cran vers
            le bas pour un bandeau vide. Il vaut pour TOUS les onglets, tuiles et listes, avec « Tout »
            par défaut. */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <TabsList>
            <TabsTrigger value="leads" className="gap-1.5"><PhoneCall className="h-4 w-4" />Leads<CompteurOnglet valeur={stats?.nb_actifs} /></TabsTrigger>
            <TabsTrigger value="prospects" className="gap-1.5"><Users className="h-4 w-4" />Prospects<CompteurOnglet valeur={totalBadgeProspects} /></TabsTrigger>
            <TabsTrigger value="pipe" className="gap-1.5"><ArrowRight className="h-4 w-4" />Pipe commercial<CompteurOnglet valeur={totauxPipe?.nb_prospects} /></TabsTrigger>
          </TabsList>
          <SelecteurPeriode avecTout segment={periode} onSegment={setPeriode} />
        </div>

        {/* ═══ LEADS ═══ */}
        <TabsContent value="leads" className="space-y-5">
          <ProspectionStats filtresEquipe={filtresEquipe} actif={pretEquipe} segment={periode} />
          <div className="flex items-center justify-between flex-wrap gap-3">
            {/* Le compte rendu du dernier geste à côté du filtre, juste
                au-dessus du tableau d'où le geste est parti. */}
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
              <BasculeVueLeads
                avecTous={!!moiQ.data && !moiQ.data.borne_au_portefeuille}
                vue={vueLeads}
                onVue={(v) => {
                  setVueLeads(v);
                  setPageLeads(1);
                  // Un tri sur la colonne Conseiller ne survit pas à sa
                  // disparition : il trierait sans se voir.
                  if (v !== "tous" && sortLeads?.key === "conseiller_nom") setSortLeads(null);
                }}
              />
              <CompteRendu valeur={compteRendu} className="min-w-0" />
            </div>
            {ecritureDossier && <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => setImportOpen(true)}><Upload className="h-4 w-4 mr-1.5" />Importer des leads</Button>
              {/* La variante default EST la pilule or : plus de surcharge
                  locale. */}
              <Button size="sm" onClick={() => setAjoutLeadOpen(true)}><UserPlus className="h-4 w-4 mr-1.5" />Ajouter un lead</Button>
            </div>}
          </div>
          <Card className="marque-card">
            <CardContent className="p-0 [container-type:inline-size]">
              {/* Gouttière de 8 px : à 1280 px barre DÉPLIÉE, le cadre ne
                  fait que 974 px, et la table en mesurait 1162. */}
              <Table aria-busy={leadsQ.isPlaceholderData} className={cn(GOUTTIERE_DE_LISTE_DENSE, attenuation(leadsQ))}>
                <TableHeader>
                  <TableRow>
                    {/* UNE COLONNE « LEAD » : Prénom NOM
                        et poste dessous remplacent les colonnes Prénom, Nom et
                        Email (l'email se lit dans la fiche). Elle trie par nom. */}
                    {/* LES COLONNES DE L'OUTIL DE PHONING, dans son ordre et
                        sous ses noms : Dirigeant, Téléphone,
                        Holding / Société, CA, Résultat, Conseiller, Statut,
                        Dernière action, Pris le, Prochaine action. */}
                    <SortableHead label="Dirigeant" sortKey="nom" sort={sortLeads} setSort={setSortLeads} />
                    <SortableHead label="Téléphone" sortKey="telephone" sort={sortLeads} setSort={setSortLeads} />
                    {/* L'intitulé passe à la ligne : sur une ligne, il
                        imposait 114 px à une colonne bornée à 80. */}
                    <SortableHead label="Holding / Société" sortKey="entreprise" sort={sortLeads} setSort={setSortLeads} className="whitespace-normal" />
                    <SortableHead label="CA" sortKey="entreprise_ca" sort={sortLeads} setSort={setSortLeads} align="right" />
                    <SortableHead label="Résultat" sortKey="entreprise_resultat" sort={sortLeads} setSort={setSortLeads} align="right" />
                    {/* LE CONSEILLER SEULEMENT SUR « TOUS LES LEADS » : sur « Mes leads » chaque ligne redisait le
                        nom du connecté, sur « Pot commun » chaque ligne disait
                        « - » (aucun conseiller, par définition). La colonne
                        coûtait 90 px à un tableau qui débordait de sa carte. */}
                    {/* « Tous les leads » débordait encore de 74 px à 1 280. Le conseiller s'y lit en
                        initiales, nom complet au survol, comme sur les cartes du
                        pipe ; l'intitulé devient un pictogramme (nom accessible
                        et infobulle « Conseiller ») : sinon c'est lui, et non
                        les initiales, qui fixait 90 px de colonne. */}
                    {avecConseiller && <SortableHead label="Conseiller" icone={<UserRound aria-hidden className="h-3.5 w-3.5" />} sortKey="conseiller_nom" sort={sortLeads} setSort={setSortLeads} />}
                    <SortableHead label="Statut" sortKey="statut_lead" sort={sortLeads} setSort={setSortLeads} />
                    {/* L'intitulé peut passer à la ligne quand la place
                        manque : sur une ligne, il imposait 104 px à une
                        colonne de dates de 83. */}
                    {/* Pas triable : la colonne montre le dernier APPEL, et `updated_at`
                        trie sur une autre date. */}
                    <TableHead className="whitespace-normal">Dernière action</TableHead>
                    {/* « Pris le » : quand le RDV a été pris (dernier appel
                        conclu en RDV, heure de Paris). Sur une ligne :
                        la date et l'heure s'empilent dans la cellule, la
                        colonne n'a plus à couper son intitulé. */}
                    <TableHead className="whitespace-nowrap">Pris le</TableHead>
                    {/* « Prochaine action » : la
                        colonne porte le geste suivant sur le lead (planifier
                        le RDV, programmer la relance), elle se nomme comme ce
                        qu'elle contient, en écho à « Dernière action ». */}
                    {/* Passe à la ligne comme « Dernière action » : sur une ligne, l'intitulé
                        imposait 131 px à une colonne dont les gestes se
                        replient déjà. */}
                    <TableHead className="text-right whitespace-normal">Prochaine action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {leads.map((lead) => (
                    <TableRow key={lead.id} className={cn("cursor-pointer hover:bg-muted/40", LIGNE_DE_LISTE)} onClick={() => setDetailLead(lead)}>
                      {/* Prénom NOM et poste en une cellule. Un texte libre sans
                          garde fixe la largeur de sa colonne sur la valeur la
                          plus longue de la page ; des paliers fixes coupaient
                          aussi la colonne quand la place était là. La grille
                          `TEXTE_EXTENSIBLE` ne réclame rien au minimum et tout
                          son texte au maximum (lib/densite-listes). Un lead
                          SOCIÉTÉ n'a pas
                          de dirigeant connu ; sa raison sociale se lit dans la
                          colonne Société. */}
                      <TableCell className={cn("font-medium", lead.nature !== "morale" && CELLULE_EXTENSIBLE)}>
                        {lead.nature === "morale" ? <span className="text-xs font-normal text-muted-foreground">-</span> : (
                          <div className={TEXTE_EXTENSIBLE}>
                            <span className="truncate" title={nomComplet(lead.prenom, lead.nom)}>{nomComplet(lead.prenom, lead.nom)}</span>
                            {lead.titre_poste && <span className="truncate text-xs font-normal text-muted-foreground" title={lead.titre_poste}>{lead.titre_poste}</span>}
                          </div>
                        )}
                      </TableCell>
                      <TableCell>
                        <TelephoneAvecPays telephone={lead.telephone} />
                      </TableCell>
                      {/* Un nom de société est un mot long que le navigateur ne
                          coupe pas : il poussait la rangée hors du cadre.
                          Des paliers fixes le coupaient à 80 px même seul
                          renseigné. Il se tronque
                          désormais dans la place que les colonnes vides laissent,
                          valeur entière dans l'infobulle. */}
                      <TableCell className={societeDuLead(lead) || lead.entreprise_ville ? CELLULE_EXTENSIBLE : undefined}>
                        <div className={TEXTE_EXTENSIBLE}>
                          {societeDuLead(lead) ? (
                            <span className="truncate" title={societeDuLead(lead) ?? undefined}>{societeDuLead(lead)}</span>
                          ) : <span className="text-xs text-muted-foreground">-</span>}
                          {lead.entreprise_ville && <span className="truncate text-xs text-muted-foreground" title={lead.entreprise_ville}>{lead.entreprise_ville}</span>}
                        </div>
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-right tabular-nums">{lead.entreprise_ca == null ? <span className="text-xs text-muted-foreground">-</span> : montantCompact(lead.entreprise_ca)}</TableCell>
                      <TableCell className="whitespace-nowrap text-right font-bold tabular-nums">{lead.entreprise_resultat == null ? <span className="text-xs font-normal text-muted-foreground">-</span> : montantCompact(lead.entreprise_resultat)}</TableCell>
                      {/* Le conseiller, annotation de la ligne :
                          ses initiales, nom complet au survol, la pastille des
                          cartes du pipe. */}
                      {avecConseiller && (
                        <TableCell className="text-xs text-muted-foreground">
                          {lead.conseiller_id && reperesLeads.get(lead.conseiller_id)?.initiales
                            ? <PastilleConseiller conseiller={reperesLeads.get(lead.conseiller_id)!} className="w-fit" />
                            : "-"}
                        </TableCell>
                      )}
                      {/* Le badge « depuis N j » (RDV pris jamais planifié)
                          n'est plus affiché : la
                          colonne dit le statut, pas son ancienneté. Le geste
                          reste en bout de ligne, « Planifier RDV ». */}
                      <TableCell onClick={(e) => e.stopPropagation()}>
                        <StatutLeadMenu lead={lead} nom={nomComplet(lead.prenom, lead.nom)} disabled={!ecritLaLigne(lead)} onFait={fait} />
                      </TableCell>
                      {/* La dernière action est celle du JOURNAL : le résultat,
                          « il y a N j · auteur », le commentaire en italique
                          tronqué (la fiche le porte en entier). */}
                      <TableCell className="text-sm">
                        {lead.dernier_appel ? (
                          <>
                            <span className="block">{resultatAppel(lead.dernier_appel.resultat).libelle}</span>
                            <span className="block text-xs text-muted-foreground">{ilYa(lead.dernier_appel.appele_le)}{lead.dernier_appel.auteur_nom ? ` · ${lead.dernier_appel.auteur_nom}` : ""}</span>
                            {lead.dernier_appel.commentaire && <span className={cn(LIGNE_SECONDAIRE, "text-xs italic text-muted-foreground")} title={lead.dernier_appel.commentaire}>{lead.dernier_appel.commentaire}</span>}
                          </>
                        ) : <span className="text-xs text-muted-foreground">-</span>}
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-xs tabular-nums">
                        {lead.rdv_pris_le ? <DateSurHeure valeur={lead.rdv_pris_le} /> : <span className="text-muted-foreground">-</span>}
                      </TableCell>
                      <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                        {(() => {
                          const prochaine = prochaineDate(lead);
                          const peutEcrire = ecritLaLigne(lead);
                          const nature = lead.statut_lead === "rdv_pris" ? "RDV" : "Relance";
                          // La date prévue reste lue par tous, même sur une ligne
                          // en lecture seule : seul le GESTE est réservé à qui
                          // peut écrire. Rouge quand elle est passée.
                          const libelleDate = prochaine && (
                            <span className={`block text-xs ${prochaine.enRetard ? "font-semibold text-destructive" : "text-muted-foreground"}`}>
                              {prochaine.enRetard ? `${nature} - en retard` : nature}
                              <span className="block font-normal">
                                {prochaine.avecHeure ? dateHeureParis(prochaine.iso) : dateCourte(prochaine.iso)}
                              </span>
                            </span>
                          );
                          if (lead.statut_lead === "rdv_pris") return (
                            <>
                              {libelleDate}
                              {/* Geste « Programmer une date » en or-texte lisible.
                                  `h-auto whitespace-normal` : le geste passe
                                  à la ligne quand la place manque, plutôt que de
                                  pousser la colonne hors du cadre. `px-2` :
                                  « Programmer », insécable, fixait seul la colonne. */}
                              {peutEcrire && <Button variant="ghost" size="sm" className="h-auto min-h-8 whitespace-normal px-2 text-left text-xs gap-1 text-[hsl(var(--marque-gold-texte))] hover:text-[hsl(var(--marque-gold-texte))]" onClick={() => setRdvLead(lead)}><CalendarCheck className="h-3.5 w-3.5" />Planifier RDV</Button>}
                              {!peutEcrire && !prochaine && <span className="text-xs text-muted-foreground">-</span>}
                            </>
                          );
                          if (lead.statut_lead === "a_rappeler") {
                            if (!peutEcrire) return libelleDate || <span className="text-xs text-muted-foreground">-</span>;
                            return (
                              // Injoignable (ex-Répondeur) exclu : seul « À relancer » garde ce geste.
                              <Button
                                variant="ghost" size="sm"
                                // Relance échue : en rouge, elle se confondait
                                // avec les autres.
                                className={`h-auto min-h-8 whitespace-normal px-2 text-left text-xs gap-1 ${prochaine?.enRetard ? "text-destructive hover:text-destructive" : ""}`}
                                disabled={leadEnCours === lead.id} onClick={() => setRelanceLead(lead)}
                              >
                                <AlarmClock className="h-3.5 w-3.5" />
                                {prochaine && prochaine.avecHeure ? (
                                  <span>
                                    {prochaine.enRetard ? "Relance - en retard" : "Relance"}
                                    <span className="block font-normal">{dateHeureParis(prochaine.iso)}</span>
                                  </span>
                                ) : lead.date_relance ? `Relance ${dateCourte(lead.date_relance)}` : "Programmer une date"}
                              </Button>
                            );
                          }
                          return <span className="text-xs text-muted-foreground">-</span>;
                        })()}
                      </TableCell>
                    </TableRow>
                  ))}
                  {leadsQ.isPending && <LigneChargement colonnes={nbColonnesLeads} />}
                  {leadsQ.isError && <LigneErreur colonnes={nbColonnesLeads} erreur={leadsQ.error} onReessayer={() => void leadsQ.refetch()} />}
                  {/* UN ETAT VIDE NE PARLE QUE DE CE QU'IL VOIT.
                      « Aucun lead - importez vos contacts pour commencer »
                      s'affichait aussi sur une RECHERCHE infructueuse, avec 17
                      leads annoncés dans le badge de l'onglet juste au-dessus :
                      l'écran disait au conseiller que sa base était vide, et lui
                      proposait un import dont il n'a pas besoin. Un filtre de
                      statut posé produisait le même mensonge. Le conseil ne se
                      donne donc que quand il n'y a vraiment rien. */}
                  {!leadsQ.isPending && !leadsQ.isError && leads.length === 0 && <TableRow><TableCell colSpan={nbColonnesLeads} className="text-center text-muted-foreground py-8">{recherche || filtreEquipeActif ? "Aucun lead ne correspond." : vueLeads === "pot_commun" ? "Le pot commun est vide." : "Aucun lead."}</TableCell></TableRow>}
                </TableBody>
              </Table>
              {!leadsQ.isError && <TablePagination total={leadsQ.data?.total} page={pageLeads} onPageChange={setPageLeads} />}
            </CardContent>
          </Card>
        </TabsContent>

        {/* ═══ PROSPECTS ═══ */}
        <TabsContent value="prospects" className="space-y-5">
          {/* Les totaux ne portent que le pipe en cours : sous un filtre hors
              pipe (perdus, pause, signés), la liste montre un autre périmètre,
              et des tuiles qui ne décrivent pas ce qui est dessous se taisent. */}
          {!estFiltreHorsPipe(etapeFiltre) && (
            <>
              <PipeBusinessStats totaux={totauxPipe} chargement={kanbanQ.isPending} perime={kanbanQ.isPlaceholderData} />
              {/* Un compteur par étape : son popover liste les dossiers de
                  l'étape avec les gestes rapides (avancer, appeler). */}
              {kanbanQ.data && (
                <div className="grid grid-cols-2 min-[480px]:grid-cols-3 md:grid-cols-5 gap-2">
                  {kanbanQ.data.etapes.map((colonne) => (
                    <ApercuEtapePipe
                      key={colonne.etape}
                      etape={colonne.etape}
                      cartes={colonne.cartes}
                      onAvancer={ecritureDossier ? (p) => handleMoveStep(p.id, "forward") : undefined}
                    />
                  ))}
                </div>
              )}
            </>
          )}
          <div className="flex items-center justify-between flex-wrap gap-3">
            {/* Uniformisé sur le patron FiltreLeads : mêmes valeurs qu'avant
                (Tous / R-1 à Rsign / Perdus), un seul bouton à liste
                déroulante au lieu des pastilles alignées. */}
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
              <FiltreProspects
                etapeFiltre={etapeFiltre}
                onChoisirEtape={(e) => { setEtapeFiltre(e); setPageProspects(1); }}
              />
              <CompteRendu valeur={compteRendu} className="min-w-0" />
            </div>
            {ecritureDossier && (
              <Button size="sm" onClick={() => setAddProspectOpen(true)}>
                <UserPlus className="h-4 w-4 mr-1.5" />Ajouter un prospect
              </Button>
            )}
          </div>
          <Card className="marque-card">
            <CardContent className="p-0 [container-type:inline-size]">
              <Table aria-busy={prospectsQ.isPlaceholderData} className={cn(GOUTTIERE_DE_LISTE, attenuation(prospectsQ))}>
                <TableHeader>
                  <TableRow>
                    <SortableHead label="Prospect" sortKey="nom" sort={sortProspects} setSort={setSortProspects} />
                    <SortableHead label="Conseiller" sortKey="conseiller_nom" sort={sortProspects} setSort={setSortProspects} />
                    <SortableHead label="Étape" sortKey="etape" sort={sortProspects} setSort={setSortProspects} />
                    <SortableHead label="PU" sortKey="montant_pu" sort={sortProspects} setSort={setSortProspects} align="right" />
                    <SortableHead label="PP/an" sortKey="montant_pp_annualise" sort={sortProspects} setSort={setSortProspects} align="right" />
                    <SortableHead label="PS" sortKey="montant_ps" sort={sortProspects} setSort={setSortProspects} align="right" />
                    <SortableHead label="Prochain RDV" sortKey="date_prochain_rdv" sort={sortProspects} setSort={setSortProspects} />
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {prospects.map(prospect => {
                    /* Un dossier signé garde son étape (Rsign) mais n'est plus
                       dans le pipe : ni geste d'étape, ni montants à avancer. */
                    const signe = prospect.statut_opportunite === "signee";
                    const etape = signe ? null : prospect.etape;
                    const bp = prospect.potentiel;
                    // Toute étape du pipe, R-1 compris : la ligne montre ce
                    // que les tuiles additionnent. Un dossier signé aussi : son
                    // montant est ce qui a été signé.
                    const montrerMontants = !!prospect.etape && !!bp;
                    // R-1 et R0 ne reculent pas ; Rsign est la dernière étape.
                    const peutReculer = etape === "r1" || etape === "r2" || etape === "r_sign";
                    const peutAvancer = !!etape && etape !== "r_sign";
                    const showBiz = !!etape && ETAPES_AVEC_BUSINESS.includes(etape);
                    return (
                      <TableRow key={prospect.id} className={cn("cursor-pointer hover:bg-muted/40", LIGNE_DE_LISTE)} onClick={() => navigate(cheminFicheDepuis("prospect", prospect.id, "prospects", prospect.nature))}>
                        <TableCell className="font-medium">
                          {prospect.nature === "morale" ? (
                            <span className="flex items-center gap-1.5">
                              <MarqueSociete nature={prospect.nature} />
                              {nomDeLigne(prospect)}
                            </span>
                          ) : nomDeLigne(prospect)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground [@container(min-width:1100px)]:whitespace-nowrap">{prospect.conseiller_nom || "-"}</TableCell>
                        {/* « Perdu » se lit sur statut_opportunite ; sans
                            opportunité du tout (conjoint créé depuis un foyer),
                            la personne est hors pipe. En pause, elle attend sa
                            date de relance. */}
                        <TableCell>
                          {signe ? (
                            <span className="marque-badge marque-badge-success text-xs inline-flex items-center gap-1"><CheckCircle2 className="h-3 w-3" />Signé</span>
                          ) : etape ? (
                            <PastilleEtape etape={etape} />
                          ) : prospect.statut_opportunite === "perdue" ? (
                            <BadgePerdu issue={prospect.issue_perte} commentaire={prospect.commentaire_perte} />
                          ) : prospect.statut_opportunite === "en_pause" ? (
                            <div className="space-y-1">
                              <span className="marque-badge marque-badge-warning text-xs inline-flex items-center gap-1"><PauseCircle className="h-3 w-3" />En pause</span>
                              {prospect.date_relance && (
                                <p className={`text-xs ${prospect.date_relance < isoAujourdhui() ? "text-destructive" : "text-muted-foreground"}`}>Relance {dateMoyenne(prospect.date_relance)}</p>
                              )}
                            </div>
                          ) : (
                            /* Le badge « hors pipe » est le geste d'entrée dans le pipe. */
                            ecritLaLigne(prospect) && <EntreeDansLePipe personneId={prospect.id} />
                          )}
                        </TableCell>
                        <TableCell className="text-right whitespace-nowrap">{montrerMontants && bp.montant_pu > 0 ? <span className="text-base font-bold text-foreground tabular-nums">{euros(bp.montant_pu)}</span> : <span className="text-muted-foreground">-</span>}</TableCell>
                        <TableCell className="text-right whitespace-nowrap">{montrerMontants && bp.montant_pp_annualise > 0 ? <span className="text-base font-bold text-foreground tabular-nums">{euros(bp.montant_pp_annualise)}</span> : <span className="text-muted-foreground">-</span>}</TableCell>
                        <TableCell className="text-right whitespace-nowrap">{montrerMontants && bp.montant_ps > 0 ? <span className="text-base font-bold text-foreground tabular-nums">{euros(bp.montant_ps)}</span> : <span className="text-muted-foreground">-</span>}</TableCell>
                        <TableCell>
                          {signe ? <span className="text-muted-foreground">-</span> : prospect.rdv_manque ? (
                            <span className="marque-badge marque-badge-destructive inline-flex items-center gap-1"><CalendarX className="h-3 w-3" />RDV manqué</span>
                          ) : prospect.date_prochain_rdv ? (
                            <div className="flex items-center gap-1.5 text-sm text-accent [@container(min-width:1100px)]:whitespace-nowrap">
                              <Calendar className="h-3 w-3" />
                              {dateCourte(prospect.date_prochain_rdv)}
                              {prospect.heure_prochain_rdv && ` à ${heureCourte(prospect.heure_prochain_rdv)}`}
                            </div>
                          ) : <span className="text-muted-foreground">-</span>}
                        </TableCell>
                        <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center justify-end gap-1">
                          {/* Chaque geste de la ligne écrit : aucun sans la capacité. */}
                          {ecritLaLigne(prospect) && <>
                          {showBiz && (
                            <Button variant="ghost" size="sm" className="h-7 text-xs gap-1 text-[hsl(var(--marque-gold-texte))] hover:text-[hsl(var(--marque-gold-texte))]" title="Business potentiel : chiffrer ce que le prospect pourrait souscrire" onClick={() => setBpProspect(prospect.id)}>
                              <Zap className="h-3.5 w-3.5" />Business
                            </Button>
                          )}
                          {etape === "r_sign" && (
                            <Button variant="ghost" size="sm" className="h-7 text-xs gap-1 text-[hsl(var(--marque-success-texte))] hover:text-[hsl(var(--marque-success-texte))]" title="Marquer le dossier signé : il sort du pipe" onClick={() => setSignProspect(prospect)}>
                              <CheckCircle2 className="h-3.5 w-3.5" />Signé
                            </Button>
                          )}
                          {etape && peutReculer && (
                            <Button variant="ghost" size="sm" className="h-7 text-xs gap-1 text-muted-foreground hover:text-foreground" onClick={() => handleMoveStep(prospect.id, "backward")}>
                              <ArrowLeft className="h-3.5 w-3.5" />Reculer
                            </Button>
                          )}
                          {etape && peutAvancer && (
                            <Button variant="ghost" size="sm" className="h-7 text-xs gap-1 text-[hsl(var(--marque-gold-texte))] hover:text-[hsl(var(--marque-gold-texte))]" onClick={() => handleMoveStep(prospect.id, "forward")}>
                              <ArrowRight className="h-3.5 w-3.5" />Avancer
                            </Button>
                          )}
                          {etape && (
                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <Button
                                  variant="ghost" size="sm" className="h-7 w-7 p-0 shrink-0"
                                  aria-label={`Actions sur ${nomComplet(prospect.prenom, prospect.nom)}`}
                                  title="Actions"
                                >
                                  <MoreVertical className="h-3.5 w-3.5" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end">
                                <DropdownMenuItem className="text-xs gap-1.5" onClick={() => setReportProspect(prospect)}>
                                  <CalendarClock className="h-3.5 w-3.5" />{prospect.rdv_manque ? "Replanifier le RDV" : "Reporter le RDV"}
                                </DropdownMenuItem>
                                {/* Seulement une fois la date atteinte : un
                                    rendez-vous à venir ne peut pas avoir été manqué. */}
                                {!prospect.rdv_manque && prospect.date_prochain_rdv
                                  && prospect.date_prochain_rdv <= isoAujourdhui() && (
                                  <DropdownMenuItem className="text-xs gap-1.5" onClick={() => setNoShowProspect(prospect)}>
                                    <CalendarX className="h-3.5 w-3.5" />RDV manqué
                                  </DropdownMenuItem>
                                )}
                                <DropdownMenuItem className="text-xs gap-1.5" onClick={() => setPauseProspect(prospect)}>
                                  <PauseCircle className="h-3.5 w-3.5" />Mettre en pause
                                </DropdownMenuItem>
                                <DropdownMenuItem className="text-xs gap-1.5 text-destructive focus:text-destructive" onClick={() => setPerteProspect(prospect)}>
                                  <XCircle className="h-3.5 w-3.5" />Marquer perdu
                                </DropdownMenuItem>
                              </DropdownMenuContent>
                            </DropdownMenu>
                          )}
                          {/* Réactiver annule une perte ; même endpoint pour
                              sortir de pause, le mot change. */}
                          {prospect.statut_opportunite === "perdue" && (
                            <Button size="sm" variant="outline" className="h-7 text-xs gap-1" disabled={leadEnCours === prospect.id} title="Annule la perte : le prospect revient dans le pipe à son étape d'origine." onClick={() => handleReactiver(prospect.id)}>
                              {leadEnCours === prospect.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <ArchiveRestore className="h-3 w-3" />}Réactiver
                            </Button>
                          )}
                          {prospect.statut_opportunite === "en_pause" && (
                            <Button size="sm" variant="outline" className="h-7 text-xs gap-1" disabled={leadEnCours === prospect.id} title="Sort de pause : le prospect revient dans le pipe à son étape d'origine." onClick={() => handleReactiver(prospect.id)}>
                              {leadEnCours === prospect.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <PlayCircle className="h-3 w-3" />}Reprendre
                            </Button>
                          )}
                          </>}
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                  {prospectsQ.isPending && <LigneChargement colonnes={8} />}
                  {prospectsQ.isError && <LigneErreur colonnes={8} erreur={prospectsQ.error} onReessayer={() => void prospectsQ.refetch()} />}
                  {!prospectsQ.isPending && !prospectsQ.isError && prospects.length === 0 && <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">{recherche || etapeFiltre !== "all" || filtreEquipeActif ? "Aucun résultat." : "Aucun prospect."}</TableCell></TableRow>}
                </TableBody>
              </Table>
              {!prospectsQ.isError && <TablePagination total={prospectsQ.data?.total} page={pageProspects} onPageChange={setPageProspects} />}
            </CardContent>
          </Card>
        </TabsContent>

        {/* ═══ PIPE COMMERCIAL (kanban) ═══ */}
        <TabsContent value="pipe" className="space-y-5">
          <PipeBusinessStats totaux={totauxPipe} chargement={kanbanQ.isPending} perime={kanbanQ.isPlaceholderData} />
          <CompteRendu valeur={compteRendu} />
          {kanbanQ.isPending ? (
            /* Cinq bacs fantômes à la place des colonnes : la mise en page du
               pipe est là avant ses cartes. */
            <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 gap-4">
              <span role="status" className="sr-only">Chargement…</span>
              {Array.from({ length: 5 }, (_, i) => (
                <Skeleton key={i} className="h-64 rounded-card" />
              ))}
            </div>
          ) : kanbanQ.isError ? (
            <div className="flex items-center justify-center gap-3 py-16 text-sm text-destructive">
              Erreur de chargement - {messageErreur(kanbanQ.error, "Réessayez dans un instant.")}
              <Button variant="outline" size="sm" className="h-7" onClick={() => void kanbanQ.refetch()}>
                Réessayer
              </Button>
            </div>
          ) : (
            /* Entêtes alignés d'une colonne à l'autre : chaque colonne
               s'inscrit dans deux rangées partagées (`subgrid`), l'entête
               prend la hauteur du plus haut et les totaux se calent en bas.
               Trois colonnes de 768 à 1023 px, cinq au-delà. */
            <div className={cn("grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 md:grid-rows-[auto_1fr] gap-4", attenuation(kanbanQ))}>
              {(kanbanQ.data?.etapes ?? []).map(colonne => {
                const cibleValide = !!directionDepuisDrag(colonne.etape);
                const cartes = filtrerParPalier(colonne.cartes, palierFiltre);
                return (
                <div
                  key={colonne.etape}
                  data-testid={`colonne-${colonne.etape}`}
                  className={cn(
                    "flex flex-col md:row-span-2 md:grid md:grid-rows-subgrid md:gap-0 rounded-card border border-[color:var(--verre-bord)] bg-card/40 backdrop-blur-md shadow-card overflow-hidden transition-colors dark:bg-white/5",
                    // La colonne survolée se distingue des autres cibles :
                    // les deux colonnes adjacentes s'allument, celle qui
                    // recevra la carte au lâcher plus fort.
                    cibleValide && (colonneSurvolee === colonne.etape
                      ? "border-accent ring-2 ring-accent bg-accent/5"
                      : "ring-1 ring-accent/40"),
                  )}
                  onDragEnter={() => { if (cibleValide) setColonneSurvolee(colonne.etape); }}
                  onDragLeave={(e) => {
                    // Le passage sur une carte enfant déclenche aussi un
                    // `dragleave` : seule la sortie du bac compte.
                    if (e.currentTarget.contains(e.relatedTarget as Node | null)) return;
                    setColonneSurvolee((c) => (c === colonne.etape ? null : c));
                  }}
                  onDragOver={(e) => handleColonneDragOver(e, colonne.etape)}
                  onDrop={(e) => handleColonneDrop(e, colonne.etape)}
                >
                  <div className="flex flex-col px-3 py-2.5 border-b bg-card/30">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                          <span className="h-2 w-2 rounded-full shrink-0" style={{ background: couleurEtape(colonne.etape) }} aria-hidden="true" />
                          {libelleCourtEtape(colonne.etape)}
                        </p>
                        <p className="text-xs text-muted-foreground">{descriptionEtape(colonne.etape)}</p>
                      </div>
                      <span className="h-5 min-w-[20px] rounded-full bg-accent/10 flex items-center justify-center text-xs font-semibold text-[hsl(var(--marque-gold-texte))] px-1.5">{cartes.length}</span>
                    </div>
                    <div className="mt-auto"><StepSummary totaux={palierFiltre ? sommePotentiels(cartes) : colonne.totaux} /></div>
                  </div>
                  {/* La colonne défile, pas la page : à 100+ cartes, l'étape,
                      son compte et ses totaux restent à l'écran. */}
                  <div className="p-2 flex flex-col gap-2 flex-1 min-h-[140px] md:max-h-[calc(100dvh-20rem)] md:overflow-y-auto overscroll-contain">
                    {cartes.map(prospect => (
                      <ProspectCard
                        key={prospect.id}
                        prospect={prospect}
                        etape={colonne.etape}
                        // Chaque geste de carte est une écriture : sans la
                        // capacité, la carte s'ouvre et se lit.
                        {...(ecritLaLigne(prospect) ? {
                          onMoveStep: handleMoveStep,
                          onCardDragStart: setDraggedProspectId,
                          onCardDragEnd: () => { setDraggedProspectId(null); setColonneSurvolee(null); },
                          onSign: handleSign,
                          onBusiness: setBpProspect,
                          onReporter: setReportProspect,
                          onNoShow: setNoShowProspect,
                          onPerdre: setPerteProspect,
                          onPause: setPauseProspect,
                        } : {})}
                        lienFiche={cheminFicheDepuis(prospect.statut ?? "prospect", prospect.id, "pipe", prospect.nature)}
                        signatureEnCours={signerM.isPending && signProspect?.id === prospect.id}
                        misEnAvant={carteDeplaceeId === prospect.id}
                        conseiller={prospect.conseiller_id ? reperes.get(prospect.conseiller_id) : undefined}
                      />
                    ))}
                    {cartes.length === 0 && (
                      <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
                        {colonne.cartes.length > 0 ? "Aucun dossier de cette taille." : "Aucun prospect."}
                      </div>
                    )}
                  </div>
                </div>
                );
              })}
            </div>
          )}
          {/* La clé des pastilles sous le kanban, et son filtre : côté
              client, sur les cartes déjà chargées. Les totaux d'étape suivent
              les cartes ; le bandeau du haut reste celui de tout le pipe. */}
          <LegendeTailleDossier selection={palierFiltre} onSelection={setPalierFiltre} />
        </TabsContent>

      </Tabs>

      {/* Modals */}
      <AjouterLeadModal open={ajoutLeadOpen} onClose={() => setAjoutLeadOpen(false)} onCreate={handleCreerLead} conseillers={referentielsQ.data?.conseillers ?? []} cabinets={referentielsQ.data?.cabinets ?? []} conseillerParDefaut={conseillerId !== "all" ? conseillerId : undefined} />
      <ImportLeadsModal open={importOpen} onClose={() => setImportOpen(false)} onImport={handleImportLeads} conseillers={referentielsQ.data?.conseillers ?? []} cabinets={referentielsQ.data?.cabinets ?? []} moiId={moiQ.data?.id} />
      <PlanifierRDVModal lead={rdvLead} onClose={() => setRdvLead(null)} onConfirm={handlePlanifierRDV} />

      <RelanceModal lead={relanceLead} onClose={() => setRelanceLead(null)} onConfirm={handleConfirmRelance} />

      <ReporterRdvModal prospect={reportProspect} onClose={() => setReportProspect(null)} onConfirm={handleReporterRdv} />
      <NoShowModal prospect={noShowProspect} onClose={() => setNoShowProspect(null)} onConfirm={handleNoShow} />
      <PerteModal prospect={perteProspect} onClose={() => setPerteProspect(null)} onConfirm={handleConfirmPerte} />
      <PauseModal prospect={pauseProspect} onClose={() => setPauseProspect(null)} onConfirm={handleConfirmPause} />
      <LeadDetailDrawer lead={detailLead} open={!!detailLead} onOpenChange={(o) => !o && setDetailLead(null)} onFait={fait} />
      <AddProspectModal open={addProspectOpen} onClose={() => setAddProspectOpen(false)} cabinets={referentielsQ.data?.cabinets ?? []} />
      <MoveStepModal
        prospect={moveStepData ? trouverProspect(moveStepData.prospectId) : null}
        direction={moveStepData?.direction ?? "forward"}
        onClose={() => setMoveStepData(null)}
        onConfirm={handleConfirmMoveStep}
      />
      <SignatureDossierModal prospect={signProspect} onClose={() => setSignProspect(null)} onConfirm={handleSignature} />
      {bpProspect && (
        <ModaleBusinessPotentiel
          clientId={bpProspect}
          ouvert
          onFermer={() => setBpProspect(null)}
        />
      )}
    </div>
  );
}
