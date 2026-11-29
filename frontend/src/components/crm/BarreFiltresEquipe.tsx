/**
 * Barre de filtres d'équipe Responsable / Cabinet / Conseiller, branchée sur
 * les référentiels réels, partagée entre CRM.tsx et AnalyticsCRM.
 */
import { useEffect } from "react";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Building, UserCheck, Users } from "lucide-react";
import { nomComplet } from "@/lib/noms";
import type {
  ReferentielCabinet, ReferentielConseiller, ReferentielReseau,
} from "@/lib/api-types";

export function BarreFiltresEquipe({
  reseaux, cabinets, conseillers,
  reseauId, cabinetId, conseillerId,
  onReseauChange, onCabinetChange, onConseillerChange, compact = false,
}: {
  reseaux: ReferentielReseau[];
  cabinets: ReferentielCabinet[];
  conseillers: ReferentielConseiller[];
  reseauId: string;
  cabinetId: string;
  conseillerId: string;
  onReseauChange: (v: string) => void;
  onCabinetChange: (v: string) => void;
  onConseillerChange: (v: string) => void;
  /** Barre compacte : sélecteurs plus étroits (160 px), qui rétrécissent
   *  jusqu'à 120 px lisibles, jamais en dessous : au-delà, c'est la barre qui
   *  passe à la ligne. */
  compact?: boolean;
}) {
  /* Un réseau absent du référentiel sort de l'adresse, comme le cabinet
     ci-dessous : le lien `?reseau=` d'un autre réseau viderait le CRM d'un
     responsable qui n'a pas de sélecteur de réseau, donc rien pour voir ni
     retirer le filtre. Le serveur le refuse (404). Même précaution qu'en
     dessous : une
     liste pas encore arrivée ne juge rien. */
  const reseauHorsPerimetre = reseaux.length > 0
    && reseauId !== "all"
    && !reseaux.some(r => r.id === reseauId);
  useEffect(() => {
    if (reseauHorsPerimetre) onReseauChange("all");
  }, [reseauHorsPerimetre, onReseauChange]);
  const reseauEffectif = reseauHorsPerimetre ? "all" : reseauId;

  const cabinetsFiltres = reseauEffectif === "all" ? cabinets : cabinets.filter(c => c.reseau_id === reseauEffectif);

  /* UN FILTRE NE S'EFFACE QUE S'IL EST DEVENU IMPOSSIBLE.
   *
   * Choisir le cabinet d'un conseiller déjà choisi ne doit pas remettre le
   * conseiller à « Tous » : **restreindre le périmètre élargirait alors le
   * résultat**, ce qu'aucun utilisateur n'attend d'un filtre. Le seul cas
   * légitime - le choix devenu impossible - est couvert par un effet.
   *
   * La règle est la même aux deux étages, et elle tient en une
   * phrase : un sélecteur ne change QUE sa propre valeur, et un choix sort de
   * lui-même quand le périmètre ne le contient plus. Un conseiller qui
   * appartient au cabinet qu'on vient de choisir reste donc sélectionné.
   */
  /* ON NE JUGE PAS « IMPOSSIBLE » CONTRE UN REFERENTIEL VIDE.
   *
   * Le perimetre vit dans l'adresse : un rechargement pose le cabinet AVANT
   * que sa liste ne soit chargee. L'effet ci-dessous le trouverait absent -
   * de la liste vide - et effacerait un filtre parfaitement legitime, sous
   * les yeux du conseiller. Une liste qui
   * n'est pas encore arrivee ne dit pas qu'un choix est impossible, elle ne
   * dit rien du tout. */
  const referentielsCharges = cabinets.length > 0;

  const cabinetHorsPerimetre = referentielsCharges
    && cabinetId !== "all"
    && !cabinetsFiltres.some(c => c.id === cabinetId);
  useEffect(() => {
    if (cabinetHorsPerimetre) onCabinetChange("all");
  }, [cabinetHorsPerimetre, onCabinetChange]);

  /* Le cabinet SORTANT compte déjà pour « Tous » pendant le rendu qui précède
     sa remise à zéro : sans ça, le périmètre serait vide un instant, la liste
     des conseillers aussi, et le conseiller se ferait éjecter au passage alors
     que le réseau neuf le contient peut-être. */
  const cabinetEffectif = cabinetHorsPerimetre ? "all" : cabinetId;

  // Cascade réseau -> cabinet -> conseiller : la liste Conseiller se restreint
  // au périmètre sélectionné (cabinet choisi, sinon cabinets du réseau).
  const cabinetsPerimetre = cabinetEffectif === "all"
    ? cabinetsFiltres
    : cabinetsFiltres.filter(c => c.id === cabinetEffectif);
  const conseillersFiltres = reseauEffectif === "all" && cabinetEffectif === "all"
    ? conseillers
    : conseillers.filter(c => c.cabinet_ids.some(id => cabinetsPerimetre.some(cab => cab.id === id)));

  /* Meme precaution que pour le cabinet, sur la liste qui lui correspond. */
  const conseillerHorsPerimetre = conseillers.length > 0
    && conseillerId !== "all"
    && !conseillersFiltres.some(c => c.id === conseillerId);
  useEffect(() => {
    if (conseillerHorsPerimetre) onConseillerChange("all");
  }, [conseillerHorsPerimetre, onConseillerChange]);

  /* UN FILTRE À UNE SEULE VALEUR NE FILTRE RIEN : « Tous les réseaux » et
     « Tous les cabinets » n'offriraient qu'un choix à qui n'a qu'un cabinet.
     Exactement UNE valeur, et non « au plus une » : une liste vide est une
     liste pas encore arrivée (même précaution que plus haut), le sélecteur
     ne doit pas apparaître puis disparaître pour autant. */
  const reseauUnique = reseaux.length === 1;
  const cabinetUnique = cabinets.length === 1;

  const bloc = compact ? "flex min-w-[144px] max-w-[208px] flex-1 items-center gap-2" : "flex items-center gap-2";
  /* Texte sur une ligne (« Tous les conseil… »), pas coupé au mot (« Tous les… »). */
  const largeur = (normale: string) => (compact ? "w-full min-w-[120px] px-2.5 [&>span]:!block [&>span]:truncate" : normale);

  return (
    <div data-testid="filtres-equipe" className={compact ? "flex flex-1 items-center gap-2" : "flex items-center gap-3 flex-wrap"}>
      {!reseauUnique && <div className={bloc}>
        <Users className="h-4 w-4 shrink-0 text-muted-foreground" />
        <Select value={reseauId} onValueChange={onReseauChange}>
          <SelectTrigger aria-label="Filtre réseau" className={`h-8 ${largeur("w-[200px]")} text-xs`}><SelectValue placeholder="Responsable Réseau" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all" className="text-xs">Tous les réseaux</SelectItem>
            {reseaux.map(r => <SelectItem key={r.id} value={r.id} className="text-xs">{r.nom}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>}

      {!cabinetUnique && <div className={bloc}>
        <Building className="h-4 w-4 shrink-0 text-muted-foreground" />
        <Select value={cabinetId} onValueChange={onCabinetChange}>
          <SelectTrigger aria-label="Filtre cabinet" className={`h-8 ${largeur("w-[220px]")} text-xs`}><SelectValue placeholder="Cabinet" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all" className="text-xs">Tous les cabinets</SelectItem>
            {cabinetsFiltres.map(c => <SelectItem key={c.id} value={c.id} className="text-xs">{c.nom}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>}

      <div className={bloc}>
        <UserCheck className="h-4 w-4 shrink-0 text-muted-foreground" />
        <Select value={conseillerId} onValueChange={onConseillerChange}>
          <SelectTrigger aria-label="Filtre conseiller" className={`h-8 ${largeur("w-[200px]")} text-xs`}><SelectValue placeholder="Conseiller" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all" className="text-xs">Tous les conseillers</SelectItem>
            {conseillersFiltres.map(c => <SelectItem key={c.id} value={c.id} className="text-xs">{nomComplet(c.prenom, c.nom)}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}
