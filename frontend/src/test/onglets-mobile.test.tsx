/**
 * Régression : à 375 px, la capsule d'onglets fait 405 px.
 * « Encours clients » sortait du viewport et la page, elle, ne défile pas
 * horizontalement : l'onglet était simplement inatteignable au téléphone.
 *
 * jsdom ne met rien en page, donc on ne mesure pas des pixels : on vérifie que
 * la capsule porte de quoi défiler et se borner à son conteneur. C'est la
 * condition qui manquait.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

describe("La capsule d'onglets", () => {
  it("se borne à son conteneur et défile plutôt que de déborder", () => {
    render(
      <Tabs defaultValue="a">
        <TabsList>
          <TabsTrigger value="a">Catalogue</TabsTrigger>
          <TabsTrigger value="b">Souscriptions en cours</TabsTrigger>
          <TabsTrigger value="c">Encours clients</TabsTrigger>
        </TabsList>
      </Tabs>,
    );
    const capsule = screen.getByRole("tablist");
    expect(capsule.className).toContain("max-w-full");
    expect(capsule.className).toContain("overflow-x-auto");
  });

  it("part du bord gauche, sans quoi le début de la barre sort du défilement", () => {
    /* Centrée dans un conteneur qui défile,
       une barre trop large déborde des DEUX côtés, et le défilement ne
       rattrape que le côté droit. À 390 px, « Leads » serait à x = -170, hors
       d'atteinte, alors que c'est l'onglet ouvert au chargement. */
    render(
      <Tabs defaultValue="a">
        <TabsList>
          <TabsTrigger value="a">Leads</TabsTrigger>
          <TabsTrigger value="b">Prospects</TabsTrigger>
        </TabsList>
      </Tabs>,
    );
    const capsule = screen.getByRole("tablist");
    expect(capsule.className).not.toContain("justify-center");
    expect(capsule.className).toContain("justify-start");
  });
});
