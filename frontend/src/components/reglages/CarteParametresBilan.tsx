/**
 * Les HYPOTHÈSES de calcul du bilan patrimonial.
 *
 * POURQUOI CET ÉCRAN EXISTE. Ces taux décident de ce que le bilan projette :
 * le capital retraite à constituer, le seuil d'endettement, la cible
 * d'épargne de précaution. Toutes les hypothèses de calcul doivent être
 * affichées et modifiables, jamais cachées dans le code : affichées sans être
 * modifiables, elles seraient cachées derrière un déploiement. Elles étaient AFFICHÉES depuis
 * toujours - la fiche client les lit par `GET /referentiel/bilan` - et
 * modifiables par personne : le `PUT` existait côté serveur, aucun écran ne
 * l'appelait. Cet écran ferme ce trou.
 *
 * RÉGLÉES PAR CABINET : c'est
 * le cabinet qui répond de ses hypothèses devant son client. Les autres
 * cartes de cet écran sont personnelles, ces deux-là ne le sont pas.
 *
 * Seules les valeurs RÉELLEMENT CHANGÉES partent au serveur : une valeur de
 * loi de finances corrigée dans le code doit continuer de rattraper les
 * cabinets qui ne l'ont pas explicitement changée. C'est `enSurcharges`, la
 * même fonction que la carte voisine.
 *
 * PAS DE PHRASE SOUS LES CHAMPS. Le défaut se dit par le `placeholder` du
 * champ vide, pas par un sous-titre gris qui explique un chiffre (règle
 * produit, aucun métacommentaire à l'écran). Seule exception : une saisie
 * hors bornes, dite sous son champ le temps de l'écart (`lib/bornes.ts`).
 */
import { useEffect, useState } from "react";
import { Calculator } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { MarqueToutLeCabinet } from "@/components/reglages/MarqueToutLeCabinet";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ChampDecimal from "@/components/commun/ChampDecimal";
import { Label } from "@/components/ui/label";
import { messageErreur } from "@/lib/erreurs";
import { enSurcharges } from "@/lib/surcharges-cabinet";
import { Badge } from "@/components/ui/badge";
import { useReferentielBilan } from "@/hooks/useBilan";
import {
  useEnregistrerParametresBilan, useEnregistrerParametresBilanPlateforme, useParametresBilanPlateforme,
} from "@/hooks/useReglages";
import type { ReferentielBilan } from "@/lib/bilan-revenus";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonEnregistrer } from "@/components/commun/ActionsCommunes";
import { noteHorsBornes } from "@/lib/bornes";

/** Une hypothèse absente rend une chaîne vide, jamais « null » ni « 0 » :
 *  nul n'est pas zéro, et un champ qui affiche « null » est un champ cassé. */
function enTexte(valeur: unknown): string {
  return typeof valeur === "number" ? String(valeur) : "";
}

type Surcharges = Record<string, Record<string, number | null>>;

/** Les deux portées partagent le même formulaire : celui du cabinet (sa valeur
 *  prime pour lui) et le réglage central de la plateforme, Master seul. */
export function CarteParametresBilan() {
  const requete = useReferentielBilan();
  const enregistrerM = useEnregistrerParametresBilan();
  return (
    <CarteHypotheses
      requete={requete} enregistrerM={enregistrerM}
      titre="Hypothèses de calcul du bilan"
      marque={<MarqueToutLeCabinet cabinetNom={requete.data?.cabinet_nom} />}
    />
  );
}

/** Toutes les hypothèses de calcul sur un seul écran, réglées par
 *  l'administrateur de la plateforme et appliquées à
 *  tous les cabinets qui n'ont pas posé leur propre valeur. */
export function CarteParametresPlateforme() {
  const requete = useParametresBilanPlateforme();
  const enregistrerM = useEnregistrerParametresBilanPlateforme();
  return (
    <CarteHypotheses
      requete={requete} enregistrerM={enregistrerM}
      titre="Hypothèses de calcul, tous les cabinets"
      marque={<Badge variant="secondary">Toute la plateforme</Badge>}
    />
  );
}

function CarteHypotheses({ requete, enregistrerM, titre, marque }: {
  requete: {
    data: Pick<ReferentielBilan, "hypotheses"> & { modifiable?: boolean } | undefined;
    isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown;
  };
  enregistrerM: { mutateAsync: (s: Surcharges) => Promise<unknown>; isPending: boolean };
  titre: string;
  marque: React.ReactNode;
}) {
  const { data, isLoading, isError, error, refetch } = requete;
  const modifiable = data?.modifiable === true;
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const [initiales, setInitiales] = useState<Record<string, string>>({});

  // Les champs se remplissent des valeurs servies, une fois arrivées. La
  // copie `initiales` est ce qui permet de ne renvoyer que ce qui a bougé.
  useEffect(() => {
    if (!data) return;
    const valeurs = Object.fromEntries(
      data.hypotheses.map((h) => [h.cle, enTexte(h.valeur)]),
    );
    setSaisies(valeurs);
    setInitiales(valeurs);
  }, [data]);

  /** Chemin technique -> intitulé à l'écran. Le serveur sert les deux dans la
   *  même ligne : rien n'est redit ici. Sert aussi à traduire les chemins que
   *  le 422 renvoie, sans quoi le conseiller lirait
   *  « retraite.rendement_annuel_pct » sous un champ intitulé autrement. */
  const libelles = Object.fromEntries(
    (data?.hypotheses ?? []).map((h) => [h.cle, h.libelle]),
  );

  const { compteRendu, fait, refus } = useCompteRendu();

  const enregistrer = async () => {
    const surcharges = enSurcharges(saisies, initiales);
    if (Object.keys(surcharges).length === 0) {
      /* UN NON-ÉVÉNEMENT SE DIT : rien ne bouge à l'écran quand aucune
         hypothèse n'a changé, et le bouton aurait l'air cassé. */
      fait("Aucune hypothèse modifiée.");
      /* `false` : la phrase EST le retour, le check dirait « enregistré »
         sur un geste qui n'a rien enregistré (convention `BoutonGeste`). */
      return false;
    }
    try {
      await enregistrerM.mutateAsync(surcharges);
    } catch (e) {
      refus(e, "L'enregistrement des hypothèses a échoué.", libelles);
      // Le refus est écrit par `refus` : ne pas confirmer suffit.
      return false;
    }
  };

  /* MÊME GRILLE QUE LA CARTE VOISINE : huit hypothèses
     empilées faisaient 650 px de colonne pour huit nombres. Les deux cartes
     du cabinet se lisent ensemble et se rangent pareil. */
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <Calculator className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">
            {titre}
          </CardTitle>
          {marque}
        </div>
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      <CardContent className="space-y-4">
        {isLoading ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement des hypothèses…</span>
            <Skeleton className="h-4 w-full max-w-sm" />
            <Skeleton className="h-4 w-2/3 max-w-xs" />
          </div>
        ) : isError ? (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-destructive">
              {messageErreur(error, "Les hypothèses n'ont pas pu être chargées.")}
            </p>
            <Button variant="outline" size="sm" onClick={() => void refetch()}>
              Réessayer
            </Button>
          </div>
        ) : (
          <>
            <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
              {(data?.hypotheses ?? []).map((h) => (
                /* Même calage que la carte voisine : l'intitulé peut tenir
                   sur deux lignes, le champ reste sur le bas de sa rangée. */
                <div key={h.cle} className="flex h-full flex-col gap-1.5">
                  <Label htmlFor={`hypothese-${h.cle}`} className="text-xs">
                    {h.libelle}
                  </Label>
                  <ChampDecimal
                    id={`hypothese-${h.cle}`}
                    aria-describedby={noteHorsBornes(saisies[h.cle], h.min, h.max) ? `hypothese-${h.cle}-bornes` : undefined}
                    /* Les bornes du serveur, comme la carte voisine ;
                       son refus les nomme, avec le libellé du champ. */
                    min={h.min}
                    max={h.max ?? undefined}
                    /* Le champ vidé revient au défaut : le `placeholder` le
                       montre à cet instant précis, là où une phrase l'aurait
                       annoncé en permanence. */
                    placeholder={enTexte(h.defaut)}
                    value={saisies[h.cle] ?? ""}
                    onChange={(v) =>
                      setSaisies((prev) => ({ ...prev, [h.cle]: v }))
                    }
                    disabled={!modifiable}
                    className="mt-auto h-9"
                  />
                  {noteHorsBornes(saisies[h.cle], h.min, h.max) && (
                    <p id={`hypothese-${h.cle}-bornes`} className="typo-erreur-champ">
                      {noteHorsBornes(saisies[h.cle], h.min, h.max)}
                    </p>
                  )}
                </div>
              ))}
            </div>
            {/* Même correctif que la carte voisine : l'enregistrement d'une hypothèse ne laisse
                aucune trace visible - le champ montrait déjà la valeur -
                donc le bouton doit accuser réception. */}
            {/* Titulaire ou pilotage de la conformité seulement (garde 403 sur
                le PUT) : un formulaire qu'on ne peut pas
                enregistrer mentirait au conseiller. */}
            {modifiable && (
              <BoutonEnregistrer
                onClick={enregistrer}
                enCours={enregistrerM.isPending}
                size="default"
              />
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
