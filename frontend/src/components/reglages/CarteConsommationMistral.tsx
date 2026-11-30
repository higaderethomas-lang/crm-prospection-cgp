/**
 * Consommation Mistral estimée : jetons, pages d'OCR et coût HT du cabinet,
 * par période, par usage, par conseiller, sur trente jours, et la projection
 * du mois. Sous la clé Mistral, dans Réglages, visible de tout utilisateur
 * (son périmètre : ses cabinets ; l'administrateur choisit un cabinet ou
 * tous). Vue personnelle : hors administrateur et titulaire du cabinet lu, le
 * serveur ne rend que les appels du lecteur, sans ventilation par
 * conseiller ; la carte le dit (« Votre consommation »).
 *
 * Une estimation d'après la grille du serveur (`services/ia/couts.py`),
 * jamais la facture : la mention le dit, avec la date des tarifs.
 */
import { useEffect, useState } from "react";
import { BarChart3 } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useConsommationIA } from "@/hooks/useReglages";
import type { AgregatConsommationIA } from "@/lib/api-reglages";
import { messageErreur } from "@/lib/erreurs";
import { dateAxeGraphe, dateCourte, eurosAvecCentimes, nombreGroupe } from "@/lib/formats";
import { styleItemTooltip, styleLabelTooltip, styleTooltip } from "@/lib/graphes";
import { nomComplet } from "@/lib/noms";

const TOUS = "tous";

const PERIODES = [
  ["aujourd_hui", "Aujourd'hui"],
  ["sept_jours", "7 derniers jours"],
  ["mois_en_cours", "Mois en cours"],
  ["mois_precedent", "Mois précédent"],
] as const;

const axe = {
  tickLine: false,
  axisLine: false,
  tick: { fontSize: 11, fill: "hsl(var(--muted-foreground))" },
} as const;

const jetons = (valeur: number) => nombreGroupe(valeur, 0);

function LignesRepartition({
  lignes,
}: {
  lignes: { cle: string; libelle: string; agregat: AgregatConsommationIA }[];
}) {
  if (lignes.length === 0) {
    return <p className="text-sm text-muted-foreground">Aucun appel ce mois-ci.</p>;
  }
  return (
    <Table>
      <TableBody>
        {lignes.map(({ cle, libelle, agregat }) => (
          <TableRow key={cle}>
            <TableCell className="py-1.5">{libelle}</TableCell>
            <TableCell className="py-1.5 text-right tabular-nums text-muted-foreground">
              {jetons(agregat.appels)} appel{agregat.appels > 1 ? "s" : ""}
            </TableCell>
            <TableCell className="py-1.5 text-right tabular-nums">
              {eurosAvecCentimes(agregat.cout_eur_ht)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function CarteConsommationMistral() {
  const [cabinetId, setCabinetId] = useState<string | null>(null);
  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useConsommationIA(cabinetId);
  /* La liste du sélecteur survit à une lecture en échec : sans elle, un cabinet
     illisible laisserait « Réessayer » pour seule issue. */
  const [cabinets, setCabinets] = useState<{ id: string; nom: string }[]>([]);
  useEffect(() => {
    if (data) setCabinets(data.cabinets);
  }, [data]);

  const mois = data?.periodes.mois_en_cours;
  const personnelle = data?.vue === "personnelle";
  // Un seul cabinet lu (le serveur le nomme), en vue du cabinet : la position au
  // plafond du jour, qui est PAR cabinet, a un sens. Pas sur ses seuls appels.
  const unSeulCabinet = data?.cabinet_id != null && !personnelle;

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 shrink-0 text-accent" />
            <CardTitle className="typo-card-title">
              {personnelle ? "Votre consommation Mistral" : "Consommation Mistral"}
            </CardTitle>
          </div>
          {cabinets.length > 1 && (
            <Select
              value={cabinetId ?? TOUS}
              onValueChange={(v) => setCabinetId(v === TOUS ? null : v)}
            >
              <SelectTrigger className="h-8 w-56" aria-label="Cabinet">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={TOUS}>Tous les cabinets</SelectItem>
                {cabinets.map((c) => (
                  <SelectItem key={c.id} value={c.id}>{c.nom}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>
      </CardHeader>
      {/* Espacement des cartes voisines (clé Mistral, seuils). Changer de
          cabinet garde l'ancienne lecture affichée (`keepPreviousData`) :
          elle s'estompe le temps de la réponse, sinon on lirait les chiffres
          d'un cabinet sous le nom d'un autre. */}
      <CardContent
        aria-busy={isPlaceholderData}
        className={`space-y-4 transition-opacity duration-150 ${isPlaceholderData ? "opacity-60" : ""}`}
      >
        {isLoading ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement de la consommation…</span>
            <Skeleton className="h-4 w-full max-w-md" />
            <Skeleton className="h-4 w-2/3 max-w-sm" />
            {/* La place du graphe (h-40) : la carte ne saute pas à l'arrivée. */}
            <Skeleton className="h-40 w-full" />
          </div>
        ) : isError || !data || !mois ? (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-destructive">
              {messageErreur(error, "La consommation n'a pas pu être chargée.")}
            </p>
            <Button variant="outline" size="sm" onClick={() => void refetch()}>
              Réessayer
            </Button>
          </div>
        ) : (
          <>
            {personnelle && (
              <p className="text-sm text-muted-foreground">
                Vos appels seulement : la vue du cabinet est réservée à l'administrateur et au
                titulaire du cabinet choisi.
              </p>
            )}
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Période</TableHead>
                  <TableHead className="text-right">Appels</TableHead>
                  <TableHead className="text-right">Jetons d'entrée</TableHead>
                  <TableHead className="text-right">Jetons de sortie</TableHead>
                  <TableHead className="text-right">Pages d'OCR</TableHead>
                  <TableHead className="text-right">Minutes d'audio</TableHead>
                  <TableHead className="text-right">Coût estimé HT</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {PERIODES.map(([cle, libelle]) => {
                  const a = data.periodes[cle];
                  return (
                    <TableRow key={cle}>
                      <TableCell className="py-1.5">{libelle}</TableCell>
                      <TableCell className="py-1.5 text-right tabular-nums">{jetons(a.appels)}</TableCell>
                      <TableCell className="py-1.5 text-right tabular-nums">{jetons(a.jetons_entree)}</TableCell>
                      <TableCell className="py-1.5 text-right tabular-nums">{jetons(a.jetons_sortie)}</TableCell>
                      <TableCell className="py-1.5 text-right tabular-nums">{jetons(a.pages)}</TableCell>
                      <TableCell className="py-1.5 text-right tabular-nums">
                        {jetons(Math.round(a.secondes_audio / 60))}
                      </TableCell>
                      <TableCell className="py-1.5 text-right font-medium tabular-nums">
                        {eurosAvecCentimes(a.cout_eur_ht)}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>

            <div className="space-y-1 text-sm">
              <p>
                Projection du mois au rythme actuel :{" "}
                <span className="font-medium tabular-nums">
                  {eurosAvecCentimes(data.projection_mois_eur_ht)} HT
                </span>{" "}
                <span className="text-muted-foreground">
                  ({eurosAvecCentimes(mois.cout_eur_ht)} sur {data.jours_ecoules} jour
                  {data.jours_ecoules > 1 ? "s" : ""}, mois de {data.jours_du_mois} jours)
                </span>
              </p>
              <p className="text-muted-foreground">
                Plafond : {eurosAvecCentimes(data.plafond_journalier_eur_ht)} HT par jour et par
                cabinet
                {unSeulCabinet && (
                  <>
                    {" "}; aujourd'hui {eurosAvecCentimes(data.periodes.aujourd_hui.cout_eur_ht)}{" "}
                    ({nombreGroupe(
                      data.plafond_journalier_eur_ht > 0
                        ? (data.periodes.aujourd_hui.cout_eur_ht / data.plafond_journalier_eur_ht) * 100
                        : 0,
                      0,
                    )}{" "}
                    % du plafond)
                  </>
                )}
                . Au-delà, les appels automatiques s'arrêtent jusqu'au lendemain.
              </p>
            </div>

            <div className="h-40" role="img" aria-label="Coût estimé par jour sur 30 jours">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.par_jour}>
                  <CartesianGrid vertical={false} stroke="hsl(var(--border) / 0.6)" />
                  <XAxis dataKey="jour" {...axe} tickFormatter={dateAxeGraphe} minTickGap={16} />
                  <YAxis {...axe} width={64} tickFormatter={(v: number) => eurosAvecCentimes(v)} />
                  <Tooltip
                    contentStyle={styleTooltip}
                    itemStyle={styleItemTooltip}
                    labelStyle={styleLabelTooltip}
                    cursor={{ fill: "hsl(var(--muted) / 0.4)" }}
                    labelFormatter={(jour: string) => dateCourte(jour)}
                    formatter={(v: number) => [eurosAvecCentimes(v), "Coût estimé HT"]}
                  />
                  <Bar
                    dataKey="cout_eur_ht"
                    fill="hsl(var(--marque-green))"
                    radius={[3, 3, 0, 0]}
                    maxBarSize={14}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="grid gap-6 md:grid-cols-2">
              <div className="space-y-1">
                <h3 className="typo-section-title">Par usage, mois en cours</h3>
                <LignesRepartition
                  lignes={data.par_usage.map((u) => ({ cle: u.usage, libelle: u.libelle, agregat: u }))}
                />
              </div>
              {!personnelle && (
                <div className="space-y-1">
                  <h3 className="typo-section-title">Par conseiller, mois en cours</h3>
                  <LignesRepartition
                    lignes={data.par_conseiller.map((c) => ({
                      cle: c.utilisateur_id ?? "aucun",
                      libelle: c.utilisateur_id ? nomComplet(c.prenom, c.nom) : "Non attribué",
                      agregat: c,
                    }))}
                  />
                </div>
              )}
            </div>

            <p className="typo-caption">
              Estimation d'après les tarifs publics Mistral au {dateCourte(data.tarifs_du)} ; la
              facture Mistral fait foi.
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
