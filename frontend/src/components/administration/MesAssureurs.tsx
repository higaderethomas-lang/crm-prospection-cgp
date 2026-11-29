/**
 * Mes assureurs : la liste des assureurs partenaires du cabinet, le
 * référentiel minimal dont la conformité et le DER ont besoin. La ligne
 * « conventions partenaires » de « Ma conformité » demande une convention par
 * assureur de cette liste, et le DER l'imprime en catégorie a et b. Aucune
 * gamme ni produit : un nom par assureur.
 *
 * Écriture réservée à qui gère le cabinet (titulaire, assistante, admin) :
 * le serveur tranche en 403 sinon, l'écran ne propose le geste qu'à eux.
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Loader2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { EtatVide } from "@/components/commun/EtatVide";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import BandeauRefus, { refusChargement } from "@/components/commun/BandeauRefus";
import {
  ajouterAssureurCabinet, cleAssureursCabinet, cleConformiteCabinet,
  listerAssureursCabinet, retirerAssureurCabinet,
} from "@/lib/api-conformite-cabinet";
import { ApiError } from "@/lib/api-core";

export default function MesAssureurs({ cabinetId, peutEcrire }: {
  cabinetId: string;
  peutEcrire: boolean;
}) {
  const client = useQueryClient();
  const cle = cleAssureursCabinet(cabinetId);
  const { data, isPending, error } = useQuery({
    queryKey: cle,
    queryFn: () => listerAssureursCabinet(cabinetId),
  });
  const [nom, setNom] = useState("");
  const { compteRendu, refus, fait, effacer } = useCompteRendu();

  /* La checklist compte une convention par assureur : elle se relit avec
     la liste. */
  const relire = () => {
    void client.invalidateQueries({ queryKey: cle });
    void client.invalidateQueries({ queryKey: cleConformiteCabinet(cabinetId) });
  };
  const ajout = useMutation({
    mutationFn: (valeur: string) => ajouterAssureurCabinet(cabinetId, valeur),
    onSuccess: (assureur) => {
      setNom("");
      fait(`${assureur.nom} ajouté.`);
      relire();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "assureur_existant") {
        refus(e, "Cet assureur est déjà dans la liste.");
        return;
      }
      refus(e, "Impossible d'ajouter l'assureur.");
    },
  });
  const retrait = useMutation({
    mutationFn: (assureurId: string) => retirerAssureurCabinet(cabinetId, assureurId),
    onSuccess: () => { effacer(); relire(); },
    onError: (e) => refus(e, "Impossible de retirer l'assureur."),
  });

  const soumettre = (e: FormEvent) => {
    e.preventDefault();
    const valeur = nom.trim();
    if (!valeur || ajout.isPending) return;
    effacer();
    ajout.mutate(valeur);
  };

  const pannes = refusChargement([[error, "Impossible de charger les assureurs."]]);
  const elements = data?.elements ?? [];

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex items-center gap-2">
          <Building2 className="h-4 w-4 text-accent" />
          <CardTitle className="typo-card-title">Mes assureurs</CardTitle>
        </div>
        <p className="text-sm text-muted-foreground">
          Les assureurs avec lesquels le cabinet travaille : le DER les cite, et la conformité attend une convention pour chacun.
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        {peutEcrire && (
          <form onSubmit={soumettre} className="flex flex-wrap items-end gap-2">
            <div className="space-y-1 flex-1 min-w-[14rem]">
              <Label htmlFor="nouvel-assureur">Ajouter un assureur</Label>
              <Input
                id="nouvel-assureur"
                value={nom}
                maxLength={120}
                placeholder="Nom de l'assureur"
                onChange={(e) => setNom(e.target.value)}
              />
            </div>
            <Button type="submit" size="sm" className="gap-1.5" disabled={!nom.trim() || ajout.isPending}>
              {ajout.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              Ajouter
            </Button>
          </form>
        )}
        <CompteRendu valeur={compteRendu} />
        {isPending && !error ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement des assureurs…</span>
            {[0, 1].map((i) => <Skeleton key={i} className="h-9 w-full" />)}
          </div>
        ) : pannes.length > 0 ? (
          <BandeauRefus messages={pannes} />
        ) : elements.length === 0 ? (
          <EtatVide icone={Building2} texte="Aucun assureur pour l'instant" />
        ) : (
          <ul className="divide-y rounded-lg border">
            {elements.map((a) => (
              <li key={a.id} data-ligne className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 [overflow-wrap:anywhere]">{a.nom}</span>
                {peutEcrire && (
                  <CorbeilleConfirmee
                    libelle={`Retirer ${a.nom}`}
                    question={`Retirer ${a.nom} des assureurs du cabinet ?`}
                    detail="Sa convention ne sera plus attendue par la conformité."
                    action="Retirer"
                    disabled={retrait.isPending}
                    surConfirmer={() => retrait.mutate(a.id)}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
