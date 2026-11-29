/**
 * Le tableau de synthèse des sociétés, sous le schéma : ce que le dirigeant
 * détient, et d'où il se rémunère.
 *
 * Généré automatiquement dès qu'il y a plusieurs sociétés. Le CGP
 * cartographie d'abord toutes les sociétés et le schéma, puis pose une
 * seule question : d'où le dirigeant se rémunère. Reposer la question à
 * chaque société casserait le rythme du rendez-vous.
 *
 * UN SEUL TABLEAU, ÉDITABLE LIGNE PAR LIGNE. Ses colonnes :
 * nom social (auto), forme juridique, détenue par, %, statut social, type de
 * revenu, montant. Les dividendes restent à côté : ils sont une ligne de
 * revenu du bilan (RCM), et sans colonne ils n'auraient plus nulle part où
 * se saisir. Le type de revenu, lui, ne se choisit pas : il se déduit du
 * statut (« facturation » fait du montant un montant facturé, TNS ou
 * assimilé salarié une rémunération).
 *
 * CE QUI S'ÉCRIT ICI S'ÉCRIT DANS LA SOCIÉTÉ, jamais dans une copie : la
 * ligne édite `societes[rang]` de la fiche, les mêmes clés que le formulaire
 * lisait avant (`statutSocialDirigeant`, `remunerationDirigeant`,
 * `dividendesPercus`). Ils ne remontent pas dans
 * les revenus du bilan : le CGP les saisit dans Revenus.
 *
 * Holding en première ligne, comme le PDF le demande, et la numérotation
 * suit cet ordre ; mais l'ÉCRITURE passe par le rang dans la liste saisie
 * (`ordreSyntheseRangs`), sinon corriger la première ligne corrigerait la
 * première société saisie et non la holding.
 */
import ChampMontant from "@/components/commun/ChampMontant";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { DetentionSociete } from "@/components/crm/DetentionSociete";
import { ChampFormeJuridique } from "@/components/societe/ChampFormeJuridique";
import {
  ordreSyntheseRangs, type RacineDetention,
} from "@/lib/groupe-societes";
import {
  STATUTS_SOCIAUX_DIRIGEANT, statutSocialCourt, typeDeRevenu,
  type SocietePro,
} from "@/pages/FicheClient";

export function SyntheseGroupeSocietes({
  societes, racineDe, onChange, remunerationSeule = false, sansMontants = false,
}: {
  societes: SocietePro[];
  /** QUI détient chaque société « en direct » : le membre que sa pastille
   *  désigne, ou le foyer (`racineDetention`, `pages/FicheClient`). C'est
   *  ce nom que porte le menu « En direct » de la ligne, faute de quoi on
   *  ne sait pas qui « direct » désigne sur une fiche à deux personnes.
   * */
  racineDe: (societe: SocietePro) => RacineDetention;
  /** La société corrigée, par son rang dans la liste SAISIE. */
  onChange: (rang: number, societe: SocietePro) => void;
  /** Dans « Revenus » : statut et montants seulement. La forme se lit sur le
   *  bilan société, la détention dans « Sociétés rattachées », et leurs
   *  colonnes coupaient le tableau à droite. */
  remunerationSeule?: boolean;
  /** Dans « Patrimoine professionnel » : sans les
   *  colonnes Montant et Dividendes : ils se saisissent dans Revenus,
   *  les reproposer ici en ferait une seconde saisie qui ne remonte nulle part.
   *  Les valeurs déjà stockées restent en base et au bilan imprimé. */
  sansMontants?: boolean;
}) {
  const rangs = ordreSyntheseRangs(societes);
  if (rangs.length === 0) return null;
  /* EN MOBILE, UNE CARTE PAR SOCIÉTÉ : à 390 px le tableau
     défilait de côté, et les montants n'étaient plus à l'écran. Réservé à
     « Revenus » : la synthèse complète garde son tableau. */
  const enCartes = remunerationSeule;
  const nomMobile = (nom: string) => enCartes && (
    <span aria-hidden className="typo-micro mb-0.5 block text-left sm:hidden">{nom}</span>
  );

  const poser = (rang: number, champ: keyof SocietePro, valeur: string) =>
    onChange(rang, { ...societes[rang], [champ]: valeur });

  return (
    <div className="space-y-2">
      {!remunerationSeule && <p className="typo-section-title">{sansMontants ? "Sociétés et statut" : "Sociétés et rémunération"}</p>}
      <div className={enCartes ? "sm:overflow-x-auto" : "overflow-x-auto"}>
        <table className={`w-full text-xs border-collapse ${enCartes ? "max-sm:block" : ""}`}>
          <thead className={enCartes ? "max-sm:hidden" : ""}>
            {/* LES INTITULÉS TIENNENT SUR UNE LIGNE (« Dividendes (€/ an) »
                ne se coupe pas en deux) :
                `whitespace-nowrap` sur la rangée d'en-tête. Le tableau
                défile déjà horizontalement (`overflow-x-auto`), un intitulé
                n'a donc jamais besoin de se replier pour tenir. */}
            <tr className="text-xs text-muted-foreground border-b [&>th]:whitespace-nowrap">
              <th className="text-left font-medium py-2 pr-2">Société</th>
              {/* PAS DE COLONNE NATURE : elle rappellerait en lecture seule
                  ce que la carte de la société porte déjà, et rendrait un
                  tiret sur
                  toutes les fiches où la nature n'est pas saisie - une
                  colonne de tirets dans un tableau à huit colonnes. La
                  nature reste saisie et lue dans la carte, et continue de
                  décider de l'ordre des lignes (holding en tête,
                  `ordreSyntheseRangs`). */}
              {!remunerationSeule && <th className="text-left font-medium py-2 pr-2">Forme</th>}
              {!remunerationSeule && <th className="text-left font-medium py-2 pr-2" colSpan={2}>Détenue par et %</th>}
              <th className="text-left font-medium py-2 pr-2">Statut social</th>
              <th className="text-left font-medium py-2 pr-2">Type de revenu</th>
              {!sansMontants && <th className="text-right font-medium py-2 pr-2">Montant (€/an)</th>}
              {!sansMontants && <th className="text-right font-medium py-2">Dividendes (€/an)</th>}
            </tr>
          </thead>
          <tbody className={enCartes ? "max-sm:block" : ""}>
            {rangs.map((rang, numero) => {
              const societe = societes[rang];
              const nom = societe.nom || `Société ${rang + 1}`;
              const statut = statutSocialCourt(societe.statutSocialDirigeant);
              const sansRevenu = statut === "Aucun";
              return (
                <tr key={societe.id ?? rang} className={`border-b last:border-0 align-top ${enCartes ? "max-sm:grid max-sm:grid-cols-2 max-sm:gap-x-3 max-sm:gap-y-2 max-sm:py-3" : ""}`}>
                  {/* La NUMÉROTATION est celle du PDF : « Société 2 » y
                      désigne la même entité qu'ici. */}
                  {/* LE NOM SUR UNE SEULE LIGNE. 7 rem couperaient
                      « Société sans nom » en
                      deux ; 12 rem tiennent le repli par défaut et les noms
                      courants, et un nom plus long se coupe encore plutôt
                      que d'élargir tout le tableau. L'absence de colonne
                      Nature paie cette largeur. */}
                  <td className={`py-2 pr-2 min-w-[12rem] ${enCartes ? "max-sm:col-span-2 max-sm:min-w-0 max-sm:p-0" : ""}`}>
                    <span className="text-muted-foreground">{numero + 1}.</span>{" "}
                    <span className="font-medium">{societe.nom || "Société sans nom"}</span>
                  </td>
                  {!remunerationSeule && (
                    <>
                  <td className="py-2 pr-2">
                    <ChampFormeJuridique
                      value={societe.forme}
                      onChange={(forme) => poser(rang, "forme", forme)}
                      nom={nom}
                      compact
                    />
                  </td>
                  <td className="py-2 pr-2" colSpan={2}>
                    <DetentionSociete
                      societes={societes}
                      rang={rang}
                      nomDirect={racineDe(societe).libelle}
                      onChange={(corrigee) => onChange(rang, corrigee)}
                      compact
                    />
                  </td>
                    </>
                  )}
                  <td className={`py-2 pr-2 ${enCartes ? "max-sm:p-0" : ""}`}>
                    {nomMobile("Statut social")}
                    {/* Une valeur longue ancienne se lit par
                        son début et se réécrit courte à la première
                        correction : le menu n'a que les quatre valeurs
                        courtes, et Radix n'afficherait rien d'une valeur
                        qu'il ne connaît pas. */}
                    <Select
                      value={statut}
                      onValueChange={(v) => poser(rang, "statutSocialDirigeant", v)}
                    >
                      <SelectTrigger className={`h-7 text-xs ${enCartes ? "w-full sm:w-[8.5rem]" : "w-[8.5rem]"}`} aria-label={`Statut social dans ${nom}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {STATUTS_SOCIAUX_DIRIGEANT.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}
                      </SelectContent>
                    </Select>
                  </td>
                  <td className={`py-2 pr-2 text-muted-foreground pt-3.5 ${enCartes ? "max-sm:p-0" : ""}`}>
                    {nomMobile("Type de revenu")}
                    {typeDeRevenu(societe.statutSocialDirigeant)}
                  </td>
                  {!sansMontants && (
                    <>
                  <td className={`py-2 pr-2 text-right ${enCartes ? "max-sm:p-0" : ""}`}>
                    {nomMobile("Montant (€/an)")}
                    {/* Sous « Aucun », la case se ferme : un montant sans
                        type de revenu n'irait nulle part dans le bilan. */}
                    <ChampMontant
                      value={sansRevenu ? "" : (societe.remunerationDirigeant ?? "")}
                      onChange={(m) => poser(rang, "remunerationDirigeant", m)}
                      placeholder="€"
                      disabled={sansRevenu}
                      aria-label={`Montant perçu de ${nom}`}
                      className={`h-7 text-right text-xs md:text-xs ${enCartes ? "w-full sm:w-24" : "w-24"}`}
                    />
                  </td>
                  <td className={`py-2 text-right ${enCartes ? "max-sm:p-0" : ""}`}>
                    {nomMobile("Dividendes (€/an)")}
                    <ChampMontant
                      value={societe.dividendesPercus ?? ""}
                      onChange={(m) => poser(rang, "dividendesPercus", m)}
                      placeholder="€"
                      aria-label={`Dividendes perçus de ${nom}`}
                      className={`h-7 text-right text-xs md:text-xs ${enCartes ? "w-full sm:w-24" : "w-24"}`}
                    />
                  </td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {/* PAS DE GLOSE (doctrine « pas de métacommentaire à l'écran ») : un
          paragraphe expliquerait ce que le tableau montre déjà. Le statut se
          saisit par société parce que
          la colonne est par société ; « Facturation » se lit dans le menu
          qui l'offre ; et le menu « En direct » de chaque ligne porte
          DÉJÀ le nom qu'il désigne (`racineDe`, passé à
          `DetentionSociete`), une phrase le répéterait sous une autre forme.
          Ce que le PDF de l'audit dit du volet retraite et prévoyance
          reste dans l'audit, pas sur cet écran. */}
    </div>
  );
}
