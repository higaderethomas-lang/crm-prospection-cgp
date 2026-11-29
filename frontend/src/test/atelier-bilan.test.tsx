/**
 * L'atelier du bilan à signer : ce qui manque, l'aperçu, le PDF.
 *
 * Ce que ces tests tiennent : le verdict de complétude vient du SERVEUR (le
 * même que celui imprimé sur l'exemplaire de travail), la saisie écrit dans
 * la fiche par le `set` de la fiche, et le bloc rempli disparaît de la liste
 * à la revérification. Et l'aperçu du document figé s'affiche DANS LA PAGE, sans onglet ni geste de
 * fermeture.
 */
import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AtelierBilan } from "@/components/crm/AtelierBilan";

const apercu = vi.fn();
const blobPdf = vi.fn();

vi.mock("@/lib/api-bilan", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api-bilan")>();
  return {
    ...original,
    apercuDuBilan: (id: string) => apercu(id),
  };
});

vi.mock("@/lib/api-enveloppes", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api-enveloppes")>();
  return {
    ...original,
    urlBlobPdfDocument: (id: string) => blobPdf(id),
  };
});

const lister = vi.fn();
const creer = vi.fn();
const finaliser = vi.fn();
const recomposer = vi.fn();

vi.mock("@/lib/api-reglementaire", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api-reglementaire")>();
  return {
    ...original,
    listerDocumentsGeneres: () => lister(),
    creerDocumentGenere: (...args: unknown[]) => creer(...args),
    finaliserDocumentGenere: (...args: unknown[]) => finaliser(...args),
    recomposerDocumentGenere: (...args: unknown[]) => recomposer(...args),
  };
});

const OBJECTIFS = ["Préparer la retraite", "Réduire la fiscalité"] as const;

function afficher(
  manques: { cle: string; libelle: string }[],
  valeurs: Record<string, unknown> = {},
  poser = vi.fn(),
  onRetour = vi.fn(),
  ecrit?: boolean,
) {
  apercu.mockResolvedValue({
    contenu_html: "<html><body>Votre situation patrimoniale</body></html>",
    manques,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (ecrit !== undefined) client.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  render(
    <QueryClientProvider client={client}>
      <AtelierBilan
        personneId="p1"
        valeurs={valeurs}
        poser={poser}
        editeurRevenus={<div data-testid="editeur-revenus">Bloc revenus</div>}
        objectifsProposes={OBJECTIFS}
        onAllerA={vi.fn()}
        onRetour={onRetour}
      />
    </QueryClientProvider>,
  );
  return poser;
}

/** L'atelier BRANCHÉ SUR UN VRAI ÉTAT, comme la fiche le branche.
 *
 *  Le harnais `afficher` ci-dessus fige `valeurs` et espionne `poser` : il
 *  vérifie ce que l'atelier DEMANDE d'écrire, jamais ce que l'écran devient
 *  ensuite. C'est ce qui a laissé passer un défaut : « Ajouter
 *  un objectif » écrivait bien une ligne vierge, et le rendu suivant la
 *  filtrait avant de l'afficher - le bouton semblait mort. Ce harnais-ci
 *  reboucle, comme `FicheClient`. */
function AtelierAvecEtat({ initial }: { initial: unknown }) {
  const [valeurs, setValeurs] = useState<Record<string, unknown>>({
    objectifs: initial,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={client}>
      <AtelierBilan
        personneId="p1"
        valeurs={valeurs}
        poser={(cle, valeur) => setValeurs((e) => ({ ...e, [cle]: valeur }))}
        editeurRevenus={<div data-testid="editeur-revenus">Bloc revenus</div>}
        objectifsProposes={OBJECTIFS}
        onAllerA={vi.fn()}
        onRetour={vi.fn()}
      />
    </QueryClientProvider>
  );
}

function afficherAvecEtat(initial: unknown = []) {
  apercu.mockResolvedValue({
    contenu_html: "<html><body>Votre situation patrimoniale</body></html>",
    manques: [{ cle: "objectifs", libelle: "Objectifs du client" }],
  });
  render(<AtelierAvecEtat initial={initial} />);
}

beforeEach(() => {
  apercu.mockReset();
  blobPdf.mockReset();
  blobPdf.mockImplementation(async (id: string) => `blob:document-${id}`);
  lister.mockReset();
  lister.mockResolvedValue({ elements: [] });
  creer.mockReset();
  creer.mockResolvedValue({ id: "d1" });
  finaliser.mockReset();
  recomposer.mockReset();
  recomposer.mockResolvedValue({ id: "d1" });
});

describe("Atelier du bilan", () => {
  it("liste ce qui manque, tel que le serveur le dit", async () => {
    afficher([
      { cle: "revenus", libelle: "Revenus du foyer" },
      { cle: "objectifs", libelle: "Objectifs du client" },
    ]);

    expect(await screen.findByText("Revenus du foyer")).toBeInTheDocument();
    expect(screen.getByText("Objectifs du client")).toBeInTheDocument();
  });

  it("monte le MÊME éditeur de revenus que l'onglet Revenus", async () => {
    afficher([{ cle: "revenus", libelle: "Revenus du foyer" }]);

    expect(await screen.findByTestId("editeur-revenus")).toBeInTheDocument();
  });

  it("écrit les charges dans la fiche, pas dans un état à lui", async () => {
    const poser = afficher([{ cle: "charges", libelle: "Charges courantes" }]);

    const champ = await screen.findByLabelText("Impôt sur le revenu");
    fireEvent.change(champ, { target: { value: "12 000" } });

    expect(poser).toHaveBeenCalledWith("impotRevenu", "12 000");
  });

  it("les charges d'emprunt ne se saisissent ici que si le bloc Crédits est vide", async () => {
    /* Dès qu'un crédit existe, la charge
       d'emprunt vient du bloc Crédits et la case d'avant n'est plus
       lue. La proposer quand même faisait saisir un montant ignoré. */
    afficher(
      [{ cle: "charges", libelle: "Charges courantes" }],
      { credits: [{ id: "c1", type: "immo_rp", libelle: "Résidence" }] },
    );

    await screen.findByLabelText("Impôt sur le revenu");
    expect(screen.queryByLabelText("Charges d'emprunt (annuel)")).toBeNull();
    // Le champ cède la place au bloc Crédits, et l'écran le dit en trois mots
    // (la phrase est courte mais présente, sinon le champ disparaît sans
    // explication).
    expect(screen.getByText("Charges d'emprunt (annuel) : bloc Crédits.")).toBeInTheDocument();
  });

  it("sans crédit saisi, la case des charges d'emprunt reste", async () => {
    afficher([{ cle: "charges", libelle: "Charges courantes" }], { credits: [] });

    expect(await screen.findByLabelText("Charges d'emprunt (annuel)")).toBeInTheDocument();
    expect(screen.queryByText(/repris du bloc Crédits/i)).toBeNull();
  });

  it("ajoute une ligne d'objectif et la pose dans la fiche", async () => {
    /** Un objectif est une LIGNE : libellé,
     *  horizon, montant. L'atelier monte le même tableau que l'onglet
     *  Objectifs, il n'en demande donc ni plus ni moins. */
    const poser = afficher(
      [{ cle: "objectifs", libelle: "Objectifs du client" }],
      { objectifs: [] },
    );

    fireEvent.click(await screen.findByRole("button", { name: /Ajouter un objectif/ }));

    expect(poser).toHaveBeenCalledWith("objectifs", [
      expect.objectContaining({ libelle: "", horizon: "", montant: "" }),
    ]);
  });

  it("la ligne ajoutée RESTE à l'écran, une fois rebouclée dans la fiche", async () => {
    /** Défaut corrigé : l'atelier reconvertit `valeurs.objectifs` à
     *  chaque rendu, et la ligne vierge était filtrée avant d'être
     *  affichée - le bouton semblait mort. Une ligne posée est une ligne
     *  qu'on n'a pas encore remplie, pas du bruit. */
    afficherAvecEtat([]);

    fireEvent.click(await screen.findByRole("button", { name: /Ajouter un objectif/ }));

    expect(await screen.findByLabelText("Objectif 1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Ajouter un objectif/ }));
    expect(await screen.findByLabelText("Objectif 2")).toBeInTheDocument();
  });

  it("revenir à la liste garde l'horizon et le montant de la ligne", async () => {
    /** « Choisir dans la liste » vide le LIBELLÉ, il ne détruit pas la
     *  ligne : le montant déjà saisi resterait sinon sur le carreau. */
    afficherAvecEtat([
      { libelle: "Acquérir les murs", horizon: "Long terme (> 8 ans)", montant: "50000" },
    ]);

    fireEvent.click(
      await screen.findByRole("button", { name: /^Choisir Acquérir les murs dans la liste$/ }),
    );

    /* L'atelier n'affiche plus le montant (mêmes
       colonnes que l'onglet Objectifs) ; l'horizon reste sur la ligne. */
    expect(await screen.findByRole("combobox", { name: "Horizon de l'objectif 1" })).toHaveTextContent("Long terme (> 8 ans)");
  });

  /* « Ajouter » dans l'en-tête du bloc, à côté de « Gérer en détail ».
     Priorité, objectif, horizon, comme l'onglet Objectifs. La liste dit
     qu'elle est celle du document. */
  it("les objectifs de l'atelier : « Ajouter » en tête de bloc, les colonnes de l'onglet", async () => {
    afficher([{ cle: "objectifs", libelle: "Objectifs du client" }], { objectifs: [{ libelle: "Préparer la retraite", horizon: "", montant: "" }] });
    const ajouter = await screen.findByRole("button", { name: "Ajouter un objectif" });
    expect(ajouter).toHaveTextContent(/^Ajouter$/);
    expect(ajouter.parentElement?.contains(screen.getByRole("button", { name: "Gérer en détail" }))).toBe(true);
    expect(screen.queryByText("Montant envisagé")).toBeNull();
    expect(screen.getByText("Horizon de placement")).toBeInTheDocument();
    expect(screen.getByText("Ce qui reste à compléter pour le document")).toBeInTheDocument();
  });

  it("relit les objectifs d'une fiche d'avant le tableau", async () => {
    afficher(
      [{ cle: "objectifs", libelle: "Objectifs du client" }],
      { objectifs: ["Préparer la retraite"] },
    );

    expect(await screen.findByRole("button", { name: /Supprimer l'objectif Préparer la retraite/ }))
      .toBeInTheDocument();
  });

  it("dit que le bilan est complet quand le serveur ne signale rien", async () => {
    afficher([]);

    /* « Le document », pas « le bilan » : la jauge de
       complétude du bilan (champs indispensables) est une autre liste. */
    expect(await screen.findByText(/le document est complet/i)).toBeInTheDocument();
    // Une fois, pas deux (pas de « Le bilan est complet / Bilan complet. »).
    expect(screen.getAllByText(/(document|bilan) (est )?complet/i)).toHaveLength(1);
    expect(screen.queryByText(/le bilan est complet/i)).toBeNull();
  });

  it("l'état civil incomplet mène à son onglet", async () => {
    afficher([{ cle: "etat_civil", libelle: "État civil d'Eileen RENAUD" }]);

    expect(await screen.findByText("État civil d'Eileen RENAUD")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Gérer en détail" })).toBeInTheDocument();
  });

  it("affiche l'aperçu du serveur dans une iframe isolée", async () => {
    afficher([]);

    const cadre = await screen.findByTitle("Aperçu du bilan patrimonial");
    expect(cadre).toHaveAttribute("sandbox", "");
    expect(cadre.getAttribute("srcdoc")).toContain("Votre situation patrimoniale");
  });

  it("affiche le document figé dans la page, sans onglet ni geste de fermeture", async () => {
    /* Le PDF ne s'ouvre plus dans une fenêtre qu'il faut refermer. Le document figé se lit sous la
       carte, par son PDF officiel, celui qui part en signature. */
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "finalise" }],
    });
    afficher([]);

    const cadre = await screen.findByTitle("Aperçu du document figé");
    expect(cadre).toHaveAttribute("src", "blob:document-d1");
    expect(blobPdf).toHaveBeenCalledWith("d1");
    // Le PDF du jour ne s'ouvre plus dans un onglet, et rien n'est à fermer.
    expect(screen.queryByRole("button", { name: /aperçu pdf/i })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    // L'aperçu du jour laisse la place au document figé : un seul cadre.
    expect(screen.queryByTitle("Aperçu du bilan patrimonial")).toBeNull();
    /* La phrase « il ne bouge plus, même si la fiche change » est retirée
       (plus de texte gris purement descriptif).
       Le TITRE du bloc dit lequel des deux états on regarde, et c'est ce que
       ce test mesure désormais. */
    expect(screen.getByText("Le document")).toBeInTheDocument();
    expect(screen.queryByText(/il ne bouge plus/i)).toBeNull();
  });

  it("tant que rien n'est figé, l'aperçu suit la fiche et aucun PDF ne s'ouvre", async () => {
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "brouillon" }],
    });
    afficher([]);

    expect(await screen.findByTitle("Aperçu du bilan patrimonial")).toBeInTheDocument();
    expect(screen.queryByTitle("Aperçu du document figé")).toBeNull();
    expect(screen.queryByRole("button", { name: /aperçu pdf/i })).toBeNull();
    expect(blobPdf).not.toHaveBeenCalled();
  });

  it("offre le geste qui vient, et lui seul", async () => {
    afficher([]);

    const bouton = await screen.findByRole("button", { name: "Générer - le bilan patrimonial" });
    fireEvent.click(bouton);

    await waitFor(() => expect(creer).toHaveBeenCalledWith("p1", "bilan_patrimonial"));
  });

  it("« Générer » recompose D'ABORD, puis finalise", async () => {
    /** Même défaut que le DER : un brouillon
     *  né avant que le bilan soit composé, ou périmé par une saisie faite
     *  depuis le Générer, a un `contenu_html` vide ou obsolète - le
     *  recomposer juste avant de figer le répare, sans quoi le serveur
     *  refuse en 422 « aucun texte à rendre ». */
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "brouillon" }],
    });
    finaliser.mockResolvedValue({ id: "d1", statut: "finalise" });
    afficher([]);

    fireEvent.click(await screen.findByRole("button", { name: "Générer - le bilan patrimonial" }));

    await waitFor(() => expect(recomposer).toHaveBeenCalledWith("d1"));
    expect(finaliser).toHaveBeenCalledWith("d1");
    expect(recomposer.mock.invocationCallOrder[0])
      .toBeLessThan(finaliser.mock.invocationCallOrder[0]);
  });

  it("une recomposition en échec n'appelle pas Finaliser", async () => {
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "brouillon" }],
    });
    recomposer.mockRejectedValue(new Error("échec réseau"));
    afficher([]);

    fireEvent.click(await screen.findByRole("button", { name: "Générer - le bilan patrimonial" }));

    await waitFor(() => expect(recomposer).toHaveBeenCalled());
    expect(finaliser).not.toHaveBeenCalled();
  });

  it("propose d'ouvrir ET de télécharger dès que le document est figé", async () => {
    /* Sans eux, le conseiller repartait avec l'aperçu du jour alors que le
       document figé dit peut-être autre chose : deux PDF qui divergent,
       dont un seul part en signature.
       LES DEUX GESTES sont en tête du bloc et non dans une carte de plus sous l'aperçu. */
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "finalise" }],
    });
    afficher([]);

    expect(
      await screen.findByRole("button", {
        name: "Ouvrir le bilan patrimonial dans un nouvel onglet",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Télécharger le bilan patrimonial" }),
    ).toBeInTheDocument();
  });

  it("n'offre pas de PDF officiel tant que rien n'est figé", async () => {
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "brouillon" }],
    });
    afficher([]);

    await screen.findByTitle("Aperçu du bilan patrimonial");
    expect(screen.queryByRole("button", { name: /document figé/i })).toBeNull();
  });

  it("un document figé ne s'envoie pas d'ici, et la flèche seule ramène", async () => {
    /* Un seul point de sortie pour les signatures, l'onglet conformité ;
       DER, questionnaires et bilan en UNE enveloppe. L'atelier envoyait le bilan seul.

       LE RENVOI EN BAS DE PAGE EST RETIRÉ : il doublait le retour en
       arrière. Il ne reste que la flèche du haut, qui fait la même
       chose. */
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "finalise" }],
    });
    const onRetour = vi.fn();
    afficher([], {}, vi.fn(), onRetour);

    await screen.findByRole("button", { name: "Télécharger le bilan patrimonial" });
    expect(screen.queryByRole("button", { name: /envoyer en signature/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /aller à la conformité client/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Retour à la conformité client$/ }));
    expect(onRetour).toHaveBeenCalled();
  });

  it("un statut inconnu ne casse pas l'écran", async () => {
    /* La phrase d'état est retirée : ce que
       ce test tient est qu'un statut hors table ne fait ni écran blanc ni
       geste inventé - l'aperçu du document figé se rend, et rien d'autre
       n'est proposé. */
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "en_orbite" }],
    });
    afficher([]);

    expect(await screen.findByTitle("Aperçu du document figé")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /générer|figer|produire/i })).toBeNull();
  });

  it("un document déjà parti n'attend plus de geste ici", async () => {
    lister.mockResolvedValue({
      elements: [{ id: "d1", type: "bilan_patrimonial", statut: "envoye_signature" }],
    });
    afficher([]);

    expect(await screen.findByTitle("Aperçu du document figé")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /générer|figer|produire|envoyer/i })).toBeNull();
  });

  it("se recompose quand la fiche s'enregistre, sans second geste", async () => {
    /* La fiche s'enregistre toute seule après chaque saisie. L'atelier
       tenait son verdict jusqu'à ce qu'on clique « Revérifier » : le
       conseiller remplissait un bloc et le voyait rester « à compléter »
       sous ses yeux. */
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    apercu.mockResolvedValue({
      contenu_html: "<html></html>",
      manques: [{ cle: "charges", libelle: "Charges courantes" }],
    });
    const { rerender } = render(
      <QueryClientProvider client={client}>
        <AtelierBilan
          personneId="p1" valeurs={{}} poser={vi.fn()}
          editeurRevenus={<div />} objectifsProposes={OBJECTIFS}
          onAllerA={vi.fn()} onRetour={vi.fn()} versionFiche={1}
        />
      </QueryClientProvider>,
    );
    await screen.findByText("Charges courantes");

    apercu.mockResolvedValue({ contenu_html: "<html></html>", manques: [] });
    rerender(
      <QueryClientProvider client={client}>
        <AtelierBilan
          personneId="p1" valeurs={{}} poser={vi.fn()}
          editeurRevenus={<div />} objectifsProposes={OBJECTIFS}
          onAllerA={vi.fn()} onRetour={vi.fn()} versionFiche={2}
        />
      </QueryClientProvider>,
    );

    await waitFor(() =>
      expect(screen.getByText(/le document est complet/i)).toBeInTheDocument(),
    );
  });

  it("revérifie auprès du serveur, il ne devine pas", async () => {
    afficher([{ cle: "charges", libelle: "Charges courantes" }]);
    await screen.findByText("Charges courantes");

    apercu.mockResolvedValue({ contenu_html: "<html></html>", manques: [] });
    fireEvent.click(screen.getByRole("button", { name: /revérifier maintenant/i }));

    await waitFor(() =>
      expect(screen.getByText(/le document est complet/i)).toBeInTheDocument(),
    );
  });
});

describe("l'atelier du bilan en lecture pour le responsable conformité", () => {
  it("ce qui manque se lit sans se saisir, et rien ne se génère", async () => {
    afficher([{ cle: "charges", libelle: "Charges courantes" }], {}, vi.fn(), vi.fn(), false);
    expect(await screen.findByLabelText("Impôt sur le revenu")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Gérer en détail" })).not.toBeDisabled();
    await waitFor(() => expect(lister).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /^Générer/ })).toBeNull();
  });
});
