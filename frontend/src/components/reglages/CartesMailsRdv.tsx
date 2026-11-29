/**
 * Réglages des mails de rendez-vous du CGP connecté : sa signature, et ses six
 * modèles de mails (confirmations d'étape + rappel de la veille).
 *
 * Les textes ne vivent PAS ici : ils arrivent du back par
 * `GET /reglages/mails-rdv`, personnalisés ou par défaut, et repartent par
 * les PUT/DELETE. Le même appel sert la modale « Préparer le mail » : ce qui
 * s'édite ici est exactement ce qui partira au client.
 */
import { useRef, useState } from "react";
import { Loader2, MailOpen } from "lucide-react";
import {
  Accordion, AccordionContent, AccordionItem, AccordionTrigger,
} from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  CarteSignature, EtatPersonnalisation,
} from "@/components/reglages/CarteSignature";
import type { ModeleMail, VariableModele } from "@/lib/api-reglages";
import { messageErreur } from "@/lib/erreurs";
import {
  usePoserModeleMail, useReglagesMailsRdv, useReinitialiserModeleMail,
} from "@/hooks/useReglages";
import { BoutonEnregistrer } from "@/components/commun/ActionsCommunes";
import { ConfirmationGeste } from "@/components/commun/ConfirmationGeste";

/**
 * Les variables du modèle, À L'ENDROIT OÙ ELLES SERVENT.
 *
 * Elles occupaient un encadré permanent en tête de carte : quatre définitions
 * en gris de 11 px, plus « Toute autre variable est refusée à
 * l'enregistrement », lues par le conseiller à chaque visite des Réglages et
 * utiles seulement pendant qu'il écrit un message. Elles descendent dans le
 * modèle ouvert, sous forme de pastilles : le nom se lit, la description est
 * à l'infobulle, et le clic INSÈRE la variable au curseur plutôt que de
 * demander de la recopier à la main. Le refus des autres variables se dit
 * toujours - par le 422 du serveur, qui les nomme, au moment où il tombe.
 */
function PastillesVariables({
  variables, inserer,
}: { variables: VariableModele[]; inserer: (cle: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {variables.map((variable) => (
        <button
          key={variable.cle}
          type="button"
          title={variable.description}
          /* LE SENS N'EST PAS QUE DANS L'INFOBULLE. Le `title` seul
             laisserait au lecteur d'écran le nom brut « {bonjour_prenom} ».
             L'`aria-label` commence par le libellé visible, ce que demande WCAG 2.5.3
             (« Label in Name ») pour que la commande vocale trouve encore la
             pastille par son nom affiché. */
          aria-label={`${variable.cle} : ${variable.description}`}
          onClick={() => inserer(variable.cle)}
          className="rounded-full border bg-muted/60 px-2 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:bg-accent/10 hover:text-foreground"
        >
          {variable.cle}
        </button>
      ))}
    </div>
  );
}

/** Les deux champs d'un modèle, sous les intitulés de l'écran. */
const LIBELLES_MODELE = { objet: "Objet", corps: "Message" };

function EditionModele({
  modele, variables,
}: { modele: ModeleMail; variables: VariableModele[] }) {
  const poserM = usePoserModeleMail();
  const reinitialiserM = useReinitialiserModeleMail();
  const [objet, setObjet] = useState<string | undefined>(undefined);
  const [corps, setCorps] = useState<string | undefined>(undefined);
  const [erreur, setErreur] = useState<string | null>(null);
  const champCorps = useRef<HTMLTextAreaElement>(null);
  const objetCourant = objet ?? modele.objet;
  const corpsCourant = corps ?? modele.corps;
  const modifie = objetCourant !== modele.objet || corpsCourant !== modele.corps;
  // Un objet ou un message vide (espaces compris) se dit sous le champ, avant
  // l'envoi : sinon Enregistrer restait actif, et le serveur disait « au moins 1
  // caractère » d'un objet qui en avait trois.
  const objetVide = !objetCourant.trim();
  const corpsVide = !corpsCourant.trim();

  const enregistrer = async () => {
    setErreur(null);
    try {
      await poserM.mutateAsync({
        cle: modele.cle, objet: objetCourant, corps: corpsCourant,
      });
      setObjet(undefined);
      setCorps(undefined);
    } catch (e) {
      // Le 422 `variable_inconnue` porte déjà le message qui NOMME les variables
      // fautives : il s'affiche tel quel, c'est lui qui dit au CGP ce qu'il doit
      // corriger. Un champ vidé, lui, se nomme par l'intitulé de l'écran, pas par
      // `objet` ou `corps`.
      setErreur(
        messageErreur(e, "L'enregistrement du modèle a échoué.", LIBELLES_MODELE),
      );
    }
  };

  const reinitialiser = async () => {
    setErreur(null);
    try {
      await reinitialiserM.mutateAsync(modele.cle);
      setObjet(undefined);
      setCorps(undefined);
    } catch (e) {
      setErreur(messageErreur(e, "La réinitialisation a échoué."));
    }
  };

  const occupe = poserM.isPending || reinitialiserM.isPending;

  /* La variable s'écrit AU CURSEUR, ou en fin de texte quand le champ n'a
     jamais eu le focus. Le texte courant se lit dans `corpsCourant` et non
     dans le DOM : c'est lui la valeur du champ contrôlé. */
  const insererVariable = (cle: string) => {
    const champ = champCorps.current;
    const position = champ?.selectionStart ?? corpsCourant.length;
    setCorps(
      corpsCourant.slice(0, position) + cle + corpsCourant.slice(position),
    );
    requestAnimationFrame(() => {
      champ?.focus();
      champ?.setSelectionRange(position + cle.length, position + cle.length);
    });
  };

  return (
    <div className="space-y-3 pb-2">
      <div className="space-y-1.5">
        <Label htmlFor={`objet-${modele.cle}`} className="text-xs">Objet</Label>
        <Input
          id={`objet-${modele.cle}`}
          value={objetCourant}
          onChange={(e) => setObjet(e.target.value)}
          className="h-9"
          aria-invalid={objetVide || undefined}
        />
        {objetVide && <p className="typo-erreur-champ">Objet obligatoire.</p>}
        <p className="text-xs text-muted-foreground">
          Envoyé comme « Prénom NOM et Prénom NOM - {objetCourant || "objet"} ».
        </p>
      </div>
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor={`corps-${modele.cle}`} className="text-xs">Message</Label>
          <PastillesVariables variables={variables} inserer={insererVariable} />
        </div>
        <Textarea
          id={`corps-${modele.cle}`}
          ref={champCorps}
          value={corpsCourant}
          onChange={(e) => setCorps(e.target.value)}
          rows={12}
          className="text-sm"
          aria-invalid={corpsVide || undefined}
        />
        {corpsVide && <p className="typo-erreur-champ">Message obligatoire.</p>}
      </div>
      {erreur && <p className="text-sm text-destructive">{erreur}</p>}
      <div className="flex gap-2">
        <BoutonEnregistrer
          onClick={enregistrer}
          enCours={poserM.isPending}
          disabled={occupe || !modifie || objetVide || corpsVide}
        />
        <ConfirmationGeste
          titre={`Réinitialiser le modèle « ${modele.libelle} » ?`}
          description="Votre texte sera perdu."
          action="Réinitialiser"
          onConfirmer={() => void reinitialiser()}
        >
          <Button
            size="sm"
            variant="outline"
            disabled={occupe || !modele.personnalise}
          >
            {reinitialiserM.isPending
              ? <Loader2 className="h-4 w-4 animate-spin" />
              : "Réinitialiser"}
          </Button>
        </ConfirmationGeste>
      </div>
    </div>
  );
}

function CarteModeles({
  modeles, variables,
}: { modeles: ModeleMail[]; variables: VariableModele[] }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <MailOpen className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Modèles de mails</CardTitle>
        </div>
      </CardHeader>
      <CardContent>
        <Accordion type="single" collapsible className="w-full">
          {modeles.map((modele) => (
            <AccordionItem key={modele.cle} value={modele.cle}>
              <AccordionTrigger className="py-3 text-sm">
                <span className="flex flex-1 items-center justify-between gap-3 pr-3 text-left">
                  {modele.libelle}
                  <EtatPersonnalisation personnalise={modele.personnalise} />
                </span>
              </AccordionTrigger>
              <AccordionContent>
                <EditionModele modele={modele} variables={variables} />
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </CardContent>
    </Card>
  );
}

/** Les deux cartes des mails de rendez-vous, sur un seul chargement : la
 *  signature et les modèles arrivent du même appel. Avec le rail secondaire de
 *  Réglages, chacune a sa propre rubrique et se rend SEULE : `rubrique` dit
 *  laquelle. */
export function CartesMailsRdv({ rubrique }: { rubrique: "signature" | "modeles" }) {
  const { data, isLoading, isError, error, refetch } = useReglagesMailsRdv();

  if (isLoading) {
    return (
      <Card>
        <CardContent className="py-6">
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement des mails de rendez-vous…</span>
            <Skeleton className="h-4 w-full max-w-sm" />
            <Skeleton className="h-4 w-2/3 max-w-xs" />
          </div>
        </CardContent>
      </Card>
    );
  }
  if (isError || !data) {
    // Une panne n'est pas « aucun modèle » : sans ce garde, le CGP écrirait
    // par-dessus du vide.
    return (
      <Card>
        <CardContent className="flex items-center justify-between gap-3 py-6">
          <p className="text-sm text-destructive">
            {messageErreur(error, "Vos modèles de mails n'ont pas pu être chargés.")}
          </p>
          <Button variant="outline" size="sm" onClick={() => void refetch()}>
            Réessayer
          </Button>
        </CardContent>
      </Card>
    );
  }
  return rubrique === "signature" ? (
    <CarteSignature signature={data.signature} />
  ) : (
    <CarteModeles modeles={data.modeles} variables={data.variables} />
  );
}
