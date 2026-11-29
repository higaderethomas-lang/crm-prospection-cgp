/**
 * La grille de la semaine : voir l'agenda global de la semaine et choisir, jour
 * après jour, le jour et l'heure qui conviennent au moment du rendez-vous client.
 *
 * Le composant est MUET : il reçoit les jours et rend le créneau cliqué.
 * Ces tests portent donc sur ce qu'il DESSINE, là où
 * `move-step-modal-creneaux` porte sur ce que la modale en fait.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

import { GrilleSemaineAgenda } from "@/components/crm/GrilleSemaineAgenda";
import type { JourAgenda } from "@/lib/api-agenda";

const LUNDI = "2026-08-24";
const DIMANCHE = "2026-08-30";

/** Les sept jours de la semaine du 24 août 2026, vides par défaut. */
function semaine(occupes: Record<string, JourAgenda["creneaux"]> = {}): JourAgenda[] {
  return Array.from({ length: 7 }, (_, rang) => {
    const jour = `2026-08-${24 + rang}`;
    return { jour, creneaux: occupes[jour] ?? [] };
  });
}

function afficher(
  props: Partial<Parameters<typeof GrilleSemaineAgenda>[0]> = {},
) {
  const onChoisir = vi.fn();
  render(
    <GrilleSemaineAgenda
      lundi={LUNDI}
      jours={semaine()}
      jourChoisi={null}
      heureChoisie=""
      minJour={LUNDI}
      onChoisir={onChoisir}
      {...props}
    />,
  );
  return onChoisir;
}

describe("GrilleSemaineAgenda", () => {
  it("dessine les sept jours, lundi à dimanche", () => {
    afficher();

    expect(screen.getByLabelText(/lundi 24 août à 09:00/i)).toBeInTheDocument();
    expect(
      screen.getByLabelText(/dimanche 30 août à 09:00/i),
    ).toBeInTheDocument();
    // Rien au-delà : la semaine s'arrête au dimanche.
    expect(screen.queryByLabelText(/31 août/i)).not.toBeInTheDocument();
  });

  it("un clic rend le jour et l'heure de la case", () => {
    const onChoisir = afficher();

    fireEvent.click(screen.getByLabelText(/mercredi 26 août à 14:30/i));

    expect(onChoisir).toHaveBeenCalledWith("2026-08-26", "14:30");
  });

  it("les jours d'avant le plancher ne se cliquent pas", () => {
    /* Le serveur refuse une date passée : la proposer au clic ferait échouer
       l'enregistrement après coup, devant le client. */
    const onChoisir = afficher({ minJour: "2026-08-26" });

    const veille = screen.getByLabelText(/mardi 25 août à 10:00/i);
    expect(veille).toBeDisabled();
    fireEvent.click(veille);
    expect(onChoisir).not.toHaveBeenCalled();

    expect(screen.getByLabelText(/mercredi 26 août à 10:00/i)).toBeEnabled();
  });

  it("un rendez-vous à cheval sur minuit se lit sur ses deux jours", () => {
    /* Le jour qu'il quitte se ferme à 24:00, la suite se lit sur la colonne
       du lendemain : « 23:00 - 01:00 » sur une seule dessinerait un bloc de
       hauteur négative, et le lendemain paraîtrait libre. */
    afficher({
      jours: semaine({
        "2026-08-24": [{ debut: "23:00", fin: "24:00", intitule: "Vol" }],
        "2026-08-25": [{ debut: "00:00", fin: "01:00", intitule: "Vol" }],
      }),
    });

    expect(screen.getByTitle("23:00 - 24:00 · Vol")).toBeInTheDocument();
    expect(screen.getByTitle("00:00 - 01:00 · Vol")).toBeInTheDocument();
  });

  it("l'amplitude s'ouvre à un rendez-vous hors des heures de bureau", () => {
    /* Rogné à 7h, un rendez-vous de 6h s'afficherait à une heure qui n'est
       pas la sienne - pire que de ne pas l'afficher. */
    afficher({
      jours: semaine({
        "2026-08-24": [{ debut: "06:00", fin: "07:00", intitule: "Avion" }],
      }),
    });

    expect(screen.getByLabelText(/lundi 24 août à 06:00/i)).toBeInTheDocument();
    expect(screen.getByTitle("06:00 - 07:00 · Avion")).toBeInTheDocument();
  });

  it("deux rendez-vous qui se chevauchent restent lisibles tous les deux", () => {
    /* Superposés au même endroit, le second effacerait le premier : le
       conseiller croirait n'avoir qu'un rendez-vous là où il en a deux. */
    afficher({
      jours: semaine({
        "2026-08-24": [
          { debut: "09:00", fin: "11:00", intitule: "Comité" },
          { debut: "10:00", fin: "10:30", intitule: "Appel" },
        ],
      }),
    });

    const premier = screen.getByTitle("09:00 - 11:00 · Comité");
    const second = screen.getByTitle("10:00 - 10:30 · Appel");
    expect(premier.style.left).not.toBe(second.style.left);
  });

  it("une journée entière se pose hors de la grille horaire", () => {
    /* Lui donner une heure dirait au conseiller qu'il est libre
       l'après-midi de ses congés. */
    afficher({
      jours: semaine({
        "2026-08-27": [{ debut: null, fin: null, intitule: "Congés" }],
      }),
    });

    expect(screen.getByText("Congés")).toBeInTheDocument();
  });

  it("sans agenda lisible, les cases restent choisissables", () => {
    /* DÉGRADATION : voir ses heures prises est un confort, poser sa date
       reste le geste. */
    const onChoisir = afficher({ jours: undefined });

    fireEvent.click(screen.getByLabelText(/jeudi 27 août à 11:00/i));

    expect(onChoisir).toHaveBeenCalledWith("2026-08-27", "11:00");
  });

  it("le créneau choisi se voit, à la durée que l'invitation posera", () => {
    afficher({ jourChoisi: DIMANCHE, heureChoisie: "20:30" });

    // 20:30 + une heure déborderait le dernier trait de 21h : la grille
    // s'ouvre jusqu'à 22h plutôt que de couper le fantôme.
    expect(
      screen.getByLabelText(/dimanche 30 août à 21:30/i),
    ).toBeInTheDocument();
  });
});
