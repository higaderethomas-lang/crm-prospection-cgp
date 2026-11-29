/**
 * LE TABLEAU DES OBJECTIFS : une ligne par objectif, son horizon, son montant.
 *
 * UN SEUL composant pour les trois écrans qui en portent un - l'onglet
 * Objectifs de la fiche, l'atelier du bilan, les objectifs de l'opération
 * d'une société - parce que la structure est la même des deux côtés :
 * horizon et placement, pour le particulier comme pour la société. Trois copies auraient divergé à la première correction.
 *
 * L'ERGONOMIE EST CELLE DES SUPPORTS DE LA FICHE SOCIÉTÉ :
 * aucune ligne d'avance, un bouton « Ajouter un objectif », une corbeille par
 * ligne. Une grille de cases affichée d'avance laisse des trous à l'écran et
 * des lignes vides dans les documents qui la reprennent.
 *
 * LES LIBELLÉS SONT PROPOSÉS, PAS IMPOSÉS : la liste donne des idées au CGP
 * en rendez-vous, et « Autre » en fin de menu ouvre une case libre vierge
 * Rien n'est filtré contre un référentiel à l'enregistrement (libellés
 * libres).
 */
import { useEffect, useState } from "react";
import { GripVertical, List } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Note } from "@/components/commun/Note";
import { EtatVide } from "@/components/commun/EtatVide";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import ChampMontant from "@/components/commun/ChampMontant";
import {
  HORIZONS_OBJECTIF, OBJECTIF_AUTRE, OBJECTIFS_AVEC_PRECISION, OBJECTIFS_MONTANT_MENSUEL, deplacerObjectif,
  montantEnvisageAffiche, type LigneObjectif,
} from "@/lib/objectifs";

/** Les trois horizons, plus celui que la ligne porte s'il n'en fait pas
 *  partie (valeur reprise d'une ancienne saisie libre). */
function horizonsAvec(horizon: string): string[] {
  const options: string[] = [...HORIZONS_OBJECTIF];
  if (horizon.trim() !== "" && !options.includes(horizon)) options.unshift(horizon);
  return options;
}

export function TableauObjectifs({
  lignes, onChange, propositions, sansMontant = false,
}: {
  lignes: LigneObjectif[];
  onChange: (lignes: LigneObjectif[]) => void;
  /** Les libellés proposés dans le menu, dans l'ordre de l'écran. */
  propositions: readonly string[];
  /** L'étiquette Objectifs de la fiche s'en tient
   *  à priorité, objectif, horizon. Le montant déjà saisi reste stocké. */
  sansMontant?: boolean;
}) {
  const poser = (i: number, champ: keyof LigneObjectif, valeur: string) =>
    onChange(lignes.map((l, r) => (r === i ? { ...l, [champ]: valeur } : l)));
  /* « Autre » ouvre une case vierge. Tant qu'elle est vide, rien dans
     la ligne ne la distingue d'une ligne neuve : l'écran s'en souvient ici. */
  const [libresVierges, setLibresVierges] = useState<ReadonlySet<string>>(new Set());
  const choisir = (i: number, libelle: string) => {
    const ligne = lignes[i];
    if (libelle === OBJECTIF_AUTRE) setLibresVierges((ids) => new Set(ids).add(ligne.id));
    /* La précision décrit SON objectif ; elle part quand il change
       (« Achat RP à Tours » n'a rien à faire sous « Financer un projet »). */
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const { precision, ...reste } = ligne;
    const suite = libelle === ligne.libelle ? ligne : reste;
    onChange(lignes.map((l, r) => (r === i ? { ...suite, libelle: libelle === OBJECTIF_AUTRE ? "" : libelle } : l)));
  };
  const revenirALaListe = (i: number) => {
    setLibresVierges((ids) => { const suite = new Set(ids); suite.delete(lignes[i].id); return suite; });
    poser(i, "libelle", "");
  };
  const retirer = (i: number) => onChange(lignes.filter((_, r) => r !== i));
  /* L'ordre des lignes est l'ordre de priorité. Glisser-déposer par la poignée seulement, plus de flèches ;
     le numéro suit le rang. Seule la ligne saisie par sa poignée se glisse :
     une ligne entière `draggable` gênerait la sélection dans ses champs. */
  const [poignee, setPoignee] = useState<number | null>(null);
  const [enCours, setEnCours] = useState<number | null>(null);
  /* Poignée saisie puis relâchée sans glisser, où que ce soit : la ligne
     redevient fixe. */
  useEffect(() => {
    if (poignee === null) return;
    const relacher = () => setPoignee(null);
    window.addEventListener("pointerup", relacher);
    return () => window.removeEventListener("pointerup", relacher);
  }, [poignee]);
  const deplacer = (de: number, vers: number) => onChange(deplacerObjectif(lignes, de, vers));

  return (
    <div className="space-y-3">
      {/* « AJOUTER » EST À L'APPELANT, dans l'en-tête de sa carte ou de son
          bloc. Les trois écrans disent
          maintenant le même bouton, au même endroit, et le même vide. */}
      {lignes.length === 0 ? (
        /* L'état vide commun, qui dit quoi faire. */
        <EtatVide texte="Aucun objectif." consigne="Ajoutez ceux du client, avec leur horizon." />
      ) : (
      /* `table-fixed`, même motif que les supports de la fiche société : un
         `<input>` a une largeur naturelle que `w-full` ne réduit pas en
         disposition automatique, et le tableau partirait en défilement
         horizontal quelle que soit la place disponible.

         `px-1 -mx-1` (même motif que la fiche du lead) : l'anneau de focus
         déborde de 4 px du champ, et la première colonne commence au bord
         du conteneur de défilement, qui rogne ce qui dépasse. Le trait
         GAUCHE de l'encadré doré était coupé - l'encadré paraissait ouvert.
         La marge négative rend la place sans déplacer le tableau d'un pixel. */
      <div className="overflow-x-auto px-1 -mx-1">
        <table className="w-full table-fixed min-w-[36rem] text-sm">
          <thead>
            <tr className="text-xs font-medium text-muted-foreground">
              <th className="w-16 pb-2 text-left"><Note texte="L'ordre des lignes est l'ordre de priorité : glisser une ligne par sa poignée pour la déplacer."><span tabIndex={0}>Priorité</span></Note></th>
              <th className="pb-2 text-left">Objectif</th>
              <th className="w-48 pb-2 text-left">Horizon de placement</th>
              {!sansMontant && <th className="w-36 pb-2 text-left">Montant envisagé</th>}
              <th className="w-10 pb-2" />
            </tr>
          </thead>
          <tbody>
            {/* Clé = rang, pas libellé : deux lignes vides fraîchement
                ajoutées sont deux lignes légitimes. */}
            {lignes.map((ligne, i) => {
              const nom = ligne.libelle || `Objectif ${i + 1}`;
              /* Le nom dans une phrase : une
                 ligne neuve s'annonçait « Horizon de Objectif 1 ». */
              const designation = ligne.libelle || `l'objectif ${i + 1}`;
              /* LE MENU OU LA CASE LIBRE, jamais les deux : un libellé hors
                 liste ne peut pas s'afficher dans un Select (Radix ne rend
                 rien d'une valeur qu'il ne connaît pas), et c'est aussi ce
                 qu'on veut - « Autre » ouvre la case, vierge. Le
                 bouton à côté rend la liste, sans quoi une saisie libre
                 serait un cul-de-sac. */
              const libreVierge = ligne.libelle === "" && libresVierges.has(ligne.id);
              const libre = libreVierge || (ligne.libelle !== "" && !propositions.includes(ligne.libelle));
              return (
                <tr
                  /* L'identifiant, pas le rang : une ligne déplacée garde ses
                     champs (et ne reprend pas le focus à son nouveau rang). */
                  key={ligne.id || i}
                  draggable={poignee === i}
                  onDragStart={(e) => {
                    /* Un texte glissé depuis un champ remonte jusqu'ici : seul
                       un départ par la poignée déplace la ligne. */
                    if (poignee !== i) { e.preventDefault(); return; }
                    setEnCours(i);
                  }}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => { if (enCours !== null) deplacer(enCours, i); setEnCours(null); }}
                  onDragEnd={() => { setEnCours(null); setPoignee(null); }}
                  className={enCours === i ? "opacity-50" : ""}
                >
                  <td className="py-1 pr-2 align-top">
                    <div className="flex h-8 items-center gap-1 text-muted-foreground">
                      <span
                        className="cursor-grab touch-none active:cursor-grabbing" title="Glisser pour changer la priorité"
                        data-testid={`poignee-${i + 1}`}
                        onPointerDown={() => setPoignee(i)}
                      >
                        <GripVertical className="h-4 w-4" aria-hidden />
                      </span>
                      <span className="w-4 text-xs tabular-nums" data-testid={`priorite-${i + 1}`}>{i + 1}</span>
                    </div>
                  </td>
                  <td className="space-y-1 py-1 pr-2">
                    {libre ? (
                      <div className="flex items-center gap-1">
                        <Input
                          aria-label={`Objectif ${i + 1}`}
                          value={ligne.libelle}
                          onChange={(e) => {
                            /* Vidée pour être réécrite, la case reste une case. */
                            if (e.target.value === "") setLibresVierges((ids) => new Set(ids).add(ligne.id));
                            poser(i, "libelle", e.target.value);
                          }}
                          autoFocus={libreVierge}
                          className="h-8"
                        />
                        <Button
                          size="icon" variant="ghost" className="h-8 w-8 shrink-0"
                          aria-label={`Choisir ${nom} dans la liste`}
                          onClick={() => revenirALaListe(i)}
                        >
                          <List className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    ) : (
                      <Select value={ligne.libelle} onValueChange={(v) => choisir(i, v)}>
                        <SelectTrigger aria-label={`Objectif ${i + 1}`} className="h-8 text-xs">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {propositions.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
                          <SelectItem value={OBJECTIF_AUTRE}>{OBJECTIF_AUTRE}</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                    {/* Une ligne libre et facultative
                        sous l'objectif, pour les deux qui appellent un détail. */}
                    {OBJECTIFS_AVEC_PRECISION.has(ligne.libelle) && (
                      <Input
                        aria-label={`Précision de ${designation}`}
                        value={ligne.precision ?? ""}
                        onChange={(e) => poser(i, "precision", e.target.value)}
                        placeholder="Précision (facultatif)"
                        className="h-8 text-xs"
                      />
                    )}
                  </td>
                  <td className="py-1 pr-2 align-top">
                    {/* L'HORIZON STOCKÉ FIGURE TOUJOURS AU MENU, même hors
                        liste. La fiche société saisissait son horizon en
                        TEXTE LIBRE :
                        un « 10 ans » repris ne correspond à aucune des trois
                        options, et Radix ne rend rien d'une valeur qu'il ne
                        connaît pas - la case aurait paru vide alors que la
                        valeur est là, et la première correction l'aurait
                        écrasée sans que personne la voie. */}
                    <Select value={ligne.horizon} onValueChange={(v) => poser(i, "horizon", v)}>
                      <SelectTrigger aria-label={`Horizon de ${designation}`} className="h-8 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {horizonsAvec(ligne.horizon).map((h) => <SelectItem key={h} value={h}>{h}</SelectItem>)}
                      </SelectContent>
                    </Select>
                  </td>
                  {!sansMontant && <td className="py-1 pr-2 align-top">
                    {/* Seulement quand un chiffre sert l'allocation ; en
                        €/mois pour un revenu complémentaire (retraite). */}
                    {montantEnvisageAffiche(ligne) && (OBJECTIFS_MONTANT_MENSUEL.has(ligne.libelle) ? (
                      <ChampMontant
                        aria-label={`Revenu complémentaire visé (€/mois) pour ${designation}`}
                        value={ligne.montant}
                        onChange={(m) => poser(i, "montant", m.replace("-", ""))}
                        unite="€/mois"
                        className="h-8"
                      />
                    ) : (
                      <ChampMontant
                        aria-label={`Montant envisagé pour ${designation}`}
                        value={ligne.montant}
                        // Sans signe : un objectif négatif
                        // s'imprimait « −20 000 € » sur le bilan signé.
                        onChange={(m) => poser(i, "montant", m.replace("-", ""))}
                        placeholder="€"
                        className="h-8"
                      />
                    ))}
                  </td>}
                  <td className="py-1 align-top">
                    {/* Corbeille grise, confirmée comme celle des actifs. */}
                    <CorbeilleConfirmee
                      libelle={`Supprimer l'objectif ${ligne.libelle || i + 1}`}
                      question="Supprimer cet objectif ?"
                      surConfirmer={() => retirer(i)}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      )}
    </div>
  );
}
