/**
 * Les sections de la fiche prospect SOCIÉTÉ, et la résolution de son
 * ancre d'URL.
 *
 * La fiche entreprise est une vraie fiche prospect, construite comme une
 * fiche personne physique, et non un formulaire à remplir.
 *
 * MIROIR EXPURGÉ de `sidebarSections` (fiche client) : ni état civil, ni
 * foyer, ni questionnaire investisseur de particulier. Une morale n'en a pas,
 * et les afficher montrerait à un dirigeant le régime matrimonial de sa
 * holding.
 *
 * Dans un fichier à part et non dans l'écran : la résolution d'ancre se teste
 * sans monter React, et c'est elle qui reçoit les liens venus d'ailleurs.
 */
import {
  BarChart3, Building2, CalendarCheck, FileCheck, FolderOpen,
  History, Landmark, Link2, Scale, Target, Users,
} from "lucide-react";

import type { EntreeMenu } from "@/components/crm/MenuFiche";

export type SectionSociete =
  | "rendez-vous"
  | "journal"
  | "societe-identite"
  | "societe-bilan"
  /** Les blocs 04 et 05 du bilan entreprise, en onglets à eux : les actifs
   *  d'un côté, les passifs de l'autre. */
  | "societe-actifs"
  | "societe-passifs"
  | "societe-objectifs"
  | "societe-beneficiaires"
  | "conformite-client"
  /** L'atelier du DER : atteint depuis Conformité client,
   *  jamais un onglet du menu - même statut que `der-document` sur la fiche
   *  personne physique. */
  | "der-document"
  | "lien-depot"
  | "drive";

/* L'ordre du tableau fait l'ordre du menu, même règle que la fiche client :
   Activité en tête, la vie de la relation avant les formulaires. */
export const sectionsSociete: EntreeMenu<SectionSociete>[] = [
  { id: "rendez-vous", label: "Rendez-vous", icon: CalendarCheck, group: "Activité" },
  { id: "journal", label: "Journal", icon: History, group: "Activité" },
  { id: "societe-identite", label: "Identité & fiscalité", icon: Building2, group: "Société" },
  { id: "societe-bilan", label: "Bilan entreprise", icon: BarChart3, group: "Société" },
  /* ACTIFS ET PASSIFS : le bilan société reprend la situation financière,
     les actifs et les passifs. La trésorerie est l'actif, les dettes le
     passif. */
  { id: "societe-actifs", label: "Actifs", icon: Landmark, group: "Société" },
  { id: "societe-passifs", label: "Passifs", icon: Scale, group: "Société" },
  { id: "societe-objectifs", label: "Objectifs de l'opération", icon: Target, group: "Société" },
  /* LES BÉNÉFICIAIRES EFFECTIFS ONT LEUR ONGLET, en dessous d'objectifs
     de l'opération, plutôt qu'en tête hors du bloc à onglets.
     « PARTIES PRENANTES » : le dirigeant et les bénéficiaires effectifs, au
     même endroit. L'identifiant ne change pas, les liens et propositions qui
     y mènent restent valables. */
  { id: "societe-beneficiaires", label: "Parties prenantes", icon: Users, group: "Société" },
  /* PAS D'ONGLET « Questionnaires client », comme sur
     la fiche physique : ses cartes vivent en tête de Conformité client.
     L'ancre `#questionnaires` y mène (`sectionSocieteDepuisAncre`). */
  /* MÊME COUPE QUE LA FICHE PHYSIQUE : le
     « Dossier réglementaire » se scinde en conformité CLIENT, sous le
     client, et conformité PRODUIT, sous les ventes, après les projets et
     affaires. Les groupes disent de QUI ils parlent plutôt que de nommer
     une catégorie (« réglementaire ») qui couvre tout le métier d'un CGP.
     Les deux fiches doivent se naviguer pareil. */
  /* LE LIEN DE DÉPÔT D'ABORD (les deux fiches
     ensemble) : c'est l'ordre du parcours. On ouvre le lien, le client
     dépose et remplit, la conformité se compose de ce qu'il a rendu. */
  { id: "lien-depot", label: "Lien de dépôt", icon: Link2, group: "Client" },
  { id: "conformite-client", label: "Conformité client", icon: FileCheck, group: "Client" },
  /* EN FIN DE FICHE, comme chez le particulier : le drive est l'écran qu'on
     ouvre le jour du contrôle pour montrer tout le dossier d'un coup. */
  { id: "drive", label: "Drive", icon: FolderOpen, group: "Documents" },
];

/** L'onglet d'ouverture : la vie de la relation avant les formulaires. */
export const SECTION_PAR_DEFAUT: SectionSociete = "rendez-vous";

/** La section qu'une ancre d'URL désigne, ou `null` si elle n'en désigne
 *  aucune (la fiche garde alors son onglet d'ouverture).
 *
 *  La fiche n'est pas une page à défilement continu mais un sélecteur de
 *  sections mutuellement exclusives : une ancre `id` + `scroll-mt` ne mène
 *  nulle part, la section visée n'existe pas encore dans le DOM. C'est donc
 *  ici, et pas dans le navigateur, que `#quelque-chose` se résout. */
export function sectionSocieteDepuisAncre(hash: string): SectionSociete | null {
  const id = hash.replace(/^#/, "");
  if (!id) return null;
  /* L'onglet des questionnaires, fusionné, et le dossier réglementaire,
     scindé : les deux anciens identifiants ont circulé, ils mènent au
     versant CLIENT plutôt que dans le vide. */
  if (id === "questionnaires" || id === "dossier-reglementaire") {
    return "conformite-client";
  }
  return sectionsSociete.some((s) => s.id === id)
    ? (id as SectionSociete)
    : null;
}
