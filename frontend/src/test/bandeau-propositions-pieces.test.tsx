/**
 * Ce que la lecture d'une pièce déposée fait remonter s'arbitre en tête de
 * la section du bilan où le champ se corrige, comme pour les rendez-vous.
 * Deux différences : la source est le NOM DE LA PIÈCE (pas une citation),
 * et seul ce qui s'écrit sur la fiche se montre : Valider ou Refuser.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

import { BandeauPropositionsPieces } from "@/components/crm/BandeauPropositionsPieces";
import * as apiDepot from "@/lib/api-lien-depot";
import type { PropositionPiece } from "@/lib/api-lien-depot";

function renderAvecQuery(ui: React.ReactElement, ecrit?: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) client.setQueryData(cleMoi(), {
      id: "u-conformite", email: "conformite@exemple.fr", nom: "BERTRAND", prenom: "Hélène",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  const rendu = render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return { client, ...rendu };
}

function proposition(surcharges: Partial<PropositionPiece> = {}): PropositionPiece {
  return {
    id: "prop1",
    piece_id: "piece1",
    nom_fichier: "cni-lambert.pdf",
    champ: "date_naissance",
    champ_cible: true,
    valeur: "1894-05-08",
    statut: "proposee",
    cree_le: "2026-08-17T09:00:00Z",
    traite_le: null,
    ...surcharges,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("BandeauPropositionsPieces", () => {
  it("rend les propositions de sa section, avec la pièce d'origine", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    expect(await screen.findByText("Date de naissance")).toBeInTheDocument();
    expect(screen.getByText("1894-05-08")).toBeInTheDocument();
    expect(screen.getByText("lu sur cni-lambert.pdf")).toBeInTheDocument();
  });

  /* Le routage par section est celui des rendez-vous (lib/champs-bilan) :
     les champs d'un avis d'imposition partent d'eux-mêmes dans la section
     Fiscalité. */
  it("filtre sur sa section", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [
        proposition(),
        proposition({ id: "prop2", champ: "nbParts", valeur: "2.5", nom_fichier: "avis-2025.pdf" }),
      ],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("Nombre de parts fiscales")).toBeInTheDocument();
    expect(screen.queryByText("Date de naissance")).not.toBeInTheDocument();
  });

  it("aucune proposition pour la section : le bandeau ne se rend pas", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    const { container } = renderAvecQuery(
      <BandeauPropositionsPieces personneId="p1" section="patrimoine" />,
    );

    await waitFor(() => expect(apiDepot.listerPropositionsPieces).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("une proposition déjà tranchée ne revient pas à l'écran", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [
        proposition({ statut: "acceptee", traite_le: "2026-08-17T10:00:00Z" }),
        proposition({ id: "prop2", champ: "ville", valeur: "Lyon", statut: "refusee" }),
      ],
    });
    const { container } = renderAvecQuery(
      <BandeauPropositionsPieces personneId="p1" section="etat-civil" />,
    );

    await waitFor(() => expect(apiDepot.listerPropositionsPieces).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("Valider appelle la route d'acceptation puis invalide la fiche et les listes", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    const accepter = vi
      .spyOn(apiDepot, "accepterPropositionPiece")
      .mockResolvedValue(proposition({ statut: "acceptee" }));
    const { client } = renderAvecQuery(
      <BandeauPropositionsPieces personneId="p1" section="etat-civil" />,
    );
    const spy = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(await screen.findByRole("button", { name: "Valider" }));

    await waitFor(() => expect(accepter).toHaveBeenCalledWith("prop1"));
    const cles = spy.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
    // Le préfixe « crm » porte la liste des propositions et le compteur de
    // la section des pièces.
    expect(cles).toContain(JSON.stringify(["crm"]));
    // Toutes les fiches : l'écran d'un foyer montre celle du porteur.
    expect(cles).toContain(JSON.stringify(["fiche-patrimoniale"]));
  });

  it("Refuser fait disparaître la ligne", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces")
      .mockResolvedValueOnce({ elements: [proposition()] })
      .mockResolvedValue({ elements: [] });
    const refuser = vi
      .spyOn(apiDepot, "refuserPropositionPiece")
      .mockResolvedValue(proposition({ statut: "refusee" }));
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    fireEvent.click(await screen.findByRole("button", { name: "Refuser" }));

    await waitFor(() => expect(refuser).toHaveBeenCalledWith("prop1"));
    await waitFor(() =>
      expect(screen.queryByText("Date de naissance")).not.toBeInTheDocument(),
    );
  });

  /* Une information sans champ sur la fiche ne se montre pas, et il n'y a
     pas de geste « Vu ». Le back ne la sert pas ; le front ne la rend pas
     non plus. */
  it("une information sans champ ne se montre pas : carte absente, plus de « Vu »", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [
        proposition({ champ: "date_expiration", champ_cible: false, valeur: "2031-03-04" }),
        proposition({ id: "prop2", champ: "date_document", champ_cible: false, valeur: "2026-04-19" }),
      ],
    });
    const { container } = renderAvecQuery(
      <BandeauPropositionsPieces personneId="p1" section="etat-civil" />,
    );

    await waitFor(() => expect(apiDepot.listerPropositionsPieces).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole("button", { name: "Vu" })).not.toBeInTheDocument();
    expect(screen.queryByText(/rien à écrire sur la fiche/)).not.toBeInTheDocument();
  });

  /* Repli : un champ que le front ne sait pas encore nommer s'arbitre quand
     même (dans l'état civil), en clé brute. Un défaut visible, jamais une
     proposition perdue. */
  it("un champ inconnu s'affiche en clé brute, sans casser", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition({ champ: "numero_fiscal", valeur: "1 89 05 75 116 001" })],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    expect(await screen.findByText("numero_fiscal")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Valider" })).toBeInTheDocument();
  });

  /* L'état civil arrive découpé et remis en casse
     d'écriture, mais une pièce translittère et ne porte pas les accents. On
     ne les invente pas côté serveur ; on dit au conseiller de les remettre. */
  it("l'état civil lu sur une pièce annonce ce qu'elle ne porte pas", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [
        proposition({ champ: "prenom", valeur: "Bernard" }),
        proposition({
          id: "prop2", champ: "personne1.autresPrenoms", valeur: "Andre",
        }),
      ],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    expect(await screen.findByText("Bernard")).toBeInTheDocument();
    expect(screen.getByText("Autres prénoms (personne 1)")).toBeInTheDocument();
    // Pas d'avertissement : la valeur lue
    // s'affiche, le conseiller la corrige s'il le faut.
    expect(screen.queryByText(/ne porte pas les accents/)).toBeNull();
  });

  it("une proposition qui n'est pas de l'état civil n'affiche pas la note", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition({ champ: "nbParts", valeur: "2.5" })],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="fiscalite" />);

    expect(await screen.findByText("Nombre de parts fiscales")).toBeInTheDocument();
    expect(screen.queryByText(/ne porte pas les accents/)).not.toBeInTheDocument();
  });

  /* Le bouton rétrécirait si la roue remplaçait son texte. Le libellé reste en place, invisible, la roue
     par-dessus ; le nom accessible reste « Valider », une seule fois. */
  it("pendant l'envoi, « Valider » garde sa largeur et son nom, roue par-dessus", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    vi.spyOn(apiDepot, "accepterPropositionPiece").mockReturnValue(new Promise(() => {}));
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    fireEvent.click(await screen.findByRole("button", { name: "Valider" }));

    const bouton = await screen.findByRole("button", { name: "Valider", busy: true });
    const libelle = Array.from(bouton.querySelectorAll("span")).find(
      (s) => s.textContent === "Valider" && s.classList.contains("invisible"),
    );
    expect(libelle).toBeDefined();
    expect(bouton.querySelector(".animate-spin")?.closest(".absolute")).not.toBeNull();
  });

  it("les actions gèlent pendant le rechargement des propositions", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces")
      .mockResolvedValueOnce({ elements: [proposition()] })
      .mockReturnValue(new Promise(() => {}));
    vi.spyOn(apiDepot, "accepterPropositionPiece")
      .mockResolvedValue(proposition({ statut: "acceptee" }));
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    fireEvent.click(await screen.findByRole("button", { name: "Valider" }));

    // Tant que le GET n'a pas rendu, la ligne est encore là : un second
    // clic finirait en 409 `deja_traitee` (même garde que pour les rendez-vous).
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Refuser" })).toBeDisabled(),
    );
  });
});

/* L'adresse lue sur un justificatif : une ligne qui REMPLACE
   l'adresse du domicile ; la carte dit ce qu'elle remplace. */
describe("Valider ou Refuser l'adresse lue", () => {
  const adresse = proposition({
    id: "adr1", champ: "adresse",
    valeur: "99, RUE DE CLIGNANCOURT, 75018 PARIS",
    valeur_actuelle: "12 rue de la Paix, 75002 Paris",
    nom_fichier: "Facture_nouveau_logement.pdf",
  });

  it("affiche la nouvelle valeur et celle qu'elle remplace", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({ elements: [adresse] });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    expect(await screen.findByText("Adresse")).toBeInTheDocument();
    expect(screen.getByText("99, RUE DE CLIGNANCOURT, 75018 PARIS")).toBeInTheDocument();
    expect(screen.getByText(/au lieu de « 12 rue de la Paix, 75002 Paris »/)).toBeInTheDocument();
    expect(screen.getByText("lu sur Facture_nouveau_logement.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Vu" })).not.toBeInTheDocument();
  });

  it("une case vide n'annonce rien à remplacer", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [{ ...adresse, valeur_actuelle: null }],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    expect(await screen.findByText("99, RUE DE CLIGNANCOURT, 75018 PARIS")).toBeInTheDocument();
    expect(screen.queryByText(/au lieu de/)).not.toBeInTheDocument();
  });

  it("Valider appelle accepter, Refuser appelle refuser", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({ elements: [adresse] });
    const accepter = vi.spyOn(apiDepot, "accepterPropositionPiece")
      .mockResolvedValue({ ...adresse, statut: "acceptee" });
    const refuser = vi.spyOn(apiDepot, "refuserPropositionPiece")
      .mockResolvedValue({ ...adresse, statut: "refusee" });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />);

    fireEvent.click(await screen.findByRole("button", { name: "Valider" }));
    await waitFor(() => expect(accepter).toHaveBeenCalledWith("adr1"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Refuser" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Refuser" }));
    await waitFor(() => expect(refuser).toHaveBeenCalledWith("adr1"));
  });
});

describe("le bandeau des pièces se lit pour le responsable conformité", () => {
  it("la proposition reste lisible, ses gestes sont éteints", async () => {
    vi.spyOn(apiDepot, "listerPropositionsPieces").mockResolvedValue({
      elements: [proposition()],
    });
    renderAvecQuery(<BandeauPropositionsPieces personneId="p1" section="etat-civil" />, false);
    expect(await screen.findByText("Date de naissance")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Valider" })).toBeDisabled();
  });
});
