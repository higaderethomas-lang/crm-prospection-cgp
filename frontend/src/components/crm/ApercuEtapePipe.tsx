/**
 * Aperçu d'une étape du pipe depuis la liste Prospects : le compteur de
 * l'étape est le déclencheur d'un popover ancré, une ligne par dossier de
 * l'étape au format des cartes du kanban (nom, RDV), avec les gestes rapides :
 * avancer d'une étape (la même modale que le pipe), appeler, ouvrir la fiche
 * par le nom. Le téléphone est voulu ici : ce popover est un poste d'action,
 * pas une carte de tri.
 */
import { Link } from "react-router-dom";
import { ArrowRight, Calendar, Phone } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Popover, PopoverContent, PopoverTrigger,
} from "@/components/ui/popover";
import { MarqueSociete } from "@/components/crm/MarqueSociete";
import {
  LIBELLES_ETAPE, type EtapeOpportunite, type Prospect,
} from "@/lib/api-types";
import { couleurEtape, descriptionEtape, libelleCourtEtape } from "@/lib/pipe";
import { dateCourte, heureCourte } from "@/lib/formats";
import { nomComplet, nomDeLigne } from "@/lib/noms";
import { cheminFicheDepuis } from "@/lib/chemins";

/** Dernière étape du pipe : rien à avancer, la signature se marque depuis le
 *  pipe (« Signé »), pas d'ici. */
const DERNIERE_ETAPE: EtapeOpportunite = "r_sign";

function LigneProspect({
  prospect, etape, onAvancer,
}: {
  prospect: Prospect;
  etape: EtapeOpportunite;
  /** Absent : pas de geste « Avancer » (sans la capacité d'écrire). */
  onAvancer?: (prospect: Prospect) => void;
}) {
  const morale = prospect.nature === "morale";
  const fiche = cheminFicheDepuis(
    prospect.statut ?? "prospect", prospect.id, "prospects", prospect.nature,
  );
  return (
    <li className="flex items-center gap-2 px-3 py-2">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <MarqueSociete nature={prospect.nature} />
          <Link
            to={fiche}
            className="min-w-0 text-sm font-medium leading-tight [overflow-wrap:anywhere] hover:underline"
            title={morale ? `Société ${prospect.nom}` : nomDeLigne(prospect)}
          >
            {/* Jamais coupé ni abrégé, comme sur la carte du pipe ; le nom de
                la fiche, foyer compris. */}
            {nomDeLigne(prospect)}
          </Link>
        </div>
        {prospect.date_prochain_rdv && (
          <div className="mt-0.5 flex items-center gap-1 text-xs text-[hsl(var(--marque-gold-texte))]">
            <Calendar className="h-3 w-3" aria-hidden="true" />
            <span>
              RDV {dateCourte(prospect.date_prochain_rdv)}
              {prospect.heure_prochain_rdv && ` à ${heureCourte(prospect.heure_prochain_rdv)}`}
            </span>
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {prospect.telephone && (
          <Button
            asChild
            variant="ghost"
            size="icon"
            className="h-7 w-7 text-muted-foreground hover:text-foreground"
          >
            <a
              href={`tel:${prospect.telephone.replace(/[\s.]/g, "")}`}
              title={`Appeler (${prospect.telephone})`}
              aria-label={`Appeler ${nomComplet(prospect.prenom, prospect.nom)}`}
            >
              <Phone className="h-3.5 w-3.5" />
            </a>
          </Button>
        )}
        {/* Le droit sur CE dossier, servi par le kanban. */}
        {etape !== DERNIERE_ETAPE && onAvancer && prospect.peut_ecrire !== false && (
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 text-muted-foreground hover:text-foreground"
            title="Avancer"
            aria-label={`Avancer ${nomComplet(prospect.prenom, prospect.nom)}`}
            onClick={() => onAvancer(prospect)}
          >
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        )}
      </div>
    </li>
  );
}

export function ApercuEtapePipe({
  etape, cartes, onAvancer,
}: {
  etape: EtapeOpportunite;
  cartes: Prospect[];
  /** Absent : pas de geste « Avancer » (sans la capacité d'écrire). */
  onAvancer?: (prospect: Prospect) => void;
}) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          title={LIBELLES_ETAPE[etape]}
          className="rounded-lg bg-muted/50 px-3 py-2.5 text-center transition-colors hover:bg-muted"
        >
          <p className="marque-stat-value">{cartes.length}</p>
          {/* Le point de couleur de l'étape, celui du kanban et du popover. */}
          <p className="mt-1 flex items-center justify-center gap-1.5 text-xs font-medium text-muted-foreground">
            <span
              className="h-2 w-2 shrink-0 rounded-full"
              style={{ backgroundColor: couleurEtape(etape) }}
              aria-hidden="true"
            />
            {libelleCourtEtape(etape)}
          </p>
        </button>
      </PopoverTrigger>
      <PopoverContent align="center" side="bottom" className="w-80 p-0">
        <div className="flex items-center gap-2 border-b px-3 py-2">
          <span
            className="h-2 w-2 shrink-0 rounded-full"
            style={{ backgroundColor: couleurEtape(etape) }}
            aria-hidden="true"
          />
          <p className="text-sm font-medium">{libelleCourtEtape(etape)}</p>
          <p className="min-w-0 truncate text-xs text-muted-foreground">
            {descriptionEtape(etape)}
          </p>
        </div>
        {cartes.length > 0 ? (
          <ul className="max-h-80 divide-y divide-border overflow-y-auto">
            {cartes.map((prospect) => (
              <LigneProspect
                key={prospect.id}
                prospect={prospect}
                etape={etape}
                onAvancer={onAvancer}
              />
            ))}
          </ul>
        ) : (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">
            Aucun prospect à cette étape
          </p>
        )}
        <div className="border-t px-3 py-2">
          <Link
            to="/crm?tab=pipe"
            className="text-xs text-muted-foreground hover:text-foreground"
          >
            Ouvrir le pipe
          </Link>
        </div>
      </PopoverContent>
    </Popover>
  );
}
