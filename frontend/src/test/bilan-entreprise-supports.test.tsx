/**
 * Blocs 04 et 05 de la fiche société : LES LIGNES S'AJOUTENT UNE PAR UNE
 * (trésorerie et dettes).
 *
 * Au lieu d'afficher toute la liste des lignes possibles, le CGP ajoute les
 * supports un par un, avec un « + » : pas de trous, et pas de lignes vides
 * dans l'export PDF. Ce qui se vérifie ici : une fiche vierge ne montre AUCUNE
 * ligne, le bouton « + » en pose une, la corbeille la retire, et trois
 * lignes saisies font exactement trois lignes. La reprise des grilles
 * anciennes (sept supports, neuf concours) se tient dans `reprendreDonnees`,
 * testée en bas.
 *
 * Aucun nom de personne : la carte ne parle que de comptes et de banques
 * fictives.
 */
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { BilanEntreprise } from "@/components/societe/BilanEntreprise";
import { euros } from "@/lib/formats";
import {
  donneesVierges, reprendreDonnees, type DonneesSociete, type LigneDette,
  type LigneTresorerie,
} from "@/components/societe/donnees";
import { confirmerSuppression } from "./aide-confirmation";

/** Un paragraphe au texte exact, espaces insécables compris. */
const texteExact = (texte: string) =>
  screen.getByText((_, element) => element?.tagName === "P" && element.textContent === texte);

const ligne = (support: string, montant = "", etablissement = ""): LigneTresorerie => ({
  support, etablissement, montant, rendement: "", echeance: "",
});
const dette = (concours: string, crd = "", etablissement = ""): LigneDette => ({
  concours, etablissement, crd, taux: "", echeance: "", mensualite: "",
});

function monter(tresorerie: LigneTresorerie[] = [], dettes: LigneDette[] = []) {
  const poser = vi.fn();
  const donnees: DonneesSociete = { ...donneesVierges(), tresorerie, dettes };
  // Sans `exercices` : la carte du bloc 02 ne s'affiche pas, ces tests ne
  // parlent que des blocs 04 et 05.
  render(<BilanEntreprise donnees={donnees} poser={poser} />);
  return poser;
}

/** LES DEUX BOUTONS DISENT « Ajouter » TOUT COURT : chacun est sur la ligne
 *  du titre de sa carte, qui porte déjà l'objet (« Trésorerie et capacité
 *  de placement », « Dettes financières et engagements »). Ils se cherchent
 *  DANS LEUR CARTE, ce qui
 *  est le critère lui-même : le titre au-dessus du bouton le désambiguïse.
 *  `name` en chaîne compare le nom accessible ENTIER (pas de `exact` sur
 *  `ByRole`), donc « Ajouter » ne ramasse rien d'autre. */
const boutonAjouter = (titre: string) => {
  const carte = screen.getByText(titre).closest(".marque-card") as HTMLElement;
  return within(carte).getByRole("button", { name: "Ajouter" });
};
const ajouterSupport = () => boutonAjouter("Trésorerie et capacité de placement");
const ajouterDette = () => boutonAjouter("Dettes financières et engagements");

describe("Les supports de trésorerie, par ajout unitaire", () => {
  /** Les lignes du bloc 04, reconnues à leur corbeille : le tableau des
   *  dettes, juste en dessous, a ses propres lignes. */
  const lignesSupports = () => screen.queryAllByRole("button", { name: /^Supprimer le support/ });

  it("une fiche vierge ne montre aucune ligne, seulement le bouton", () => {
    monter();
    expect(ajouterSupport()).toBeTruthy();
    expect(lignesSupports()).toHaveLength(0);
    expect(screen.queryByLabelText(/^Support 1$/)).toBeNull();
    expect(screen.getByText("Aucun support.")).toBeTruthy();
  });

  it("le bouton « + » pose UNE ligne vierge, sans support choisi d'avance", () => {
    const poser = monter();
    fireEvent.click(ajouterSupport());
    expect(poser).toHaveBeenCalledWith("tresorerie", [
      { support: "", etablissement: "", montant: "", rendement: "", echeance: "" },
    ]);
  });

  it("trois supports saisis font trois lignes, et pas une de plus", () => {
    monter([
      ligne("Compte courant bancaire", "120000", "Banque Exemple"),
      ligne("Compte à terme / DAT", "250000", "Banque Exemple"),
      ligne("Compte-titres", "80000", "Courtier Exemple"),
    ]);
    expect(lignesSupports()).toHaveLength(3);
    expect(screen.queryByLabelText(/^Support 4$/)).toBeNull();
    // Groupé par milliers à l'affichage (`ChampMontant`), quel que soit l'espace.
    expect((screen.getByLabelText("Montant Compte-titres") as HTMLInputElement).value).toMatch(/^80.000$/);
    // Un seul total : le champ « Trésorerie totale » ;
    // vide, la somme des lignes se dit dessous, plus en en-tête.
    expect(texteExact(`Somme des supports : ${euros(450000)}`)).toBeTruthy();
    expect(screen.getAllByText(new RegExp(euros(450000).replace(/\s/g, "\\s")))).toHaveLength(1);
  });

  it("la corbeille retire la ligne, les autres restent", () => {
    const poser = monter([
      ligne("Compte courant bancaire", "120000"),
      ligne("Compte à terme / DAT", "250000"),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer le support Compte courant bancaire" }));
    confirmerSuppression();
    expect(poser).toHaveBeenCalledWith("tresorerie", [ligne("Compte à terme / DAT", "250000")]);
  });

  /* LA CORBEILLE SE RATTRAPE : la ligne retirée
     revient à son rang, dans une carte qui vit vraiment (hôte à état), et
     l'offre disparaît une fois prise. */
  it("« Annuler » remet la ligne supprimée à son rang", () => {
    function Hote() {
      const [donnees, setDonnees] = useState<DonneesSociete>({
        ...donneesVierges(),
        tresorerie: [ligne("Compte courant bancaire", "120000"), ligne("Compte à terme / DAT", "250000")],
      });
      return (
        <BilanEntreprise
          donnees={donnees}
          poser={(cle, valeur) => setDonnees((d) => ({ ...d, [cle]: valeur }))}
        />
      );
    }
    render(<Hote />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer le support Compte courant bancaire" }));
    confirmerSuppression();
    expect(lignesSupports()).toHaveLength(1);
    expect(screen.getByText("Support supprimé.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(lignesSupports()).toHaveLength(2);
    expect(lignesSupports()[0].getAttribute("aria-label")).toBe("Supprimer le support Compte courant bancaire");
    expect(screen.queryByText("Support supprimé.")).toBeNull();
  });

  it("une saisie ne touche que sa ligne", () => {
    const poser = monter([
      ligne("Compte courant bancaire", "120000"),
      ligne("Compte à terme / DAT", "250000"),
    ]);
    fireEvent.change(screen.getByLabelText("Établissement Compte à terme / DAT"), {
      target: { value: "Banque Exemple" },
    });
    expect(poser).toHaveBeenCalledWith("tresorerie", [
      ligne("Compte courant bancaire", "120000"),
      ligne("Compte à terme / DAT", "250000", "Banque Exemple"),
    ]);
  });
});

describe("La reprise d'une fiche d'avant", () => {
  it("ne garde de la grille des sept supports que ceux qui portent une valeur", () => {
    const grille: LigneTresorerie[] = [
      ligne("Compte courant bancaire", "120000", "Banque Exemple"),
      ligne("Compte à terme / DAT", "250000"),
      ligne("Livret ou compte rémunéré"),
      { support: "OPCVM monétaires", etablissement: "", montant: "", rendement: "3 %", echeance: "" },
      ligne("Compte-titres"),
      ligne("Contrat de capitalisation existant"),
      ligne("Autre"),
    ];
    const donnees = reprendreDonnees({ tresorerie: grille, codeApe: "6420Z" });
    expect(donnees.tresorerie.map((l) => l.support)).toEqual([
      "Compte courant bancaire", "Compte à terme / DAT", "OPCVM monétaires",
    ]);
    // Rien d'autre ne bouge, et les clés manquantes sont complétées.
    expect(donnees.codeApe).toBe("6420Z");
    expect(donnees.objectifsOperation).toEqual([]);
  });

  it("ne garde de la grille des neuf concours que les dettes renseignées", () => {
    const grille: LigneDette[] = [
      dette("Emprunt bancaire 1", "180000", "Banque Exemple"),
      dette("Emprunt bancaire 2"),
      { ...dette("Crédit-bail mobilier"), mensualite: "900" },
      dette("Crédit-bail immobilier"),
      dette("Découvert autorisé"),
      dette("Affacturage / Dailly"),
      dette("Prêt garanti par l'État"),
      dette("Dette d'acquisition (LBO)"),
      dette("Autre"),
    ];
    const donnees = reprendreDonnees({ dettes: grille });
    expect(donnees.dettes.map((l) => l.concours)).toEqual([
      "Emprunt bancaire 1", "Crédit-bail mobilier",
    ]);
  });

  it("une fiche sans rien de stocké part de zéro ligne, des deux côtés", () => {
    expect(reprendreDonnees({}).tresorerie).toEqual([]);
    expect(reprendreDonnees({}).dettes).toEqual([]);
  });
});

describe("La reprise de l'objectif unique en tableau", () => {
  /** Une fiche d'avant porte `objectifPrincipal / horizonPlacement /
   *  montantEnvisage` à plat : c'était l'objectif n° 1 retenu, soit
   *  exactement une ligne du tableau. */
  const ancienne = {
    objectifPrincipal: "Valoriser une trésorerie structurellement excédentaire",
    horizonPlacement: "10 ans",
    montantEnvisage: "300000",
  } as Record<string, string>;

  it("l'objectif à plat monte en une ligne du tableau", () => {
    const donnees = reprendreDonnees(ancienne);
    expect(donnees.objectifsOperation).toEqual([{
      id: "legacy:0",
      libelle: "Valoriser une trésorerie structurellement excédentaire",
      horizon: "10 ans",
      montant: "300000",
    }]);
  });

  it("la reprise VIDE les trois clés d'avant : un objectif supprimé ne revient pas", () => {
    /** L'écran renvoie l'objet entier au PUT : si les clés héritées
     *  survivaient, la reprise les remonterait à chaque ouverture - et
     *  l'objectif supprimé réapparaîtrait. */
    const reprise = reprendreDonnees(ancienne) as unknown as Record<string, unknown>;
    expect(reprise.objectifPrincipal).toBe("");
    expect(reprise.horizonPlacement).toBe("");
    expect(reprise.montantEnvisage).toBe("");

    // Ce que l'écran renverra après suppression de la ligne, relu : rien.
    const apresSuppression = { ...reprise, objectifsOperation: [] };
    expect(reprendreDonnees(apresSuppression).objectifsOperation).toEqual([]);
  });

  it("un tableau déjà saisi ne se fait pas recopier l'ancien objectif", () => {
    const donnees = reprendreDonnees({
      ...ancienne,
      objectifsOperation: [{ libelle: "Diversifier hors immobilier", horizon: "", montant: "" }],
    } as never);
    expect(donnees.objectifsOperation).toHaveLength(1);
    expect(donnees.objectifsOperation[0].libelle).toBe("Diversifier hors immobilier");
  });

  it("une fiche sans objectif d'avant part d'un tableau vide", () => {
    expect(reprendreDonnees({}).objectifsOperation).toEqual([]);
  });
});

describe("La reprise des cases et de l'« Autre » en tableau", () => {
  /** Les cases à cocher (`objectifsContrat`) et le champ libre
   *  (`objectifAutre`) sont partis avec le tableau : la liste des objectifs,
   *  et un seul geste « Ajouter un objectif ». Une fiche déjà cochée (trois
   *  cases, par exemple) ne doit pas perdre ses objectifs à l'écran pour
   *  autant - même
   *  doctrine que `objectifPrincipal` au-dessus : ils montent dans le
   *  tableau, sans horizon ni montant puisque les cases n'en portaient
   *  pas. */
  it("chaque case cochée monte en une ligne, dans l'ordre", () => {
    const donnees = reprendreDonnees({
      objectifsContrat: [
        "Valoriser une trésorerie structurellement excédentaire",
        "Améliorer le résultat de l'entreprise",
      ],
    } as never);
    expect(donnees.objectifsOperation).toEqual([
      { id: "legacy:0", libelle: "Valoriser une trésorerie structurellement excédentaire", horizon: "", montant: "" },
      { id: "legacy:1", libelle: "Améliorer le résultat de l'entreprise", horizon: "", montant: "" },
    ]);
  });

  it("l'« Autre » d'avant monte aussi, après les cases", () => {
    const donnees = reprendreDonnees({
      objectifsContrat: ["Diversifier hors immobilier"],
      objectifAutre: "Racheter les murs du cabinet",
    } as never);
    expect(donnees.objectifsOperation).toEqual([
      { id: "legacy:0", libelle: "Diversifier hors immobilier", horizon: "", montant: "" },
      { id: "legacy:1", libelle: "Racheter les murs du cabinet", horizon: "", montant: "" },
    ]);
  });

  it("un tableau déjà saisi ne se fait pas recopier les anciennes cases", () => {
    const donnees = reprendreDonnees({
      objectifsContrat: ["Diversifier hors immobilier"],
      objectifsOperation: [{ libelle: "Constituer une réserve de sécurité rémunérée", horizon: "", montant: "" }],
    } as never);
    expect(donnees.objectifsOperation).toHaveLength(1);
    expect(donnees.objectifsOperation[0].libelle).toBe("Constituer une réserve de sécurité rémunérée");
  });

  it("les deux clés d'avant sont vidées par la reprise, comme les trois autres", () => {
    const reprise = reprendreDonnees({
      objectifsContrat: ["Diversifier hors immobilier"],
      objectifAutre: "Racheter les murs du cabinet",
    } as never) as unknown as Record<string, unknown>;
    expect(reprise.objectifsContrat).toEqual([]);
    expect(reprise.objectifAutre).toBe("");
  });
});

describe("Les dettes financières, par ajout unitaire", () => {
  /** Les lignes du bloc 05, reconnues à leur corbeille. */
  const lignesDettes = () => screen.queryAllByRole("button", { name: /^Supprimer la dette/ });

  it("une fiche vierge ne montre aucune ligne, seulement le bouton", () => {
    monter();
    expect(ajouterDette()).toBeTruthy();
    expect(lignesDettes()).toHaveLength(0);
    expect(screen.queryByLabelText(/^Concours 1$/)).toBeNull();
    expect(screen.getByText("Aucune dette.")).toBeTruthy();
    // Plus aucun libellé de la grille du PDF affiché d'avance.
    expect(screen.queryByText("Crédit-bail mobilier")).toBeNull();
  });

  it("le bouton « + » pose UNE ligne vierge, sans concours choisi d'avance", () => {
    const poser = monter();
    fireEvent.click(ajouterDette());
    expect(poser).toHaveBeenCalledWith("dettes", [
      { concours: "", etablissement: "", crd: "", taux: "", echeance: "", mensualite: "" },
    ]);
  });

  it("deux dettes saisies font deux lignes, et le total suit les CRD", () => {
    monter([], [
      dette("Emprunt bancaire 1", "180000", "Banque Exemple"),
      dette("Crédit-bail mobilier", "45000", "Loueur Exemple"),
    ]);
    expect(lignesDettes()).toHaveLength(2);
    expect(screen.queryByLabelText(/^Concours 3$/)).toBeNull();
    expect(texteExact(`Somme des CRD : ${euros(225000)}`)).toBeTruthy();
    expect(screen.getAllByText(new RegExp(euros(225000).replace(/\s/g, "\\s")))).toHaveLength(1);
  });

  it("la corbeille retire la ligne, les autres restent", () => {
    const poser = monter([], [
      dette("Emprunt bancaire 1", "180000"),
      dette("Crédit-bail mobilier", "45000"),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer la dette Emprunt bancaire 1" }));
    confirmerSuppression();
    expect(poser).toHaveBeenCalledWith("dettes", [dette("Crédit-bail mobilier", "45000")]);
  });

  it("une saisie ne touche que sa ligne", () => {
    const poser = monter([], [
      dette("Emprunt bancaire 1", "180000"),
      dette("Crédit-bail mobilier", "45000"),
    ]);
    fireEvent.change(screen.getByLabelText("Établissement Crédit-bail mobilier"), {
      target: { value: "Loueur Exemple" },
    });
    expect(poser).toHaveBeenCalledWith("dettes", [
      dette("Emprunt bancaire 1", "180000"),
      dette("Crédit-bail mobilier", "45000", "Loueur Exemple"),
    ]);
  });
});
