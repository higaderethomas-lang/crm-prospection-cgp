/**
 * Les gestes de « Ma conformité » (dépôt d'une pièce, déclaration des
 * agréments), sortis de l'écran Mon cabinet pour que la checklist et les
 * tuiles d'en-tête ouvrent les mêmes dialogues.
 *
 * `ouvrirGeste(code de LIGNE, cible?)` : les lignes de formation
 * (`formation_coa`...) déposent la pièce `formation`, les lignes calculées du
 * bloc conseil ouvrent la déclaration, les autres déposent la pièce de leur
 * code. `dialogues` se rend une fois dans la page.
 */
import { useCallback, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import DialogueDepotPiece from "@/components/conformite-cabinet/DialogueDepotPiece";
import DeclarationAgrements from "@/components/conformite-cabinet/DeclarationAgrements";
import { type CibleDepot } from "@/components/conformite-cabinet/LigneConformite";
import {
  LIGNES_DECLARATION, cleConformiteCabinet, lireConformite, type EvaluationCabinet,
} from "@/lib/api-conformite-cabinet";

export function useGestesConformite(cabinetId: string | null) {
  /* Même clé que `MaConformite` : une seule lecture partagée. */
  const { data: conf } = useQuery<EvaluationCabinet>({
    queryKey: cleConformiteCabinet(cabinetId ?? ""),
    queryFn: () => lireConformite(cabinetId ?? ""),
    enabled: !!cabinetId,
  });
  const [depot, setDepot] = useState<{ code: string; libelle: string; cible?: CibleDepot } | null>(null);
  const [declaration, setDeclaration] = useState(false);

  function ouvrirGeste(code: string, cible?: CibleDepot) {
    if (LIGNES_DECLARATION.has(code)) { setDeclaration(true); return; }
    const ligne = conf?.blocs.flatMap((b) => b.lignes).find((l) => l.code === code);
    const detail = ligne?.detail.find((d) =>
      (cible?.utilisateurId && d.utilisateur_id === cible.utilisateurId)
      || (cible?.assureurId && d.assureur_id === cible.assureurId));
    const libelle = detail ? `${ligne?.libelle ?? code} - ${detail.libelle}` : (ligne?.libelle ?? code);
    setDepot({ code: code.startsWith("formation_") ? "formation" : code, libelle, cible });
  }

  const dialogues: ReactNode = cabinetId ? (
    <>
      {depot && (
        <DialogueDepotPiece
          cabinetId={cabinetId}
          code={depot.code}
          libelle={depot.libelle}
          utilisateurId={depot.cible?.utilisateurId}
          assureurId={depot.cible?.assureurId}
          ouvert
          onFermer={() => setDepot(null)}
        />
      )}
      {conf && (
        <DeclarationAgrements
          cabinetId={cabinetId}
          valeurs={conf}
          ouvert={declaration}
          onFermer={() => setDeclaration(false)}
        />
      )}
    </>
  ) : null;

  const ouvrirDeclaration = useCallback(() => setDeclaration(true), []);
  return { conf, ouvrirGeste, ouvrirDeclaration, dialogues };
}
