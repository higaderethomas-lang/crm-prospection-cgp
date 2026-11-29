/**
 * Le choix de la date d'un rendez-vous, avec l'agenda du conseiller sous les
 * yeux. Un seul composant pour les quatre écrans qui posent une date
 * de rendez-vous : avancement d'étape, planification, report, ajout dans la
 * fiche.
 *
 * Le conseiller voit l'agenda de la semaine pour choisir le jour et l'heure
 * devant le client. Un écran qui ne montre que le jour DÉJÀ choisi oblige à
 * tâtonner date par date pour trouver un trou.
 *
 * MOIS À GAUCHE, SEMAINE À DROITE. Les flèches suffisent pour la semaine
 * prochaine, pas pour un rendez-vous dans trois mois : le calendrier
 * mensuel reste le chemin court, et cliquer un
 * jour amène sa semaine dans la grille.
 *
 * RIEN N'EST DEMANDÉ À GOOGLE TANT QUE LE SÉLECTEUR EST FERMÉ : aucune
 * modale ouverte puis refermée sans toucher à la date ne coûte un appel.
 */
import { useState } from "react";
import { addDays, format, parseISO, startOfWeek } from "date-fns";
import { fr } from "date-fns/locale";
import { CalendarIcon, ChevronLeft, ChevronRight } from "lucide-react";
import { RemoveScroll } from "react-remove-scroll";
import { Button } from "@/components/ui/button";
import { Calendar as CalendarComponent } from "@/components/ui/calendar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { GrilleSemaineAgenda } from "@/components/crm/GrilleSemaineAgenda";
import { isoAujourdhui, isoDepuisDate } from "@/lib/date-locale";
import { cn } from "@/lib/utils";
import { useCreneauxAgenda } from "@/hooks/useAgenda";
import { useMoiEnCache } from "@/hooks/useMoi";
import { useReferentielConseillers } from "@/hooks/useCrm";
import { nomComplet } from "@/lib/noms";

/** Le lundi de la semaine d'un jour ISO. */
function lundiDe(jour: string): string {
  return isoDepuisDate(startOfWeek(parseISO(jour), { weekStartsOn: 1 }));
}

export function ChoixDateRdv({
  valeur, onChangerDate, heure, onChangerHeure,
  minJour = isoAujourdhui(), placeholder = "Choisir une date", conseiller,
}: {
  /** Le conseiller qui TIENDRA le rendez-vous, celui de la personne.
   *  Quand ce n'est pas l'utilisateur
   *  connecté - l'assistante planifie pour la conseillère -, la grille lit
   *  SES rendez-vous et le dit en tête. Absent : l'agenda de l'utilisateur.
   *  Sans `nom` (la fiche ne tient que l'identifiant), il se lit
   *  au référentiel des conseillers. */
  conseiller?: { id: string | null; nom?: string | null } | null;
  /** Date choisie, ISO `YYYY-MM-DD`. Chaîne vide : aucune. */
  valeur: string;
  onChangerDate: (jour: string) => void;
  /** "HH:MM", chaîne vide si aucune heure. Un clic dans la grille la pose ;
   *  le sélecteur d'heure de l'écran l'affine ensuite à 10 minutes. */
  heure: string;
  onChangerHeure: (heure: string) => void;
  /** Premier jour choisissable. Aujourd'hui par défaut : le serveur refuse
   *  le passé mais accepte le jour même (R0 le matin, R1
   *  l'après-midi). `null` lève le plancher, pour la fiche qui consigne
   *  aussi des rendez-vous déjà passés. */
  minJour?: string | null;
  placeholder?: string;
}) {
  // Chaîne vide : aucun jour ISO ne lui est inférieur, donc aucun n'est
  // éteint. Évite un second drapeau pour dire « pas de plancher ».
  const plancher = minJour ?? "";
  const [ouvert, setOuvert] = useState(false);
  const [lundi, setLundi] = useState(() => lundiDe(valeur || isoAujourdhui()));
  const dimanche = isoDepuisDate(addDays(parseISO(lundi), 6));

  // Le confrère pour qui l'on planifie, s'il n'est pas soi-même : tant que
  // l'identité n'est pas en cache, on lit sa grille à lui (le serveur sert
  // la sienne à l'intéressé de toute façon).
  const moi = useMoiEnCache();
  const pourUnConfrere = conseiller?.id && conseiller.id !== moi?.id ? conseiller : null;
  // Le nom manquant se lit au référentiel, déjà en cache sur la fiche (son
  // sélecteur de conseiller le charge) ; rien n'est demandé sélecteur fermé.
  const referentielQ = useReferentielConseillers(
    ouvert && !!pourUnConfrere && !pourUnConfrere.nom,
  );
  const duReferentiel = (referentielQ.data ?? []).find((c) => c.id === pourUnConfrere?.id);
  const nomDuConfrere = pourUnConfrere?.nom
    ?? (duReferentiel ? nomComplet(duReferentiel.prenom, duReferentiel.nom) : null);

  // Fermé, la plage est nulle : le hook ne demande rien.
  const creneauxQ = useCreneauxAgenda(
    ouvert ? lundi : null,
    ouvert ? dimanche : null,
    pourUnConfrere?.id,
  );

  const ouvrir = (etat: boolean) => {
    // Rouvrir ramène sur la semaine de la date en cours : le conseiller
    // reprend là où il en est, pas là où il avait navigué la fois d'avant.
    if (etat) setLundi(lundiDe(valeur || isoAujourdhui()));
    setOuvert(etat);
  };

  const choisirDansLaGrille = (jour: string, heureCliquee: string) => {
    onChangerDate(jour);
    onChangerHeure(heureCliquee);
    setOuvert(false);
  };

  return (
    <Popover open={ouvert} onOpenChange={ouvrir}>
      <PopoverTrigger asChild>
        {/* Pas d'`id` associé au `<Label>` de l'écran : un `for` sur un
            BOUTON lui vole son nom accessible, et ce bouton doit annoncer
            la date qu'il porte, pas l'intitulé du champ. */}
        <Button
          variant="outline"
          className={cn(
            "w-full justify-start text-left font-normal",
            !valeur && "text-muted-foreground",
          )}
        >
          <CalendarIcon className="mr-2 h-4 w-4" />
          {valeur
            ? format(parseISO(valeur), "PPP", { locale: fr })
            : placeholder}
        </Button>
      </PopoverTrigger>
      {/* AU-DESSUS DU CHAMP : ouvert dessous, le
          sélecteur recouvrirait « Confirmer » au pied de la modale à chaque
          ouverture. Le fermer au choix du jour aurait coupé le chemin
          mois puis semaine puis heure ; Radix le rabat dessous s'il manque
          de place au-dessus. */}
      <PopoverContent className="w-auto max-w-[95vw] p-0" align="start" side="top">
        {/* SON PROPRE VERROU DE DÉFILEMENT, pour que la molette scrolle la
            grille sans passer par la barre de défilement. Trois des quatre écrans posent ce
            sélecteur DANS une Dialog, dont le verrou (`react-remove-scroll`,
            celui que Radix emploie) n'écoute que le DERNIER verrou posé et
            annule toute molette hors de son contenu. Le popover est portalé
            hors de la modale : sans verrou à lui, ses molettes étaient
            « dehors », donc avalées. Celui-ci devient le dernier posé, il
            laisse passer la molette vers ce qui peut défiler, et la modale
            reprend la main à la fermeture. PAS `modal` sur le Popover, qui
            ferait la même chose : il rend en plus le reste de la modale
            inerte (aria-hidden, clics bloqués) tant que le sélecteur est
            ouvert, un clic de plus pour confirmer après un choix au
            calendrier mensuel. */}
        <RemoveScroll allowPinchZoom className="flex">
          {/* Le calendrier mensuel, chemin court vers une semaine lointaine.
              Effacé sous md : la grille passe avant lui sur un écran étroit. */}
          <div className="hidden border-r md:block">
            <CalendarComponent
              mode="single"
              selected={valeur ? parseISO(valeur) : undefined}
              onSelect={(jour) => {
                if (!jour) return;
                const iso = isoDepuisDate(jour);
                onChangerDate(iso);
                setLundi(lundiDe(iso));
              }}
              disabled={(jour) => isoDepuisDate(jour) < plancher}
              className={cn("p-3 pointer-events-auto")}
            />
          </div>

          <div className="p-2">
            <div className="mb-1 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7"
                  aria-label="Semaine précédente"
                  onClick={() =>
                    setLundi(isoDepuisDate(addDays(parseISO(lundi), -7)))
                  }
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <span className="text-xs font-medium tabular-nums">
                  {format(parseISO(lundi), "d MMM", { locale: fr })}
                  {" - "}
                  {format(parseISO(dimanche), "d MMM yyyy", { locale: fr })}
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7"
                  aria-label="Semaine suivante"
                  onClick={() =>
                    setLundi(isoDepuisDate(addDays(parseISO(lundi), 7)))
                  }
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 text-xs"
                onClick={() => setLundi(lundiDe(isoAujourdhui()))}
              >
                Cette semaine
              </Button>
            </div>

            {/* La grille se dessine même sans agenda lisible : elle sert
                d'abord à choisir un jour et une heure, montrer les heures
                prises est le supplément que Google apporte quand il est là.
                Les jours sortent TOUJOURS : ils portent les
                rendez-vous du pipe, Google ou pas. */}
            {/* Pour qui l'on réserve, dit en tête. */}
            {nomDuConfrere && (
              <p className="mb-1 text-xs font-medium text-foreground">
                Agenda de {nomDuConfrere}
              </p>
            )}
            <GrilleSemaineAgenda
              lundi={lundi}
              jours={creneauxQ.data?.jours}
              jourChoisi={valeur || null}
              heureChoisie={heure}
              minJour={plancher}
              onChoisir={choisirDansLaGrille}
            />

            {/* Le SEUL motif qui parle : il est actionnable et il surprend
                (le conseiller a bien branché sa boîte, mais avant l'ajout de
                l'agenda). Les autres se taisent : une boîte jamais connectée
                n'a pas à faire clignoter un avertissement à chaque
                ouverture, la date se choisit comme avant. */}
          </div>
        </RemoveScroll>
      </PopoverContent>
    </Popover>
  );
}
