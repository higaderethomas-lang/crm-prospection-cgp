/**
 * Les champs de relecture des pièces du cabinet, par code de pièce, et le
 * passage saisie <-> corps de validation. Partagés par le dialogue de dépôt
 * et le dépôt groupé (« Tout ranger » valide les valeurs lues telles quelles).
 * Les clés miroitent les schémas de `services/conformite_cabinet/lecture.py`.
 */
import type { CorpsValidation } from "@/lib/api-conformite-cabinet";

export type Genre = "texte" | "nombre" | "date" | "liste" | "bool" | "statuts";
export interface Champ { cle: string; libelle: string; genre: Genre }

/* Ni CIF ni IOBSP dans ce périmètre : COA et carte T seulement. */
export const STATUTS: Array<[string, string]> = [["coa", "COA"], ["carte_t", "Carte T"]];

const DATE_FIN: Champ = { cle: "date_fin", libelle: "Date d'expiration", genre: "date" };

/** Les champs de relecture par pièce (clés = schémas de lecture.py). Kbis et
 *  casier n'ont pas de date d'expiration : le serveur la pose à la date du
 *  document + 3 mois, elle n'est donc jamais exigée ici. */
const CHAMPS: Record<string, Champ[]> = {
  rc_pro: [
    { cle: "assureur", libelle: "Assureur", genre: "texte" },
    { cle: "numero_police", libelle: "Numéro de police", genre: "texte" },
    { cle: "montant_sinistre", libelle: "Plafond par sinistre (€)", genre: "nombre" },
    { cle: "montant_annee", libelle: "Plafond par an (€)", genre: "nombre" },
    { cle: "date_debut", libelle: "Date de début", genre: "date" },
    DATE_FIN,
  ],
  attestation_orias: [
    { cle: "numero_orias", libelle: "Numéro ORIAS", genre: "texte" },
    { cle: "categories", libelle: "Catégories (séparées par des virgules)", genre: "liste" },
    DATE_FIN,
  ],
  formation: [
    { cle: "nom_personne", libelle: "Nom de la personne", genre: "texte" },
    { cle: "heures", libelle: "Heures de formation", genre: "nombre" },
    { cle: "date_formation", libelle: "Date de la formation", genre: "date" },
    { cle: "organisme", libelle: "Organisme", genre: "texte" },
    { cle: "intitule", libelle: "Intitulé", genre: "texte" },
    { cle: "statuts_couverts", libelle: "Statuts couverts", genre: "statuts" },
  ],
  adhesion_association: [
    { cle: "association", libelle: "Association", genre: "texte" },
    { cle: "numero_adherent", libelle: "Numéro d'adhérent", genre: "texte" },
    DATE_FIN,
  ],
  // Carte T : l'attestation d'habilitation délivrée par le titulaire de la carte.
  attestation_habilitation: [
    { cle: "nom_personne", libelle: "Nom de la personne", genre: "texte" },
    { cle: "numero_carte", libelle: "Numéro de carte", genre: "texte" },
    DATE_FIN,
  ],
  garantie_financiere: [
    { cle: "garant", libelle: "Garant", genre: "texte" },
    { cle: "montant", libelle: "Montant garanti (€)", genre: "nombre" },
    DATE_FIN,
    { cle: "non_maniement", libelle: "Attestation de non-maniement de fonds", genre: "bool" },
  ],
  kbis: [
    { cle: "denomination", libelle: "Dénomination", genre: "texte" },
    { cle: "siren", libelle: "SIREN", genre: "texte" },
    { cle: "date_document", libelle: "Date du document", genre: "date" },
  ],
  casier_judiciaire: [
    { cle: "intitule", libelle: "Intitulé", genre: "texte" },
    { cle: "date_document", libelle: "Date du document", genre: "date" },
  ],
};
const CHAMPS_DOCUMENT: Champ[] = [
  { cle: "intitule", libelle: "Intitulé", genre: "texte" },
  { cle: "date_document", libelle: "Date du document", genre: "date" },
  DATE_FIN,
];
export const champsDe = (code: string): Champ[] => CHAMPS[code] ?? CHAMPS_DOCUMENT;

export type Saisie = Record<string, string | boolean | string[]>;

export function saisieInitiale(champs: Champ[], lues: Record<string, unknown>): Saisie {
  const saisie: Saisie = {};
  for (const c of champs) {
    const v = lues[c.cle];
    if (c.genre === "bool") saisie[c.cle] = v === true;
    else if (c.genre === "statuts") saisie[c.cle] = Array.isArray(v) ? v.map(String) : [];
    else if (c.genre === "liste") saisie[c.cle] = Array.isArray(v) ? v.join(", ") : "";
    else if (v === null || v === undefined) saisie[c.cle] = "";
    else saisie[c.cle] = c.genre === "date" ? String(v).slice(0, 10) : String(v);
  }
  return saisie;
}

const texteOuNul = (v: unknown): string | null => {
  const t = typeof v === "string" ? v.trim() : "";
  return t === "" ? null : t;
};

/** Le corps de validation : les montants partent tels que saisis (le serveur
 *  accepte « 1 500 000 » et refuse le reste en 422, affiché sous le champ). */
export function corpsDe(champs: Champ[], saisie: Saisie): CorpsValidation {
  const valeurs: Record<string, unknown> = {};
  for (const c of champs) {
    const v = saisie[c.cle];
    if (c.genre === "bool") valeurs[c.cle] = v === true;
    else if (c.genre === "statuts") valeurs[c.cle] = (v as string[]).length ? v : null;
    else if (c.genre === "liste") {
      const items = String(v).split(",").map((s) => s.trim()).filter(Boolean);
      valeurs[c.cle] = items.length ? items : null;
    } else valeurs[c.cle] = texteOuNul(v);
  }
  const heuresBrutes = texteOuNul(saisie.heures);
  const heures = heuresBrutes !== null && Number.isFinite(Number(heuresBrutes.replace(",", ".")))
    ? Number(heuresBrutes.replace(",", ".")) : null;
  const statuts = Array.isArray(saisie.statuts_couverts) && saisie.statuts_couverts.length
    ? saisie.statuts_couverts : null;
  return {
    valeurs,
    date_document: texteOuNul(saisie.date_document) ?? texteOuNul(saisie.date_formation),
    date_expiration: texteOuNul(saisie.date_fin),
    heures,
    statuts_couverts: statuts,
  };
}

/** Le corps de validation tel que le dialogue l'enverrait sans retouche :
 *  le dépôt groupé (« Tout ranger ») valide ainsi les valeurs lues. */
export function corpsDepuisLues(code: string, lues: Record<string, unknown>): CorpsValidation {
  const champs = champsDe(code);
  return corpsDe(champs, saisieInitiale(champs, lues));
}

/** Détail d'un 422 -> champ de l'écran (`valeurs.x` -> x ; `date_expiration`
 *  -> date_fin ; `date_document` -> la date de la formation si c'est elle). */
export function cleChamp(champs: Champ[], cle: string): string | null {
  const brute = cle.replace(/^(body\.|valeurs\.)/, "");
  const alias = brute === "date_expiration" ? "date_fin" : brute;
  if (champs.some((c) => c.cle === alias)) return alias;
  if (alias === "date_document" && champs.some((c) => c.cle === "date_formation")) return "date_formation";
  return null;
}
