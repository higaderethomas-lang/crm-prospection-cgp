/**
 * Une ligne de la checklist « Ma conformité » : icône d'état, libellé, dates
 * de dépôt et d'expiration, badge,
 * raisons en rouge sous le libellé, geste Charger / Remplacer.
 *
 * Le geste appelle `onCharger(code de LIGNE, cible?)` ; MonCabinet le traduit
 * en dépôt (code de pièce) ou en déclaration des agréments. Le détail par personne ou partenaire se déplie ;
 * un conseiller n'y garde le geste que sur sa propre ligne (le serveur
 * refuse le reste en 403).
 */
import { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Upload, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  LIGNES_DECLARATION, LIGNES_SANS_GESTE,
  type DetailLigne, type LigneEvaluee, type StatutLigne,
} from "@/lib/api-conformite-cabinet";
import { dateCourte } from "@/lib/formats";

const LIBELLES: Record<StatutLigne, string> = {
  conforme: "Conforme",
  a_renouveler: "À renouveler",
  perime: "Périmé",
  manquant: "Manquant",
  non_conforme: "Non conforme",
  incomplet: "Incomplet",
};

const CLASSES_BADGE: Record<StatutLigne, string> = {
  conforme: "marque-badge-success",
  a_renouveler: "marque-badge-warning",
  incomplet: "marque-badge-warning",
  perime: "marque-badge-destructive",
  manquant: "marque-badge-destructive",
  non_conforme: "marque-badge-destructive",
};

/* Le vert du fait acquis, pas `text-accent` (qui vaut l'or « en attente »). */
function IconeStatut({ statut }: { statut: StatutLigne }) {
  if (statut === "conforme") {
    return (
      <CheckCircle2
        className="h-5 w-5 shrink-0 text-[hsl(var(--marque-success))]"
        aria-label={LIBELLES[statut]}
      />
    );
  }
  if (statut === "a_renouveler" || statut === "incomplet") {
    return <AlertTriangle className="h-5 w-5 shrink-0 text-marque-warning" aria-label={LIBELLES[statut]} />;
  }
  return <XCircle className="h-5 w-5 shrink-0 text-destructive" aria-label={LIBELLES[statut]} />;
}

export function BadgeStatutLigne({ statut }: { statut: StatutLigne }) {
  return <span className={`marque-badge ${CLASSES_BADGE[statut]}`}>{LIBELLES[statut]}</span>;
}

function Raisons({ raisons }: { raisons: string[] }) {
  return (
    <>
      {raisons.map((raison, i) => (
        <p key={`${i}-${raison}`} className="typo-erreur-champ">{raison}</p>
      ))}
    </>
  );
}

function Geste({ statut, nom, declaration, onClick }: {
  statut: StatutLigne; nom?: string; declaration?: boolean; onClick: () => void;
}) {
  if (declaration) {
    return <Button size="sm" variant="outline" onClick={onClick}>Modifier les agréments</Button>;
  }
  // Charger tant qu'il n'y a rien (ou pas assez : la formation s'additionne),
  // Remplacer quand une pièce existe.
  const verbe = statut === "manquant" || statut === "incomplet" ? "Charger" : "Remplacer";
  return (
    <Button
      size="sm"
      variant="outline"
      className="gap-1.5"
      aria-label={nom ? `${verbe} pour ${nom}` : undefined}
      onClick={onClick}
    >
      <Upload className="h-3.5 w-3.5" aria-hidden="true" />
      {verbe}
    </Button>
  );
}

export interface CibleDepot { utilisateurId?: string; assureurId?: string }


export default function LigneConformite({ ligne, peutEcrire, utilisateurId, onCharger, onAllerAssureurs }: {
  ligne: LigneEvaluee;
  peutEcrire: boolean;
  /** L'utilisateur connecté : seul sa ligne de formation lui est ouverte
   *  quand `peutEcrire` est faux. */
  utilisateurId?: string;
  onCharger?: (code: string, cible?: CibleDepot) => void;
  /** Mène à l'écran des assureurs : la ligne `assureurs_der` n'a pas de pièce, elle se règle là. */
  onAllerAssureurs?: () => void;
}) {
  const [deplie, setDeplie] = useState(false);
  const aDetail = ligne.detail.length > 0;
  const charger = (cible?: CibleDepot) => onCharger?.(ligne.code, cible);

  const dates = [
    ligne.depose_le ? `Dépôt : ${dateCourte(ligne.depose_le)}` : null,
    ligne.date_expiration ? `Exp. : ${dateCourte(ligne.date_expiration)}` : null,
  ].filter(Boolean).join(" · ");

  // Personne : le titulaire ou l'admin pour tous ; un conseiller pour lui
  // seul, et seulement sa formation (le casier, qui porte aussi la personne,
  // est réservé à qui écrit : 403 sinon).
  // Convention partenaire : réservée à qui écrit sur le cabinet.
  const formation = ligne.code.startsWith("formation_");
  const geste = (d: DetailLigne): boolean =>
    (!!d.utilisateur_id && (peutEcrire || (formation && d.utilisateur_id === utilisateurId)))
    || (!!d.assureur_id && peutEcrire);
  const cibleDe = (d: DetailLigne): CibleDepot =>
    d.assureur_id ? { assureurId: d.assureur_id } : { utilisateurId: d.utilisateur_id ?? undefined };
  // Rouge léger sur ce qui ne tient pas : ressort dans le bloc sans lire.
  const enAlerte = ligne.statut === "manquant" || ligne.statut === "perime" || ligne.statut === "non_conforme";

  return (
    <div data-ligne={ligne.code} className="space-y-2">
      <div
        className="rubrique-conformite"
        style={enAlerte ? { background: "hsl(var(--destructive) / 0.07)" } : undefined}
      >
        <div className="flex min-w-0 items-center gap-3">
          <IconeStatut statut={ligne.statut} />
          <div className="min-w-0">
            <p className="text-sm font-medium text-foreground">{ligne.libelle}</p>
            {dates && <p className="text-xs text-muted-foreground">{dates}</p>}
            <Raisons raisons={ligne.raisons} />
          </div>
        </div>
        <div className="flex items-center gap-2">
          <BadgeStatutLigne statut={ligne.statut} />
          {aDetail && (
            <Button
              size="sm"
              variant="ghost"
              className="gap-1"
              aria-expanded={deplie}
              onClick={() => setDeplie((v) => !v)}
            >
              {deplie ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              Détail par personne
            </Button>
          )}
          {ligne.code === "assureurs_der" && enAlerte && onAllerAssureurs && (
            <Button size="sm" variant="outline" onClick={onAllerAssureurs}>Gérer les assureurs</Button>
          )}
          {/* Une ligne par personne porte son geste dans le détail, pas ici. */}
          {/* Sans détail (ex. aucune personne rattachée), le geste reste en tête de ligne. */}
          {!aDetail && peutEcrire && !LIGNES_SANS_GESTE.has(ligne.code) && (
            <Geste
              statut={ligne.statut}
              declaration={LIGNES_DECLARATION.has(ligne.code)}
              onClick={() => charger()}
            />
          )}
        </div>
      </div>
      {aDetail && deplie && (
        <div className="ml-8 space-y-1.5">
          {ligne.detail.map((d) => (
            <div key={`${d.utilisateur_id ?? d.libelle}`} className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-1.5">
              <div className="min-w-0">
                <p className="text-sm text-foreground">{d.libelle}</p>
                {/* Formation : l'année en cours, non jugée. */}
                {d.progression && <p className="text-xs text-muted-foreground">{d.progression}</p>}
                <Raisons raisons={d.raisons} />
              </div>
              <div className="flex items-center gap-2">
                <BadgeStatutLigne statut={d.statut} />
                {geste(d) && (
                  <Geste statut={d.statut} nom={d.libelle} onClick={() => charger(cibleDe(d))} />
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
