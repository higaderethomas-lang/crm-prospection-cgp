/**
 * La fiche société rend ses sept blocs, et l'enregistrement automatique
 * reçoit ce qu'on saisit.
 *
 * Test de CARACTÉRISATION, écrit avant la découpe du fichier : il dit ce
 * que l'écran faisait déjà, pour qu'un fichier coupé en huit ne perde rien
 * en route.
 *
 * A SURVÉCU À LA MISE EN ONGLETS : l'écran visait un
 * défilement continu, ses blocs ne sont plus tous visibles au chargement.
 * Chaque assertion clique désormais l'onglet qui porte le bloc visé avant
 * de le chercher ; le contenu et le roster n'ont pas bougé.
 *
 * MONTÉE SUR `#societe-identite` : les trois tests
 * n'ont affaire qu'à cet onglet, et l'ouverture par défaut (Rendez-vous)
 * monterait le VRAI `RendezVousSection`, non mocké dans ce fichier, qui
 * appelle le vrai réseau (401 puis `window.location.assign`, jamais
 * implémenté par jsdom : trois « Not implemented: navigation » par
 * exécution). Ce fichier ne teste pas le branchement des sections CRM,
 * `fiche-societe-onglets.test.tsx` s'en charge avec ses marqueurs.
 *
 * Roster fictif fermé : Paul Lefort, dirigeant de Bellerive Gestion.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  lireFichePatrimoniale: vi.fn(),
  enregistrerFichePatrimoniale: vi.fn(),
  /* Le bandeau des propositions de transcript est monté par la fiche société :
     aucune proposition en attente ici, il ne s'affiche pas. */
  listerPropositionsTranscript: vi.fn(async () => ({ elements: [] })),
}));
/* Sans ce bouchon, `listerBeneficiaires` part en VRAI `fetch` (la carte
   bénéficiaires effectifs, EN TÊTE, est toujours montée) : la promesse se
   résout hors `act`, et le re-rendu tardif fait crier React sur les
   rappels de ref de Radix. Mesuré : 12 avertissements
   `act(...)` avant ce bouchon, zéro après. */
vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  listerBeneficiaires: vi.fn(),
  designerSignataire: vi.fn(),
  renommerSociete: vi.fn(),
}));

import FicheSociete from "@/pages/FicheSociete";
import { enregistrerFichePatrimoniale, lireFichePatrimoniale } from "@/lib/api";
import { listerBeneficiaires, renommerSociete } from "@/lib/api-base-client";

const SOCIETE = {
  personne: {
    id: "soc-1", nom: "Bellerive Gestion", statut: "prospect",
    nature: "morale", dirigeant_id: "dir-1", societe_origine_id: "ligne-1",
  },
  donnees: {},
  updated_at: "2026-08-25T10:00:00Z",
  bilan_personne_id: null,
};

const DIRIGEANT = {
  personne: {
    id: "dir-1", nom: "Lefort", prenom: "Paul", statut: "client",
    nature: "physique", email: "paul.lefort@exemple.fr", telephone: "0601020304",
  },
  donnees: {
    societes: [{
      id: "ligne-1", nom: "Bellerive Gestion", forme: "SAS",
      nature: "holding", siret: "12345678901234",
      /* UN EXERCICE COMPLET : c'est lui qui tient la reprise du bloc 02.
         Un exercice à deux champs laissait passer le défaut
         - quatre lignes sur huit n'arrivaient jamais à l'écran. */
      exercices: [{
        annee: "2025", chiffreAffaires: "1200000",
        resultatCourantAvantImpot: "300000", impotSocietes: "75000",
        resultatNet: "225000", dividendesDistribues: "100000",
        disponibilites: "800000", bfr: "150000", matelasSecurite: "200000",
      }],
      holdingRevenusCommerciaux: "50000",
      holdingRevenusDividendes: "180000",
      holdingPartCommerciale: "22",
      mandatExerce: "Président",
    }],
  },
  updated_at: "2026-08-25T09:00:00Z",
  bilan_personne_id: null,
};

function monter() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/societe/soc-1/fiche?retour=pipe#societe-identite"]}>
        <Routes>
          <Route path="/societe/:id/fiche" element={<FicheSociete />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.mocked(lireFichePatrimoniale).mockImplementation(
    async (id: string) => (id === "dir-1" ? DIRIGEANT : SOCIETE) as never,
  );
  vi.mocked(enregistrerFichePatrimoniale).mockResolvedValue({
    updated_at: "2026-08-25T10:00:05Z", bilan_personne_id: null,
  } as never);
  vi.mocked(listerBeneficiaires).mockResolvedValue([]);
  vi.mocked(renommerSociete).mockResolvedValue(undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("La fiche société, après découpe", () => {
  it("rend les sept blocs du document, répartis dans leurs onglets", async () => {
    monter();
    // Parties prenantes : le dirigeant et les bénéficiaires effectifs, dans
    // leur onglet. Ce que voit l'écran
    // d'entrée, c'est son entrée de menu - le clic est couvert par
    // `fiche-societe-onglets`.
    expect(await screen.findByRole("button", { name: /Parties prenantes/ })).toBeTruthy();

    fireEvent.click(await screen.findByRole("button", { name: /Identité & fiscalité/ }));
    expect(screen.getByText("Compléments d'identification et qualification fiscale")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Parties prenantes/ }));
    expect(screen.getByText("Le dirigeant")).toBeTruthy();

    // Situation financière : les exercices ; actifs et passifs ont leur onglet.
    fireEvent.click(screen.getByRole("button", { name: /Bilan entreprise/ }));
    expect(screen.queryByText("Trésorerie et capacité de placement")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Actifs/ }));
    expect(screen.getByText("Trésorerie et capacité de placement")).toBeTruthy();
    expect(screen.queryByText("Dettes financières et engagements")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Passifs/ }));
    expect(screen.getByText("Dettes financières et engagements")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Objectifs de l'opération/ }));
    // `{ selector: "h3" }` : le menu latéral, toujours rendu, porte le même
    // libellé que le titre de sa propre carte.
    expect(screen.getByText("Objectifs de l'opération", { selector: "h3" })).toBeTruthy();
  });

  it("lit la qualification chez le dirigeant, sans la recopier", async () => {
    monter();
    // La qualification (bloc 02, forme juridique comprise) vit sur l'onglet
    // Identité & fiscalité, avec le dirigeant.
    fireEvent.click(await screen.findByRole("button", { name: /Identité & fiscalité/ }));
    /** Le bloc 02 se LIT, il ne se stocke pas : une copie divergerait à la
     *  première correction. */
    /* Le nom paraît en MAJUSCULES (`nomComplet`) et DEUX fois : le bouton d'entête et la carte du
       dirigeant. `findAllByText` dit les deux sans figer une position dans
       le DOM. */
    expect(await screen.findAllByText("Paul LEFORT")).not.toHaveLength(0);
    /* La forme se SAISIT ici : valeur du champ, lue sur la ligne d'audit du
       dirigeant, choisie dans un menu. */
    expect(await screen.findByRole("combobox", { name: /Forme juridique/ })).toHaveTextContent("SAS");
  });

  it("la RAISON SOCIALE se corrige depuis l'entête", async () => {
    /** Le nom de la société doit pouvoir se corriger depuis sa fiche. Elle se
     *  nommait à la création et jamais plus : une faute de frappe, ou un nom
     *  écrasé par le miroir d'identité d'un transcript, restait à vie.
     *
     *  Le geste ne passe PAS par l'enregistrement automatique de la fiche :
     *  le nom vit sur la ligne CRM de la morale, pas dans le JSONB. */
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /BELLERIVE GESTION/ }));

    const champ = screen.getByLabelText("Raison sociale");
    fireEvent.change(champ, { target: { value: "  Bellerive Capital  " } });
    fireEvent.keyDown(champ, { key: "Enter" });

    // Épuré des espaces, comme le serveur le fera de son côté.
    await waitFor(() =>
      expect(renommerSociete).toHaveBeenCalledWith("soc-1", "Bellerive Capital"),
    );
  });

  it("un nom inchangé ou vidé n'écrit RIEN", async () => {
    /** Le serveur refuserait le vide (422) ; le dire par un toast d'erreur
     *  ferait passer un simple abandon pour une panne. */
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /BELLERIVE GESTION/ }));

    const champ = screen.getByLabelText("Raison sociale");
    fireEvent.change(champ, { target: { value: "   " } });
    fireEvent.keyDown(champ, { key: "Enter" });

    expect(renommerSociete).not.toHaveBeenCalled();
    // L'entête est revenue à son nom, et à son bouton.
    expect(screen.getByRole("button", { name: /BELLERIVE GESTION/ })).toBeTruthy();
  });

  it("le bloc 02 rend LES HUIT lignes de chiffres, pas la moitié", async () => {
    /** La fiche société portait sa propre liste de champs d'exercice, plus
     *  courte que celle de la saisie : le conseiller renseignait le résultat
     *  courant avant impôt, l'impôt sur les sociétés, le BFR et le matelas
     *  de sécurité à l'audit du dirigeant, et AUCUN des quatre n'arrivait
     *  ici. Quatre chiffres saisis pour rien, sur une fiche qui semblait
     *  complète.
     *
     *  Une seule liste depuis (`lib/exercices-societe`), et elle se SAISIT
     *  ici : `exercices-partages` tient l'écriture, ce test tient
     *  l'affichage des lignes (huit : « Année » retirée, le rang de colonne
     *  suffit). Le seul
     *  exercice stocké est le premier de la liste, donc la colonne N-3. */
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /Bilan entreprise/ }));

    for (const libelle of [
      "Chiffre d'affaires", "Résultat courant avant impôt",
      "Impôt sur les sociétés", "Résultat net", "Dividendes distribués",
      "Disponibilités (ligne du bilan)", "Besoin d'exploitation / BFR",
      "Matelas de sécurité souhaité",
    ]) {
      expect(screen.getByText(libelle)).toBeTruthy();
    }
    // Les montants s'affichent groupés (`ChampMontant`), l'insécable étroit
    // d'`Intl` en séparateur ; le JSONB, lui, garde « 225000 ».
    expect(screen.getByLabelText("Résultat net N-3"))
      .toHaveProperty("value", "225 000");
  });

  it("le volet « si holding » du bloc 02 remonte lui aussi", async () => {
    /** Trois chiffres saisis à l'audit sur une holding (revenus d'activité
     *  commerciale directe, revenus de dividendes, part commerciale du CA)
     *  n'étaient affichés nulle part sur la fiche société. Ce sont eux qui
     *  disent si la holding est animatrice ou pure. */
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /Identité & fiscalité/ }));

    expect(screen.getByText("Si holding")).toBeTruthy();
    expect(
      screen.getByText(/Revenus d'activité commerciale directe/),
    ).toBeTruthy();
    expect(screen.getByText(/Revenus de dividendes/)).toBeTruthy();
    expect(screen.getByDisplayValue("22")).toBeTruthy();
  });

  it("l'enregistrement automatique emporte ce qu'on saisit", async () => {
    monter();
    // Le Code APE vit dans IdentiteFiscalite, sur l'onglet Identité & fiscalité.
    fireEvent.click(await screen.findByRole("button", { name: /Identité & fiscalité/ }));
    const champ = await screen.findByLabelText("Code APE");
    fireEvent.change(champ, { target: { value: "6420Z" } });
    await act(async () => { vi.advanceTimersByTime(2500); });
    // Le minuteur declenche l'envoi, il ne l'accomplit pas : la mutation
    // react-query passe par une file de microtaches que `act` ne vide pas
    // toujours en un tour. Sans cette attente, le rouge sort sous charge et
    // jamais en isolé (même motif dans
    // `fiche-societe-autosave`).
    await waitFor(() => expect(vi.mocked(enregistrerFichePatrimoniale)).toHaveBeenCalled());
    const [, corps] = vi.mocked(enregistrerFichePatrimoniale).mock.calls[0];
    expect((corps as Record<string, unknown>).codeApe).toBe("6420Z");
  });

  it("« Agissant en qualité de » (qualiteRepresentant) survit au retrait du champ voisin", async () => {
    /** Exigence dure : le champ texte libre
     *  « Représentant légal signataire » (`representantLegal`) a disparu,
     *  remplacé par le sélecteur de signataire. « Agissant en qualité de »
     *  reste - c'est le libellé du bulletin assureur, sur sa clé JSONB
     *  propre - et rien ne le vérifiait : il aurait pu partir en silence
     *  avec son voisin. */
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /Identité & fiscalité/ }));
    const champ = await screen.findByLabelText("Agissant en qualité de");
    fireEvent.change(champ, { target: { value: "Président" } });
    await act(async () => { vi.advanceTimersByTime(2500); });
    // Le minuteur declenche l'envoi, il ne l'accomplit pas : la mutation
    // react-query passe par une file de microtaches que `act` ne vide pas
    // toujours en un tour. Sans cette attente, le rouge sort sous charge et
    // jamais en isolé (même motif dans
    // `fiche-societe-autosave`).
    await waitFor(() => expect(vi.mocked(enregistrerFichePatrimoniale)).toHaveBeenCalled());
    const [, corps] = vi.mocked(enregistrerFichePatrimoniale).mock.calls[0];
    expect((corps as Record<string, unknown>).qualiteRepresentant).toBe("Président");
  });

  it("une grille d'avant se relit sans ses lignes vides, et se réenregistre sans elles", async () => {
    /** Une fiche enregistrée avec l'ancienne grille
     *  des sept supports du PDF, trois remplis : l'onglet Bilan entreprise
     *  montre TROIS lignes, et la prochaine écriture ne renvoie que ces
     *  trois-là. Rien de saisi ne se perd. */
    const vide = (support: string) => ({ support, etablissement: "", montant: "", rendement: "", echeance: "" });
    vi.mocked(lireFichePatrimoniale).mockImplementation(async (id: string) =>
      (id === "dir-1" ? DIRIGEANT : {
        ...SOCIETE,
        donnees: {
          tresorerie: [
            { ...vide("Compte courant bancaire"), etablissement: "Banque Exemple", montant: "120000" },
            { ...vide("Compte à terme / DAT"), montant: "250000", echeance: "2027-03" },
            vide("Livret ou compte rémunéré"), vide("OPCVM monétaires"),
            { ...vide("Compte-titres"), etablissement: "Courtier Exemple" },
            vide("Contrat de capitalisation existant"), vide("Autre"),
          ],
        },
      }) as never,
    );
    monter();
    fireEvent.click(await screen.findByRole("button", { name: /^Actifs/ }));
    // Trois supports, trois corbeilles : aucune ligne vide à l'écran.
    expect(screen.getAllByRole("button", { name: /^Supprimer le support/ })).toHaveLength(3);
    expect(screen.queryByLabelText("Établissement Livret ou compte rémunéré")).toBeNull();

    fireEvent.change(screen.getByLabelText("Rendement Compte-titres"), { target: { value: "4 %" } });
    await act(async () => { vi.advanceTimersByTime(2500); });
    const [, corps] = vi.mocked(enregistrerFichePatrimoniale).mock.calls[0];
    const tresorerie = (corps as { tresorerie: { support: string; montant: string }[] }).tresorerie;
    expect(tresorerie.map((l) => l.support)).toEqual([
      "Compte courant bancaire", "Compte à terme / DAT", "Compte-titres",
    ]);
    expect(tresorerie[1].montant).toBe("250000");
  });
});
