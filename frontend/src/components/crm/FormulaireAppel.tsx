/**
 * Le petit formulaire d'un appel décroché (menu de la pastille, fiche du
 * lead) : commentaire, date prévue, confirmation des statuts qui ferment le
 * lead. Les trois résultats « n'a pas décroché » n'en ont pas : ils
 * s'enregistrent en un clic.
 *
 * AUCUNE CASE « INFORMATION RGPD DONNÉE » : volontairement écartée.
 */
import { useState } from "react";
import { ChampDateIso } from "@/components/commun/ChampDate";
import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { saisieParisVersIso } from "@/lib/formats";
import { dateParDefaut, resultatAppel } from "@/lib/statuts-lead";
import type { ResultatAppel } from "@/lib/api-types";

export interface SaisieAppel {
  commentaire?: string;
  /** ISO 8601, présent seulement pour un résultat qui porte une date. */
  date_prevue?: string;
}

const INVITE: Partial<Record<ResultatAppel, string>> = {
  a_relancer: "Ce qu'il faut savoir pour le rappel",
  pas_interesse: "Pourquoi ? (déjà un conseiller, pas de trésorerie…)",
};

export function FormulaireAppel({ resultat, onValider, onRetour, enCours = false }: {
  resultat: ResultatAppel;
  onValider: (saisie: SaisieAppel) => void;
  onRetour: () => void;
  enCours?: boolean;
}) {
  const def = resultatAppel(resultat);
  const [commentaire, setCommentaire] = useState("");
  /* Le jour et l'heure se saisissent à part ; `date` reste
     « AAAA-MM-JJTHH:MM », ce que lisait le `datetime-local` d'avant. */
  const [jour, setJour] = useState(() => dateParDefaut(resultat).slice(0, 10));
  const [heure, setHeure] = useState(() => dateParDefaut(resultat).slice(11, 16));
  const date = jour && heure ? `${jour}T${heure}` : "";

  const commentaireNet = commentaire.trim();
  // « Enregistrer » reste éteint tant que le serveur refuserait l'appel (422).
  const complet =
    (!def.exigeCommentaire || commentaireNet !== "") && (!def.exigeDate || (jour !== "" && heure !== ""));

  const valider = () => {
    const saisie: SaisieAppel = {};
    if (commentaireNet) saisie.commentaire = commentaireNet;
    if (def.exigeDate && date) saisie.date_prevue = saisieParisVersIso(date);
    onValider(saisie);
  };

  return (
    <div className="space-y-2" data-testid="formulaire-appel">
      <p className="text-sm font-semibold">{def.libelle}</p>
      {def.confirmation && <p className="text-xs text-muted-foreground">{def.confirmation}</p>}
      <Textarea
        rows={2}
        aria-label="Commentaire"
        value={commentaire}
        onChange={(e) => setCommentaire(e.target.value)}
        placeholder={INVITE[resultat] ?? "Commentaire (facultatif)"}
        className="text-sm"
      />
      {/* Le champ de date de l'outil et le sélecteur d'heure des RDV,
          plus le calendrier du navigateur. */}
      {def.exigeDate && (
        <div className="flex flex-wrap items-center gap-2">
          <ChampDateIso aria-label="Date prévue" className="h-9 w-36" value={jour} onChange={setJour} />
          <SelecteurHeureRdv value={heure} onChange={setHeure} />
        </div>
      )}
      <div className="flex justify-end gap-2 pt-1">
        <Button type="button" variant="outline" size="sm" onClick={onRetour}>Retour</Button>
        <Button type="button" size="sm" disabled={!complet || enCours} onClick={valider}>
          Enregistrer
        </Button>
      </div>
    </div>
  );
}
