/**
 * La case d'un montant du bilan (`commun/ChampMontant`).
 *
 * Une case de saisie qui rendrait la frappe brute (« 500000 ») serait seule
 * du produit à ne pas grouper les milliers, alors que la
 * tuile juste au-dessus affiche « 576K€ » et les totaux « 500 000 € ». Un
 * montant collé se compte, il ne se lit pas.
 *
 * Ce que la case promet, une fois pour les écrans qui la portent : elle MONTRE
 * le montant groupé, elle STOCKE des chiffres nus, et elle laisse le curseur
 * là où le conseiller l'a mis.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import ChampMontant, {
  ChampMontantNombre,
  frappeMontant,
  uniteDuLibelle,
} from "@/components/commun/ChampMontant";

/** Le séparateur écrit par le produit : l'insécable étroit d'`Intl`. */
const FINE = "\u202f";

/** La case telle que ses appelants l'utilisent : contrôlée par le parent. */
function CasePilotee({ initial = "" }: { initial?: string }) {
  const [montant, setMontant] = useState(initial);
  return (
    <>
      <ChampMontant
        value={montant}
        onChange={setMontant}
        aria-label="Valeur estimée"
      />
      <span data-testid="stocke">{montant}</span>
    </>
  );
}

const champ = () => screen.getByLabelText("Valeur estimée") as HTMLInputElement;
const stocke = () => screen.getByTestId("stocke").textContent;

describe("case de montant", () => {
  it("montre le montant groupé par milliers", () => {
    render(<CasePilotee initial="500000" />);
    expect(champ().value).toBe(`500${FINE}000`);
  });

  it("stocke des chiffres nus : l'espace ne va jamais en base", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "500000" } });
    expect(stocke()).toBe("500000");
    expect(champ().value).toBe(`500${FINE}000`);
  });

  it("normalise un montant collé avec ses espaces", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "1 234 567" } });
    expect(stocke()).toBe("1234567");
    expect(champ().value).toBe(`1${FINE}234${FINE}567`);
  });

  it("laisse passer une saisie qui n'est pas un nombre, sans la réécrire", () => {
    // Le conseiller note « à confirmer » dans une case : on ne lui mange pas
    // sa frappe pour la seule raison qu'on ne sait pas la grouper.
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "à confirmer" } });
    expect(stocke()).toBe("à confirmer");
    expect(champ().value).toBe("à confirmer");
  });

  it("laisse le curseur après la frappe, pas avant le séparateur ajouté", () => {
    render(<CasePilotee initial="500" />);
    fireEvent.change(champ(), { target: { value: "5000" } });
    // « 5 000 » : quatre chiffres tapés, curseur après le quatrième.
    expect(champ().value).toBe(`5${FINE}000`);
    expect(champ().selectionStart).toBe(5);
  });

  it("se vide quand on l'efface", () => {
    render(<CasePilotee initial="500000" />);
    fireEvent.change(champ(), { target: { value: "" } });
    expect(stocke()).toBe("");
    expect(champ().value).toBe("");
  });
});

/** Le calcul d'une frappe, isolé : le curseur au milieu d'un montant ne se
 *  simule pas fidèlement avec `fireEvent` (jsdom le repousse en fin de case à
 *  chaque écriture de `value`), et c'est justement là que les cases groupées
 *  se cassent d'habitude. */
describe("frappeMontant", () => {
  it("compte les caractères significatifs avant le curseur", () => {
    // Un « 9 » inséré derrière le premier chiffre de « 1 234 567 » : deux
    // chiffres avant le curseur, le séparateur ne compte pas.
    expect(frappeMontant(`19${FINE}234${FINE}567`, 2, "1234567")).toEqual({
      valeur: "19234567",
      avant: 2,
    });
  });

  it("un retour arrière sur un séparateur efface le chiffre d'avant", () => {
    // « 1 |250 », retour arrière : la touche a mangé l'espace, pas un chiffre.
    // Sans cette règle le regroupement le réécrit aussitôt, et la touche
    // paraît morte sous le doigt.
    expect(frappeMontant("1250", 1, "1250")).toEqual({ valeur: "250", avant: 0 });
  });

  it("la touche Suppr sur un séparateur efface le chiffre d'APRÈS", () => {
    // « 1|<espace>250 », touche Suppr : la touche a mangé l'espace, et c'est
    // le 2 qu'elle visait, pas le 1 (les deux touches produisent la même
    // frappe et visent deux chiffres opposés).
    expect(frappeMontant("1250", 1, "1250", "apres")).toEqual({
      valeur: "150",
      avant: 1,
    });
  });

  it("une frappe ordinaire n'efface rien de plus", () => {
    expect(frappeMontant(`1${FINE}350`, 3, "1250")).toEqual({
      valeur: "1350",
      avant: 2,
    });
  });

  it("une suppression franche passe telle quelle", () => {
    expect(frappeMontant(`1${FINE}25`, 4, "1250")).toEqual({
      valeur: "125",
      avant: 3,
    });
  });

  it("une saisie libre est rendue mot pour mot", () => {
    expect(frappeMontant("à confirmer", 11, "")).toEqual({
      valeur: "à confirmer",
      avant: 10,
    });
  });
});

/** La variante des écrans qui comptent en nombres (affaires, business
 *  potentiel, signature) : mêmes promesses, un nombre au parent. */
function CaseNombrePilotee({ initial = 0 }: { initial?: number }) {
  const [montant, setMontant] = useState(initial);
  return (
    <>
      <ChampMontantNombre
        value={montant}
        onChange={setMontant}
        aria-label="Prime unique"
      />
      <span data-testid="nombre">{String(montant)}</span>
    </>
  );
}

const caseNombre = () => screen.getByLabelText("Prime unique") as HTMLInputElement;

describe("case de montant en nombre", () => {
  it("montre le nombre groupé et rend un nombre au parent", () => {
    render(<CaseNombrePilotee initial={250000} />);
    expect(caseNombre().value).toBe(`250${FINE}000`);
    fireEvent.change(caseNombre(), { target: { value: "300000" } });
    expect(screen.getByTestId("nombre").textContent).toBe("300000");
    expect(caseNombre().value).toBe(`300${FINE}000`);
  });

  it("montre une case vide à zéro, comme les écrans le faisaient", () => {
    render(<CaseNombrePilotee />);
    expect(caseNombre().value).toBe("");
  });

  it("accepte la virgule du clavier français, refusée par le champ numérique", () => {
    render(<CaseNombrePilotee />);
    fireEvent.change(caseNombre(), { target: { value: "1250," } });
    // La frappe reste lisible tant qu'on édite ; le parent a déjà le nombre.
    expect(caseNombre().value).toBe(`1${FINE}250,`);
    expect(screen.getByTestId("nombre").textContent).toBe("1250");
    fireEvent.change(caseNombre(), { target: { value: "1250,5" } });
    expect(screen.getByTestId("nombre").textContent).toBe("1250.5");
  });

  it("rend les centimes à la française une fois la frappe finie", () => {
    render(<CaseNombrePilotee />);
    fireEvent.change(caseNombre(), { target: { value: "150000,5" } });
    fireEvent.blur(caseNombre());
    expect(caseNombre().value).toBe(`150${FINE}000,5`);
  });

  it("une case vidée vaut zéro, jamais NaN", () => {
    render(<CaseNombrePilotee initial={1000} />);
    fireEvent.change(caseNombre(), { target: { value: "" } });
    expect(screen.getByTestId("nombre").textContent).toBe("0");
  });
});

/** La frappe touche par touche : chaque préfixe est une valeur du champ. */
function taper(element: HTMLElement, texte: string) {
  for (let i = 1; i <= texte.length; i += 1) {
    fireEvent.change(element, { target: { value: texte.slice(0, i) } });
  }
}

/**
 * « 1.234,56 », le point des milliers d'une habitude française courante, ne
 * doit pas devenir 1,23 € sans un mot (le point lu comme la décimale, et la
 * suite perdue à l'arrondi). Jamais une division
 * silencieuse par mille : le point suivi de trois chiffres groupe des milliers,
 * et ce qui reste ambigu se dit sous la case.
 */
describe("le point des milliers", () => {
  it("lit « 1.234,56 » tapé touche par touche comme 1 234,56", () => {
    render(<CasePilotee />);
    taper(champ(), "1.234,56");
    expect(stocke()).toBe("1234,56");
    expect(champ().value).toBe(`1${FINE}234,56`);
  });

  it("lit un montant collé à points de milliers", () => {
    render(<CasePilotee />);
    fireEvent.change(champ(), { target: { value: "1.234.567,89" } });
    expect(stocke()).toBe("1234567,89");
  });

  it("rend le nombre juste au parent", () => {
    render(<CaseNombrePilotee />);
    taper(caseNombre(), "1.234,56");
    expect(screen.getByTestId("nombre").textContent).toBe("1234.56");
    fireEvent.blur(caseNombre());
    expect(caseNombre().value).toBe(`1${FINE}234,56`);
  });

  it("garde le point décimal d'un montant à un ou deux décimales", () => {
    render(<CaseNombrePilotee />);
    taper(caseNombre(), "12.5");
    expect(screen.getByTestId("nombre").textContent).toBe("12.5");
  });

  it("dit l'ambiguïté d'une virgule suivie de trois chiffres, sans deviner", () => {
    render(<CaseNombrePilotee />);
    taper(caseNombre(), "1,234");
    expect(caseNombre()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/Montant ambigu/)).toBeInTheDocument();
    // Ni 1,23 ni 1 234 : le parent n'a pas de montant tant que la case ne se
    // lit pas.
    expect(screen.getByTestId("nombre").textContent).toBe("0");
    // Ni effacée ni tue en quittant la case : sans quoi la frappe et son
    // motif disparaîtraient, refus muet.
    fireEvent.blur(caseNombre());
    expect(caseNombre().value).toBe("1,234");
    expect(screen.getByText(/Montant ambigu/)).toBeInTheDocument();
  });

  // « 1,234,567 » se lit 1 234 567 partout, la case comprise.
  it("lit des milliers à virgules répétées sans les dire ambigus", () => {
    render(<CaseNombrePilotee />);
    fireEvent.change(caseNombre(), { target: { value: "1,234,567" } });
    expect(screen.queryByText(/Montant ambigu/)).toBeNull();
    expect(screen.getByTestId("nombre").textContent).toBe("1234567");
  });

  it("ne dit rien d'un montant lisible", () => {
    render(<CaseNombrePilotee />);
    taper(caseNombre(), "150000,50");
    expect(caseNombre()).not.toHaveAttribute("aria-invalid");
    expect(screen.queryByText(/Montant ambigu/)).toBeNull();
    expect(screen.getByTestId("nombre").textContent).toBe("150000.5");
  });
});

describe("l'unité écrite dans la case", () => {
  const rien = () => {};

  it("écrit « € » à droite de la case, hors de la valeur stockée", () => {
    const { container } = render(<ChampMontant aria-label="Montant" value="217080" onChange={rien} />);
    const case_ = screen.getByLabelText("Montant") as HTMLInputElement;
    expect(case_.value).toBe(`217${FINE}080`);
    expect(container.textContent).toContain("€");
    expect(case_.className).toContain("pr-7");
  });

  it("garde le € quand la case est vide, et n'en écrit pas un second dans l'indication", () => {
    render(<ChampMontant aria-label="Montant" value="" onChange={rien} placeholder="€" />);
    expect(screen.getByLabelText("Montant")).toHaveAttribute("placeholder", "");
    expect(screen.getByText("€")).toBeInTheDocument();
  });

  it("retire le € d'une valeur proposée en grisé, déjà dit par l'unité", () => {
    render(<ChampMontant aria-label="Impôt" value="" onChange={rien} placeholder={`4${FINE}200 €`} />);
    expect(screen.getByLabelText("Impôt")).toHaveAttribute("placeholder", `4${FINE}200`);
  });

  it("fait d'un placeholder « €/mois » l'unité de la case", () => {
    render(<ChampMontant aria-label="Versement" value="300" onChange={rien} placeholder="€/mois" />);
    expect(screen.getByText("€/mois")).toBeInTheDocument();
    expect(screen.getByLabelText("Versement")).toHaveAttribute("placeholder", "");
  });

  it("porte la largeur de l'appelant sur le cadre, pour que le € colle à la case", () => {
    render(<ChampMontant aria-label="Montant" value="" onChange={rien} className="h-8 w-24 text-sm" />);
    const case_ = screen.getByLabelText("Montant");
    expect(case_.parentElement?.className).toContain("w-24");
    expect(case_.className).not.toContain("w-24");
    expect(case_.className).toContain("h-8");
  });

  it("lit la période d'un libellé, pour que la case dise la même", () => {
    expect(uniteDuLibelle("Charges déductibles (€/an)")).toBe("€/an");
    expect(uniteDuLibelle("Montant des versements (€/mois)")).toBe("€/mois");
    expect(uniteDuLibelle("Trésorerie totale (€)")).toBeUndefined();
    expect(uniteDuLibelle("Valeur")).toBeUndefined();
  });

  it("n'écrit rien quand l'appelant porte l'unité lui-même", () => {
    const { container } = render(<ChampMontant aria-label="Montant" value="5" onChange={rien} unite={null} />);
    expect(container.textContent).not.toContain("€");
  });
});
