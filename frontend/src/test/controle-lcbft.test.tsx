/**
 * L'écran LCB-FT du conseiller.
 *
 * Ce que ces tests tiennent : un contrôle absent ne se lit pas comme une
 * vigilance normale ; le conseiller lit le calcul AVANT de s'engager ; il ne
 * peut retenir qu'un niveau plus sévère ; rien ne se fige sans engagement.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ControleLcbft } from "@/components/crm/ControleLcbft";
import * as api from "@/lib/api-lcbft";
import type { ControleLcbft as Controle, EtatLcbft } from "@/lib/api-lcbft";

const DEFINITION = {
  questions: [
    { cle: "identite_verifiee", question: "Pièce d'identité vérifiée", type: "bool", options: [], obligatoire: true },
    { cle: "ppe", question: "Personne politiquement exposée", type: "single", obligatoire: true,
      options: [{ code: "non", libelle: "Non" }, { code: "client", libelle: "Le client lui-même" }] },
    { cle: "ppe_fonction", question: "Fonction exercée par la personne exposée", type: "texte",
      options: [], obligatoire: true, si: { cle: "ppe", valeurs: ["client"] } },
    { cle: "gel_avoirs", question: "Criblage du registre des gels", type: "single", obligatoire: true,
      options: [
        { code: "aucune_correspondance", libelle: "Aucune correspondance" },
        { code: "correspondance_a_lever", libelle: "Correspondance à lever" },
      ] },
    { cle: "rachat_precoce", question: "Rachat dans les douze mois suivant la souscription",
      type: "bool", options: [], obligatoire: false, operation: true },
  ],
};

function controle(surcharge: Partial<Controle> = {}): Controle {
  return {
    id: "c1", modele: "lcbft_client",
    niveau: "renforcee", niveau_calcule: "renforcee", niveau_retenu: null, retenu_motif: null,
    couperets: [{ motif: "ppe", libelle: "Personne politiquement exposée, dès le 1er euro", niveau: "renforcee" }],
    score: 2, seuil_renforcee: 5, visio_requise: true, justificatifs_requis: [],
    engagement_le: "2026-08-25T16:00:00Z", engage_par_nom: "Marie LEFORT", valide_le: "2026-08-25T16:00:00Z",
    ...surcharge,
  };
}

function rendre(etat: EtatLcbft, variante: "carte" | "ligne" = "carte", lecture = false) {
  vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(etat);
  vi.spyOn(api, "lireDefinitionLcbft").mockResolvedValue(DEFINITION);
  vi.spyOn(api, "lireCriblage").mockResolvedValue({
    etat: "aucune_correspondance", registre_disponible: true, publication_le: null, correspondances: [],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ControleLcbft personneId="p1" modele="lcbft_client" variante={variante} lecture={lecture} />
    </QueryClientProvider>,
  );
}

/* Un contrôle DÛ et pas encore figé : c'est le seul cas
   où le niveau client s'affiche vide. */
const VIDE: EtatLcbft = {
  client: null, historique: [],
  requis: true,
  motifs: [{ motif: "residence_fiscale_etrangere", libelle: "Résidence fiscale hors de France" }],
  prefill: { residence_fiscale: "hors_ue" },
};
/* Un dossier standard : rien ne déclenche, rien n'a été figé. */
const SANS_BESOIN: EtatLcbft = {
  client: null, historique: [], requis: false, motifs: [], prefill: {},
};

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("Le contrôle ne sort que s'il est dû", () => {
  it("un dossier standard ne montre RIEN, ni carte ni ligne", async () => {
    /** Quand le contrôle n'est pas dû, l'écran ne le réclame pas. */
    const lecture = vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(SANS_BESOIN);
    vi.spyOn(api, "lireDefinitionLcbft").mockResolvedValue(DEFINITION);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <ControleLcbft personneId="p1" modele="lcbft_client" variante="ligne" />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(lecture).toHaveBeenCalled());
    await waitFor(() => expect(client.getQueryState(["personne", "p1", "lcbft"])?.status).toBe("success"));
    expect(container).toBeEmptyDOMElement();
  });

  it("en lecture (tiroir d'affaire signée) : l'état reste, ni Contrôler ni rubrique qui ouvre", async () => {
    rendre({ ...VIDE, client: controle(), historique: [controle()] }, "ligne", true);
    expect(await screen.findByText("LCB-FT client")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Contrôler/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Ouvrir le Contrôle LCB-FT/ })).toBeNull();
    const ligne = screen.getByText("LCB-FT client").closest(".rubrique-conformite") as HTMLElement;
    expect(ligne).not.toBeNull();
    expect(within(ligne).getByText("Vigilance renforcée")).toBeInTheDocument();
    expect(within(ligne).getByRole("button", { name: /Télécharger/ })).toBeInTheDocument();
    expect(within(ligne).queryByText("À faire")).toBeNull();
  });

  it("en lecture, la levée de doute d'un gel reste lisible", async () => {
    rendre({
      ...VIDE,
      correspondances: [{
        id: "corr1", nom_registre: "LEFORT", source: "nom", nature: "Personne physique",
        date_naissance_registre: null, motifs_registre: "Gel européen.", fondements: [],
        statut: "levee", motif: "Homonyme, pièce au dossier",
        statue_le: "2026-09-06T10:00:00Z", statue_par_nom: "Bastien GARNIER",
      }],
    }, "ligne", true);
    const ligne = (await screen.findByText("LCB-FT client")).closest(".rubrique-conformite") as HTMLElement;
    expect(within(ligne).getByText(/Gel levé le .* par Bastien GARNIER : Homonyme, pièce au dossier\./)).toBeInTheDocument();
  });

  it("en lecture, dû et jamais figé : « À faire », pas une ligne vide", async () => {
    rendre(VIDE, "ligne", true);
    const ligne = (await screen.findByText("LCB-FT client")).closest(".rubrique-conformite") as HTMLElement;
    expect(ligne).not.toBeNull();
    expect(within(ligne).getByText("À faire")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Contrôler/ })).toBeNull();
  });

  it("dû, il sort avec son motif", async () => {
    rendre(VIDE);
    expect(await screen.findByText(/Aucun contrôle figé/)).toBeInTheDocument();
    expect(screen.getByText(/Résidence fiscale hors de France/)).toBeInTheDocument();
  });

  it("un contrôle déjà figé reste lisible même si plus rien ne déclenche", async () => {
    const c = controle();
    rendre({ ...SANS_BESOIN, client: c, historique: [c] });
    expect(await screen.findByText("Vigilance renforcée")).toBeInTheDocument();
  });

  it("ce que la fiche sait est imposé au questionnaire", async () => {
    /** La résidence fiscale saisie dans l'état civil ne se ressaisit pas
     *  dans le contrôle : elle arrive pré-remplie. */
    rendre({
      ...VIDE,
      prefill: { residence_fiscale: "hors_ue", ppe: "client" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    const ppe = await screen.findByLabelText("Personne politiquement exposée") as HTMLSelectElement;
    expect(ppe.value).toBe("client");
  });
});

describe("les menus s'ouvrent vides, sans « Choisir »", () => {
  const DEFINITION_CO01 = {
    questions: [
      ...DEFINITION.questions,
      { cle: "residence_fiscale", question: "Résidence fiscale", type: "single", obligatoire: true,
        options: [{ code: "france", libelle: "France" }, { code: "hors_ue", libelle: "Hors Union européenne" }] },
      { cle: "situation_professionnelle", question: "Situation professionnelle", type: "single", obligatoire: true,
        options: [{ code: "salarie", libelle: "Salarié" }, { code: "retraite", libelle: "Retraité" }] },
      { cle: "secteur_activite_sensible", question: "Secteur d'activité sensible", type: "bool",
        options: [], obligatoire: true },
    ],
  };

  async function ouvrir(prefill: EtatLcbft["prefill"]) {
    rendre({ ...VIDE, prefill });
    vi.spyOn(api, "lireDefinitionLcbft").mockResolvedValue(DEFINITION_CO01);
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    return await screen.findByLabelText("Secteur d'activité sensible") as HTMLSelectElement;
  }

  /** Ce que le menu PROPOSE : les options qu'on peut choisir. */
  const proposees = (select: HTMLSelectElement) =>
    [...select.options].filter((o) => !o.disabled && !o.hidden).map((o) => o.text);

  it("aucun menu ne propose « Choisir », seules les réponses prévues", async () => {
    await ouvrir({});
    const selects = [...document.querySelectorAll("select")].filter((s) => s.id.startsWith("lcbft-") && s.id !== "lcbft-retenu");
    expect(selects.length).toBeGreaterThanOrEqual(5);
    for (const s of selects) {
      expect([...s.options].map((o) => o.text), s.id).not.toContain("Choisir");
    }
    expect(proposees(screen.getByLabelText("Secteur d'activité sensible") as HTMLSelectElement)).toEqual(["Oui", "Non"]);
    expect(proposees(screen.getByLabelText("Personne politiquement exposée") as HTMLSelectElement))
      .toEqual(["Non", "Le client lui-même"]);
  });

  it("sans réponse, le menu est vide : aucune réponse n'est choisie à la place du CGP", async () => {
    const sensible = await ouvrir({});
    expect(sensible.value).toBe("");
    expect(sensible.selectedOptions[0]?.text ?? "").toBe("");
    const ppe = screen.getByLabelText("Personne politiquement exposée") as HTMLSelectElement;
    expect(ppe.value).toBe("");
    // Choisir la première réponse prévue se fait d'un geste, et s'enregistre.
    fireEvent.change(sensible, { target: { value: "oui" } });
    expect(sensible.value).toBe("oui");
  });

  it("la résidence fiscale et la situation professionnelle arrivent pré-remplies de la fiche", async () => {
    await ouvrir({ residence_fiscale: "france", situation_professionnelle: "salarie" });
    await waitFor(() =>
      expect((screen.getByLabelText("Résidence fiscale") as HTMLSelectElement).value).toBe("france"));
    expect((screen.getByLabelText("Situation professionnelle") as HTMLSelectElement).value).toBe("salarie");
    expect((screen.getByLabelText("Secteur d'activité sensible") as HTMLSelectElement).value).toBe("");
  });
});

describe("Ce que l'écran dit du dernier contrôle", () => {
  it("un contrôle absent n'est PAS une vigilance normale", async () => {
    rendre(VIDE);
    expect(await screen.findByText(/Aucun contrôle figé/)).toBeInTheDocument();
    expect(screen.queryByText("Vigilance normale")).not.toBeInTheDocument();
  });

  it("un contrôle renforcé montre son couperet, la visio et l'engagement", async () => {
    /* Le résultat : le score en
       pastille « Risque 2/5 » dont l'infobulle dit ce qu'elle abrège, la
       visio en pastille dédiée, le couperet dans son bloc bordé. */
    const c = controle();
    rendre({ client: c, historique: [c] });
    expect(await screen.findByText("Vigilance renforcée")).toBeInTheDocument();
    const score = screen.getByText("Risque 2/5");
    expect(score.className).toContain("marque-badge");
    expect(score.className).toContain("tabular-nums");
    expect(score).toHaveAttribute(
      "title", "Score de risque / seuil de vigilance renforcée",
    );
    expect(screen.getByText(/dès le 1er euro/)).toBeInTheDocument();
    const visio = screen.getByText(/Visio obligatoire/);
    expect(visio.className).toContain("marque-badge-info");
    expect(screen.getByText(/Engagement de Marie LEFORT/)).toBeInTheDocument();
  });

  it("la gravité du couperet colore son icône", async () => {
    /* Rouge quand le cas propose le refus, ambre pour la vigilance
       renforcée : le même code couleur que le tableau de conformité. */
    const c = controle({
      niveau: "refus_propose", niveau_calcule: "refus_propose",
      couperets: [
        { motif: "ppe", libelle: "Personne politiquement exposée, dès le 1er euro", niveau: "renforcee" },
        { motif: "gel_avoirs_retenu", libelle: "Correspondance retenue au registre national des gels", niveau: "refus_propose" },
      ],
    });
    const { container } = rendre({ client: c, historique: [c] });
    await screen.findByText(/dès le 1er euro/);
    const icones = container.querySelectorAll("ul li svg");
    expect(icones).toHaveLength(2);
    expect(icones[0].getAttribute("class")).toContain("text-[hsl(var(--marque-warning-texte))]");
    expect(icones[1].getAttribute("class")).toContain("text-destructive");
  });
});

describe("Le formulaire : évaluer, puis s'engager", () => {
  async function ouvrirEtRemplir() {
    rendre(VIDE);
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    const identite = await screen.findByLabelText("Pièce d'identité vérifiée");
    fireEvent.change(identite, { target: { value: "oui" } });
    fireEvent.change(screen.getByLabelText("Personne politiquement exposée"), { target: { value: "client" } });
    // Le criblage du jour a pré-rempli la question du gel.
    await waitFor(() =>
      expect((screen.getByLabelText("Criblage du registre des gels") as HTMLSelectElement).value)
        .toBe("aucune_correspondance"),
    );
  }

  it("rien ne se fige sans évaluation ni engagement", async () => {
    const evaluer = vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "renforcee", couperets: [], score: 1, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    const figer = vi.spyOn(api, "enregistrerControleLcbft").mockResolvedValue(controle());
    await ouvrirEtRemplir();
    expect(screen.queryByRole("button", { name: /^Figer$/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    expect(await screen.findByText("Vigilance renforcée")).toBeInTheDocument();
    expect(evaluer).toHaveBeenCalledWith("p1", expect.objectContaining({
      identite_verifiee: true, ppe: "client", gel_avoirs: "aucune_correspondance",
    }), "lcbft_client");
    const bouton = screen.getByRole("button", { name: /^Figer$/ });
    expect(bouton).toBeDisabled();

    fireEvent.click(screen.getByLabelText(/Je m'engage/));
    await waitFor(() => expect(bouton).toBeEnabled());
    fireEvent.click(bouton);
    await waitFor(() => expect(figer).toHaveBeenCalledTimes(1));
    expect(figer.mock.calls[0][1]).toMatchObject({
      modele: "lcbft_client", engagement: true,
      niveau_retenu: null, retenu_motif: null,
    });
  });

  it("le contrôle client ne pose aucune question d'opération", async () => {
    /* « Rachat dans les douze mois » répondu Oui ne devient pas un motif
       imprimé sur le contrôle d'un client sans opération. */
    await ouvrirEtRemplir();
    expect(screen.queryByLabelText(/^Rachat dans les douze mois/)).not.toBeInTheDocument();
  });

  it("une réponse d'opération préremplie ne part pas avec un contrôle client", async () => {
    /* Masquée à l'écran, elle ne part pas au serveur, qui la refuserait en
       422 sur un champ invisible. */
    const evaluer = vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "normale", couperets: [], score: 0, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    rendre({ ...VIDE, prefill: { ...VIDE.prefill, rachat_precoce: true } });
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    fireEvent.change(await screen.findByLabelText("Pièce d'identité vérifiée"), { target: { value: "oui" } });
    fireEvent.change(screen.getByLabelText("Personne politiquement exposée"), { target: { value: "client" } });
    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    await waitFor(() => expect(evaluer).toHaveBeenCalled());
    expect(evaluer.mock.calls[0][1]).not.toHaveProperty("rachat_precoce");
  });

  it("la fonction d'une PPE ne se demande que si la PPE est déclarée, et part avec", async () => {
    const evaluer = vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "renforcee", couperets: [], score: 0, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    rendre(VIDE);
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    const ppe = await screen.findByLabelText("Personne politiquement exposée");
    expect(screen.queryByLabelText("Fonction exercée par la personne exposée")).toBeNull();
    fireEvent.change(ppe, { target: { value: "client" } });
    fireEvent.change(await screen.findByLabelText("Fonction exercée par la personne exposée"), { target: { value: "Maire" } });
    fireEvent.change(ppe, { target: { value: "non" } });
    expect(screen.queryByLabelText("Fonction exercée par la personne exposée")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    await waitFor(() => expect(evaluer).toHaveBeenCalled());
    // Masquée, la réponse tapée avant ne part pas.
    expect(evaluer.mock.calls[0][1]).not.toHaveProperty("ppe_fonction");
  });

  it("on MONTE, jamais on ne descend : seuls les niveaux plus sévères se retiennent", async () => {
    vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "renforcee", couperets: [], score: 1, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    await ouvrirEtRemplir();
    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    const retenu = await screen.findByLabelText("Niveau retenu") as HTMLSelectElement;
    const options = Array.from(retenu.options).map((o) => o.textContent);
    expect(options).toEqual(["Celui du calcul (Vigilance renforcée)", "Refus d'accompagnement proposé"]);
  });

  it("un niveau retenu exige son motif", async () => {
    vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "normale", couperets: [], score: 0, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    await ouvrirEtRemplir();
    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    const retenu = await screen.findByLabelText("Niveau retenu");
    fireEvent.change(retenu, { target: { value: "renforcee" } });
    fireEvent.click(screen.getByLabelText(/Je m'engage/));
    const bouton = screen.getByRole("button", { name: /^Figer$/ });
    await waitFor(() => expect(bouton).toBeDisabled());
    fireEvent.change(screen.getByLabelText("Motif du niveau retenu"), { target: { value: "Doute sur l'origine des fonds" } });
    await waitFor(() => expect(bouton).toBeEnabled());
  });

  it("une réponse qui bouge périme l'évaluation", async () => {
    vi.spyOn(api, "evaluerLcbft").mockResolvedValue({
      niveau: "normale", couperets: [], score: 0, seuil_renforcee: 5, visio_requise: false, justificatifs_requis: [],
    });
    await ouvrirEtRemplir();
    fireEvent.click(screen.getByRole("button", { name: "Évaluer" }));
    await screen.findByRole("button", { name: /^Figer$/ });
    fireEvent.change(screen.getByLabelText("Personne politiquement exposée"), { target: { value: "non" } });
    expect(screen.queryByRole("button", { name: /^Figer$/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Évaluer" })).toBeInTheDocument();
  });
});

describe("La variante ligne, dans l'enveloppe de conformité", () => {
  it("s'affiche entière, nommée « LCB-FT client », sans rien à déplier", async () => {
    /** Le contrôle ne fait pas doublon avec la ligne document « LCB-FT
     *  client » : il en prend le dessin, le titre, et à droite le geste, pas
     *  un « Brouillon ».
     *
     *  PAS DE PLI : son contenu tient en trois lignes, et un clic pour les
     *  lire ne se justifierait pas. */
    rendre(VIDE, "ligne");
    expect(await screen.findByRole("button", { name: /^Contrôler/ })).toBeInTheDocument();
    expect(screen.getByText("LCB-FT client")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "LCB-FT client" })).toBeNull();
    /* Ni pli, ni phrase sous le titre : le geste suffit. */
    expect(screen.queryByText(/Aucun contrôle figé/)).toBeNull();
  });

  it("porte le niveau du dernier contrôle dans son entête", async () => {
    /** Le niveau vit dans l'ENTÊTE : il reste lisible une fois la ligne
     *  repliée, qui est tout l'intérêt d'un badge d'entête. */
    const c = controle();
    rendre({ client: c, historique: [c] }, "ligne");
    /* UNE SEULE FOIS : la ligne ne porte plus que son titre, son niveau et
       ses gestes. Le résumé du contrôle, lui, vit dans la
       fenêtre où on le remplit. */
    expect(await screen.findAllByText("Vigilance renforcée")).toHaveLength(1);
  });
});

describe("La levée de doute du criblage", () => {
  /** Le 422 `criblage_moins_severe` répond « Levez la correspondance » :
   *  ces tests tiennent l'écran qui permet enfin de le faire. */
  const CORRESPONDANCE: api.CorrespondanceCriblage = {
    id: "corr1", nom_registre: "LEFORT", source: "nom", nature: "Personne physique",
    date_naissance_registre: "1944-01-19", motifs_registre: "Gel européen.",
    fondements: ["Règlement européen"], statut: "a_lever", motif: null,
    statue_le: null, statue_par_nom: null,
  };

  function rendreAvecCriblage() {
    vi.spyOn(api, "lireEtatLcbft").mockResolvedValue(VIDE);
    vi.spyOn(api, "lireDefinitionLcbft").mockResolvedValue(DEFINITION);
    vi.spyOn(api, "lireCriblage")
      .mockResolvedValueOnce({
        etat: "correspondance_a_lever", registre_disponible: true,
        publication_le: "2026-09-03", correspondances: [CORRESPONDANCE],
      })
      .mockResolvedValueOnce({
        etat: "aucune_correspondance", registre_disponible: true,
        publication_le: "2026-09-03",
        correspondances: [{
          ...CORRESPONDANCE, statut: "levee", motif: "Homonyme, pièce au dossier",
          statue_le: "2026-09-06T10:00:00Z", statue_par_nom: "Bastien GARNIER",
        }],
      });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <ControleLcbft personneId="p1" modele="lcbft_client" variante="carte" />
      </QueryClientProvider>,
    );
  }

  it("une correspondance s'affiche avec le nom, les motifs du Trésor et ses gestes", async () => {
    rendreAvecCriblage();
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    expect(await screen.findByText("LEFORT")).toBeInTheDocument();
    expect(screen.getByText("Gel européen.")).toBeInTheDocument();
    expect(screen.getByText("À lever")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lever" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retenir" })).toBeInTheDocument();
  });

  it("lever exige un motif, appelle la route et recopie l'état recriblé", async () => {
    const statuer = vi.spyOn(api, "statuerCorrespondance").mockResolvedValue({
      ...CORRESPONDANCE, statut: "levee", motif: "Homonyme, pièce au dossier",
      statue_le: "2026-09-06T10:00:00Z", statue_par_nom: "Bastien GARNIER",
    });
    rendreAvecCriblage();
    fireEvent.click(await screen.findByRole("button", { name: /^Contrôler/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Lever" }));

    const confirmer = () =>
      screen.getAllByRole("button", { name: "Lever" }).at(-1) as HTMLButtonElement;
    /* Sans motif, rien ne part : une levée sans motif ne se relit pas. */
    expect(confirmer()).toBeDisabled();
    fireEvent.change(await screen.findByLabelText("Motif de la décision"), {
      target: { value: "Homonyme, pièce au dossier" },
    });
    fireEvent.click(confirmer());

    await waitFor(() =>
      expect(statuer).toHaveBeenCalledWith("corr1", "levee", "Homonyme, pièce au dossier"),
    );
    /* L'état recriblé remplace la constatation dans le questionnaire. */
    await waitFor(() => {
      const gel = screen.getByLabelText("Criblage du registre des gels") as HTMLSelectElement;
      expect(gel.value).toBe("aucune_correspondance");
    });
    expect(await screen.findByText(/Levée par Bastien GARNIER/)).toBeInTheDocument();
  });

  it("dit le justificatif par le libellé du cas, avec les seuils du cabinet", async () => {
    // Le serveur met le seuil du cabinet (ici 80 000 €) dans le libellé : l'écran
    // le montre tel quel, il ne recopie aucun montant.
    const c = controle({
      couperets: [{
        motif: "retrait_50k", niveau: "renforcee",
        libelle: "Retrait ou rachat supérieur ou égal à 40 000 € (justificatif dès 80 000 €)",
      }],
      justificatifs_requis: ["retrait_50k"],
    });
    rendre({ client: c, historique: [c] });
    const ligne = await screen.findByText(/Justificatif à joindre au RLAB 2 pour/);
    expect(ligne).toHaveTextContent("justificatif dès 80 000 €");
    expect(ligne).not.toHaveTextContent("150 000");
  });
});
