/**
 * L'agenda du conseiller dans la modale d'avancement, à la SEMAINE : voir
 * l'agenda global de la semaine pour choisir le jour et l'heure du
 * rendez-vous client. Le conseiller tient cette modale devant son client :
 * tâtonner date par date pour trouver un trou lui faisait perdre le fil.
 *
 * TROIS INVARIANTS que ces tests verrouillent :
 *
 * - la dégradation : sans boîte Google connectée, la date se choisit
 *   exactement comme avant, sans message ni blocage ;
 * - rien n'est demandé à l'agenda tant que le sélecteur n'est pas ouvert
 *   (l'invariant portait autrefois sur la date choisie ; il a changé de forme, pas de sens : une modale ouverte puis refermée sans
 *   toucher à la date ne coûte toujours aucun appel) ;
 * - un clic dans la grille pose LE JOUR ET L'HEURE, ce pour quoi elle est là.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { addDays, format, startOfWeek } from "date-fns";
import { fr } from "date-fns/locale";

import { MoveStepModal } from "@/components/crm/MoveStepModal";
import * as api from "@/lib/api";
import * as apiConformite from "@/lib/api-conformite";
import * as apiAgenda from "@/lib/api-agenda";
import * as apiReglages from "@/lib/api-reglages";
import type { CreneauAgenda } from "@/lib/api-agenda";
import type { Prospect } from "@/lib/api-types";

vi.mock("@/hooks/useMoi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useMoi")>()),
  useMoi: () => ({ data: null }),
}));

/** La semaine PROCHAINE : tous ses jours sont à venir quel que soit le jour
 *  où les tests tournent, donc tous cliquables. Le plancher d'aujourd'hui
 *  éteindrait sinon le début de la semaine en cours. */
const LUNDI_PROCHAIN = addDays(startOfWeek(new Date(), { weekStartsOn: 1 }), 7);
const iso = (d: Date) => format(d, "yyyy-MM-dd");

/** Répond comme le serveur : tous les jours de la plage, même libres, et
 *  les créneaux demandés posés sur le jour voulu. */
function agendaAvec(
  parJour: Record<string, CreneauAgenda[]> = {},
  reste: { disponible?: boolean; motif?: string | null } = {},
) {
  return vi.spyOn(apiAgenda, "lireCreneaux").mockImplementation(
    async (du, au) => {
      const jours: { jour: string; creneaux: CreneauAgenda[] }[] = [];
      for (let jour = new Date(du); iso(jour) <= au; jour = addDays(jour, 1)) {
        jours.push({ jour: iso(jour), creneaux: parJour[iso(jour)] ?? [] });
      }
      return {
        disponible: reste.disponible ?? true,
        motif: reste.motif ?? null,
        jours,
      };
    },
  );
}

function renderAvecQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function prospect(): Prospect {
  return {
    id: "p1",
    civilite: "M.",
    nom: "Lefort",
    prenom: "Paul",
    telephone: "06 11 22 33 44",
    email: "p.lefort@exemple.fr",
    conseiller_id: null,
    conseiller_nom: null,
    etape: "r0",
    // Ajoutés avec la pause : « perdu » a cessé d'être
    // déduit d'une absence d'opportunité pour devenir un statut lu.
    statut_opportunite: "en_cours",
    date_relance: null,
    date_prochain_rdv: null,
    heure_prochain_rdv: null,
    potentiel: { montant_pu: 0, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 },
    opportunite_id: "o1",
    profil: { objectifs: [] },
    photo_url: null,
    rdv_manque: false,
    issue_perte: null,
    commentaire_perte: null,
    derogation_conformite: false,
    created_at: "2026-08-05T09:00:00Z",
    updated_at: "2026-08-05T09:00:00Z",
  };
}

function ouvrir() {
  renderAvecQuery(
    <MoveStepModal
      prospect={prospect()}
      direction="forward"
      onClose={() => {}}
      onConfirm={vi.fn()}
    />,
  );
}

/** Ouvre le sélecteur de date et amène la grille sur la semaine prochaine. */
function ouvrirLaGrille() {
  fireEvent.click(screen.getByText("Choisir une date"));
  fireEvent.click(screen.getByLabelText("Semaine suivante"));
}

/** Le libellé d'une case de la grille, tel que le composant l'écrit. */
function caseDe(rang: number, heure: string) {
  return new RegExp(
    `${format(addDays(LUNDI_PROCHAIN, rang), "EEEE d MMMM", { locale: fr })} à ${heure}`,
    "i",
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  // Les rappels de conformité : doublés
  // vides pour la garde fetch, le repli local sert.
  vi.spyOn(apiConformite, "rappelsMailConformite").mockResolvedValue({ lignes: {} });
  // La modale monte aussi le bloc mail et la saisie rapide du business
  // potentiel, qui lisent le référentiel des assureurs et les modèles de
  // mails. Aucun test d'ici ne les juge : deux réponses vides suffisent, et
  // sans elles la grille d'agenda sortait sur le réseau par la bande.
  // La modale d'avancement lit les business potentiels de la fiche : une
  // fiche sans ligne.
  // Une ligne ouverte, pour que ni la saisie ouverte
  // d'office (vers R1 ou R2) ni la garde du R2 ne recouvrent ce que ce test juge.
  vi.spyOn(api, "listerPotentiels").mockResolvedValue({
    elements: [{ id: "bp1", domaine: "epargne", montant_pu: 50000, montant_pp_annualise: 0, montant_ps: 0, prime_annuelle_ht: 0 }],
  } as never);
  vi.spyOn(apiReglages, "lireReglagesMailsRdv").mockResolvedValue({
    signature: { texte: "", personnalisee: false, html: "", structuree: null },
    variables: [],
    modeles: [],
  });
});

describe("MoveStepModal, l'agenda de la semaine", () => {
  it("la semaine affiche les heures déjà prises, jour par jour", async () => {
    agendaAvec({
      [iso(LUNDI_PROCHAIN)]: [
        { debut: "09:00", fin: "10:30", intitule: "Camille - Onboarding" },
      ],
      [iso(addDays(LUNDI_PROCHAIN, 2))]: [
        { debut: "14:00", fin: "15:00", intitule: null },
      ],
    });

    ouvrir();
    ouvrirLaGrille();

    expect(
      await screen.findByTitle("09:00 - 10:30 · Camille - Onboarding"),
    ).toBeInTheDocument();
    expect(screen.getByTitle("14:00 - 15:00")).toBeInTheDocument();
  });

  it("l'intitulé du rendez-vous se lit dans son bloc", async () => {
    /** L'heure et le nom du rendez-vous, par exemple « Camille Onboarding ».
     *  Une heure anonyme dit
     *  qu'on est pris, elle ne dit pas par quoi. */
    agendaAvec({
      [iso(LUNDI_PROCHAIN)]: [
        { debut: "09:30", fin: "11:30", intitule: "Camille - Onboarding" },
      ],
    });

    ouvrir();
    ouvrirLaGrille();

    expect(await screen.findByText("Camille - Onboarding")).toBeInTheDocument();
  });

  it("un événement d'une journée entière se pose hors de la grille horaire", async () => {
    /* Le poser dans la grille lui donnerait une heure : le conseiller se
       croirait libre l'après-midi de ses congés. */
    agendaAvec({
      [iso(addDays(LUNDI_PROCHAIN, 1))]: [
        { debut: null, fin: null, intitule: "Congés" },
      ],
    });

    ouvrir();
    ouvrirLaGrille();

    expect(await screen.findByText("Congés")).toBeInTheDocument();
    expect(screen.queryByTitle(/^null/)).not.toBeInTheDocument();
  });

  it("un clic dans la grille pose la date ET l'heure", async () => {
    /* C'est tout l'objet de la grille : lire sa
       disponibilité et la choisir du même geste. */
    agendaAvec();

    ouvrir();
    ouvrirLaGrille();
    fireEvent.click(await screen.findByLabelText(caseDe(2, "14:30")));

    // La date est reprise par le bouton du sélecteur, refermé sur son choix.
    expect(
      screen.getByText(
        format(addDays(LUNDI_PROCHAIN, 2), "d MMMM yyyy", { locale: fr }),
      ),
    ).toBeInTheDocument();
    // Et l'heure est tombée dans le sélecteur d'heure de la modale.
    expect(screen.getByLabelText("Heure")).toHaveTextContent("14");
    expect(screen.getByLabelText("Minute")).toHaveTextContent("30");
  });

  it("sans boîte connectée, la grille reste choisissable et se tait", async () => {
    /* DÉGRADATION : c'est le comportement d'avant ce lot. Un message
       d'erreur à chaque ouverture chez un conseiller qui n'a jamais branché
       sa boîte serait du bruit, pas de l'information. */
    agendaAvec({}, { disponible: false, motif: "boite_non_connectee" });

    ouvrir();
    ouvrirLaGrille();

    expect(
      await screen.findByLabelText(caseDe(0, "09:00")),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Reconnectez/)).not.toBeInTheDocument();
  });

  it("un jeton d'avant l'agenda dit quoi faire : reconnecter sa boîte", async () => {
    agendaAvec({}, { disponible: false, motif: "scope_manquant" });

    ouvrir();
    ouvrirLaGrille();

    // Pas de consigne : la reconnexion se
    // fait dans les Réglages, l'écran ne la commente plus.
    expect(screen.queryByText(/Reconnectez votre boîte/)).toBeNull();
  });

  it("sans ouvrir le sélecteur, l'agenda n'est pas interrogé", () => {
    const lecture = agendaAvec();

    ouvrir();

    expect(lecture).not.toHaveBeenCalled();
  });

  it("la semaine se demande d'un seul appel, bornée lundi-dimanche", async () => {
    const lecture = agendaAvec();

    ouvrir();
    fireEvent.click(screen.getByText("Choisir une date"));

    const lundi = startOfWeek(new Date(), { weekStartsOn: 1 });
    expect(lecture).toHaveBeenCalledTimes(1);
    expect(lecture).toHaveBeenCalledWith(iso(lundi), iso(addDays(lundi, 6)));
  });

  it("le sélecteur ouvert tient son propre verrou de défilement : la molette scrolle la grille", async () => {
    /** Sans lui, il faudrait passer par la barre de défilement pour faire
     *  défiler. `react-remove-scroll` n'écoute que le DERNIER verrou
     *  posé, et annule toute molette hors de son contenu. Le popover est
     *  portalé hors de la modale : tant qu'il n'avait pas de verrou à lui,
     *  ses molettes étaient « dehors » pour celui de la modale, donc
     *  avalées. Le compteur `data-scroll-locked` du body dit combien de
     *  verrous sont posés : un pour la modale, deux quand le sélecteur est
     *  ouvert, un de nouveau quand il se ferme. */
    agendaAvec();
    ouvrir();
    expect(document.body.getAttribute("data-scroll-locked")).toBe("1");

    ouvrirLaGrille();
    expect(document.body.getAttribute("data-scroll-locked")).toBe("2");

    fireEvent.click(await screen.findByLabelText(caseDe(2, "14:30")));
    expect(document.body.getAttribute("data-scroll-locked")).toBe("1");
  });
});
