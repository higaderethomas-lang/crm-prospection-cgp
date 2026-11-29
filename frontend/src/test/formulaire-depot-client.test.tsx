/**
 * Formulaire public du portail : les COORDONNÉES, et les DEUX
 * questionnaires par client SEULEMENT quand le conseiller les a envoyés.
 *
 * Ce que ces tests tiennent : la carte s'ouvre PRÉ-REMPLIE de ce que le
 * CRM sait, le client valide ou corrige, un champ qu'il vide
 * n'efface rien, et aucune question n'est posée tant que le conseiller
 * n'en a pas demandé.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import FormulaireDepotClient from "@/components/depot/FormulaireDepotClient";
import * as apiDepot from "@/lib/api-depot-public";
import { ErreurDepotApi, type VueDepot } from "@/lib/api-depot-public";

/** Ce que le serveur sert d'une personne dont le conseiller a déjà saisi
 *  la fiche : les cinq champs de la liste blanche, jamais rien d'autre. */
const SERVIES = {
  email: "camille@exemple.fr",
  telephone: "0600000000",
  adresse: "12 rue de la Bourse",
  ville: "Lyon",
  code_postal: "69002",
};

function vue(surcharges: Partial<VueDepot["formulaire"]> = {}): VueDepot {
  return {
    prenom: "Camille",
    pieces_attendues: [],
    pieces_recues: [],
    formulaire: {
      coordonnees: SERVIES,
      coordonnees_soumises_le: null,
      ...surcharges,
    },
  };
}

/** Rend la carte. Elle est TOUJOURS DÉPLIÉE : repliée, la page n'afficherait
 *  rien d'autre qu'un titre. Pas de repli, ni de chevron. */
function rendre(v: VueDepot = vue(), onSoumis = vi.fn()) {
  render(<FormulaireDepotClient jeton="jeton-x" vue={v} onSoumis={onSoumis} />);
  return { onSoumis };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("FormulaireDepotClient", () => {
  it("s'ouvre pré-rempli : le client relit au lieu de ressaisir", () => {
    /** Ce que le conseiller remplit sur la fiche du prospect se retrouve
     *  dans le lien de dépôt : la personne n'a qu'à valider, sans double
     *  saisie. Coût assumé : un lien volé rend ces cinq champs en clair. */
    rendre();
    expect((screen.getByLabelText("Adresse e-mail") as HTMLInputElement).value).toBe(
      "camille@exemple.fr",
    );
    expect((screen.getByLabelText("Téléphone") as HTMLInputElement).value).toBe(
      "0600000000",
    );
    expect((screen.getByLabelText("Adresse postale") as HTMLInputElement).value).toBe(
      "12 rue de la Bourse",
    );
    expect((screen.getByLabelText("Ville") as HTMLInputElement).value).toBe("Lyon");
    expect((screen.getByLabelText("Code postal") as HTMLInputElement).value).toBe(
      "69002",
    );
  });

  it("renvoie ce que le client valide, correction comprise", () => {
    /** Ce que le client envoie fait foi et corrige la fiche : la carte
     *  part simplement de ce que le CRM sait. */
    const envoi = vi
      .spyOn(apiDepot, "soumettreFormulaireDepot")
      .mockResolvedValue({ recu: true, champs_manquants: [] });
    rendre();
    fireEvent.change(screen.getByLabelText("Téléphone"), {
      target: { value: "0611223344" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    return waitFor(() =>
      expect(envoi).toHaveBeenCalledWith("jeton-x", {
        coordonnees: { ...SERVIES, telephone: "0611223344" },
      }),
    );
  });

  it("un champ vidé ne part pas, et l'écran ne laisse pas croire à une suppression", async () => {
    /** LE SENS D'UN CHAMP VIDÉ : vider n'efface
     *  pas. Le portail est la seule surface sans compte du produit, elle
     *  corrige une donnée mais ne la détruit pas ; un doigt qui glisse
     *  emporterait sinon l'email par lequel on renvoie un lien. La valeur
     *  conservée revient donc à l'écran après l'envoi, sinon le client
     *  croit avoir supprimé. */
    const envoi = vi
      .spyOn(apiDepot, "soumettreFormulaireDepot")
      .mockResolvedValue({ recu: true, champs_manquants: [] });
    rendre();
    fireEvent.change(screen.getByLabelText("Ville"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await waitFor(() => expect(envoi).toHaveBeenCalled());
    const envoye = envoi.mock.calls[0][1].coordonnees as Record<string, string>;
    expect(envoye).not.toHaveProperty("ville");
    await waitFor(() =>
      expect((screen.getByLabelText("Ville") as HTMLInputElement).value).toBe("Lyon"),
    );
  });

  it("ne commente plus le formulaire", () => {
    /** « Voici ce que nous avons : vérifiez, corrigez ce qui a changé [...]
     *  Effacer un champ ne le supprime pas de votre dossier » n'est plus
     *  affiché. Ce que le comportement fait, lui, ne
     *  change pas : un champ vidé ne part pas (test suivant). */
    rendre();
    expect(screen.queryByText(/Effacer un champ ne le supprime pas/)).toBeNull();
    expect(screen.queryByText(/Voici ce que nous avons/)).toBeNull();
  });

  it("un back plus ancien qui ne sert pas les coordonnées n'ouvre rien de faux", () => {
    /** Front déployé avant le back : la clé manque, les champs sont vides,
     *  et surtout aucune valeur inventée n'est envoyée. */
    const v = vue();
    delete (v.formulaire as { coordonnees?: unknown }).coordonnees;
    rendre(v);
    expect((screen.getByLabelText("Ville") as HTMLInputElement).value).toBe("");
  });

  it("ne pose aucune question tant que le conseiller n'en a pas demandé", () => {
    /** Vingt et une questions posées à quelqu'un qui voulait envoyer sa
     *  carte d'identité étaient le meilleur moyen qu'il ne fasse ni l'un
     *  ni l'autre. L'état par défaut reste
     *  celui-là : le serveur ne sert pas de définition. */
    rendre();
    expect(screen.queryByText(/profil investisseur/i)).toBeNull();
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("n'envoie que les champs remplis", async () => {
    /** Fiche encore vide côté conseiller : rien n'est pré-rempli, et seul
     *  ce que le client tape part. Aucune clé vide n'est envoyée : elle
     *  n'effacerait rien, mais elle entrerait dans la trace de ce que le
     *  client a confirmé. */
    const envoi = vi
      .spyOn(apiDepot, "soumettreFormulaireDepot")
      .mockResolvedValue({ recu: true, champs_manquants: [] });
    const { onSoumis } = rendre(
      vue({
        coordonnees: {
          email: null, telephone: null, adresse: null, ville: null,
          code_postal: null,
        },
      }),
    );
    fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
      target: { value: "camille@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await waitFor(() =>
      expect(envoi).toHaveBeenCalledWith("jeton-x", {
        coordonnees: { email: "camille@exemple.fr" },
      }),
    );
    await waitFor(() => expect(onSoumis).toHaveBeenCalled());
    expect(await screen.findByText("C'est enregistré, merci.")).toBeInTheDocument();
  });

  it("demande l'adresse postale, pas seulement la ville", () => {
    /** Un dossier d'entrée en relation sans
     *  ligne de voie n'en est pas un. Elle se relit comme les autres. */
    rendre();
    expect((screen.getByLabelText("Adresse postale") as HTMLInputElement).value).toBe(
      "12 rue de la Bourse",
    );
  });

  it("mentionne le dernier envoi quand il y en a eu un", () => {
    rendre(vue({ coordonnees_soumises_le: "2026-08-14T09:00:00Z" }));
    expect(screen.getByText(/^Enregistrées le /)).toBeInTheDocument();
  });

  it("n'envoie que les coordonnées, les pages écrivent leurs réponses", async () => {
    /** Un seul chemin d'écriture par questionnaire : celui de sa page. Ce
     *  formulaire ne connaît plus que l'état civil de contact. */
    const envoi = vi
      .spyOn(apiDepot, "soumettreFormulaireDepot")
      .mockResolvedValue({ recu: true, champs_manquants: [] });
    rendre();
    fireEvent.click(screen.getByRole("button", { name: /Envoyer mes informations/ }));
    await waitFor(() =>
      expect(envoi).toHaveBeenCalledWith("jeton-x", { coordonnees: SERVIES }),
    );
  });

  it("dit ce qui reste à répondre, sans jamais montrer le profil", async () => {
    /** Le profil calculé est une donnée de CONSEIL : elle reste chez le
     *  conseiller. Le client ne reçoit que ce qui l'aide à finir. */
    vi.spyOn(apiDepot, "soumettreFormulaireDepot").mockResolvedValue({
      recu: true,
      champs_manquants: ["connaissance.niveau_global", "esg.flexible"],
    });
    rendre();
    fireEvent.click(screen.getByRole("button", { name: /Envoyer mes informations/ }));
    expect(
      await screen.findByText(/Il reste 2 questions sans réponse/),
    ).toBeInTheDocument();
  });

  it("dit l'échec sans perdre la saisie", async () => {
    /** La valeur saisie PASSE les gardes de la page : ce qu'on teste ici
     *  est le refus venu du serveur (panne, corps refusé), pas la
     *  validation locale du test suivant. */
    vi.spyOn(apiDepot, "soumettreFormulaireDepot").mockRejectedValue(
      new ErreurDepotApi(503, "depot_indisponible", "Réessayez dans quelques minutes."),
    );
    rendre();
    fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
      target: { value: "camille.roux@exemple.fr" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    expect(
      await screen.findByText("Réessayez dans quelques minutes."),
    ).toBeInTheDocument();
    expect((screen.getByLabelText("Adresse e-mail") as HTMLInputElement).value).toBe(
      "camille.roux@exemple.fr",
    );
  });

  describe("un champ qui ne se pose pas se dit À CÔTÉ du champ", () => {
    /** Sur le portail, un e-mail remplacé par « pas-un-email » ferait
     *  rendre au serveur un 422 « Demande mal formée. », affiché tel quel
     *  sous le formulaire. Du jargon de développeur : il ne nomme aucun des cinq champs partis
     *  ensemble et ne dit pas quoi faire. Le `type="email"` du champ ne
     *  bloque rien, ce champ ne vit dans aucun `<form>`. */

    it("nomme le champ, et n'envoie rien", () => {
      const envoi = vi
        .spyOn(apiDepot, "soumettreFormulaireDepot")
        .mockResolvedValue({ recu: true, champs_manquants: [] });
      rendre();
      fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
        target: { value: "pas-un-email" },
      });
      fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));

      expect(
        screen.getByText("Cette adresse e-mail ne semble pas valide."),
      ).toBeInTheDocument();
      expect(screen.queryByText(/mal formée/)).toBeNull();
      expect(envoi).not.toHaveBeenCalled();
      // Le message est rattaché au champ : un lecteur d'écran le lit là où
      // la correction se fait, pas en bas de page.
      const champ = screen.getByLabelText("Adresse e-mail");
      expect(champ).toHaveAttribute("aria-invalid", "true");
      expect(
        document.getElementById(champ.getAttribute("aria-describedby") as string),
      ).toHaveTextContent("Cette adresse e-mail ne semble pas valide.");
    });

    it("le message tombe dès que le client corrige, et l'envoi repart", async () => {
      const envoi = vi
        .spyOn(apiDepot, "soumettreFormulaireDepot")
        .mockResolvedValue({ recu: true, champs_manquants: [] });
      rendre();
      fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
        target: { value: "pas-un-email" },
      });
      fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
      expect(
        screen.getByText("Cette adresse e-mail ne semble pas valide."),
      ).toBeInTheDocument();

      fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
        target: { value: "camille.roux@exemple.fr" },
      });
      expect(screen.queryByText("Cette adresse e-mail ne semble pas valide.")).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
      await waitFor(() => expect(envoi).toHaveBeenCalled());
    });

    it("refuse les formes que l'API du conseiller refuse", () => {
      /** Sinon `jean@`, un téléphone `abc`, un code postal `ABCDE` et une
       *  ville balisée partiraient, et le client lirait
       *  « C'est enregistré, merci. ». */
      const envoi = vi
        .spyOn(apiDepot, "soumettreFormulaireDepot")
        .mockResolvedValue({ recu: true, champs_manquants: [] });
      rendre();
      fireEvent.change(screen.getByLabelText("Adresse e-mail"), {
        target: { value: "jean@" },
      });
      fireEvent.change(screen.getByLabelText("Téléphone"), { target: { value: "abc" } });
      fireEvent.change(screen.getByLabelText("Code postal"), {
        target: { value: "ABCDE" },
      });
      fireEvent.change(screen.getByLabelText("Ville"), {
        target: { value: "<b>Lyon</b>" },
      });
      fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
      expect(screen.getByText("Cette adresse e-mail ne semble pas valide.")).toBeInTheDocument();
      expect(screen.getByText("Ce numéro de téléphone ne semble pas valide.")).toBeInTheDocument();
      expect(screen.getByText("Ce code postal ne semble pas valide.")).toBeInTheDocument();
      expect(screen.getByText("Ce nom de ville ne semble pas valide.")).toBeInTheDocument();
      expect(envoi).not.toHaveBeenCalled();
    });
  });

  it("les coordonnées sont TOUJOURS ouvertes", () => {
    /** Pas de repli : replié, il ne resterait qu'un titre sur la page. Ni chevron, ni état à deviner, et la
     *  phrase qui annonçait ce que le repli cachait n'a plus d'objet. */
    render(<FormulaireDepotClient jeton="jeton-x" vue={vue()} onSoumis={vi.fn()} />);
    expect(screen.getByLabelText("Adresse e-mail")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: /Vos coordonnées personnelles/ }),
    ).toBeNull();
    expect(screen.queryByText(/Email, téléphone, adresse/)).toBeNull();
  });
});
