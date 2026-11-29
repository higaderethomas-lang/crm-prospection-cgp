/**
 * La semaine du conseiller en grille, lundi à dimanche.
 *
 * Le but : voir l'agenda de toute la semaine pour choisir le jour et l'heure
 * qui conviennent au moment du rendez-vous client. Sans elle, l'écran ne montrait
 * que le jour DÉJÀ choisi, ce qui obligeait à tâtonner date par date pour
 * trouver un trou - devant le client.
 *
 * UN CLIC POSE LE JOUR ET L'HEURE. C'est tout l'objet de la grille : la
 * disponibilité se lit et se choisit du même geste, là où deux champs
 * séparés faisaient lire à un endroit et saisir à un autre.
 *
 * COMPOSANT MUET : il ne connaît ni la requête ni la semaine suivante. Il
 * reçoit les jours à afficher et rend le créneau cliqué. La navigation et la
 * lecture vivent chez `ChoixDateRdv`.
 *
 * L'AMPLITUDE S'ÉTIRE AUX ÉVÉNEMENTS. Elle part de 7h-21h (celle du
 * sélecteur d'heure) et s'ouvre dès qu'un rendez-vous tombe dehors : un
 * événement rogné à la borne s'afficherait à une heure qui n'est pas la
 * sienne, ce qui est pire que de ne pas l'afficher.
 */
import { useMemo } from "react";
import { addDays, format, parseISO } from "date-fns";
import { fr } from "date-fns/locale";
import { cn } from "@/lib/utils";
import type { CreneauAgenda, JourAgenda } from "@/lib/api-agenda";

/** Amplitude par défaut, celle du sélecteur d'heure. */
const HEURE_MIN_DEFAUT = 7;
const HEURE_MAX_DEFAUT = 21;

/** Une ligne = une demi-heure. Le sélecteur d'heure affine à 10 minutes
 *  ensuite : une grille au pas de 10 ferait 84 lignes illisibles. */
const PAS_MINUTES = 30;
const HAUTEUR_LIGNE = 18;

/** Durée dessinée pour le créneau choisi, celle que l'invitation Google
 *  pose par défaut (`DUREE_DEFAUT_MINUTES` côté serveur). */
const DUREE_CHOISIE_MINUTES = 60;

/** "HH:MM" en minutes depuis minuit. "24:00" vaut la fin du jour. */
function enMinutes(heure: string): number {
  const [h, m] = heure.split(":");
  return Number(h) * 60 + Number(m);
}

function enHeure(minutes: number): string {
  const h = Math.floor(minutes / 60);
  return `${String(h).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

/** Les créneaux d'une journée entière, qui n'ont pas d'heure à occuper. */
function estJourneeEntiere(creneau: CreneauAgenda): boolean {
  return creneau.debut === null || creneau.fin === null;
}

export function GrilleSemaineAgenda({
  lundi, jours, jourChoisi, heureChoisie, minJour, onChoisir,
}: {
  /** Lundi de la semaine affichée, ISO `YYYY-MM-DD`. */
  lundi: string;
  /** Ce que Google rend pour cette semaine. `undefined` pendant la
   *  lecture : la grille se dessine vide plutôt que de disparaître, sinon
   *  elle sauterait sous le curseur à l'arrivée de la réponse. */
  jours: JourAgenda[] | undefined;
  jourChoisi: string | null;
  /** "HH:MM", chaîne vide si aucune heure n'est posée. */
  heureChoisie: string;
  /** Premier jour choisissable, ISO. Les précédents sont éteints. */
  minJour: string;
  onChoisir: (jour: string, heure: string) => void;
}) {
  const colonnes = useMemo(
    () =>
      Array.from({ length: 7 }, (_, rang) => {
        const jour = format(addDays(parseISO(lundi), rang), "yyyy-MM-dd");
        return {
          jour,
          date: parseISO(jour),
          creneaux: jours?.find((j) => j.jour === jour)?.creneaux ?? [],
        };
      }),
    [lundi, jours],
  );

  // L'amplitude s'ouvre aux événements hors 7h-21h. Un rendez-vous de 6h
  // rogné à 7h se lirait à une heure qui n'est pas la sienne.
  const [debutGrille, finGrille] = useMemo(() => {
    let min = HEURE_MIN_DEFAUT * 60;
    let max = HEURE_MAX_DEFAUT * 60;
    for (const colonne of colonnes) {
      for (const creneau of colonne.creneaux) {
        if (estJourneeEntiere(creneau)) continue;
        min = Math.min(min, enMinutes(creneau.debut as string));
        max = Math.max(max, enMinutes(creneau.fin as string));
      }
    }
    // Le créneau choisi tient dans la grille lui aussi : posé à 21h, son
    // fantôme d'une heure déborderait sous le dernier trait.
    if (heureChoisie && colonnes.some((c) => c.jour === jourChoisi)) {
      min = Math.min(min, enMinutes(heureChoisie));
      max = Math.max(max, enMinutes(heureChoisie) + DUREE_CHOISIE_MINUTES);
    }
    // Arrondi à l'heure pleine des deux côtés : une grille qui commencerait
    // à 06:35 ferait lire les heures de travers.
    return [Math.floor(min / 60) * 60, Math.ceil(max / 60) * 60];
  }, [colonnes, jourChoisi, heureChoisie]);

  const lignes = Math.max(1, (finGrille - debutGrille) / PAS_MINUTES);
  const hauteur = lignes * HAUTEUR_LIGNE;

  /** De combien de crans décaler ce créneau, pour qu'un rendez-vous
   *  chevauchant n'en efface pas un autre. Google les rend triés par heure
   *  de début (`orderBy=startTime`) : compter ceux qui courent encore
   *  suffit. Un décalage plutôt qu'un partage de largeur : deux blocs de
   *  trente pixels ne montreraient plus aucun intitulé. */
  const chevauchements = (creneaux: CreneauAgenda[], rang: number) => {
    const debut = enMinutes(creneaux[rang].debut as string);
    let croises = 0;
    for (let avant = 0; avant < rang; avant += 1) {
      if (enMinutes(creneaux[avant].fin as string) > debut) croises += 1;
    }
    return croises;
  };

  /** Position d'un créneau dans sa colonne, en pixels. */
  const bloc = (creneau: CreneauAgenda) => {
    const debut = enMinutes(creneau.debut as string);
    const fin = enMinutes(creneau.fin as string);
    const haut = ((debut - debutGrille) / PAS_MINUTES) * HAUTEUR_LIGNE;
    return {
      top: `${haut}px`,
      // Plancher d'une ligne : un rendez-vous de 15 minutes existe et doit
      // rester visible, même s'il occupe moins qu'une case.
      height: `${Math.max(HAUTEUR_LIGNE, ((fin - debut) / PAS_MINUTES) * HAUTEUR_LIGNE)}px`,
    };
  };

  const journeesEntieres = colonnes.some((c) =>
    c.creneaux.some(estJourneeEntiere),
  );

  return (
    <div className="w-[620px] max-w-full">
      {/* En-tête des jours. La date reste lisible seule : le conseiller
          navigue de semaine en semaine et perdrait le fil sans elle. */}
      <div className="grid grid-cols-[44px_repeat(7,minmax(0,1fr))] border-b">
        <div />
        {colonnes.map((colonne) => (
          <div
            key={colonne.jour}
            className={cn(
              "px-1 py-1 text-center text-xs leading-tight",
              colonne.jour === jourChoisi
                ? "font-semibold text-foreground"
                : "text-muted-foreground",
              colonne.jour < minJour && "opacity-40",
            )}
          >
            <div>{format(colonne.date, "EEE", { locale: fr })}</div>
            <div className="tabular-nums">{format(colonne.date, "d")}</div>
          </div>
        ))}
      </div>

      {/* Bandeau des journées entières : un congé n'a pas d'heure, le poser
          dans la grille dirait au conseiller qu'il est libre l'après-midi.
          Absent quand il n'y en a aucune, pour ne pas manger de hauteur. */}
      {journeesEntieres && (
        <div className="grid grid-cols-[44px_repeat(7,minmax(0,1fr))] border-b bg-muted/30">
          <div className="px-1 py-1 text-right text-xs text-muted-foreground">
            jour
          </div>
          {colonnes.map((colonne) => (
            <div key={colonne.jour} className="min-w-0 px-0.5 py-1">
              {colonne.creneaux.filter(estJourneeEntiere).map((creneau, rang) => (
                <div
                  key={rang}
                  title={creneau.intitule ?? "Journée entière"}
                  className="truncate rounded bg-muted px-1 text-xs text-muted-foreground"
                >
                  {creneau.intitule ?? "Journée entière"}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {/* Hauteur bornée pour que le popover TIENNE dans la fenêtre : mesuré
          dans le navigateur, il dépassait le bas de l'écran et
          la dernière heure devenait inatteignable. Le plafond en `vh` suit
          les petits écrans, celui en pixels aligne la grille sur la hauteur
          du calendrier mensuel à côté d'elle. */}
      <div className="max-h-[min(320px,38vh)] overflow-y-auto">
        {/* Le `pt-2` n'est pas décoratif : l'étiquette de la première heure
            est centrée SUR son trait, donc à moitié au-dessus de lui, et se
            faisait couper par le haut du cadre (vu au navigateur). Il décale
            la colonne des heures ET les jours ensemble, l'alignement ne bouge pas. */}
        <div className="grid grid-cols-[44px_repeat(7,minmax(0,1fr))] pt-2">
          {/* Colonne des heures. Une étiquette par heure pleine, pas par
              demi-heure : la colonne serait illisible. */}
          <div className="relative" style={{ height: `${hauteur}px` }}>
            {Array.from({ length: (finGrille - debutGrille) / 60 }, (_, rang) => (
              <div
                key={rang}
                className="absolute right-1 -translate-y-1/2 text-xs tabular-nums text-muted-foreground"
                style={{ top: `${rang * 2 * HAUTEUR_LIGNE}px` }}
              >
                {enHeure(debutGrille + rang * 60)}
              </div>
            ))}
          </div>

          {colonnes.map((colonne) => {
            const passe = colonne.jour < minJour;
            return (
              <div
                key={colonne.jour}
                className={cn(
                  "relative min-w-0 border-l",
                  passe && "bg-muted/40",
                  colonne.jour === jourChoisi && "bg-accent/5",
                )}
                style={{ height: `${hauteur}px` }}
              >
                {/* Les cases cliquables, dessous. Un clic pose le jour ET
                    l'heure : c'est le geste que la grille vient servir. */}
                {Array.from({ length: lignes }, (_, rang) => {
                  const heure = enHeure(debutGrille + rang * PAS_MINUTES);
                  const pleine = (debutGrille + rang * PAS_MINUTES) % 60 === 0;
                  return (
                    <button
                      key={rang}
                      type="button"
                      disabled={passe}
                      // Hors du parcours clavier : deux cents cases feraient
                      // deux cents tabulations dans un popover. Le jour se
                      // pose au calendrier mensuel et l'heure au sélecteur :
                      // rien n'est inatteignable au clavier.
                      tabIndex={-1}
                      aria-label={`${format(colonne.date, "EEEE d MMMM", { locale: fr })} à ${heure}`}
                      // Le même couple que le libellé, en ISO : ce que la
                      // case pose vraiment, lisible sans traduire une date
                      // française (tests, et repérage à l'inspecteur).
                      data-jour={colonne.jour}
                      data-heure={heure}
                      onClick={() => onChoisir(colonne.jour, heure)}
                      className={cn(
                        "absolute left-0 w-full border-t",
                        pleine ? "border-border" : "border-border/40",
                        !passe && "hover:bg-accent/20",
                        colonne.jour === jourChoisi &&
                          heure === heureChoisie &&
                          "ring-1 ring-inset ring-accent",
                      )}
                      style={{
                        top: `${rang * HAUTEUR_LIGNE}px`,
                        height: `${HAUTEUR_LIGNE}px`,
                      }}
                    />
                  );
                })}

                {/* Les heures prises, par-dessus. Transparentes au clic :
                    un conseiller a le droit de poser un rendez-vous sur une
                    heure déjà occupée, c'est lui qui sait. */}
                {colonne.creneaux
                  .filter((creneau) => !estJourneeEntiere(creneau))
                  .map((creneau, rang, occupes) => (
                    <div
                      key={rang}
                      style={{
                        ...bloc(creneau),
                        left: `${2 + chevauchements(occupes, rang) * 10}px`,
                      }}
                      title={`${creneau.debut} - ${creneau.fin}${creneau.intitule ? ` · ${creneau.intitule}` : ""}`}
                      className={cn(
                        "pointer-events-none absolute right-0.5 overflow-hidden rounded border px-1 text-xs leading-tight text-foreground",
                        /* Un rendez-vous du pipe (CRM) se distingue d'un
                           événement Google : ce n'est pas la même source,
                           et le conseiller doit savoir lequel il regarde. */
                        creneau.source === "crm"
                          ? "border-accent/50 bg-accent/20"
                          : "border-primary/30 bg-primary/15",
                      )}
                    >
                      <span className="tabular-nums">{creneau.debut}</span>
                      {creneau.intitule && (
                        <span className="block truncate text-muted-foreground">
                          {creneau.intitule}
                        </span>
                      )}
                    </div>
                  ))}

                {/* Le créneau choisi, en fantôme. Sa durée est celle que
                    l'invitation Google posera (une heure) : le conseiller
                    voit ce qu'il occupe, pas seulement où il commence. */}
                {colonne.jour === jourChoisi && heureChoisie && (
                  <div
                    aria-hidden
                    className="pointer-events-none absolute left-0.5 right-0.5 rounded border border-accent bg-accent/20"
                    style={bloc({
                      debut: heureChoisie,
                      fin: enHeure(
                        enMinutes(heureChoisie) + DUREE_CHOISIE_MINUTES,
                      ),
                      intitule: null,
                    })}
                  />
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
