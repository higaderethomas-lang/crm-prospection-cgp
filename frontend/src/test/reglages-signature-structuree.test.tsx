/**
 * Carte « Signature de mail », version détaillée.
 *
 * Le CGP remplit des champs, le serveur assemble : ces tests figent ce que
 * l'écran ENVOIE au serveur et ce qu'il montre de sa réponse. Ils ne
 * vérifient pas la mise en page du HTML, qui appartient au back
 * (`backend/tests/test_signature_structuree.py`) : la dupliquer ici
 * créerait une deuxième vérité.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { CartesMailsRdv } from "@/components/reglages/CartesMailsRdv";
import * as api from "@/lib/api-reglages";
import { ApiError } from "@/lib/api";

const HTML_ASSEMBLE =
  '<table role="presentation"><tr><td>Wilfrid BOUVIER</td></tr></table>';

const STRUCTUREE: api.SignatureStructuree = {
  nom: "Wilfrid BOUVIER",
  titres: ["Associé et Co-fondateur"],
  photo_url: "https://cabinet.test/api/v1/images-signature/photo",
  logo_url: "",
  email: "w.bouvier@cabinet.test",
  telephone: "06 12 34 56 78",
  adresse: "12 rue de la Bourse, 75002 Paris",
  site_web: "https://cabinet.test",
  liens_sociaux: [{ libelle: "LinkedIn", url: "https://linkedin.test/wilfrid" }],
  distinction: {
    surtitre: "Trophée or 2026",
    titre: "Meilleur Groupement",
    sous_titre: "Trophées du Patrimoine",
  },
  mentions_legales: "CABINET GARNIER SAS, ORIAS n° 00000000.",
};

function reglages(
  signature: Partial<api.SignatureMail> = {},
): api.ReglagesMailsRdv {
  return {
    signature: {
      texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier",
      personnalisee: false,
      html: "Wilfrid BOUVIER<br>Gérant privé - Cabinet Garnier",
      structuree: null,
      mentions_cabinet: "",
      ...signature,
    },
    variables: [],
    modeles: [],
  };
}

// Ce fichier n'exerce que la signature : rubrique fixe (le rail de Réglages
// ne monte pas les deux cartes ensemble).
function renderCartes() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CartesMailsRdv rubrique="signature" />
    </QueryClientProvider>,
  );
}

/** Ouvre le formulaire détaillé depuis l'état « pas de signature
 *  structurée » (le cas de tous les CGP au premier passage). */
async function composer() {
  fireEvent.click(await screen.findByRole("button", { name: /Composer une signature/ }));
}

/** Déplie le formulaire d'un CGP qui a DÉJÀ une signature structurée.
 *  Replié par défaut : ses quinze champs pousseraient sinon tout le reste
 *  des Réglages vers le bas. */
async function deplier() {
  fireEvent.click(await screen.findByRole("button", { name: "Modifier" }));
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("Signature détaillée", () => {
  it("l'aperçu affiche le HTML DU SERVEUR, pas une imitation locale", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ html: HTML_ASSEMBLE, structuree: STRUCTUREE, personnalisee: true }),
    );
    renderCartes();
    const apercu = (await screen.findByTitle(
      "Aperçu de la signature",
    )) as HTMLIFrameElement;
    expect(apercu.getAttribute("srcdoc")).toBe(HTML_ASSEMBLE);
    // Isolé : même si l'assembleur régressait, rien ne s'exécuterait dans
    // la session du CGP.
    expect(apercu.getAttribute("sandbox")).toBe("");
  });

  it("l'aperçu se présente sans texte pédagogique (3e passe)", async () => {
    // La phrase sur les images distantes et la parenthèse « mis à jour à
    // l'enregistrement » sont supprimées : l'aperçu se suffit.
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes();
    await screen.findByTitle("Aperçu de la signature");
    expect(screen.getByText("Aperçu")).toBeInTheDocument();
    expect(screen.queryByText(/masquent les images distantes/)).toBeNull();
    expect(screen.queryByText(/mis à jour à l'enregistrement/)).toBeNull();
  });

  it("prévient que la photo ronde sera carrée dans Outlook", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes();
    await composer();
    // En infobulle sur le libellé « Photo du conseiller » : l'icône porte le
    // texte en nom accessible.
    expect(
      await screen.findByRole("button", { name: /carrée dans Outlook sur PC/ }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/carrée dans Outlook sur PC/)).toBeNull();
  });

  it("réalimente le formulaire avec les champs enregistrés", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    renderCartes();
    await deplier();
    const nom = (await screen.findByLabelText("Nom affiché")) as HTMLInputElement;
    expect(nom.value).toBe("Wilfrid BOUVIER");
    expect((screen.getByLabelText("Titre 1") as HTMLInputElement).value).toBe(
      "Associé et Co-fondateur",
    );
    expect((screen.getByLabelText("E-mail") as HTMLInputElement).value).toBe(
      "w.bouvier@cabinet.test",
    );
    expect((screen.getByLabelText("Réseau 1") as HTMLInputElement).value).toBe(
      "LinkedIn",
    );
    expect((screen.getByLabelText("Intitulé") as HTMLInputElement).value).toBe(
      "Meilleur Groupement",
    );
  });

  it("enregistre les champs saisis", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserSignatureStructuree").mockResolvedValue({
      texte: "Wilfrid BOUVIER",
      personnalisee: true,
      html: HTML_ASSEMBLE,
      structuree: { ...STRUCTUREE, titres: [], liens_sociaux: [], distinction: null },
      mentions_cabinet: "",
    });
    renderCartes();
    await composer();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid BOUVIER" },
    });
    fireEvent.change(screen.getByLabelText("Téléphone"), {
      target: { value: "06 12 34 56 78" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith(
        expect.objectContaining({
          nom: "Wilfrid BOUVIER",
          telephone: "06 12 34 56 78",
        }),
      ),
    );
  });

  it("le nom est obligatoire : sans lui, on ne peut pas enregistrer", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes();
    await composer();
    const bouton = await screen.findByRole("button", {
      name: "Enregistrer",
    });
    expect(bouton).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Nom affiché"), {
      target: { value: "Wilfrid BOUVIER" },
    });
    expect(bouton).not.toBeDisabled();
  });

  it("ajoute et retire un titre", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    renderCartes();
    await composer();
    fireEvent.click(await screen.findByRole("button", { name: /Ajouter un titre/ }));
    fireEvent.change(screen.getByLabelText("Titre 1"), {
      target: { value: "Responsable de réseau" },
    });
    expect((screen.getByLabelText("Titre 1") as HTMLInputElement).value).toBe(
      "Responsable de réseau",
    );
    fireEvent.click(screen.getByRole("button", { name: /Retirer le titre 1/ }));
    expect(screen.queryByLabelText("Titre 1")).not.toBeInTheDocument();
  });

  it("téléverse un logo et pose l'URL rendue par le serveur", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    const televerser = vi.spyOn(api, "televerserImageSignature").mockResolvedValue({
      id: "img-1",
      url: "https://cabinet.test/api/v1/images-signature/img-1",
      mime: "image/png",
      taille_octets: 1024,
    });
    const poser = vi.spyOn(api, "poserSignatureStructuree").mockResolvedValue({
      texte: "Wilfrid BOUVIER", personnalisee: true, html: HTML_ASSEMBLE,
      structuree: STRUCTUREE, mentions_cabinet: "",
    });
    renderCartes();
    await deplier();
    const fichier = new File(["\x89PNG"], "logo.png", { type: "image/png" });
    fireEvent.change(await screen.findByLabelText("Logo"), {
      target: { files: [fichier] },
    });
    await waitFor(() => expect(televerser).toHaveBeenCalledWith(fichier));
    expect(
      await screen.findByText(/images-signature\/img-1/),
    ).toBeInTheDocument();
    // L'URL n'entre dans la signature qu'à l'enregistrement : un dépôt suivi
    // d'un abandon ne change rien à ce qui signe les mails.
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith(
        expect.objectContaining({
          logo_url: "https://cabinet.test/api/v1/images-signature/img-1",
        }),
      ),
    );
  });

  it("un format refusé affiche le message du serveur", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    vi.spyOn(api, "televerserImageSignature").mockRejectedValue(
      new ApiError(
        415,
        "type_fichier_refuse",
        "Format d'image non accepté : PNG, JPEG, GIF ou WEBP.",
      ),
    );
    renderCartes();
    await composer();
    fireEvent.change(await screen.findByLabelText("Logo"), {
      target: { files: [new File(["<svg/>"], "logo.svg", { type: "image/svg+xml" })] },
    });
    expect(
      await screen.findByText(/Format d'image non accepté/),
    ).toBeInTheDocument();
  });

  // Le site web ne doit pas être le seul champ de la signature à ne se
  // refuser qu'au retour du serveur, Enregistrer actif.
  it("une adresse sans http(s) se dit sous le champ, rien ne part, la saisie reste", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserSignatureStructuree");
    renderCartes();
    await composer();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid BOUVIER" },
    });
    const site = screen.getByLabelText("Site web") as HTMLInputElement;
    fireEvent.change(site, { target: { value: "javascript:alert(1)" } });
    expect(screen.getByText("L'adresse doit commencer par http:// ou https://.")).toBeInTheDocument();
    expect(site).toHaveAttribute("aria-invalid", "true");
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toBeDisabled();
    fireEvent.click(enregistrer);
    expect(poser).not.toHaveBeenCalled();
    expect(site.value).toBe("javascript:alert(1)");
  });

  it("un e-mail ou un téléphone mal formés se disent sous le champ, rien ne part", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    const poser = vi.spyOn(api, "poserSignatureStructuree");
    renderCartes();
    await composer();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid BOUVIER" },
    });
    fireEvent.change(screen.getByLabelText("E-mail"), { target: { value: "pasunemail" } });
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "abc" } });
    expect(screen.getByText(/Adresse e-mail invalide/)).toBeInTheDocument();
    expect(screen.getByText(/Numéro invalide/)).toBeInTheDocument();
    expect(screen.getByLabelText("E-mail")).toHaveAttribute("aria-invalid", "true");
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toBeDisabled();
    fireEvent.click(enregistrer);
    expect(poser).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("E-mail"), { target: { value: "w.bouvier@cabinet.test" } });
    fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "06 12 34 56 78" } });
    expect(screen.queryByText(/Adresse e-mail invalide/)).toBeNull();
    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeEnabled();
  });

  it("une valeur déjà enregistrée et mal formée s'affiche sans bloquer le reste", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: { ...STRUCTUREE, email: "pasunemail" }, personnalisee: true }),
    );
    renderCartes();
    await deplier();
    expect((screen.getByLabelText("E-mail") as HTMLInputElement).value).toBe("pasunemail");
    expect(screen.queryByText(/Adresse e-mail invalide/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Adresse"), { target: { value: "1 rue Neuve, Paris" } });
    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeEnabled();
  });

  it("un refus du serveur sur le site web porte l'intitulé de l'écran", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(reglages());
    vi.spyOn(api, "poserSignatureStructuree").mockRejectedValue(
      new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
        site_web: "Value error, l'adresse doit commencer par http:// ou https://.",
      }),
    );
    renderCartes();
    await composer();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid BOUVIER" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(
      // Un seul deux-points, pas « Site web : URL invalide : elle... ».
      await screen.findByText("Site web : l'adresse doit commencer par http:// ou https://."),
    ).toBeInTheDocument();
  });

  it("ne montre ni champ texte libre ni recopie du repli texte", async () => {
    /** Le champ texte libre n'est PAS proposé : la signature détaillée le
     *  remplace, un champ modifiable sans effet mentirait au CGP.
     *
     *  Pas de recopie du repli texte sous le bouton : l'aperçu montre déjà,
     *  en haut de la carte, ce qui
     *  partira. Le repli texte existe toujours et part toujours dans les
     *  mails, il se dérive côté serveur - il n'y avait rien à en lire ici. */
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        structuree: STRUCTUREE,
        personnalisee: true,
        texte: "Wilfrid BOUVIER\nAssocié et Co-fondateur",
      }),
    );
    renderCartes();
    await screen.findByTitle("Aperçu de la signature");
    expect(screen.queryByText(/Elle se déduit des champs ci-dessus/)).toBeNull();
    expect(
      screen.queryByLabelText("Signature simple (texte)"),
    ).not.toBeInTheDocument();
  });

  it("supprimer la signature détaillée rend l'étage du dessous", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    const supprimer = vi.spyOn(api, "supprimerSignatureStructuree").mockResolvedValue({
      texte: "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier",
      personnalisee: false,
      html: "Wilfrid BOUVIER<br>Gérant privé - Cabinet Garnier",
      structuree: null,
      mentions_cabinet: "",
    });
    renderCartes();
    await deplier();
    fireEvent.click(await screen.findByRole("button", { name: /^Supprimer$/ }));
    // La confirmation nomme ce qui est perdu, rien n'est parti.
    const dialogue = await screen.findByRole("alertdialog");
    expect(
      within(dialogue).getByText(/Supprimer votre signature détaillée/),
    ).toBeInTheDocument();
    expect(supprimer).not.toHaveBeenCalled();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Supprimer" }));
    await waitFor(() => expect(supprimer).toHaveBeenCalled());
    // Le champ texte libre revient : c'est l'étage du dessous.
    expect(
      await screen.findByLabelText("Signature simple (texte)"),
    ).toBeInTheDocument();
  });
});

describe("mentions légales reprises du cabinet", () => {
  /** Elles sont une obligation réglementaire, communes à
   *  tous les conseillers d'un cabinet, et déjà en base. Le CGP ne les
   *  ressaisit pas ; il peut les remplacer. */
  const DU_CABINET =
    "Cabinet Exemple - SAS - SIREN 812 345 678\n\nORIAS n° 12345678";
  const SANS_MENTIONS = { ...STRUCTUREE, mentions_legales: "" };

  it("les affiche et dit d'où elles viennent quand le CGP n'a rien saisi", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        structuree: SANS_MENTIONS,
        personnalisee: true,
        mentions_cabinet: DU_CABINET,
      }),
    );
    renderCartes();
    await deplier();
    expect(await screen.findByText(/Reprises de votre cabinet/)).toBeInTheDocument();
    expect(screen.getByText(/ORIAS n° 12345678/)).toBeInTheDocument();
    // Pas de champ à remplir tant qu'il n'a rien à dire de plus.
    expect(screen.queryByLabelText("Mentions légales")).not.toBeInTheDocument();
  });

  it("n'envoie PAS les mentions héritées à l'enregistrement", async () => {
    /** Le nerf de la reprise : les préremplir figerait une copie, et un
     *  renouvellement de RCP ne l'atteindrait plus. Le champ reste vide, le
     *  serveur recompose. */
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        structuree: SANS_MENTIONS,
        personnalisee: true,
        mentions_cabinet: DU_CABINET,
      }),
    );
    const poser = vi.spyOn(api, "poserSignatureStructuree").mockResolvedValue({
      texte: "Wilfrid BOUVIER", personnalisee: true, html: HTML_ASSEMBLE,
      structuree: SANS_MENTIONS, mentions_cabinet: DU_CABINET,
    });
    renderCartes();
    await deplier();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid E. BOUVIER" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith(
        expect.objectContaining({ mentions_legales: "" }),
      ),
    );
  });

  it("le CGP peut écrire les siennes : le champ s'ouvre vide", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        structuree: SANS_MENTIONS,
        personnalisee: true,
        mentions_cabinet: DU_CABINET,
      }),
    );
    const poser = vi.spyOn(api, "poserSignatureStructuree").mockResolvedValue({
      texte: "Wilfrid BOUVIER", personnalisee: true, html: HTML_ASSEMBLE,
      structuree: SANS_MENTIONS, mentions_cabinet: DU_CABINET,
    });
    renderCartes();
    await deplier();
    fireEvent.click(
      await screen.findByRole("button", { name: /Écrire mes propres mentions/ }),
    );
    const champ = screen.getByLabelText("Mentions légales") as HTMLTextAreaElement;
    expect(champ.value).toBe("");
    fireEvent.change(champ, { target: { value: "Les miennes." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(poser).toHaveBeenCalledWith(
        expect.objectContaining({ mentions_legales: "Les miennes." }),
      ),
    );
  });

  it("des mentions saisies s'affichent dans le champ, sans bloc hérité", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({
        structuree: STRUCTUREE,
        personnalisee: true,
        mentions_cabinet: DU_CABINET,
      }),
    );
    renderCartes();
    await deplier();
    expect(
      ((await screen.findByLabelText("Mentions légales")) as HTMLTextAreaElement)
        .value,
    ).toBe(STRUCTUREE.mentions_legales);
    expect(screen.queryByText(/Reprises de votre cabinet/)).toBeNull();
    // Et un chemin de retour : vider le champ rend la main au cabinet.
    fireEvent.click(
      screen.getByRole("button", { name: /Revenir aux mentions de mon cabinet/ }),
    );
    expect(await screen.findByText(/Reprises de votre cabinet/)).toBeInTheDocument();
  });

  it("sans cabinet renseigné, le champ reste un simple champ", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: SANS_MENTIONS, personnalisee: true }),
    );
    renderCartes();
    await deplier();
    expect(await screen.findByLabelText("Mentions légales")).toBeInTheDocument();
    expect(screen.queryByText(/Reprises de votre cabinet/)).toBeNull();
  });
});

describe("repli du formulaire", () => {
  it("un CGP qui a déjà une signature ne voit PAS ses quinze champs d'emblée", async () => {
    /** Ouverts pour toujours, ils pousseraient tout le reste des Réglages
     *  vers le bas. L'aperçu au-dessus dit déjà
     *  ce qui part : on ne déplie que pour modifier. */
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    renderCartes();
    await screen.findByTitle("Aperçu de la signature");
    expect(screen.queryByLabelText("Nom affiché")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Modifier" }),
    ).toBeInTheDocument();
  });

  it("déplier puis replier laisse le formulaire fermé", async () => {
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    renderCartes();
    await deplier();
    expect(await screen.findByLabelText("Nom affiché")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Replier/ }));
    expect(screen.queryByLabelText("Nom affiché")).toBeNull();
  });

  it("replier ne perd pas la saisie en cours, et le dit", async () => {
    /** Le brouillon reste en mémoire : redéplier le retrouve. Le taire
     *  ferait croire que tout est enregistré. */
    vi.spyOn(api, "lireReglagesMailsRdv").mockResolvedValue(
      reglages({ structuree: STRUCTUREE, personnalisee: true }),
    );
    renderCartes();
    await deplier();
    fireEvent.change(await screen.findByLabelText("Nom affiché"), {
      target: { value: "Wilfrid E. BOUVIER" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Replier/ }));

    expect(
      await screen.findByText(/Modifications en cours, pas encore enregistrées/),
    ).toBeInTheDocument();
    await deplier();
    expect((screen.getByLabelText("Nom affiché") as HTMLInputElement).value).toBe(
      "Wilfrid E. BOUVIER",
    );
  });
});
