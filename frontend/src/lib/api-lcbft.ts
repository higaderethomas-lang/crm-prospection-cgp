/**
 * Contrôle LCB-FT du conseiller.
 *
 * CE N'EST PAS UN QUESTIONNAIRE INVESTISSEUR : le conseiller le remplit, en
 * répond et s'y engage. Rien de ce module ne descend au portail client ni
 * dans un mail (interdiction de divulgation du mémo) : ces appels sont tous
 * authentifiés, comme le reste du CGP.
 *
 * Le barème n'est jamais servi : l'écran pose les questions et demande au
 * serveur ce qu'elles valent (`evaluerLcbft`), il ne le refait pas.
 */
import { requete } from "@/lib/api";

export type ModeleLcbft = "lcbft_client";
export type NiveauLcbft = "normale" | "renforcee" | "refus_propose";

/** Du moins sévère au plus sévère : un niveau retenu ne peut que monter. */
export const NIVEAUX_LCBFT: NiveauLcbft[] = ["normale", "renforcee", "refus_propose"];

export const LIBELLE_NIVEAU_LCBFT: Record<NiveauLcbft, string> = {
  normale: "Vigilance normale",
  renforcee: "Vigilance renforcée",
  refus_propose: "Refus d'accompagnement proposé",
};

export interface QuestionLcbft {
  cle: string;
  question: string;
  /** single (un choix), bool (oui/non), montant (euros), texte sinon. */
  type: string;
  options: { code: string; libelle: string }[];
  obligatoire: boolean;
  /** Question d'un acte (retrait, avance, rachat) : posée au seul contrôle
   *  d'affaire, jamais au contrôle client. */
  operation?: boolean;
  /** Question conditionnelle : posée, et obligatoire, seulement
   *  quand la réponse à `cle` vaut l'une des `valeurs` (fonction d'une PPE,
   *  identité d'un tiers payeur). */
  si?: { cle: string; valeurs: (string | boolean)[] } | null;
}

export interface DefinitionLcbft {
  questions: QuestionLcbft[];
}

export type ReponsesLcbft = Record<string, string | number | boolean | null>;

interface CouperetLcbft {
  motif: string;
  libelle: string;
  niveau: string;
}

/** Ce que le moteur dit de réponses, sans rien écrire. */
export interface EvaluationLcbft {
  niveau: NiveauLcbft;
  couperets: CouperetLcbft[];
  score: number;
  seuil_renforcee: number;
  visio_requise: boolean;
  justificatifs_requis: string[];
}

/** Un contrôle FIGÉ. `niveau` fait foi : le retenu s'il existe,
 *  sinon le calculé. */
export interface ControleLcbft extends EvaluationLcbft {
  id: string;
  modele: ModeleLcbft;
  niveau_calcule: NiveauLcbft;
  niveau_retenu: NiveauLcbft | null;
  retenu_motif: string | null;
  engagement_le: string | null;
  engage_par_nom: string | null;
  valide_le: string | null;
}

export interface EtatLcbft {
  /** NUL n'est pas « vigilance normale » : un contrôle absent ne se lit
   *  jamais comme un contrôle réussi. */
  client: ControleLcbft | null;
  historique: ControleLcbft[];
  /** LE CONTRÔLE CLIENT EST-IL DÛ ? Faux sur un dossier
   *  standard : la ligne « LCB-FT client » ne s'affiche alors pas, sauf si
   *  un contrôle a déjà été figé. `motifs` dit pourquoi il sort, `prefill`
   *  ce que la fiche impose au questionnaire. Facultatifs dans le type pour
   *  les fixtures d'avant ce lot ; le serveur les sert toujours. */
  requis?: boolean;
  motifs?: { motif: string; libelle: string }[];
  prefill?: ReponsesLcbft;
  /** Les correspondances du criblage déjà posées, statuées ou non : le
   *  badge « Gel à lever » de la fiche et la levée de doute restée lisible.
   *  Facultatif pour les anciennes fixtures. */
  correspondances?: CorrespondanceCriblage[];
  /** Figer un contrôle et statuer une correspondance sont permis à qui
   *  peut écrire le dossier, ou porter la conformité de son cabinet.
   *  « Contrôler », « Lever » et « Retenir » ne s'offrent qu'avec lui.
   *  Facultatif pour les fixtures ; le serveur le sert toujours. */
  peut_controler_lcbft?: boolean;
}

export interface CorpsControleLcbft {
  modele: ModeleLcbft;
  reponses: ReponsesLcbft;
  engagement: boolean;
  niveau_retenu?: NiveauLcbft | null;
  retenu_motif?: string | null;
}

export function lireDefinitionLcbft(): Promise<DefinitionLcbft> {
  return requete<DefinitionLcbft>("/referentiel/questionnaire-lcbft");
}

export function lireEtatLcbft(personneId: string): Promise<EtatLcbft> {
  return requete<EtatLcbft>(`/personnes/${personneId}/lcbft`);
}

/** Le niveau que ces réponses produiraient, SANS RIEN ÉCRIRE : le
 *  conseiller le lit avant de s'engager. */
export function evaluerLcbft(
  personneId: string, reponses: ReponsesLcbft, modele: ModeleLcbft,
): Promise<EvaluationLcbft> {
  return requete<EvaluationLcbft>(`/personnes/${personneId}/lcbft/evaluation`, {
    method: "POST",
    body: JSON.stringify({ reponses, modele }),
  });
}

/** Fige un contrôle : une ligne NEUVE à chaque appel, jamais une retouche. */
export function enregistrerControleLcbft(
  personneId: string, corps: CorpsControleLcbft,
): Promise<ControleLcbft> {
  return requete<ControleLcbft>(`/personnes/${personneId}/lcbft`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

/** Un rapprochement entre la personne et une ligne du registre national des
 *  gels. Les motifs publiés par le Trésor descendent avec : une correspondance ne
 *  se lève pas sans savoir qui la liste vise. */
export interface CorrespondanceCriblage {
  id: string;
  nom_registre: string;
  /** « nom » ou « alias » : un alias qui se rapproche n'a pas la même force,
   *  et celui qui lève doit le savoir. */
  source: string;
  nature: string | null;
  date_naissance_registre: string | null;
  motifs_registre: string;
  fondements: string[];
  statut: "a_lever" | "levee" | "retenue";
  motif: string | null;
  statue_le: string | null;
  statue_par_nom: string | null;
}

/** L'état du criblage contre le registre des gels. `etat` est l'une
 *  des quatre valeurs de la question `gel_avoirs` : l'écran la recopie dans
 *  le contrôle, où elle devient un couperet. */
export interface EtatCriblage {
  etat: string;
  registre_disponible: boolean;
  publication_le: string | null;
  correspondances: CorrespondanceCriblage[];
}

export function lireCriblage(personneId: string): Promise<EtatCriblage> {
  return requete<EtatCriblage>(`/personnes/${personneId}/criblage`);
}

/** Un humain lève ou retient, avec son motif écrit. Jamais l'outil :
 *  les homonymes sont garantis sur les noms courants, la décision porte un
 *  nom, une date et une raison. Une correspondance déjà statuée se corrige
 *  en statuant autrement, avec un nouveau motif. */
export function statuerCorrespondance(
  correspondanceId: string,
  statut: "levee" | "retenue",
  motif: string,
): Promise<CorrespondanceCriblage> {
  return requete<CorrespondanceCriblage>(
    `/criblage/correspondances/${correspondanceId}/statut`,
    { method: "POST", body: JSON.stringify({ statut, motif }) },
  );
}
