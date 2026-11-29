/**
 * Le tableau de synthèse des sociétés, éditable : ce qu'il déduit, ce qu'il
 * écrit, et où.
 *
 * Le CGP cartographie d'abord toutes les sociétés et le schéma, puis pose
 * une seule question : d'où le dirigeant se rémunère. La
 * rémunération se saisit donc ICI, dans la société elle-même, et nulle part
 * ailleurs. Ces tests tiennent le fait que la ligne écrit dans la BONNE
 * société (holding en tête, mais rang de saisie à l'écriture), et que le type
 * de revenu se déduit du statut.
 *
 * Roster fictif : Paul Lefort, sociétés Lefort Participations et Garnier
 * Industrie.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { SyntheseGroupeSocietes } from "@/components/crm/SyntheseGroupeSocietes";
import type { RacineDetention } from "@/lib/groupe-societes";
import { societeVierge, type SocietePro } from "@/pages/FicheClient";

function societe(surcharge: Record<string, unknown> = {}) {
  return { ...societeVierge(), ...surcharge };
}

/** Le dirigeant seul : une seule racine, comme avant le foyer à deux. */
const LEFORT: RacineDetention = { cle: "personne1", libelle: "Paul LEFORT", foyer: false, rang: 0 };
const racineUnique = () => LEFORT;

const HOLDING = societe({
  nom: "Lefort Participations", forme: "SAS", nature: "holding",
  parts: "100", valorisation: "1200000",
  statutSocialDirigeant: "Assimilé salarié",
  remunerationDirigeant: "60000", dividendesPercus: "25000",
});

describe("La synthèse du groupe se déduit des sociétés", () => {
  it("la holding passe en première ligne, numérotée 1", () => {
    /** Le PDF le demande ainsi, et la numérotation est celle du document :
     *  « Société 2 » y désigne la même entité qu'ici. */
    const fille = societe({ nom: "Garnier Industrie", forme: "SARL", detenuPar: HOLDING.id, parts: "60" });
    render(<SyntheseGroupeSocietes societes={[fille, HOLDING]} racineDe={racineUnique} onChange={vi.fn()} />);

    const lignes = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(lignes[0]).toHaveTextContent("1.");
    expect(lignes[0]).toHaveTextContent("Lefort Participations");
    expect(lignes[1]).toHaveTextContent("2.");
    expect(lignes[1]).toHaveTextContent("Garnier Industrie");
  });

  it("porte les colonnes attendues, la nature en moins : forme, détenue par et %, statut, type de revenu, montant", () => {
    /** PAS DE COLONNE NATURE : elle rappellerait en lecture seule ce que la
     *  carte de la société porte, et rendrait un tiret partout où la nature
     *  n'est pas saisie. La nature continue de décider
     *  de l'ORDRE des lignes (holding en tête), ce que le test voisin
     *  vérifie. */
    render(<SyntheseGroupeSocietes societes={[HOLDING]} racineDe={racineUnique} onChange={vi.fn()} />);
    const entetes = within(screen.getByRole("table")).getAllByRole("columnheader")
      .map((th) => th.textContent);
    expect(entetes).toEqual([
      "Société", "Forme", "Détenue par et %", "Statut social",
      "Type de revenu", "Montant (€/an)", "Dividendes (€/an)",
    ]);
  });

  it("la forme juridique se choisit dans le menu des formes juridiques, « Autre » en dernier", async () => {
    /** Pas de saisie libre suggérée : un menu, et un champ libre derrière
     *  « Autre ». */
    render(
      <SyntheseGroupeSocietes
        societes={[societe({ nom: "Garnier Industrie", forme: "SARL" })]}
        racineDe={racineUnique} onChange={vi.fn()}
      />,
    );
    const champ = screen.getByRole("combobox", { name: "Forme juridique de Garnier Industrie" });
    expect(champ).toHaveTextContent("SARL");
    expect(document.querySelector("datalist")).toBeNull();
    fireEvent.keyDown(champ, { key: "Enter" });
    const options = (await screen.findAllByRole("option")).map((o) => o.textContent);
    expect(options).toContain("Sociétés civiles");
    expect(options.at(-1)).toBe("Autre");
  });

  it("la colonne « Détenue par » nomme la holding, ou la personne physique", () => {
    const fille = societe({ nom: "Garnier Industrie", detenuPar: HOLDING.id });
    render(<SyntheseGroupeSocietes societes={[HOLDING, fille]} racineDe={racineUnique} onChange={vi.fn()} />);
    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Lefort Participations" }))
      .toHaveTextContent("En direct");
    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Garnier Industrie" }))
      .toHaveTextContent("Lefort Participations");
  });

  it("le type de revenu se DÉDUIT du statut, il ne se choisit pas", () => {
    /** « quand le statut est facturation, le champ montant devient un
     *  montant facturé ; quand c'est TNS ou assimilé salarié, c'est une
     *  rémunération ». */
    const tns = societe({ nom: "Garnier Industrie", statutSocialDirigeant: "TNS" });
    const facture = societe({ nom: "Dumont Conseil", statutSocialDirigeant: "Facturation" });
    render(
      <SyntheseGroupeSocietes societes={[HOLDING, tns, facture]} racineDe={racineUnique} onChange={vi.fn()} />,
    );
    const lignes = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(lignes[0]).toHaveTextContent("Salaire de mandataire");
    expect(lignes[1]).toHaveTextContent("Rémunération de gérance");
    expect(lignes[2]).toHaveTextContent("Montant facturé");
  });

  it("un statut LONG d'avant se lit encore, par son début", () => {
    /** Les fiches enregistrées avant ce jour portent « TNS (gérant
     *  majoritaire de SARL/EURL, ...) ». Le menu n'a que les valeurs courtes,
     *  et Radix n'afficherait rien d'une valeur inconnue : on la reconnaît. */
    const ancienne = societe({
      nom: "Garnier Industrie",
      statutSocialDirigeant: "TNS (gérant majoritaire de SARL/EURL, entrepreneur individuel)",
    });
    render(<SyntheseGroupeSocietes societes={[ancienne]} racineDe={racineUnique} onChange={vi.fn()} />);
    expect(screen.getByRole("combobox", { name: "Statut social dans Garnier Industrie" }))
      .toHaveTextContent("TNS");
  });

  it("sous « Aucun », la case du montant se ferme", () => {
    const associe = societe({ nom: "Garnier Industrie", statutSocialDirigeant: "Aucun" });
    render(<SyntheseGroupeSocietes societes={[associe]} racineDe={racineUnique} onChange={vi.fn()} />);
    expect(screen.getByLabelText("Montant perçu de Garnier Industrie")).toBeDisabled();
    // Les dividendes, eux, ne dépendent pas du statut : un associé sans
    // mandat en touche.
    expect(screen.getByLabelText("Dividendes perçus de Garnier Industrie")).toBeEnabled();
  });

  it("sans société, rien ne se dessine", () => {
    const { container } = render(
      <SyntheseGroupeSocietes societes={[]} racineDe={racineUnique} onChange={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("Le tableau ÉCRIT dans la société, ligne par ligne", () => {
  it("le montant saisi sur la ligne de la holding va dans la holding, pas dans la première saisie", () => {
    /** Le piège de l'ordre : la holding est en première LIGNE mais en
     *  seconde POSITION dans la liste saisie. Écrire par le rang de ligne
     *  aurait corrigé Garnier Industrie en croyant corriger la holding. */
    const fille = societe({ nom: "Garnier Industrie" });
    const onChange = vi.fn();
    render(<SyntheseGroupeSocietes societes={[fille, HOLDING]} racineDe={racineUnique} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("Montant perçu de Lefort Participations"), {
      target: { value: "72000" },
    });

    expect(onChange).toHaveBeenCalledTimes(1);
    const [rang, corrigee] = onChange.mock.calls[0];
    expect(rang).toBe(1);
    expect(corrigee.nom).toBe("Lefort Participations");
    expect(corrigee.remunerationDirigeant).toBe("72000");
    // Le reste de la société voyage intact : c'est la MÊME ligne du bilan.
    expect(corrigee.dividendesPercus).toBe("25000");
  });

  it("la forme juridique se corrige depuis le tableau", async () => {
    /** « Tu es TNS ou pas selon que c'est une SARL ou une SAS » : la forme
     *  se lit à côté du statut, et se corrige là où on la lit. */
    const fille = societe({ nom: "Garnier Industrie", forme: "" });
    const onChange = vi.fn();
    render(<SyntheseGroupeSocietes societes={[fille]} racineDe={racineUnique} onChange={onChange} />);

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Forme juridique de Garnier Industrie" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("option", { name: "SARL" }));
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ forme: "SARL" }));
  });

  it("le statut se choisit parmi les quatre de la liste, et s'écrit court", async () => {
    /** Radix ouvre au clavier, jamais sur un `click` synthétique (jsdom n'a
     *  pas de PointerEvent). */
    const fille = societe({ nom: "Garnier Industrie" });
    const onChange = vi.fn();
    render(<SyntheseGroupeSocietes societes={[fille]} racineDe={racineUnique} onChange={onChange} />);

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Statut social dans Garnier Industrie" }), { key: "Enter" });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["TNS", "Assimilé salarié", "Facturation", "Aucun"]);
    fireEvent.keyDown(options[0], { key: "Enter" });

    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ statutSocialDirigeant: "TNS" }));
  });

  it("les dividendes se saisissent depuis le tableau aussi", () => {
    const fille = societe({ nom: "Garnier Industrie" });
    const onChange = vi.fn();
    render(<SyntheseGroupeSocietes societes={[fille]} racineDe={racineUnique} onChange={onChange} />);

    fireEvent.change(screen.getByLabelText("Dividendes perçus de Garnier Industrie"), {
      target: { value: "15000" },
    });
    expect(onChange).toHaveBeenCalledWith(0, expect.objectContaining({ dividendesPercus: "15000" }));
  });
});

/** PAS DE NOTE SOUS LE TABLEAU : ce qu'elle dirait de « En direct » se lit
 *  dans le menu de chaque ligne, qui porte le nom qu'il désigne : c'est ce
 *  que ces deux tests vérifient,
 *  sur le menu seul. */
describe("« En direct » nomme la personne que l'attribution désigne", () => {
  it("une seule racine : son nom, comme avant", () => {
    render(<SyntheseGroupeSocietes societes={[HOLDING]} racineDe={racineUnique} onChange={vi.fn()} />);
    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Lefort Participations" }))
      .toHaveTextContent("En direct (Paul LEFORT)");
  });

  it("deux membres : le menu de chaque ligne nomme SA personne", () => {
    const paul: RacineDetention = { cle: "personne:p1", libelle: "Paul LEFORT", foyer: false, rang: 0 };
    const gisele: RacineDetention = { cle: "personne:p2", libelle: "Gisèle WEBER", foyer: false, rang: 1 };
    const pharma = societe({ nom: "Weber Pharma", attribution: "personne:p2" });
    const racineDe = (s: SocietePro) => (s.attribution === "personne:p2" ? gisele : paul);
    render(
      <SyntheseGroupeSocietes societes={[HOLDING, pharma]} racineDe={racineDe} onChange={vi.fn()} />,
    );
    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Weber Pharma" }))
      .toHaveTextContent("En direct (Gisèle WEBER)");
    expect(screen.getByRole("combobox", { name: "Détenteur 1 de Lefort Participations" }))
      .toHaveTextContent("En direct (Paul LEFORT)");
  });
});
