import { describe, expect, it } from "vitest";
import {
  defaultFiche, defaultPersonne, ficheDepuisDonnees, ficheDistante,
  fusionnerFiche, nomAffiche, rebaserFiche,
} from "@/pages/FicheClient";

const resumeVide = {
  telephone: null, email: null, ville: null, code_postal: null,
  profession: null, notes_objectifs: null, date_naissance: null,
  conseiller_id: null,
};
const personneCrm = { nom: "Fournier", prenom: "Pascal", ...resumeVide };

describe("fusionnerFiche", () => {
  it("bilan vide : part du nom et prénom du CRM", () => {
    const fiche = fusionnerFiche({}, personneCrm);
    expect(fiche.personne1.nom).toBe("Fournier");
    expect(fiche.personne1.prenom).toBe("Pascal");
  });

  it("lead sans prénom en CRM : ne force pas un prénom", () => {
    const fiche = fusionnerFiche({}, { nom: "Fournier", prenom: null, ...resumeVide });
    expect(fiche.personne1.nom).toBe("Fournier");
    expect(fiche.personne1.prenom).toBe("");
  });

  it("nom déjà saisi dans le bilan (nom d'usage) : ne se fait pas écraser par le CRM", () => {
    const fiche = fusionnerFiche(
      { personne1: { ...defaultPersonne, nom: "Mercier-Dupont" } },
      { nom: "Meunier", prenom: "Walter", ...resumeVide },
    );
    expect(fiche.personne1.nom).toBe("Mercier-Dupont");
  });

  it("seul le prénom a été saisi dans le bilan : le nom vient du CRM sans écraser le prénom", () => {
    const fiche = fusionnerFiche(
      { personne1: { ...defaultPersonne, prenom: "Pascal-Junior" } },
      personneCrm,
    );
    expect(fiche.personne1.nom).toBe("Fournier");
    expect(fiche.personne1.prenom).toBe("Pascal-Junior");
  });
});

describe("nomAffiche", () => {
  it("prénom et nom présents", () => {
    const fiche = fusionnerFiche({}, personneCrm);
    expect(nomAffiche(fiche, false)).toBe("Pascal FOURNIER");
  });

  it("nom seul, pas de prénom : affiche le nom, jamais Nouveau prospect", () => {
    const fiche = fusionnerFiche({}, { nom: "Fournier", prenom: null, ...resumeVide });
    expect(nomAffiche(fiche, false)).toBe("FOURNIER");
  });

  it("aucun nom : Nouveau prospect", () => {
    expect(nomAffiche(defaultFiche, false)).toBe("Nouveau prospect");
  });

  it("couple avec les deux prénoms", () => {
    const fiche = fusionnerFiche(
      { personne2: { ...defaultPersonne, nom: "Simon", prenom: "Laurent" } },
      { nom: "Simon", prenom: "Marie", ...resumeVide },
    );
    expect(nomAffiche(fiche, true)).toBe("Marie & Laurent SIMON");
  });

  it("couple mais le conjoint n'a pas de prénom saisi : affiche seulement personne1", () => {
    const fiche = fusionnerFiche({}, { nom: "Simon", prenom: "Marie", ...resumeVide });
    expect(nomAffiche(fiche, true)).toBe("Marie SIMON");
  });

  it("noms de famille DIFFÉRENTS : les deux en entier, jamais un nom collé", () => {
    /** Régression constatée sur une vraie fiche : le
     *  titre collait le prénom du conjoint au nom de famille de la personne
     *  1, ce qui RENOMME quelqu'un dès que les deux noms diffèrent. Pire
     *  qu'un titre long, et le badge de foyer juste en dessous affichait
     *  déjà le bon nom. */
    const fiche = fusionnerFiche(
      { personne2: { ...defaultPersonne, nom: "Weber", prenom: "Pierre" } },
      { nom: "Garnier", prenom: "Bastien", ...resumeVide },
    );
    expect(nomAffiche(fiche, true)).toBe("Bastien GARNIER & Pierre WEBER");
  });

  it("même nom écrit dans une autre casse : forme courte quand même", () => {
    const fiche = fusionnerFiche(
      { personne2: { ...defaultPersonne, nom: "simon", prenom: "Laurent" } },
      { nom: "SIMON", prenom: "Marie", ...resumeVide },
    );
    expect(nomAffiche(fiche, true)).toBe("Marie & Laurent SIMON");
  });

  it("conjoint sans prénom mais d'un autre nom : son nom entre au titre", () => {
    const fiche = fusionnerFiche(
      { personne2: { ...defaultPersonne, nom: "Weber", prenom: "" } },
      { nom: "Garnier", prenom: "Bastien", ...resumeVide },
    );
    expect(nomAffiche(fiche, true)).toBe("Bastien GARNIER & WEBER");
  });

  it("le membre du FOYER fait foi, pas le personne2 saisi à la main", () => {
    /** Le badge de foyer affichait le bon nom pendant que le titre en
     *  affichait un autre : le membre rattaché désigne une personne réelle
     *  du CRM, la saisie libre du bilan peut la contredire. */
    const fiche = fusionnerFiche(
      { personne2: { ...defaultPersonne, nom: "Garnier", prenom: "Charlotte" } },
      { nom: "Garnier", prenom: "Bastien", ...resumeVide },
    );
    expect(nomAffiche(fiche, true, { prenom: "Pierre", nom: "Weber" })).toBe(
      "Bastien GARNIER & Pierre WEBER",
    );
  });
});

describe("fusionnerFiche : pré-remplissage étendu", () => {
  const resumeComplet = {
    nom: "Klein", prenom: "Serge",
    telephone: "06 39 98 12 39", email: "s.klein@exemple.fr",
    ville: "Lyon", code_postal: "69002",
    profession: "Médecin", notes_objectifs: "Préparer la retraite",
    date_naissance: "1986-05-12", entreprise: "Baupost",
  };

  it("bilan vide : coordonnées, ville, profession et objectifs viennent du CRM", () => {
    const fiche = fusionnerFiche({}, resumeComplet);
    expect(fiche.personne1.telephone).toBe("06 39 98 12 39");
    expect(fiche.personne1.email).toBe("s.klein@exemple.fr");
    expect(fiche.personne1.profession).toBe("Médecin");
    // L'entreprise du lead.
    expect(fiche.personne1.employeur).toBe("Baupost");
    expect(fiche.ville).toBe("Lyon");
    expect(fiche.codePostal).toBe("69002");
    expect(fiche.objectifsPrecisions).toBe("Préparer la retraite");
  });

  it("sans profession au CRM, le titre du poste importé la pré-remplit", () => {
    /** L'import range la colonne « Profession » d'un fichier dans le titre
     *  du poste : la fiche montrait « Économiste » au lead et
     *  une profession vide au bilan. */
    const fiche = fusionnerFiche({}, { ...resumeComplet, profession: null, titre_poste: "Économiste" });
    expect(fiche.personne1.profession).toBe("Économiste");
    // La profession du CRM, quand elle existe, passe avant.
    expect(fusionnerFiche({}, { ...resumeComplet, titre_poste: "Économiste" }).personne1.profession)
      .toBe("Médecin");
  });

  it("un champ déjà saisi dans le bilan n'est jamais écrasé", () => {
    const fiche = fusionnerFiche(
      {
        ville: "Paris",
        objectifsPrecisions: "Autre chose",
        personne1: { ...defaultPersonne, telephone: "07 00 00 00 00" },
      },
      resumeComplet,
    );
    expect(fiche.ville).toBe("Paris");
    expect(fiche.objectifsPrecisions).toBe("Autre chose");
    expect(fiche.personne1.telephone).toBe("07 00 00 00 00");
  });

  it("le pré-remplissage FIGE au premier enregistrement : une clé déjà là, même vide, reste vide", () => {
    /** Au premier Enregistrer, le front fige ces valeurs pré-remplies dans
     *  donnees ; un changement ultérieur côté CRM ne se propage plus à un
     *  bilan déjà sauvegardé, seulement aux bilans encore vierges. Le front envoie la forme COMPLÈTE de `FicheData` : un
     *  bilan enregistré porte donc toutes les clés de `personne1`, et un
     *  email laissé vide est un email vide, pas un email à repeupler.
     *
     *  C'est cette question - la clé est-elle là ? - qui distingue le champ
     *  volontairement effacé du champ jamais saisi. La poser sur la VALEUR
     *  faisait diverger le chargement et la relecture, et la relecture
     *  vidait l'écran. */
    const fiche = fusionnerFiche(
      { personne1: { ...defaultPersonne, telephone: "07 00 00 00 00" } },
      resumeComplet,
    );
    expect(fiche.personne1.email).toBe("");
  });

  it("une clé que le bilan ne porte pas se pré-remplit, fiche enregistrée ou non", () => {
    /** Le cas de tous les jours, et celui du défaut corrigé : le bilan a
     *  été écrit par une MACHINE (les objectifs du seed, un dépôt au
     *  portail) et ne porte aucun état
     *  civil. Nom, prénom et coordonnées viennent alors du CRM. */
    const fiche = fusionnerFiche(
      { objectifs: ["Préparer la retraite"] }, resumeComplet,
    );
    expect(fiche.personne1.nom).toBe("Klein");
    expect(fiche.personne1.prenom).toBe("Serge");
    expect(fiche.personne1.telephone).toBe("06 39 98 12 39");
    expect(fiche.personne1.email).toBe("s.klein@exemple.fr");
    expect(fiche.personne1.profession).toBe("Médecin");
  });
});

/* L'autosave plein-document effaçait les écritures serveur (proposition
   adoptée) quand une saisie
   locale sautait la resynchronisation. Le refetch rebase désormais champ à
   champ : base = dernier instantané parti au serveur, locale = l'état
   courant, distante = le GET. */
describe("rebaserFiche", () => {
  const base = ficheDepuisDonnees({});

  it("analyse pendant une frappe : le champ tapé survit, les champs de l'analyse arrivent", () => {
    const locale = { ...base, notes: "Rappeler lundi" };
    const distante = ficheDepuisDonnees({
      impotRevenu: "12000",
      personne1: { ...defaultPersonne, profession: "Architecte" },
    });
    const fiche = rebaserFiche(base, locale, distante);
    expect(fiche.notes).toBe("Rappeler lundi");
    expect(fiche.impotRevenu).toBe("12000");
    expect(fiche.personne1.profession).toBe("Architecte");
  });

  /* Régression de prod : « Ajouter un objectif » posait une
     ligne vide, l'enregistrement automatique la partait au serveur, qui
     l'épure à l'écriture (`epurer_objectifs_vides`), et la réponse la faisait
     disparaître de l'écran : la ligne vide, intacte localement depuis
     l'envoi, prenait la valeur du serveur. */
  it("une ligne d'objectif vide qu'on vient d'ajouter survit à la réponse du serveur qui l'épure", () => {
    const vierge = { id: "o1", libelle: "", horizon: "", montant: "" };
    const envoyee = { ...base, objectifs: [vierge] };
    const distante = ficheDepuisDonnees({});
    const fiche = rebaserFiche(envoyee, envoyee, distante);
    expect(fiche.objectifs).toEqual([vierge]);
  });

  it("l'épuration ne retient pas une ligne REMPLIE ailleurs : le serveur gagne si la liste diffère", () => {
    const vierge = { id: "o1", libelle: "", horizon: "", montant: "" };
    const remplie = { id: "o2", libelle: "Retraite", horizon: "", montant: "" };
    const envoyee = { ...base, objectifs: [vierge] };
    const distante = { ...base, objectifs: [remplie] };
    expect(rebaserFiche(envoyee, envoyee, distante).objectifs).toEqual([remplie]);
  });

  it("personne1 se rebase champ par champ : frappe et écriture serveur coexistent", () => {
    const locale = {
      ...base,
      personne1: { ...base.personne1, telephone: "06 11 22 33 44" },
    };
    const distante = ficheDepuisDonnees({
      personne1: { ...defaultPersonne, profession: "Notaire" },
    });
    const fiche = rebaserFiche(base, locale, distante);
    expect(fiche.personne1.telephone).toBe("06 11 22 33 44");
    expect(fiche.personne1.profession).toBe("Notaire");
  });

  it("adopter une proposition pendant une frappe : la valeur adoptée arrive sans écraser la frappe", () => {
    const locale = { ...base, autresCharges: "300" };
    const distante = ficheDepuisDonnees({ tmi: "30%" });
    const fiche = rebaserFiche(base, locale, distante);
    expect(fiche.tmi).toBe("30%");
    expect(fiche.autresCharges).toBe("300");
  });

  it("listes : non modifiée localement -> la distante ; modifiée -> la locale", () => {
    const locale = {
      ...base,
      enfants: [{ prenom: "Zoé", anneeNaissance: "2019", aCharge: true }],
    };
    const distante = ficheDepuisDonnees({
      enfants: [{ prenom: "Serge", anneeNaissance: "2015", aCharge: true }],
      objectifs: ["Préparer la retraite"],
    });
    const fiche = rebaserFiche(base, locale, distante);
    // Enfants retouchés ici : la saisie locale gagne, elle repartira au PUT.
    expect(fiche.enfants).toEqual([
      { prenom: "Zoé", anneeNaissance: "2019", aCharge: true },
    ]);
    // Objectifs intacts localement : l'écriture serveur passe. Le document
    // servi porte une liste de libellés (ancien format de fiche), il
    // se relit en lignes.
    expect(fiche.objectifs).toEqual([
      { id: "legacy:0", libelle: "Préparer la retraite", horizon: "", montant: "" },
    ]);
  });

  it("aucun changement local : le rebase rend exactement la fiche distante", () => {
    const distante = ficheDepuisDonnees({ ville: "Lyon", impotRevenu: "9000" });
    expect(rebaserFiche(base, base, distante)).toEqual(distante);
  });

  it("deux refetches successifs : la frappe survit aux deux, chaque distant s'applique", () => {
    const locale0 = { ...base, notes: "Rappeler" };
    const distante1 = ficheDepuisDonnees({ impotRevenu: "12000" });
    const rebasee1 = rebaserFiche(base, locale0, distante1);
    // Après un rebase, la base devient la distante (l'effet met à jour
    // derniereEnregistree) : deuxième refetch sur cette nouvelle base.
    const distante2 = ficheDepuisDonnees({ impotRevenu: "12000", tmi: "30%" });
    const rebasee2 = rebaserFiche(distante1, rebasee1, distante2);
    expect(rebasee2.notes).toBe("Rappeler");
    expect(rebasee2.impotRevenu).toBe("12000");
    expect(rebasee2.tmi).toBe("30%");
  });
});

describe("ficheDepuisDonnees : la resync ne re-pré-remplit pas depuis le CRM", () => {
  it("rend les données servies sur les défauts, sans rien tirer du CRM", () => {
    const fiche = ficheDepuisDonnees({ ville: "Lyon" });
    expect(fiche.ville).toBe("Lyon");
    expect(fiche.personne1.nom).toBe("");
    expect(fiche.personne1.telephone).toBe("");
  });
});

describe("fusionnerFiche : date de naissance", () => {
  const resume = {
    nom: "Sauvage", prenom: "Mireille",
    telephone: null, email: null, ville: null, code_postal: null,
    profession: null, notes_objectifs: null, date_naissance: "1986-05-12",
  };

  it("la date du CRM pré-remplit le bilan en JJ/MM/AAAA", () => {
    const fiche = fusionnerFiche({}, resume);
    expect(fiche.personne1.dateNaissance).toBe("12/05/1986");
  });

  it("une date déjà saisie dans le bilan n'est jamais écrasée", () => {
    const fiche = fusionnerFiche(
      { personne1: { ...defaultPersonne, dateNaissance: "01/01/1990" } },
      resume,
    );
    expect(fiche.personne1.dateNaissance).toBe("01/01/1990");
  });

  it("sans date au CRM : champ vide, pas de texte fabriqué", () => {
    const fiche = fusionnerFiche({}, { ...resume, date_naissance: null });
    expect(fiche.personne1.dateNaissance).toBe("");
  });
});

describe("ficheDistante, à la resynchronisation", () => {
  /** Bug constaté : sur un prospect dont la fiche
   *  n'avait jamais été enregistrée, réassigner le conseiller faisait
   *  disparaître son nom du titre. L'invalidation refait le GET, `donnees`
   *  est vide, et le rebase conclut « rien n'a changé localement, je prends
   *  le distant » : le nom pré-rempli depuis le CRM tombait. */
  it("fiche jamais enregistrée : le nom du CRM survit au rechargement", () => {
    const distante = ficheDistante({
      donnees: {},
      personne: personneCrm,
      updated_at: null,
    });
    expect(distante.personne1.nom).toBe("Fournier");
    expect(nomAffiche(distante, false)).toBe("Pascal FOURNIER");
  });

  it("et le rebase ne l'efface donc plus", () => {
    /** Le scénario complet : l'état local porte le nom pré-rempli, rien
     *  n'a été touché, le GET revient vide. */
    const chargee = fusionnerFiche({}, personneCrm);
    const distante = ficheDistante({
      donnees: {},
      personne: personneCrm,
      updated_at: null,
    });
    const rebasee = rebaserFiche(chargee, chargee, distante);
    expect(nomAffiche(rebasee, false)).toBe("Pascal FOURNIER");
    expect(nomAffiche(rebasee, false)).not.toBe("Nouveau prospect");
  });

  it("bilan écrit par une machine : le nom du CRM survit à la relecture", () => {
    /** Défaut corrigé (créer le conjoint depuis la fiche). Le bilan
     *  porte un `updated_at` bien réel mais aucun état civil : c'est une
     *  machine qui l'a écrit (objectifs du seed, dépôt au portail).
     *  La relecture s'arrêtait à « déjà enregistrée » et
     *  rendait un document sans nom ; le rebase le recopiait à l'écran, qui
     *  retombait sur « Nouveau prospect ». */
    const chargee = fusionnerFiche({ objectifs: ["Retraite"] }, personneCrm);
    const distante = ficheDistante({
      donnees: { objectifs: ["Retraite"] },
      personne: personneCrm,
      updated_at: "2026-08-19T09:00:00Z",
    });
    const rebasee = rebaserFiche(chargee, chargee, distante);
    expect(nomAffiche(rebasee, false)).toBe("Pascal FOURNIER");
  });

  it("fiche DÉJÀ enregistrée : un champ volontairement vidé ne revient pas", () => {
    /** L'autre défaut, qu'on ne veut pas réintroduire en corrigeant le
     *  premier : un téléphone effacé par le CGP et enregistré tel quel ne
     *  doit pas être repeuplé depuis le CRM à la resynchronisation. */
    const distante = ficheDistante({
      donnees: { personne1: { ...defaultPersonne, nom: "Fournier", telephone: "" } },
      personne: { ...personneCrm, telephone: "06 11 22 33 44" },
      updated_at: "2026-08-18T10:00:00Z",
    });
    expect(distante.personne1.telephone).toBe("");
  });
});

/**
 * Les quatre questionnaires par client sur la fiche.
 *
 * Deux risques, tous deux silencieux :
 *
 * - une clé absente des DÉFAUTS : les cartes font `Object.keys(reponses)`,
 *   un `undefined` les fait tomber, et seulement sur les fiches d'avant
 *   les questionnaires (celles qui portent le vrai travail du cabinet) ;
 * - le rebase : le CLIENT peut répondre depuis son lien
 *   pendant que le conseiller a la fiche ouverte. Ses réponses doivent
 *   arriver si le conseiller n'a pas touché au questionnaire, et céder s'il
 *   y a touché.
 */
describe("questionnaires par client", () => {
  const CLES = [
    "questionnaireConnaissance1", "questionnaireConnaissance2",
    "questionnaireEsg1", "questionnaireEsg2",
  ] as const;

  it("les quatre clés ont un défaut : une vieille fiche ne fait pas tomber l'écran", () => {
    for (const cle of CLES) {
      expect(defaultFiche[cle]).toEqual({});
    }
    // Le vrai cas : un bilan enregistré avant les questionnaires n'a aucune de
    // ces clés, et l'assemblage doit les poser.
    const ancienne = ficheDepuisDonnees({ liquidites: "50000" });
    for (const cle of CLES) {
      expect(ancienne[cle]).toEqual({});
    }
  });

  it("le client répond depuis son lien pendant que le conseiller regarde ailleurs", () => {
    /** Le conseiller n'a pas touché au questionnaire, les
     *  réponses du client arrivent au refetch. */
    const base = ficheDepuisDonnees({});
    const locale = { ...base, notes: "Rappeler lundi" };
    const distante = ficheDepuisDonnees({
      questionnaireConnaissance1: { niveau_global: "expert" },
      questionnaireEsg1: { souhaite_durabilite: "non" },
    });
    const fiche = rebaserFiche(base, locale, distante);
    expect(fiche.questionnaireConnaissance1).toEqual({ niveau_global: "expert" });
    expect(fiche.questionnaireEsg1).toEqual({ souhaite_durabilite: "non" });
    expect(fiche.notes).toBe("Rappeler lundi");
  });

  it("le conseiller a répondu en rendez-vous : sa saisie gagne", () => {
    /** Fenêtre assumée, dans l'autre sens : celui qui a la
     *  fiche ouverte est en rendez-vous AVEC le client. */
    const base = ficheDepuisDonnees({});
    const locale = {
      ...base,
      questionnaireConnaissance1: { niveau_global: "debutant" },
    };
    const distante = ficheDepuisDonnees({
      questionnaireConnaissance1: { niveau_global: "expert" },
    });
    const fiche = rebaserFiche(base, locale, distante);
    expect(fiche.questionnaireConnaissance1).toEqual({ niveau_global: "debutant" });
  });

  it("le recueil MBK reste dans le type : ses réponses ne s'effacent pas", () => {
    /** Le PUT remplace le document ENTIER : retirer la clé du type
     *  effacerait les réponses des fiches déjà remplies. */
    const ancienne = ficheDepuisDonnees({
      questionnaireRisque1: { q8_placement: "C" },
    });
    expect(ancienne.questionnaireRisque1).toEqual({ q8_placement: "C" });
  });
});
