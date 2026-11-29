/**
 * La bascule vers l'autre fiche du foyer, en tête de la fiche.
 *
 * Deux fiches, JAMAIS une fusion, et on passe de l'une à l'autre
 * facilement : le CGP remplit monsieur, puis madame,
 * en passant de l'une à l'autre pendant le même rendez-vous.
 *
 * Elle vit dans l'en-tête et non dans la carte « Situation familiale » : le
 * conjoint doit être
 * atteignable depuis n'importe quelle section, sans redescendre dans le
 * bilan patrimonial.
 *
 * Muette tant qu'il n'y a pas de foyer : un célibataire ne porte pas un
 * bandeau vide, et le rattachement se fait dans la carte.
 */
import { Link, useLocation } from "react-router-dom";
import { Users } from "lucide-react";

import { useFoyer } from "@/hooks/useFoyer";
import { cheminFiche, suffixeProvenance } from "@/lib/chemins";
import { nomComplet } from "@/lib/noms";

/** La fiche du membre, sur la section où l'on se trouve. Un LEAD n'a pas de
 *  fiche : `cheminFiche` renvoie vers son onglet du CRM, où une ancre de
 *  section ne veut rien dire. */
function lienVersLaMemeSection(
  statut: string,
  personneId: string,
  section?: string,
  /** D'où l'on vient, REPASSÉ à la fiche voisine (la flèche retour ramène au
   *  pipe, pas sur la fiche de l'autre). Sans lui, la fiche ouverte n'a plus
   *  de provenance et son
   *  bouton retour retombe sur un pas d'historique, qui revient ici. */
  provenance = "",
): string {
  const chemin = cheminFiche(statut, personneId);
  if (!chemin.endsWith("/fiche")) return chemin;
  return `${chemin}${provenance}${section ? `#${section}` : ""}`;
}

export function BasculeFoyerEntete({
  personneId,
  section,
  onChoisirLeBilan,
}: {
  personneId: string;
  /** La section ouverte, emportée dans le lien : depuis État civil & Famille
   *  de l'un, on arrive dans État civil & Famille de l'autre. On remplit une
   *  SECTION pour les deux membres d'affilée, pas une fiche entière puis
   *  l'autre.
   *
   *  C'est l'identifiant du menu latéral, celui que la fiche résout de
   *  l'ancre (`sectionDepuisAncre`) : un identifiant inconnu retombe sur
   *  l'onglet d'ouverture, rien ne casse. */
  section?: string;
  /** Ramène le conseiller à la carte « Situation familiale », le
   *  seul endroit où le choix se fait. Le rappel vit ici parce que
   *  l'en-tête est visible depuis toutes les sections, et qu'un choix en
   *  attente laisse deux bilans séparés sans que rien ne le dise. */
  onChoisirLeBilan?: () => void;
}) {
  /* La provenance de la fiche courante, repassée telle quelle à la fiche
     voisine : c'est elle qui permet à la flèche de sortir du foyer au lieu
     de rebondir entre les deux membres. */
  const provenance = suffixeProvenance(useLocation().search);
  const foyer = useFoyer(personneId);
  const membres = foyer.data?.membres ?? [];
  if (membres.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      <Users className="h-3.5 w-3.5 shrink-0" />
      <span>Foyer :</span>
      {membres.map((membre) => (
        <Link
          key={membre.id}
          to={lienVersLaMemeSection(membre.statut, membre.id, section, provenance)}
          className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 font-medium text-accent hover:bg-accent/20"
        >
          {nomComplet(membre.prenom, membre.nom)}
        </Link>
      ))}
      {foyer.data?.choix_bilan_requis && (
        <button
          type="button"
          onClick={onChoisirLeBilan}
          className="rounded-full border border-destructive/30 bg-destructive/10 px-2 py-0.5 font-medium text-destructive hover:bg-destructive/20"
        >
          Bilan du foyer à choisir
        </button>
      )}
    </div>
  );
}
