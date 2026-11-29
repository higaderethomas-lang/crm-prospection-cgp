/**
 * L'enveloppe en cours : elle se lit (documents,
 * signataires « n sur m », retard) et se pilote d'un geste (relancer,
 * confirmer tout, refuser, annuler). Une enveloppe close n'a plus de geste.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleMoi } from "@/hooks/useMoi";
import type { Moi } from "@/lib/api";

import { EnveloppesEnCours } from "@/components/crm/EnveloppeEnCours";
import * as apiEnveloppes from "@/lib/api-enveloppes";
import { dateCourte } from "@/lib/formats";
import { isoDepuisDate } from "@/lib/date-locale";

function enveloppe(sur: Partial<apiEnveloppes.Enveloppe> = {}): apiEnveloppes.Enveloppe {
  return {
    id: "env-1",
    personne_id: "p1",
    nom: "Conformité client - Gisèle WEBER",
    statut: "envoyee",
    expire_le: "2026-09-26",
    envoyee_le: "2026-08-27T10:00:00Z",
    reference_signature_externe: "sr_1",
    documents: [
      { document_id: "d1", type: "der", libelle: "DER", ordre: 0,
        statut: "signe", signe_le: "2026-08-27", signataires: [] },
      { document_id: "d2", type: "bilan_patrimonial", libelle: "Bilan patrimonial", ordre: 1,
        statut: "envoye_signature", signe_le: null, signataires: [] },
    ],
    signataires: [
      { personne_id: null, nom: "Paul LEFORT", email: "paul@cabinet.test", documents: 2, signes: 2 },
      { personne_id: "p-g", nom: "Gisèle WEBER", email: "g@weber.test", documents: 2, signes: 1 },
    ],
    en_retard: true,
    ...sur,
  };
}

function rendre(elements: apiEnveloppes.Enveloppe[], ecrit?: boolean) {
  vi.spyOn(apiEnveloppes, "listerEnveloppes").mockResolvedValue({ elements });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  if (ecrit !== undefined) qc.setQueryData(cleMoi(), {
      id: "u-raoul", email: "raoul@test.local", nom: "DUMONT", prenom: "Raoul",
      role_global: null, ecrit_les_dossiers: ecrit,
    } as Moi);
  render(
    <QueryClientProvider client={qc}>
      <EnveloppesEnCours personneId="p1" />
    </QueryClientProvider>,
  );
  return qc;
}

describe("EnveloppesEnCours", () => {
  it("lit l'enveloppe : documents, signataires « n sur m », retard", async () => {
    rendre([enveloppe()]);
    expect(await screen.findByText("Conformité client - Gisèle WEBER")).toBeInTheDocument();
    expect(screen.getByText("En retard")).toBeInTheDocument();
    /* Le rang du document (« 1. ») n'est pas affiché - l'ordre de la liste le
       dit déjà - et la progression de chaque signataire est un jeton « n/m »
       plutôt qu'une phrase. Ce que le test tient : le document se nomme,
       chaque signataire porte sa progression, et le retard se voit. */
    expect(screen.getByText("DER")).toBeInTheDocument();
    const signataires = screen.getByLabelText("Signataires de l'enveloppe");
    expect(signataires).toHaveTextContent("2/2");
    expect(signataires).toHaveTextContent("1/2");
    /* PAS DE COMPTE D'ENVELOPPE EN TÊTE : « 0 sur 2 signés » redirait ce que
       disent les pastilles par signataire, qui disent EN PLUS qui manque. */
    expect(screen.queryByText(/sur 2 signés/)).toBeNull();
  });

  /* À 390 px, le statut garderait sa largeur et le nom tomberait à 82 px
     (« Docum… »). La ligne se replie : le statut passe sous le nom. jsdom ne
     mesure pas, on lit la mise en page. */
  it("la ligne d'un document se replie plutôt que de couper son nom", async () => {
    rendre([enveloppe()]);
    const liste = await screen.findByLabelText("Documents de l'enveloppe");
    for (const ligne of within(liste).getAllByRole("listitem")) {
      expect(ligne.className).toMatch(/\bflex-wrap\b/);
    }
  });

  it("« Confirmer » demande confirmation puis part avec la date, « Relancer » sans", async () => {
    /** L'attestation engage le conseiller : pas de clic direct qui
     *  confirmerait toute une enveloppe sans le filet qu'ont Refuser et
     *  Annuler. Même patron qu'eux : un dialogue qui dit ce que ce geste
     *  engage avant de l'exécuter. */
    const confirmer = vi.spyOn(apiEnveloppes, "confirmerEnveloppe").mockResolvedValue(enveloppe({ statut: "signee" }));
    const relancer = vi.spyOn(apiEnveloppes, "relancerEnveloppe").mockResolvedValue({});
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    /* LA DATE VIT DANS LA MODALE : nue entre « Relancer » et « Confirmer »,
       elle se lirait comme un doublon de la date d'envoi affichée plus haut.
       Elle est demandée là où elle engage, à côté de l'attestation. */
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));
    expect(confirmer).not.toHaveBeenCalled();
    fireEvent.change(await screen.findByLabelText("Date de signature de l'enveloppe"), {
      target: { value: "2026-08-26" },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Confirmer" }));
    await waitFor(() => expect(confirmer).toHaveBeenCalledWith("env-1", "2026-08-26"));
    fireEvent.click(screen.getByRole("button", { name: /Relancer/ }));
    await waitFor(() => expect(relancer).toHaveBeenCalledWith("env-1"));
  });

  it("une date de signature future ne se confirme pas", async () => {
    /* `max` borne le calendrier, pas la saisie au clavier : la date future
       partait, et revenait en refus. */
    const confirmer = vi.spyOn(apiEnveloppes, "confirmerEnveloppe");
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));
    const demain = new Date();
    demain.setDate(demain.getDate() + 1);
    fireEvent.change(await screen.findByLabelText("Date de signature de l'enveloppe"), {
      target: { value: isoDepuisDate(demain) },
    });
    expect(await screen.findByRole("button", { name: "Confirmer" })).toBeDisabled();
    // Le bouton grisé dit pourquoi, à l'endroit du geste.
    expect(screen.getByRole("alert")).toHaveTextContent("La date de signature ne peut pas être future.");
    expect(confirmer).not.toHaveBeenCalled();
  });

  it("l'attestation dit que c'est une signature à la main quand aucun prestataire n'est branché", async () => {
    vi.spyOn(apiEnveloppes, "confirmerEnveloppe").mockResolvedValue(enveloppe({ statut: "signee" }));
    rendre([enveloppe({ reference_signature_externe: null })]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));
    expect(await screen.findByText("Vous attestez avoir vu les documents signés : votre parole fait foi.")).toBeInTheDocument();
  });

  it("refuser et annuler demandent confirmation, puis appellent l'API", async () => {
    const refuser = vi.spyOn(apiEnveloppes, "refuserEnveloppe").mockResolvedValue(enveloppe({ statut: "refusee" }));
    const annuler = vi.spyOn(apiEnveloppes, "annulerEnveloppe").mockResolvedValue(enveloppe({ statut: "annulee" }));
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    /* LE VERBE NU, ICI COMME AILLEURS :
       « Refuser l'enveloppe » et « Annuler l'envoi » rediraient l'objet que
       la carte et le titre de la fenêtre portent déjà. « Garder » en sortie,
       le verbe en action, patron des rendez-vous. */
    fireEvent.click(screen.getByRole("button", { name: /^Refuser$/ }));
    let dialogue = await screen.findByRole("alertdialog");
    expect(within(dialogue).getByRole("button", { name: "Garder" })).toBeInTheDocument();
    fireEvent.click(within(dialogue).getByRole("button", { name: "Refuser" }));
    await waitFor(() => expect(refuser).toHaveBeenCalledWith("env-1"));
    fireEvent.click(screen.getByRole("button", { name: /^Annuler$/ }));
    dialogue = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialogue).getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(annuler).toHaveBeenCalledWith("env-1"));
  });

  /* Refuser l'enveloppe de la Conformité client n'annonce pas « la
     proposition se rouvre ». Elle n'en a pas. */
  it("refuser une enveloppe client ne parle d'aucune proposition", async () => {
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Refuser$/ }));
    const dialogue = await screen.findByRole("alertdialog");
    expect(dialogue).toHaveTextContent("Refus définitif : nouvelle version à produire.");
    expect(dialogue).not.toHaveTextContent(/proposition/);
  });

  /* Sans Yousign, rien n'est parti chez le client, et la carte le garde
     visible ; « Relancer » écrirait un mail qui renverrait à une signature
     introuvable. */
  it("une enveloppe hors outil le dit, et ne se relance pas", async () => {
    rendre([enveloppe({ reference_signature_externe: null })]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    expect(screen.getByText("Signature hors outil")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Relancer/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Confirmer$/ })).toBeInTheDocument();
  });

  /* Après « Refuser », les lignes de conformité ne restent pas « Envoyé en
     signature » jusqu'au rechargement. Elles lisent les candidats de la
     personne. */
  it("refuser fait relire les candidats de la personne", async () => {
    vi.spyOn(apiEnveloppes, "refuserEnveloppe").mockResolvedValue(enveloppe({ statut: "refusee" }));
    const qc = rendre([enveloppe()]);
    const invalider = vi.spyOn(qc, "invalidateQueries");
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Refuser$/ }));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Refuser" }));
    await waitFor(() =>
      expect(invalider.mock.calls.map((a) => JSON.stringify(a[0]?.queryKey)))
        .toContain(JSON.stringify(["enveloppes", "candidats", "p1"])),
    );
  });

  it("confirmer une enveloppe fait relire les affaires et le tiroir d'affaire", async () => {
    /** Tout se met à jour automatiquement : une signature change des écrans
     *  voisins, que cet écran doit invalider, pas seulement les documents et
     *  les enveloppes.
     *
     *  Le test regarde les CLÉS invalidées, pas un rendu : ce qui change est
     *  un fait serveur, l'écran ne peut que le redemander. */
    vi.spyOn(apiEnveloppes, "confirmerEnveloppe").mockResolvedValue(enveloppe({ statut: "signee" }));
    const qc = rendre([enveloppe()]);
    const invalider = vi.spyOn(qc, "invalidateQueries");
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /^Confirmer$/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirmer" }));

    const prefixes = () =>
      invalider.mock.calls.map((appel) => JSON.stringify(appel[0]?.queryKey));
    for (const attendue of [
      ["crm", "affaires"],
      ["crm", "affaire-detail"],
      ["crm", "stats-affaires"],
      ["crm", "documents-reglementaires", "p1"],
      // Les lignes « Remplis » ne restent pas « Envoyé en signature ».
      ["personne", "p1", "questionnaires-envois"],
    ]) {
      await waitFor(() =>
        expect(prefixes()).toContain(JSON.stringify(attendue)),
      );
    }
  });

  it("dit DEPUIS QUAND elle est partie, et rien d'autre", async () => {
    /** Depuis quand elle est partie, pour savoir s'il faut relancer.
     *  « Envoyée le 27/08/2026 » oblige à compter de tête ; le délai répond à
     *  la question qu'on se pose.
     *
     *  ET LA DATE N'EST PAS AFFICHÉE (elle alourdirait). Elle reste
     *  servie par l'API et se lit au détail de l'enveloppe, là où un contrôle
     *  irait la chercher. */
    const hier = new Date(Date.now() - 86_400_000).toISOString();
    rendre([enveloppe({ envoyee_le: hier })]);
    expect(await screen.findByText(/Partie hier/)).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(dateCourte(hier)))).toBeNull();
    expect(screen.queryByText(/Envoyée le/)).toBeNull();
  });

  it("un geste rend compte SUR LA CARTE, pas dans un toast invisible", async () => {
    /** Les quatre gestes ne rendent pas compte par `toast` : aucun Toaster
     *  n'est monté. Une relance partirait sans un mot, un refus serveur ne
     *  laisserait rien à l'écran, et le bouton aurait l'air cassé. */
    vi.spyOn(apiEnveloppes, "relancerEnveloppe").mockResolvedValue({});
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /Relancer/ }));
    // `waitFor` et non `findByRole` : la région vivante existe avant sa
    // phrase et le même noeud porte les deux états ; la phrase s'efface moins
    // de 300 ms après.
    // Par sa phrase et non « le » statut : la liste porte aussi
    // sa propre région, celle qui annonce une enveloppe signée.
    await waitFor(() => expect(screen.getByText(/Relance envoyée/)).toHaveAttribute("role", "status"));
  });

  it("un refus du serveur se lit, il ne disparaît pas", async () => {
    vi.spyOn(apiEnveloppes, "relancerEnveloppe").mockRejectedValue(
      new Error("Le prestataire a refusé."),
    );
    rendre([enveloppe()]);
    await screen.findByText("Conformité client - Gisèle WEBER");
    fireEvent.click(screen.getByRole("button", { name: /Relancer/ }));
    await waitFor(() => expect(screen.getByText(/Relance impossible/)).toHaveAttribute("role", "status"));
  });

  it("une enveloppe close se lit en une ligne, sans geste", async () => {
    rendre([
      enveloppe({ id: "env-2", statut: "signee" }),
    ]);
    /* SIGNÉE LE, PAS UN BADGE ET LA DATE D'ENVOI : la date qu'un dossier
       clos doit porter est celle de sa dernière signature - ici le DER, le
       27 août. */
    expect(await screen.findByText(/Signée le 27\/08\/2026/)).toBeInTheDocument();
    expect(screen.queryByText("Signée")).toBeNull();
    expect(screen.queryByText(/Envoyée le/)).toBeNull();
    expect(screen.queryByRole("button", { name: /^Confirmer$/ })).toBeNull();
    expect(screen.getAllByText("Conformité client - Gisèle WEBER")).toHaveLength(1);
  });
});

/* Le statut des documents se met à jour automatiquement dès que les deux
   signataires ont signé (compteurs 0/2 puis 2/2), sans cliquer sur
   Confirmer. Le serveur conclut seul (rappel Yousign, relecture de
   secours) ; une carte qui ne relirait jamais l'enveloppe tant qu'elle
   reste ouverte laisserait les compteurs à 0/2, et le CGP cliquerait
   « Confirmer ». */
describe("l'enveloppe en signature se relit seule", () => {
  /* L'intervalle de relecture de la carte, `RELECTURE_ENVELOPPE_MS`. */
  const INTERVALLE = 30_000;

  function rendreEnSuivi() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <EnveloppesEnCours personneId="p1" />
      </QueryClientProvider>,
    );
    return qc;
  }

  const signee = () => enveloppe({
    statut: "signee",
    documents: [
      { document_id: "d1", type: "der", libelle: "DER", ordre: 0,
        statut: "signe", signe_le: "2026-11-13", signataires: [] },
      { document_id: "d2", type: "bilan_patrimonial", libelle: "Bilan patrimonial", ordre: 1,
        statut: "signe", signe_le: "2026-11-13", signataires: [] },
    ],
    signataires: [
      { personne_id: null, nom: "Paul LEFORT", email: "paul@cabinet.test", documents: 2, signes: 2 },
      { personne_id: "p-g", nom: "Gisèle WEBER", email: "g@weber.test", documents: 2, signes: 2 },
    ],
  });

  it("une conclusion venue du prestataire s'affiche sans rechargement, et fait relire le dossier", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.spyOn(apiEnveloppes, "listerEnveloppes")
        .mockResolvedValueOnce({ elements: [enveloppe()] })
        .mockResolvedValue({ elements: [signee()] });
      const qc = rendreEnSuivi();
      const invalider = vi.spyOn(qc, "invalidateQueries");
      expect(await screen.findByLabelText("Signataires de l'enveloppe")).toHaveTextContent("1/2");

      await vi.advanceTimersByTimeAsync(INTERVALLE);

      expect(await screen.findByText(/Signée le 13\/11\/2026/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Confirmer$/ })).toBeNull();
      /* Ce que « Confirmer » fait relire, la conclusion automatique le fait
         relire aussi : lignes de la Conformité produit (candidats), statut
         de la proposition, affaires et documents réglementaires. */
      const cles = () => invalider.mock.calls.map((a) => JSON.stringify(a[0]?.queryKey));
      for (const attendue of [
        ["enveloppes", "candidats", "p1"],
        ["allocations-api", "propositions"],
        ["crm", "affaires"],
        ["crm", "documents-reglementaires", "p1"],
      ]) {
        await waitFor(() => expect(cles()).toContain(JSON.stringify(attendue)));
      }
    } finally {
      vi.useRealTimers();
    }
  });

  /* L'enveloppe conclue quitte la carte et réapparaît en ligne « Signée
     le ... » : le lecteur d'écran l'entend. */
  it("le passage de en cours à signée s'annonce, et la ligne signée apparaît en fondu", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.spyOn(apiEnveloppes, "listerEnveloppes")
        .mockResolvedValueOnce({ elements: [enveloppe()] })
        .mockResolvedValue({ elements: [signee()] });
      rendreEnSuivi();
      await screen.findByLabelText("Signataires de l'enveloppe");
      // La région existe AVANT sa phrase, sinon elle n'est pas lue.
      const region = screen.getByRole("status");
      expect(region.textContent).toBe("");

      await vi.advanceTimersByTimeAsync(INTERVALLE);

      const ligne = await screen.findByText(/Signée le 13\/11\/2026/);
      await waitFor(() => expect(region).toHaveTextContent(/Enveloppe signée/));
      expect(region).toHaveTextContent("Conformité client - Gisèle WEBER");
      expect(ligne.closest("p")).toHaveClass("animate-in", "fade-in");
    } finally {
      vi.useRealTimers();
    }
  });

  it("une enveloppe déjà signée au premier chargement ne s'annonce pas, et n'apparaît pas en fondu", async () => {
    vi.spyOn(apiEnveloppes, "listerEnveloppes").mockResolvedValue({ elements: [signee()] });
    rendreEnSuivi();
    const ligne = await screen.findByText(/Signée le 13\/11\/2026/);
    expect(screen.getByRole("status").textContent).toBe("");
    expect(ligne.closest("p")).not.toHaveClass("animate-in");
  });

  it("un compteur qui avance (0/2 puis 2/2) se lit sans rechargement", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const avant = enveloppe({
        signataires: [
          { personne_id: null, nom: "Paul LEFORT", email: "paul@cabinet.test", documents: 2, signes: 0 },
          { personne_id: "p-g", nom: "Gisèle WEBER", email: "g@weber.test", documents: 2, signes: 0 },
        ],
      });
      const apres = enveloppe({
        signataires: [
          { personne_id: null, nom: "Paul LEFORT", email: "paul@cabinet.test", documents: 2, signes: 2 },
          { personne_id: "p-g", nom: "Gisèle WEBER", email: "g@weber.test", documents: 2, signes: 0 },
        ],
      });
      vi.spyOn(apiEnveloppes, "listerEnveloppes")
        .mockResolvedValueOnce({ elements: [avant] })
        .mockResolvedValue({ elements: [apres] });
      rendreEnSuivi();
      const jetons = await screen.findByLabelText("Signataires de l'enveloppe");
      expect(jetons).not.toHaveTextContent("2/2");

      await vi.advanceTimersByTimeAsync(INTERVALLE);

      await waitFor(() => expect(screen.getByLabelText("Signataires de l'enveloppe")).toHaveTextContent("2/2"));
    } finally {
      vi.useRealTimers();
    }
  });

  it("une enveloppe hors outil ne se relit pas : seul « Confirmer » la conclut", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const lister = vi.spyOn(apiEnveloppes, "listerEnveloppes")
        .mockResolvedValue({ elements: [enveloppe({ reference_signature_externe: null })] });
      rendreEnSuivi();
      await screen.findByText("Signature hors outil");

      await vi.advanceTimersByTimeAsync(3 * INTERVALLE);

      expect(lister).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

/* Relancer, confirmer, refuser et
   annuler une enveloppe écrivent le dossier. Le responsable conformité la
   lit : documents et signataires, sans geste. */
describe("l'enveloppe en cours se lit pour le responsable conformité", () => {
  it("documents et signataires, ni Relancer, ni Confirmer, ni Refuser, ni Annuler", async () => {
    rendre([enveloppe()], false);
    expect(await screen.findByText("Paul LEFORT")).toBeInTheDocument();
    for (const nom of [/Relancer/, /Confirmer/, /Refuser/, /Annuler/]) {
      expect(screen.queryByRole("button", { name: nom })).toBeNull();
    }
  });
});
