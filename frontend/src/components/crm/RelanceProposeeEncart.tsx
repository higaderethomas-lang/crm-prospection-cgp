/**
 * Les DEUX relances proposées au CGP, en tête du journal de la fiche :
 *
 * - « Aucune pièce déposée depuis N jours : relancer ? »
 * - « Rendez-vous tenu il y a N jours, sans suite : relancer ? »
 *
 * Même geste dans les deux cas : le mail est
 * proposé, jamais envoyé seul. Le serveur dit s'il y a lieu de relancer et
 * rend le mail tout prêt ; le CGP le lit et l'envoie d'un clic.
 *
 * UN SEUL COMPOSANT DE PRÉSENTATION, deux branchements. Les deux encarts
 * sont identiques en forme et ne diffèrent que par leur phrase et leur
 * source : les dupliquer ferait deux copies à corriger en parallèle à la
 * première retouche de charte. `RelanceProposeeEncart` et
 * `RelanceApresRdvEncart` ne portent donc que le câblage.
 *
 * Choix d'UI, communs aux deux :
 * - l'aperçu reprend le motif de « Préparer le mail » des modales de RDV
 *   (PreparerMailRdv), à une différence près : il est en LECTURE SEULE.
 *   Le corps n'est jamais renvoyé au serveur, c'est lui qui rend le mail :
 *   un champ éditable promettrait une personnalisation qui ne partirait
 *   pas ;
 * - L'ENVOI VIT DANS L'APERÇU. Le bouton restait
 *   dans l'encart, au motif que le texte ne change jamais d'une relance à
 *   l'autre : un clic à côté de « Ouvrir le mail » faisait partir un mail
 *   chez le client sans retour arrière ni lecture. Le mail se lit avant de
 *   partir, un clic de plus ;
 * - rien ne se rend tant que la proposition n'est pas là : pas d'encart
 *   vide, pas de squelette de chargement dans un journal (l'encart
 *   apparaît quand la réponse arrive).
 */
import { useState } from "react";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Loader2, MailWarning, Send } from "lucide-react";
import {
  useEnvoyerRelanceApresRdv,
  useEnvoyerRelanceProposee,
  useRelanceApresRdv,
  useRelanceProposee,
} from "@/hooks/useCrm";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";

/** Ce que les deux relances ont en commun côté écran. */
interface RelanceAffichable {
  proposee: boolean;
  jours: number | null;
  destinataire: string | null;
  sujet: string | null;
  corps: string | null;
}

function Encart({
  relance,
  phrase,
  envoi,
  identifiant,
}: {
  relance: RelanceAffichable | undefined;
  phrase: string;
  envoi: { mutate: (v: undefined, o: object) => void; isPending: boolean };
  identifiant: string;
}) {
  /* LE REFUS SE LIT ICI : il partait en toast, qui est muet, et le geste
     rendait la main sans un mot. */
  const { compteRendu, refus, effacer } = useCompteRendu();
  const [apercuOuvert, setApercuOuvert] = useState(false);
  /* Relancer écrit le dossier : sans la capacité, l'encart, qui
     ne propose que ce geste, ne se rend pas. */
  const ecritureDossier = useEcritureDossier();

  if (!relance?.proposee || !ecritureDossier) return null;

  const envoyer = () => {
    envoi.mutate(undefined, {
      onSuccess: () => {
        setApercuOuvert(false);
      },
      onError: (e: unknown) => refus(e, "L'envoi de la relance a échoué."),
    });
  };

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/30 px-4 py-3">
      <div className="flex min-w-0 items-start gap-2">
        <MailWarning className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
        <div className="min-w-0">
          <p className="text-sm font-medium">{phrase}</p>
          <p className="text-xs text-muted-foreground">
            À : {relance.destinataire}
          </p>
        </div>
      </div>
      <div className="flex shrink-0 gap-1.5">
        {/* Seul geste de l'encart : il prend le style plein du bouton
            d'envoi qu'il remplace (`outline` ne pose aucune bordure dans
            cette charte). */}
        <Button
          type="button"
          size="sm"
          className="h-7 text-xs"
          // Un geste neuf : le refus d'un envoi précédent ne se relit pas
          // à la réouverture de l'aperçu.
          onClick={() => { effacer(); setApercuOuvert(true); }}
        >
          Ouvrir le mail
        </Button>
      </div>

      <Dialog open={apercuOuvert} onOpenChange={setApercuOuvert}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <MailWarning className="h-5 w-5 text-accent" />
              Mail de relance
            </DialogTitle>
            <DialogDescription>
              À : <span className="font-medium text-foreground">{relance.destinataire}</span>
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor={`${identifiant}-sujet`} className="text-xs">Sujet</Label>
              <Input
                id={`${identifiant}-sujet`}
                value={relance.sujet ?? ""}
                readOnly
                className="h-9"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${identifiant}-corps`} className="text-xs">Message</Label>
              <Textarea
                id={`${identifiant}-corps`}
                value={relance.corps ?? ""}
                readOnly
                rows={10}
                className="text-sm"
              />
            </div>
          </div>
          {/* Le refus de l'envoi, là où il a été cliqué : dans l'aperçu,
              qui reste ouvert. */}
          <CompteRendu valeur={compteRendu} />
          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setApercuOuvert(false)}
            >
              Fermer
            </Button>
            <Button
              type="button"
              className="gap-1.5"
              disabled={envoi.isPending}
              onClick={envoyer}
            >
              {envoi.isPending
                ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                : <Send className="h-3.5 w-3.5" />}
              Envoyer la relance
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function RelanceProposeeEncart({ personneId }: { personneId: string }) {
  const relance = useRelanceProposee(personneId).data;
  const envoi = useEnvoyerRelanceProposee(personneId);
  return (
    <Encart
      relance={relance}
      phrase={`Aucune pièce déposée depuis ${relance?.jours} jours : relancer ?`}
      envoi={envoi}
      identifiant="relance-proposee"
    />
  );
}

/**
 * Relance après rendez-vous. La phrase dit ce qui déclenche, pas ce qu'il faut penser : le
 * rendez-vous a eu lieu, rien n'a suivi depuis N jours. C'est au conseiller
 * de savoir si ce silence mérite un mail.
 */
export function RelanceApresRdvEncart({ personneId }: { personneId: string }) {
  const relance = useRelanceApresRdv(personneId).data;
  const envoi = useEnvoyerRelanceApresRdv(personneId);
  return (
    <Encart
      relance={relance}
      phrase={`Rendez-vous tenu il y a ${relance?.jours} jours, sans suite : relancer ?`}
      envoi={envoi}
      identifiant="relance-apres-rdv"
    />
  );
}
