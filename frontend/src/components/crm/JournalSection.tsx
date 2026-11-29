/**
 * Journal unifié de la personne : le carnet de bord du prospect. Interactions,
 * rendez-vous, changements d'étape, signature, événements d'affaire, liens de
 * dépôt, mails partis, pièces déposées et pièces refusées dans un seul flux
 * antichronologique. Sobre par design : une liste verticale datée, pas de
 * graphique.
 *
 * Une exception au « sobre » : la ligne d'un mail parti S'OUVRE et montre
 * ce qui a été envoyé. Le motif est le contrôle d'un conseiller, et la reprise
 * d'un dossier quand il quitte le réseau : « ok, qu'est-ce que tu as envoyé ».
 * Elle est la seule ligne cliquable, les autres se lisent entières sur place.
 */
import { useState } from "react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { ArrowRightLeft, CalendarCheck, ChevronRight, Download, FileCheck, FileX, Link2, Loader2, Mail, MessageSquare, Paperclip, Repeat, ShieldAlert, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { EtatVide } from "@/components/commun/EtatVide";
import { exporterJournal } from "@/lib/api";
import { dateMoyenne } from "@/lib/formats";
import { useJournal, useMailJournal } from "@/hooks/useCrm";
import type { EntreeJournal, TypeEntreeJournal } from "@/lib/api-types";
import { TablePagination, PAGE_SIZE } from "@/components/crm/TablePagination";
import {
  RelanceApresRdvEncart,
  RelanceProposeeEncart,
} from "@/components/crm/RelanceProposeeEncart";

const ICONE_PAR_TYPE: Record<TypeEntreeJournal, React.ElementType> = {
  interaction: MessageSquare,
  rdv: CalendarCheck,
  changement_etape: ArrowRightLeft,
  derogation_conformite: ShieldAlert,
  signature: FileCheck,
  evenement_affaire: Repeat,
  piece_deposee: Paperclip,
  verdict_piece: FileX,
  email_envoye: Mail,
  lien_depot: Link2,
  // La levée de doute d'un gel.
  criblage: ShieldCheck,
};

// Le ton reste gris partout : un carnet de bord se lit d'un coup d'oeil, une
// couleur par type le rendrait illisible. Seul le refus d'une pièce sort du gris,
// comme le badge bloquant de la section Pièces.
const TON_PAR_TYPE: Partial<Record<TypeEntreeJournal, string>> = {
  verdict_piece: "text-destructive",
};

// Le backend normalise les entrées sans horaire réel (rdv, signature,
// evenement_affaire) à T00:00:00Z minuit UTC : leur jour calendaire est le
// préfixe YYYY-MM-DD de la chaîne UTC, construit en heure locale (même
// technique que Dashboard.tsx) pour ne pas dépendre du fuseau du visiteur.
// Les types listés ci-dessous portent en revanche un vrai horodatage : leur
// jour affiché est celui de l'instant vécu en heure locale, sinon une saisie
// à 00h30 à Paris s'affiche la veille.
const TYPES_HORODATES: ReadonlySet<TypeEntreeJournal> = new Set([
  "interaction", "changement_etape", "derogation_conformite",
  "piece_deposee", "verdict_piece", "email_envoye", "lien_depot", "criblage",
]);

function formaterDateJournal(entree: EntreeJournal): string {
  const date = TYPES_HORODATES.has(entree.type)
    ? new Date(entree.date)
    : new Date(`${entree.date.slice(0, 10)}T00:00:00`);
  // dateMoyenne : un seul format de date sur toute la fiche.
  return dateMoyenne(date);
}

function LigneJournal({
  entree, onOuvrirMail,
}: { entree: EntreeJournal; onOuvrirMail?: () => void }) {
  const Icone = ICONE_PAR_TYPE[entree.type];
  const ton = TON_PAR_TYPE[entree.type] ?? "text-muted-foreground";
  const contenu = (
    <>
      <Icone className={`h-4 w-4 ${ton} shrink-0 mt-0.5`} />
      <div className="flex-1 min-w-0">
        <p className="text-sm text-foreground whitespace-pre-wrap">{entree.libelle}</p>
        <p className="text-xs text-muted-foreground mt-0.5">
          {formaterDateJournal(entree)}
          {entree.auteur ? ` · ${entree.auteur}` : ""}
        </p>
      </div>
    </>
  );
  if (!onOuvrirMail) {
    return <div className="flex items-start gap-3 px-4 py-3">{contenu}</div>;
  }
  return (
    <button
      type="button"
      onClick={onOuvrirMail}
      className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-muted/50"
    >
      {contenu}
      <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
    </button>
  );
}

/**
 * Le contenu réellement envoyé, lu au clic seulement.
 *
 * Le corps est du TEXTE et le reste : il porte ce que le conseiller a
 * écrit, donc du contenu non maîtrisé. Rendu dans un noeud texte avec
 * `whitespace-pre-wrap` (les retours à la ligne du mail sont sa mise en
 * forme), JAMAIS en `dangerouslySetInnerHTML`. C'est aussi le corps exact
 * qui est parti : la version HTML du mail en est dérivée à l'envoi, rien n'est
 * stocké en HTML.
 */
function DetailMailDialog({
  personneId, entree, onClose,
}: { personneId: string; entree: EntreeJournal | null; onClose: () => void }) {
  const mailQ = useMailJournal(personneId, entree?.id ?? null);
  const mail = mailQ.data;
  return (
    <Dialog open={entree !== null} onOpenChange={(ouvert) => { if (!ouvert) onClose(); }}>
      <DialogContent className="max-w-2xl" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle className="text-base">Mail envoyé</DialogTitle>
        </DialogHeader>
        {entree && (
          <p className="text-xs text-muted-foreground">
            {formaterDateJournal(entree)}
            {entree.auteur ? ` · ${entree.auteur}` : ""}
          </p>
        )}
        {mailQ.isLoading && (
          <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}
        {mailQ.isError && (
          <p className="py-6 text-sm text-muted-foreground">
            Erreur de chargement du mail.
          </p>
        )}
        {mail && (
          <div className="space-y-3">
            <div className="space-y-1 text-sm">
              <p className="text-muted-foreground">
                À : <span className="text-foreground">{mail.destinataire}</span>
              </p>
              <p className="font-medium text-foreground">{mail.sujet}</p>
            </div>
            <div className="max-h-[50vh] overflow-y-auto rounded-md border bg-muted/30 p-3">
              <p className="whitespace-pre-wrap text-sm text-foreground">{mail.corps}</p>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function JournalSection({ personneId }: { personneId: string }) {
  const [page, setPage] = useState(1);
  const [mailOuvert, setMailOuvert] = useState<EntreeJournal | null>(null);
  const journalQ = useJournal(personneId, page, PAGE_SIZE);
  const elements = journalQ.data?.elements ?? [];
  /* Le refus de l'export s'écrit sous le bouton ; aucun succès écrit, le
     fichier qui descend est la trace (même geste que la Base client). */
  const { compteRendu: compteRenduExport, refus: refuserExport } = useCompteRendu();

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        {/* Pas de titre « Journal »
            sous l'entrée « Journal » du menu ; le geste reste à droite. */}
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="outline"
            size="sm"
            className="h-9 gap-1.5"
            disabled={elements.length === 0}
            onClick={() => {
              void exporterJournal(personneId).catch((e) =>
                refuserExport(e, "L'export n'a pas pu être téléchargé."),
              );
            }}
          >
            <Download className="h-4 w-4" />Exporter
          </Button>
        </div>
        <CompteRendu valeur={compteRenduExport} className="mt-1 text-right" />
      </CardHeader>
      <CardContent className="p-0">
        {/* Les relances proposées se lisent AVANT le
            récit, ce sont des actions à faire au milieu de ce qui s'est
            passé. Aucune surface nouvelle : le second encart se range là où
            le premier vit déjà, et les deux ne s'affichent jamais ensemble
            (l'un veut un lien de dépôt muet, l'autre un rendez-vous tenu
            sans suite). */}
        <RelanceProposeeEncart personneId={personneId} />
        <RelanceApresRdvEncart personneId={personneId} />
        {journalQ.isLoading && (
          <div className="flex items-center gap-2 py-6 px-4 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}
        {journalQ.isError && (
          <p className="py-6 px-4 text-sm text-muted-foreground">Erreur de chargement du journal.</p>
        )}
        {!journalQ.isLoading && !journalQ.isError && elements.length === 0 && (
          <EtatVide className="py-6 px-4" texte="Aucune activité. Les mails, pièces et étapes du dossier s'y inscrivent d'eux-mêmes." />
        )}
        <div className="divide-y">
          {elements.map((entree) => (
            <LigneJournal
              key={entree.id}
              entree={entree}
              onOuvrirMail={
                entree.type === "email_envoye"
                  ? () => setMailOuvert(entree)
                  : undefined
              }
            />
          ))}
        </div>
        {/* Le compteur seulement quand il pagine ;
            « 1 résultat » sous une liste d'un élément ne disait rien. */}
        {!journalQ.isError && (journalQ.data?.total ?? 0) > PAGE_SIZE && (
          <TablePagination total={journalQ.data?.total} page={page} onPageChange={setPage} />
        )}
      </CardContent>
      <DetailMailDialog
        personneId={personneId}
        entree={mailOuvert}
        onClose={() => setMailOuvert(null)}
      />
    </Card>
  );
}
