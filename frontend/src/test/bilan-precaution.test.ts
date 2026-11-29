/**
 * L'épargne de précaution côté écran (bloc 9.4).
 *
 * Le corpus `tools/cas_reference_bilan.json` est lu ici ET par
 * `backend/tests/test_bilan_precaution.py` : le front affiche le statut
 * pendant la saisie, le serveur le sert à la base client, ils ne peuvent
 * pas dire deux choses du même dossier.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  chargeEmpruntAnnuelle, chargesCourantesAnnuelles, chargesRenseignees,
  decaissementsAnnuels, loyerResidencePrincipaleAnnuel, precautionProposee, statutPrecaution,
  synthesePrecaution, CONFORME, INSUFFISANTE, NON_RENSEIGNEE,
} from "@/lib/bilan-precaution";
import { syntheseCredits } from "@/lib/bilan-credits";
import type { ParametresBilan } from "@/lib/bilan-revenus";

const P = {
  millesime: 2026,
  precaution: { mois_de_charges: 3, seuil_excedent_pct: 150 },
  endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5 },
  retraite: {},
  revenus: {},
} as unknown as ParametresBilan;

const CORPUS = JSON.parse(
  readFileSync(resolve(__dirname, "./corpus/cas_reference_bilan.json"), "utf-8"),
) as { precaution: { nom: string; affectee: number; cible: number; statut: string }[] };

describe("Le statut, aux bornes exactes, comme au serveur", () => {
  it.each(CORPUS.precaution.map((cas) => [cas.nom, cas] as const))("%s", (_nom, cas) => {
    expect(statutPrecaution(cas.affectee, cas.cible, P)).toBe(cas.statut);
  });
});

describe("L'affectation est partielle", () => {
  it("un livret peut n'être affecté qu'en partie", () => {
    /** « Sur un livret A de 40 000 euros, le client peut n'affecter que
     *  20 000 euros, le reste étant mobilisable. » */
    const resume = synthesePrecaution({
      liquiditesSupports: [
        { id: "a", type: "livret_a", titulaire: "foyer", solde: "40 000",
          precaution: true, montant_precaution: "20 000" },
      ],
      loyerCharges: "24 000",
    }, P);
    expect(resume.liquiditesTotales).toBe(40000);
    expect(resume.affectee).toBe(20000);
    expect(resume.mobilisable).toBe(20000);
  });

  it("une affectation ne dépasse jamais le solde", () => {
    const resume = synthesePrecaution({
      liquiditesSupports: [
        { id: "a", type: "livret_a", titulaire: "foyer", solde: "10 000",
          precaution: true, montant_precaution: "30 000" },
      ],
    }, P);
    expect(resume.affectee).toBe(10000);
    expect(resume.mobilisable).toBe(0);
  });
});

describe("La cible", () => {
  it("se calcule en mois de décaissements, mensualités de crédit comprises", () => {
    const fiche = { chargesEmprunt: "78 000", loyerCharges: "12 000" };
    // Le crédit n'est pas une charge courante (E4) : les deux termes se
    // lisent à part, et c'est leur somme qui fait la cible.
    expect(chargesCourantesAnnuelles(fiche)).toBe(12000);
    expect(chargeEmpruntAnnuelle(fiche, P)).toBe(78000);
    expect(decaissementsAnnuels(fiche, P)).toBe(90000);
    const resume = synthesePrecaution({ ...fiche, liquiditesSupports: [
      { id: "a", type: "livret_a", titulaire: "foyer", solde: "1" },
    ] }, P);
    expect(resume.cible).toBe(22500);
    expect(resume.chargesCourantesAnnuelles).toBe(12000);
    expect(resume.chargeEmpruntAnnuelle).toBe(78000);
  });

  it("un crédit terminé ne compte plus dans la charge d'emprunt (socle credit_en_cours)", () => {
    /** Jumelle de `test_un_credit_termine_ne_compte_plus_dans_la_charge_d_emprunt` :
     *  le bloc reste rempli, le champ d'avant ne revient pas. */
    const fiche = {
      chargesEmprunt: "6 000",
      credits: [
        { id: "c", type: "auto", titulaire: "foyer", mensualite: "800" },
        { id: "auto", type: "auto", titulaire: "foyer", mensualite: "500", date_fin: "2025-06-01" },
      ],
    };
    expect(chargeEmpruntAnnuelle(fiche, P)).toBe(9600);
  });

  it("les trois cases d'une charge comptent toutes", () => {
    expect(chargesCourantesAnnuelles({
      loyerCharges: "6 000", loyerChargesPersonne1: "3 000", loyerChargesPersonne2: "3 000",
    })).toBe(12000);
  });

  it("celle que le client dit prime sur le calcul", () => {
    /** Cas type : « le client a 130 000 euros de côté et souhaite en
     *  laisser 25 000 en précaution ». */
    const resume = synthesePrecaution({
      liquiditesSupports: [
        { id: "a", type: "livret_a", titulaire: "foyer", solde: "130 000",
          precaution: true, montant_precaution: "25 000" },
      ],
      chargesEmprunt: "90 000",
      precautionCibleMode: "manuelle", precautionCibleManuelle: "25 000",
    }, P);
    expect(resume.cible).toBe(25000);
    expect(resume.statut).toBe(CONFORME);
    expect(resume.mobilisable).toBe(105000);
    // La cible automatique reste servie : le conseiller voit ce que l'outil
    // aurait dit.
    expect(resume.cibleAuto).toBe(22500);
  });
});

describe("Non renseignée n'est pas insuffisante", () => {
  it("sans liquidités dites, on ne sait rien", () => {
    expect(synthesePrecaution({ loyerCharges: "24 000" }, P).statut).toBe(NON_RENSEIGNEE);
  });

  it("sans charges, la cible automatique vaudrait zéro et tout serait conforme", () => {
    expect(synthesePrecaution({ liquiditesSupports: [
      { id: "a", type: "livret_a", titulaire: "foyer", solde: "40 000" },
    ] }, P).statut).toBe(NON_RENSEIGNEE);
  });
});

describe("Les fiches d'avant le bloc", () => {
  it("les trois cases se lisent en supports, sans affectation", () => {
    const resume = synthesePrecaution({
      liquidites: "50 000", liquiditesPersonne1: "10 000", loyerCharges: "24 000",
    }, P);
    expect(resume.liquiditesTotales).toBe(60000);
    expect(resume.supports.map((s) => s.titulaire)).toEqual(["foyer", "personne1"]);
    expect(resume.affectee).toBe(0);
    expect(resume.statut).toBe(INSUFFISANTE);
  });

  it("dès qu'un support est saisi, elles ne se projettent plus", () => {
    expect(synthesePrecaution({
      liquidites: "50 000",
      liquiditesSupports: [{ id: "a", type: "livret_a", titulaire: "foyer", solde: "40 000" }],
    }, P).liquiditesTotales).toBe(40000);
  });
});


describe("Les mensualités de crédit entrent dans la cible", () => {
  it("la mensualité CALCULÉE compte, pas seulement celle qui est tapée", () => {
    /** Défaut trouvé en test de bout en bout : un crédit
     *  dont la mensualité se déduit du capital et du taux ne porte aucun
     *  champ `mensualite`, et le lire rendait zéro. Un foyer lourdement
     *  endetté ressortait alors « précaution excédentaire ». */
    const fiche = {
      loyerCharges: "6 000", autresCharges: "12 000",
      credits: [{
        id: "c1", type: "immo_rp", titulaire: "foyer", capital_initial: "200 000",
        taux_nominal_pct: "3", duree_mois: "240", date_deblocage: "2021-01-01",
        periodicite: "mensuelle",
      }],
    };
    // 6 000 + 12 000 de charges courantes, 13 310 de mensualités à part.
    expect(chargesCourantesAnnuelles(fiche)).toBe(18000);
    expect(Math.round(chargeEmpruntAnnuelle(fiche, P))).toBe(13310);
    expect(Math.round(decaissementsAnnuels(fiche, P))).toBe(31310);
  });

  it("la charge d'emprunt n'est jamais comptée deux fois", () => {
    /** Un foyer en cours de reprise porte le champ d'avant ET le bloc neuf. */
    const lesDeux = chargeEmpruntAnnuelle({
      loyerCharges: "6 000", chargesEmprunt: "13 310",
      credits: [{ id: "c1", type: "autre", titulaire: "foyer", mensualite: "1 109,20" }],
    }, P);
    expect(Math.round(lesDeux)).toBe(13310);
    expect(chargeEmpruntAnnuelle({
      loyerCharges: "6 000", chargesEmprunt: "13 310",
    }, P)).toBe(13310);
    // Et dans les deux cas, le loyer reste seul dans les charges courantes.
    expect(chargesCourantesAnnuelles({ loyerCharges: "6 000", chargesEmprunt: "13 310" })).toBe(6000);
  });

  it("des crédits seuls suffisent à renseigner les charges", () => {
    expect(chargesRenseignees({
      credits: [{ id: "c", type: "autre", titulaire: "foyer", mensualite: "800" }],
    }, P)).toBe(true);
    expect(chargesRenseignees({}, P)).toBe(false);
  });
});

describe("Le crédit n'est pas une charge courante", () => {
  it("2 000 de charges et un crédit à 1 500 ne font pas 3 500", () => {
    /** Le critère, mot pour mot : « saisir 2 000 euros de charges
     *  et un crédit à 1 500 euros de mensualité. Vérifier que le total
     *  charges affiché n'est pas 3 500, et que le taux d'endettement
     *  utilise bien la mensualité ». */
    const fiche = {
      autresCharges: "24 000",
      credits: [{ id: "c1", type: "immo_rp", titulaire: "foyer" as const, mensualite: "1 500",
                  periodicite: "mensuelle" }],
    };
    expect(chargesCourantesAnnuelles(fiche) / 12).toBe(2000);
    expect(chargeEmpruntAnnuelle(fiche, P)).toBe(18000);
    expect(decaissementsAnnuels(fiche, P)).toBe(42000);

    const credits = syntheseCredits(fiche.credits, P, { netRecurrent: 60000, netLocatif: 0 });
    expect(credits.mensualitesAvecAssurance).toBe(1500);
    expect(Math.round(credits.tauxEndettementPct ?? 0)).toBe(30);
  });
});

describe("Le loyer de la résidence principale remonte dans les charges", () => {
  it("compte, ramené à l'année, quand la case locataire est cochée", () => {
    const fiche = { residencePrincipaleLocataire: true, loyerRP: "1 200", autresCharges: "6 000" };
    expect(loyerResidencePrincipaleAnnuel(fiche)).toBe(14400);
    expect(chargesCourantesAnnuelles(fiche)).toBe(20400);
    expect(synthesePrecaution(fiche, P).loyerResidencePrincipaleAnnuel).toBe(14400);
    expect(chargesRenseignees({ residencePrincipaleLocataire: true, loyerRP: "1 200" }, P)).toBe(true);
  });

  it("ne compte plus quand la case est décochée", () => {
    const fiche = { residencePrincipaleLocataire: false, loyerRP: "1 200" };
    expect(chargesCourantesAnnuelles(fiche)).toBe(0);
    expect(chargesRenseignees(fiche, P)).toBe(false);
  });
});

describe("La charge d'emprunt est celle du bloc crédits, assurance par mois", () => {
  it("un crédit trimestriel assuré : 12 x la mensualité équivalente, pas 4 x (échéance + prime)", () => {
    /** Échéance 4 500 par trimestre, assurance 50 par MOIS : 18 600, et non
     *  18 200. Le taux d'endettement lisait déjà la mensualité équivalente ;
     *  la charge d'emprunt doit dire le même chiffre. */
    const credits = [{
      id: "c1", type: "professionnel", titulaire: "foyer", mensualite: "4 500",
      periodicite: "trimestrielle", assurance: { prime_mensuelle: "50" },
    }];
    expect(chargeEmpruntAnnuelle({ credits }, P)).toBeCloseTo(18600, 2);
    const resume = syntheseCredits(
      credits as never, P, { netRecurrent: 120000, netLocatif: 0 }, new Date("2026-08-27"),
    );
    expect(resume.mensualitesAvecAssurance * 12).toBeCloseTo(chargeEmpruntAnnuelle({ credits }, P), 2);
  });
});

describe("La précaution saisie aux trois cases", () => {
  it("compte comme affectée, même sans support", () => {
    /** Le tableau des supports a quitté l'écran ; ne lire que
     *  lui affichait « Affectée : 0 » à un foyer qui avait dit 34 000. */
    const resume = synthesePrecaution({
      liquiditesPersonne1: "35 000", liquiditesPersonne2: "8 000",
      epargnePrecautionPersonne1: "22 000", epargnePrecautionPersonne2: "12 000",
      loyerCharges: "24 000",
    }, P);
    expect(resume.affectee).toBe(34000);
    expect(resume.liquiditesTotales).toBe(43000);
    expect(resume.mobilisable).toBe(9000);
  });
});

describe("épargne de précaution proposée", () => {
  it("6 mois de revenus nets par défaut", () => {
    expect(precautionProposee(36000, 6)).toBe(18000);
  });

  it("le nombre de mois est un réglage : 3 mois", () => {
    expect(precautionProposee(36000, 3)).toBe(9000);
  });

  it("sans revenu connu : rien à proposer", () => {
    expect(precautionProposee(0, 6)).toBeNull();
    expect(precautionProposee(-10, 6)).toBeNull();
  });

  it("arrondie à l'euro", () => {
    expect(precautionProposee(20000, 7)).toBe(11667);
  });
});

describe("IFI et CEHR cochées dans les charges annuelles", () => {
  it("comptent cochées, sont ignorées décochées (jumelle du serveur)", () => {
    const base = { impotRevenu: "8 000", ifi: true, ifiMontant: "4 200", cehr: true, cehrMontant: "3 500" };
    expect(chargesCourantesAnnuelles(base)).toBe(15_700);
    expect(chargesCourantesAnnuelles({ ...base, ifi: false, cehr: false })).toBe(8_000);
  });
});
