import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api-core";
import { messageErreur } from "@/lib/erreurs";

describe("messageErreur", () => {
  it("détaille un 422 de Pydantic champ par champ, joint par « · »", () => {
    /* LE MESSAGE EST CELUI QUE LE SERVEUR POSE VRAIMENT. Ce test a porté « Corps invalide », une approximation que
       l'API n'écrit nulle part : `app/erreurs.py:166` pose exactement « Corps
       de requête invalide. ». La différence n'était pas anodine, c'est cette
       chaîne-là qui distingue un refus de Pydantic - où tout est dans les
       détails - d'un garde métier, dont la phrase porte l'information. */
    const e = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      telephone: "format invalide",
      email: "requis",
    });
    /* `Téléphone` et `E-mail` et non `telephone` et `email` : les deux
       champs sont dans `CHAMPS_FR` car le format de l'adresse est contrôlé
       en saisie. Le refus
       s'affiche désormais sous un champ que le conseiller a sous les yeux,
       il doit en porter le libellé. */
    expect(messageErreur(e, "Erreur.")).toBe(
      "Téléphone : format invalide · Email : requis",
    );
  });

  it("nomme en français le champ qu'un format d'adresse refuse", () => {
    /* Le message du serveur traverse tel quel, préfixe Pydantic retiré :
       c'est celui qu'on a écrit en français côté back. Sans l'entrée
       `email` dans CHAMPS_FR, l'écran affichait « email : Cette adresse... »
       sous un champ intitulé « Email ». */
    const e = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      email: "Value error, Cette adresse e-mail n'est pas valide (exemple : nom@domaine.fr).",
    });
    expect(messageErreur(e, "Erreur.")).toBe(
      "Email : Cette adresse e-mail n'est pas valide (exemple : nom@domaine.fr).",
    );
  });

  it("garde la phrase d'un 422 de garde métier, sans son indice technique", () => {
    /* LE DÉFAUT QUE CE TEST EXISTE POUR EMPÊCHER, mesuré à l'écran sur le
       dépôt d'une attestation de RC pro. Le serveur refuse
       un fichier de 31 Mo par un garde métier : la phrase utile est dans
       `message`, `details` ne porte qu'un indice technique. Jeter la phrase
       laissait le conseiller devant « taille_octets : 31457289 ».

       L'indice ne s'adjoint plus : « (mime :
       application/x-msdownload) » derrière « Type de fichier non accepté. »
       n'apprend rien au conseiller, qui ne voit nulle part ce nom de champ. */
    const e = new ApiError(
      422, "champs_invalides", "Fichier trop volumineux (10 Mo maximum).",
      { taille_octets: "31457289" },
    );
    expect(messageErreur(e, "Erreur.")).toBe("Fichier trop volumineux (10 Mo maximum).");
    const variables = new ApiError(
      422, "champs_invalides",
      "Ce texte contient des variables que l'application ne sait pas remplacer : {inconnue}.",
      { inconnues: "{inconnue}" },
    );
    expect(messageErreur(variables, "Erreur.")).toBe(
      "Ce texte contient des variables que l'application ne sait pas remplacer : {inconnue}.",
    );
  });

  it("la date refusée se dit dans la phrase, sans sa clé technique", () => {
    const e = new ApiError(
      422, "champs_invalides", "La date de signature ne peut pas être dans le futur.",
      { date_signature: "date future" },
    );
    expect(messageErreur(e, "Erreur.")).toBe(
      "La date de signature ne peut pas être dans le futur.",
    );
  });

  it("garde le détail utile d'un garde métier, même sans intitulé", () => {
    // `questionnaires_envois` : la phrase dit que les réponses sont
    // inexploitables, le détail dit lesquelles.
    const e = new ApiError(
      422, "champs_invalides", "Ces réponses ne sont pas exploitables.",
      { reponses: "la question 3 attend un nombre" },
    );
    expect(messageErreur(e, "Erreur.")).toBe(
      "Ces réponses ne sont pas exploitables. (reponses : la question 3 attend un nombre)",
    );
  });

  it("adjoint le détail d'un garde métier quand il nomme un champ de l'écran", () => {
    /* La phrase seule ne dit pas toujours QUEL champ : quand le détail en
       nomme un que l'écran intitule, il reste utile. */
    const e = new ApiError(
      422, "champs_invalides", "La garantie RCP doit commencer avant d'expirer.",
      { rcp_date_debut: "doit précéder la date d'expiration." },
    );
    expect(
      messageErreur(e, "Erreur.", { rcp_date_debut: "Début de garantie RCP" }),
    ).toBe(
      "La garantie RCP doit commencer avant d'expirer. (Début de garantie RCP : doit précéder la date d'expiration.)",
    );
  });

  it("accorde « caractère » au singulier", () => {
    const e = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      objet: "String should have at least 1 character",
    });
    expect(messageErreur(e, "Erreur.", { objet: "Objet" })).toBe(
      "Objet doit faire au moins 1 caractère.",
    );
    const dix = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      nom: "String should have at least 10 characters",
    });
    expect(messageErreur(dix, "Erreur.")).toBe("Nom doit faire au moins 10 caractères.");
  });

  it("nomme en clair le capital social", () => {
    const e = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      capital_social: "Input should be greater than or equal to 0",
    });
    expect(messageErreur(e, "Erreur.")).toBe("Capital social doit valoir au moins 0.");
  });

  it("traduit l'entier à virgule et le nom trop long", () => {
    const e = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      arbitrages_gratuits_par_an: "Input should be a valid integer, got a number with a fractional part",
    });
    expect(messageErreur(e, "Erreur.", { arbitrages_gratuits_par_an: "Arbitrages gratuits par an" })).toBe(
      "Arbitrages gratuits par an doit être un nombre entier.",
    );
    const long = new ApiError(422, "champs_invalides", "Corps de requête invalide.", {
      nom: "Value should have at most 200 items after validation, not 216",
    });
    expect(messageErreur(long, "Erreur.")).toBe("Nom doit faire au plus 200 caractères.");
  });

  it("rend le message du serveur hors 422", () => {
    const e = new ApiError(409, "conflit", "Étape non adjacente");
    expect(messageErreur(e, "Erreur.")).toBe("Étape non adjacente");
  });

  it("rend le message du serveur sur un 422 sans détails", () => {
    const e = new ApiError(422, "validation", "Corps invalide");
    expect(messageErreur(e, "Erreur.")).toBe("Corps invalide");
  });

  it("rend le texte par défaut pour une erreur quelconque", () => {
    expect(messageErreur(new TypeError("boom"), "Erreur de chargement.")).toBe(
      "Erreur de chargement.",
    );
  });
});
