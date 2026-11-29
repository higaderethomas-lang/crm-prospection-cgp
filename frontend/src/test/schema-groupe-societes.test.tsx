/**
 * Le schéma de détention : sa GÉOMÉTRIE, pas son aspect.
 *
 * Les % de la propriété des sociétés doivent s'afficher sans défaut. Deux
 * défauts possibles, tous deux calculés et donc vérifiables ici : l'étiquette posée sur
 * son propre trait, et deux flèches soeurs superposées sur la même pointe.
 *
 * jsdom ne dessine rien et ne mesure aucun texte. Mais les coordonnées, elles,
 * sont calculées en JavaScript : ce sont elles qu'on tient, pas des pixels.
 */
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { SchemaGroupeSocietes } from "@/components/crm/SchemaGroupeSocietes";
import type { RacineDetention } from "@/lib/groupe-societes";
import { societeVierge, type SocietePro } from "@/pages/FicheClient";

function societe(surcharge: Record<string, unknown> = {}) {
  return { ...societeVierge(), ...surcharge };
}

/** Le dirigeant seul : une seule racine, comme avant le foyer à deux. */
const LEFORT: RacineDetention = { cle: "personne1", libelle: "Paul LEFORT", foyer: false, rang: 0 };
const racineUnique = () => LEFORT;

/** La distance d'un point au segment porté par le trait. */
function distanceAuTrait(
  point: { x: number; y: number },
  trait: { x1: number; y1: number; x2: number; y2: number },
): number {
  const dx = trait.x2 - trait.x1;
  const dy = trait.y2 - trait.y1;
  const longueur = Math.hypot(dx, dy) || 1;
  return Math.abs(
    (point.x - trait.x1) * dy - (point.y - trait.y1) * dx,
  ) / longueur;
}

function traits(conteneur: HTMLElement) {
  return [...conteneur.querySelectorAll("line")].map((l) => ({
    x1: Number(l.getAttribute("x1")), y1: Number(l.getAttribute("y1")),
    x2: Number(l.getAttribute("x2")), y2: Number(l.getAttribute("y2")),
    pointille: l.hasAttribute("stroke-dasharray"),
  }));
}

describe("Le schéma de détention", () => {
  it("l'étiquette de pourcentage ne se pose PAS sur son trait", () => {
    /** Le défaut de la capture : « 33 % » barré par son propre trait, et
     *  « 100 % » collé à la pointe de la flèche. L'étiquette se pose
     *  désormais sur la NORMALE, donc à distance du trait quelle que soit
     *  la pente - c'est ce que ce test tient. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const fille = societe({ nom: "Garnier Industrie", detenuPar: holding.id, parts: "33" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, fille]} racineDe={racineUnique} />,
    );

    const etiquette = [...container.querySelectorAll("text")]
      .find((n) => n.textContent === "33 %")!;
    const point = {
      x: Number(etiquette.getAttribute("x")),
      y: Number(etiquette.getAttribute("y")),
    };
    // Le trait de cette fille est celui qui part de sa boîte : le seul plein
    // qui ne monte pas au dirigeant.
    const traitDeLaFille = traits(container).filter((t) => !t.pointille)[1];
    expect(distanceAuTrait(point, traitDeLaFille)).toBeGreaterThan(8);
  });

  it("le pourcentage prend son signe quand il manque, et le garde sinon", () => {
    const holding = societe({ nom: "Lefort Participations", nature: "holding", parts: "100" });
    const fille = societe({ nom: "Garnier Industrie", detenuPar: holding.id, parts: "60 %" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, fille]} racineDe={racineUnique} />,
    );
    const textes = [...container.querySelectorAll("text")].map((n) => n.textContent);
    expect(textes).toContain("100 %");
    expect(textes).toContain("60 %");
  });

  it("deux soeurs ne superposent pas leurs flèches sur la même pointe", () => {
    /** Second défaut de la capture : les deux filles de « SAS Famille »
     *  visaient toutes les deux le milieu de son arête basse, et on ne voyait
     *  plus qu'un bloc noir - impossible de dire laquelle portait quel
     *  pourcentage. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const une = societe({ nom: "Garnier Industrie", detenuPar: holding.id, parts: "33" });
    const autre = societe({ nom: "Boucher Immobilier", detenuPar: holding.id, parts: "95" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, une, autre]} racineDe={racineUnique} />,
    );

    /* La flèche descend : ce sont les DÉPARTS sur
       l'arête basse de la holding qui se répartissent. */
    const pleins = traits(container).filter((t) => !t.pointille);
    const departs = pleins.slice(1).map((t) => t.x1);
    expect(new Set(departs).size).toBe(departs.length);
  });

  it("le flux part et arrive AUX MÊMES points que la détention", () => {
    /** C'est ce qui l'empêche d'entrer dans une boîte. Un second trait droit,
     *  décalé sur la normale, démarrait à côté de son ancrage : sur une
     *  oblique, ce décalage le faisait commencer à l'INTÉRIEUR de la boîte de
     *  départ, sous le nom de la société. Une courbe reste accrochée aux deux
     *  boîtes et bombe entre les deux. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding" });
    const fille = societe({
      nom: "Garnier Industrie", detenuPar: holding.id, parts: "33",
      remontees: "Dividendes annuels",
    });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, fille]} racineDe={racineUnique} />,
    );

    const detention = traits(container).filter((t) => !t.pointille)[1];
    const courbe = container.querySelector("path[stroke-dasharray]")!.getAttribute("d")!;
    const [xDepart, yDepart, , , xArrivee, yArrivee] = courbe
      .replace(/[MQ]/g, " ").trim().split(/\s+/).map(Number);
    expect([xDepart, yDepart]).toEqual([detention.x1, detention.y1]);
    expect([xArrivee, yArrivee]).toEqual([detention.x2, detention.y2]);
  });

  it("« remontées » et le pourcentage s'écartent chacun de son côté, sans se chevaucher", () => {
    /** Sur un trait vertical, « remontées » (centré sur le sommet de la
     *  courbe) débordait de 30 px sur le trait et sur « 100 % ». Chaque
     *  étiquette est maintenant ancrée côté extérieur : le pourcentage part
     *  vers la droite du trait, « remontées » vers la gauche. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding", parts: "100", remontees: "Dividendes" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding]} racineDe={racineUnique} />,
    );
    const [trait] = traits(container);
    const textes = [...container.querySelectorAll("text")];
    const pourcent = textes.find((t) => t.textContent === "100 %")!;
    const flux = textes.find((t) => t.textContent === "remontées")!;
    expect(pourcent.getAttribute("text-anchor")).toBe("start");
    expect(flux.getAttribute("text-anchor")).toBe("end");
    expect(Number(pourcent.getAttribute("x"))).toBeGreaterThan(trait.x1);
    expect(Number(flux.getAttribute("x"))).toBeLessThan(trait.x1);
  });

  it("la flèche DESCEND du détenteur vers la société détenue", () => {
    const holding = societe({ nom: "Lefort Participations", nature: "holding", parts: "100" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding]} racineDe={racineUnique} />,
    );
    const [trait] = traits(container);
    // Le point d'arrivée (la pointe) est plus BAS que le départ : la
    // flèche part du dirigeant, en haut, et pointe la holding, en dessous.
    expect(trait.y2).toBeGreaterThan(trait.y1);
    expect(container.querySelector("line")?.getAttribute("marker-end")).toBe("url(#fleche-detention)");
  });

  it("se lit de HAUT EN BAS depuis la personne physique", () => {
    /** Le critère d'acceptation, mot pour mot : une personne physique qui
     *  détient 100 % d'une SAS de famille, qui détient 33 % d'une société et
     *  95 % d'une SCI. Trois rangées, la personne en haut, et chaque flèche
     *  qui descend de qui détient vers ce qui est détenu. */
    const famille = societe({ nom: "Lefort Famille", forme: "SAS", nature: "holding", parts: "100" });
    const exploitation = societe({ nom: "Bellerive Gestion", detenuPar: famille.id, parts: "33" });
    const sci = societe({ nom: "Bellecour Immobilier", detenuPar: famille.id, parts: "95" });
    const { container } = render(
      <SchemaGroupeSocietes societes={[famille, exploitation, sci]} racineDe={racineUnique} />,
    );

    const boites = [...container.querySelectorAll("rect")].map((r) => ({
      y: Number(r.getAttribute("y")),
      nom: r.parentElement?.querySelector("text")?.textContent,
    }));
    const yDe = (nom: string) => boites.find((b) => b.nom === nom)!.y;
    // La personne physique en haut, la SAS en dessous, ses deux filles plus bas.
    expect(yDe("Paul LEFORT")).toBeLessThan(yDe("Lefort Famille"));
    expect(yDe("Lefort Famille")).toBeLessThan(yDe("Bellerive Gestion"));
    expect(yDe("Bellerive Gestion")).toBe(yDe("Bellecour Immobilier"));

    // Trois flèches, toutes descendantes, chacune avec son pourcentage.
    const pleins = traits(container).filter((t) => !t.pointille);
    expect(pleins).toHaveLength(3);
    for (const trait of pleins) expect(trait.y2).toBeGreaterThan(trait.y1);
    const textes = [...container.querySelectorAll("text")].map((n) => n.textContent);
    expect(textes).toEqual(expect.arrayContaining(["100 %", "33 %", "95 %"]));
  });

  it("95 % par la holding et 5 % en direct : DEUX flèches vers la SCI", () => {
    /** Le cas cité : « une SCI a besoin de deux associés ». La première
     *  flèche descend de la holding, la seconde de la personne physique, et
     *  toutes deux pointent la même boîte. */
    const holding = societe({ nom: "Lefort Participations", nature: "holding", parts: "100" });
    const sci = societe({
      nom: "Bellecour Immobilier", detenuPar: holding.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, sci]} racineDe={racineUnique} />,
    );

    const boites = new Map(
      [...container.querySelectorAll("rect")].map((r) => [
        r.parentElement?.querySelector("text")?.textContent,
        { x: Number(r.getAttribute("x")), y: Number(r.getAttribute("y")) },
      ]),
    );
    const pleins = traits(container).filter((t) => !t.pointille);
    // Un trait vers la holding, deux vers la SCI.
    expect(pleins).toHaveLength(3);
    const versSci = pleins.filter((t) => t.y2 === boites.get("Bellecour Immobilier")!.y);
    expect(versSci).toHaveLength(2);
    // L'une part de l'arête basse de la holding, l'autre de celle de la
    // personne physique : deux départs à deux hauteurs différentes.
    const departs = versSci.map((t) => t.y1).sort((a, b) => a - b);
    expect(departs[0]).toBeLessThan(departs[1]);
    const textes = [...container.querySelectorAll("text")].map((n) => n.textContent);
    expect(textes).toEqual(expect.arrayContaining(["95 %", "5 %"]));
  });

  it("aucune flèche ne traverse une boîte", () => {
    /** La capture : la personne physique détient la holding à 100 % et, en
     *  direct, 5 % de la SCI que la holding tient à 95 %. Cette flèche-là
     *  saute une rangée, et elle passait EN PLEIN MILIEU de la boîte de la
     *  holding. Les rangées se décalent maintenant pour la laisser passer -
     *  « il faut décaler les encadrés ». */
    const holding = societe({ nom: "Lefort Holding", forme: "SAS", nature: "holding", parts: "100" });
    const sci = societe({
      nom: "Bellecour Immobilier", forme: "SCI", detenuPar: holding.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    });
    const { container } = render(
      <SchemaGroupeSocietes societes={[holding, sci]} racineDe={racineUnique} />,
    );

    const boites = [...container.querySelectorAll("rect")].map((r) => ({
      x: Number(r.getAttribute("x")), y: Number(r.getAttribute("y")),
      largeur: Number(r.getAttribute("width")), hauteur: Number(r.getAttribute("height")),
    }));
    for (const trait of traits(container)) {
      for (const boite of boites) {
        /* Le recouvrement vertical STRICT : une flèche accrochée à l'arête
           d'une boîte la touche sans la traverser. */
        const haut = Math.max(Math.min(trait.y1, trait.y2), boite.y);
        const bas = Math.min(Math.max(trait.y1, trait.y2), boite.y + boite.hauteur);
        if (bas - haut < 0.01) continue;
        const abscisseA = (y: number) =>
          trait.x1 + (trait.x2 - trait.x1) * ((y - trait.y1) / (trait.y2 - trait.y1));
        const [xHaut, xBas] = [abscisseA(haut), abscisseA(bas)];
        const aGauche = xHaut <= boite.x && xBas <= boite.x;
        const aDroite = xHaut >= boite.x + boite.largeur && xBas >= boite.x + boite.largeur;
        expect(aGauche || aDroite).toBe(true);
      }
    }
    // Et le dessin contient toujours ce qu'il a décalé.
    const [, , largeur] = container.querySelector("svg")!.getAttribute("viewBox")!.split(" ").map(Number);
    for (const boite of boites) {
      expect(boite.x).toBeGreaterThanOrEqual(0);
      expect(boite.x + boite.largeur).toBeLessThanOrEqual(largeur);
    }
  });

  it("un trou de profondeur ne tronque pas le schéma (cycle déjà écrit dans une fiche)", () => {
    /** Deux sociétés qui se détiennent l'une l'autre ont des profondeurs
     *  [2, 2] et aucune rangée 1 : numérotées par leur profondeur, elles
     *  tombaient sous le bas du dessin (viewBox de 204 px, rectangles à
     *  y = 396). Les rangées se numérotent par leur RANG. */
    const a = societe({ id: "a", nom: "Bellerive Holding" });
    const b = societe({ id: "b", nom: "Bellerive Gestion", detenuPar: "a" });
    a.detenuPar = "b";
    const { container } = render(
      <SchemaGroupeSocietes societes={[a, b]} racineDe={racineUnique} />,
    );
    const hauteur = Number(container.querySelector("svg")!.getAttribute("viewBox")!.split(" ")[3]);
    const rects = [...container.querySelectorAll("rect")];
    expect(rects).toHaveLength(3);
    for (const rect of rects) {
      expect(Number(rect.getAttribute("y")) + Number(rect.getAttribute("height"))).toBeLessThanOrEqual(hauteur);
    }
  });

  it("sur un foyer à deux, la société du conjoint part du CONJOINT, pas du premier membre", () => {
    /** MAJEUR : partir toujours du premier membre dessinerait la société de
     *  Gisèle sous Paul.
     *  Deux racines côte à côte, le foyer avec elles pour la SCI commune ;
     *  chaque flèche « en direct » part de l'arête basse de SA racine. */
    const paul: RacineDetention = { cle: "personne:p1", libelle: "Paul LEFORT", foyer: false, rang: 0 };
    const gisele: RacineDetention = { cle: "personne:p2", libelle: "Gisèle WEBER", foyer: false, rang: 1 };
    const foyer: RacineDetention = { cle: "foyer", libelle: "Paul & Gisèle WEBER", foyer: true, rang: 2 };
    const famille = societe({ nom: "Lefort Famille", nature: "holding", parts: "100", attribution: "personne1" });
    const pharma = societe({ nom: "Weber Pharma", parts: "100", attribution: "personne:p2" });
    const sci = societe({ nom: "Bellecour Immobilier", parts: "50", attribution: "Commun" });
    const racineDe = (s: SocietePro) =>
      s.attribution === "personne1" ? paul : s.attribution === "personne:p2" ? gisele : foyer;
    const { container } = render(
      <SchemaGroupeSocietes societes={[famille, pharma, sci]} racineDe={racineDe} />,
    );

    const boites = new Map(
      [...container.querySelectorAll("rect")].map((r) => [
        r.parentElement?.querySelector("text")?.textContent,
        { x: Number(r.getAttribute("x")), y: Number(r.getAttribute("y")), largeur: Number(r.getAttribute("width")) },
      ]),
    );
    // Trois racines sur la même rangée, dans l'ordre du foyer.
    expect(boites.get("Paul LEFORT")!.y).toBe(boites.get("Gisèle WEBER")!.y);
    expect(boites.get("Commun")!.y).toBe(boites.get("Paul LEFORT")!.y);
    expect(boites.get("Paul LEFORT")!.x).toBeLessThan(boites.get("Gisèle WEBER")!.x);
    expect(boites.get("Gisèle WEBER")!.x).toBeLessThan(boites.get("Commun")!.x);

    const pleins = traits(container).filter((t) => !t.pointille);
    // La pointe d'une flèche est le milieu de l'arête haute de SA boîte :
    // deux sociétés d'une même rangée partagent l'ordonnée, pas l'abscisse.
    const departVers = (nom: string) => {
      const b = boites.get(nom)!;
      return pleins.find((t) => t.y2 === b.y && t.x2 === b.x + b.largeur / 2)!;
    };
    const sous = (racine: string, x1: number) => {
      const b = boites.get(racine)!;
      return x1 >= b.x && x1 <= b.x + b.largeur;
    };
    expect(sous("Gisèle WEBER", departVers("Weber Pharma").x1)).toBe(true);
    expect(sous("Paul LEFORT", departVers("Weber Pharma").x1)).toBe(false);
    expect(sous("Paul LEFORT", departVers("Lefort Famille").x1)).toBe(true);
    expect(sous("Commun", departVers("Bellecour Immobilier").x1)).toBe(true);
  });

  it("sans société, rien n'est dessiné", () => {
    const { container } = render(
      <SchemaGroupeSocietes societes={[]} racineDe={racineUnique} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
