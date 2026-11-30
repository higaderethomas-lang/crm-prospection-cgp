/**
 * Bandeau des propositions issues des PIÈCES DÉPOSÉES, monté en tête de
 * chaque section du bilan concernée. La lecture d'une pièce (OCR +
 * extraction) n'écrit rien : la gate est ici, un clic du CGP par valeur.
 *
 * Frère de BandeauPropositions (propositions des rendez-vous), pas son
 * remplaçant : les deux cartes coexistent dans une même section, titres
 * distincts, et se partagent le routage par section (lib/champs-bilan). On
 * ne les fusionne pas : sources, actions et vocabulaire diffèrent.
 *
 * Choix d'UI :
 * - la source est le NOM DU FICHIER (« lu sur cni.pdf »), là où le bandeau
 *   des rendez-vous affiche une citation de la transcription : c'est ce que le CGP rouvrira s'il
 *   doute de la valeur ;
 * - seules les propositions `proposee` s'affichent ; les tranchées sont
 *   l'histoire de la pièce, aucune ne revient à l'écran ;
 * - seul ce qui S'ÉCRIT sur la fiche se montre, avec deux gestes : Valider
 *   (écrit la valeur lue en REMPLAÇANT celle de la fiche) et Refuser (la
 *   proposition est écartée et ne revient pas). Les informations sans champ
 *   (date du document, expiration de la pièce) ne se servent pas ;
 * - ce que la validation remplace se lit sur la ligne (« au lieu de »),
 *   même tournure que le bandeau des rendez-vous : le CGP sait ce qu'il écrase ;
 * - gel des actions pendant l'action ET le rechargement : entre le POST et
 *   le retour du GET la ligne est encore affichée, un second clic finirait
 *   en 409 `deja_traitee` (même garde que pour les rendez-vous) ;
 * - la valeur s'affiche telle que le back l'écrira (dates en AAAA-MM-JJ,
 *   état civil déjà découpé et remis en casse d'écriture) : ce que le CGP
 *   arbitre est ce qui partira sur la fiche. Une bande de lecture
 *   automatique translittère les accents : le back ne les invente pas, le
 *   conseiller sait les remettre.
 */
import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FileSearch, Loader2 } from "lucide-react";
import {
  libelleChampBilan, sectionProposition, type SectionBilan,
} from "@/lib/champs-bilan";
import {
  useActionPropositionPiece, usePropositionsPieces,
} from "@/hooks/useCrm";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";
import { CHAMPS_LUS_EN_GRISE } from "@/lib/valeurs-de-l-avis";

export function BandeauPropositionsPieces({ personneId, section }: {
  personneId: string;
  section: SectionBilan;
}) {
  /* LE REFUS SE LIT ICI, pas en toast : aucun Toaster n'est monté, le geste
     rendrait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const propositionsQ = usePropositionsPieces(personneId);
  const action = useActionPropositionPiece(personneId);
  /* Arbitrer écrit le dossier : sans la capacité, le bandeau se
     lit et ses gestes s'éteignent, comme dans la section du bilan où il vit
     (le même `fieldset`). */
  const ecritureDossier = useEcritureDossier();
  const [enCours, setEnCours] = useState<string | null>(null);

  /* Ce que l'avis d'imposition propose pour un champ du bilan se lit en
     grisé DANS le champ (`ValeurDeLAvis`), pas ici. */
  const elements = (propositionsQ.data?.elements ?? []).filter(
    (p) => p.statut === "proposee" && p.champ_cible
      && sectionProposition(p.champ) === section
      && !CHAMPS_LUS_EN_GRISE.has(p.champ),
  );
  if (elements.length === 0) return null;

  const actionsGelees = enCours !== null || propositionsQ.isFetching;

  const agir = (propositionId: string, geste: "accepter" | "refuser") => {
    setEnCours(propositionId);
    action.mutate(
      { propositionId, action: geste },
      {
        onError: (e) => refus(e, "Action impossible sur la proposition."),
        onSettled: () => setEnCours(null),
      },
    );
  };

  return (
    <fieldset disabled={!ecritureDossier} className="min-w-0">
    <Card className="marque-card border-accent/30">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <FileSearch className="h-4 w-4 text-accent" />D'après les pièces déposées
          <Badge variant="secondary" className="text-xs">{elements.length}</Badge>
        </CardTitle>
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      <CardContent className="space-y-2">
        {elements.map((p) => (
          <div key={p.id} className="rounded-lg bg-muted/30 p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <span className="text-sm font-medium">{libelleChampBilan(p.champ)}</span>
                <p className="mt-0.5 text-sm">
                  {p.valeur}
                  {p.valeur_actuelle && (
                    <span className="text-xs text-muted-foreground">
                      {" "}(au lieu de « {p.valeur_actuelle} »)
                    </span>
                  )}
                </p>
                <p className="mt-0.5 text-xs italic text-muted-foreground">
                  lu sur {p.nom_fichier}
                </p>
              </div>
              <div className="flex shrink-0 gap-1.5">
                <Button
                  size="sm"
                  className="relative h-7 text-xs"
                  disabled={actionsGelees}
                  aria-busy={enCours === p.id || undefined}
                  onClick={() => agir(p.id, "accepter")}
                >
                  {/* Le bouton garde son nom pendant l'envoi : la roue seule
                      le laisserait muet au lecteur d'écran.
                      Et sa LARGEUR : il rétrécirait quand la roue
                      remplacerait le mot. Le mot reste rendu,
                      invisible et masqué aux lecteurs d'écran, la roue centrée
                      par-dessus ; le `sr-only` porte seul le nom, une fois. */}
                  <span
                    className={enCours === p.id ? "invisible" : undefined}
                    aria-hidden={enCours === p.id || undefined}
                  >
                    Valider
                  </span>
                  {enCours === p.id && (
                    <>
                      <span className="absolute inset-0 flex items-center justify-center" aria-hidden>
                        <Loader2 className="h-3 w-3 animate-spin" />
                      </span>
                      <span className="sr-only">Valider</span>
                    </>
                  )}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={actionsGelees}
                  onClick={() => agir(p.id, "refuser")}
                >
                  Refuser
                </Button>
              </div>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
    </fieldset>
  );
}
