/**
 * L'ÉTAT DE LA CONFORMITÉ CLIENT, EN ÉTAPES.
 *
 * Le bandeau de la carte Documents dit « n étapes sur m prêtes » et ce qui
 * manque en clair ; chaque ligne porte un rond d'état. Les deux lisent CE
 * fichier : la ligne et le bandeau ne peuvent pas se contredire.
 *
 * RIEN DE NEUF N'EST CALCULÉ : les documents, la complétude du bilan,
 * l'état LCB-FT et les enveloppes sont ceux que les
 * cartes lisaient déjà. Ce module les range.
 */
import type { CorrespondanceCriblage, EtatLcbft } from "@/lib/api-lcbft";
import type { DocumentGenere } from "@/lib/api-reglementaire";

/** Le rond d'une ligne : vide, demi doré, vert coché. */
export type Rond = "a_faire" | "en_cours" | "fait";

type CleEtape = "der" | "bilan" | "lcbft";

export interface Etape {
  cle: CleEtape;
  rond: Rond;
  /** Prête pour l'envoi en signature (ou déjà partie, ou signée). */
  pret: boolean;
  /** Ce qu'il reste à faire, à l'infinitif, pour la phrase du bandeau. Nul
   *  quand l'étape est prête. */
  manque: string | null;
}

/** Où en est le dossier d'une personne, vu du bandeau. */
export type Phase = "a_preparer" | "pret" | "en_signature" | "signe";

/** Un document figé : il a un PDF, il peut partir ou est parti. */
const FIGES = new Set(["finalise", "envoye_signature", "signe"]);

/** L'étape d'un document de la personne (DER) ou du foyer (bilan).
 *
 *  `complet` : la complétude du bilan, sans objet pour le DER. Un
 *  bilan figé puis redevenu incomplet (une donnée effacée) n'est plus prêt :
 *  le serveur refuserait de l'envoyer tel quel, et le conseiller doit le
 *  savoir avant le wizard. Un bilan SIGNÉ reste fait : il est opposable tel
 *  qu'il a été signé. */
export function etapeDocument(
  type: "der" | "bilan_patrimonial",
  doc: DocumentGenere | undefined,
  { complet = true, pourcentage = 100, duFoyer = false }: {
    complet?: boolean; pourcentage?: number; duFoyer?: boolean;
  } = {},
): Etape {
  const cle: CleEtape = type === "der" ? "der" : "bilan";
  const nom = type === "der" ? "le DER" : duFoyer ? "le bilan du foyer" : "le bilan";
  if (doc?.statut === "signe") return { cle, rond: "fait", pret: true, manque: null };
  if (cle === "bilan" && !complet) {
    return { cle, rond: pourcentage > 0 ? "en_cours" : "a_faire", pret: false, manque: `compléter ${nom}` };
  }
  /* Parti en signature : l'étape est faite (rien à préparer), le rond reste
     doré tant que la signature n'est pas revenue. */
  if (doc?.statut === "envoye_signature") return { cle, rond: "en_cours", pret: true, manque: null };
  if (doc && FIGES.has(doc.statut)) return { cle, rond: "fait", pret: true, manque: null };
  if (doc?.statut === "refuse") return { cle, rond: "a_faire", pret: false, manque: `régénérer ${nom}` };
  /* Un brouillon de document composé est une création dont le figeage a
     échoué (`DocumentReglementaireCard.creer`) : il reste à générer. */
  return {
    cle,
    rond: doc?.statut === "brouillon" || cle === "bilan" ? "en_cours" : "a_faire",
    pret: false,
    manque: `générer ${nom}`,
  };
}

/** Le statut de gel le plus grave (le retenu prime), comme le badge de la
 *  liste des clients signés. */
export function statutGel(correspondances: CorrespondanceCriblage[]): "retenue" | "a_lever" | null {
  if (correspondances.some((c) => c.statut === "retenue")) return "retenue";
  if (correspondances.some((c) => c.statut === "a_lever")) return "a_lever";
  return null;
}

/** L'étape LCB-FT client, ou `null` quand elle ne sort pas (ni due,
 *  ni contrôle figé, ni correspondance). Même règle que la ligne
 *  (`ControleLcbft`) : une étape qui ne s'affiche pas ne se compte pas. */
export function etapeLcbft(etat: EtatLcbft | undefined): Etape | null {
  if (!etat) return null;
  const correspondances = etat.correspondances ?? [];
  if (!etat.requis && !etat.client && correspondances.length === 0) return null;
  const gel = statutGel(correspondances);
  if (gel) {
    return {
      cle: "lcbft", rond: etat.client ? "en_cours" : "a_faire", pret: false,
      /* Un gel RETENU se revoit en statuant autrement (levée de doute,
         `ControleLcbft`) : c'est ce geste-là que la phrase nomme. */
      manque: gel === "a_lever" ? "lever le doute du criblage LCB-FT" : "revoir le gel LCB-FT retenu",
    };
  }
  if (etat.client) return { cle: "lcbft", rond: "fait", pret: true, manque: null };
  return { cle: "lcbft", rond: "a_faire", pret: false, manque: "contrôler la LCB-FT" };
}

/** La phase du dossier. Signé et en cours de signature se lisent sur les
 *  documents de la personne, EXACTEMENT comme l'enveloppe le faisait
 *  (`EnveloppeConformite`) : tout signé -> signé ; rien de neuf à
 *  envoyer et au moins un document parti -> en signature. */
export function phaseDuDossier(
  documents: (DocumentGenere | undefined)[],
  etapes: Etape[],
): Phase {
  const toutSigne = documents.length > 0 && documents.every((d) => d?.statut === "signe");
  if (toutSigne) return "signe";
  const aEnvoyer = documents.some((d) => d?.statut === "finalise");
  if (!aEnvoyer && documents.some((d) => d?.statut === "envoye_signature")) return "en_signature";
  return etapes.length > 0 && etapes.every((e) => e.pret) ? "pret" : "a_preparer";
}

/** « a, b et c » : la liste française. */
export function listeFrancaise(elements: string[]): string {
  if (elements.length <= 1) return elements.join("");
  return `${elements.slice(0, -1).join(", ")} et ${elements[elements.length - 1]}`;
}

/** Le titre du bandeau tant que le dossier se prépare. */
export function titreAvancement(etapes: Etape[]): string {
  const pretes = etapes.filter((e) => e.pret).length;
  if (etapes.length > 0 && pretes === etapes.length) return "Prêt pour la signature";
  if (pretes === 0) return "Aucune étape prête";
  return `${pretes} étape${pretes > 1 ? "s" : ""} sur ${etapes.length} prête${pretes > 1 ? "s" : ""}`;
}

/** Ce qui manque, en une phrase : « Pour envoyer en signature : compléter le
 *  bilan et contrôler la LCB-FT. » Vide quand rien ne manque. */
export function phraseManques(etapes: Etape[]): string {
  const manques = etapes.map((e) => e.manque).filter((m): m is string => !!m);
  if (manques.length === 0) return "";
  return `Pour envoyer en signature : ${listeFrancaise(manques)}.`;
}

/** La pastille d'un onglet du foyer : vert signé, doré en chemin (une étape
 *  prête au moins, ou parti), rouge rien de prêt. */
export function couleurPastille(phase: Phase, etapes: Etape[]): "succes" | "or" | "alerte" {
  if (phase === "signe") return "succes";
  if (phase !== "a_preparer" || etapes.some((e) => e.pret)) return "or";
  return "alerte";
}
