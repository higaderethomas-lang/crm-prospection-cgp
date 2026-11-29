/**
 * La pension estimée se
 * saisit et s'affiche en €/mois ; elle reste stockée en €/an. La
 * sensibilisation est en mensuel : revenus mensuels
 * actuels du foyer, pensions mensuelles estimées, taux de remplacement, perte
 * de revenus, « Indicatif ».
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { LigneRetraite } from "@/components/crm/BlocRetraite";
import { RevenusALaRetraite } from "@/components/crm/RevenusALaRetraite";

const texte = (noeud: Element | null) => (noeud?.textContent ?? "").replace(/[\u202f\xa0]/g, " ");

describe("la pension en €/mois, stockée en €/an", () => {
  it("24 000 €/an stockés se lisent 2 000 €/mois", () => {
    render(<LigneRetraite libelle="Karen" ageDepart="64" pension="24000" surModifier={vi.fn()} />);
    const champ = screen.getByLabelText("Pension de retraite estimée de Karen") as HTMLInputElement;
    expect(champ.value.replace(/\s/g, "")).toBe("2000");
    expect(texte(champ.parentElement)).toContain("€/mois");
    expect(texte(champ.parentElement)).not.toContain("€/an");
  });

  it("2 500 €/mois saisis s'enregistrent 30 000 €/an ; effacer efface", () => {
    const surModifier = vi.fn();
    function Monte() {
      const [pension, setPension] = useState("");
      return (
        <LigneRetraite
          libelle="Karen" ageDepart="" pension={pension}
          surModifier={(p) => { surModifier(p); setPension(p.pensionRetraiteEstimee ?? ""); }}
        />
      );
    }
    render(<Monte />);
    const champ = screen.getByLabelText("Pension de retraite estimée de Karen");
    fireEvent.change(champ, { target: { value: "2500" } });
    expect(surModifier).toHaveBeenLastCalledWith({ pensionRetraiteEstimee: "30000" });
    fireEvent.change(champ, { target: { value: "" } });
    expect(surModifier).toHaveBeenLastCalledWith({ pensionRetraiteEstimee: "" });
  });

  it("la frappe des centimes n'est pas réécrite en cours de saisie", () => {
    function Monte() {
      const [pension, setPension] = useState("");
      return <LigneRetraite libelle="Karen" ageDepart="" pension={pension} surModifier={(p) => setPension(p.pensionRetraiteEstimee ?? "")} />;
    }
    render(<Monte />);
    const champ = screen.getByLabelText("Pension de retraite estimée de Karen") as HTMLInputElement;
    fireEvent.change(champ, { target: { value: "1300," } });
    expect(champ.value.replace(/\s/g, "")).toBe("1300,");
    fireEvent.change(champ, { target: { value: "1300,5" } });
    expect(champ.value.replace(/\s/g, "")).toBe("1300,5");
  });

  it("une pension changée ailleurs (autre onglet, autre poste) se relit", () => {
    const { rerender } = render(<LigneRetraite libelle="Karen" ageDepart="" pension="24000" surModifier={vi.fn()} />);
    rerender(<LigneRetraite libelle="Karen" ageDepart="" pension="36000" surModifier={vi.fn()} />);
    expect((screen.getByLabelText("Pension de retraite estimée de Karen") as HTMLInputElement).value.replace(/\s/g, "")).toBe("3000");
  });
});

describe("la sensibilisation en mensuel, « Indicatif »", () => {
  it("foyer de démo : 7 233 €/mois, 3 300 €/mois de pensions, 667 €/mois de loyers, 55 %, -45 %", () => {
    render(
      <RevenusALaRetraite
        actuelsMensuels={7233.33} pensionsMensuelles={3300} patrimoineMensuel={666.67} mensuel={3966.67}
        tauxRemplacementPct={54.839} ecartPct={-45.161} manquantes={[]}
      />,
    );
    const bloc = screen.getByTestId("revenus-a-la-retraite");
    const ligne = (libelle: string) => texte(screen.getByText(libelle).nextElementSibling);
    expect(ligne("Revenus mensuels actuels du foyer")).toBe("7 233 €/mois");
    expect(ligne("Pensions mensuelles estimées")).toBe("3 300 €/mois");
    expect(ligne("Revenus du patrimoine, maintenus")).toBe("667 €/mois");
    expect(ligne("Taux de remplacement")).toBe("55 %");
    expect(ligne("Perte de revenus")).toBe("-45 %");
    expect(texte(bloc)).toContain("Indicatif");
  });

  it("sans revenus du patrimoine, pas de ligne à zéro", () => {
    render(
      <RevenusALaRetraite
        actuelsMensuels={6000} pensionsMensuelles={3000} patrimoineMensuel={0} mensuel={3000}
        tauxRemplacementPct={50} ecartPct={-50} manquantes={[]}
      />,
    );
    expect(screen.queryByText("Revenus du patrimoine, maintenus")).toBeNull();
  });

  it("une pension manque : la ligne dit laquelle, taux et perte attendent", () => {
    render(
      <RevenusALaRetraite
        actuelsMensuels={4000} pensionsMensuelles={2000} patrimoineMensuel={0} mensuel={2000}
        tauxRemplacementPct={null} ecartPct={null} manquantes={["Martin"]}
      />,
    );
    const bloc = texte(screen.getByTestId("revenus-a-la-retraite"));
    expect(bloc).toContain("pension de Martin à saisir");
    expect(bloc).not.toContain("%");
  });
});
