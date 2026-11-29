/**
 * LE TABLEAU DES OBJECTIFS.
 *
 * Tous les objectifs en colonne, chacun avec son horizon, pour le
 * particulier comme pour la société : il est important d'identifier par
 * objectif quel est l'horizon. Ce qui se vérifie ici : trois colonnes et
 * pas une de plus, l'ajout unitaire comme pour les supports de la fiche
 * société, la ligne libre en fin de menu, et la lecture des DEUX formes
 * stockées.
 *
 * Aucun nom de personne : le tableau ne parle que d'objectifs.
 */
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { TableauObjectifs } from "@/components/commun/TableauObjectifs";
import {
  OBJECTIFS_PERSONNE_PHYSIQUE, montantEnvisageAffiche, objectifVierge, reprendreObjectifs, type LigneObjectif,
} from "@/lib/objectifs";
import { completudeBilan } from "@/lib/completude-bilan";
import { confirmerSuppression } from "./aide-confirmation";

const PROPOSITIONS = [
  "Préparer la retraite", "Constituer un capital", "Transmettre le patrimoine",
];

const ligne = (libelle: string, horizon = "", montant = "", id = ""): LigneObjectif =>
  ({ id, libelle, horizon, montant });

function monter(lignes: LigneObjectif[] = []) {
  const onChange = vi.fn();
  render(
    <TableauObjectifs lignes={lignes} onChange={onChange} propositions={PROPOSITIONS} />,
  );
  return onChange;
}

describe("Le tableau des objectifs", () => {
  const corbeilles = () => screen.queryAllByRole("button", { name: /^Supprimer l'objectif/ });

  it("porte les trois colonnes demandées, plus la priorité, et pas la trésorerie engagée", () => {
    monter([ligne("Préparer la retraite")]);
    const entetes = within(screen.getByRole("table")).getAllByRole("columnheader")
      .map((th) => th.textContent);
    expect(entetes).toEqual(["Priorité", "Objectif", "Horizon de placement", "Montant envisagé", ""]);
  });

  it("`sansMontant` s'en tient à priorité, objectif, horizon ; le montant stocké ne bouge pas", () => {
    const onChange = vi.fn();
    render(
      <TableauObjectifs
        lignes={[{ ...ligne("Diversifier"), montant: "50000" }]} onChange={onChange} propositions={PROPOSITIONS} sansMontant
      />,
    );
    const entetes = within(screen.getByRole("table")).getAllByRole("columnheader").map((th) => th.textContent);
    expect(entetes).toEqual(["Priorité", "Objectif", "Horizon de placement", ""]);
    expect(screen.queryByLabelText(/Montant envisagé pour/)).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("une fiche vierge ne montre aucune ligne, seulement l'état vide ; « Ajouter » est à l'appelant", () => {
    monter();
    expect(screen.queryByRole("button", { name: /Ajouter/ })).toBeNull();
    expect(screen.getByText("Aucun objectif. Ajoutez ceux du client, avec leur horizon.")).toBeInTheDocument();
    expect(corbeilles()).toHaveLength(0);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("deux objectifs à deux horizons font deux lignes indépendantes", () => {
    /** Le critère d'acceptation du ticket : cinq ans pour 50 000 euros,
     *  dix ans pour 100 000 euros. */
    monter([
      ligne("Constituer un capital", "Moyen terme (3-8 ans)", "50000"),
      ligne("Transmettre le patrimoine", "Long terme (> 8 ans)", "100000"),
    ]);
    expect(corbeilles()).toHaveLength(2);
    const montant = (nom: string) =>
      (screen.getByLabelText(`Montant envisagé pour ${nom}`) as HTMLInputElement).value;
    expect(montant("Constituer un capital")).toMatch(/^50.000$/);
    expect(montant("Transmettre le patrimoine")).toMatch(/^100.000$/);
  });

  it("une saisie de montant ne touche que sa ligne", () => {
    const onChange = monter([
      ligne("Constituer un capital", "Moyen terme (3-8 ans)", "50000"),
      ligne("Transmettre le patrimoine", "Long terme (> 8 ans)"),
    ]);
    fireEvent.change(screen.getByLabelText("Montant envisagé pour Transmettre le patrimoine"), {
      target: { value: "100000" },
    });
    expect(onChange).toHaveBeenCalledWith([
      ligne("Constituer un capital", "Moyen terme (3-8 ans)", "50000"),
      ligne("Transmettre le patrimoine", "Long terme (> 8 ans)", "100000"),
    ]);
  });

  it("la corbeille est grise et confirme ; « Annuler » ne retire rien", () => {
    const onChange = monter([ligne("Constituer un capital")]);
    const corbeille = screen.getByRole("button", { name: "Supprimer l'objectif Constituer un capital" });
    expect(corbeille.className).not.toMatch(/destructive|red-/);
    fireEvent.click(corbeille);
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Supprimer cet objectif ?");
    confirmerSuppression("Annuler");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("objectif et horizon vides, sans texte de remplacement, ni en liste ni hors liste", () => {
    monter([ligne("")]);
    expect(screen.getByRole("combobox", { name: "Objectif 1" }).textContent).toBe("");
    expect(screen.getByRole("combobox", { name: /^Horizon de/ }).textContent).toBe("");
  });

  it("la case d'un objectif hors liste est vierge, sans texte grisé", () => {
    monter([ligne("Autre")]);
    expect(screen.getByLabelText("Objectif 1")).not.toHaveAttribute("placeholder");
  });

  it("la corbeille retire la ligne, les autres restent", () => {
    const onChange = monter([
      ligne("Constituer un capital", "Moyen terme (3-8 ans)", "50000"),
      ligne("Transmettre le patrimoine", "Long terme (> 8 ans)", "100000"),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer l'objectif Constituer un capital" }));
    confirmerSuppression();
    expect(onChange).toHaveBeenCalledWith([
      ligne("Transmettre le patrimoine", "Long terme (> 8 ans)", "100000"),
    ]);
  });

  it("un libellé hors liste se saisit librement, et la liste se retrouve", () => {
    /** « Autre » en fin de menu pose le mot dans la case ; le conseiller
     *  écrit par-dessus, et le bouton d'à côté rend la liste. */
    const onChange = monter([ligne("Autre")]);
    const libre = screen.getByLabelText("Objectif 1") as HTMLInputElement;
    expect(libre.tagName).toBe("INPUT");
    fireEvent.change(libre, { target: { value: "Acquérir les murs du cabinet" } });
    expect(onChange).toHaveBeenCalledWith([ligne("Acquérir les murs du cabinet")]);

    onChange.mockClear();
    fireEvent.click(screen.getByRole("button", { name: /^Choisir Autre dans la liste$/ }));
    expect(onChange).toHaveBeenCalledWith([ligne("")]);
  });

  it("le défilement horizontal ne rogne pas l'anneau de focus", () => {
    /** L'anneau de focus déborde de 4 px du champ (2 px d'écart, 2 px de
     *  trait). La première colonne commence au bord du conteneur
     *  `overflow-x-auto` : sans marge, son trait GAUCHE est coupé et
     *  l'encadré doré paraît ouvert, par exemple sur l'onglet
     *  Objectifs). `px-1 -mx-1` rend la place sans déplacer le tableau. */
    monter([ligne("Préparer la retraite")]);
    const conteneur = screen.getByRole("table").parentElement!;
    expect(conteneur).toHaveClass("overflow-x-auto", "px-1", "-mx-1");
  });

  it("un libellé de la liste reste au menu", () => {
    monter([ligne("Préparer la retraite")]);
    // Un Select Radix rend un bouton, pas un champ de saisie.
    expect((screen.getByLabelText("Objectif 1") as HTMLElement).tagName).toBe("BUTTON");
  });
});

describe("Ce qui a été saisi reste visible", () => {
  it("un horizon hors liste figure au menu au lieu de disparaître", () => {
    /** La fiche société saisissait son horizon en TEXTE LIBRE avant ce tableau.
     *  Radix ne rend rien d'une valeur qu'il ne connaît pas : la case
     *  aurait paru vide alors que « 10 ans » est stocké, et la première
     *  correction l'aurait écrasé sans que personne le voie. */
    monter([ligne("Constituer un capital", "10 ans")]);
    expect(screen.getByLabelText("Horizon de Constituer un capital"))
      .toHaveTextContent("10 ans");
  });

  it("une ligne posée mais vide n'est pas du bruit : elle s'affiche", () => {
    /** Le bouton « + » pose `{"", "", ""}`. Un écran qui reconvertit à
     *  chaque rendu (l'atelier du bilan) doit la retrouver, sinon le bouton
     *  paraît mort. Elle est épurée à l'ÉCRITURE, par le serveur. */
    const vierge = objectifVierge();
    expect(reprendreObjectifs([vierge])).toEqual([vierge]);
    expect(reprendreObjectifs([{ montant: "50000" }])).toEqual([ligne("", "", "50000", "legacy:0")]);
  });
});

describe("Les deux formes stockées se lisent", () => {
  it("la liste de libellés des fiches d'avant", () => {
    expect(reprendreObjectifs(["Préparer la retraite", "Réduire la fiscalité"])).toEqual([
      ligne("Préparer la retraite", "", "", "legacy:0"), ligne("Réduire la fiscalité", "", "", "legacy:1"),
    ]);
  });

  it("la liste de lignes que l'écran écrit depuis", () => {
    expect(reprendreObjectifs([
      { libelle: "Constituer un capital", horizon: "5 ans", montant: "50000" },
    ])).toEqual([ligne("Constituer un capital", "5 ans", "50000", "legacy:0")]);
  });

  it("les deux mélangées, ce que laisse une analyse de rendez-vous", () => {
    expect(reprendreObjectifs([
      "Préparer la retraite",
      { libelle: "Constituer un capital", horizon: "", montant: "" },
    ])).toEqual([ligne("Préparer la retraite", "", "", "legacy:0"), ligne("Constituer un capital", "", "", "legacy:1")]);
  });

  it("ce qu'un écran ne saurait pas montrer tombe", () => {
    expect(reprendreObjectifs(["  ", null, 42, {}, { nom: "x" }])).toEqual([]);
    expect(reprendreObjectifs(undefined)).toEqual([]);
    expect(reprendreObjectifs("retraite")).toEqual([]);
  });
});

describe("Le montant envisagé", () => {
  it("ne garde pas de signe moins : « -20 000 » s'imprimait tel quel au bilan", () => {
    const onChange = monter([ligne("Préparer la retraite")]);
    fireEvent.change(
      screen.getByLabelText("Montant envisagé pour Préparer la retraite"),
      { target: { value: "-20000" } },
    );
    expect(onChange).toHaveBeenLastCalledWith([
      expect.objectContaining({ libelle: "Préparer la retraite", montant: "20000" }),
    ]);
  });
});

describe("Les noms accessibles d'une ligne neuve", () => {
  it("disent « l'objectif 1 », jamais « Horizon de Objectif 1 »", () => {
    monter([ligne("")]);
    expect(screen.getByLabelText("Horizon de l'objectif 1")).toBeTruthy();
    expect(screen.getByLabelText("Montant envisagé pour l'objectif 1")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Supprimer l'objectif 1" })).toBeTruthy();
  });
});

describe("le montant envisagé selon l'objectif", () => {
  const monterPP = (lignes: LigneObjectif[]) => {
    const onChange = vi.fn();
    render(<TableauObjectifs lignes={lignes} onChange={onChange} propositions={OBJECTIFS_PERSONNE_PHYSIQUE} />);
    return onChange;
  };

  it("affiché pour capital, projet, résidence et immobilier locatif ; masqué pour fiscalité, famille, transmission, diversification", () => {
    monterPP([
      "Faire fructifier un capital", "Financer un projet", "Acquérir sa résidence principale ou secondaire",
      "Investir dans l'immobilier locatif", "Réduire sa fiscalité", "Protéger sa famille",
      "Préparer la transmission de son patrimoine", "Diversifier son patrimoine",
    ].map((l) => ligne(l)));
    for (const avec of ["Faire fructifier un capital", "Financer un projet", "Acquérir sa résidence principale ou secondaire", "Investir dans l'immobilier locatif"]) {
      expect(screen.getByLabelText(`Montant envisagé pour ${avec}`)).toBeTruthy();
    }
    for (const sans of ["Réduire sa fiscalité", "Protéger sa famille", "Préparer la transmission de son patrimoine", "Diversifier son patrimoine"]) {
      expect(screen.queryByLabelText(`Montant envisagé pour ${sans}`)).toBeNull();
    }
  });

  it("préparer sa retraite : un revenu complémentaire en €/mois", () => {
    const onChange = monterPP([ligne("Préparer sa retraite")]);
    const champ = screen.getByLabelText("Revenu complémentaire visé (€/mois) pour Préparer sa retraite");
    expect(screen.getByText("€/mois")).toBeTruthy();
    fireEvent.change(champ, { target: { value: "1500" } });
    expect(onChange).toHaveBeenCalledWith([expect.objectContaining({ libelle: "Préparer sa retraite", montant: expect.stringMatching(/^1\s?500$/) })]);
  });

  it("un montant déjà saisi sur un objectif devenu « sans montant » reste affiché et stocké", () => {
    expect(montantEnvisageAffiche({ libelle: "Réduire sa fiscalité", montant: "20 000" })).toBe(true);
    monterPP([ligne("Réduire sa fiscalité", "", "20 000")]);
    expect((screen.getByLabelText("Montant envisagé pour Réduire sa fiscalité") as HTMLInputElement).value).toMatch(/20\s?000/);
  });

  it("le montant ne compte pas dans la complétude : un objectif sans montant suffit", () => {
    const sansMontant = completudeBilan({
      personne: {}, adresse: {}, situationMatrimoniale: "", nbBiens: 0, nbPlacementsInvestis: 0, nbEpargneRetraite: 0,
      nbSocietes: 0, tmi: "", impotRevenu: "", capaciteEpargne: true, nbObjectifs: 1, blocsSansObjet: [],
    });
    expect(sansMontant.parSection.objectifs).toBe(100);
  });
});

/** Un tableau qui se tient à jour lui-même, comme la fiche : `onChange` est espionné. */
function monterAvecEtat(depart: LigneObjectif[], propositions: readonly string[] = OBJECTIFS_PERSONNE_PHYSIQUE) {
  const onChange = vi.fn();
  function Hote() {
    const [lignes, setLignes] = useState(depart);
    return <TableauObjectifs lignes={lignes} onChange={(suite) => { onChange(suite); setLignes(suite); }} propositions={propositions} sansMontant />;
  }
  render(<Hote />);
  return onChange;
}

const choisirDansLeMenu = (nom: string, option: string) => {
  fireEvent.keyDown(screen.getByRole("combobox", { name: nom }), { key: "ArrowDown" });
  fireEvent.click(screen.getByRole("option", { name: option }));
};

describe("l'ordre par la poignée seulement", () => {
  it("plus de flèches haut et bas", () => {
    monter([ligne("Préparer la retraite"), ligne("Constituer un capital")]);
    expect(screen.queryByRole("button", { name: /^Monter / })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Descendre / })).toBeNull();
    expect(screen.getByTestId("poignee-1")).toBeTruthy();
  });

  it("glisser la deuxième ligne par sa poignée sur la première : elle passe en priorité 1", () => {
    const onChange = monterAvecEtat([ligne("Préparer sa retraite", "", "", "a"), ligne("Financer un projet", "", "", "b")]);
    const rangees = () => screen.getAllByRole("row").slice(1);
    fireEvent.pointerDown(screen.getByTestId("poignee-2"));
    expect(rangees()[1]).toHaveAttribute("draggable", "true");
    fireEvent.dragStart(rangees()[1]);
    fireEvent.dragOver(rangees()[0]);
    fireEvent.drop(rangees()[0]);
    expect(onChange).toHaveBeenLastCalledWith([
      expect.objectContaining({ id: "b" }), expect.objectContaining({ id: "a" }),
    ]);
    // Le numéro suit le rang, sans autre geste : la ligne glissée est la 1.
    expect(screen.getByLabelText("Objectif 1")).toHaveTextContent("Financer un projet");
  });

  it("hors de la poignée, une ligne ne se glisse pas : ses champs restent sélectionnables", () => {
    monter([ligne("Préparer la retraite")]);
    expect(screen.getAllByRole("row")[1]).toHaveAttribute("draggable", "false");
  });

  it("un texte glissé depuis un champ ne réordonne pas les lignes", () => {
    const onChange = monterAvecEtat([ligne("Financer un projet", "", "", "a"), ligne("Préparer sa retraite", "", "", "b")]);
    const rangees = () => screen.getAllByRole("row").slice(1);
    fireEvent.dragStart(screen.getByRole("textbox", { name: "Précision de Financer un projet" }));
    fireEvent.dragOver(rangees()[1]);
    fireEvent.drop(rangees()[1]);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("poignée saisie puis relâchée ailleurs sans glisser : la ligne redevient fixe", () => {
    monterAvecEtat([ligne("Préparer sa retraite", "", "", "a")]);
    fireEvent.pointerDown(screen.getByTestId("poignee-1"));
    expect(screen.getAllByRole("row")[1]).toHaveAttribute("draggable", "true");
    fireEvent.pointerUp(document.body);
    expect(screen.getAllByRole("row")[1]).toHaveAttribute("draggable", "false");
  });
});

describe("« Autre » ouvre un champ libre vierge", () => {
  it("choisi dans le menu, il ouvre une case vide, prête à la saisie", () => {
    const onChange = monterAvecEtat([ligne("", "", "", "a")]);
    choisirDansLeMenu("Objectif 1", "Autre");
    expect(onChange).toHaveBeenLastCalledWith([expect.objectContaining({ libelle: "" })]);
    const libre = screen.getByRole("textbox", { name: "Objectif 1" }) as HTMLInputElement;
    expect(libre.value).toBe("");
    expect(document.activeElement).toBe(libre);
    fireEvent.change(libre, { target: { value: "Transmettre la maison de famille" } });
    expect(onChange).toHaveBeenLastCalledWith([expect.objectContaining({ libelle: "Transmettre la maison de famille" })]);
    // La saisie libre ne retombe pas dans le menu en passant par une case vide.
    fireEvent.change(libre, { target: { value: "" } });
    expect(screen.getByRole("textbox", { name: "Objectif 1" })).toBeTruthy();
  });

  it("un libellé libre d'avant, vidé pour être réécrit, reste une case libre", () => {
    monterAvecEtat([ligne("Acquérir les murs du cabinet", "", "", "a")]);
    fireEvent.change(screen.getByRole("textbox", { name: "Objectif 1" }), { target: { value: "" } });
    expect(screen.getByRole("textbox", { name: "Objectif 1" })).toBeTruthy();
  });

  it("le bouton d'à côté rend la liste", () => {
    monterAvecEtat([ligne("", "", "", "a")]);
    choisirDansLeMenu("Objectif 1", "Autre");
    fireEvent.click(screen.getByRole("button", { name: "Choisir Objectif 1 dans la liste" }));
    expect(screen.getByRole("combobox", { name: "Objectif 1" })).toBeTruthy();
  });
});

describe("la précision sous un projet ou une résidence", () => {
  it("un champ facultatif d'une ligne sous les deux objectifs, et eux seuls", () => {
    monterAvecEtat([
      ligne("Financer un projet", "", "", "a"),
      ligne("Acquérir sa résidence principale ou secondaire", "", "", "b"),
      ligne("Préparer sa retraite", "", "", "c"),
    ]);
    expect(screen.getByRole("textbox", { name: "Précision de Financer un projet" })).toHaveAttribute("placeholder", "Précision (facultatif)");
    expect(screen.getByRole("textbox", { name: "Précision de Acquérir sa résidence principale ou secondaire" })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Précision de Préparer sa retraite" })).toBeNull();
  });

  it("se saisit dans la ligne, et se lit au rechargement", () => {
    const onChange = monterAvecEtat([ligne("Financer un projet", "", "", "a")]);
    fireEvent.change(screen.getByRole("textbox", { name: "Précision de Financer un projet" }), { target: { value: "Études des enfants" } });
    expect(onChange).toHaveBeenLastCalledWith([expect.objectContaining({ libelle: "Financer un projet", precision: "Études des enfants" })]);
    expect(reprendreObjectifs([{ id: "a", libelle: "Financer un projet", horizon: "", montant: "", precision: "Études des enfants" }]))
      .toEqual([{ id: "a", libelle: "Financer un projet", horizon: "", montant: "", precision: "Études des enfants" }]);
  });

  it("passer d'un objectif à précision à l'autre la vide aussi", () => {
    const onChange = monterAvecEtat([{ ...ligne("Acquérir sa résidence principale ou secondaire", "", "", "a"), precision: "Achat RP à Tours" }]);
    choisirDansLeMenu("Objectif 1", "Financer un projet");
    expect(onChange.mock.lastCall?.[0][0]).not.toHaveProperty("precision");
    expect(screen.getByRole("textbox", { name: "Précision de Financer un projet" })).toHaveValue("");
  });

  it("une ligne d'avant n'en reçoit pas ; un objectif qui n'en a pas la perd", () => {
    expect(reprendreObjectifs([{ id: "a", libelle: "Financer un projet", horizon: "", montant: "" }])[0]).not.toHaveProperty("precision");
    const onChange = monterAvecEtat([{ ...ligne("Financer un projet", "", "", "a"), precision: "Études des enfants" }]);
    choisirDansLeMenu("Objectif 1", "Préparer sa retraite");
    expect(onChange.mock.lastCall?.[0][0]).not.toHaveProperty("precision");
  });
});
