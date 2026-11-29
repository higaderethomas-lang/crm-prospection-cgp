/**
 * Des champs sans nom pour un lecteur
 * d'écran. Le bilan posait son libellé à côté du champ sans le relier, les
 * listes n'avaient que le placeholder « Rechercher… », et les filtres ne
 * s'annonçaient que par leur valeur (« Tous les réseaux »).
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Field } from "@/components/commun/ChampsFiche";
import { BarreFiltresEquipe } from "@/components/crm/BarreFiltresEquipe";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StatutLeadMenu } from "@/components/crm/StatutLeadMenu";
import type { Lead } from "@/lib/api-types";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

describe("le libellé d'un champ du bilan nomme son contrôle", () => {
  it("champ texte, zone de texte et liste déroulante", () => {
    render(
      <>
        <Field label="Pièce d'identité"><Input placeholder="CNI / Passeport" /></Field>
        <Field label="Précisions sur les objectifs"><Textarea /></Field>
        <Field label="Civilité">
          <Select value="M.">
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="M.">M.</SelectItem></SelectContent>
          </Select>
        </Field>
      </>,
    );
    expect(screen.getByRole("textbox", { name: "Pièce d'identité" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Précisions sur les objectifs" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Civilité" })).toBeInTheDocument();
  });

  it("un nom posé par l'appelant reste le sien", () => {
    render(<Field label="Revenus"><Input aria-label="Salaire net annuel" /></Field>);
    expect(screen.getByRole("textbox", { name: "Salaire net annuel" })).not.toHaveAttribute("aria-labelledby");
  });

  it("hors d'un champ du bilan, rien n'est inventé", () => {
    render(<Input placeholder="Libre" />);
    expect(screen.getByPlaceholderText("Libre")).not.toHaveAttribute("aria-labelledby");
  });
});

describe("les filtres se nomment", () => {
  it("la barre d'équipe nomme ses trois filtres", () => {
    const rien = () => {};
    render(
      <BarreFiltresEquipe
        reseaux={[]} cabinets={[]} conseillers={[]}
        reseauId="all" cabinetId="all" conseillerId="all"
        onReseauChange={rien} onCabinetChange={rien} onConseillerChange={rien}
      />,
    );
    for (const nom of ["Filtre réseau", "Filtre cabinet", "Filtre conseiller"]) {
      expect(screen.getByRole("combobox", { name: nom })).toBeInTheDocument();
    }
  });

  it("le statut d'un lead dit de qui il est le statut", () => {
    const lead = { id: "l1", statut_lead: "nouveau", dernier_appel: null } as unknown as Lead;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <StatutLeadMenu lead={lead} nom="Daniel LEMAIRE" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: /^Statut de Daniel LEMAIRE/ })).toBeInTheDocument();
  });
});
