/**
 * Qui signe pour la société.
 *
 * Désignation explicite du signataire (président) : le dirigeant n'est pas
 * forcément le décisionnaire.
 *
 * Un SÉLECTEUR et non un champ texte : un nom tapé ne se relie à personne,
 * et rien ne garantit qu'il désigne quelqu'un dont on a la pièce d'identité.
 */
import { useEffect, useId, useState } from "react";

import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Label } from "@/components/ui/label";
import { optionsSignataire } from "@/components/societe/donnees";
import { designerSignataire, type BeneficiaireLie } from "@/lib/api-base-client";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

/** La valeur du choix « personne » : `Select` de Radix refuse la chaîne
 *  vide comme valeur d'option, elle porte donc un mot. */
const AUCUN = "aucun";

export function SelecteurSignataire({
  societeId, dirigeant, beneficiaires, signataireId, onChange,
}: {
  societeId: string;
  dirigeant: { id: string; nom: string; prenom?: string | null } | undefined;
  beneficiaires: BeneficiaireLie[];
  signataireId: string | null;
  onChange: () => void;
}) {
  /* LE REFUS SE LIT ICI : un toast serait muet (aucun Toaster monté), le
     menu reviendrait à sa valeur d'avant sans que rien n'explique pourquoi. */
  const { compteRendu, refus } = useCompteRendu();
  const [envoi, setEnvoi] = useState(false);
  /** Écran OPTIMISTE, posé au choix : `signataireId` vient du PARENT, qui ne
   *  le rafraîchit qu'après le `PUT` ET un second aller-retour (le `GET` de
   *  toute la fiche, déclenché par `onChange`). Sans lui, le déclencheur
   *  RETOMBE sur la valeur précédente tant que ce second aller-retour n'est
   *  pas revenu, et le conseiller voit son choix reculer.
   *
   *  Cède dès que la propriété change : c'est le parent qui reste la
   *  vérité, l'optimisme ne fait que combler l'attente. */
  const [choixLocal, setChoixLocal] = useState<string | null>(null);
  useEffect(() => setChoixLocal(null), [signataireId]);
  const options = optionsSignataire(dirigeant, beneficiaires);
  const valeur = choixLocal ?? signataireId ?? AUCUN;
  /** Le texte du déclencheur, calculé ici plutôt que confié au mécanisme
   *  natif de Radix (qui recopie le texte de l'item SÉLECTIONNÉ dans le
   *  déclencheur, mais seulement s'il existe un `SelectItem` dont la
   *  valeur correspond). Quand `valeur` ne correspond à AUCUNE option - le
   *  signataire est le dirigeant et sa fiche n'est pas encore chargée,
   *  `listerBeneficiaires` en erreur - Radix ne recopie rien et le
   *  déclencheur reste VIDE, lu comme « personne » alors qu'un signataire
   *  existe. Le `placeholder` de `SelectValue` ne couvre pas ce cas non
   *  plus : il ne s'active que si `valeur` est vide, jamais ici puisque
   *  `AUCUN` est un mot. */
  const texteAffiche = (): string => {
    if (valeur === AUCUN) return "Aucun signataire désigné";
    const option = options.find((o) => o.personneId === valeur);
    return option ? `${option.libelle} · ${option.role}` : "Signataire non identifié";
  };

  const designer = async (choix: string) => {
    setChoixLocal(choix);
    setEnvoi(true);
    try {
      await designerSignataire(societeId, choix === AUCUN ? null : choix);
      onChange();
    } catch (e) {
      // L'échec annule l'optimisme : la propriété (jamais changée côté
      // serveur) redevient ce qui s'affiche.
      setChoixLocal(null);
      refus(e, "Le signataire n'a pas pu être désigné.");
    } finally {
      setEnvoi(false);
    }
  };

  const idSelecteur = useId();

  return (
    <div className="space-y-1.5">
      <CompteRendu valeur={compteRendu} />
      {/* Relié à son sélecteur : sans `htmlFor`, le libellé ne pointerait
          sur aucun champ. */}
      <Label htmlFor={idSelecteur} className="text-xs text-muted-foreground">
        Signataire pour la société
      </Label>
      <Select
        value={valeur}
        onValueChange={(v) => void designer(v)}
        disabled={envoi}
      >
        <SelectTrigger id={idSelecteur} className="h-9 text-sm sm:max-w-sm">
          <SelectValue>{texteAffiche()}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={AUCUN}>Aucun signataire désigné</SelectItem>
          {options.map((o) => (
            <SelectItem key={o.personneId} value={o.personneId}>
              {o.libelle} · {o.role}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {/* CE QUE LA DÉSIGNATION FAIT AUJOURD'HUI, et rien de plus. Le
          câblage : `personne.signataire_id` est
          lu par `services/signataire.py`, source unique des variables
          `signataire.*` des gabarits et des signataires par défaut de
          l'envoi en signature. Un document et sa demande de
          signature nomment donc la même personne.

          Le bulletin de l'ASSUREUR n'est pas un document généré ici : la
          désignation ne le touche pas. La phrase ne dit que le repli. */}
      {/* Sans dirigeant, il n'y a pas de repli à dire. */}
      {dirigeant && (
        <p className="text-xs text-muted-foreground leading-relaxed">
          Par défaut : le dirigeant.
        </p>
      )}
    </div>
  );
}
