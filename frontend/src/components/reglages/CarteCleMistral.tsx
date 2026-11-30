/**
 * Clé API Mistral : une seule clé pour toute l'installation (pas de clé par
 * conseiller), réglée par l'administrateur ou le titulaire d'un cabinet. Le
 * serveur tranche le droit : un 403 sur la lecture et la carte se tait.
 *
 * Sans clé posée ici, `MISTRAL_API_KEY` du fichier `.env` du serveur sert de
 * repli (`repli_env`), et la carte le dit. Une clé posée puis supprimée coupe
 * l'IA, repli compris : une ligne présente fait foi, même vidée.
 *
 * La valeur en clair n'est jamais mise en cache : l'œil l'affiche à la
 * demande via `revelerCleMistral()` (appel direct, jamais un `useQuery`) et
 * elle ne vit que dans l'état local de la carte, tant que l'œil reste ouvert.
 */
import { useState } from "react";
import { Eye, EyeOff, KeyRound, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import { revelerCleMistral } from "@/lib/api-reglages";
import { messageErreur } from "@/lib/erreurs";
import { dateCourte } from "@/lib/formats";
import {
  useCleMistral, usePoserCleMistral, useSupprimerCleMistral, useTesterCleMistral,
} from "@/hooks/useReglages";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonEnregistrer } from "@/components/commun/ActionsCommunes";
import { ConfirmationGeste } from "@/components/commun/ConfirmationGeste";

export function CarteCleMistral() {
  const { data, isLoading, isError, error, refetch } = useCleMistral();
  const poserM = usePoserCleMistral();
  const supprimerM = useSupprimerCleMistral();
  const testerM = useTesterCleMistral();
  const { compteRendu, fait } = useCompteRendu();
  const [cleApi, setCleApi] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [cleRevelee, setCleRevelee] = useState<string | null>(null);
  /* Révélation EN COURS : l'œil reste grisé jusqu'à la réponse. Sans cela,
     deux clics rapprochés partiraient en deux appels, donc deux lignes au
     journal des révélations, et le second rendu pourrait rouvrir une clé que
     le premier clic venait de masquer. */
  const [revelation, setRevelation] = useState(false);

  /* Le droit se tranche au serveur : un lecteur sans le droit de régler
     l'IA ne voit pas la carte, plutôt qu'une carte en erreur. */
  if (isError && error instanceof ApiError && (error.status === 403 || error.status === 404)) {
    return null;
  }

  const enregistrer = async () => {
    setErreur(null);
    try {
      await poserM.mutateAsync(cleApi);
      setCleApi("");
      // La clé révélée est celle d'AVANT le remplacement : sans ce reset,
      // l'œil resté ouvert continuerait de montrer une valeur qui n'est
      // déjà plus en base.
      setCleRevelee(null);
    } catch (e) {
      setErreur(messageErreur(e, "L'enregistrement de la clé a échoué."));
      return false;
    }
  };

  const supprimer = async () => {
    setErreur(null);
    try {
      await supprimerM.mutateAsync();
      // Même raison que dans `enregistrer` : la clé n'existe plus, l'œil ne
      // doit pas continuer d'en montrer la valeur.
      setCleRevelee(null);
    } catch (e) {
      setErreur(messageErreur(e, "La suppression de la clé a échoué."));
    }
  };

  const tester = async () => {
    setErreur(null);
    try {
      const resultat = await testerM.mutateAsync();
      if (resultat.etat === "active") {
        fait("Clé acceptée par Mistral.");
      }
      // Pas de `setErreur` dans la branche "erreur" : le résultat est déjà
      // écrit au cache (`useTesterCleMistral.onSuccess`), et l'état
      // "erreur" affiche déjà son message daté juste au-dessus.
    } catch (e) {
      setErreur(messageErreur(e, "Le test de la clé a échoué."));
    }
  };

  const basculerRevelation = async () => {
    if (revelation) return;
    if (cleRevelee !== null) {
      setCleRevelee(null);
      return;
    }
    setErreur(null);
    setRevelation(true);
    try {
      const { cle_api } = await revelerCleMistral();
      setCleRevelee(cle_api);
    } catch (e) {
      setErreur(messageErreur(e, "La clé n'a pas pu être affichée."));
    } finally {
      setRevelation(false);
    }
  };

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <KeyRound className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Clé API Mistral</CardTitle>
          <Badge variant="secondary">Tous les conseillers</Badge>
        </div>
        <p className="text-sm text-muted-foreground">
          Facultative : elle sert à l'analyse des rendez-vous (compte rendu, transcription,
          enregistrement audio) et à la lecture des pièces déposées. Sans clé, tout se saisit à
          la main. Prérequis : compte payant, DPA signé, Zero Data Retention.
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        {isLoading ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement de la clé…</span>
            <Skeleton className="h-4 w-full max-w-sm" />
            <Skeleton className="h-4 w-2/3 max-w-xs" />
          </div>
        ) : isError ? (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-destructive">
              {messageErreur(error, "L'état de la clé n'a pas pu être chargé.")}
            </p>
            <Button variant="outline" size="sm" onClick={() => void refetch()}>
              Réessayer
            </Button>
          </div>
        ) : data?.etat === "aucune" ? (
          <p className="text-sm text-muted-foreground">
            {data.repli_env
              ? "Aucune clé enregistrée ici : la clé du fichier de configuration du serveur (MISTRAL_API_KEY) sert en attendant."
              : "Aucune clé enregistrée : l'analyse des rendez-vous et la lecture des pièces par IA sont désactivées."}
          </p>
        ) : data ? (
          <div className="space-y-2">
            <div className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1 text-sm">
              <span className="text-muted-foreground">Statut</span>
              <span>
                {data.etat === "active" ? (
                  <span className="marque-badge marque-badge-success">Active</span>
                ) : (
                  <span className="marque-badge marque-badge-warning">En erreur</span>
                )}
              </span>
              {data.suffixe && (
                <>
                  <span className="text-muted-foreground">Clé</span>
                  <span className="flex items-center gap-2 font-mono">
                    {cleRevelee !== null ? cleRevelee : `••••••••${data.suffixe}`}
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() => void basculerRevelation()}
                      disabled={revelation}
                      aria-label={cleRevelee !== null ? "Masquer la clé" : "Afficher la clé"}
                    >
                      {cleRevelee !== null ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </Button>
                  </span>
                </>
              )}
              <span className="text-muted-foreground">Enregistrée le</span>
              <span>{dateCourte(data.pose_le)}</span>
            </div>
            {data.etat === "erreur" && (
              <p className="text-sm text-destructive">
                {data.erreur_le
                  ? `Clé refusée par Mistral le ${dateCourte(data.erreur_le)} : remplacez-la.`
                  : "Clé illisible : saisissez-la de nouveau."}
              </p>
            )}
          </div>
        ) : null}

        {data && data.etat !== "aucune" && (
          <div className="flex items-center gap-2">
            <Button
              variant="outline" size="sm"
              onClick={() => void tester()}
              disabled={testerM.isPending}
            >
              {testerM.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Tester"}
            </Button>
            <ConfirmationGeste
              titre="Supprimer la clé Mistral ?"
              description="L'IA s'arrête pour tous les conseillers, y compris la clé du fichier de configuration du serveur."
              action="Supprimer"
              onConfirmer={() => void supprimer()}
            >
              <Button
                variant="outline" size="sm"
                disabled={supprimerM.isPending}
              >
                {supprimerM.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Supprimer"}
              </Button>
            </ConfirmationGeste>
          </div>
        )}

        <div className="max-w-md space-y-2">
          <Label htmlFor="cle-mistral">
            {data && data.etat !== "aucune" ? "Remplacer la clé" : "Clé API Mistral"}
          </Label>
          <Input
            id="cle-mistral"
            type="password"
            value={cleApi}
            onChange={(e) => setCleApi(e.target.value)}
            placeholder="Coller la clé Mistral"
          />
        </div>
        {erreur && <p className="text-sm text-destructive">{erreur}</p>}
        <CompteRendu valeur={compteRendu} />
        <BoutonEnregistrer
          onClick={enregistrer}
          enCours={poserM.isPending}
          size="default"
          disabled={!cleApi.trim()}
        />
      </CardContent>
    </Card>
  );
}
