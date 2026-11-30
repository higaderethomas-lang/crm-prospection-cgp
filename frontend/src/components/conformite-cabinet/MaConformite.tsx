/**
 * « Ma conformité » par agrément : la checklist annuelle du cabinet, un bloc
 * par agrément déclaré, mesurée au serveur (`GET /cabinets/{id}/conformite`).
 * Seules les pièces validées par le CGP comptent.
 *
 * Lecture seule : « Charger » / « Remplacer » appellent `onCharger`, que
 * l'écran hôte branche sur le dépôt. « Vérifier par IA » relit l'évaluation :
 * la lecture par IA se fait au dépôt de la pièce. Sans clé Mistral (ni dans
 * Réglages, ni en repli dans le `.env` du serveur ; `ia_disponible` faux),
 * le geste se dit désactivé, renvoie vers Réglages, et les pièces se
 * saisissent à la main.
 */
import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LIEN_REGLAGES_IA } from "@/lib/chemins";
import { Bot, Loader2, ShieldCheck, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cleConformiteCabinet, lireConformite } from "@/lib/api-conformite-cabinet";
import { messageErreur } from "@/lib/erreurs";
import LigneConformite, { type CibleDepot } from "@/components/conformite-cabinet/LigneConformite";
import DepotGroupe from "@/components/conformite-cabinet/DepotGroupe";

export default function MaConformite({ cabinetId, peutEcrire, utilisateurId, onCharger, ligneCible = null, onDeclarer, onAllerAssureurs }: {
  cabinetId: string;
  /** Titulaire, assistante ou admin (le serveur tranche en 403 sinon). */
  peutEcrire: boolean;
  utilisateurId?: string;
  onCharger?: (code: string, cible?: CibleDepot) => void;
  /** Code de la ligne à amener sous les yeux (clic sur « À renouveler »). */
  ligneCible?: string | null;
  /** Ouvre la déclaration des agréments (verdict « à déclarer »). */
  onDeclarer?: () => void;
  /** Mène à l'écran des assureurs (ligne `assureurs_der`). */
  onAllerAssureurs?: () => void;
}) {
  const client = useQueryClient();
  const cle = cleConformiteCabinet(cabinetId);
  const { data, isPending, isFetching, error } = useQuery({
    queryKey: cle,
    queryFn: () => lireConformite(cabinetId),
  });

  useEffect(() => {
    if (!ligneCible || !data) return;
    const ligne = document.querySelector<HTMLElement>(`[data-ligne="${ligneCible}"]`);
    if (!ligne) return;
    ligne.scrollIntoView({ block: "center", behavior: "smooth" });
    ligne.classList.add("ring-2", "ring-accent", "rounded-lg");
    const minuterie = window.setTimeout(
      () => ligne.classList.remove("ring-2", "ring-accent", "rounded-lg"), 2500);
    return () => window.clearTimeout(minuterie);
  }, [ligneCible, data]);

  if (isPending) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="flex flex-col items-center gap-3 py-12 text-center">
        <AlertTriangle className="h-6 w-6 text-destructive" />
        <p className="text-sm text-muted-foreground">
          {messageErreur(error, "Impossible de charger la conformité.")}
        </p>
        <Button variant="outline" size="sm" onClick={() => void client.invalidateQueries({ queryKey: cle })}>
          Réessayer
        </Button>
      </div>
    );
  }

  const relancer = () => void client.invalidateQueries({ queryKey: cle });
  // Qui peut déposer : qui écrit, ou un conseiller pour sa propre formation
  // (le serveur juge chaque pièce).
  const peutDeposer = peutEcrire || (!!utilisateurId && data.blocs.some((b) => b.lignes.some(
    (l) => l.code.startsWith("formation_") && l.detail.some((d) => d.utilisateur_id === utilisateurId))));

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-accent" />
            <CardTitle className="typo-card-title">Checklist conformité annuelle</CardTitle>
          </div>
          <span className="text-sm font-semibold text-foreground">{data.conformes}/{data.total}</span>
        </div>
      </CardHeader>
      <CardContent className="space-y-6">
        {!data.ia_disponible && (
          <p role="note" className="text-xs text-muted-foreground">
            Lecture des pièces par IA désactivée (aucune clé Mistral) : chaque pièce déposée se saisit à la main avant validation.{" "}
            {/* Un lien simple : la checklist se monte aussi hors du routeur. */}
            <a href={LIEN_REGLAGES_IA} className="underline">Poser la clé dans Réglages</a>.
          </p>
        )}
        {data.verdict === "a_declarer" && (
          <p role="status" className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
            Déclarez vos agréments pour obtenir votre checklist de conformité.
            {onDeclarer && peutEcrire && (
              <Button size="sm" className="ml-3" onClick={onDeclarer}>Déclarer mes agréments</Button>
            )}
          </p>
        )}
        {peutDeposer && data.verdict !== "a_declarer" && (
          <DepotGroupe cabinetId={cabinetId} evaluation={data} />
        )}
        {data.blocs.map((bloc) => (
          <section key={bloc.code} aria-label={bloc.libelle} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h3 className="typo-section-title">
                  {bloc.libelle.toUpperCase()}
                </h3>
                <span className="marque-badge marque-badge-gold">{bloc.conformes}/{bloc.total}</span>
              </div>
              <Button
                size="sm"
                variant="outline"
                className="gap-1.5"
                disabled={isFetching || !data.ia_disponible}
                title={data.ia_disponible ? undefined : "Lecture par IA désactivée : aucune clé Mistral. Elle se pose dans Réglages."}
                onClick={relancer}
              >
                <Bot className="h-3.5 w-3.5" aria-hidden="true" />
                {data.ia_disponible ? "Vérifier par IA" : "Vérifier par IA (désactivé)"}
              </Button>
            </div>
            <div className="space-y-2">
              {bloc.lignes.map((ligne) => (
                <LigneConformite
                  key={ligne.code}
                  ligne={ligne}
                  peutEcrire={peutEcrire}
                  utilisateurId={utilisateurId}
                  onCharger={onCharger}
                  onAllerAssureurs={onAllerAssureurs}
                />
              ))}
            </div>
          </section>
        ))}
      </CardContent>
    </Card>
  );
}
