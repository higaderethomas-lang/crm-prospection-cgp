/**
 * La fiche réglementaire du cabinet, lue.
 *
 * Une seule liste de lignes, par section, servie à « Mon cabinet » et à la
 * fiche admin : les deux écrans lisent les mêmes champs, le formulaire
 * (`ModalInfosCabinet`) les écrit. Un champ exigé par le document d'entrée
 * en relation et vide se lit « À compléter » ; un champ facultatif vide se
 * lit « - » (le nom commercial en est le premier cas).
 */
import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

import type {
  CabinetDetail, CategorieCourtier, ModeRemuneration, NiveauConseil,
} from "@/lib/api-administration";
import { dateCourte, eurosAvecCentimes, orias, siren } from "@/lib/formats";

const A_COMPLETER = "À compléter";
const FACULTATIF = "-";

export const LIBELLES_CATEGORIE: Record<CategorieCourtier, string> = {
  a: "a : exclusivité avec un ou plusieurs assureurs",
  b: "b : sans exclusivité, sans analyse impartiale",
  c: "c : analyse impartiale du marché",
};

export const LIBELLES_NIVEAU: Record<NiveauConseil, string> = {
  1: "1 : conseil de base",
  2: "2 : recommandation personnalisée",
  3: "3 : conseil impartial",
};

export const LIBELLES_MODE_REMUNERATION: Record<ModeRemuneration, string> = {
  honoraires: "Honoraires",
  commission: "Commission",
  autre: "Autre",
};

/** Les modes retenus, en une phrase : « Honoraires, commission et autre »
 *  (et non « Honoraires et Commission et Autre » pour trois coches).
 *  Majuscule au premier seulement, virgules, « et »
 *  avant le dernier. Toujours au moins un. */
export function libelleModesRemuneration(modes: ModeRemuneration[]): string {
  const mots = modes.map((mode, i) =>
    i === 0 ? LIBELLES_MODE_REMUNERATION[mode] : LIBELLES_MODE_REMUNERATION[mode].toLowerCase(),
  );
  return mots.length > 1 ? `${mots.slice(0, -1).join(", ")} et ${mots.at(-1)}` : mots.join("");
}

// Règle de rendu des différés : un null ne se formate jamais.
function dateOuACompleter(valeur: string | null): string {
  return valeur ? dateCourte(valeur) : A_COMPLETER;
}

const texte = (valeur: string | null, exige = true) =>
  valeur ?? (exige ? A_COMPLETER : FACULTATIF);

/** `contenu` remplace le texte quand la valeur n'est pas du texte (le lien
 *  de l'attestation) ; `value` reste le repli et donne le ton du manque. */
type Ligne = { label: string; value: string; contenu?: ReactNode };
type Section = { titre: string; lignes: Ligne[] };

/** Les sections de la fiche, dans l'ordre du DER. */
export function sectionsFiche(cabinet: CabinetDetail): Section[] {
  return [
    {
      titre: "Identité",
      lignes: [
        { label: "Raison sociale", value: cabinet.nom },
        { label: "Nom commercial", value: texte(cabinet.nom_commercial, false) },
        { label: "Forme juridique", value: texte(cabinet.forme_juridique) },
        {
          label: "Capital social",
          value: cabinet.capital_social === null ? A_COMPLETER : eurosAvecCentimes(cabinet.capital_social),
        },
        { label: "SIREN", value: texte(cabinet.siren && siren(cabinet.siren)) },
        { label: "Ville du RCS", value: texte(cabinet.rcs) },
        { label: "Code NAF", value: texte(cabinet.code_naf) },
        { label: "Adresse du siège", value: texte(cabinet.adresse) },
        { label: "Téléphone", value: texte(cabinet.telephone) },
        { label: "Email", value: texte(cabinet.email) },
        { label: "Site internet", value: texte(cabinet.site_internet, false) },
      ],
    },
    {
      titre: "Immatriculations et conseil",
      lignes: [
        { label: "Code ORIAS", value: texte(cabinet.code_orias && orias(cabinet.code_orias)) },
        { label: "N° CNCEF", value: texte(cabinet.numero_cncef, false) },
        { label: "Date d'adhésion", value: cabinet.date_adhesion ? dateOuACompleter(cabinet.date_adhesion) : FACULTATIF },
        {
          label: "Catégorie de courtier",
          value: cabinet.categorie_courtier ? LIBELLES_CATEGORIE[cabinet.categorie_courtier] : A_COMPLETER,
        },
        {
          label: "Niveau de conseil",
          value: cabinet.niveau_conseil ? LIBELLES_NIVEAU[cabinet.niveau_conseil] : A_COMPLETER,
        },
      ],
    },
    {
      titre: "Assurance et garantie",
      lignes: [
        { label: "Assureur RCP", value: texte(cabinet.rcp_assureur) },
        { label: "N° police RCP", value: texte(cabinet.rcp_numero_police) },
        { label: "Expiration RCP", value: cabinet.rcp_date_expiration ? dateOuACompleter(cabinet.rcp_date_expiration) : FACULTATIF },
        /* La RC pro en tableau sur le DER : sans ces trois
           valeurs le document imprime la ligne d'avant, rien ne bloque. */
        { label: "Début de garantie RCP", value: cabinet.rcp_date_debut ? dateOuACompleter(cabinet.rcp_date_debut) : FACULTATIF },
        { label: "Plafond RCP par sinistre", value: cabinet.rcp_montant_sinistre !== null ? eurosAvecCentimes(cabinet.rcp_montant_sinistre) : FACULTATIF },
        { label: "Plafond RCP par année", value: cabinet.rcp_montant_annee !== null ? eurosAvecCentimes(cabinet.rcp_montant_annee) : FACULTATIF },
        { label: "Encaissement de fonds", value: cabinet.encaisse_des_fonds ? "Oui" : "Non" },
        ...(cabinet.encaisse_des_fonds
          ? [
            { label: "Assureur de la garantie financière", value: texte(cabinet.garantie_financiere_assureur) },
            { label: "N° de la garantie financière", value: texte(cabinet.garantie_financiere_numero) },
          ]
          : []),
      ],
    },
    {
      titre: "Rémunération et liens",
      lignes: [
        {
          label: "Modes de rémunération",
          value: libelleModesRemuneration(cabinet.modes_remuneration),
        },
        {
          label: "Précision sur la rémunération",
          value: texte(
            cabinet.remuneration_precision,
            // Exigée dès qu'un autre mode que la seule commission est retenu
            // (`services/fiche_cabinet`).
            !(cabinet.modes_remuneration.length === 1
              && cabinet.modes_remuneration[0] === "commission"),
          ),
        },
        {
          label: "Perception de surcommissions",
          value: cabinet.percoit_sur_commissions ? "Oui" : "Non",
        },
        // La mention ne se lit ici que si elle s'imprime : le DER la porte
        // quand la case est cochée, et le texte a un défaut.
        ...(cabinet.percoit_sur_commissions
          ? [{ label: "Mention imprimée sur le DER", value: cabinet.mention_sur_commissions }]
          : []),
        { label: "Liens financiers avec un assureur", value: cabinet.liens_financiers ?? "Aucun" },
      ],
    },
    {
      titre: "Réclamations et médiation",
      lignes: [
        { label: "Adresse du service réclamation", value: texte(cabinet.reclamation_adresse) },
        { label: "Email du service réclamation", value: texte(cabinet.reclamation_email) },
        { label: "Responsable des réclamations", value: texte(cabinet.reclamation_responsable) },
        { label: "Procédure de réclamation (URL)", value: texte(cabinet.reclamation_procedure_url, false) },
        { label: "Médiateur", value: texte(cabinet.mediateur_nom) },
        { label: "Adresse du médiateur", value: texte(cabinet.mediateur_adresse) },
        { label: "Email du médiateur", value: texte(cabinet.mediateur_email) },
        { label: "Site du médiateur", value: texte(cabinet.mediateur_site, false) },
      ],
    },
    {
      titre: "Données personnelles",
      lignes: [
        { label: "Responsable du traitement", value: texte(cabinet.rgpd_responsable) },
        { label: "Délégué à la protection des données", value: texte(cabinet.rgpd_dpo, false) },
      ],
    },
  ];
}

/** Les lignes de la fiche, par section. `tonManque` : la couleur du
 *  « À compléter » (rouge chez le titulaire, qui doit agir ; gris chez
 *  l'admin, qui constate). */
/** Le champ du formulaire de chaque ligne que le DER exige : un « À compléter »
 *  y mène (même nom que `EXIGES` côté serveur). */
const CHAMP_PAR_LIBELLE: Record<string, string> = {
  "Forme juridique": "forme_juridique", "Capital social": "capital_social", "SIREN": "siren",
  "Ville du RCS": "rcs", "Code NAF": "code_naf", "Adresse du siège": "adresse",
  "Téléphone": "telephone", "Email": "email", "Code ORIAS": "code_orias",
  "Catégorie de courtier": "categorie_courtier", "Niveau de conseil": "niveau_conseil",
  "Assureur RCP": "rcp_assureur", "N° police RCP": "rcp_numero_police",
  "Assureur de la garantie financière": "garantie_financiere_assureur",
  "N° de la garantie financière": "garantie_financiere_numero",
  "Précision sur la rémunération": "remuneration_precision",
  "Adresse du service réclamation": "reclamation_adresse",
  "Email du service réclamation": "reclamation_email",
  "Responsable des réclamations": "reclamation_responsable",
  "Médiateur": "mediateur_nom", "Adresse du médiateur": "mediateur_adresse",
  "Email du médiateur": "mediateur_email", "Responsable du traitement": "rgpd_responsable",
};

export function LignesFicheCabinet({ cabinet, tonManque = "text-destructive", enPlus = [], onCorriger }: {
  cabinet: CabinetDetail;
  tonManque?: string;
  /** Lignes ajoutées en fin de fiche (réseau, responsable côté admin). */
  enPlus?: Ligne[];
  /** Clic sur un « À compléter » : mène au champ (absent : texte inerte). */
  onCorriger?: (champ: string) => void;
}) {
  const sections = sectionsFiche(cabinet);
  if (enPlus.length > 0) sections.push({ titre: "Rattachement", lignes: enPlus });
  return (
    <div className="space-y-6">
      {sections.map((section) => (
        <section key={section.titre} aria-label={section.titre}>
          {/* `typo-section-title` et non sa recopie : une recopie dérive (en
              `font-bold text-accent`, soit du doré rgb(210, 171, 116) sur
              blanc à 2,12:1 quand AA en demande 4,5). Le
              filet doré reste, c'est lui qui portait l'intention.
              `text-foreground` par-dessus, et seulement ici : les libellés de
              champ juste en dessous sont écrits dans la MÊME forme (12 px,
              capitales espacées, `text-muted-foreground`). Le titre repris tel
              quel ne se distinguerait plus de ce qu'il titre. */}
          <h3 className="typo-section-title text-foreground mb-3 border-b border-border/60 pb-1">
            {section.titre}
          </h3>
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
            {section.lignes.map((ligne) => (
              <div key={ligne.label}>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{ligne.label}</p>
                {/* UN `div` DES QUE LA VALEUR N'EST PAS DU TEXTE.
                    `contenu` porte un composant, et comme le lien
                    d'attestation écrit son refus sous lui, ce composant rend un
                    `p` : un `p` dans un `p` est invalide, React le signale en
                    console (`validateDOMNesting`) et le navigateur referme le
                    premier tout seul. Le texte simple, lui, garde son `p`. */}
                {ligne.contenu ? (
                  <div className="mt-1 text-sm font-medium text-foreground">{ligne.contenu}</div>
                ) : (
                  <p className={`mt-1 text-sm font-medium ${ligne.value === A_COMPLETER ? tonManque : "text-foreground"}`}>
                    {ligne.value === A_COMPLETER && onCorriger && CHAMP_PAR_LIBELLE[ligne.label] ? (
                      <button
                        type="button"
                        className="underline decoration-dotted underline-offset-2"
                        onClick={() => onCorriger(CHAMP_PAR_LIBELLE[ligne.label])}
                      >
                        {ligne.value}
                      </button>
                    ) : ligne.value}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

/** Ce que le document d'entrée en relation attend encore : la liste des
 *  manques sous la fiche, ou rien quand elle est complète. */
export function ManquesFicheDer({ cabinet, onCorriger }: {
  cabinet: CabinetDetail;
  /** Clic sur un manque : mène au champ à compléter (absent : liste en lecture seule). */
  onCorriger?: (champ: string) => void;
}) {
  const { complete, manquants } = cabinet.fiche_der;
  if (complete) return null;
  return (
    <div
      className="mb-5 flex gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-3"
      role="status"
      aria-label="Ce qui manque au document d'entrée en relation"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />
      <div className="text-sm">
        <p className="font-medium">
          Document d'entrée en relation bloqué : {manquants.length} information{manquants.length > 1 ? "s manquent" : " manque"}.
        </p>
        <ul className="mt-1 list-none space-y-0.5 text-muted-foreground">
          {manquants.map((m) => (
            <li key={`${m.champ}-${m.libelle}`}>
              {onCorriger ? (
                <button
                  type="button"
                  className="text-left underline decoration-dotted underline-offset-2 hover:text-foreground"
                  onClick={() => onCorriger(m.champ)}
                >
                  {m.libelle}
                </button>
              ) : m.libelle}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** La tuile d'en-tête : complète, ou combien il manque. */
export function TuileFicheDer({ cabinet }: { cabinet: CabinetDetail }) {
  const { complete, manquants } = cabinet.fiche_der;
  return (
    <>
      <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        Document d'entrée en relation
      </p>
      <p className={`mt-1 flex items-center gap-1.5 text-sm font-bold ${complete ? "text-foreground" : "text-destructive"}`}>
        {complete
          ? <><CheckCircle2 className="h-4 w-4 text-primary" aria-hidden="true" /> Fiche complète</>
          : <><AlertTriangle className="h-4 w-4" aria-hidden="true" /> {manquants.length} information{manquants.length > 1 ? "s manquent" : " manque"}</>}
      </p>
    </>
  );
}
