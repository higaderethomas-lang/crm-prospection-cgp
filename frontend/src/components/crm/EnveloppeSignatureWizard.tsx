/**
 * Le wizard de l'enveloppe de signature : cinq étapes, Enveloppe, Documents,
 * Prévisualisation, Signataires, Envoi.
 *
 * IL NE DÉCIDE DE RIEN. `lireCandidats` dit l'état de chaque document
 * attendu et le geste qui le fait avancer ; l'envoi est gardé au serveur
 * (documents non finalisés nommés, LCB-FT, annexe). L'écran compose : quels
 * documents, dans quel ordre, qui signe quoi.
 *
 * LE CONSEILLER SIGNE TOUT, EN PREMIER. Il n'est pas une case à cocher :
 * le serveur le pose, l'écran le montre. Sur un foyer, les membres se
 * cochent, et la grille « qui signe quoi » se règle par document.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown, ArrowUp, Check, Loader2, Send, Sparkles,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { clesCrm } from "@/hooks/useCrm";
import { ApiError } from "@/lib/api";
import { amener } from "@/lib/amener";
import { LIEN_REGLAGES_YOUSIGN } from "@/lib/chemins";
import { messageErreur } from "@/lib/erreurs";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { SignalSignatureElectronique } from "@/components/commun/SignalSignatureElectronique";
import { dateCourte } from "@/lib/formats";
import { deNom } from "@/lib/noms";
import {
  creerDocumentGenere, finaliserDocumentGenere, recomposerDocumentGenere, TYPES_COMPOSES,
} from "@/lib/api-reglementaire";
import {
  creerEnveloppe, lireCandidats,
  type Candidat, type Candidats, type Enveloppe,
} from "@/lib/api-enveloppes";
import type { SignalSignatureElectronique as Signal } from "@/lib/api-yousign";
import { useCompteYousign } from "@/hooks/useCompteYousign";
import { useVerrouGeste } from "@/hooks/useVerrouGeste";
import { isoAujourdhui, isoDepuisDate } from "@/lib/date-locale";
/* L'aperçu PDF est partagé avec l'atelier du bilan. */
import { ApercuPdfDocument } from "@/components/crm/ApercuPdfDocument";
import { OrbeAttente } from "@/components/commun/OrbeAttente";
import { ChampDateIso } from "@/components/commun/ChampDate";

const ETAPES = [
  { titre: "Enveloppe" },
  { titre: "Documents" },
  { titre: "Prévisualisation" },
  { titre: "Signataires" },
  { titre: "Envoi" },
] as const;

/* POURQUOI UNE LIGNE NE SE COCHE PAS. SEUL UN DOCUMENT
   FINALISÉ SE COCHE : le serveur refuse tout le reste à l'envoi (409
   `documents_non_finalises`). Une case grisée sans un mot se lisait comme
   une panne ; chaque ligne retenue dit désormais ce qui la retient et le
   geste qui la débloque, à défaut du motif du serveur. */
/* Les motifs sont écrits en phrases autonomes, ici comme au serveur : ils
   se lisent tels quels, sans préfixe d'état devant. */
const POURQUOI_PAS_COCHABLE: Record<Exclude<Candidat["etat"], "pret">, string> = {
  a_finaliser: "Brouillon.",
  a_generer: "À générer.",
  /* PAS « en tête de cet onglet » : ce repli sert les trois questionnaires,
     et celui du risque se remplit sur la ligne de business potentiel. */
  a_faire: "Questionnaire non validé.",
  refuse: "Signature refusée.",
  parti: "Déjà envoyé.",
  // Distingué de `parti` : les deux sont partis, mais
  // seul celui-ci a été signé, et le dire évite de laisser croire qu'une
  // signature est encore attendue.
  signe: "Déjà signé.",
};

export const clesEnveloppes = {
  candidats: (personneId: string) => ["enveloppes", "candidats", personneId, "client"] as const,
  /** Le préfixe de TOUS les candidats d'une personne, toutes familles et
   *  propositions : ce qu'un envoi, un refus ou une annulation invalident.
   *  La liste de la Conformité produit les lit ; sans eux, elle dirait
   *  « Prêt » sous une enveloppe « Envoyé en signature » jusqu'au rechargement. */
  candidatsDe: (personneId: string) => ["enveloppes", "candidats", personneId] as const,
  liste: (personneId: string) => ["enveloppes", "liste", personneId] as const,
};

/** Le premier jour qu'une validité d'enveloppe peut prendre : demain, au
 *  calendrier local (`setDate` et non + 24 h : le jour du changement d'heure
 *  en compte 25). */
const demain = () => {
  const jour = new Date();
  jour.setDate(jour.getDate() + 1);
  return isoDepuisDate(jour);
};

/* Le rôle d'un signataire en français : sinon le code `representant`
   s'afficherait tel quel, en capitales et sans accent. */
const LIBELLE_ROLE: Record<string, string> = {
  client: "Client",
  conjoint: "Conjoint",
  representant: "Représentant légal",
};

interface SignataireEcran {
  personne_id: string;
  nom: string;
  email: string;
  role: string;
  coche: boolean;
}

/** Les pièces À UNE PERSONNE : son DER (un DER par membre du foyer), ses
 *  questionnaires, et les pièces de SON contrat, que seul le souscripteur
 *  signe (la conjointe ne signe pas celles de son mari). Le mandat
 *  d'arbitrage et le rapport annuel des arbitrages et le suivi annuel en
 *  sont aussi : toutes les pièces ancrées au contrat (`TYPES_ANCRES_AU_CONTRAT`
 *  du back), que le serveur refuse de faire signer par un client qui n'est
 *  pas partie au contrat. */
const PIECES_PERSONNELLES: ReadonlySet<string> = new Set([
  "der", "kyc", "questionnaire_esg", "questionnaire_risque", "rapport_adequation",
  "mandat_arbitrage", "rapport_arbitrage_annuel", "suivi_annuel",
  // La mention d'une opération, comme sa DA, ne se signe que par le
  // titulaire du contrat (422 `signataire_operation`).
  "mention_non_conseil",
]);

/** Les pièces d'un contrat SIGNÉ, toujours ancrées à son affaire : le
 *  serveur refuse qu'un autre que son souscripteur les signe (422). Leur case
 *  ne se coche donc pas pour un autre membre. */
const PIECES_DU_CONTRAT_SIGNE: ReadonlySet<string> = new Set([
  "mandat_arbitrage", "rapport_arbitrage_annuel", "suivi_annuel",
]);

/** Qui signe un document par défaut, parmi les clients COCHÉS. Une pièce
 *  personnelle : son titulaire (celui du candidat, à défaut la fiche
 *  ouverte), et lui seul - décoché, personne (l'étape le retient alors :
 *  « n'a aucun signataire client »). Le repli sur tous les cochés ne vaut
 *  que pour un titulaire qui n'est pas signataire possible : une société,
 *  signée par son représentant ; une pièce de son contrat signé va à lui
 *  seul. Le bilan du foyer et toute autre pièce : tous les cochés. Le
 *  conseiller signe toujours devant, et ajuste ensuite case par case.
 *  Exportée pour être vérifiée seule. */
// eslint-disable-next-line react-refresh/only-export-components
function signatairesParDefaut(
  documentId: string,
  candidatsConnus: Candidat[],
  coches: { personne_id: string }[],
  possibles: { personne_id: string; role?: string }[],
  personneId: string,
): string[] {
  const candidat = candidatsConnus.find((c) => c.document_id === documentId);
  const type = candidat?.type;
  return signatairesDuType(
    type, candidat?.personne_id ?? personneId,
    coches.map((s) => s.personne_id), possibles.map((s) => s.personne_id),
    representantDe(possibles),
  );
}

/** Le représentant légal parmi les signataires possibles : celui qui signe
 *  pour une société (`signataire_de` du back). */
function representantDe(possibles: { personne_id: string; role?: string }[]): string | undefined {
  return possibles.find((s) => s.role === "representant")?.personne_id;
}

function signatairesDuType(
  type: string | undefined, titulaire: string, coches: string[], possibles: string[],
  representant?: string,
): string[] {
  if (!type || !PIECES_PERSONNELLES.has(type)) return coches;
  if (!possibles.includes(titulaire)) {
    /* Une société : la pièce de son contrat signé ne se signe que par son
       représentant, le serveur refuse tout autre. */
    if (!representant || !PIECES_DU_CONTRAT_SIGNE.has(type)) return coches;
    return coches.includes(representant) ? [representant] : [];
  }
  return coches.includes(titulaire) ? [titulaire] : [];
}

/** Ce que l'enveloppe peut encore porter : ni à faire, ni déjà signé, parti
 *  ou refusé. */
const ENVOYABLES: ReadonlySet<string> = new Set(["pret", "a_finaliser", "a_generer"]);

/** Les clients qui signent au moins une pièce que l'enveloppe peut porter.
 *  Les autres ne partent pas cochés : dans une enveloppe de contrat, la
 *  conjointe s'afficherait signataire de rien (« 0/2 »), alors que le serveur
 *  ne lui envoie aucune demande. Sans pièce envoyable, tous. */
function signatairesUtiles(
  attendus: Candidat[], tous: string[], personneId: string,
): Set<string> {
  const utiles = new Set(
    attendus
      .filter((c) => ENVOYABLES.has(c.etat))
      .flatMap((c) => signatairesDuType(c.type, c.personne_id ?? personneId, tous, tous)),
  );
  return utiles.size > 0 ? utiles : new Set(tous);
}

export function EnveloppeSignatureWizard({
  personneId, onOpenChange, onEnvoyee, etapeInitiale = 1,
}: {
  personneId: string;
  onOpenChange: (ouvert: boolean) => void;
  onEnvoyee?: (enveloppe: Enveloppe) => void;
  /** L'étape d'ouverture. 1 par défaut : le geste normal est « Envoyer en
   *  signature », et l'enveloppe se nomme avant de se remplir. OUVERT SUR
   *  UN DOCUMENT (une ligne « À finaliser » de la Conformité produit), on
   *  entre à l'étape 2 : c'est là que « Finaliser » et « Générer » vivent,
   *  et faire traverser l'écran du nom pour y arriver est un pas de plus
   *  entre le conseiller et son geste. */
  etapeInitiale?: number;
}) {
  const qc = useQueryClient();
  const cleCandidats = clesEnveloppes.candidats(personneId);
  const candidats = useQuery({
    queryKey: cleCandidats,
    queryFn: () => lireCandidats(personneId),
  });

  const [etape, setEtape] = useState(etapeInitiale);
  const [nom, setNom] = useState("");
  const [expireLe, setExpireLe] = useState("");
  /* Les documents cochés, DANS L'ORDRE d'envoi. */
  const [selection, setSelection] = useState<string[]>([]);
  const [signataires, setSignataires] = useState<SignataireEcran[]>([]);
  /* document_id -> personne_id des clients qui le signent. */
  const [grille, setGrille] = useState<Record<string, string[]>>({});
  const [geste, setGeste] = useState<string | null>(null);
  const [erreurEnvoi, setErreurEnvoi] = useState<string | null>(null);
  const [signal, setSignal] = useState<Signal | null>(null);
  /* L'ANNEXE QUI N'EST PAS PARTIE SE DIT : illisible au coffre ou refusée
     par Yousign, elle manquerait au client sans que personne le sache. L'envoi est fait ; la fenêtre reste ouverte sur la
     phrase, comme pour le signal d'un envoi sans Yousign. */
  const apresEnvoi = signal !== null;
  /* LE REFUS DES GESTES DE FABRICATION, ÉCRIT DANS LE PIED.
     Générer, finaliser et régénérer partaient en `toast.error` et aucun
     Toaster n'est monté : un gabarit vide qui refuse de
     se finaliser laissait la ligne sur « à finaliser » sans dire pourquoi, et
     le bouton avait l'air de ne rien faire. L'envoi, lui, avait déjà sa
     phrase à l'écran (`erreurEnvoi`) : c'est ce précédent qu'on étend aux
     trois gestes d'avant. */
  const { compteRendu, refus, effacer } = useCompteRendu();
  /* CE QUE LE CONSEILLER N'A PLUS À DEMANDER : régénérer des documents
     qu'il vient de créer et de valider.

     DEUX CHOSES ÉTAIENT CONFONDUES SOUS UN MÊME BOUTON. « Générer » et
     « Finaliser » ne demandaient aucune décision : le contenu était déjà
     écrit et validé, il ne restait qu'à fabriquer le PDF. Les proposer comme
     un geste faisait relire au conseiller un travail qu'il venait de finir,
     et le mot « régénérer » lui laissait croire qu'il allait le perdre.

     Ces deux états se cochent donc d'office et se fabriquent SEULS, au
     passage à l'étape suivante. Le moment ne change pas - la fabrication a
     toujours lieu dans le wizard d'envoi, jamais avant (un document
     finalisé ne se recompose jamais, donc on génère tard) - c'est
     le clic de trop qui disparaît.

     CE QUI GARDE SON BOUTON, parce qu'il y a une vraie décision derrière :
     `refuse` (« Régénérer » refait un document que le client a
     refusé). Et `a_faire` reste bloqué avec son motif : là, il manque un
     travail réel, pas une fabrication. */
  const [aFabriquer, setAFabriquer] = useState<string[]>([]);
  const cleCandidat = (c: Candidat) => `${c.type}:${c.personne_id ?? ""}`;
  const seFabriqueSeul = (c: Candidat) =>
    c.etat === "a_generer" || c.etat === "a_finaliser";
  const initialise = useRef(false);

  /* Le premier chargement pose les valeurs proposées ; les rechargements
     (après un geste Finaliser / Générer) ne touchent qu'à la sélection,
     pour y ajouter ce qui vient d'être rendu prêt. */
  useEffect(() => {
    const data = candidats.data;
    if (!data) return;
    if (!initialise.current) {
      initialise.current = true;
      setNom(data.nom_propose);
      setExpireLe(data.expire_le_propose);
      const prets = data.attendus
        .filter((c) => c.etat === "pret" && c.document_id)
        .map((c) => c.document_id as string);
      setSelection(prets);
      setAFabriquer(
        data.attendus.filter(seFabriqueSeul).map(cleCandidat),
      );
      // Les noms des documents cochés d'entrée, retenus comme ceux que les
      // gestes de l'étape 2 ajouteront ensuite.
      setLibellesRetenus(Object.fromEntries(
        [...data.attendus, ...data.autres]
          .filter((c) => c.document_id)
          .map((c) => [c.document_id as string, c.libelle]),
      ));
      const utiles = signatairesUtiles(
        data.attendus, data.signataires_possibles.map((s) => s.personne_id), personneId,
      );
      const possibles = data.signataires_possibles.map((s) => ({
        personne_id: s.personne_id, nom: s.nom, email: s.email ?? "",
        role: s.role, coche: utiles.has(s.personne_id),
      }));
      setSignataires(possibles);
      setGrille(Object.fromEntries(
        prets.map((id) => [id, signatairesParDefaut(
          id, data.attendus, possibles.filter((s) => s.coche), possibles, personneId,
        )]),
      ));
    }
  }, [candidats.data, personneId]);

  const tous = useMemo<Candidat[]>(
    () => [...(candidats.data?.attendus ?? []), ...(candidats.data?.autres ?? [])],
    [candidats.data],
  );
  /* LE LIBELLÉ SUIT LE DOCUMENT COCHÉ (constaté au navigateur : les étapes
     Prévisualisation, Signataires et Envoi affichaient « 6ec1c509-8dc2-4c7a-8699-08204132bc02 » à la place du nom).
     `libelleDe` cherchait le nom dans la liste des candidats du moment et
     retombait sur L'IDENTIFIANT quand il ne l'y trouvait pas. La liste, elle,
     est rechargée à chaque geste de l'étape 2 : « Générer » crée le document,
     passe la proposition en signature, et la réponse suivante ne décrit plus
     le même état. Il suffisait d'un aller-retour pour que trois écrans se
     mettent à parler en UUID.

     Le remède ne dépend plus du rechargement : le nom est retenu AU MOMENT où
     le document entre dans la sélection, et il y reste. Le serveur garde la
     priorité (un libellé peut changer, celui du rapport dépend de sa
     proposition) ; la mémoire ne sert que de filet.

     ET PLUS JAMAIS D'IDENTIFIANT À L'ÉCRAN : le dernier repli est un mot
     français. Un UUID ne dit rien à un conseiller, et sur l'étape Signataires
     il lui demande de cocher qui signe quoi sans lui dire quoi. */
  const [libellesRetenus, setLibellesRetenus] = useState<Record<string, string>>({});
  const libelleDe = (documentId: string): string =>
    tous.find((c) => c.document_id === documentId)?.libelle
    ?? libellesRetenus[documentId]
    ?? "Document";

  const clientsCoches = signataires.filter((s) => s.coche);
  /* Le récapitulatif ne nomme que ceux qui signent une pièce : coché sans
     document, le conjoint y paraîtrait, et le serveur ne lui envoie rien. */
  const clientsQuiSignent = clientsCoches.filter((s) =>
    selection.some((id) => (grille[id] ?? []).includes(s.personne_id)));
  /* UNE PIÈCE DU CONTRAT SIGNÉ SE SIGNE PAR SON SOUSCRIPTEUR :
     la case des autres membres est inactive, le serveur la refuserait.
     Titulaire hors des signataires (une société) : seule la case de son
     représentant est active ; sans représentant parmi
     eux, rien n'est retenu. */
  const signePossible = (documentId: string, signataireId: string): boolean => {
    const candidat = tous.find((c) => c.document_id === documentId);
    if (!candidat || !PIECES_DU_CONTRAT_SIGNE.has(candidat.type)) return true;
    const titulaire = candidat.personne_id ?? personneId;
    if (signataires.some((s) => s.personne_id === titulaire)) return signataireId === titulaire;
    const representant = representantDe(signataires);
    return representant === undefined || signataireId === representant;
  };

  const cocherDocument = (
    documentId: string, coche: boolean, attendus?: Candidat[], libelle?: string,
  ) => {
    setSelection((s) => coche
      ? (s.includes(documentId) ? s : [...s, documentId])
      : s.filter((id) => id !== documentId));
    /* Le nom, retenu tant que le document est coché. `libelle` est celui du
       CANDIDAT CLIQUÉ, et c'est le seul fiable après un geste de l'étape 2 :
       la liste rechargée peut très bien ne plus décrire ce document (le
       rapport part en signature avec sa proposition), et c'est exactement le
       cas où l'écran se mettait à afficher un UUID. La liste ne sert que
       lorsque le document était déjà là. */
    if (coche) {
      const nom = libelle
        ?? (attendus ?? candidats.data?.attendus ?? [])
          .find((c) => c.document_id === documentId)?.libelle;
      if (nom) setLibellesRetenus((m) => ({ ...m, [documentId]: nom }));
    }
    setGrille((g) => (
      coche && !g[documentId]
        ? {
            ...g,
            [documentId]: signatairesParDefaut(
              documentId,
              [...(attendus ?? candidats.data?.attendus ?? []), ...(candidats.data?.autres ?? [])],
              clientsCoches,
              signataires,
              personneId,
            ),
          }
        : g
    ));
  };

  const deplacer = (documentId: string, sens: -1 | 1) => {
    setSelection((s) => {
      const i = s.indexOf(documentId);
      const j = i + sens;
      if (i < 0 || j < 0 || j >= s.length) return s;
      const copie = [...s];
      [copie[i], copie[j]] = [copie[j], copie[i]];
      return copie;
    });
  };

  const cocherSignataire = (signataireId: string, coche: boolean) => {
    setSignataires((liste) => liste.map((s) =>
      s.personne_id === signataireId ? { ...s, coche } : s));
    /* Recoché, il retrouve SES pièces par défaut, pas toutes : recoché sur
       tout, le conjoint signerait de nouveau les pièces de l'autre. */
    if (coche) {
      setGrille((g) => Object.fromEntries(
        Object.entries(g).map(([doc, ids]) =>
          [doc, ids.includes(signataireId)
            || !signatairesParDefaut(doc, tous, signataires, signataires, personneId)
              .includes(signataireId)
            ? ids : [...ids, signataireId]]),
      ));
    }
  };

  const cocherCellule = (documentId: string, personneId: string, coche: boolean) => {
    setGrille((g) => {
      const ids = g[documentId] ?? [];
      return {
        ...g,
        [documentId]: coche
          ? (ids.includes(personneId) ? ids : [...ids, personneId])
          : ids.filter((id) => id !== personneId),
      };
    });
  };

  /* Les gestes de l'étape 2 : chacun rend le document PRÊT, puis recharge
     les candidats et coche ce qui vient d'être fabriqué. */
  const recharger = async (
    documentPret?: string, personneDocument?: string | null, libelle?: string,
  ) => {
    const data = await qc.fetchQuery({
      queryKey: cleCandidats,
      queryFn: () => lireCandidats(personneId),
      staleTime: 0,
    });
    if (documentPret) cocherDocument(documentPret, true, data.attendus, libelle);
    await qc.invalidateQueries({ queryKey: clesCrm.documentsReglementaires(personneId) });
    // Le DER d'un membre du foyer vit dans SON dossier : sa fiche aussi
    // doit relire ses documents.
    if (personneDocument && personneDocument !== personneId) {
      await qc.invalidateQueries({ queryKey: clesCrm.documentsReglementaires(personneDocument) });
    }
    return data;
  };

  const finaliser = async (candidat: Candidat): Promise<boolean> => {
    if (!candidat.document_id) return false;
    setGeste(candidat.type);
    effacer();
    try {
      const doc = await finaliserDocumentGenere(candidat.document_id);
      await recharger(doc.id, null, candidat.libelle);
      return true;
    } catch (e) {
      refus(e, "Finalisation impossible.");
      return false;
    } finally {
      setGeste(null);
    }
  };

  /* RÉGÉNÉRER un brouillon composé (DER, bilan) : recomposé depuis les
     données du moment, puis finalisé. Sans lui, un brouillon de DER né vide
     avant le composeur ne se finaliserait pas, et rien ne le régénérerait. */
  const regenerer = async (candidat: Candidat): Promise<boolean> => {
    if (!candidat.document_id) return false;
    setGeste(candidat.type);
    effacer();
    try {
      const doc = await recomposerDocumentGenere(candidat.document_id);
      const pret = await finaliserDocumentGenere(doc.id);
      await recharger(pret.id, null, candidat.libelle);
      return true;
    } catch (e) {
      refus(e, "Régénération impossible.");
      return false;
    } finally {
      setGeste(null);
    }
  };

  const generer = async (candidat: Candidat): Promise<boolean> => {
    setGeste(candidat.type);
    effacer();
    try {
      /* PRÉPARER, JAMAIS EXPÉDIER. Le questionnaire passait
         par `envoyerQuestionnaireEnSignature`, qui l'envoyait SEUL en
         signature unitaire : il revenait « déjà parti », non cochable, et
         une demande partait chez le prestataire hors de l'enveloppe. */
      const doc = await creerDocumentGenere(candidat.personne_id ?? personneId, candidat.type);
      let pret: string | undefined = doc.statut === "finalise" ? doc.id : undefined;
      if (doc.statut === "brouillon") {
        try {
          pret = (await finaliserDocumentGenere(doc.id)).id;
        } catch (e) {
          // Un gabarit vide ne se finalise pas : le document existe, il se
          // complète depuis sa carte, le wizard le montre « à finaliser ».
          refus(e, "Le document est créé, mais pas encore finalisable.");
        }
      }
      await recharger(pret, candidat.personne_id, candidat.libelle);
      return true;
    } catch (e) {
      refus(e, "Génération impossible.");
      return false;
    } finally {
      setGeste(null);
    }
  };

  // Un geste, un envoi : le second clic
  // partait avant le rendu qui pose `isPending`, et revenait en 409
  // `document_actif_existant`.
  const verrouEnvoi = useVerrouGeste();
  const envoyer = useMutation({
    mutationFn: async () => {
      const grilleEnvoi = grille;
      const ids = selection;
      return creerEnveloppe(personneId, {
        nom: nom.trim(),
        expire_le: expireLe || null,
        signataires: clientsCoches.map((s) => ({
          personne_id: s.personne_id, nom: s.nom.trim(), email: s.email.trim() || null,
        })),
        documents: ids.map((id) => ({
          document_id: id,
          signataires: (grilleEnvoi[id] ?? []).filter((p) => clientsCoches.some((s) => s.personne_id === p)),
        })),
      });
    },
    onSuccess: async (enveloppe) => {
      await qc.invalidateQueries({ queryKey: clesCrm.documentsReglementaires(personneId) });
      await qc.invalidateQueries({ queryKey: clesEnveloppes.liste(personneId) });
      await qc.invalidateQueries({ queryKey: clesEnveloppes.candidatsDe(personneId) });
      onEnvoyee?.(enveloppe);
      if (enveloppe.signature_electronique) {
        setSignal(enveloppe.signature_electronique);
        return;
      }
      onOpenChange(false);
    },
    onError: (e) => {
      /* Les 409 du serveur se lisent tels quels, documents nommés : c'est
         la seule vérité, et elle dit quoi corriger. */
      if (e instanceof ApiError && e.code === "documents_non_finalises") {
        const details = (e.details as { documents?: { document_id: string; statut: string }[] } | undefined)?.documents ?? [];
        setErreurEnvoi(
          "Ces documents ne sont plus finalisés : "
          + details.map((d) => `${libelleDe(d.document_id)} (${d.statut})`).join(", ")
          + ". Revenez à l'étape Documents.",
        );
        return;
      }
      setErreurEnvoi(messageErreur(e, "L'envoi a échoué."));
    },
  });

  /* Ce qui retient le Suivant, étape par étape : la raison se lit. */
  /* AVANCER, EN FABRIQUANT CE QUI MANQUE. Depuis l'étape 2, le
     bouton ne fait pas que changer d'écran : il fabrique d'abord les
     documents cochés qui n'existent pas encore, puis passe à la suite. C'est
     ce qui remplace les boutons « Générer » et « Finaliser », un par ligne.

     UN PAR UN et non en parallèle : chacun mène à un rechargement des
     candidats, et deux gestes simultanés sur le même dossier se marcheraient
     dessus. Un échec arrête la série et laisse le conseiller à l'étape 2, où
     le compte rendu dit ce qui a bloqué - avancer sur un document manquant ne
     ferait que déplacer le refus à l'envoi. */
  /* LA FABRICATION SE NOMME SUR LE BOUTON. Les
     PDF se rendent EN SÉRIE, quelques secondes chacun (rendu Chromium), et
     « Préparation... » laissait un silence de plusieurs secondes sans dire
     ce qui se passe ni combien il en reste. Le libellé suit le document en
     cours : « Mise en forme : Rapport d'adéquation (1/3) ». Le MOMENT de la
     fabrication, lui, ne bouge pas (on génère tard, un finalisé ne se
     recompose jamais). */
  const [fabrication, setFabrication] = useState<
    { libelle: string; rang: number; total: number } | null
  >(null);
  const cocherFabrication = (c: Candidat, coche: boolean) => {
    const cle = cleCandidat(c);
    setAFabriquer((l) => (coche
      ? (l.includes(cle) ? l : [...l, cle])
      : l.filter((x) => x !== cle)));
  };

  const avancer = async () => {
    if (etape === 2) {
      const attendus = candidats.data?.attendus ?? [];
      const restants = attendus
        .filter((c) => seFabriqueSeul(c)
          && aFabriquer.includes(cleCandidat(c)));
      if (restants.length > 0) {
        try {
          for (const [i, c] of restants.entries()) {
            setFabrication({ libelle: c.libelle, rang: i + 1, total: restants.length });
            /* UN BROUILLON COMPOSÉ SE RECOMPOSE AVANT DE SE FIGER. Le DER et
               le bilan sont composés depuis la fiche : un brouillon né
               avant que le composeur ait tourné est vide et refuse de se
               finaliser. C'est
               ce que faisait le bouton « Régénérer », à côté de
               « Finaliser » ; la fabrication automatique le fait sans le
               demander, et le document part avec les données du moment
               plutôt qu'avec celles de sa création. */
            const fait = c.etat === "a_finaliser"
              ? (TYPES_COMPOSES.includes(c.type) ? await regenerer(c) : await finaliser(c))
              : await generer(c);
            if (!fait) return;
          }
        } finally {
          setFabrication(null);
        }
      }
    }
    setEtape(etape + 1);
  };

  const blocage = (): string | null => {
    if (etape === 1 && !nom.trim()) return "Donnez un nom à l'enveloppe.";
    /* Une enveloppe ne part pas déjà échue. Le serveur refuse aussi (422),
       l'écran le dit avant. */
    if (etape === 1 && expireLe && expireLe <= isoAujourdhui()) {
      return "La date de validité doit être postérieure à aujourd'hui.";
    }
    /* `aFabriquer` COMPTE AUTANT QUE `selection`. Un document
       qui n'attend que sa fabrication est bien coché à l'écran, mais il n'a
       pas encore d'identifiant : il n'entre dans `selection` qu'une fois
       fabriqué. Sans lui, l'étape retenait le conseiller sur « Cochez au
       moins un document » devant un écran où tout était coché. */
    if (etape === 2 && selection.length === 0 && aFabriquer.length === 0) {
      return "Cochez au moins un document.";
    }
    if (etape === 4) {
      if (clientsCoches.length === 0) return "Cochez au moins un signataire.";
      const orphelin = selection.find((id) =>
        !(grille[id] ?? []).some((p) => clientsCoches.some((s) => s.personne_id === p)));
      if (orphelin) return `« ${libelleDe(orphelin)} » n'a aucun signataire client.`;
    }
    return null;
  };
  const retenu = blocage();

  /* ENTRÉE AVANCE DEPUIS UN CHAMP DE TEXTE, COMME UN FORMULAIRE. BORNÉ AU
   *  CHAMP TEXTE, JAMAIS UNE CASE
   *  NI UN BOUTON : Entrée y a déjà un sens natif (cocher, cliquer), qu'un
   *  saut d'étape court-circuiterait sans prévenir. N'ENTRE JAMAIS DANS
   *  L'ÉTAPE 5 (`etape >= 4`, pas `=== 5` : la borne retient le DÉPART
   *  depuis l'étape 4, sinon Entrée dans un champ Nom/E-mail de signataire
   *  atterrirait sur l'Envoi sans un clic) :
   *  à l'Envoi, seul le clic sur « Envoyer » engage - aucun raccourci ne
   *  saute la Prévisualisation ni ne déclenche l'envoi lui-même. */
  const avancerAuClavier = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    if (!(e.target instanceof HTMLInputElement) || e.target.type === "checkbox") return;
    if (retenu !== null || !candidats.data || etape >= 4) return;
    e.preventDefault();
    setEtape(etape + 1);
  };

  return (
    <Dialog open onOpenChange={onOpenChange}>
      {/* `aria-describedby={undefined}` : AUCUNE DESCRIPTION, MÊME POUR LE
          LECTEUR D'ÉCRAN. La phrase « Cinq
          étapes : enveloppe, documents, prévisualisation, signataires,
          envoi » redirait le chemin de fer juste dessous, qui est lui-même
          une liste nommée « Étapes ». Pas de phrase de présentation à
          l'écran non plus. */}
      <DialogContent
        className="flex h-[90vh] max-w-5xl flex-col gap-4 sm:max-w-5xl"
        onKeyDown={avancerAuClavier}
        aria-describedby={undefined}
      >
        <DialogHeader>
          <DialogTitle>Envoyer en signature</DialogTitle>
        </DialogHeader>

        {/* Le chemin de fer de la capture : cinq étapes numérotées. */}
        <ol className="grid grid-cols-5 gap-2" aria-label="Étapes">
          {ETAPES.map((e, i) => {
            const rang = i + 1;
            const courante = rang === etape;
            const passee = rang < etape;
            return (
              <li
                key={e.titre}
                aria-current={courante ? "step" : undefined}
                className="flex flex-col items-center gap-1 text-center"
              >
                <span className={
                  "flex h-8 w-8 items-center justify-center rounded-full border text-sm font-semibold "
                  + (courante ? "border-primary bg-primary text-primary-foreground"
                    : passee ? "border-primary text-primary" : "border-border text-muted-foreground")
                }>
                  {passee ? <Check className="h-4 w-4" /> : rang}
                </span>
                <span className={"text-xs font-medium " + (courante ? "text-primary" : "")}>
                  {e.titre}
                </span>
              </li>
            );
          })}
        </ol>

        <div className="min-h-0 flex-1 overflow-y-auto pr-1">
          {!candidats.data ? (
            <p className="text-sm text-muted-foreground">
              {candidats.isError ? "Impossible de lire les documents de cette enveloppe." : "Chargement…"}
            </p>
          ) : etape === 1 ? (
            <EtapeEnveloppe nom={nom} setNom={setNom} expireLe={expireLe} setExpireLe={setExpireLe} />
          ) : etape === 2 ? (
            <EtapeDocuments
              candidats={candidats.data}
              selection={selection}
              geste={geste}
              cocher={cocherDocument}
              generer={generer}
              seFabriqueSeul={seFabriqueSeul}
              aFabriquer={aFabriquer}
              cocherFabrication={cocherFabrication}
            />
          ) : etape === 3 ? (
            <EtapePrevisualisation
              selection={selection}
              libelleDe={libelleDe}
              deplacer={deplacer}
            />
          ) : etape === 4 ? (
            <EtapeSignataires
              conseiller={candidats.data.conseiller}
              signataires={signataires}
              setSignataires={setSignataires}
              cocherSignataire={cocherSignataire}
              selection={selection}
              libelleDe={libelleDe}
              grille={grille}
              cocherCellule={cocherCellule}
              signePossible={signePossible}
            />
          ) : apresEnvoi ? (
            <div className="w-full space-y-2 py-1">
              {signal && <SignalSignatureElectronique message={signal.message} />}
            </div>
          ) : (
            <EtapeEnvoi
              nom={nom}
              expireLe={expireLe}
              selection={selection}
              libelleDe={libelleDe}
              conseiller={candidats.data.conseiller}
              clients={clientsQuiSignent}
              erreur={erreurEnvoi}
            />
          )}
        </div>

        <DialogFooter className="gap-2">
          {/* Le refus prend la place de `retenu` quand les deux pourraient
              parler : `retenu` dit ce qui manque pour AVANCER, le refus dit
              ce que le dernier geste n'a pas pu faire. Le second est la
              réponse à un clic, il passe devant. */}
          {compteRendu ? (
            <CompteRendu valeur={compteRendu} className="mr-auto self-center" />
          ) : (
            retenu && etape < 5 && (
              /* Sur l'étape du nom, le message mène au champ en cause. */
              etape === 1 ? (
                <button
                  type="button"
                  className="mr-auto self-center text-left text-xs text-muted-foreground underline decoration-dotted underline-offset-2"
                  onClick={() => {
                    const champ = document.getElementById(!nom.trim() ? "enveloppe-nom" : "enveloppe-validite");
                    amener(champ, { focus: true });
                  }}
                >
                  {retenu}
                </button>
              ) : (
                <span className="mr-auto self-center text-xs text-muted-foreground">{retenu}</span>
              )
            )
          )}
          {/* L'envoi au prestataire dure quelques secondes : l'orbe
              « connecting » le dit sur la ligne d'état, à gauche, et le
              bouton « Envoyer » garde son icône (un seul indicateur à
              l'écran). */}
          {envoyer.isPending && (
            <OrbeAttente
              etat="connecting"
              taille={20}
              className="mr-auto self-center"
              libelle={clientsCoches.length > 1 ? `Envoi aux ${clientsCoches.length} signataires…` : "Envoi au signataire…"}
            />
          )}
          <Button
            variant="outline"
            disabled={etape === 1 || envoyer.isPending || apresEnvoi}
            onClick={() => { setErreurEnvoi(null); setEtape(etape - 1); }}
          >
            Précédent
          </Button>
          {etape < 5 ? (
            <Button
              disabled={retenu !== null || !candidats.data || fabrication !== null}
              onClick={() => void avancer()}
            >
              {fabrication
                ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                : null}
              {fabrication
                ? `Mise en forme : ${fabrication.libelle} (${fabrication.rang}/${fabrication.total})`
                : "Suivant"}
            </Button>
          ) : apresEnvoi ? (
            <Button onClick={() => onOpenChange(false)}>Fermer</Button>
          ) : (
            <Button
              className="gap-1.5"
              disabled={envoyer.isPending}
              onClick={() => {
                if (!verrouEnvoi.prendre()) return;
                setErreurEnvoi(null);
                envoyer.mutate(undefined, verrouEnvoi.liberant({}));
              }}
            >
              <Send className="h-4 w-4" />
              Envoyer
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function EtapeEnveloppe({ nom, setNom, expireLe, setExpireLe }: {
  nom: string; setNom: (v: string) => void;
  expireLe: string; setExpireLe: (v: string) => void;
}) {
  return (
    <div className="mx-auto max-w-xl space-y-4 py-2">
      <div className="space-y-1.5">
        <Label htmlFor="enveloppe-nom">Nom</Label>
        <Input
          id="enveloppe-nom"
          value={nom}
          onChange={(e) => setNom(e.target.value)}
          maxLength={120}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="enveloppe-validite">Date de validité de l'enveloppe</Label>
        <ChampDateIso
          id="enveloppe-validite"
          min={demain()}
          value={expireLe}
          onChange={(v) => setExpireLe(v)}
        />
      </div>
    </div>
  );
}

function LigneCandidat({
  candidat, coche, geste, cocher, generer, seFabriqueSeul, cocheFabrication, cocherFabrication,
}: {
  candidat: Candidat;
  coche: boolean;
  geste: string | null;
  cocher: (documentId: string, coche: boolean) => void;
  generer: (c: Candidat) => void;
  /** Vrai quand le document n'attend plus qu'une fabrication. */
  seFabriqueSeul: (c: Candidat) => boolean;
  cocheFabrication: boolean;
  cocherFabrication: (c: Candidat, coche: boolean) => void;
}) {
  const enCours = geste === candidat.type;
  const pret = candidat.etat === "pret" && candidat.document_id;
  /* CE QUI SE FABRIQUE TOUT SEUL : le conseiller ne refait pas ce qu'il
     vient de générer. Le contenu est
     validé, il ne manque que le PDF : la ligne se coche comme un document
     prêt, dit « Validé », et n'offre plus de bouton. La fabrication a lieu au
     « Suivant », sans rien demander.

     `a_finaliser` est du même bois : le document existe en brouillon, le
     finaliser ne demande aucune décision. Le bouton « Régénérer », qui vivait
     à côté, part avec : il ne servait qu'aux documents composés, et
     recomposer avant de finaliser est précisément ce que la fabrication
     automatique fait déjà. */
  const auto = seFabriqueSeul(candidat);
  const cochable = Boolean(pret) || auto;
  return (
    <li className="flex items-center gap-3 rounded-md border border-border/70 px-3 py-2">
      <Checkbox
        aria-label={candidat.libelle}
        checked={auto ? cocheFabrication : Boolean(pret && coche)}
        disabled={!cochable}
        onCheckedChange={(v) => {
          if (auto) cocherFabrication(candidat, v === true);
          else if (candidat.document_id) cocher(candidat.document_id, v === true);
        }}
      />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{candidat.libelle}</p>
        <p className="text-xs text-muted-foreground">
          {candidat.etat === "pret"
            ? "Prêt"
            : auto
              ? "Généré à l'envoi"
              /* LE MOTIF SEUL, SANS PRÉFIXE D'ÉTAT, pour rester concis.
                 « À faire : bilan
                 patrimonial vide : renseignez... » disait deux fois la même
                 chose : chaque motif, du serveur comme du repli, est déjà
                 une phrase autonome qui nomme ce qui retient (« Bilan
                 patrimonial vide », « La signature a été refusée ») - le
                 préfixe ne faisait que la doubler. La ligne ne porte aucun
                 badge d'état par ailleurs : c'est bien le motif qui dit
                 tout, et il suffit. */
              : candidat.motif ?? POURQUOI_PAS_COCHABLE[candidat.etat]}
        </p>
      </div>
      {/* LE SEUL BOUTON QUI RESTE. Un document refusé par le client n'est pas
          une fabrication en attente : en refaire une version est une décision,
          elle se clique. */}
      {candidat.etat === "refuse" && (
        <Button size="sm" variant="outline" className="h-7 gap-1 text-xs" disabled={enCours}
          onClick={() => generer(candidat)}>
          {enCours ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
          Régénérer
        </Button>
      )}
    </li>
  );
}

function EtapeDocuments({
  candidats, selection, geste, cocher, generer,
  seFabriqueSeul, aFabriquer, cocherFabrication,
}: {
  candidats: Candidats;
  selection: string[];
  geste: string | null;
  cocher: (documentId: string, coche: boolean) => void;
  generer: (c: Candidat) => void;
  seFabriqueSeul: (c: Candidat) => boolean;
  /** Les clés des candidats à fabriquer au « Suivant ». */
  aFabriquer: string[];
  cocherFabrication: (c: Candidat, coche: boolean) => void;
}) {
  /* RIEN NE PARTIRA, ET L'ÉCRAN LE DIT. Cinq cases grisées sans un mot se
     lisent comme une panne. La règle se lit une fois en tête, la raison
     par ligne dessous.

     LE COMPTE INCLUT CE QUI SE FABRIQUE. Il ne regardait que
     l'état « prêt », si bien qu'il annonçait « aucun document n'est prêt »
     au-dessus de deux lignes cochées, prêtes à partir : le bandeau
     contredisait l'écran qu'il coiffait. Ce qui compte n'est pas qu'un PDF
     existe déjà, c'est que quelque chose parte. */
  const rienNePart = [...candidats.attendus, ...candidats.autres]
    .every((c) => (c.etat !== "pret" || !c.document_id) && !seFabriqueSeul(c));
  return (
    <div className="space-y-4">
      {rienNePart && (
        <p role="status" className="rounded-md border border-border/70 bg-muted/40 px-3 py-2 text-xs">
          Aucun document prêt.
        </p>
      )}
      <ul className="space-y-2" aria-label="Documents attendus">
        {candidats.attendus.map((c) => (
          <LigneCandidat
            key={c.type + (c.document_id ?? "")}
            candidat={c}
            coche={Boolean(c.document_id && selection.includes(c.document_id))}
            geste={geste}
            cocher={cocher}
            generer={generer}
            seFabriqueSeul={seFabriqueSeul}
            cocheFabrication={aFabriquer.includes(`${c.type}:${c.personne_id ?? ""}`)}
            cocherFabrication={cocherFabrication}
          />
        ))}
      </ul>
      {candidats.autres.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">Autres documents finalisés</p>
          <ul className="space-y-2" aria-label="Autres documents finalisés">
            {candidats.autres.map((c) => (
              <LigneCandidat
                key={c.document_id ?? c.type}
                candidat={c}
                coche={Boolean(c.document_id && selection.includes(c.document_id))}
                geste={geste}
                cocher={cocher}
                generer={generer}
                seFabriqueSeul={seFabriqueSeul}
                cocheFabrication={aFabriquer.includes(`${c.type}:${c.personne_id ?? ""}`)}
                cocherFabrication={cocherFabrication}
              />
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function EtapePrevisualisation({ selection, libelleDe, deplacer }: {
  selection: string[];
  libelleDe: (id: string) => string;
  deplacer: (id: string, sens: -1 | 1) => void;
}) {
  const [courant, setCourant] = useState<string>(selection[0] ?? "");
  const affiche = selection.includes(courant) ? courant : selection[0];
  return (
    <div className="grid h-full min-h-[50vh] grid-cols-1 gap-4 lg:grid-cols-[minmax(260px,1fr)_2fr]">
      <ol className="space-y-2" aria-label="Ordre d'envoi">
        {selection.map((id, i) => (
          <li
            key={id}
            className={"flex items-center gap-2 rounded-md border px-3 py-2 "
              + (id === affiche ? "border-primary bg-primary/5" : "border-border/70")}
          >
            <span className="w-5 text-xs text-muted-foreground">{i + 1}.</span>
            <button
              type="button"
              className="min-w-0 flex-1 truncate text-left text-sm"
              onClick={() => setCourant(id)}
            >
              {libelleDe(id)}
            </button>
            <Button size="sm" variant="ghost" className="h-6 w-6 p-0"
              aria-label={`Monter ${libelleDe(id)}`} disabled={i === 0}
              onClick={() => deplacer(id, -1)}>
              <ArrowUp className="h-3.5 w-3.5" />
            </Button>
            <Button size="sm" variant="ghost" className="h-6 w-6 p-0"
              aria-label={`Descendre ${libelleDe(id)}`} disabled={i === selection.length - 1}
              onClick={() => deplacer(id, 1)}>
              <ArrowDown className="h-3.5 w-3.5" />
            </Button>
          </li>
        ))}
      </ol>
      <div className="min-h-[50vh] overflow-hidden rounded-md border bg-white">
        {affiche && <ApercuPdfDocument documentId={affiche} />}
      </div>
    </div>
  );
}

function EtapeSignataires({
  conseiller, signataires, setSignataires, cocherSignataire, selection, libelleDe,
  grille, cocherCellule, signePossible,
}: {
  conseiller: Candidats["conseiller"];
  signataires: SignataireEcran[];
  setSignataires: (f: (l: SignataireEcran[]) => SignataireEcran[]) => void;
  cocherSignataire: (personneId: string, coche: boolean) => void;
  selection: string[];
  libelleDe: (id: string) => string;
  grille: Record<string, string[]>;
  cocherCellule: (documentId: string, personneId: string, coche: boolean) => void;
  signePossible: (documentId: string, personneId: string) => boolean;
}) {
  const coches = signataires.filter((s) => s.coche);
  const editer = (personneId: string, champs: Partial<SignataireEcran>) =>
    setSignataires((l) => l.map((s) => (s.personne_id === personneId ? { ...s, ...champs } : s)));
  return (
    <div className="space-y-5">
      <section className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">Ordre de signature</p>
        <div className="flex items-center gap-3 rounded-md border border-border/70 bg-muted/30 px-3 py-2">
          <span className="w-5 text-xs text-muted-foreground">1.</span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">{conseiller.nom}</p>
            <p className="text-xs text-muted-foreground">
              Conseiller{conseiller.email ? ` (${conseiller.email})` : ", sans adresse : à la main"}
            </p>
          </div>
        </div>
        {signataires.map((s, i) => (
          <div key={s.personne_id} className="flex flex-wrap items-center gap-3 rounded-md border border-border/70 px-3 py-2">
            <span className="w-5 text-xs text-muted-foreground">{i + 2}.</span>
            <Checkbox
              aria-label={`Signataire ${s.nom}`}
              checked={s.coche}
              onCheckedChange={(v) => cocherSignataire(s.personne_id, v === true)}
            />
            <Input
              aria-label={`Nom ${deNom(s.nom)}`}
              className="h-8 w-48 text-xs"
              value={s.nom}
              onChange={(e) => editer(s.personne_id, { nom: e.target.value })}
            />
            <Input
              aria-label={`E-mail ${deNom(s.nom)}`}
              className="h-8 w-56 text-xs"
              placeholder="e-mail (sinon, signature à la main)"
              value={s.email}
              onChange={(e) => editer(s.personne_id, { email: e.target.value })}
            />
            <span className="text-xs text-muted-foreground">{LIBELLE_ROLE[s.role] ?? s.role}</span>
          </div>
        ))}
      </section>
      {coches.length > 0 && (
        <section className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">Qui signe quoi</p>
          <table className="w-full text-sm" aria-label="Qui signe quoi">
            <thead>
              <tr className="text-xs text-muted-foreground">
                <th className="py-1 text-left font-medium">Document</th>
                {coches.map((s) => (
                  <th key={s.personne_id} className="py-1 text-center font-medium">{s.nom}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {selection.map((id) => (
                <tr key={id} className="border-t border-border/60">
                  <td className="py-1.5">{libelleDe(id)}</td>
                  {coches.map((s) => (
                    <td key={s.personne_id} className="py-1.5 text-center">
                      <Checkbox
                        aria-label={`${s.nom} signe ${libelleDe(id)}`}
                        checked={(grille[id] ?? []).includes(s.personne_id)}
                        disabled={!signePossible(id, s.personne_id)}
                        onCheckedChange={(v) => cocherCellule(id, s.personne_id, v === true)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function EtapeEnvoi({
  nom, expireLe, selection, libelleDe, conseiller, clients, erreur,
}: {
  nom: string;
  expireLe: string;
  selection: string[];
  libelleDe: (id: string) => string;
  conseiller: Candidats["conseiller"];
  clients: SignataireEcran[];
  erreur: string | null;
}) {
  const compte = useCompteYousign();
  /* LA DERNIÈRE ÉTAPE, accordée avec le reste de l'application.

     Ce qui n'allait pas : une `<dl>` en grille 140 px / 1 fr, avec des listes
     numérotées imbriquées dans les `<dd>`. Le nom d'enveloppe, long par
     construction (« Souscription - Philippe MOREAU (3) - Philippe MOREAU -
     02/09/2026 »), passait sur deux lignes et
     décalait toute la colonne de droite ; les deux listes flottaient sans
     cadre au milieu du blanc.

     Ce qu'elle rend maintenant : le vocabulaire des étapes 2 et 4 de ce même
     wizard - une section par sujet, un intitulé en petites capitales, et des
     lignes encadrées comme celles de l'ordre de signature. Rien de neuf à
     apprendre en arrivant sur le dernier écran. */
  return (
    /* PLEINE LARGEUR, comme les étapes 2 et 4. Le `mx-auto
       max-w-2xl` laissait deux colonnes vides de 170 px de part et d'autre
       dans un dialogue qui, lui, va au bout : la récapitulation flottait au
       milieu d'un écran vide. */
    <div className="w-full space-y-5 py-1">
      {/* L'ENVELOPPE : son nom est un titre, pas la valeur d'un champ. Il
          porte le client et la date, c'est ce qu'on relit en dernier. */}
      <section className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">Enveloppe</p>
        <div className="rounded-md border border-border/70 bg-muted/30 px-3 py-2">
          <p className="text-sm font-medium">{nom}</p>
          <p className="text-xs text-muted-foreground">
            {expireLe ? `Valable jusqu'au ${dateCourte(expireLe)}` : "Sans échéance"}
          </p>
        </div>
      </section>

      <section className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">
          {selection.length} document{selection.length > 1 ? "s" : ""} à signer
        </p>
        <ol className="space-y-1.5">
          {selection.map((id, i) => (
            <li
              key={id}
              className="flex items-center gap-3 rounded-md border border-border/70 px-3 py-2"
            >
              <span className="w-5 shrink-0 text-xs text-muted-foreground">{i + 1}.</span>
              <span className="min-w-0 flex-1 text-sm">{libelleDe(id)}</span>
            </li>
          ))}
        </ol>
      </section>

      {/* LES SIGNATAIRES DANS LEUR ORDRE, présentés comme à l'étape 4 : le
          conseiller d'abord, numéroté 1, puis les clients. */}
      <section className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">Ordre de signature</p>
        <div className="space-y-1.5">
          <div className="flex items-center gap-3 rounded-md border border-border/70 bg-muted/30 px-3 py-2">
            <span className="w-5 shrink-0 text-xs text-muted-foreground">1.</span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{conseiller.nom}</p>
              <p className="text-xs text-muted-foreground">Conseiller</p>
            </div>
          </div>
          {clients.map((c, i) => (
            <div
              key={c.personne_id}
              className="flex items-center gap-3 rounded-md border border-border/70 px-3 py-2"
            >
              <span className="w-5 shrink-0 text-xs text-muted-foreground">{i + 2}.</span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium [overflow-wrap:anywhere]">{c.nom}</p>
                <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
                  {c.email || "Sans adresse : signature à constater à la main"}
                </p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* CE QUE LE CLIC NE FERA PAS, et seulement cela : la phrase qui décrivait l'envoi nominal paraphrasait
          l'ordre affiché au-dessus ; le cas « sans adresse » se lit sur la
          ligne du signataire. */}
      {/* LA PHRASE SUIT LE COMPTE DU CABINET. Elle promettait un mail à chaque
          signataire même sans compte Yousign branché, et le repli hors outil
          ne se disait qu'après le clic. Le serveur part en repli sans compte
          connecté (`service_signature_configure`, un compte à reconnecter
          compris) : l'écran le dit avant. Tant que l'état du compte n'est pas
          lu, l'écran ne dit rien. */}
      {compte.data && !(compte.data.configure && compte.data.etat === "connecte") && (
        <p className="rounded-md bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          Aucune signature électronique configurée : aucun mail ne part.{" "}
          <a
            className="underline decoration-dotted underline-offset-2"
            href={LIEN_REGLAGES_YOUSIGN}
            target="_blank"
            rel="noreferrer"
          >
            Configurer
          </a>
        </p>
      )}
      {erreur && (
        <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 typo-erreur-champ">
          {erreur}
        </p>
      )}
    </div>
  );
}
