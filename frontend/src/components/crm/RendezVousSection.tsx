/**
 * Historique des rendez-vous d'une personne, dans la fiche
 * prospect/client. Chaque ligne porte son commentaire, que le CGP remplit
 * après le rendez-vous.
 *
 * Pas de bouton « Ajouter », un rendez-vous ne naît que du pipe (la
 * planification d'une étape) : plus il y a de chemins, moins la base se
 * remplit. Le bloc « Notes » unique du Journal cède la
 * place à ces commentaires par rendez-vous ; l'ancienne note, si elle existe,
 * se lit en tête (« Note antérieure »), sans s'éditer.
 */
import { useCallback, useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Ban, CalendarClock, Loader2, MessageSquare } from "lucide-react";
import { dateCourte, dateLongueAvecJour, heureCourte } from "@/lib/formats";
import { ChoixDateRdv } from "@/components/crm/ChoixDateRdv";
import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";
import { AnalyseRdvBloc } from "@/components/crm/AnalyseRdvBloc";
import { reduireOccupation, type OccupationRdv, type OccupationSection } from "@/lib/analyse-rdv";
import { useEcritureDossier } from "@/hooks/useMoi";
import {
  useAnnulerRendezVous, useModifierCommentaireRdv,
  useRenommerRendezVous, useRendezVousPersonne, useReporterRendezVous,
} from "@/hooks/useCrm";
import {
  LIBELLES_ETAPE, LIBELLES_MOTIF_NON_HONORE, LIBELLES_STATUT_RDV,
  LIBELLES_TYPE_RDV,
  type ElementRendezVous, type EtapeOpportunite, type TypeRendezVousHorsPipe,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { EtatVide } from "@/components/commun/EtatVide";
import { useModePresentation } from "@/components/commun/ModePresentation";

/* Chaque type de rendez-vous du pipe correspond à une étape (table
   TYPE_RENDEZ_VOUS_PAR_ETAPE côté back) : la ligne porte le même libellé
   que la colonne du kanban ("R1 · Stratégie d'investissement"), et le
   rendez-vous créé par un passage d'étape apparaît ici sous ce nom. Les
   types hors pipe portent leur propre libellé. */
const ETAPE_PAR_TYPE: Partial<Record<
  Exclude<ElementRendezVous["type"], TypeRendezVousHorsPipe>, EtapeOpportunite
>> = {
  presentation: "r_moins_1",
  bilan_patrimonial: "r0",
  strategie: "r1",
  allocation: "r2",
  signature: "r_sign",
};

const TYPES_HORS_PIPE: TypeRendezVousHorsPipe[] = ["appel", "autre"];

function libelleLigne(type: ElementRendezVous["type"]): string {
  const etape = type === "appel" || type === "autre" ? undefined : ETAPE_PAR_TYPE[type];
  return etape ? LIBELLES_ETAPE[etape] : LIBELLES_TYPE_RDV[type];
}

const COULEUR_STATUT: Record<ElementRendezVous["statut"], string> = {
  planifie: "marque-badge-info",
  honore: "marque-badge-success",
  reporte: "marque-badge-warning",
  non_honore: "marque-badge-destructive",
  /* Annulé partage la couleur de Reporté : ni un fait accompli ni un échec du
     prospect, un rendez-vous qui n'aura pas lieu. */
  annule: "marque-badge-warning",
};

/* Enregistrement explicite, jamais de débounce : l'autosave débouncée de
   l'éditeur réglementaire a coûté deux défauts (saisie perdue, échec avalé). Patron du LeadDetailDrawer. */
/* LES REFUS DE CETTE SECTION, CHACUN SUR SON GESTE. Les cinq
   partaient en toast, muet : un compte rendu de
   rendez-vous qui n'arrivait pas au serveur, un titre refusé, une annulation
   qui échoue - tout rendait la main sans un mot. */
function Commentaire({ rdv, personneId, analyseEnCours }: {
  rdv: ElementRendezVous;
  personneId: string;
  /** L'analyse de CETTE carte tourne : elle appende le résumé au compte
   *  rendu côté serveur, un Enregistrer parti d'un éditeur ouvert avant
   *  l'analyse l'écraserait : édition gelée. */
  analyseEnCours: boolean;
}) {
  const { compteRendu, refus } = useCompteRendu();
  const presentation = useModePresentation();
  const [edition, setEdition] = useState(false);
  const [texte, setTexte] = useState(rdv.commentaire ?? "");
  const titreGel = analyseEnCours ? "Analyse du rendez-vous en cours" : undefined;

  /* L'écriture du cache (ligne à jour posée avant l'invalidation) vit dans
     useModifierCommentaireRdv ; ici, seulement l'état d'édition et les
     messages de l'écran. */
  const mutation = useModifierCommentaireRdv(personneId);
  const enregistrer = () =>
    mutation.mutate(
      { rdvId: rdv.id, commentaire: texte.trim() || null },
      {
        onSuccess: () => {
          setEdition(false);
        },
        onError: (e) => refus(e, "Erreur d'enregistrement."),
      },
    );

  const ouvrir = () => {
    setTexte(rdv.commentaire ?? "");
    setEdition(true);
  };

  /* Le compte rendu est une note interne, rien en « Présentation client ». */
  if (presentation) return null;
  if (!edition) {
    return rdv.commentaire ? (
      <button
        type="button"
        onClick={ouvrir}
        disabled={analyseEnCours}
        title={titreGel}
        className="mt-1.5 block w-full text-left text-xs text-foreground whitespace-pre-wrap rounded hover:bg-muted/40 p-1 -m-1 disabled:opacity-50"
      >
        {rdv.commentaire}
      </button>
    ) : (
      <Button
        variant="ghost" size="sm"
        className="h-6 px-1 -ml-1 mt-1 gap-1 text-xs text-muted-foreground"
        disabled={analyseEnCours} title={titreGel} onClick={ouvrir}
      >
        <MessageSquare className="h-3 w-3" />Ajouter un compte rendu
      </Button>
    );
  }

  return (
    <div className="mt-1.5 space-y-1.5">
      <CompteRendu valeur={compteRendu} />
      <Textarea
        value={texte}
        onChange={(e) => setTexte(e.target.value)}
        aria-label={`Compte rendu du ${LIBELLES_TYPE_RDV[rdv.type]}`}
        // Aligné sur la limite du PATCH côté back (4000) : le textarea ne tronque plus avant le serveur.
        maxLength={4000}
        rows={3}
        placeholder="Ce qui s'est dit, les points à retenir"
        className="text-sm"
      />
      <div className="flex justify-end gap-1.5">
        <Button variant="outline" size="sm" className="h-7 text-xs" disabled={mutation.isPending} onClick={() => setEdition(false)}>
          Annuler
        </Button>
        <Button
          size="sm" className="h-7 text-xs"
          disabled={mutation.isPending || analyseEnCours}
          title={titreGel} onClick={enregistrer}
        >
          {mutation.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : "Enregistrer"}
        </Button>
      </div>
    </div>
  );
}

/* Le nom du rendez-vous, que le conseiller peut renommer. Même patron que
   `Commentaire` ci-dessus : la ligne affiche toujours quelque chose (le
   libellé du type à défaut de nom donné), cliquer l'ouvre en édition. */
function Titre({ rdv, personneId }: { rdv: ElementRendezVous; personneId: string }) {
  const { compteRendu, refus } = useCompteRendu();
  const [edition, setEdition] = useState(false);
  const [texte, setTexte] = useState(rdv.titre ?? "");

  const mutation = useRenommerRendezVous(personneId);
  const enregistrer = () =>
    mutation.mutate(
      { rdvId: rdv.id, titre: texte.trim() || null },
      {
        onSuccess: () => {
          setEdition(false);
        },
        onError: (e) => refus(e, "Erreur d'enregistrement."),
      },
    );

  const ouvrir = () => {
    setTexte(rdv.titre ?? "");
    setEdition(true);
  };

  if (!edition) {
    return (
      <button
        type="button"
        onClick={ouvrir}
        title="Renommer ce rendez-vous"
        className="text-sm font-medium text-left hover:underline decoration-dotted underline-offset-2"
      >
        {rdv.titre || libelleLigne(rdv.type)}
      </button>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <CompteRendu valeur={compteRendu} className="w-full" />
      <Input
        value={texte}
        onChange={(e) => setTexte(e.target.value)}
        aria-label={`Nom du ${libelleLigne(rdv.type)}`}
        maxLength={120}
        className="h-7 text-sm"
        autoFocus
      />
      <Button
        variant="outline" size="sm" className="h-7 px-2 text-xs"
        disabled={mutation.isPending} onClick={() => setEdition(false)}
      >
        Annuler
      </Button>
      <Button size="sm" className="h-7 px-2 text-xs" disabled={mutation.isPending} onClick={enregistrer}>
        {mutation.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : "Enregistrer"}
      </Button>
    </div>
  );
}

/* Annuler un rendez-vous hors pipe qui n'a pas eu lieu. Aucune suppression : le
   statut `annule` existait déjà (posé aussi par la reprise d'une pause).
   Réservé aux types hors pipe et pas déjà annulés - un rendez-vous
   d'étape reste le témoin du parcours du pipe, il se referme par
   report/lapin/avancée.

   CONFIRMATION. Sans elle, le geste partait au premier clic
   et le bouton disparaissait ensuite : aucun retour en arrière, alors que
   supprimer la fiche - juste au-dessus, sur le même écran - ouvre une
   confirmation qui dit ce qui part avec elle. La perte est faible (la ligne
   reste, la donnée reste en base), c'est l'ÉCART entre les deux gestes qui
   trompe. Patron de la suppression de fiche (FicheClient), avec le « Garder »
   de « Annuler l'envoi » (EnveloppeEnCours) : deux boutons « Annuler » face
   à face seraient illisibles.

   REPRENDRE UN RENDEZ-VOUS ANNULÉ N'EST PAS OFFERT ICI : la route n'accepte
   que `annule`, et le statut à rendre (planifié ? honoré ?) est une question
   produit ouverte, pas une évidence de code. */
function BoutonAnnuler({ rdv, personneId }: { rdv: ElementRendezVous; personneId: string }) {
  const { compteRendu, refus } = useCompteRendu();
  const mutation = useAnnulerRendezVous(personneId);
  if (!TYPES_HORS_PIPE.includes(rdv.type as TypeRendezVousHorsPipe) || rdv.statut === "annule") {
    return null;
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <AlertDialog>
        <AlertDialogTrigger asChild>
          <Button
            variant="ghost" size="sm"
            className="h-6 px-1 gap-1 text-xs text-muted-foreground hover:text-destructive"
            disabled={mutation.isPending}
            // Libellé court à l'écran ; le nom
            // accessible reste complet, distinct du bouton "Annuler" voisin qui
            // referme l'édition du nom.
            title="Annuler ce rendez-vous" aria-label="Annuler ce rendez-vous"
          >
            <Ban className="h-3 w-3" />Annuler
          </Button>
        </AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            {/* La date, jamais le titre saisi : il va jusqu'à 120 caractères
                et ferait déborder la ligne du titre de la fenêtre. */}
            <AlertDialogTitle>
              Annuler le rendez-vous du {dateCourte(rdv.date_prevue)} ?
            </AlertDialogTitle>
            <AlertDialogDescription>
              Il quitte l'agenda. Action irréversible.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Garder</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={() =>
                mutation.mutate(rdv.id, {
                  /* Aucun compte rendu de succès : le rendez-vous annulé change
                     d'état sur sa ligne, dans le même rendu. Le refus, lui,
                     s'écrit sous le bouton, resté à l'écran une fois la
                     fenêtre refermée. */
                  onError: (e) => refus(e, "Erreur d'annulation."),
                })
              }
            >
              Annuler
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <CompteRendu valeur={compteRendu} />
    </span>
  );
}

/* « REPORTER » SUR LA LIGNE. Le
   CGP choisit une nouvelle date : le serveur écrit un nouveau rendez-vous de
   la même étape, nommé « bis » (puis « ter »), passe celui-ci « Reporté »
   (il reste visible), écrit la ligne du journal et déplace l'événement
   Google. L'étape du pipe ne bouge pas. Offert aux seuls
   rendez-vous d'étape planifiés : un appel ou un « autre » n'a pas d'étape,
   et le serveur refuse la planifiée qu'un recul aurait laissée derrière lui
   (409, dit dans la fenêtre). */
function BoutonReporter({ rdv, personneId, conseillerId, reportable }: {
  rdv: ElementRendezVous;
  personneId: string;
  conseillerId: string | null;
  /** La ligne est celle que le serveur déplacerait (`rdvReportable`). */
  reportable: boolean;
}) {
  const { compteRendu, refus, effacer } = useCompteRendu();
  const [ouvert, setOuvert] = useState(false);
  const [date, setDate] = useState("");
  const [heure, setHeure] = useState("");
  const mutation = useReporterRendezVous(personneId);

  useEffect(() => {
    if (ouvert) { setDate(""); setHeure(""); effacer(); }
  }, [ouvert, effacer]);

  if (!reportable) return null;
  const reporter = () =>
    mutation.mutate(
      { rdvId: rdv.id, dateRdv: date, heureRdv: heure || null },
      {
        onSuccess: () => setOuvert(false),
        onError: (e) => refus(e, "Erreur lors du report du rendez-vous."),
      },
    );

  return (
    <>
      <Button
        variant="outline" size="sm" className="h-7 gap-1.5 text-xs"
        onClick={() => setOuvert(true)}
      >
        <CalendarClock className="h-3.5 w-3.5" />Reporter
      </Button>
      {/* Échap et l'overlay ne ferment pas pendant l'envoi (même garde que
          ReporterRdvModal). */}
      <Dialog open={ouvert} onOpenChange={(o) => { if (!o && !mutation.isPending) setOuvert(false); }}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <CalendarClock className="h-5 w-5 text-accent" />Reporter le rendez-vous
            </DialogTitle>
            <DialogDescription>
              {rdv.titre || libelleLigne(rdv.type)} du {dateCourte(rdv.date_prevue)}
              {rdv.heure_prevue && ` à ${heureCourte(rdv.heure_prevue)}`}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label>Nouvelle date</Label>
            <ChoixDateRdv
              valeur={date} onChangerDate={setDate}
              heure={heure} onChangerHeure={setHeure}
              conseiller={{ id: conseillerId }}
            />
            <Label htmlFor={`report-heure-${rdv.id}`} className="pt-1 block">Heure (facultatif)</Label>
            <SelecteurHeureRdv idHeure={`report-heure-${rdv.id}`} value={heure} onChange={setHeure} />
          </div>
          <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
            <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
            <Button variant="outline" onClick={() => setOuvert(false)} disabled={mutation.isPending}>Annuler</Button>
            <Button disabled={!date || mutation.isPending} onClick={reporter} className="gap-1.5">
              {mutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarClock className="h-4 w-4" />}
              Reporter
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** La ligne que « Reporter » vise : le DERNIER rendez-vous d'étape
 *  écrit, s'il est planifié. Même ordre que `ORDRE_DERNIER_RDV` côté serveur
 *  (création, puis date, puis la planifiée devant) : une planifiée laissée
 *  derrière elle par un recul n'offre pas un geste que le serveur refuserait.
 *  Une opportunité perdue ou en pause reste refusée par le serveur (409). */
function rdvReportable(elements: ElementRendezVous[]): string | null {
  const etapes = elements.filter((r) => !TYPES_HORS_PIPE.includes(r.type as TypeRendezVousHorsPipe));
  const [dernier] = [...etapes].sort((a, b) =>
    b.created_at.localeCompare(a.created_at)
    || b.date_prevue.localeCompare(a.date_prevue)
    || Number(b.statut === "planifie") - Number(a.statut === "planifie"));
  return dernier && dernier.statut === "planifie" ? dernier.id : null;
}

export function RendezVousSection({
  personneId,
  conseillerId = null,
  actionDeLigne,
  noteAnterieure = "",
}: {
  personneId: string;
  /** Un geste de l'appelant sur une ligne (ex. « Préparer mon support R1 » sur le R1). */
  actionDeLigne?: (rdv: ElementRendezVous) => React.ReactNode;
  /** Le conseiller de la fiche : l'assistante
   *  qui reporte un rendez-vous lit SON agenda, pas le sien. */
  conseillerId?: string | null;
  /** L'ancienne note unique du Journal, lue en tête sans s'éditer. Vide : rien ne s'affiche. */
  noteAnterieure?: string;
}) {
  const rdvQ = useRendezVousPersonne(personneId);
  const elements = rdvQ.data?.elements ?? [];
  const idReportable = rdvReportable(elements);
  /* Une seule carte occupée à la fois dans la section. Le POST synchrone
     écrit le bilan patrimonial : deux analyses en parallèle se marcheraient
     dessus, les autres cartes gèlent leur dépôt. */
  const [occupation, setOccupation] = useState<OccupationSection>(null);
  const occuper = useCallback((rdvId: string, type: OccupationRdv | null) => {
    setOccupation((prev) => reduireOccupation(prev, rdvId, type));
  }, []);
  /* L'analyse écrit le dossier (bilan, compte rendu) : sans ce droit, ou en
     « Présentation client », le dépôt ne se montre pas. */
  const ecritureDossier = useEcritureDossier();
  const presentation = useModePresentation();

  return (
    <Card className="marque-card">
      {/* PAS DE BOUTON « AJOUTER » : un rendez-vous ne
          naît que du pipe, à la planification d'une étape. */}
      {/* Pas de titre « Rendez-vous »
          sous l'entrée « Rendez-vous » du menu. */}
      <CardContent className="pt-6">
        {noteAnterieure.trim() !== "" && (
          <div className="mb-3 rounded-lg border border-dashed bg-muted/30 p-3" data-testid="note-anterieure">
            <p className="text-xs font-medium text-muted-foreground">Note antérieure</p>
            <p className="mt-1 whitespace-pre-wrap text-xs text-foreground">{noteAnterieure}</p>
          </div>
        )}
        {rdvQ.isLoading && (
          <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}
        {rdvQ.isError && (
          <p className="py-6 text-sm text-muted-foreground">
            Erreur de chargement des rendez-vous.
          </p>
        )}
        {!rdvQ.isLoading && !rdvQ.isError && elements.length === 0 && (
          <EtatVide className="py-6" texte="Aucun rendez-vous. Un rendez-vous se planifie depuis le pipe, au passage d'une étape." />
        )}
        <div className="space-y-2">
          {elements.map((rdv) => (
            <div key={rdv.id} className="p-3 rounded-lg border">
              <div className="flex items-start gap-3">
                <div className="flex-1 min-w-0">
                  <Titre rdv={rdv} personneId={personneId} />
                  <p className="text-xs text-muted-foreground">
                    {dateLongueAvecJour(rdv.date_prevue)}
                    {rdv.heure_prevue && ` à ${heureCourte(rdv.heure_prevue)}`}
                  </p>
                </div>
                <div className="flex flex-col items-end gap-1 shrink-0">
                  <span className={`marque-badge ${COULEUR_STATUT[rdv.statut]}`}>
                    {LIBELLES_STATUT_RDV[rdv.statut]}
                  </span>
                  {rdv.motif_non_honore && (
                    <p className="text-xs text-muted-foreground text-right">
                      {LIBELLES_MOTIF_NON_HONORE[rdv.motif_non_honore]}
                    </p>
                  )}
                  <BoutonAnnuler rdv={rdv} personneId={personneId} />
                  <BoutonReporter rdv={rdv} personneId={personneId} conseillerId={conseillerId} reportable={rdv.id === idReportable} />
                  {actionDeLigne?.(rdv)}
                </div>
              </div>
              <Commentaire
                rdv={rdv}
                personneId={personneId}
                analyseEnCours={
                  occupation !== null &&
                  occupation.rdvId === rdv.id &&
                  occupation.type === "analyse"
                }
              />
              {/* Dépôt du compte rendu (transcription texte, PDF ou audio),
                  analysé par le back : bilan pré-rempli, résumé appendu au
                  commentaire ci-dessus, qui se recharge seul. */}
              {ecritureDossier && !presentation && (
                <AnalyseRdvBloc
                  personneId={personneId}
                  rdvId={rdv.id}
                  desactive={occupation !== null && occupation.rdvId !== rdv.id}
                  onOccupation={occuper}
                />
              )}
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
