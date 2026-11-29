/**
 * LE BLOC RETRAITE DE L'ÉTIQUETTE REVENUS. Une ligne par personne : l'âge de
 * départ envisagé et la pension estimée, renseignés ensemble d'après Info
 * Retraite ; dessous, les revenus du foyer à la retraite
 * (`RevenusALaRetraite`).
 *
 * « Retraite » est un titre de bloc (une carte, comme « Revenus »), pas un
 * petit libellé au bas de la carte des revenus. Un seul en-tête de
 * colonnes (« Âge de départ » · « Pension de retraite (€/mois) ») plutôt que
 * deux libellés redits au-dessus de chaque ligne ; prénoms, champs et en-têtes
 * sur la même grille (`GRILLE_RETRAITE`). « Facultatif » reste dans la case
 * de la pension, à la taille de son unité « €/mois ».
 *
 * Ce ne sont pas des revenus : aucun total. Qui écrit chaque ligne (la fiche,
 * ou la ligne propre d'un conjoint en foyer, `RetraiteMembre`) se décide
 * dehors ; ce bloc les place.
 */
import { useState, type ReactNode } from "react";
import { Hourglass } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import ChampMontant from "@/components/commun/ChampMontant";
import { STYLE_ENTETE } from "@/components/crm/LigneResume";
import { annuelDepuisMensuel, mensuelAffiche } from "@/lib/pension-mensuelle";

/** Les deux clés de la retraite envisagée, rangées sur la personne. */
export type PatchRetraite = Partial<Record<"ageDepartRetraite" | "pensionRetraiteEstimee", string>>;

/** La grille commune de l'en-tête et des lignes (prénom, âge de
 *  départ, pension, indicateur d'enregistrement d'un conjoint en foyer).
 *  Sous `sm`, la colonne du prénom tomberait à 8 px (« J », « S ») ; deux
 *  colonnes, l'âge et la pension, le prénom sur sa
 *  propre ligne au-dessus (`PRENOM_RETRAITE`), l'indicateur dessous. L'en-tête
 *  n'a pas de case pour le prénom à cette largeur (`CASE_PRENOM`). */
export const GRILLE_RETRAITE =
  "grid grid-cols-[5rem_minmax(0,1fr)] sm:grid-cols-[minmax(0,10rem)_6rem_12rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1 sm:gap-x-4 sm:gap-y-0";
/** Le prénom : toute la ligne sous `sm`, sa colonne au-delà. */
const PRENOM_RETRAITE = "col-span-2 truncate text-sm font-medium sm:col-span-1";
/** Les cases de l'en-tête qui n'ont pas de colonne sous `sm` (prénom, indicateur). */
const CASE_PRENOM = "hidden sm:block";

/** La pension se saisit en €/mois, stockée en €/an (aucune réécriture de la
 *  base). La case garde la
 *  frappe telle quelle (« 1300, » pendant qu'on tape les centimes) et ne relit
 *  l'annuel que s'il change ailleurs (autre poste, ligne du conjoint). */
function ChampPensionMensuelle({ libelle, annuel, surModifier }: {
  libelle: string; annuel: string; surModifier: (annuel: string) => void;
}) {
  const [saisie, setSaisie] = useState(() => mensuelAffiche(annuel));
  const [emis, setEmis] = useState(annuel);
  if (annuel !== emis) {
    setEmis(annuel);
    setSaisie(mensuelAffiche(annuel));
  }
  return (
    <ChampMontant
      aria-label={`Pension de retraite estimée de ${libelle}`}
      /* « Facultatif » à la taille de « €/mois » (12 px). */
      className="h-9 w-44 text-sm placeholder:text-xs" placeholder="Facultatif" unite="€/mois"
      value={saisie}
      onChange={(mensuel) => {
        const nouvel = annuelDepuisMensuel(mensuel);
        setSaisie(mensuel);
        setEmis(nouvel);
        surModifier(nouvel);
      }}
    />
  );
}

/** Une personne, une ligne : son prénom, son âge de départ, sa pension en
 *  €/mois (stockée en €/an). Les libellés sont dans l'en-tête du bloc ; le nom
 *  accessible de chaque case les reprend, avec le prénom. */
export function LigneRetraite({ libelle, ageDepart, pension, surModifier, enregistrement }: {
  libelle: string;
  ageDepart: string;
  /** Stockée en €/an (`pensionRetraiteEstimee`), affichée en €/mois. */
  pension: string;
  surModifier: (patch: PatchRetraite) => void;
  /** L'indicateur d'un enregistrement propre à la ligne (conjoint en foyer). */
  enregistrement?: ReactNode;
}) {
  return (
    <div className={GRILLE_RETRAITE} data-testid="retraite-de-la-personne">
      <span className={PRENOM_RETRAITE} title={libelle}>{libelle}</span>
      <Input
        aria-label={`Âge de départ à la retraite de ${libelle}`}
        className="h-9 w-20 text-sm" inputMode="numeric"
        value={ageDepart}
        onChange={(e) => surModifier({ ageDepartRetraite: e.target.value.replace(/\D/g, "") })}
      />
      <ChampPensionMensuelle
        libelle={libelle} annuel={pension}
        surModifier={(annuel) => surModifier({ pensionRetraiteEstimee: annuel })}
      />
      <div className="col-span-2 flex min-w-0 items-center empty:hidden sm:col-span-1 sm:empty:block">{enregistrement}</div>
    </div>
  );
}

/** La carte « Retraite » : l'en-tête des colonnes, une ligne par personne
 *  (`children`, des `LigneRetraite`), puis les revenus à la retraite. */
export function BlocRetraite({ children, synthese }: { children: ReactNode; synthese?: ReactNode }) {
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <Hourglass className="h-4 w-4 text-accent" />
          Retraite
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4" data-testid="retraites">
        <div className="space-y-2">
          <div aria-hidden className={`${GRILLE_RETRAITE} ${STYLE_ENTETE}`} data-testid="entete-retraite">
            <span className={CASE_PRENOM} />
            <span className="whitespace-nowrap">Âge de départ</span>
            <span className="whitespace-nowrap">Pension de retraite (€/mois)</span>
            <span className={CASE_PRENOM} />
          </div>
          {children}
        </div>
        {synthese}
      </CardContent>
    </Card>
  );
}
