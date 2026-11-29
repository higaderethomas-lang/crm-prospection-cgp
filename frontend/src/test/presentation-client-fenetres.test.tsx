/**
 * En « Présentation client », les fenêtres de détail restent des
 * fenêtres de saisie (le CGP modifie la fiche devant son client), et non
 * un « Fermer » seul, sans aucun geste d'ajout ni de retrait. Garde : en
 * présentation, le pied,
 * les sous-ajouts et les retraits sont ceux d'hors présentation ; seule la
 * note de l'actif (annotation interne) se masque.
 *
 * Roster fictif fermé : Bernard, Wilfrid.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { SousAjout } from "@/components/commun/GabaritFenetre";
import { FournisseurPresentation } from "@/components/commun/ModePresentation";
import { CreditDuBien } from "@/components/crm/CreditDuBien";
import { DetailBien } from "@/components/crm/DetailBien";
import { DetentionSociete } from "@/components/crm/DetentionSociete";
import { FenetreCredit } from "@/components/crm/FenetreCredit";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { FenetreRevenu } from "@/components/crm/revenus/FenetreRevenu";
import type { Credit } from "@/lib/bilan-credits";
import type { LigneRevenu, TitulaireRevenu } from "@/lib/bilan-revenus";
import type { ContexteDetenteur } from "@/lib/detenteur";
import { societeVierge } from "@/pages/FicheClient";

const PERSONNES = [
  { cle: "personne1" as const, libelle: "Bernard" },
  { cle: "personne2" as const, libelle: "Wilfrid" },
];
const BIENS = [
  { id: "bien:0", libelle: "T2 Tours", type: "Investissement locatif", description: "T2 Tours", titulaire: "foyer" as const },
];
const CREDIT: Credit = {
  id: "c1", type: "immo_locatif", libelle: "", preteur: "Banque Exemple", titulaire: "foyer",
  bien_id: "bien:0", nature: "amortissable", periodicite: "mensuelle", capital_initial: "200000",
  taux_nominal_pct: "1,5", duree_mois: "240", date_deblocage: "2021-01-01",
  capital_restant_du: "", mensualite: "",
};
const CTX: ContexteDetenteur<TitulaireRevenu> = {
  personnes: ["personne1", "personne2"], commun: "foyer", personneOuverte: null, coupleEnCommunaute: true,
};
const REVENU = {
  id: "r1", titulaire: "personne1", categorie: "traitements_salaires", montant_net: "45000", abattement: "auto",
} as unknown as LigneRevenu;
const CATEGORIES = [{ code: "traitements_salaires", libelle: "Traitements et salaires" }];

const enPresentation = (ui: React.ReactNode) => render(<FournisseurPresentation actif>{ui}</FournisseurPresentation>);

/** Les boutons du pied, dans l'ordre du document. */
function boutonsDuPied() {
  const pied = within(screen.getByRole("dialog")).getByTestId("pied-fenetre");
  return { pied, noms: within(pied).queryAllByRole("button").map((b) => b.textContent?.trim()) };
}

describe("présentation client : les fenêtres de détail gardent leur pied", () => {
  it("actif existant complet : Supprimer | Enregistrer, comme hors présentation", () => {
    const surFermer = vi.fn();
    enPresentation(
      <FenetreActif titre="Livret A" idLigne="l0" neuf={false} lectureSeule={false} surFermer={surFermer}
        surSupprimer={vi.fn()} manquants={{ type: false, montant: false }}
      ><div /></FenetreActif>,
    );
    const { pied, noms } = boutonsDuPied();
    expect(noms).toEqual(["Supprimer", "Enregistrer"]);
    fireEvent.click(within(pied).getByRole("button", { name: "Enregistrer" }));
    expect(surFermer).toHaveBeenCalledWith("enregistrer");
  });

  it("actif existant incomplet : l'aide « ... à saisir », Annuler et Enregistrer", () => {
    enPresentation(
      <FenetreActif titre="Livret A" idLigne="l0" neuf={false} lectureSeule={false} surFermer={vi.fn()}
        surSupprimer={vi.fn()} manquants={{ type: false, montant: true }}
      ><div /></FenetreActif>,
    );
    const { pied, noms } = boutonsDuPied();
    expect(noms).toEqual(["Supprimer", "Annuler", "Enregistrer"]);
    expect(pied).toHaveTextContent("à saisir");
  });

  it("la note d'un actif, annotation interne, reste masquée", () => {
    enPresentation(
      <FenetreActif titre="Livret A" idLigne="l0" neuf={false} lectureSeule={false} surFermer={vi.fn()}
        manquants={{ type: false, montant: false }} note={{ valeur: "Note interne", surMaj: vi.fn() }}
      ><div /></FenetreActif>,
    );
    expect(within(screen.getByRole("dialog")).queryByDisplayValue("Note interne")).toBeNull();
  });

  it("crédit existant : Supprimer | Annuler, Enregistrer ; Enregistrer valide", () => {
    const onValider = vi.fn();
    enPresentation(
      <FenetreCredit credit={CREDIT} biens={BIENS} personnes={PERSONNES}
        onValider={onValider} onFermer={vi.fn()} onSupprimer={vi.fn()}
      />,
    );
    const { pied, noms } = boutonsDuPied();
    expect(noms).toEqual(["Supprimer", "Annuler", "Enregistrer"]);
    fireEvent.click(within(pied).getByRole("button", { name: "Enregistrer" }));
    expect(onValider).toHaveBeenCalledTimes(1);
  });

  it("revenu existant : Enregistrer enregistre", () => {
    const surEnregistrer = vi.fn();
    enPresentation(
      <FenetreRevenu ligne={REVENU} neuf={false} personnes={PERSONNES} ctxDetenteur={CTX} categories={CATEGORIES}
        parametres={undefined} surEnregistrer={surEnregistrer} surSupprimer={vi.fn()} surFermer={vi.fn()}
      />,
    );
    const { pied, noms } = boutonsDuPied();
    expect(noms).toContain("Enregistrer");
    expect(noms).toContain("Supprimer");
    fireEvent.click(within(pied).getByRole("button", { name: "Enregistrer" }));
    expect(surEnregistrer).toHaveBeenCalledTimes(1);
  });
});

describe("présentation client : les gestes d'ajout et de retrait restent", () => {
  it("les sous-ajouts des fenêtres (détenteur, prêt, versement)", () => {
    const onClick = vi.fn();
    enPresentation(<SousAjout onClick={onClick}>Ajouter un détenteur</SousAjout>);
    fireEvent.click(screen.getByRole("button", { name: /Ajouter un détenteur/ }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("la section crédit du bien : « Saisir le prêt », et la case « Crédit en cours » se coche", () => {
    const surAjouter = vi.fn();
    const props = {
      nomDuBien: "T2 Tours", bien: BIENS[0], biens: BIENS, personnes: PERSONNES,
      surAjouter, surMaj: vi.fn(), surRetirer: vi.fn(), surRetirerTout: vi.fn(),
    };
    const { unmount } = enPresentation(<CreditDuBien {...props} credits={[]} detteDAvant />);
    expect(screen.getByRole("button", { name: /Saisir le prêt/ })).toBeInTheDocument();
    unmount();
    enPresentation(<CreditDuBien {...props} credits={[]} />);
    fireEvent.click(screen.getByRole("checkbox", { name: /Crédit en cours/ }));
    expect(surAjouter).toHaveBeenCalledTimes(1);
  });

  it("la fenêtre du bien : un détenteur se retire", () => {
    const surDetenteurs = vi.fn();
    enPresentation(
      <DetailBien
        bien={{ modeDetention: "indivision", detenteurs: [{ nom: "Bernard", part: "50" }, { nom: "Wilfrid", part: "50" }] }}
        surMaj={vi.fn()} surDetenteurs={surDetenteurs}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retirer le détenteur 2" }));
    expect(surDetenteurs).toHaveBeenCalledWith([{ nom: "Bernard", part: "50" }]);
  });

  it("la détention d'une société : « Ajouter un autre détenteur » et « Retirer »", () => {
    const holding = { ...societeVierge(), nom: "Holding Exemple", parts: "100" };
    const sci = {
      ...societeVierge(), nom: "Société civile Exemple", detenuPar: holding.id, parts: "95",
      autresDetenteurs: [{ detenuPar: "", parts: "5" }],
    };
    enPresentation(<DetentionSociete societes={[holding, sci]} rang={1} onChange={vi.fn()} />);
    expect(screen.getByText("Ajouter un autre détenteur")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retirer le détenteur/ })).toBeInTheDocument();
  });

  it("« Ajouter » d'en-tête, « Dupliquer » et corbeille sur la ligne ; l'icône de note masquée", () => {
    enPresentation(
      <>
        <BoutonAjouter onClick={vi.fn()} />
        <LigneActif id="l0" nom="Livret A" titre="Livret A" montant="1 000 €" surOuvrir={vi.fn()}
          surDupliquer={vi.fn()} surSupprimer={vi.fn()} note="Note interne"
        />
      </>,
    );
    expect(screen.getByRole("button", { name: "Ajouter" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Dupliquer/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Supprimer/ })).toBeInTheDocument();
    expect(screen.queryByTestId("icone-note")).toBeNull();
  });
});
