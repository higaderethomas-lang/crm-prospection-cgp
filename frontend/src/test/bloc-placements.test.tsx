/**
 * Les blocs du patrimoine personnel : champs propres à chaque bloc, clause
 * bénéficiaire de l'assurance-vie. La répartition fonds euros / UC est retirée
 * de l'écran.
 *
 * Ces champs vivent désormais dans la fenêtre de
 * la ligne ; `afficher` ouvre celle de la première ligne.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { BlocPlacements, type LignePlacement } from "@/components/crm/BlocPlacements";
import { isoDepuisDate } from "@/lib/date-locale";
import type { BlocPlacement } from "@/lib/bilan-patrimoine";
import { confirmerSuppression } from "./aide-confirmation";

const enNombre = (s: string) => Number(String(s).replace(/\s/g, "").replace(",", ".")) || 0;

const ligne = (champs: Partial<LignePlacement>): LignePlacement => ({
  type: "", etablissement: "", encours: "", dateOuverture: "", ...champs,
});

function afficher(
  bloc: BlocPlacement, placements: LignePlacement[], surMaj = vi.fn(),
  autres: {
    neuf?: boolean; surFermer?: (r: "enregistrer" | "annuler") => void; alerte?: (rang: number) => string | null;
    /** La ligne telle qu'à l'ouverture de sa fenêtre (une ligne existante). */
    avant?: LignePlacement;
  } = {},
) {
  render(
    <BlocPlacements
      bloc={bloc} icone={null} placements={placements}
      ouvert={{ rang: 0, neuf: autres.neuf ?? false, avant: autres.avant }}
      enNombre={enNombre} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
      surOuvrir={() => {}} surFermer={autres.surFermer ?? (() => {})} surMaj={surMaj} surDupliquer={() => {}} surSupprimer={() => {}}
      surAjouter={() => {}} lectureSeule={false} alerte={autres.alerte}
    />,
  );
  return surMaj;
}

describe("les champs propres à chaque bloc", () => {
  it("disponibilités : ni date d'ouverture ni rendement ni versement initial ; ni « Versements réguliers »", () => {
    afficher("disponibilites", [ligne({ type: "Livret A", bloc: "disponibilites", encours: "5 000" })]);
    expect(screen.getByText("Établissement")).toBeInTheDocument();
    expect(screen.queryByText(/Versements réguliers|Versements programmés/)).not.toBeInTheDocument();
    expect(screen.queryByText("Montant des versements")).not.toBeInTheDocument();
    expect(screen.queryByText("Date d'ouverture")).not.toBeInTheDocument();
    expect(screen.queryByText(/Rendement/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Versement initial/)).not.toBeInTheDocument();
  });

  it("épargne investie : antériorité, versement initial, rendement", () => {
    afficher("investie", [ligne({ type: "PEA", encours: "40 000" })]);
    expect(screen.getByText("Date d'ouverture")).toBeInTheDocument();
    expect(screen.getByText("Versement initial")).toBeInTheDocument();
    expect(screen.getByText("Rendement connu (%)")).toBeInTheDocument();
    expect(screen.getByText("Versements programmés")).toBeInTheDocument();
  });

  it("un seul libellé de rendement, assurance-vie comme PER", () => {
    afficher("investie", [ligne({ type: "Assurance-vie" })]);
    expect(screen.getByText("Rendement connu (%)")).toBeInTheDocument();
    cleanup();
    afficher("retraite", [ligne({ type: "PER individuel", bloc: "retraite" })]);
    expect(screen.getByText("Rendement connu (%)")).toBeInTheDocument();
    expect(screen.queryByText("Rendement (%)")).toBeNull();
  });

  it("alternatifs : une désignation, une valeur estimée, l'établissement, pas de versements", () => {
    afficher("alternatifs", [ligne({ type: "Crypto-actifs", bloc: "alternatifs", encours: "8 000" })]);
    expect(screen.getByText("Désignation")).toBeInTheDocument();
    expect(screen.getByText("Valorisation à date")).toBeInTheDocument();
    expect(screen.getByText("Établissement")).toBeInTheDocument();
    expect(screen.queryByText(/Versements (réguliers|programmés)/)).not.toBeInTheDocument();
  });

  it("« Autre » demande de préciser", () => {
    afficher("investie", [ligne({ type: "Autre" })]);
    expect(screen.getByText("Précisez")).toBeInTheDocument();
  });

  it("le total du bloc se lit en tête, rien de saisi ne dit pas 0 €", () => {
    afficher("investie", [ligne({ type: "PEA", encours: "40 000" }), ligne({ type: "Compte-titres", encours: "10 000" })]);
    expect(screen.getByText(/50\s?000/)).toBeInTheDocument();
  });
});

describe("la clause bénéficiaire", () => {
  it("ne se demande que sur une assurance-vie", () => {
    afficher("investie", [ligne({ type: "Assurance-vie" })]);
    expect(screen.getByLabelText("Clause bénéficiaire de Assurance-vie")).toBeInTheDocument();
  });

  it("pas de clause sur un PEA", () => {
    afficher("investie", [ligne({ type: "PEA" })]);
    expect(screen.queryByText("Clause bénéficiaire")).not.toBeInTheDocument();
  });
});

describe("plus de « Part en fonds euros »", () => {
  it("ni sur un PER, ni sur une assurance-vie ; une part d'avant reste stockée, sans champ", () => {
    afficher("retraite", [ligne({ type: "PER individuel", bloc: "retraite", partFondsEuros: "60" })]);
    expect(screen.queryByText(/fonds euros/i)).toBeNull();
    expect(screen.queryByText(/Part UC/)).toBeNull();
    cleanup();
    afficher("investie", [ligne({ type: "Assurance-vie" })]);
    expect(screen.queryByText(/fonds euros/i)).toBeNull();
  });
});

describe("la note du CGP, tout en bas de la fenêtre", () => {
  it("un champ « Note » d'une ligne, après les champs ; la saisie remonte sous `note`", () => {
    const surMaj = afficher("investie", [ligne({ type: "Assurance-vie", encours: "120 000" })]);
    const note = screen.getByRole("textbox", { name: "Note" });
    expect(note).toHaveAttribute("rows", "1");
    // Le dernier champ de la fenêtre.
    const champs = within(screen.getByRole("dialog")).getAllByRole("textbox");
    expect(champs.at(-1)).toBe(note);
    fireEvent.change(note, { target: { value: "60 % fonds euros, clause démembrée" } });
    expect(surMaj).toHaveBeenCalledWith(0, "note", "60 % fonds euros, clause démembrée");
  });

  it("s'agrandit pendant la saisie, redevient une ligne ensuite", () => {
    afficher("retraite", [ligne({ type: "PER individuel", bloc: "retraite", note: "Frais 0,5 %" })]);
    const note = screen.getByRole("textbox", { name: "Note" });
    expect(note).toHaveAttribute("data-en-saisie", "non");
    expect(note.className).toMatch(/(^|\s)h-9(\s|$)/);
    fireEvent.focus(note);
    expect(note).toHaveAttribute("data-en-saisie", "oui");
    expect(note.className).not.toMatch(/(^|\s)h-9(\s|$)/);
    fireEvent.blur(note);
    expect(note).toHaveAttribute("data-en-saisie", "non");
  });

  it("pas de note sur les disponibilités bancaires ; alternatifs et retraite en ont une", () => {
    afficher("disponibilites", [ligne({ type: "Livret A", bloc: "disponibilites", encours: "5 000" })]);
    expect(screen.queryByRole("textbox", { name: "Note" })).toBeNull();
    cleanup();
    afficher("alternatifs", [ligne({ type: "Crypto-actifs", bloc: "alternatifs", encours: "8 000" })]);
    expect(screen.getByRole("textbox", { name: "Note" })).toBeInTheDocument();
  });

  it("sur la ligne, une icône seulement quand la note est remplie, jamais son texte", () => {
    render(
      <BlocPlacements
        bloc="investie" icone={null} ouvert={null}
        placements={[ligne({ type: "Assurance-vie", encours: "120000", note: "Clause démembrée" }), ligne({ type: "PEA", encours: "42400" })]}
        enNombre={enNombre} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}} surSupprimer={() => {}}
        surAjouter={() => {}} lectureSeule={false}
      />,
    );
    expect(screen.getAllByTestId("icone-note")).toHaveLength(1);
    expect(screen.queryByText("Clause démembrée")).toBeNull();
  });
});

describe("« Enregistrer » une fois le type et le montant saisis", () => {
  const enregistrer = () => within(screen.getByRole("dialog")).getByRole("button", { name: "Enregistrer" });

  it.each([
    ["sans type", ligne({ encours: "5 000", bloc: "investie" }), false],
    ["sans montant", ligne({ type: "Assurance-vie", etablissement: "Generali" }), false],
    ["type et montant", ligne({ type: "Assurance-vie", encours: "120 000" }), true],
    ["un montant à 0 est une saisie", ligne({ type: "Compte courant", bloc: "disponibilites", encours: "0" }), true],
  ])("%s", (_cas, saisie, actif) => {
    afficher(saisie.bloc ?? "investie", [saisie]);
    if (actif) expect(enregistrer()).toBeEnabled();
    else expect(enregistrer()).toBeDisabled();
  });

  it("une ligne neuve incomplète fermée par Échap part comme sur « Annuler »", () => {
    const surFermer = vi.fn();
    afficher("investie", [ligne({ type: "Assurance-vie" })], vi.fn(), { neuf: true, surFermer });
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(surFermer).toHaveBeenCalledWith("annuler");
  });

  it("une ligne neuve saisie au-delà de son type ne se perd pas sur Échap : « Annuler » seul la retire", () => {
    const surFermer = vi.fn();
    afficher("investie", [ligne({ type: "Assurance-vie", etablissement: "Generali" })], vi.fn(), { neuf: true, surFermer });
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(surFermer).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Annuler" }));
    expect(surFermer).toHaveBeenCalledWith("annuler");
  });

  it("une ligne existante vidée de son montant reste ouverte (Échap) ; « Annuler » la rend telle qu'à l'ouverture", () => {
    const surFermer = vi.fn();
    afficher("investie", [ligne({ type: "Assurance-vie" })], vi.fn(), { surFermer, avant: ligne({ type: "Assurance-vie", encours: "120 000" }) });
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(surFermer).not.toHaveBeenCalled();
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Annuler" }));
    expect(surFermer).toHaveBeenCalledWith("annuler");
  });

  it("une ligne d'avant sans montant, ouverte pour la lire, se quitte par Échap (rien d'écrit)", () => {
    const surFermer = vi.fn();
    const ancienne = ligne({ type: "Assurance-vie", etablissement: "Generali" });
    afficher("investie", [ancienne], vi.fn(), { surFermer, avant: { ...ancienne, note: "" } });
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Annuler" })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(surFermer).toHaveBeenCalledWith("annuler");
  });

  it("incomplète, un clic hors de la fenêtre ne la ferme pas ; « Enregistrer » dit pourquoi il attend", () => {
    const surFermer = vi.fn();
    afficher("investie", [ligne({ type: "Assurance-vie", etablissement: "Generali" })], vi.fn(), { neuf: true, surFermer });
    fireEvent.pointerDown(document.body);
    expect(surFermer).not.toHaveBeenCalled();
    // P3-3 : le type est choisi, l'aide ne dit plus que le montant.
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Enregistrer" })).toHaveAccessibleDescription("Montant à saisir");
  });

  /* L'aide du pied ne dit que ce qui
     manque encore, et part quand tout est saisi. */
  it("« Type et montant », puis « Montant », puis plus rien", () => {
    const { rerender } = render(<></>);
    const rendre = (l: LignePlacement) => rerender(
      <BlocPlacements
        bloc="investie" icone={null} placements={[l]} ouvert={{ rang: 0, neuf: true }} enNombre={enNombre}
        classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={vi.fn()} surFermer={vi.fn()} surMaj={vi.fn()} surDupliquer={vi.fn()} surSupprimer={vi.fn()} surAjouter={vi.fn()}
        lectureSeule={false}
      />,
    );
    const enregistrer = () => within(screen.getByRole("dialog")).getByRole("button", { name: "Enregistrer" });
    rendre(ligne({ type: "" }));
    expect(enregistrer()).toHaveAccessibleDescription("Type et montant à saisir");
    rendre(ligne({ type: "Assurance-vie" }));
    expect(enregistrer()).toHaveAccessibleDescription("Montant à saisir");
    rendre(ligne({ type: "", encours: "5000" }));
    expect(enregistrer()).toHaveAccessibleDescription("Type à saisir");
    rendre(ligne({ type: "Assurance-vie", encours: "5000" }));
    expect(enregistrer()).toBeEnabled();
    expect(within(screen.getByRole("dialog")).queryByText(/à saisir$/)).toBeNull();
  });
});

describe("l'alerte d'un livret en double, sans bloquer", () => {
  it("le message de l'appelant s'affiche dans la fenêtre, « Enregistrer » reste actif", () => {
    afficher("disponibilites", [ligne({ type: "Livret A", bloc: "disponibilites", encours: "8 000" })], vi.fn(), {
      alerte: () => "Romy a déjà un Livret A.",
    });
    expect(screen.getByRole("status")).toHaveTextContent("Romy a déjà un Livret A.");
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Enregistrer" })).toBeEnabled();
  });
});

describe("versements programmés, oui / non, par ligne", () => {
  const oui = () => within(screen.getByRole("group", { name: /Versements programmés de PEA/ })).getByRole("button", { name: "Oui" });
  const non = () => within(screen.getByRole("group", { name: /Versements programmés de PEA/ })).getByRole("button", { name: "Non" });

  it("le montant n'est affiché qu'une fois « Oui » choisi", () => {
    const surMaj = afficher("investie", [ligne({ type: "PEA", encours: "40 000" })]);
    expect(screen.queryByText("Montant des versements")).not.toBeInTheDocument();
    // Rien de répondu : ni oui ni non.
    expect(oui()).toHaveAttribute("aria-pressed", "false");
    expect(non()).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(oui());
    expect(surMaj).toHaveBeenCalledWith(0, "versementsReguliers", "oui");
  });

  it("une ligne d'avant qui porte déjà un montant arrive sur « Oui », montant visible", () => {
    afficher("investie", [ligne({ type: "PEA", versementMensuel: "300" })]);
    expect(oui()).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Montant des versements")).toBeInTheDocument();
  });

  it("« Non » efface le montant et se retient", () => {
    const surMaj = afficher("investie", [ligne({ type: "PEA", versementsReguliers: "oui", versementMensuel: "300" })]);
    fireEvent.click(non());
    expect(surMaj).toHaveBeenCalledWith(0, "versementsReguliers", "non");
    expect(surMaj).toHaveBeenCalledWith(0, "versementMensuel", "");
    cleanup();
    afficher("investie", [ligne({ type: "PEA", versementsReguliers: "non" })]);
    expect(non()).toHaveAttribute("aria-pressed", "true");
  });
});

describe("le rendement indicatif, en lecture seule", () => {
  const avecHistorique = { type: "PEA", encours: "12100", totalVersements: "10000", dateOuverture: "01/01/2020", versementsReguliers: "non" as const };

  it("se lit sous le champ vide, « Rendement calculé : X % · indicatif », sans « Valider »", () => {
    const surMaj = afficher("investie", [ligne(avecHistorique)]);
    const lu = screen.getByTestId("rendement-indicatif");
    // « indicatif » une fois, comme « Rentabilité brute : X % · indicatif ».
    expect(lu.textContent).toMatch(/^Rendement calculé : \d+(,\d)?\s%\s·\sindicatif$/);
    expect(screen.queryByRole("button", { name: /Valider/ })).toBeNull();
    expect(screen.queryByTestId("valeur-proposee")).toBeNull();
    // Rien ne s'écrit dans le champ.
    expect(surMaj).not.toHaveBeenCalledWith(0, "rendement", expect.anything());
    expect((screen.getByLabelText("Rendement connu (%)") as HTMLInputElement).value).toBe("");
  });

  it("un rendement connu saisi prime : le calcul ne s'affiche plus", () => {
    afficher("investie", [ligne({ ...avecHistorique, rendement: "4" })]);
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
  });

  it("ne propose rien sans date d'ouverture", () => {
    afficher("investie", [ligne({ ...avecHistorique, dateOuverture: "" })]);
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
  });
});

describe("versements complémentaires", () => {
  it("absents des disponibilités, ajoutables sur un support financier", () => {
    afficher("disponibilites", [ligne({ type: "Livret A", bloc: "disponibilites" })]);
    expect(screen.queryByText(/Versements complémentaires/)).not.toBeInTheDocument();
  });

  it("le bouton ajoute une ligne vide, la corbeille la retire", () => {
    const surMaj = afficher("investie", [ligne({
      type: "Assurance-vie", versementsComplementaires: [{ montant: "1 000", date: "2025-01-10" }, { montant: "", date: "" }],
    })]);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter un versement complémentaire/ }));
    expect(surMaj).toHaveBeenLastCalledWith(0, "versementsComplementaires", [
      { montant: "1 000", date: "2025-01-10" }, { montant: "", date: "" }, { montant: "", date: "" },
    ]);
    fireEvent.click(screen.getByRole("button", { name: /Supprimer le versement complémentaire 1/ }));
    confirmerSuppression();
    expect(surMaj).toHaveBeenLastCalledWith(0, "versementsComplementaires", [{ montant: "", date: "" }]);
  });

  it("le rendement proposé tient compte du versement complémentaire", () => {
    const il_y_a = (ans: number) => {
      const d = new Date(); d.setFullYear(d.getFullYear() - ans);
      return isoDepuisDate(d);
    };
    const sans = ligne({ type: "Assurance-vie", dateOuverture: il_y_a(2), totalVersements: "10 000", encours: "17 600", versementsReguliers: "non" });
    afficher("investie", [sans]);
    const tauxSans = screen.getByText(/Rendement calculé/).textContent;
    cleanup();
    afficher("investie", [{ ...sans, versementsComplementaires: [{ montant: "5 000", date: il_y_a(1) }] }]);
    expect(screen.getByText(/Rendement calculé/).textContent).not.toBe(tauxSans);
  });
});

/* Le rendement proposé attend la saisie
   complète, et ne se lit pas pendant la frappe d'un champ qui le nourrit. */
describe("pas de rendement provisoire", () => {
  function AvecEtat({ depart }: { depart: LignePlacement }) {
    const [lignes, setLignes] = useState([depart]);
    return (
      <BlocPlacements
        bloc="investie" icone={null} placements={lignes} ouvert={{ rang: 0, neuf: false }}
        enNombre={enNombre} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surDupliquer={() => {}} surSupprimer={() => {}} surAjouter={() => {}}
        lectureSeule={false}
        surMaj={(rang, champ, valeur) => setLignes((avant) => avant.map((l, i) => (i === rang ? { ...l, [champ]: valeur } : l)))}
      />
    );
  }
  const complete = ligne({ type: "Assurance-vie", encours: "12100", totalVersements: "10000", dateOuverture: "01/01/2020", versementsReguliers: "non" });

  it("pendant la frappe de la valorisation : rien ; le champ quitté, le rendement", () => {
    render(<AvecEtat depart={complete} />);
    expect(screen.getByTestId("rendement-indicatif")).toBeInTheDocument();
    const valorisation = screen.getByLabelText(/Valorisation à date/);
    fireEvent.focus(valorisation);
    fireEvent.change(valorisation, { target: { value: "1" } });
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
    fireEvent.change(valorisation, { target: { value: "13000" } });
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
    fireEvent.blur(valorisation);
    expect(screen.getByTestId("rendement-indicatif")).toBeInTheDocument();
  });

  it("« Versements programmés » sur « Oui » sans montant : rien ; le montant saisi, le rendement", () => {
    render(<AvecEtat depart={complete} />);
    fireEvent.click(within(screen.getByRole("group", { name: /Versements programmés/ })).getByRole("button", { name: "Oui" }));
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
    const mensuel = screen.getByLabelText(/Montant des versements/);
    fireEvent.change(mensuel, { target: { value: "50" } });
    fireEvent.blur(mensuel);
    expect(screen.getByTestId("rendement-indicatif")).toBeInTheDocument();
  });

  it("sans versement initial saisi : rien", () => {
    afficher("investie", [ligne({ ...complete, totalVersements: "" })]);
    expect(screen.queryByTestId("rendement-indicatif")).toBeNull();
  });
});

/* Foyer de test complet. */
describe("total et focus du bloc", () => {
  function AvecSuppression({ depart }: { depart: LignePlacement[] }) {
    const [lignes, setLignes] = useState(depart);
    return (
      <BlocPlacements
        bloc="disponibilites" icone={null} placements={lignes} ouvert={null}
        enNombre={enNombre} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}}
        surSupprimer={(rang) => setLignes((avant) => avant.filter((_, i) => i !== rang))}
        surAjouter={() => {}} lectureSeule={false}
      />
    );
  }
  const livrets = [
    ligne({ type: "Compte courant", bloc: "disponibilites", encours: "2950" }),
    ligne({ type: "Livret A", bloc: "disponibilites", encours: "20000" }),
  ];
  const supprimer = async (nom: string) => {
    fireEvent.click(screen.getByRole("button", { name: `Supprimer ${nom}` }));
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
  };

  it("le total des disponibilités en gras en haut à droite, comme les autres blocs", () => {
    render(<AvecSuppression depart={livrets} />);
    const total = screen.getByText((_, e) => e?.tagName === "SPAN" && e.textContent?.replace(/[\u202f\xa0]/g, " ") === "22 950 €");
    expect(total).toHaveClass("font-semibold");
    // Sur la ligne du titre, à droite, dans le total partagé, sur les colonnes des lignes.
    expect(total.closest("[data-total-bloc]")?.parentElement).toHaveTextContent(/^Disponibilités bancaires/);
  });

  it("après la suppression d'une ligne, le focus va à la suivante", async () => {
    render(<AvecSuppression depart={livrets} />);
    await supprimer("Compte courant");
    await vi.waitFor(() => expect(document.activeElement).toHaveAccessibleName("Ouvrir le détail : Livret A"));
  });

  it("après la suppression de la dernière ligne, le focus va au bouton « Ajouter » du bloc", async () => {
    render(<AvecSuppression depart={[livrets[1]]} />);
    await supprimer("Livret A");
    await vi.waitFor(() => expect(document.activeElement).toHaveAccessibleName("Ajouter à Disponibilités bancaires"));
  });

  it("supprimée depuis sa fenêtre, la dernière ligne rend aussi le focus au bouton « Ajouter »", async () => {
    function AvecFenetre() {
      const [lignes, setLignes] = useState([livrets[1]]);
      const [ouvert, setOuvert] = useState<{ rang: number; neuf: boolean } | null>({ rang: 0, neuf: false });
      return (
        <BlocPlacements
          bloc="disponibilites" icone={null} placements={lignes} ouvert={ouvert}
          enNombre={enNombre} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
          surOuvrir={(rang) => setOuvert({ rang, neuf: false })} surFermer={() => setOuvert(null)} surMaj={() => {}} surDupliquer={() => {}}
          surSupprimer={(rang) => { setOuvert(null); setLignes((avant) => avant.filter((_, i) => i !== rang)); }}
          surAjouter={() => {}} lectureSeule={false}
        />
      );
    }
    render(<AvecFenetre />);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Supprimer" }));
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    await vi.waitFor(() => expect(document.activeElement).toHaveAccessibleName("Ajouter à Disponibilités bancaires"));
  });
});
