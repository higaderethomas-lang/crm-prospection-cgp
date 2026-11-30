import { ValeurProposee } from "@/components/commun/ValeurProposee";
import { usePropositionsPieces } from "@/hooks/useCrm";
import { montantEnNombre, euros } from "@/lib/formats";

/**
 * La valeur lue sur l'avis d'imposition, en grisé sous son champ.
 * N'existe que tant que le champ est vide (une saisie prime toujours) et que
 * la proposition n'est pas tranchée. Valider écrit la valeur dans le champ.
 */
export function ValeurDeLAvis({ personneId, champ, actuelle, libelle, onValider, montant = true }: {
  personneId: string;
  champ: string;
  /** La valeur actuellement portée par le champ ; vide = la proposition s'affiche. */
  actuelle: string;
  libelle: string;
  onValider: (valeur: string) => void;
  /** Un montant s'affiche en euros ; la TMI et autres valeurs restent brutes. */
  montant?: boolean;
}) {
  const propositionsQ = usePropositionsPieces(personneId);
  if (actuelle.trim() !== "") return null;
  /* Seule une proposition CIBLE s'écrit : un avis plus ancien que celui déjà
     lu est déclassé en simple information par le serveur (champ_cible faux) et
     ne doit jamais se valider. La plus récente d'abord. */
  const proposee = [...(propositionsQ.data?.elements ?? [])]
    .filter((p) => p.champ === champ && p.statut === "proposee" && p.champ_cible)
    .sort((a, b) => b.cree_le.localeCompare(a.cree_le))[0];
  if (!proposee) return null;
  const lisible = montant && !Number.isNaN(montantEnNombre(proposee.valeur))
    ? euros(montantEnNombre(proposee.valeur)) : proposee.valeur;
  return (
    <ValeurProposee
      libelle={`${libelle} lu sur l'avis`} valeur={lisible}
      onValider={() => onValider(proposee.valeur)}
    />
  );
}
