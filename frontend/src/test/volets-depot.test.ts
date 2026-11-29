/**
 * Le vocabulaire fermé des volets du portail.
 *
 * Même doctrine que le `?retour=` des fiches : la clé vient de l'URL, donc
 * de l'extérieur, et une clé inconnue ne doit jamais sélectionner ce qu'elle
 * demande.
 */
import { describe, expect, it } from "vitest";

import {
  lienPortail, VOLET_PAR_DEFAUT, voletDepuisUrl,
} from "@/lib/volets-depot";

const URL_PORTAIL = "https://app.example.test/depot/jeton-abc";

describe("Le volet demandé par un lien", () => {
  it("ouvre le volet nommé", () => {
    expect(voletDepuisUrl("?volet=coordonnees")).toBe("coordonnees");
    expect(voletDepuisUrl("?volet=coordonnees")).toBe("coordonnees");
  });

  it("retombe sur les pièces sans paramètre", () => {
    /** Le portail a été construit pour ça, et c'est ce que son premier écrit
     *  dit au client. Les liens déjà partis continuent donc d'ouvrir la même
     *  chose qu'hier. */
    expect(voletDepuisUrl("")).toBe("pieces");
    expect(VOLET_PAR_DEFAUT).toBe("pieces");
  });

  it("REFUSE une clé hors vocabulaire", () => {
    /** Sans ce filtre, `?volet=` ferait du contenu d'URL une navigation. */
    expect(voletDepuisUrl("?volet=lcb-ft")).toBe("pieces");
    expect(voletDepuisUrl("?volet=../admin")).toBe("pieces");
  });
});

describe("Le lien pointé sur un volet", () => {
  it("ajoute le paramètre", () => {
    expect(lienPortail(URL_PORTAIL, "coordonnees"))
      .toBe(`${URL_PORTAIL}?volet=coordonnees`);
  });

  it("n'écrit PAS le volet par défaut", () => {
    /** Un lien de pièces reste celui qu'on envoyait hier : un paramètre de
     *  plus dans un mail se remarque, et il n'apprend rien. */
    expect(lienPortail(URL_PORTAIL, "pieces")).toBe(URL_PORTAIL);
  });

  it("respecte une URL qui porte déjà un paramètre", () => {
    expect(lienPortail(`${URL_PORTAIL}?src=mail`, "coordonnees"))
      .toBe(`${URL_PORTAIL}?src=mail&volet=coordonnees`);
  });
});
