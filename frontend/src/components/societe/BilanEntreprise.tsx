/**
 * BILAN ENTREPRISE : les quatre exercices, puis les blocs 04 (trésorerie) et
 * 05 (dettes) du PDF. Les trois se saisissent ici.
 *
 * Sorti de `FicheSociete.tsx` avec la découpe en onglets. Le tableau des
 * exercices vient du bloc 02 : il parle des mêmes chiffres que la
 * trésorerie et les dettes, et les trois se lisent ensemble (les exercices
 * lus depuis l'audit, puis la trésorerie et les dettes).
 *
 * Le détail complet se saisit ici, dans `ExercicesSociete`, qui écrit la
 * fiche du DIRIGEANT. Pas de copie sur la morale, donc, et une seule
 * vérité.
 */
import { useRef } from "react";
import { Landmark, Plus, Scale } from "lucide-react";

import { Button } from "@/components/ui/button";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import ChampMontant from "@/components/commun/ChampMontant";
import { BandeauAnnulation, useAnnulation } from "@/components/commun/Annulation";
import { euros } from "@/lib/formats";

import { RANG_DERNIER_EXERCICE_CLOS } from "@/lib/exercices-societe";

import { Champ, Rangee } from "./champs";
import { ExercicesSociete, type ProprietesExercices } from "./ExercicesSociete";
import {
  CONCOURS_DETTE, HORIZONS_EXCEDENT, SUPPORTS_TRESORERIE, detteVierge,
  parseNum, supportVierge, type LigneDette, type LigneTresorerie,
  type ProprietesCarte,
} from "./donnees";

/** La somme des lignes se dit sous le total saisi seulement si elle apporte
 *  quelque chose : des lignes chiffrées, et un total vide ou différent. */
function sommeQuiDiffere(saisi: string, somme: number): boolean {
  if (somme === 0) return false;
  return saisi.trim() === "" || parseNum(saisi) !== somme;
}

/** Les trois parties du bilan entreprise, en onglets : la situation
 *  financière (les exercices), les
 *  actifs (la trésorerie), les passifs (les dettes). Sans `partie`, les trois
 *  se rendent à la suite, comme avant. */
export type PartieBilan = "situation" | "actifs" | "passifs";

export function BilanEntreprise({ donnees, poser, exercices, partie }: ProprietesCarte & {
  partie?: PartieBilan;
  /* Absent quand la société n'est née d'aucune ligne d'audit : il n'y a
     alors nulle part où ranger un exercice, et une carte de saisie sans
     destination vaut moins que pas de carte. */
  exercices?: ProprietesExercices;
}) {
  /* LES SUPPORTS S'AJOUTENT UN PAR UN,
     comme les placements du bilan personnel. La grille des sept supports du
     PDF, affichée d'avance, laisserait des trous à l'écran et des lignes
     vides dans tout document qui la reprendrait, export PDF compris. Seules les
     lignes posées existent : rien n'est complété depuis un référentiel. */
  /* LA CORBEILLE SE RATTRAPE : la ligne retirée
     reste offerte huit secondes, et revient à son rang dans la liste
     COURANTE (`courant`), pas dans celle du clic : une saisie faite entre
     les deux n'est pas écrasée. */
  const courant = useRef(donnees);
  courant.current = donnees;
  const annulation = useAnnulation();
  const { proposer } = annulation;
  const tresorerie = donnees.tresorerie;
  const poserSupport = (i: number, champ: keyof LigneTresorerie, valeur: string) =>
    poser("tresorerie", tresorerie.map((l, r) => r === i ? { ...l, [champ]: valeur } : l));
  const ajouterSupport = () => poser("tresorerie", [...tresorerie, supportVierge()]);
  const retirerSupport = (i: number) => {
    const partante = tresorerie[i];
    poser("tresorerie", tresorerie.filter((_, r) => r !== i));
    proposer("tresorerie", "Support supprimé.", () => {
      const liste = courant.current.tresorerie;
      poser("tresorerie", [...liste.slice(0, i), partante, ...liste.slice(i)]);
    });
  };
  /* LES DETTES AUSSI S'AJOUTENT UNE PAR UNE, avec un « + », comme la
     trésorerie. La grille des neuf concours du PDF en entier ferait
     quarante-cinq cases vides pour un dirigeant qui a un emprunt et un
     crédit-bail. Même
     patron, même raison que le bloc 04 juste au-dessus. */
  const dettes = donnees.dettes;
  const poserDette = (i: number, champ: keyof LigneDette, valeur: string) =>
    poser("dettes", dettes.map((l, r) => r === i ? { ...l, [champ]: valeur } : l));
  const ajouterDette = () => poser("dettes", [...dettes, detteVierge()]);
  const retirerDette = (i: number) => {
    const partante = dettes[i];
    poser("dettes", dettes.filter((_, r) => r !== i));
    proposer("dettes", "Dette supprimée.", () => {
      const liste = courant.current.dettes;
      poser("dettes", [...liste.slice(0, i), partante, ...liste.slice(i)]);
    });
  };
  const totalTresorerie = tresorerie.reduce((t, l) => t + parseNum(l.montant), 0);
  const totalCrd = dettes.reduce((t, l) => t + parseNum(l.crd), 0);
  /* CE QUE LE MATELAS DE SÉCURITÉ DIT DE L'EXCÉDENT. Le matelas est le
     chiffre qui fait l'opération : retranché
     de la trésorerie, il donne ce qu'il y a à placer. L'excédent, lui, se
     saisit à la main (le document le demande ainsi, case libre du bloc 04) :
     on ne le CALCULE donc pas, on montre seulement la soustraction sous la
     case, quand les deux chiffres existent. Le conseiller garde la main -
     une trésorerie saisie à une date, un matelas décidé à une autre, et
     l'excédent réellement plaçable n'est pas toujours la différence. */
  const matelas = exercices?.valeurs[RANG_DERNIER_EXERCICE_CLOS].matelasSecurite ?? "";
  const excedentDeduit = donnees.tresorerieTotale.trim() && matelas.trim()
    ? parseNum(donnees.tresorerieTotale) - parseNum(matelas)
    : null;

  return (
    <>
      {/* ── LES QUATRE EXERCICES, saisis ici ───────────────────────────── */}
      {(partie === undefined || partie === "situation") && exercices && <ExercicesSociete {...exercices} />}

      {/* ── 04 TRÉSORERIE ─────────────────────────────────────────────── */}
      {(partie === undefined || partie === "actifs") && (
        <Card className="marque-card">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-3">
              <CardTitle className="typo-card-title flex items-center gap-2">
                <Landmark className="h-4 w-4 text-accent" />Trésorerie et capacité de placement
              </CardTitle>
              {/* LE VERBE NU : relevé à l'écran, le bouton est sur
                  la ligne du titre « Trésorerie et capacité de placement »
                  (bouton 213-241 px, titre 216-238 px), qui porte déjà
                  l'objet ; « un support » le répétait. Même forme que
                  « Ajouter » du bloc Enfants, et que « Patrimoine financier »
                  sur la fiche client, dont le bouton disait « un placement ». */}
              {/* UN SEUL TOTAL : la somme des supports en en-tête doublerait
                  le champ « Trésorerie
                  totale » juste dessous. Le champ reste (un total se connaît
                  sans le détail, la lecture des rendez-vous l'écrit, le
                  constat 10 du foyer le lit en premier) ; la somme se dit sous
                  lui, seulement quand elle en diffère. */}
              <Button size="sm" variant="outline" className="h-7 shrink-0 text-xs" onClick={ajouterSupport}>
                <Plus className="h-3.5 w-3.5 mr-1" />Ajouter
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <BandeauAnnulation annulation={annulation} zone="tresorerie" />
            {tresorerie.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Aucun support.
              </p>
            ) : (
            /* `table-fixed` : sans lui, `min-w-[42rem]` ne
               servait à rien. Un `<input>` a une largeur naturelle d'environ
               180 px imposée par le navigateur, que `w-full` ne réduit pas
               dans un tableau en disposition automatique : cinq colonnes de
               saisie réclamaient donc près de 1 100 px, et le tableau partait
               en défilement horizontal quelle que soit la place disponible.
               En disposition fixe, les colonnes se partagent la largeur du
               tableau et les champs suivent. Le `min-w` redevient ce qu'il
               prétend être : un plancher, pas une conséquence. */
            <div className="overflow-x-auto">
              <table className="w-full table-fixed min-w-[42rem] text-sm">
                <thead>
                  <tr className="text-xs font-medium text-muted-foreground">
                    <th className="w-56 pb-2 text-left">Support</th>
                    <th className="pb-2 text-left">Établissement</th>
                    <th className="pb-2 pr-2 text-right">Montant</th>
                    <th className="pb-2 text-left">Rendement</th>
                    <th className="pb-2 text-left">Échéance / liquidité</th>
                    <th className="w-10 pb-2" />
                  </tr>
                </thead>
                <tbody>
                  {/* Clé = rang, pas support : deux comptes à terme dans deux
                      banques sont deux lignes légitimes. */}
                  {tresorerie.map((ligne, i) => {
                    const nom = ligne.support || `Support ${i + 1}`;
                    return (
                    <tr key={i} data-ligne>
                      <td className="py-1 pr-2">
                        <Select value={ligne.support} onValueChange={(v) => poserSupport(i, "support", v)}>
                          <SelectTrigger aria-label={`Support ${i + 1}`} className="h-8 text-xs"><SelectValue /></SelectTrigger>
                          <SelectContent>
                            {SUPPORTS_TRESORERIE.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}
                          </SelectContent>
                        </Select>
                      </td>
                      <td className="py-1 pr-2"><Input aria-label={`Établissement ${nom}`} value={ligne.etablissement} onChange={(e) => poserSupport(i, "etablissement", e.target.value)} className="h-8" /></td>
                      <td className="py-1 pr-2"><ChampMontant aria-label={`Montant ${nom}`} value={ligne.montant} onChange={(m) => poserSupport(i, "montant", m)} placeholder="€" className="h-8" /></td>
                      <td className="py-1 pr-2"><Input aria-label={`Rendement ${nom}`} value={ligne.rendement} onChange={(e) => poserSupport(i, "rendement", e.target.value)} className="h-8" /></td>
                      <td className="py-1 pr-2"><Input aria-label={`Échéance ${nom}`} value={ligne.echeance} onChange={(e) => poserSupport(i, "echeance", e.target.value)} className="h-8" /></td>
                      <td className="py-1">
                        <CorbeilleConfirmee libelle={`Supprimer le support ${nom}`} question="Supprimer ce support ?" replier surConfirmer={() => retirerSupport(i)} />
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            )}
            <Rangee>
              <div className="space-y-1">
                <Champ label="Trésorerie totale"><ChampMontant value={donnees.tresorerieTotale} onChange={(m) => poser("tresorerieTotale", m)} placeholder="€" className="h-9" /></Champ>
                {sommeQuiDiffere(donnees.tresorerieTotale, totalTresorerie) && (
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    Somme des supports : {euros(totalTresorerie)}
                  </p>
                )}
              </div>
              <div className="space-y-1">
                <Champ label="Excédent à réorienter"><ChampMontant value={donnees.excedentAReorienter} onChange={(m) => poser("excedentAReorienter", m)} placeholder="€" className="h-9" /></Champ>
                {excedentDeduit !== null && (
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    {excedentDeduit > 0
                      ? `Déduit : ${euros(excedentDeduit)}`
                      : "Déduit : aucun excédent"}
                  </p>
                )}
              </div>
              <Champ label="Horizon de disponibilité de l'excédent">
                <Select value={donnees.horizonExcedent} onValueChange={(v) => poser("horizonExcedent", v)}>
                  <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {HORIZONS_EXCEDENT.map((h) => <SelectItem key={h} value={h}>{h}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Champ>
            </Rangee>
          </CardContent>
        </Card>
      )}

      {/* ── 05 DETTES ─────────────────────────────────────────────────── */}
      {(partie === undefined || partie === "passifs") && (
        <Card className="marque-card">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-3">
              <CardTitle className="typo-card-title flex items-center gap-2">
                <Scale className="h-4 w-4 text-accent" />Dettes financières et engagements
              </CardTitle>
              {/* LE VERBE NU, même relevé : le bouton est sur la
                  ligne du titre « Dettes financières et engagements » (bouton
                  405-433 px, titre 408-430 px), qui NOMME l'objet mot pour
                  mot. */}
              {/* Un seul total, même règle que la trésorerie. */}
              <Button size="sm" variant="outline" className="h-7 shrink-0 text-xs" onClick={ajouterDette}>
                <Plus className="h-3.5 w-3.5 mr-1" />Ajouter
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <BandeauAnnulation annulation={annulation} zone="dettes" />
            {dettes.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Aucune dette.
              </p>
            ) : (
            /* Disposition fixe, même motif que la trésorerie ci-dessus. */
            <div className="overflow-x-auto">
              <table className="w-full table-fixed min-w-[48rem] text-sm">
                <thead>
                  <tr className="text-xs font-medium text-muted-foreground">
                    <th className="w-52 pb-2 text-left">Concours</th>
                    <th className="pb-2 text-left">Établissement</th>
                    <th className="pb-2 pr-2 text-right">CRD</th>
                    <th className="pb-2 text-left">Taux</th>
                    <th className="pb-2 text-left">Échéance finale</th>
                    <th className="pb-2 pr-2 text-right">Mensualité</th>
                    <th className="w-10 pb-2" />
                  </tr>
                </thead>
                <tbody>
                  {/* Clé = rang, pas concours : deux emprunts dans deux banques
                      sont deux lignes légitimes. */}
                  {dettes.map((ligne, i) => {
                    const nom = ligne.concours || `Dette ${i + 1}`;
                    return (
                    <tr key={i} data-ligne>
                      <td className="py-1 pr-2">
                        <Select value={ligne.concours} onValueChange={(v) => poserDette(i, "concours", v)}>
                          <SelectTrigger aria-label={`Concours ${i + 1}`} className="h-8 text-xs"><SelectValue /></SelectTrigger>
                          <SelectContent>
                            {CONCOURS_DETTE.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
                          </SelectContent>
                        </Select>
                      </td>
                      <td className="py-1 pr-2"><Input aria-label={`Établissement ${nom}`} value={ligne.etablissement} onChange={(e) => poserDette(i, "etablissement", e.target.value)} className="h-8" /></td>
                      <td className="py-1 pr-2"><ChampMontant aria-label={`CRD ${nom}`} value={ligne.crd} onChange={(m) => poserDette(i, "crd", m)} placeholder="€" className="h-8" /></td>
                      <td className="py-1 pr-2"><Input aria-label={`Taux ${nom}`} value={ligne.taux} onChange={(e) => poserDette(i, "taux", e.target.value)} className="h-8" /></td>
                      <td className="py-1 pr-2"><Input aria-label={`Échéance ${nom}`} value={ligne.echeance} onChange={(e) => poserDette(i, "echeance", e.target.value)} className="h-8" /></td>
                      <td className="py-1 pr-2"><ChampMontant aria-label={`Mensualité ${nom}`} value={ligne.mensualite} onChange={(m) => poserDette(i, "mensualite", m)} placeholder="€" className="h-8" /></td>
                      <td className="py-1">
                        <CorbeilleConfirmee libelle={`Supprimer la dette ${nom}`} question="Supprimer cette dette ?" replier surConfirmer={() => retirerDette(i)} />
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            )}
            <Rangee>
              <div className="space-y-1">
                <Champ label="Total dettes financières"><ChampMontant value={donnees.totalDettes} onChange={(m) => poser("totalDettes", m)} placeholder="€" className="h-9" /></Champ>
                {sommeQuiDiffere(donnees.totalDettes, totalCrd) && (
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    Somme des CRD : {euros(totalCrd)}
                  </p>
                )}
              </div>
            </Rangee>
            <Champ label="Commentaire">
              <Textarea value={donnees.commentaireDettes} onChange={(e) => poser("commentaireDettes", e.target.value)} rows={2} className="text-sm" />
            </Champ>
          </CardContent>
        </Card>
      )}
    </>
  );
}
