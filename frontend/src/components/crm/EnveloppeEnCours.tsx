/**
 * L'enveloppe en cours : ce qui est parti en signature, document par
 * document, signataire par signataire, et les gestes de lot dessus.
 *
 * Sous l'en-tête de Conformité client : le conseiller lit où en est
 * l'enveloppe sans ouvrir chaque carte, et agit sur toute l'enveloppe d'un
 * geste (relancer, confirmer, refuser, annuler). Les cartes de document
 * gardent leurs gestes unitaires ; l'enveloppe se conclut derrière eux.
 */
import { useEcritureDossier } from "@/hooks/useMoi";
import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, CheckCircle2, Clock, Loader2, PenLine, Undo2, XCircle,
} from "lucide-react";

import { BoutonRelancer } from "@/components/commun/ActionsCommunes";
import { LIBELLES_STATUT_DOCUMENT } from "@/lib/api-reglementaire";
import { Button } from "@/components/ui/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { useInvaliderSignature } from "@/hooks/useCrm";
import { useVerrouGeste } from "@/hooks/useVerrouGeste";
import { clesEnveloppes } from "@/components/crm/EnveloppeSignatureWizard";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { dateMoyenne, delaiDepuis } from "@/lib/formats";
import { isoAujourdhui } from "@/lib/date-locale";
import {
  annulerEnveloppe, confirmerEnveloppe, listerEnveloppes, refuserEnveloppe,
  relancerEnveloppe, type Enveloppe,
} from "@/lib/api-enveloppes";
import { ChampDateIso } from "@/components/commun/ChampDate";

/* La date du jour au format du champ `date` : une signature ne se constate
   pas dans le futur. Le jour LOCAL (`isoAujourdhui`) : `toISOString` rend
   le jour UTC, et entre minuit et 02h le conseiller ne pourrait pas dater du
   jour. */
const dateDuJour = () => isoAujourdhui();

const LIBELLES_STATUT_ENVELOPPE: Record<Enveloppe["statut"], string> = {
  envoyee: "En signature",
  signee: "Signée",
  refusee: "Refusée",
  annulee: "Annulée",
};

/* Les MOTS COMMUNS des états de pièce : « Envoyé en signature » pour
   `envoye_signature`, comme dans le reste de l'app (même fait, même mot).
   La forme reste celle d'une liste (texte, pas badge) : c'est le
   vocabulaire qui s'unifie ici. */

/** La date à laquelle une enveloppe a fini d'être signée : la DERNIÈRE
 *  signature de ses documents. Nulle tant qu'aucun n'est signé - une
 *  enveloppe close sans signature datée (reprise de données, refus) garde son
 *  badge d'état plutôt qu'une date inventée. */
function derniereSignature(enveloppe: Enveloppe): string | null {
  const dates = enveloppe.documents
    .map((d) => d.signe_le)
    .filter((date): date is string => !!date);
  return dates.length > 0 ? dates.reduce((a, b) => (a > b ? a : b)) : null;
}

/** L'intervalle de relecture d'une enveloppe en signature chez le prestataire
 *  (rappel ou relecture de secours). */
const RELECTURE_ENVELOPPE_MS = 30_000;

/** Ce qu'une signature change hors de la carte (`useInvaliderSignature`).
 *  Le même jeu, que la conclusion vienne d'un geste de la carte ou du
 *  prestataire. */
function useRelireLeDossier(personneId: string) {
  const qc = useQueryClient();
  const invaliderSignature = useInvaliderSignature();
  return useCallback(async () => {
    // Les lignes de conformité lisent les candidats : sans eux, un refus les
    // laisserait « Envoyé en signature ».
    await qc.invalidateQueries({ queryKey: clesEnveloppes.candidatsDe(personneId) });
    await qc.invalidateQueries({ queryKey: ["allocations-api", "propositions"] });
    invaliderSignature(personneId);
  }, [qc, invaliderSignature, personneId]);
}

/** Une enveloppe qui change d'état entre deux lectures, sans geste de la
 *  carte (rappel du prestataire, relecture de secours) : le reste du dossier
 *  se relit comme après « Confirmer ». La première lecture ne
 *  déclenche rien. Plusieurs cartes d'une même fiche lisent la même liste :
 *  `derniereEmpreinte` fait que seule la première à voir le changement
 *  relit le dossier. */
const derniereEmpreinte = new Map<string, string>();

function useSuivreLaConclusion(personneId: string, elements: Enveloppe[] | undefined) {
  const relireLeDossier = useRelireLeDossier(personneId);
  const precedente = useRef<string | null>(null);
  const empreinte = elements
    ? JSON.stringify(elements.map((e) => [
        e.id, e.statut,
        e.documents.map((d) => d.statut),
        e.signataires.map((s) => s.signes),
      ]))
    : null;
  useEffect(() => {
    if (empreinte === null) return;
    if (
      precedente.current !== null && precedente.current !== empreinte
      && derniereEmpreinte.get(personneId) !== empreinte
    ) {
      void relireLeDossier();
    }
    precedente.current = empreinte;
    derniereEmpreinte.set(personneId, empreinte);
  }, [empreinte, personneId, relireLeDossier]);
}

/** Les enveloppes d'une personne : en cours en entier, closes en une ligne. */
export function EnveloppesEnCours({ personneId, closesMax = 3 }: {
  personneId: string;
  closesMax?: number;
}) {
  /* LA CARTE SE RELIT TANT QU'UNE SIGNATURE EST ATTENDUE CHEZ LE PRESTATAIRE.
     Le serveur conclut seul (rappel Yousign, relecture de secours toutes les
     10 min) ; une carte qui ne relirait l'enveloppe qu'au chargement ou au
     retour sur l'onglet laisserait les compteurs à 0/2 sous les yeux du CGP,
     qui cliquerait « Confirmer ». Hors outil (aucune référence), rien ne peut
     arriver seul : pas de relecture, « Confirmer » reste le geste.

     raccourci: une relecture périodique, pas une poussée du serveur.
     Plafond : jusqu'à `RELECTURE_ENVELOPPE_MS` de retard sur le rappel, et
     un GET par fiche ouverte et par intervalle (onglet visible seulement,
     défaut de TanStack). Une demande refusée, expirée ou annulée chez Yousign
     reste `envoyee` ici (le CGP tranche) : la relecture continue
     jusqu'à son « Refuser » ou « Annuler ». Upgrade : un flux serveur (SSE)
     par personne. */
  const enveloppes = useQuery({
    queryKey: clesEnveloppes.liste(personneId),
    queryFn: () => listerEnveloppes(personneId),
    refetchInterval: (requete) =>
      (requete.state.data?.elements ?? []).some(
        (e) => e.statut === "envoyee" && !!e.reference_signature_externe,
      )
        ? RELECTURE_ENVELOPPE_MS
        : false,
  });
  useSuivreLaConclusion(personneId, enveloppes.data?.elements);
  /* LA SIGNATURE CONCLUE SE VOIT ET S'ENTEND : l'enveloppe quitte la carte
     « en cours » et reparaît plus bas en ligne « Signée le ... », avec une
     transition et une annonce. Seul le passage d'en cours à signée entre deux
     lectures compte : la première lecture de la page n'annonce rien et ne
     fond rien. */
  const statutsLus = useRef<Map<string, Enveloppe["statut"]> | null>(null);
  const [annonce, setAnnonce] = useState("");
  const [signeesALInstant, setSigneesALInstant] = useState<ReadonlySet<string>>(new Set());
  const elements = enveloppes.data?.elements;
  useEffect(() => {
    if (!elements) return;
    const avant = statutsLus.current;
    statutsLus.current = new Map(elements.map((e) => [e.id, e.statut]));
    if (!avant) return;
    const signees = elements.filter(
      (e) => e.statut === "signee" && avant.get(e.id) === "envoyee",
    );
    if (signees.length === 0) return;
    setAnnonce(`${signees.length > 1 ? "Enveloppes signées" : "Enveloppe signée"} : ${signees.map((e) => e.nom).join(", ")}.`);
    setSigneesALInstant(new Set(signees.map((e) => e.id)));
  }, [elements]);
  const liste = elements ?? [];
  if (liste.length === 0) return null;
  const enCours = liste.filter((e) => e.statut === "envoyee");
  const closes = liste.filter((e) => e.statut !== "envoyee").slice(0, closesMax);
  return (
    <div className="space-y-2" aria-label="Enveloppes de signature">
      {enCours.map((e) => <CarteEnveloppe key={e.id} enveloppe={e} personneId={personneId} />)}
      {/* LES ENVELOPPES CLOSES, en une ligne chacune : le nom, puis l'état -
          en clair quand une phrase le dit (« Signée le ... »), en badge
          sinon. Le point médian orphelin
          devant « envoyée le » venait d'un `gap` qui séparait déjà les
          morceaux. */}
      {closes.map((e) => {
        /* UNE ENVELOPPE SIGNÉE SE DATE À SA SIGNATURE : pas de badge dans le
           titre (il doublerait le nom du dossier), et « signée le » plutôt
           qu'« envoyée le » (la date d'envoi n'intéresse plus personne une fois
           le dossier clos, et elle est déjà dans le nom). L'enveloppe ne porte
           pas sa propre date (la signature est par document) : c'est la dernière
           signature de ses documents qui la clôt. */
        const signeeLe = e.statut === "signee" ? derniereSignature(e) : null;
        return (
          /* Fondu seul, sans translation : la ligne naît là où l'enveloppe
             vient de quitter la carte. */
          <p
            key={e.id}
            className={`flex flex-wrap items-center gap-2 px-1 text-xs text-muted-foreground${
              signeesALInstant.has(e.id) ? " animate-in fade-in duration-200" : ""
            }`}
          >
            <span className="font-medium text-foreground">{e.nom}</span>
            {signeeLe ? (
              /* `dateMoyenne`, comme les badges d'état de tout le dossier
                 (`BadgeEtatDocument`) : « le 27 août 2026 » et non
                 « le 27/08/2026 », pour que la même date s'écrive pareil d'une
                 ligne à l'autre. */
              <span>Signée le {dateMoyenne(signeeLe)}</span>
            ) : (
              <>
                {/* Refusée, annulée, ou signée sans date lisible : l'état ne
                    se déduit d'aucun texte, il garde son badge. */}
                <span
                  className={`marque-badge ${
                    e.statut === "signee"
                      ? "marque-badge-success"
                      : e.statut === "refusee"
                        /* Un refus est ROUGE partout (BadgeEtatDocument,
                           BarreStatutSignature) : la pilule sans teinte le
                           faisait passer pour un état neutre. L'annulation,
                           elle, EST neutre. */
                        ? "marque-badge-destructive"
                        : "marque-badge-neutre"
                  }`}
                >
                  {LIBELLES_STATUT_ENVELOPPE[e.statut]}
                </span>
                <span>Envoyée le {dateMoyenne(e.envoyee_le)}</span>
              </>
            )}
          </p>
        );
      })}
      {/* Présente dès le rendu, sinon sa phrase n'est pas lue ; en dernier
          et hors du flux, elle ne décale aucune ligne de la pile. */}
      <p role="status" className="sr-only">{annonce}</p>
    </div>
  );
}

function CarteEnveloppe({ enveloppe, personneId }: { enveloppe: Enveloppe; personneId: string }) {
  const qc = useQueryClient();
  const [dateSignature, setDateSignature] = useState(dateDuJour());
  const motifDate = !dateSignature
    ? null
    : dateSignature > dateDuJour()
      ? "La date de signature ne peut pas être future."
      : enveloppe.date_signature_min && dateSignature < enveloppe.date_signature_min
        ? "La date de signature ne peut pas précéder la génération des documents."
        : null;

  /* TOUT CE QU'UNE SIGNATURE CHANGE, y compris ce que cet écran ne montre
     pas : sans l'invalider, les écrans voisins garderaient leur ancien état
     jusqu'au rechargement de la page. La liste vit dans
     `useInvaliderSignature`, un seul endroit pour les deux écrans qui
     concluent une signature. */
  const relireLeDossier = useRelireLeDossier(personneId);
  /* Relancer, confirmer, refuser, annuler : quatre écritures du dossier
     Sans la capacité, l'enveloppe se lit, sans geste. */
  const ecritureDossier = useEcritureDossier();
  const rafraichir = async () => {
    await qc.invalidateQueries({ queryKey: clesEnveloppes.liste(personneId) });
    await relireLeDossier();
  };
  /* HORS OUTIL : aucun prestataire n'a reçu la demande.
     Rien n'est parti chez le client ; la carte le garde visible,
     et « Relancer » ne se propose pas - son mail renverrait à une signature
     que le client ne peut trouver nulle part. */
  const horsOutil = !enveloppe.reference_signature_externe;
  /* CE QUE LE GESTE A FAIT, ÉCRIT SUR LA CARTE.
     Aucun Toaster n'est monté : un `toast` laisserait une relance partir
     sans un mot, un refus serveur sans rien à l'écran, et le bouton aurait
     l'air de ne rien faire. Le remède vit dans
     `components/commun/CompteRendu` : les quatre gestes ont leur phrase,
     comme les autres surfaces.

     Les quatre succès s'écrivent, contrairement à la règle générale : aucun
     ne laisse de trace visible sur la carte, seul l'état de l'enveloppe
     change et il se lit trois lignes plus haut. */
  const { compteRendu, fait, refus, effacer } = useCompteRendu();
  /* Un geste, un appel : le second clic
     sur « Confirmer » partirait avant le rendu qui pose `isPending`, et
     reviendrait en 409 `statut_invalide`. Le verrou est celui des autres
     doubles clics (`useVerrouGeste`), rendu à la réponse. */
  const useGeste = (
    action: () => Promise<unknown>, succes: string, echec: string,
  ) => {
    const verrou = useVerrouGeste();
    const mutation = useMutation({
      mutationFn: action,
      onSuccess: async () => {
        fait(succes);
        await rafraichir();
      },
      onError: (e) => refus(e, echec),
    });
    return {
      ...mutation,
      mutate: () => {
        if (verrou.prendre()) mutation.mutate(undefined, verrou.liberant({}));
      },
    };
  };
  const relancer = useGeste(
    () => relancerEnveloppe(enveloppe.id),
    "Relance envoyée au premier signataire en attente.",
    "Relance impossible.",
  );
  const confirmer = useGeste(
    () => confirmerEnveloppe(enveloppe.id, dateSignature),
    "Enveloppe confirmée : tout est signé.",
    "Confirmation impossible.",
  );
  const refuser = useGeste(
    () => refuserEnveloppe(enveloppe.id),
    "Enveloppe refusée : tout revient à l'édition.",
    "Refus impossible.",
  );
  const annuler = useGeste(
    () => annulerEnveloppe(enveloppe.id),
    "Envoi annulé : les documents sont de nouveau finalisés.",
    "Annulation impossible.",
  );
  const enCours = relancer.isPending || confirmer.isPending || refuser.isPending || annuler.isPending;
  // Un geste neuf efface le compte rendu du précédent : deux phrases
  // empilées feraient lire l'ancienne comme la réponse à la nouvelle.
  useEffect(() => { if (enCours) effacer(); }, [enCours, effacer]);

  return (
    /* LA RUBRIQUE EST UNE CARTE DE L'APPLICATION, comme le reste :
       - une CARTE avec son en-tête, son icône et son badge d'état, comme les
       cartes de document ;
       - l'état en BADGES (« il y a 6 jours », « En retard ») plutôt qu'une
       phrase à points médians qui empilerait cinq informations sur une ligne ;
       - chaque document porte une PASTILLE de son état plutôt qu'un mot gris
       aligné à droite ;
       - les signataires sont des jetons lisibles d'un coup d'oeil ;
       - les quatre gestes sont sur une barre à eux, séparée. */
    <div
      className="space-y-4 rounded-card border border-border bg-card/60 p-4"
      aria-label={enveloppe.nom}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1.5">
          <p className="flex items-center gap-2 text-sm font-medium">
            <PenLine className="h-4 w-4 shrink-0 text-accent" aria-hidden />
            <span className="min-w-0">{enveloppe.nom}</span>
          </p>
          {/* LE DÉLAI D'ABORD, LA DATE ENSUITE : depuis quand elle est partie,
              pour savoir s'il faut relancer. « Envoyée le 27/08/2026 » oblige
              à compter de tête ; « il y a 6 jours » répond à la question qu'on
              se pose. La date reste : c'est elle qu'on oppose en cas de contrôle. */}
          {/* LE SEUL BADGE : DEPUIS QUAND. « 0 sur 2 signés » redirait ce que
              les pastilles par signataire montrent trois lignes plus bas, nom par
              nom - et celles-là disent EN PLUS qui manque. Le retard, lui, reste :
              il n'est écrit nulle part ailleurs. */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="marque-badge marque-badge-gold">
              Partie {delaiDepuis(enveloppe.envoyee_le)}
            </span>
            {horsOutil && (
              <span className="marque-badge marque-badge-neutre">Signature hors outil</span>
            )}
            {enveloppe.en_retard && (
              <span className="marque-badge marque-badge-destructive flex items-center gap-1">
                <AlertTriangle className="h-3 w-3" aria-hidden />
                En retard
              </span>
            )}
          </div>
          {/* PAS DE LIGNE « ENVOYÉE LE ... JUSQU'AU ... » : elle alourdirait.
              Le badge « Partie il y a n jours »
              répond à la question qu'on se pose devant une enveloppe en
              cours ; la date exacte, elle, reste servie par l'API et se lit
              au détail de l'enveloppe, là où un contrôle irait la chercher. */}
        </div>
      </div>

      <ul className="space-y-1.5" aria-label="Documents de l'enveloppe">
        {enveloppe.documents.map((d) => (
          <li
            key={d.document_id}
            /* `flex-wrap` : à 390 px, le statut garderait sa largeur et
               réduirait le nom à 82 px (« Docum… ») ; on ne saurait plus quel
               document attend sa signature. Le statut passe sous le nom plutôt que
               de le couper. */
            className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg border border-border/60 bg-background/60 px-3 py-2 text-sm"
          >
            <span className="flex min-w-0 items-center gap-2">
              {d.statut === "signe" ? (
                <CheckCircle2
                  className="h-4 w-4 shrink-0 text-[hsl(var(--marque-success-texte))]"
                  aria-hidden
                />
              ) : d.statut === "refuse" ? (
                <XCircle className="h-4 w-4 shrink-0 text-destructive" aria-hidden />
              ) : (
                <Clock className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              )}
              {/* Passe à la ligne au lieu d'être coupé : même seul sur sa
                  ligne, « Document d'entrée en relation (DER) » ne tient pas
                  dans la carte à 390 px (208/242). */}
              <span className="min-w-0 break-words">{d.libelle}</span>
            </span>
            <span className="shrink-0 text-xs text-muted-foreground">
              {LIBELLES_STATUT_DOCUMENT[d.statut]}
              {d.signe_le ? ` le ${dateMoyenne(d.signe_le)}` : ""}
            </span>
          </li>
        ))}
      </ul>

      {/* QUI A SIGNÉ QUOI : quel document est signé, et par qui. Un
          jeton par signataire, sa progression dedans : une ligne de texte à
          points médians ne se lirait qu'en la relisant. */}
      {/* Annoncé poliment : la relecture de 30 s fait passer un
          compteur de 0/2 à 2/2 sans geste du CGP. */}
      <ul className="flex flex-wrap gap-2" aria-label="Signataires de l'enveloppe" aria-live="polite">
        {enveloppe.signataires.map((s) => {
          const complet = s.documents > 0 && s.signes === s.documents;
          return (
            <li
              key={`${s.personne_id ?? "conseiller"}-${s.email ?? s.nom}`}
              /* Le jeton entier s'annonce (nom et 2/2), pas le seul chiffre changé. */
              aria-atomic="true"
              className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${
                complet
                  /* `/0.12`, l'opacité de `.marque-badge-success` : à `/10`
                     ce jeton était un sixième vert, distinct des cinq autres
                     par deux points d'alpha et rien d'autre. */
                  ? "border-transparent bg-[hsl(var(--marque-success)/0.12)] text-[hsl(var(--marque-success-texte))]"
                  : "border-border text-muted-foreground"
              }`}
            >
              {complet
                ? <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden />
                : <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden />}
              <span className="font-medium text-foreground">{s.nom}</span>
              <span>{s.signes}/{s.documents}</span>
            </li>
          );
        })}
      </ul>

      {ecritureDossier && <div className="flex flex-wrap items-center gap-2 border-t border-border/60 pt-3">
        {/* RELANCER PAR MAIL, ET L'ICÔNE LE DIT : une icône de mail et le
            mot « Relancer ». Pas une cloche, celle des notifications internes. */}
        {!horsOutil && (
          <BoutonRelancer
            precision={enveloppe.nom}
            enCours={relancer.isPending}
            disabled={enCours}
            onClick={() => relancer.mutate()}
          />
        )}
        {/* LA DATE EST DANS LA MODALE, pas entre les boutons « Relancer » et
            « Confirmer » où elle se lirait comme une répétition de la date
            d'envoi. C'est la date à laquelle les documents ont été signés, celle
            que le conseiller atteste : elle vit dans la modale qui la nomme et
            l'engage, à côté de la phrase qui parle déjà de « la date indiquée ». */}
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button size="sm" className="h-8 gap-1.5 text-xs" disabled={enCours}>
              {confirmer.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
              {/* « Confirmer », un mot : le
                  contexte porte l'objet, « tout » n'ajoutait rien. */}
              Confirmer
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Confirmer la signature ?</AlertDialogTitle>
              {/* L'ATTESTATION ENGAGE LE CONSEILLER, PAS UN CONTRÔLE
                  AUTOMATIQUE : ce bouton a un filet, comme Refuser et Annuler
                  juste à côté, car c'est le seul des quatre gestes qui fait
                  naître un document signé. Le texte varie selon qu'un
                  prestataire est branché : sans lui, c'est la parole du
                  conseiller qui fait foi. */}
              <AlertDialogDescription>
                {enveloppe.reference_signature_externe
                  ? "Vous confirmez l'enregistrement par le prestataire."
                  : "Vous attestez avoir vu les documents signés : votre parole fait foi."}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <label className="flex items-center gap-2 text-sm">
              Signé le
              <ChampDateIso
                aria-label="Date de signature de l'enveloppe"
                className="h-8 w-auto text-xs"
                max={dateDuJour()}
                /* Ni avant la génération des documents : le serveur
                   refuse, l'écran ne le propose pas. */
                min={enveloppe.date_signature_min ?? undefined}
                value={dateSignature}
                onChange={(v) => setDateSignature(v)}
              />
            </label>
            {/* Le bouton grisé dit pourquoi : sans un mot, la
                conseillère chercherait ce qui manque. */}
            {motifDate && <p role="alert" className="typo-erreur-champ">{motifDate}</p>}
            <AlertDialogFooter>
              <AlertDialogCancel>Annuler</AlertDialogCancel>
              {/* `max` et `min` bornent le calendrier, pas la saisie au
                  clavier : hors bornes, le geste ne part pas */}
              <AlertDialogAction
                disabled={!dateSignature || !!motifDate}
                onClick={() => confirmer.mutate()}
              >
                Confirmer
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs text-destructive" disabled={enCours}>
              <XCircle className="h-3.5 w-3.5" />
              Refuser
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Refuser l'enveloppe ?</AlertDialogTitle>
              <AlertDialogDescription>
                Refus définitif : nouvelle version à produire.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Garder</AlertDialogCancel>
              {/* Le verbe nu : le titre nomme l'enveloppe. */}
              <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={() => refuser.mutate()}>Refuser</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button size="sm" variant="ghost" className="h-8 gap-1.5 text-xs" disabled={enCours}>
              <Undo2 className="h-3.5 w-3.5" />
              {/* Le verbe nu, comme ses trois voisins. */}
              Annuler
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Annuler l'envoi ?</AlertDialogTitle>
              <AlertDialogDescription>
                Demande retirée chez le prestataire.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Garder</AlertDialogCancel>
              <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={() => annuler.mutate()}>Annuler</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>}

      {/* CE QUE LE DERNIER GESTE A FAIT. Une relance qui part sans un mot
          laisse croire que le bouton est cassé ; un refus serveur invisible
          laisse croire qu'il a marché. */}
      <CompteRendu valeur={compteRendu} />
    </div>
  );
}
