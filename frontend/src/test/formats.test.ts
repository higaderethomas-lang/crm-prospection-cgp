/**
 * Formats d'affichage partagés : une seule définition pour tout le produit.
 *
 * Les écrans écrivaient chacun leur `toFixed(2) + "%"`, si bien qu'une même
 * carte affichait « 8 725,00 » au-dessus de « +0.12% » (indices de marché).
 */
import { describe, expect, it } from "vitest";

import {
  dateCourte, dateDepuisValeur, dateParis, dateDuJourEnToutesLettres, dateHeure,
  dateJourMois, dateLongue, dateLongueAvecJour, dateMoyenne,
  dateProchainRdvCourte, dateRelativeJours, dureeEnAns, euros, fraisGestionFonds,
  heureCourte, montantCompact, montantEnNombre, montantGroupe, montantSaisi,
  nombre, ponctuationFrancaise, pourcentage, pourcentageSigne, retrocessionFonds,
  salutationSelonHeure, tailleFichier,
} from "@/lib/formats";

/** L'espace avant le signe est **insécable** : « 4,50 » ne doit jamais finir
 *  une ligne en laissant « % » commencer la suivante. */
const NBSP = "\u00a0";

describe("pourcentage", () => {
  it("s'écrit à la française : virgule décimale et espace avant le signe", () => {
    expect(pourcentage(4.5)).toBe(`4,50${NBSP}%`);
    expect(pourcentage(0)).toBe(`0,00${NBSP}%`);
  });

  it("garde les décimales demandées, sans les arrondir au plus court", () => {
    // Une annexe qui publie « 2,00 » ne dit pas « 2 ».
    expect(pourcentage(2)).toBe(`2,00${NBSP}%`);
    expect(pourcentage(60, 1)).toBe(`60,0${NBSP}%`);
  });

  it("une donnée absente rend un tiret seul, jamais « - % »", () => {
    // « - % » se lit comme un pourcentage dont on aurait perdu le chiffre.
    expect(pourcentage(null)).toBe("-");
    expect(pourcentage(undefined)).toBe("-");
    expect(pourcentage(Number.NaN)).toBe("-");
  });

  it("zéro n'est pas une absence : il s'affiche", () => {
    expect(pourcentage(0)).not.toBe("-");
  });
});

describe("fraisGestionFonds", () => {
  it("rend un tiret sur un taux non publié", () => {
    // Depuis la migration 0037 la colonne est nullable : les
    // quatre assureurs à rétrocession fusionnée (Abeille, MMA, La Mondiale,
    // La Mondiale Europartner) n'isolent jamais les frais du fonds et l'API
    // rend `null`. Afficher « 0,00 % » y présenterait le fonds le moins cher
    // du marché.
    expect(fraisGestionFonds(null)).toBe("-");
    expect(fraisGestionFonds(undefined)).toBe("-");
  });

  it("affiche le zéro qu'on lui donne, sans juger ce qu'il vaut", () => {
    // **Ce formateur ne décide pas si un zéro est une absence**. Il reçoit un taux DÉJÀ résolu par `fraisGestionEffectif`,
    // qui lui traite un zéro déclaré comme une absence
    // et se replie sur le frais courant du DIC. Un zéro qui arrive jusqu'ici a
    // donc survécu à cette règle : il s'affiche.
    expect(fraisGestionFonds(0)).toBe(`0,00${NBSP}%`);
  });

  it("affiche les frais publiés comme un pourcentage français", () => {
    expect(fraisGestionFonds(1.75)).toBe(`1,75${NBSP}%`);
    expect(fraisGestionFonds(0.4)).toBe(`0,40${NBSP}%`);
  });
});

describe("retrocessionFonds", () => {
  it("se lit exactement comme les frais de gestion, sa colonne voisine", () => {
    // Les deux se lisent côte à côte dans les quatre tableaux de fonds : une
    // différence de format entre colonnes voisines se lit comme une
    // différence de nature.
    expect(retrocessionFonds(null)).toBe("-");
    expect(retrocessionFonds(undefined)).toBe("-");
    expect(retrocessionFonds(0)).toBe(`0,00${NBSP}%`);
    expect(retrocessionFonds(0.9)).toBe(`0,90${NBSP}%`);
  });
});

describe("pourcentageSigne", () => {
  it("porte le signe d'une variation, positive comme négative", () => {
    expect(pourcentageSigne(0.12)).toBe(`+0,12${NBSP}%`);
    expect(pourcentageSigne(-1.5)).toBe(`-1,50${NBSP}%`);
    expect(pourcentageSigne(0)).toBe(`0,00${NBSP}%`);
  });
});

describe("euros", () => {
  it("sans centimes, séparateurs français", () => {
    expect(euros(250000)).toMatch(/^250\s?000\s?€$/);
    expect(euros(null)).toBe("-");
  });
});

describe("montantCompact", () => {
  it("compacte en K€ et M€, décimale à la française", () => {
    expect(montantCompact(450)).toBe("450\u00A0€");
    expect(montantCompact(45_000)).toBe("45\u00A0k€");
    expect(montantCompact(1_200_000)).toBe("1,2\u00A0M€");
    // La décimale nulle disparaît : « 1M€ », jamais « 1,0M€ ».
    expect(montantCompact(1_000_000)).toBe("1\u00A0M€");
  });

  it("arrondit sous le millier et rend un tiret sur l'absence", () => {
    // Palier K€ dès 999,5, comme au million.
    expect(montantCompact(999.6)).toBe("1\u00A0k€");
    expect(montantCompact(null)).toBe("-");
    expect(montantCompact(Number.NaN)).toBe("-");
  });

  // Palier ajouté avec la colonne « Encours » des tableaux de fonds :
  // le plus gros actif net du référentiel vaut 128,4 Md€ et
  // s'écrivait « 128410M€ ».
  it("compacte le milliard en Md€", () => {
    expect(montantCompact(128_410_000_000)).toBe("128,4\u00A0Md€");
    expect(montantCompact(1_000_000_000)).toBe("1\u00A0Md€");
    // Juste sous le seuil : on reste en millions.
    expect(montantCompact(999_000_000)).toBe("999\u00A0M€");
  });

  it("garde le signe des négatifs et passe en M€ dès 999 500", () => {
    expect(montantCompact(-2_500_000)).toBe("-2,5\u00A0M€");
    expect(montantCompact(-45_000)).toBe("-45\u00A0k€");
    expect(montantCompact(999_600)).toBe("1\u00A0M€");
    expect(montantCompact(999_400)).toBe("999\u00A0k€");
  });
});

describe("dates", () => {
  const d = new Date(2026, 0, 5); // 5 janvier 2026, heure locale
  it("courte : jj/mm/aaaa", () => {
    expect(dateCourte(d)).toBe("05/01/2026");
  });
  it("jour et mois abrégé, sans année dans l'année en cours", () => {
    // L'année s'ajoute hors de l'année en cours : la date se pose dans l'année courante pour rester stable.
    expect(dateJourMois(new Date(new Date().getFullYear(), 0, 5))).toBe("5 janv.");
  });
  it("moyenne : JJ/MM/AAAA partout à l'écran", () => {
    expect(dateMoyenne(d)).toBe("05/01/2026");
    expect(dateMoyenne(new Date(2026, 8, 4))).toBe("04/09/2026");
    expect(dateMoyenne(new Date(2040, 5, 1))).toBe("01/06/2040");
  });
  it("longue : mois en toutes lettres", () => {
    expect(dateLongue(d)).toBe("5 janvier 2026");
  });
  it("date et heure courtes", () => {
    expect(dateHeure(new Date(2026, 7, 13, 14, 5))).toBe("13/08/2026 14:05");
  });
  it("une date absente rend un tiret", () => {
    expect(dateCourte(null)).toBe("-");
    expect(dateLongue(undefined)).toBe("-");
    expect(dateMoyenne(null)).toBe("-");
  });
});

/* Les chaînes calendaires « YYYY-MM-DD » s'ancrent à
   minuit LOCAL dans TOUS les formats de date (new Date("2026-08-14") seul
   vaut minuit UTC, soit la veille à l'ouest de Greenwich) : la précaution
   de dateLongueAvecJour devient le point de vérité unique. */
describe("dates calendaires « YYYY-MM-DD » : minuit local", () => {
  it("dateDepuisValeur ancre une chaîne calendaire à minuit LOCAL", () => {
    const d = dateDepuisValeur("2026-08-14");
    expect([d.getFullYear(), d.getMonth(), d.getDate()]).toEqual([2026, 7, 14]);
    expect([d.getHours(), d.getMinutes()]).toEqual([0, 0]);
  });

  it("laisse passer les horodatages complets et les Date tels quels", () => {
    expect(dateDepuisValeur("2026-08-14T15:30:00Z").toISOString()).toBe(
      "2026-08-14T15:30:00.000Z",
    );
    const d = new Date(2026, 7, 14);
    expect(dateDepuisValeur(d)).toBe(d);
  });

  it("tous les formats calendaires rendent le bon jour depuis une chaîne YYYY-MM-DD", () => {
    expect(dateCourte("2026-01-05")).toBe("05/01/2026");
    expect(dateJourMois(`${new Date().getFullYear()}-01-05`)).toBe("5 janv.");
    expect(dateMoyenne("2026-01-05")).toBe("05/01/2026");
    expect(dateLongue("2026-01-05")).toBe("5 janvier 2026");
  });
});

/* Date longue avec le jour de semaine (section Rendez-vous de la fiche).
   L'entrée est un jour calendaire sans horaire ("2026-08-14") : ancré à
   minuit LOCAL, jamais parsé tel quel (new Date("2026-08-14") vaut minuit
   UTC, la veille à l'ouest de Greenwich : précaution JournalSection). */
describe("dateLongueAvecJour", () => {
  /* LE JOUR PREND SA MAJUSCULE : la
     chaîne ouvre une ligne de carte (section Rendez-vous), elle n'est
     jamais enchâssée dans une phrase. Seule la première lettre change. */
  it("rend le jour de semaine en toutes lettres, capitalisé", () => {
    expect(dateLongueAvecJour("2026-08-14")).toBe("Vendredi 14/08/2026");
  });

  it("accepte le format horodaté en ne gardant que le jour", () => {
    expect(dateLongueAvecJour("2026-08-14T00:00:00Z")).toBe("Vendredi 14/08/2026");
  });

  it("absente rend un tiret", () => {
    expect(dateLongueAvecJour(null)).toBe("-");
  });
});

/* Heure optionnelle des rendez-vous : l'API sert
   "HH:MM:SS", l'input time produit "HH:MM", l'écran affiche "14h30". */
describe("heureCourte", () => {
  it('accepte le format API ("14:30:00") comme celui de l\'input ("14:30")', () => {
    expect(heureCourte("14:30:00")).toBe("14h30");
    expect(heureCourte("14:30")).toBe("14h30");
  });

  it('omet les minutes nulles et le zéro de tête : "09:00:00" -> "9h"', () => {
    expect(heureCourte("09:00:00")).toBe("9h");
  });

  it('minuit garde son double zéro : "00:00" -> "00h", jamais "0h"', () => {
    expect(heureCourte("00:00")).toBe("00h");
    expect(heureCourte("00:30:00")).toBe("00h30");
  });

  it("nul, indéfini ou vide -> chaîne vide", () => {
    expect(heureCourte(null)).toBe("");
    expect(heureCourte(undefined)).toBe("");
    expect(heureCourte("")).toBe("");
  });
});

describe("salutationSelonHeure", () => {
  it("dit bonjour avant 18h heure de Paris, bonsoir après", () => {
    // 15:59 UTC en août = 17:59 à Paris (UTC+2) ; 16:00 UTC = 18:00.
    expect(salutationSelonHeure(new Date("2026-08-14T15:59:00Z"))).toBe("Bonjour");
    expect(salutationSelonHeure(new Date("2026-08-14T16:00:00Z"))).toBe("Bonsoir");
    expect(salutationSelonHeure(new Date("2026-08-14T06:00:00Z"))).toBe("Bonjour");
  });

  it("suit l'heure de PARIS, pas l'UTC : heure d'hiver comprise", () => {
    // 17:30 UTC en janvier = 18:30 à Paris (UTC+1) : déjà le soir.
    expect(salutationSelonHeure(new Date("2026-01-14T17:30:00Z"))).toBe("Bonsoir");
  });

  it("minuit à Paris est un matin, jamais une 24e heure", () => {
    // 22:30 UTC en août = 00:30 à Paris le lendemain.
    expect(salutationSelonHeure(new Date("2026-08-14T22:30:00Z"))).toBe("Bonjour");
  });
});

describe("dateDuJourEnToutesLettres", () => {
  it("écrit le jour de semaine, le jour, le mois et l'année en français", () => {
    // Date construite par composantes LOCALES : aucune conversion UTC en jeu.
    expect(dateDuJourEnToutesLettres(new Date(2026, 7, 14))).toBe(
      "vendredi 14 août 2026",
    );
  });
});

/* Date courte d'un rendez-vous à venir (Tableau de bord) : « Aujourd'hui »/« Demain » les deux premiers jours,
   jamais l'heure ici (dans son propre badge). `aujourdhui` est injecté :
   pas de dépendance à la date réelle du poste qui lance les tests. */
describe("dateProchainRdvCourte", () => {
  const aujourdhui = "2026-08-15";

  it("aujourd'hui se dit « Aujourd'hui »", () => {
    expect(dateProchainRdvCourte("2026-08-15", aujourdhui)).toBe("Aujourd'hui");
  });

  it("demain se dit « Demain »", () => {
    expect(dateProchainRdvCourte("2026-08-16", aujourdhui)).toBe("Demain");
  });

  it("à partir d'après-demain, la vraie date courte", () => {
    expect(dateProchainRdvCourte("2026-08-17", aujourdhui)).toBe("lun. 17 août");
  });

  it("demain à cheval sur un changement de mois reste « Demain »", () => {
    expect(dateProchainRdvCourte("2026-09-01", "2026-08-31")).toBe("Demain");
  });
});

describe("dateRelativeJours", () => {
  const maintenant = new Date(2026, 7, 14, 0, 10);

  it("compare des jours calendaires locaux, pas des tranches de 24 h", () => {
    // 23h50 la veille et 0h10 : vingt minutes d'écart, mais c'était hier.
    expect(dateRelativeJours(new Date(2026, 7, 13, 23, 50), maintenant)).toBe("hier");
    expect(dateRelativeJours(new Date(2026, 7, 14, 0, 5), maintenant)).toBe(
      "aujourd'hui",
    );
  });

  it("au-delà d'hier, compte les jours", () => {
    expect(dateRelativeJours(new Date(2026, 7, 2, 10, 0), maintenant)).toBe(
      "il y a 12 jours",
    );
  });
});

/** Le séparateur de milliers du produit : l'espace insécable ÉTROIT, celui
 *  qu'`Intl` pose en français (`euros`, les tuiles, les tableaux). Un
 *  montant se lit pareil dans sa case et dans son total. */
const FINE = "\u202f";

describe("montantGroupe", () => {
  it("groupe les milliers : « 100 000 » se lit, « 100000 » se compte", () => {
    // Les cases du bilan affichaient la frappe brute, seules du produit à
    // ne pas grouper.
    expect(montantGroupe("100000")).toBe(`100${FINE}000`);
    expect(montantGroupe("500000")).toBe(`500${FINE}000`);
    expect(montantGroupe("1234567")).toBe(`1${FINE}234${FINE}567`);
  });

  it("laisse tranquilles les nombres sous mille et la case vide", () => {
    expect(montantGroupe("999")).toBe("999");
    expect(montantGroupe("0")).toBe("0");
    expect(montantGroupe("")).toBe("");
  });

  it("garde les décimales telles qu'elles sont tapées", () => {
    expect(montantGroupe("1250,5")).toBe(`1${FINE}250,5`);
    expect(montantGroupe("1250,")).toBe(`1${FINE}250,`);
    expect(montantGroupe("1250.75")).toBe(`1${FINE}250.75`);
  });

  it("regroupe un montant déjà groupé sans le dédoubler", () => {
    expect(montantGroupe(`1${FINE}234${FINE}567`)).toBe(`1${FINE}234${FINE}567`);
    expect(montantGroupe("1 234 567")).toBe(`1${FINE}234${FINE}567`);
  });

  it("rend tel quel ce qui n'est pas un nombre : on n'abîme pas une saisie", () => {
    expect(montantGroupe("environ 100000")).toBe("environ 100000");
    expect(montantGroupe("100000 €")).toBe("100000 €");
  });
});

describe("montantSaisi", () => {
  it("retire les séparateurs de milliers : le bilan stocke des chiffres", () => {
    expect(montantSaisi(`100${FINE}000`)).toBe("100000");
    expect(montantSaisi("100 000")).toBe("100000");
    expect(montantSaisi("100\u00a0000")).toBe("100000");
  });

  it("ne touche à rien d'autre", () => {
    expect(montantSaisi("1250,5")).toBe("1250,5");
    expect(montantSaisi("")).toBe("");
  });
});

describe("montantEnNombre", () => {
  it("lit un montant groupé, virgule décimale comprise", () => {
    expect(montantEnNombre(`100${FINE}000`)).toBe(100000);
    expect(montantEnNombre("100 000")).toBe(100000);
    expect(montantEnNombre("1250,5")).toBe(1250.5);
    expect(montantEnNombre("1250.5")).toBe(1250.5);
  });

  it("une frappe en cours ne vaut jamais NaN", () => {
    // « 1250, » pendant qu'on tape les centimes : `Number` rendait NaN, que
    // le `|| 0` des écrans changeait en zéro enregistré.
    expect(montantEnNombre("1250,")).toBe(1250);
    expect(montantEnNombre("")).toBe(0);
    expect(montantEnNombre(null)).toBe(0);
    expect(montantEnNombre("à confirmer")).toBe(0);
  });

  // « 1.234,56 » se lisait 1,234.
  it("retire les milliers ponctuels quand l'autre signe porte la décimale", () => {
    expect(montantEnNombre("1.234,56")).toBe(1234.56);
    expect(montantEnNombre("1.234.567")).toBe(1234567);
    expect(montantEnNombre("1,234.56")).toBe(1234.56);
  });

  // Les taux passent par la même lecture (crédits, assurance emprunteur) : un
  // seul séparateur reste la décimale, trois chiffres derrière compris.
  it("garde la décimale d'un taux à trois chiffres", () => {
    expect(montantEnNombre("1,125")).toBe(1.125);
    expect(montantEnNombre("0,345")).toBe(0.345);
    expect(montantEnNombre("1.125")).toBe(1.125);
  });
});

describe("dureeEnAns", () => {
  it("rend une année pleine sans décimale", () => {
    // Une durée sort d'une division par 365,25 : « 10,01 ans » sur un dix ans,
    // « 8,0 » sur un huit ans. On veut des chiffres ronds.
    expect(dureeEnAns(10)).toBe("10 ans");
    expect(dureeEnAns(10.01)).toBe("10 ans");
    expect(dureeEnAns(8)).toBe("8 ans");
  });

  it("garde la décimale quand elle dit quelque chose", () => {
    // Un rappel à 2,5 ans est une date de constatation, pas un arrondi :
    // l'effacer avancerait le rappel d'un semestre.
    expect(dureeEnAns(2.5)).toBe("2,5 ans");
  });

  it("accorde le singulier sous deux ans", () => {
    expect(dureeEnAns(1)).toBe("1 an");
    expect(dureeEnAns(1.5)).toBe("1,5 an");
    expect(dureeEnAns(2)).toBe("2 ans");
  });

  it("rend un tiret sans durée", () => {
    expect(dureeEnAns(null)).toBe("-");
    expect(dureeEnAns(undefined)).toBe("-");
    expect(dureeEnAns(Number.NaN)).toBe("-");
  });
});

describe("nombre nu", () => {
  it("écrit la décimale à la française, jamais à l'anglaise", () => {
    // Sharpe, DSR et base 100 : les trois grandeurs qui ne portent ni
    // pourcent ni euro, et qui s'écrivaient « 1.24 » et « 105.3 » dans une
    // interface française.
    expect(nombre(1.24)).toBe("1,24");
    expect(nombre(105.3, 1)).toBe("105,3");
    expect(nombre(-0.37)).toBe("-0,37");
    expect(nombre(2, 0)).toBe("2");
  });

  it("rend un tiret sur un nul, comme ses voisins", () => {
    expect(nombre(null)).toBe("-");
    expect(nombre(undefined)).toBe("-");
    expect(nombre(Number.NaN)).toBe("-");
  });
});

describe("taille de fichier", () => {
  it("bascule en mégaoctets au kibioctet près, pas au millier", () => {
    // 1 023 Kio restent des kilo-octets ; le passage se fait à 1 024, comme
    // le calcul qui suit (`ko / 1024`). Un seuil à 1 000 afficherait
    // « 1,0 Mo » pour 1 000 Kio, soit un mégaoctet qui n'existe pas encore.
    expect(tailleFichier(1023 * 1024)).toBe("1023 Ko");
    expect(tailleFichier(1024 * 1024)).toBe("1,0 Mo");
    expect(tailleFichier(2.4 * 1024 * 1024)).toBe("2,4 Mo");
  });

  it("garde le kilo-octet rond et ne rend rien sans taille", () => {
    expect(tailleFichier(512 * 1024 + 300)).toBe("512 Ko");
    expect(tailleFichier(null)).toBe("");
    expect(tailleFichier(Number.NaN)).toBe("");
  });
});

describe("ponctuationFrancaise", () => {
  /** Sur la lecture d'un questionnaire : ne pas revenir à la ligne pour
   *  un seul point d'interrogation.
   *  L'espace fine insécable est la règle du français, et elle interdit au
   *  navigateur de couper entre le mot et son signe. */
  const FINE = "\u202f";

  it("recolle la ponctuation double par une espace fine insécable", () => {
    expect(ponctuationFrancaise("Depuis combien de temps investissez-vous ?"))
      .toBe(`Depuis combien de temps investissez-vous${FINE}?`);
    expect(ponctuationFrancaise("Attention !")).toBe(`Attention${FINE}!`);
    expect(ponctuationFrancaise("Origine des fonds : épargne"))
      .toBe(`Origine des fonds${FINE}: épargne`);
  });

  it("absorbe l'espace insécable ordinaire, déjà posée par certaines sources", () => {
    expect(ponctuationFrancaise("Prêt\u00a0?")).toBe(`Prêt${FINE}?`);
  });

  it("ne fabrique pas d'espace là où il n'y en a pas", () => {
    // Une ponctuation déjà collée le reste : rien ne s'insère.
    expect(ponctuationFrancaise("Vraiment?")).toBe("Vraiment?");
    // Et ce qui ne porte pas d'espace avant le signe est intact : une heure
    // (« 9:00 ») ou un protocole (« https://... ») ne se disloquent pas.
    expect(ponctuationFrancaise("Rendez-vous à 9:00")).toBe("Rendez-vous à 9:00");
    expect(ponctuationFrancaise("https://exemple.fr")).toBe("https://exemple.fr");
  });
});

describe("dateParis", () => {
  it("donne le jour de Paris, sans l'heure (provenance des fonds)", () => {
    expect(dateParis("2026-11-09T21:05:00Z")).toBe("09/11/2026");
    // 23h30 UTC le 11 : déjà le 12 à Paris.
    expect(dateParis("2026-11-11T23:30:00Z")).toBe("12/11/2026");
    expect(dateParis(null)).toBe("");
    expect(dateParis("pas une date")).toBe("");
  });
});
