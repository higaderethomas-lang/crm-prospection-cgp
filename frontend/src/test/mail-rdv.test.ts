/**
 * Rendu du mail de confirmation de RDV. Le front ne porte PAS les textes :
 * ils arrivent du back (modèle effectif
 * du CGP, personnalisé ou par défaut). Ces tests figent donc la
 * SUBSTITUTION, alignée mot pour mot sur `rendre()` du back : objet aux
 * deux noms, bonjour au prénom, date (heure comprise), ancre du lien,
 * signature servie. Les textes eux-mêmes sont figés côté back
 * (`tests/test_emails_programmes.py::TestTextesActes`).
 */
import { describe, expect, it } from "vitest";

import {
  construireMailRdv,
  corpsAvecSignature,
  insererAncreVisio,
  lienMailto,
  modeleAvecLienDepot,
  retirerLigneVisio,
} from "@/lib/mail-rdv";

const MODELE_R0 = {
  objet: "Bilan patrimonial",
  corps:
    "{bonjour_prenom}\n\n" +
    "Comme convenu, je vous confirme notre premier échange du {date}.\n\n" +
    "- Dernier avis d'impôt\n\n" +
    "Vous pouvez déposer vos documents en toute sécurité ici : {lien_depot}\n\n" +
    "Bonne journée à vous,\n\n" +
    "{signature}",
};

const MODELE_SANS_LIEN = {
  objet: "Préconisation d'investissement",
  corps: "{bonjour_prenom}\n\nRendez-vous le {date}.\n\n{signature}",
};

const SIGNATURE = "Wilfrid BOUVIER\nGérant privé - Cabinet Garnier\n06 12 34 56 78";

const base = {
  email: "l.martin@exemple.fr",
  prenom: "Luc",
  nom: "Martin",
  dateRdv: "2026-08-20",
  modele: MODELE_SANS_LIEN,
  cgp: { prenom: "Wilfrid", nom: "Bouvier" },
  signature: SIGNATURE,
};

describe("construireMailRdv", () => {
  it("remplit le destinataire depuis l'email de la personne", () => {
    expect(construireMailRdv(base).destinataire).toBe("l.martin@exemple.fr");
  });

  // Objet « {Prénom NOM client} et {Prénom NOM CGP} - {objet du modèle} »,
  // noms de famille en majuscules (lib/noms.ts).
  it("compose l'objet avec les deux noms et l'objet du modèle", () => {
    expect(construireMailRdv(base).sujet).toBe(
      "Luc MARTIN et Wilfrid BOUVIER - Préconisation d'investissement",
    );
  });

  it("objet sans prénom client : le nom seul, sans espace orphelin", () => {
    expect(construireMailRdv({ ...base, prenom: null }).sujet).toBe(
      "MARTIN et Wilfrid BOUVIER - Préconisation d'investissement",
    );
  });

  it("objet sans CGP nommé : l'objet du modèle seul, sans « et » orphelin", () => {
    expect(
      construireMailRdv({
        ...base,
        prenom: null,
        nom: "",
        cgp: { prenom: "", nom: "" },
      }).sujet,
    ).toBe("Préconisation d'investissement");
  });

  it("insère la date du RDV en toutes lettres dans le corps", () => {
    expect(construireMailRdv(base).corps).toContain("20 août 2026");
  });

  // L'heure suit la date jusque dans le mail, sinon le
  // client reçoit une confirmation sans l'heure que la carte kanban affiche.
  it("ajoute l'heure à la date quand elle est fournie", () => {
    expect(construireMailRdv({ ...base, heureRdv: "14:30" }).corps).toContain(
      "20 août 2026 à 14h30",
    );
    expect(construireMailRdv({ ...base, heureRdv: null }).corps).not.toContain(
      "14h30",
    );
  });

  it("salue par le prénom quand il est connu, sans lui sinon", () => {
    expect(construireMailRdv(base).corps).toContain("Bonjour Luc,");
    expect(construireMailRdv({ ...base, prenom: null }).corps).toContain("Bonjour,");
  });

  // `{salutation}` est devenue `{bonjour_prenom}`. Les modèles anciens
  // portent encore l'ancien nom en
  // base ; cesser de le substituer enverrait « {salutation} » en clair chez
  // le client. Même compatibilité qu'au back (`rendre`).
  it("comprend encore l'ancienne variable {salutation}", () => {
    const corps = construireMailRdv({
      ...base,
      modele: { objet: "Objet", corps: "{salutation}\n\nÀ bientôt." },
    }).corps;
    expect(corps).not.toContain("{salutation}");
    expect(corps).toContain("Bonjour Luc,");
  });

  // La signature N'EST PLUS posée ici : la
  // variable traverse la modale et la file, et ne devient du texte qu'à
  // l'envoi, côté serveur. Le CGP relit SA phrase, pas quinze lignes de
  // mentions légales, et une signature corrigée aux Réglages part même
  // dans un mail déjà préparé.
  it("laisse la variable de signature au serveur", () => {
    const corps = construireMailRdv(base).corps;
    expect(corps.endsWith("{signature}")).toBe(true);
    expect(corps).not.toContain(SIGNATURE);
  });

  it("le repli mailto:, lui, pose la signature : il n'a pas de serveur", () => {
    const corps = construireMailRdv(base).corps;
    expect(corpsAvecSignature(corps, SIGNATURE).endsWith(SIGNATURE)).toBe(true);
    expect(corpsAvecSignature(corps, SIGNATURE)).not.toContain("{signature}");
  });

  it("insère le lien de dépôt à l'ancre du modèle", () => {
    const url = "https://crm.cabinet.example/depot/jeton-x";
    const corps = construireMailRdv({
      ...base, modele: MODELE_R0, lienDepot: url,
    }).corps;
    expect(corps).toContain(
      `Vous pouvez déposer vos documents en toute sécurité ici : ${url}`,
    );
    expect(corps).not.toContain("{lien_depot}");
  });

  it("sans lien : la ligne de l'ancre disparaît, le corps se referme", () => {
    const corps = construireMailRdv({
      ...base, modele: MODELE_R0, lienDepot: null,
    }).corps;
    expect(corps).not.toContain("{lien_depot}");
    expect(corps).not.toContain("en toute sécurité ici");
    expect(corps).not.toContain("\n\n\n");
    expect(corps.endsWith("{signature}")).toBe(true);
  });

  it("un modèle sans ancre ignore le lien fourni", () => {
    const url = "https://crm.cabinet.example/depot/jeton-x";
    expect(construireMailRdv({ ...base, lienDepot: url }).corps).not.toContain(url);
  });

  // Le modèle est celui du CGP : l'ancre peut vivre où il l'a mise, y
  // compris sur une étape qui n'en portait pas par défaut.
  it("modeleAvecLienDepot suit l'ancre du modèle effectif", () => {
    expect(modeleAvecLienDepot(MODELE_R0)).toBe(true);
    expect(modeleAvecLienDepot(MODELE_SANS_LIEN)).toBe(false);
    expect(
      modeleAvecLienDepot({ objet: "X", corps: "Déposez ici : {lien_depot}" }),
    ).toBe(true);
  });

  // Corps entier figé : les `toContain` sont aveugles aux sauts de ligne,
  // or la file automatique du back rend le MÊME modèle par le même
  // algorithme. Toute divergence ferait deux mails différents chez le
  // client selon qu'il part de la modale ou de la file.
  it("le corps entier, sauts de ligne compris, colle au rendu du back", () => {
    const { corps } = construireMailRdv({
      ...base,
      prenom: "Coralie",
      nom: "Conformité",
      heureRdv: "11:00",
      modele: MODELE_R0,
      lienDepot: "https://cabinet.test/depot/jeton",
    });
    expect(corps).toBe(
      "Bonjour Coralie,\n\n" +
      "Comme convenu, je vous confirme notre premier échange du 20 août 2026 à 11h.\n\n" +
      "- Dernier avis d'impôt\n\n" +
      "Vous pouvez déposer vos documents en toute sécurité ici : https://cabinet.test/depot/jeton\n\n" +
      "Bonne journée à vous,\n\n" +
      // La variable, pas le texte : le serveur la pose à l'envoi.
      "{signature}",
    );
  });
});

describe("lienMailto", () => {
  it("construit un mailto: encodé (destinataire, sujet, corps)", () => {
    const lien = lienMailto({
      destinataire: "l.martin@exemple.fr",
      sujet: "Luc MARTIN et Wilfrid BOUVIER - Bilan patrimonial",
      corps: "Bonjour Luc,\n\nA bientôt.",
    });
    expect(lien.startsWith("mailto:l.martin%40exemple.fr?")).toBe(true);
    expect(lien).toContain("subject=Luc%20MARTIN%20et%20Wilfrid%20BOUVIER%20-%20Bilan%20patrimonial");
    // Sauts de ligne en CRLF (%0D%0A), RFC 6068.
    expect(lien).toContain("body=Bonjour%20Luc%2C%0D%0A%0D%0AA%20bient%C3%B4t.");
  });
});

/**
 * Ancre du lien de visioconférence. Le Meet n'existe
 * pas au moment de la composition : c'est le serveur qui crée l'événement
 * à l'envoi. Le front pose donc une ANCRE, visible et déplaçable dans
 * l'aperçu, et le serveur la remplace (ou retire sa ligne).
 */
describe("ancre du lien de visioconférence", () => {
  const CORPS = "Bonjour Luc,\n\nRendez-vous le 20 août.\n\n{signature}";

  it("pose la ligne du lien AVANT la signature", () => {
    expect(insererAncreVisio(CORPS)).toBe(
      "Bonjour Luc,\n\nRendez-vous le 20 août.\n\n" +
      "Lien de la visioconférence : {lien_visio}\n\n{signature}",
    );
  });

  it("pose la ligne en pied quand le corps n'a pas de signature", () => {
    expect(insererAncreVisio("Bonjour Luc,\n\nÀ jeudi.")).toBe(
      "Bonjour Luc,\n\nÀ jeudi.\n\nLien de la visioconférence : {lien_visio}",
    );
  });

  it("ne pose rien une seconde fois : le conseiller l'a peut-être déplacée", () => {
    const deplace = "Bonjour,\n\nOn se voit ici : {lien_visio}\n\n{signature}";
    expect(insererAncreVisio(deplace)).toBe(deplace);
  });

  it("retire la ligne et sa ligne vide, comme celle du lien de dépôt", () => {
    expect(retirerLigneVisio(insererAncreVisio(CORPS))).toBe(CORPS);
  });

  it("laisse intact un corps sans ancre", () => {
    expect(retirerLigneVisio(CORPS)).toBe(CORPS);
  });

  // Le repli mailto: ne passe par aucun serveur : personne n'y crée
  // d'événement, donc personne ne peut y remplacer l'ancre. La laisser
  // enverrait « {lien_visio} » en clair au client.
  it("le corps du repli mailto: perd l'ancre avec la signature posée", () => {
    const corps = corpsAvecSignature(insererAncreVisio(CORPS), SIGNATURE);
    expect(corps).not.toContain("{lien_visio}");
    expect(corps).not.toContain("Lien de la visioconférence");
    expect(corps.endsWith(SIGNATURE)).toBe(true);
  });
});
