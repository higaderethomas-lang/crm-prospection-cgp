/**
 * Modale de changement d'étape (R-1, R0, R1) : cible adjacente, date du
 * prochain rendez-vous choisie sur les créneaux de l'agenda Google du
 * conseiller quand il est connecté (sinon saisie à la main), et mail de
 * confirmation relu avant envoi. Ouverte par les boutons Avancer/Reculer de la
 * liste des prospects.
 *
 * Le compte rendu se saisit après coup, sur la ligne du rendez-vous
 * (`RendezVousSection`). La conformité vit dans la fiche.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ArrowLeft, ArrowRight, Loader2 } from "lucide-react";
import { parseISO } from "date-fns";
import { isoDepuisDate } from "@/lib/date-locale";
import { libelleCourtEtape } from "@/lib/pipe";
import { nomComplet } from "@/lib/noms";
import { ChoixDateRdv } from "@/components/crm/ChoixDateRdv";
import { PreparerMailRdv } from "@/components/crm/PreparerMailRdv";
import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";
import {
  ETAPES_ORDRE, LIBELLES_ETAPE, type EtapeOpportunite,
  type Prospect,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function MoveStepModal({ prospect, direction, onClose, onConfirm }: {
  prospect: Prospect | null;
  direction: "forward" | "backward";
  onClose: () => void;
  onConfirm: (
    prospectId: string,
    etapeCible: EtapeOpportunite,
    dateRDV: Date,
    heureRDV: string | null,
    commentaire: string | null,
    /* Anti-double : le conseiller a-t-il envoyé SON mail depuis
       cette modale ? Si oui, la confirmation automatique n'est pas
       programmée côté serveur. */
    confirmationManuelleEnvoyee: boolean,
  ) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : un `toastErreur` serait muet (aucun
     Toaster n'est monte), et le bouton rendrait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [dateRDV, setDateRDV] = useState<Date | undefined>(undefined);
  const [heureRDV, setHeureRDV] = useState("");
  const [commentaire, setCommentaire] = useState("");
  const [saving, setSaving] = useState(false);
  // Un mail annonçant ce rendez-vous est-il déjà parti chez le client ?
  // Tant qu'il l'est et que l'étape n'est pas
  // enregistrée, le CRM raconte autre chose que ce que le client a lu :
  // la modale ne se ferme plus d'un clic à côté ni d'un Échap.
  const [mailEnvoye, setMailEnvoye] = useState(false);
  // L'abandon assumé : demandé deux fois, jamais en un geste (le
  // verrouillage ne doit pas devenir un piège si la confirmation échoue).
  const [abandonDemande, setAbandonDemande] = useState(false);
  useEffect(() => {
    setDateRDV(undefined);
    setHeureRDV("");
    setCommentaire("");
  }, [prospect?.id]);

  if (!prospect || !prospect.etape) return null;


  const currentIndex = ETAPES_ORDRE.indexOf(prospect.etape);
  const targetIndex = direction === "forward" ? currentIndex + 1 : currentIndex - 1;
  if (targetIndex < 0 || targetIndex >= ETAPES_ORDRE.length) return null;

  const targetStep = ETAPES_ORDRE[targetIndex];
  // Un prospect commence à R0, aucun recul ne mène en R-1.
  if (targetStep === "r_moins_1") return null;
  const targetLabel = LIBELLES_ETAPE[targetStep].split(" · ")[1] ?? LIBELLES_ETAPE[targetStep];
  const isForward = direction === "forward";
  const confirmer = async () => {
    if (!dateRDV) return;
    setSaving(true);
    try {
      await onConfirm(
        prospect.id, targetStep, dateRDV, heureRDV || null,
        commentaire.trim() || null,
        /* `mailEnvoye` porte déjà exactement cette information : un mail
           annonçant CE rendez-vous est parti chez le client. Aucun état de plus
           à tenir. */
        mailEnvoye,
      );
    } catch (e) {
      refus(e, "Erreur lors du changement d'étape.");
    } finally {
      setSaving(false);
    }
  };

  /** Seul chemin de fermeture : remet TOUT à zéro, drapeau de mail
   *  compris. Sans cette remise à zéro, rouvrir la modale sur un autre
   *  prospect hériterait du verrou du précédent. */
  const fermer = () => {
    setDateRDV(undefined);
    setHeureRDV("");
    setCommentaire("");
    setMailEnvoye(false);
    setAbandonDemande(false);
    onClose();
  };

  return (
    /* Échap et le clic sur l'overlay contourneraient le disabled={saving} du
       bouton Annuler (même garde que ReporterRdvModal). Ils ne ferment pas
       non plus quand un mail est parti : l'étape doit être enregistrée. */
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (ouvert || saving || mailEnvoye) return; fermer(); }}>
      <DialogContent className="sm:max-w-md max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {isForward ? <ArrowRight className="h-5 w-5 text-primary" /> : <ArrowLeft className="h-5 w-5 text-muted-foreground" />}
            {isForward ? "Avancer" : "Reculer"} le prospect
          </DialogTitle>
          <DialogDescription>{nomComplet(prospect.prenom, prospect.nom)}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="p-3 rounded-lg bg-muted/50 border">
            <div className="flex items-center gap-3 justify-center text-sm">
              <span className="font-medium text-muted-foreground">{libelleCourtEtape(prospect.etape)}</span>
              {isForward ? <ArrowRight className="h-4 w-4 text-primary" /> : <ArrowLeft className="h-4 w-4 text-muted-foreground" />}
              <span className="font-semibold text-foreground">{libelleCourtEtape(targetStep)}</span>
            </div>
            <p className="text-xs text-muted-foreground text-center mt-1">{targetLabel}</p>
          </div>

          <div className="space-y-2">
            <Label className="text-sm font-medium">Date du prochain rendez-vous</Label>
            {/* La semaine du conseiller s'ouvre avec le sélecteur : il lit
                ses trous et pose son jour et son heure du même clic, sans
                quitter la modale qu'il tient devant son client. Aujourd'hui
                reste choisissable (le serveur l'accepte : seul le passé est
                refusé) : R0 le matin, R1 l'après-midi. */}
            <ChoixDateRdv
              valeur={dateRDV ? isoDepuisDate(dateRDV) : ""}
              onChangerDate={(jour) => setDateRDV(parseISO(jour))}
              heure={heureRDV}
              onChangerHeure={setHeureRDV}
              conseiller={{ id: prospect.conseiller_id, nom: prospect.conseiller_nom }}
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="heure-etape" className="text-sm font-medium">Heure (facultatif)</Label>
            <SelecteurHeureRdv idHeure="heure-etape" value={heureRDV} onChange={setHeureRDV} />
          </div>

          {/* Mail personnalisable à l'avancée : le CGP peut envoyer un
              mail RELU ET ÉDITÉ à chaque passage d'étape, avec le lien de
              dépôt de pièces dedans. Avancées seulement, template de
              l'étape CIBLE.

              L'ANTI-DOUBLE EST TRANCHÉ : envoyer ce mail-ci EMPÊCHE la
              confirmation automatique. Le
              conseiller l'a relu, il porte ses mots et peut annoncer une
              visio ou une adresse que l'automatique ne connaît pas ; en
              envoyer un second qui dit la même chose autrement ferait
              douter le client de ce qu'il vient de lire. Le rappel de la
              veille, lui, part toujours : il ne double rien. C'est
              `mailEnvoye` qui le dit au serveur, via `onConfirm`. */}
          {isForward && (
            <PreparerMailRdv
              personneId={prospect.id}
              email={prospect.email}
              prenom={prospect.prenom}
              nom={prospect.nom}
              dateRdv={dateRDV ? isoDepuisDate(dateRDV) : ""}
              heureRdv={heureRDV || null}
              etape={targetStep}
              /* Envoyer la confirmation du rendez-vous EST la décision de
                 passer à l'étape : les CGP ne recliqueront pas sur
                 « Confirmer ». Deux boutons pour une seule décision, c'est un des deux
                 qu'on oublie, et le CRM raconte alors autre chose que ce
                 que le client vient de lire.

                 Le bouton Confirmer reste : il sert aux avancées SANS mail
                 et au repli `mailto:`, qui ne passe par aucun serveur et ne
                 prouve donc pas qu'un mail soit parti.

                 Si le changement d'étape échoue, `confirmer` le dit et la
                 modale reste ouverte, verrouillée par `mailEnvoye` : le
                 mail est parti, l'étape doit suivre. */
              libelleEnvoi="Envoyer et confirmer le RDV"
              onEnvoye={async () => {
                setMailEnvoye(true);
                await confirmer();
              }}
            />
          )}

          {/* Dit POURQUOI la modale ne se ferme plus. Un verrou muet se
              vit comme un bug. */}
          {mailEnvoye && (
            <p className="rounded-md border border-[hsl(var(--marque-warning)/0.4)] bg-[hsl(var(--marque-warning)/0.12)] p-3 text-xs text-[hsl(var(--marque-warning-texte))]">
              Mail envoyé : confirmez le passage.
            </p>
          )}

          {/* LE COMPTE RENDU N'EST PAS DANS L'AVANCÉE : le conseiller
              fait ce geste DEVANT son client, on ne lui demande que de
              planifier, d'envoyer le mail et de réclamer les pièces. Le
              compte rendu se saisit après coup, par la ligne du rendez-vous
              (`RendezVousSection`), en rentrant.

              Le RECUL garde son champ : ce n'est pas un compte rendu de
              rendez-vous mais la raison d'une décision, et le rendez-vous
              quitté n'a pas eu lieu. Facultatif :
              forcer la saisie produirait des "RAS". */}
          {!isForward && (
            <div className="space-y-2">
              <Label htmlFor="commentaire-etape" className="text-sm font-medium">
                Motif du recul
              </Label>
              <Textarea
                id="commentaire-etape"
                value={commentaire}
                onChange={(e) => setCommentaire(e.target.value)}
                maxLength={2000}
                rows={3}
                placeholder="Pourquoi le prospect revient en arrière (facultatif)"
                className="text-sm"
              />
            </div>
          )}
        </div>

        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          {/* Le mail parti, « Annuler » ne disparaît pas : il se demande
              DEUX FOIS. Le supprimer ferait un piège le jour où la
              confirmation est refusée par le serveur - le CGP n'aurait
              alors plus aucune sortie. */}
          <Button
            variant="outline"
            disabled={saving}
            onClick={() => {
              if (mailEnvoye && !abandonDemande) {
                setAbandonDemande(true);
                return;
              }
              fermer();
            }}
          >
            {mailEnvoye
              ? abandonDemande
                ? "Confirmer l'abandon"
                : "Fermer sans enregistrer"
              : "Annuler"}
          </Button>
          <Button
            disabled={!dateRDV || saving}
            onClick={confirmer}
            className="gap-1.5"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : isForward ? <ArrowRight className="h-4 w-4" /> : <ArrowLeft className="h-4 w-4" />}
            Confirmer
          </Button>
        </DialogFooter>
      </DialogContent>

    </Dialog>
  );
}
