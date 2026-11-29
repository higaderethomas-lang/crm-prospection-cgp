/**
 * L'enveloppe de signature : N documents, une
 * demande chez le prestataire, un mail par signataire.
 *
 * Le wizard ne décide de rien : `lireCandidats` porte la vérité des états
 * (prêt, à finaliser, à générer, à faire, refusé), des signataires possibles
 * et de l'annexe. L'écran compose, le serveur garde.
 */
import { requete, ApiError, API_BASE_URL } from "@/lib/api";
import { jetonAcces } from "@/lib/auth";
import type { TypeDocumentReglementaire } from "@/lib/api-reglementaire";
import type { SignalSignatureElectronique } from "@/lib/api-yousign";

/** Les états d'un document candidat à l'envoi. Les TROIS étapes d'un
 *  document se lisent ici : `pret` (généré, prêt à partir), `parti` (envoyé
 *  en signature), `signe`. Le serveur les distingue : sans
 *  cela, `signe` retomberait sur `parti` et un document signé s'afficherait
 *  « Envoyé en signature ». */
type EtatCandidat =
  | "pret" | "a_finaliser" | "a_generer" | "a_faire" | "refuse" | "parti"
  | "signe";

export interface Candidat {
  type: TypeDocumentReglementaire;
  /** La personne dont c'est le document : la fiche ouverte, ou un membre du
   *  foyer pour SON DER (un DER par personne). C'est chez elle
   *  que « Générer » crée le document, et elle seule le signe par défaut. */
  personne_id?: string | null;
  libelle: string;
  document_id: string | null;
  etat: EtatCandidat;
  motif: string | null;
}

export interface SignatairePossible {
  personne_id: string;
  nom: string;
  email: string | null;
  role: "client" | "conjoint" | "representant";
}

export interface Candidats {
  nom_propose: string;
  expire_le_propose: string;
  attendus: Candidat[];
  autres: Candidat[];
  signataires_possibles: SignatairePossible[];
  conseiller: { nom: string; email: string | null };
}

export interface CorpsEnveloppe {
  nom: string;
  expire_le: string | null;
  signataires: { personne_id: string; nom: string; email: string | null }[];
  /** `signataires` : les `personne_id` des clients qui signent CE document. */
  documents: { document_id: string; signataires: string[] }[];
}

interface SignataireEnveloppe {
  id: string;
  personne_id: string | null;
  nom: string;
  email: string | null;
  signe_le: string | null;
}

interface DocumentEnveloppe {
  document_id: string;
  type: TypeDocumentReglementaire;
  libelle: string;
  ordre: number;
  statut: "brouillon" | "finalise" | "envoye_signature" | "signe" | "refuse";
  signe_le: string | null;
  signataires: SignataireEnveloppe[];
}

export interface Enveloppe {
  id: string;
  personne_id: string;
  nom: string;
  statut: "envoyee" | "signee" | "refusee" | "annulee";
  expire_le: string | null;
  envoyee_le: string;
  reference_signature_externe: string | null;
  documents: DocumentEnveloppe[];
  /** L'union : « n sur m documents signés » par personne. */
  signataires: {
    personne_id: string | null; nom: string; email: string | null;
    documents: number; signes: number;
  }[];
  en_retard: boolean;
  /** Le jour de génération du plus récent document : une signature ne peut
   *  pas le précéder (CONF-2), c'est le `min` de « Signé le ». */
  date_signature_min?: string | null;
}

/** Les contrôles LCB-FT ne se proposent JAMAIS dans une enveloppe client
 *  (comme le retrait de la vigilance du bilan) : les faire
 *  signer au client lui dirait son niveau de vigilance. Le serveur ne les
 *  sert plus ; l'écran tient la même règle. */
const TYPES_HORS_ENVELOPPE_CLIENT: ReadonlySet<string> = new Set([
  "rapport_lcb_ft", "lcb_ft_affaire",
]);

function sansControlesLcbft(candidats: Candidats): Candidats {
  return {
    ...candidats,
    autres: candidats.autres.filter((c) => !TYPES_HORS_ENVELOPPE_CLIENT.has(c.type)),
  };
}

export function lireCandidats(personneId: string): Promise<Candidats> {
  return requete<Candidats>(
    `/personnes/${personneId}/enveloppes-signature/candidats`,
  ).then(sansControlesLcbft);
}

export interface EnveloppeEnvoyee extends Enveloppe {
  signature_electronique?: SignalSignatureElectronique | null;
}

export function creerEnveloppe(
  personneId: string, corps: CorpsEnveloppe,
): Promise<EnveloppeEnvoyee> {
  return requete<EnveloppeEnvoyee>(`/personnes/${personneId}/enveloppes-signature`, {
    method: "POST",
    body: JSON.stringify(corps),
  });
}

export function listerEnveloppes(personneId: string): Promise<{ elements: Enveloppe[] }> {
  return requete<{ elements: Enveloppe[] }>(`/personnes/${personneId}/enveloppes-signature`);
}

export function confirmerEnveloppe(id: string, dateSignature: string): Promise<Enveloppe> {
  return requete<Enveloppe>(`/enveloppes-signature/${id}/confirmer`, {
    method: "POST",
    body: JSON.stringify({ date_signature: dateSignature }),
  });
}

export function refuserEnveloppe(id: string): Promise<Enveloppe> {
  return requete<Enveloppe>(`/enveloppes-signature/${id}/refuser`, { method: "POST" });
}

export function annulerEnveloppe(id: string): Promise<Enveloppe> {
  return requete<Enveloppe>(`/enveloppes-signature/${id}/annuler`, { method: "POST" });
}

export function relancerEnveloppe(id: string): Promise<unknown> {
  return requete<unknown>(`/enveloppes-signature/${id}/relancer`, { method: "POST" });
}

/** Le PDF d'un document en URL de blob, pour l'aperçu du wizard : route
 *  authentifiée, jamais un simple `src` (même règle qu'`ouvrirPdfDocument`).
 *  À révoquer par l'appelant (`URL.revokeObjectURL`). */
export function urlBlobPdfDocument(documentId: string): Promise<string> {
  return urlBlobPdf(`/documents-reglementaires/${documentId}/pdf`);
}


async function urlBlobPdf(chemin: string): Promise<string> {
  const jeton = await jetonAcces();
  const reponse = await fetch(`${API_BASE_URL}${chemin}`, {
    headers: jeton ? { Authorization: `Bearer ${jeton}` } : {},
  });
  if (!reponse.ok) {
    throw new ApiError(reponse.status, "pdf_indisponible", "Le PDF n'a pas pu être lu.");
  }
  return URL.createObjectURL(await reponse.blob());
}
