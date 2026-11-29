/**
 * LES FICHES D'AVANT, DANS LA FORME D'AUJOURD'HUI (une donnée se saisit une
 * seule fois). Des saisies ont changé de place : les charges d'emprunt dans
 * le bloc crédits, les contrats d'assurance dans les actifs ; la taxe foncière au
 * foyer, sur une ligne « Taxes foncières », un bien ne portant plus qu'un montant
 * de charges déductibles, au réel. Une fiche d'avant, ou une fiche écrite par un
 * import ou un dépôt, porte encore l'ancienne saisie : elle est rangée ici à
 * l'ouverture, et réécrite à la première sauvegarde.
 *
 * Règles : on ne devine jamais, on ne compte jamais deux fois (déjà saisi à la nouvelle
 * place : rien ne bouge), on ne perd jamais rien (le texte libre passe au
 * commentaire). Pure, idempotente, sans mutation de la fiche reçue.
 */
import { repriseChargesDeductibles } from "@/lib/bilan-patrimoine";
import { montantEnNombre } from "@/lib/formats";

type Ligne = Record<string, unknown>;
export type FicheAModerniser = Record<string, unknown>;

/* Un nombre JSON (import, script) se lit aussi, comme
   au serveur (`depuis_saisie`) : une taxe foncière à 2976 se reprend au foyer,
   une précaution à 46519 n'est plus vue vide. La valeur stockée ne change pas. */
const texte = (valeur: unknown) => (
  typeof valeur === "string" ? valeur
    : typeof valeur === "number" && Number.isFinite(valeur) ? String(valeur) : "");
const renseigne = (valeur: unknown) => texte(valeur).trim() !== "";

/** Les trois cases d'un montant : personne 1, personne 2, commun. */
const cases = (champ: string) => [`${champ}Personne1`, `${champ}Personne2`, champ] as const;
const ATTRIBUTION_DES_CASES = ["personne1", "personne2", "Commun"] as const;

function identifiantDEnfant(prenom: unknown, rang: number): string {
  const lisible = texte(prenom).normalize("NFD").replace(/[̀-ͯ]/g, "")
    .toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return lisible ? `enfant-${rang}-${lisible}` : `enfant-${rang}`;
}

export function moderniserFiche<F extends FicheAModerniser>(fiche: F): F {
  const sortie: FicheAModerniser = { ...fiche };

  /* Les enfants : un identifiant stable, pour que les donations s'y rattachent
     sans dépendre du prénom ni du rang. Posé UNE fois, il ne change plus. */
  if (Array.isArray(sortie.enfants)) {
    sortie.enfants = (sortie.enfants as Ligne[]).map((enfant, rang) => (
      /* Un identifiant en nombre (import) se garde, en texte : `enfant:3` le
         désigne à l'écran (`detenteur`) comme au serveur (`str(id)`). */
      typeof enfant.id === "string" && renseigne(enfant.id) ? enfant
        : renseigne(enfant.id) ? { ...enfant, id: texte(enfant.id) }
          : { ...enfant, id: identifiantDEnfant(enfant.prenom, rang) }
    ));
  }

  /* La ligne « Taxes foncières » du foyer, vide dans ses trois cases,
     reçoit la somme des taxes saisies sur les biens. Dès
     qu'une case du foyer est saisie, elle fait foi : les biens ne s'y ajoutent
     pas (jamais deux fois). Les taxes des biens restent stockées, non lues ;
     jumelle de `bilan_precaution.taxes_foncieres_annuelles`. */
  const biens = Array.isArray(sortie.biensImmobiliers) ? (sortie.biensImmobiliers as Ligne[]) : [];
  if (!cases("taxeFonciere").some((cle) => renseigne(sortie[cle]))) {
    const taxe = biens.reduce((total, bien) => total + montantEnNombre(texte(bien?.taxeFonciere)), 0);
    if (taxe > 0) sortie.taxeFonciere = String(Math.round(taxe * 100) / 100);
  }

  /* Des charges déductibles vides reçoivent le détail d'avant
     (copropriété, gestion, assurance et autres), hors taxe foncière, partie au
     foyer juste au-dessus. Jamais sur la résidence principale (aucune charge de
     bien). Écrites quel que soit le régime : déduites au réel seulement,
     elles servent aussi à la rentabilité nette au micro. Jumelle de
     `bilan_revenus.charges_deductibles_du_bien`. */
  const reprise = (bien: Ligne) => (renseigne(bien?.chargesDeductibles) || bien?.type === "Résidence principale" ? 0 : repriseChargesDeductibles({
    chargesCopropriete: texte(bien?.chargesCopropriete), fraisGestion: texte(bien?.fraisGestion),
    autresChargesBien: texte(bien?.autresChargesBien),
  }, montantEnNombre));
  if (biens.some((bien) => reprise(bien) > 0)) {
    sortie.biensImmobiliers = biens.map((bien) => (
      reprise(bien) > 0 ? { ...bien, chargesDeductibles: String(Math.round(reprise(bien) * 100) / 100) } : bien
    ));
  }

  /* Les charges d'emprunt saisies à part deviennent un crédit à compléter, au
     mois, chez qui les portait. Seulement si aucun crédit ne dit déjà la
     charge : bloc crédits ou crédits d'avant, jamais des deux. */
  const creditsDAvant = Array.isArray(sortie.creditsEnCours) ? (sortie.creditsEnCours as Ligne[]) : [];
  const creditsDuBloc = Array.isArray(sortie.credits) ? sortie.credits : [];
  const dejaDit = creditsDuBloc.length > 0
    || creditsDAvant.some((c) => renseigne(c.capitalRestant) || renseigne(c.mensualite));
  if (!dejaDit) {
    const converties: Ligne[] = [];
    cases("chargesEmprunt").forEach((cle, rang) => {
      const annuel = montantEnNombre(texte(sortie[cle]));
      if (annuel <= 0) return;
      converties.push({
        type: "Charges d'emprunt (ancienne saisie)", capitalRestant: "",
        mensualite: String(Math.round((annuel / 12) * 100) / 100), echeanceFin: "",
        attribution: ATTRIBUTION_DES_CASES[rang],
      });
    });
    if (converties.length > 0) {
      sortie.creditsEnCours = [...creditsDAvant, ...converties];
      for (const cle of cases("chargesEmprunt")) sortie[cle] = "";
    }
  }

  /* La cible de précaution « manuelle » d'avant
     (`precautionCibleMode`, `precautionCibleManuelle`, retirés de l'écran)
     devient l'épargne de précaution souhaitée, si rien n'y est saisi. Le bilan
     imprimé la lit (`bilan_precaution.synthese`) : sans reprise, l'écran et
     l'imprimé diraient deux montants différents. Le mode se vide à
     la reprise : vidée ensuite par le CGP, la précaution ne revient pas (ni ici
     ni au serveur, qui ne lit la cible d'avant qu'en mode « manuelle »). */
  const cibleDAvant = String(sortie.precautionCibleManuelle ?? "").trim();
  if (sortie.precautionCibleMode === "manuelle" && cibleDAvant !== "") {
    if (!cases("epargnePrecaution").some((cle) => renseigne(sortie[cle]))) sortie.epargnePrecaution = cibleDAvant;
    sortie.precautionCibleMode = "";
  }

  /* Les contrats d'assurance détenus ne se saisissent plus à l'état civil : le
     texte passe au commentaire du patrimoine, où la note les range. */
  const reprises: string[] = [];
  for (const cle of ["personne1", "personne2"] as const) {
    const personne = sortie[cle] as Ligne | undefined;
    if (!personne || !renseigne(personne.assurancesDetenues)) continue;
    const prenom = texte(personne.prenom).trim();
    reprises.push(`Contrats d'assurance détenus${prenom ? ` (${prenom})` : ""} : ${texte(personne.assurancesDetenues).trim()}`);
    sortie[cle] = { ...personne, assurancesDetenues: "" };
  }
  if (reprises.length > 0) {
    const commentaire = texte(sortie.commentairePatrimoine).trim();
    sortie.commentairePatrimoine = [commentaire, ...reprises].filter(Boolean).join("\n");
  }

  return sortie as F;
}
