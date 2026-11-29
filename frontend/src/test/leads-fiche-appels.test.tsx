/**
 * Fiche lead à la façon du fichier de phoning : en-tête, téléphone,
 * société ou employeur, grille « Enregistrer l'appel », historique des appels,
 * identité, données et RGPD.
 *
 * « RDV pris » ouvre la planification du kanban
 * (agenda, heure, mail) et promeut au R-1 ; pas de champ « Assigné à » sur
 * la fiche (l'attribution se fait dans Mon cabinet > Gestion des leads).
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LeadDetailDrawer } from "@/components/crm/LeadDetailDrawer";
import type { AppelLead, Lead } from "@/lib/api-types";

const modifier = vi.fn();
const listerInteractions = vi.fn();
const referentielConseillers = vi.fn();
const listerAppelsLead = vi.fn();
const enregistrerAppelLead = vi.fn();
const annulerDernierAppelLead = vi.fn();
const promouvoirLead = vi.fn();
const propsMail: { current: Record<string, unknown> | null } = { current: null };

const MOI = {
  id: "u1", email: "dev@crm.local", nom: "Dev", prenom: "Compte",
  role_global: null,
} as const;

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    modifierLead: (id: string, corps: unknown) => modifier(id, corps),
    listerInteractions: () => listerInteractions(),
    referentielConseillers: () => referentielConseillers(),
    listerAppelsLead: (id: string) => listerAppelsLead(id),
    enregistrerAppelLead: (id: string, corps: unknown) => enregistrerAppelLead(id, corps),
    annulerDernierAppelLead: (id: string) => annulerDernierAppelLead(id),
    promouvoirLead: (id: string, corps: unknown) => promouvoirLead(id, corps),
    moi: () => Promise.resolve(MOI),
  };
});
/* La grille de la semaine et le bloc mail ont leurs propres tests : ici, une
   date remonte et l'étape passée au mail se lit. */
vi.mock("@/components/crm/ChoixDateRdv", () => ({
  ChoixDateRdv: ({ valeur, onChangerDate }: { valeur: string; onChangerDate: (j: string) => void }) => (
    <input aria-label="Date du rendez-vous" value={valeur} onChange={(e) => onChangerDate(e.target.value)} />
  ),
}));
vi.mock("@/components/crm/PreparerMailRdv", () => ({
  PreparerMailRdv: (props: Record<string, unknown>) => {
    propsMail.current = props;
    return <p>Mail de confirmation</p>;
  },
}));

function lead(surcharges: Partial<Lead> = {}): Lead {
  return {
    id: "l1", civilite: "M.", nom: "Perrin", prenom: "Maxime",
    date_naissance: "1964-06-12",
    telephone: "06 10 20 30 40", email: "m.perrin@exemple.fr",
    origine: "linkedin", statut_lead: "nouveau", archive: false,
    conseiller_id: null, conseiller_nom: null,
    titre_poste: "Président", entreprise: "Perrin Holding", linkedin_url: null, photo_url: null,
    import_lot_id: null, date_relance: null, statut_lead_depuis: null,
    created_at: "2026-08-05T09:00:00Z", updated_at: "2026-08-05T09:00:00Z",
    profil_lead: "dirigeant",
    entreprise_ville: "Strasbourg", entreprise_forme: "SAS",
    entreprise_siren: "123456789", entreprise_naf: "6420Z",
    entreprise_effectif: "11 à 49", entreprise_activite: "Holding",
    entreprise_ca: 4_200_000, entreprise_resultat: 310_000,
    base_legale: "Intérêt légitime", date_collecte: "2026-09-18", date_purge: "2029-09-18",
    dernier_appel: null, bloque_jusqu_au: null, opposition: false,
    peut_ecrire: true,
    ...surcharges,
  };
}

function appel(surcharges: Partial<AppelLead> = {}): AppelLead {
  return {
    id: "a1", resultat: "pas_de_reponse", decroche: false,
    appele_le: "2026-11-10T09:00:00Z", date_prevue: null, commentaire: null,
    auteur_id: "u1", auteur_nom: "Sonia Gardner",
    ...surcharges,
  };
}

function afficher(l: Lead, onOpenChange: (o: boolean) => void = () => {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LeadDetailDrawer lead={l} open={true} onOpenChange={onOpenChange} />
    </QueryClientProvider>,
  );
}

const bloc = (titre: string) =>
  screen.getByRole("heading", { name: titre }).closest("section") as HTMLElement;

const ecrire = vi.fn().mockResolvedValue(undefined);

beforeEach(() => {
  modifier.mockReset().mockResolvedValue(lead());
  listerInteractions.mockReset().mockResolvedValue({ elements: [] });
  referentielConseillers.mockReset().mockResolvedValue({ elements: [] });
  listerAppelsLead.mockReset().mockResolvedValue([]);
  enregistrerAppelLead.mockReset().mockResolvedValue(lead({ statut_lead: "injoignable" }));
  annulerDernierAppelLead.mockReset().mockResolvedValue(lead());
  promouvoirLead.mockReset().mockResolvedValue({ id: "l1", etape: "r_moins_1" });
  propsMail.current = null;
  ecrire.mockClear();
  Object.defineProperty(navigator, "clipboard", {
    configurable: true, value: { writeText: ecrire },
  });
});

describe("fiche lead, en-tête et blocs", () => {
  it("annonce Prénom NOM, le poste, l'année de naissance, la pastille et l'étiquette", () => {
    afficher(lead());
    expect(screen.getByRole("heading", { name: "Maxime PERRIN" })).toBeInTheDocument();
    expect(screen.getAllByText("Président").length).toBeGreaterThan(0);
    expect(screen.getByText(/né en 1964/)).toBeInTheDocument();
    expect(screen.getByText("Nouveau")).toBeInTheDocument();
    expect(screen.getByText("Dirigeant", { selector: "span" })).toBeInTheDocument();
  });

  it("montre un dirigeant dans le bloc Holding / Société avec CA et SIREN", () => {
    afficher(lead());
    const b = bloc("Holding / Société");
    expect(within(b).getByDisplayValue("4,2 M€")).toBeInTheDocument();
    expect(within(b).getByDisplayValue("123456789")).toBeInTheDocument();
  });

  it("montre un salarié dans le même bloc Holding / Société, son métier en Fonction", () => {
    afficher(lead({
      profil_lead: "salarie", titre_poste: "Analyste crédit",
      entreprise_ca: null, entreprise_activite: "Banque",
    }));
    const b = bloc("Holding / Société");
    expect(within(b).getByLabelText("Fonction")).toHaveValue("Analyste crédit");
    expect(within(b).getByDisplayValue("Banque")).toBeInTheDocument();
    for (const ancien of ["Société", "Employeur", "Entreprise"]) {
      expect(screen.queryByRole("heading", { name: ancien })).toBeNull();
    }
  });

  it("montre le téléphone, l'email dessous en lecture (comme fichier de phoning), et copie le numéro", () => {
    afficher(lead());
    const b = bloc("Téléphone");
    expect(within(b).queryByLabelText("Email")).toBeNull();
    expect(within(b).getByText("m.perrin@exemple.fr")).toBeInTheDocument();
    expect(within(b).queryByText("À vérifier")).toBeNull();
    fireEvent.click(within(b).getByRole("button", { name: "Copier le numéro" }));
    expect(ecrire).toHaveBeenCalledWith("06 10 20 30 40");
  });

  it("un numéro hors de France est « À vérifier »", () => {
    afficher(lead({ telephone: "+44 20 7946 0958" }));
    expect(within(bloc("Téléphone")).getByText("À vérifier")).toBeInTheDocument();
  });

  it("liste Source, Base légale, Date de collecte, Date de purge, Information donnée le", () => {
    afficher(lead({ info_donnee_le: "2026-10-02T09:00:00Z", source_donnees: "Pappers" }));
    const b = bloc("Données et RGPD");
    for (const t of ["Source", "Base légale", "Date de collecte", "Date de purge", "Information donnée le"]) {
      expect(within(b).getByText(t)).toBeInTheDocument();
    }
    expect(within(b).getByText("Pappers")).toBeInTheDocument();
    expect(within(b).getByText("Intérêt légitime")).toBeInTheDocument();
    expect(within(b).getByText("18/09/2026")).toBeInTheDocument();
    expect(within(b).getByText("02/10/2026")).toBeInTheDocument();
  });
});

describe("fiche lead, les rubriques du fichier de phoning", () => {
  it("Holding / Société : Exercice, Région, Autres sociétés, et le commentaire d'import", async () => {
    afficher(lead({
      entreprise_exercice: "2024", entreprise_region: "Grand Est",
      entreprise_autres: "Perrin Immo", commentaire_import: "Rappeler après 18 h",
    }));
    const b = bloc("Holding / Société");
    expect(within(b).getByLabelText("Exercice")).toHaveValue("2024");
    expect(within(b).getByLabelText("Région")).toHaveValue("Grand Est");
    expect(within(b).getByLabelText("Autres sociétés")).toHaveValue("Perrin Immo");
    expect(within(b).getByLabelText("Effectif")).toHaveValue("11 à 49");
    expect(within(b).getByText("Rappeler après 18 h")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Société commerciale" })).toBeNull();
    // Le commentaire d'import ferme aussi l'historique des appels.
    expect(await within(bloc("Historique des appels (heure de Paris)")).findByText("Rappeler après 18 h")).toBeInTheDocument();
  });

  it("une société commerciale distincte a son bloc, avec CA, effectif, activité, autres", () => {
    afficher(lead({ societe_op_nom: "Perrin Industrie", societe_op_ca: 8_000_000, entreprise_autres: "Perrin Immo" }));
    const op = bloc("Société commerciale");
    expect(within(op).getByText("Perrin Industrie")).toBeInTheDocument();
    expect(within(op).getByText("8 M€")).toBeInTheDocument();
    expect(within(op).getByLabelText("Effectif")).toHaveValue("11 à 49");
    expect(within(op).getByLabelText("Activité")).toHaveValue("Holding");
    expect(within(op).getByLabelText("Autres sociétés")).toHaveValue("Perrin Immo");
    expect(within(bloc("Holding / Société")).queryByLabelText("Effectif")).toBeNull();
  });

  it("homonyme de la holding, la société commerciale reste dans le bloc Holding / Société", () => {
    afficher(lead({ societe_op_nom: "perrin  holding." }));
    expect(screen.queryByRole("heading", { name: "Société commerciale" })).toBeNull();
    expect(within(bloc("Holding / Société")).getByLabelText("Effectif")).toBeInTheDocument();
  });

  it("l'année de naissance seule du fichier s'affiche quand la date manque", () => {
    afficher(lead({ date_naissance: null, annee_naissance: 1962 }));
    expect(screen.getByText(/né en 1962/)).toBeInTheDocument();
  });

  it("Enregistrer envoie Exercice, Région et Autres sociétés", async () => {
    afficher(lead());
    const b = bloc("Holding / Société");
    fireEvent.change(within(b).getByLabelText("Exercice"), { target: { value: "2025" } });
    fireEvent.change(within(b).getByLabelText("Région"), { target: { value: "Bretagne" } });
    fireEvent.change(within(b).getByLabelText("Autres sociétés"), { target: { value: "Perrin SCI" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer$/ }));
    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({
      entreprise_exercice: "2025", entreprise_region: "Bretagne", entreprise_autres: "Perrin SCI",
    });
  });
});

describe("fiche lead, enregistrer l'appel", () => {
  it("propose les 8 résultats, un clic enregistre un résultat sans formulaire", async () => {
    afficher(lead());
    const grille = screen.getByRole("group", { name: "Enregistrer l'appel" });
    expect(within(grille).getAllByRole("button")).toHaveLength(8);
    fireEvent.click(within(grille).getByRole("button", { name: "Messagerie" }));
    await waitFor(() =>
      expect(enregistrerAppelLead).toHaveBeenCalledWith("l1", { resultat: "messagerie" }));
  });

  it("RDV pris ouvre la planification du kanban : agenda, mail, R-1 sans choix", () => {
    afficher(lead());
    const grille = screen.getByRole("group", { name: "Enregistrer l'appel" });
    fireEvent.click(within(grille).getByRole("button", { name: "RDV pris" }));
    const dialogue = screen.getByRole("dialog", { name: /Planifier le RDV/ });
    expect(within(dialogue).getByLabelText("Date du rendez-vous")).toBeInTheDocument();
    expect(within(dialogue).getByText("Mail de confirmation")).toBeInTheDocument();
    expect(within(dialogue).queryByLabelText("Étape initiale")).toBeNull();
    expect(within(dialogue).getByText(/R-1 · Présentation du cabinet/)).toBeInTheDocument();
    expect(propsMail.current?.etape).toBe("r_moins_1");
    expect(screen.queryByTestId("formulaire-appel")).toBeNull();
    expect(document.querySelector('input[type="datetime-local"]')).toBeNull();
  });

  it("RDV pris confirmé : promotion au R-1, aucun second appel, la fiche du lead se ferme", async () => {
    const onOpenChange = vi.fn();
    afficher(lead(), onOpenChange);
    fireEvent.click(within(screen.getByRole("group", { name: "Enregistrer l'appel" }))
      .getByRole("button", { name: "RDV pris" }));
    fireEvent.change(screen.getByLabelText("Date du rendez-vous"), { target: { value: "2026-11-25" } });
    fireEvent.click(screen.getByRole("button", { name: /Confirmer/ }));
    await waitFor(() => expect(promouvoirLead).toHaveBeenCalledWith("l1", {
      date_rdv: "2026-11-25", heure_rdv: null, etape: "r_moins_1",
    }));
    expect(enregistrerAppelLead).not.toHaveBeenCalled();
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it("RDV pris sur une saisie non enregistrée : refusé avec la raison, rien ne s'ouvre", () => {
    afficher(lead());
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "salarie" } });
    fireEvent.click(within(screen.getByRole("group", { name: "Enregistrer l'appel" }))
      .getByRole("button", { name: "RDV pris" }));
    expect(screen.getByText("Enregistrez la fiche avant de prendre le RDV.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: /Planifier le RDV/ })).toBeNull();
  });

  it("remplace la grille par le message de blocage, sauf Opposition, pour un pas intéressé récent", () => {
    afficher(lead({ statut_lead: "pas_interesse", bloque_jusqu_au: "2027-01-19" }));
    expect(screen.getByText(/Bloqué · rappel possible le 19\/01/)).toBeInTheDocument();
    const grille = screen.getByRole("group", { name: "Enregistrer l'appel" });
    const boutons = within(grille).getAllByRole("button");
    expect(boutons).toHaveLength(1);
    expect(boutons[0]).toHaveTextContent("Opposition");
  });

  it("enregistre l'opposition d'un lead bloqué par un pas intéressé, après confirmation", async () => {
    afficher(lead({ statut_lead: "pas_interesse", bloque_jusqu_au: "2027-01-19" }));
    fireEvent.click(screen.getByRole("button", { name: "Opposition" }));
    expect(screen.getByText(/bloqué définitivement/)).toBeInTheDocument();
    fireEvent.click(within(screen.getByTestId("formulaire-appel")).getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(enregistrerAppelLead).toHaveBeenCalledWith("l1", { resultat: "opposition" }));
  });

  it("n'offre aucun bouton d'appel sur une opposition, seulement le message", () => {
    afficher(lead({ statut_lead: "opposition", opposition: true }));
    expect(screen.getByText(/Opposition : numéro bloqué définitivement/)).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Enregistrer l'appel" })).toBeNull();
  });

  it("ne montre pas la grille à un lecteur sans droit d'écriture", () => {
    afficher(lead({ peut_ecrire: false }));
    expect(screen.queryByRole("group", { name: "Enregistrer l'appel" })).toBeNull();
  });
});

describe("fiche lead, historique des appels", () => {
  it("liste les appels du plus récent au plus ancien, à l'heure de Paris", async () => {
    listerAppelsLead.mockResolvedValue([
      appel({ id: "a2", resultat: "messagerie", appele_le: "2026-11-17T21:05:00Z" }),
      appel({ id: "a1", resultat: "pas_de_reponse", appele_le: "2026-11-10T09:00:00Z" }),
    ]);
    afficher(lead({ dernier_appel: {
      resultat: "messagerie", appele_le: "2026-11-17T21:05:00Z",
      auteur_nom: "Sonia Gardner", commentaire: null, date_prevue: null,
    } }));
    const b = bloc("Historique des appels (heure de Paris)");
    const items = await within(b).findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Messagerie");
    expect(items[0]).toHaveTextContent("17/11/2026 à 22h05");
    expect(items[1]).toHaveTextContent("Pas de réponse");
  });

  it("annule la dernière action", async () => {
    listerAppelsLead.mockResolvedValue([appel()]);
    afficher(lead());
    fireEvent.click(await screen.findByRole("button", { name: /Annuler la dernière action/ }));
    await waitFor(() => expect(annulerDernierAppelLead).toHaveBeenCalledWith("l1"));
  });

  it("offre l'annulation même sur une opposition, pour corriger un clic", async () => {
    listerAppelsLead.mockResolvedValue([appel({ resultat: "opposition", decroche: true })]);
    afficher(lead({ statut_lead: "opposition", opposition: true }));
    expect(await screen.findByRole("button", { name: /Annuler la dernière action/ })).toBeInTheDocument();
  });

  it("n'offre pas l'annulation sans appel", async () => {
    afficher(lead());
    expect(await screen.findByText("Aucun appel pour l'instant.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Annuler la dernière action/ })).toBeNull();
  });
});

describe("fiche lead, identité", () => {
  it("envoie le profil modifié au PATCH", async () => {
    afficher(lead());
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "salarie" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({ profil_lead: "salarie" });
  });

  /* La société se saisit dans son bloc, pas dans un menu « Société »
     d'« Identité ». */
  it("envoie les champs société saisis dans le bloc Holding / Société", async () => {
    afficher(lead());
    const b = bloc("Holding / Société");
    fireEvent.change(within(b).getByLabelText("SIREN"), { target: { value: "987654321" } });
    fireEvent.change(within(b).getByLabelText("CA Holding / Société"), { target: { value: "5000000" } });
    fireEvent.change(within(b).getByLabelText("Fonction"), { target: { value: "Gérant" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).toMatchObject({
      entreprise_siren: "987654321", entreprise_ca: 5_000_000, titre_poste: "Gérant",
    });
  });

  it("n'a plus de menu Société ni de Titre / Poste dans Identité", () => {
    afficher(lead());
    const b = bloc("Identité");
    expect(within(b).queryByText("Société")).toBeNull();
    expect(within(b).queryByText(/Titre \/ Poste/)).toBeNull();
  });

  /* L'attribution se fait dans Mon cabinet > Gestion
     des leads ; la colonne Conseiller du tableau la montre toujours. */
  it("garde Prénom, Nom, Profil, Date de naissance et LinkedIn, sans « Assigné à »", () => {
    afficher(lead());
    expect(screen.queryByRole("heading", { name: "Identité et conseiller" })).toBeNull();
    const b = bloc("Identité");
    for (const t of ["Prénom", "Nom", "Profil", "Date de naissance", "URL LinkedIn"]) {
      expect(within(b).getByText(t)).toBeInTheDocument();
    }
    expect(screen.queryByText("Assigné à")).toBeNull();
  });

  it("Enregistrer ne touche plus au conseiller du lead", async () => {
    afficher(lead({ conseiller_id: "c1", conseiller_nom: "Sonia Gardner" }));
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "salarie" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(modifier).toHaveBeenCalled());
    expect(modifier.mock.calls[0][1]).not.toHaveProperty("conseiller_id");
  });

  it("affiche le CA en compact au repos, brut au focus", () => {
    afficher(lead());
    const ca = within(bloc("Holding / Société")).getByLabelText("CA Holding / Société");
    // L'espace insécable de `montantCompact`.
    expect(ca).toHaveValue("4,2\u00A0M€");
    fireEvent.focus(ca);
    expect(ca).toHaveValue("4200000");
  });
});

describe("fiche lead, l'entreprise d'un lead", () => {
  it("garde l'entreprise d'un lead sans profil, dans le bloc Holding / Société", () => {
    afficher(lead({
      profil_lead: null, entreprise: "Spier Capital", titre_poste: "Gérant",
      entreprise_ville: "Lyon", linkedin_url: "https://linkedin.com/in/guy-spier",
    }));
    const b = bloc("Holding / Société");
    expect(within(b).getByDisplayValue("Spier Capital")).toBeInTheDocument();
    expect(within(b).getByDisplayValue("Gérant")).toBeInTheDocument();
    expect(within(b).getByDisplayValue("Lyon")).toBeInTheDocument();
    expect(within(b).getByRole("link", { name: /LinkedIn/ })).toBeInTheDocument();
    expect(screen.queryByText("Dirigeant", { selector: "span" })).toBeNull();
    expect(screen.queryByText("Salarié", { selector: "span" })).toBeNull();
  });

  it("reprend un lead plus récent de la liste après un appel enregistré", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const monter = (l: Lead) => (
      <QueryClientProvider client={client}>
        <LeadDetailDrawer lead={l} open={true} onOpenChange={() => {}} />
      </QueryClientProvider>
    );
    const { rerender } = render(monter(lead()));
    fireEvent.click(within(screen.getByRole("group", { name: "Enregistrer l'appel" }))
      .getByRole("button", { name: "Messagerie" }));
    await waitFor(() => expect(screen.getByText("Injoignable")).toBeInTheDocument());
    rerender(monter(lead({ statut_lead: "rdv_pris" })));
    await waitFor(() => expect(screen.getByText("RDV pris", { selector: "span" })).toBeInTheDocument());
    expect(screen.queryByText("Injoignable")).toBeNull();
  });

  it("garde la pastille de profil enregistrée tant qu'on n'a pas enregistré", () => {
    afficher(lead());
    fireEvent.change(screen.getByLabelText("Profil"), { target: { value: "salarie" } });
    expect(screen.getByText("Dirigeant", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByText("Salarié", { selector: "span" })).toBeNull();
  });

  it("laisse un lecteur copier le numéro, sans grille ni annulation", async () => {
    listerAppelsLead.mockResolvedValue([appel()]);
    afficher(lead({ peut_ecrire: false }));
    expect(await screen.findByText("Pas de réponse")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Enregistrer l'appel" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Annuler la dernière action/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Copier le numéro" }));
    expect(ecrire).toHaveBeenCalledWith("06 10 20 30 40");
  });
});
