/**
 * Carte d'un prospect du kanban : repliée par défaut, dépliage au clic ou au
 * clavier, actions d'étape, glisser-déposer natif vers les étapes adjacentes.
 */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  ArrowLeft, ArrowRight, Calendar, CalendarClock, CalendarX, CheckCircle2,
  ChevronDown, Loader2, MoreVertical, PauseCircle, ShieldAlert, XCircle,
  Zap,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { dateCourte, heureCourte, montantCompact } from "@/lib/formats";
import { isoAujourdhui } from "@/lib/date-locale";
import {
  ETAPES_AVEC_BUSINESS, PALIERS_DOSSIER, SEUIL_DOSSIER_GROS, SEUIL_DOSSIER_MOYEN, SEUIL_DOSSIER_TRES_GROS, potentielNonNul, tailleDossier,
  type PalierDossier, type RepereConseiller,
} from "@/lib/pipe";
import { MarqueSociete } from "@/components/crm/MarqueSociete";
import { PastilleConseiller } from "@/components/crm/PastilleConseiller";
import { nomComplet, nomDeLigne } from "@/lib/noms";
import type { EtapeOpportunite, Prospect } from "@/lib/api-types";

/** Teinte de la pastille de taille : une seule gamme, distincte en
 *  luminosité. Jetons `--palier-*` d'index.css, avec leur pendant sombre. */
const STYLE_PALIER: Record<PalierDossier, string> = {
  tres_gros: "palier-tres-gros font-bold",
  gros: "palier-gros font-bold",
  moyen: "palier-moyen font-bold",
  petit: "palier-petit font-semibold",
};

const LIBELLE_PALIER: Record<PalierDossier, string> = {
  tres_gros: `${montantCompact(SEUIL_DOSSIER_TRES_GROS)} et +`,
  gros: `${montantCompact(SEUIL_DOSSIER_GROS)} à ${montantCompact(SEUIL_DOSSIER_TRES_GROS)}`,
  moyen: `${montantCompact(SEUIL_DOSSIER_MOYEN)} à ${montantCompact(SEUIL_DOSSIER_GROS)}`,
  petit: `moins de ${montantCompact(SEUIL_DOSSIER_MOYEN)}`,
};

/** La clé des paliers, sous le kanban, qui sert aussi de filtre : un clic ne
 *  garde que ce palier, un second clic sur le même rend tout le pipe. */
export function LegendeTailleDossier({ selection, onSelection }: {
  selection: PalierDossier | null;
  onSelection: (palier: PalierDossier | null) => void;
}) {
  return (
    <div role="group" aria-labelledby="legende-taille-dossier" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span id="legende-taille-dossier">Taille du dossier (PU) :</span>
      {PALIERS_DOSSIER.map(palier => (
        <button
          key={palier}
          type="button"
          aria-pressed={selection === palier}
          title={selection === palier ? "Afficher tous les dossiers" : "N'afficher que ces dossiers"}
          onClick={() => onSelection(selection === palier ? null : palier)}
          className={cn(
            "rounded-full px-2 py-0.5 transition-opacity focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            STYLE_PALIER[palier],
            selection === palier && "ring-2 ring-offset-1 ring-[hsl(var(--palier-tres-gros))]",
            selection && selection !== palier && "opacity-50 hover:opacity-80",
          )}
        >
          {LIBELLE_PALIER[palier]}
        </button>
      ))}
    </div>
  );
}

export function ProspectCard({ prospect, etape, onMoveStep, lienFiche, onSign, onBusiness, onReporter, onNoShow, onPerdre, onPause, signatureEnCours, onCardDragStart, onCardDragEnd, misEnAvant, conseiller }: {
  prospect: Prospect;
  etape: EtapeOpportunite;
  onMoveStep?: (id: string, direction: "forward" | "backward") => void;
  /** Le chemin de la fiche : le nom du client est le lien. */
  lienFiche?: string;
  onSign?: (id: string) => void;
  /** Ouvre LA modale de business potentiel (une seule pour toute
   *  l'application). */
  onBusiness?: (id: string) => void;
  onReporter?: (p: Prospect) => void;
  onNoShow?: (p: Prospect) => void;
  onPerdre?: (p: Prospect) => void;
  // La sortie du pipe qui n'est pas une perte, posée juste au-dessus d'elle
  // dans le menu : c'est le choix qu'on hésite à faire à cet instant précis.
  onPause?: (p: Prospect) => void;
  signatureEnCours?: boolean;
  // Glisser-déposer natif HTML5, additif aux boutons Avancer/Reculer
  // (accessibilité). CRM.tsx tient l'état du glissement (quelle carte), la
  // carte ne fait que le signaler.
  onCardDragStart?: (id: string) => void;
  onCardDragEnd?: () => void;
  /** La carte vient de changer d'étape : liseré d'accent et défilement
   *  jusqu'à elle, pour que l'œil la retrouve dans sa nouvelle colonne. */
  misEnAvant?: boolean;
  /** Le conseiller du dossier, en haut à droite. */
  conseiller?: RepereConseiller;
}) {
  // Cartes repliées en permanence (à 100+ fiches les blocs pleins sont
  // illisibles) : nom, date du prochain RDV et taille du dossier en avant ; le
  // clic déplie le détail et les actions. Le téléphone vit dans la fiche.
  const [depliee, setDepliee] = useState(false);
  // La carte SOULEVÉE : le glisser natif laisse la carte source intacte sous
  // son fantôme, deux exemplaires identiques à l'écran.
  const [enGlissement, setEnGlissement] = useState(false);
  const refCarte = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!misEnAvant) return;
    // `nearest` : rien ne bouge si la carte est déjà visible. Sans
    // animation de défilement quand l'utilisateur réduit les mouvements.
    const reduit = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    refCarte.current?.scrollIntoView?.({ block: "nearest", behavior: reduit ? "auto" : "smooth" });
  }, [misEnAvant]);
  const canAvancer = etape !== "r_sign";
  // La première étape d'un prospect est R0, on ne recule pas en R-1.
  const canReculer = etape !== "r_moins_1" && etape !== "r0";
  const showBusiness = ETAPES_AVEC_BUSINESS.includes(etape);
  const bp = prospect.potentiel;
  const taille = tailleDossier(bp);

  // Toutes les actions du pipe sont derrière le dépliage : le déclencheur
  // doit être atteignable au clavier et porter aria-expanded. C'est un vrai
  // bouton, le chevron, et non la carte entière en `role="button"` : le nom
  // est un lien, et un lien dans un bouton n'est plus exposé comme lien aux
  // lecteurs d'écran. Le clic n'importe où sur la carte la déplie, à la souris.
  const basculer = () => setDepliee(d => !d);
  /** La carte d'une personne MORALE se lit autrement (nom, pictogramme, et
   *  le lien de fiche qui n'ouvre pas le même écran). */
  const morale = prospect.nature === "morale";
  // Le nom de la fiche, foyer compris.
  const nom = nomDeLigne(prospect);

  return (
    <Card
      ref={refCarte}
      className={cn(
        "marque-card motion-safe:transition-[opacity,box-shadow] motion-safe:duration-300",
        onCardDragStart ? "cursor-grab active:cursor-grabbing" : "cursor-pointer",
        enGlissement && "opacity-40",
        misEnAvant && "ring-2 ring-accent",
      )}
      draggable={!!onCardDragStart}
      onDragStart={onCardDragStart ? (e) => {
        if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
        setEnGlissement(true);
        onCardDragStart(prospect.id);
      } : undefined}
      onDragEnd={() => { setEnGlissement(false); onCardDragEnd?.(); }}
      onClick={basculer}
    >
      <CardContent className="p-3">
        {/* Le nom sur sa propre ligne, jamais coupé ni abrégé : il se replie
            sur une ligne de plus quand la colonne est étroite. Initiales et
            chevron n'occupent que le haut à droite, et le nom coule autour.
            Le flottant est une COPIE INVISIBLE (même largeur, `invisible`,
            `aria-hidden`) : les vrais initiales et chevron sont placés en
            absolu par-dessus, APRÈS le nom dans le code, pour que le lecteur
            d'écran et la touche Tab rencontrent le nom d'abord. */}
        <div className="relative flow-root">
          <span aria-hidden="true" data-reserve-place className="invisible float-right ml-2 flex items-start gap-1">
            {/* Le gabarit de `PastilleConseiller`, sans son titre ni son nom
                masqué : rien à annoncer, rien à survoler. */}
            {conseiller?.initiales && <span className="h-6 min-w-6 px-1 text-xs font-bold">{conseiller.initiales}</span>}
            <ChevronDown className="mt-[5px] h-3.5 w-3.5" />
          </span>
          {/* Une société se reconnaît au pictogramme : l'écrire en plus
              répéterait la même information sur une carte étroite. */}
          <p
            data-testid="nom-carte"
            className="mt-0.5 text-[13px] font-medium text-foreground leading-snug break-words"
            title={morale ? `Société ${prospect.nom}` : nom}
          >
            <MarqueSociete nature={prospect.nature} className="mr-1.5 inline-block align-[-3px]" />
            {/* LE NOM EST LE LIEN DE LA FICHE : souligné au survol et au
                focus, atteint au clavier par Tab. Le clic ne déplie pas la
                carte, et le lien ne se glisse pas : c'est la carte qui se
                déplace d'une colonne à l'autre. */}
            {lienFiche ? (
              <Link
                to={lienFiche}
                draggable={false}
                onClick={(e) => e.stopPropagation()}
                className="rounded-sm underline-offset-2 hover:underline focus-visible:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {nom}
              </Link>
            ) : (
              nom
            )}
          </p>
          <span className="absolute right-0 top-0 flex items-start gap-1">
            {conseiller?.initiales && <PastilleConseiller conseiller={conseiller} />}
            <button
              type="button"
              aria-expanded={depliee}
              aria-label={`Détail de ${nom}`}
              onClick={(e) => { e.stopPropagation(); basculer(); }}
              className="mt-[5px] shrink-0 rounded-sm text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <ChevronDown
                className={cn("h-3.5 w-3.5 transition-transform", depliee && "rotate-180")}
                aria-hidden="true"
              />
            </button>
          </span>
        </div>
        {/* LIGNE DU RENDEZ-VOUS : la date à gauche, la taille du dossier à
            droite. Le groupe de gauche ne descend pas sous la largeur de son
            plus large élément : ses marqueurs passent à la ligne DANS le
            groupe, et la pastille reste à côté de la date. */}
        <div className="flex flex-wrap items-center justify-between gap-x-1.5 gap-y-1 mt-1.5 min-h-[18px]">
          <div className="min-w-min flex-1 basis-0 flex items-center gap-1.5 flex-wrap">
            {/* Au moins un passage forcé sur l'opportunité. Marqueur discret
                mais permanent : la traçabilité doit se voir, le détail vit
                dans la fiche et le journal. */}
            {prospect.derogation_conformite && (
              <span
                className="inline-flex text-destructive/80"
                title="Passage d'étape forcé : parcours réglementaire incomplet (dérogation tracée)"
                aria-label="Passage d'étape forcé : parcours réglementaire incomplet (dérogation tracée)"
              >
                <ShieldAlert className="h-3 w-3" aria-hidden="true" />
              </span>
            )}
            {/* Le badge de lapin ne remplace pas la date : savoir de quand
                datait le rendez-vous manqué sert à prioriser les rappels. */}
            {prospect.rdv_manque && (
              <span className="marque-badge marque-badge-destructive text-xs inline-flex items-center gap-1"><CalendarX className="h-3 w-3" />RDV manqué</span>
            )}
            {prospect.date_prochain_rdv && (
              <div className={cn("flex items-center gap-[3px] text-xs whitespace-nowrap", prospect.rdv_manque ? "text-muted-foreground" : "text-[hsl(var(--marque-gold-texte))]")}>
                {!prospect.rdv_manque && <Calendar className="h-3 w-3" aria-hidden="true" />}
                {/* Le mot « RDV » quitte l'écran, pas le lecteur d'écran. */}
                <span>
                  <span className="sr-only">Rendez-vous le </span>
                  <span data-testid="date-rdv">
                    {/* Le format court des listes, JJ/MM/AAAA. */}
                    {dateCourte(prospect.date_prochain_rdv)}
                    {prospect.heure_prochain_rdv && ` ${heureCourte(prospect.heure_prochain_rdv)}`}
                  </span>
                </span>
              </div>
            )}
          </div>
          {/* La taille du dossier se lit carte repliée : l'ordre de grandeur
              de chacun d'un coup d'œil, le détail PU / PP / PS reste au
              dépliage. */}
          {taille && (
            <span
              data-testid="taille-dossier"
              data-palier={taille.palier}
              className={cn("ml-auto shrink-0 rounded-full px-1 py-px text-xs tabular-nums", STYLE_PALIER[taille.palier])}
            >
              <span className="sr-only">Taille du dossier : </span>
              {taille.montant}
            </span>
          )}
        </div>

        {depliee && (
          <>
            {/* Le détail PU / PP / PS, sans la prime annuelle que le pipe
                n'affiche pas. Toute étape, R-1 compris : la carte montre ce
                que le sous-total de sa colonne additionne. */}
            
            {potentielNonNul(bp) && (
              <div className="flex flex-wrap gap-1.5 mt-2">
                {bp.montant_pu > 0 && <span className="text-xs font-bold text-foreground tabular-nums"><span className="font-normal text-muted-foreground">PU </span>{montantCompact(bp.montant_pu)}</span>}
                {bp.montant_pp_annualise > 0 && <span className="text-xs font-bold text-foreground tabular-nums"><span className="font-normal text-muted-foreground">PP </span>{montantCompact(bp.montant_pp_annualise)}/an</span>}
                {bp.montant_ps > 0 && <span className="text-xs font-bold text-foreground tabular-nums"><span className="font-normal text-muted-foreground">PS </span>{montantCompact(bp.montant_ps)}</span>}
              </div>
            )}

            {/* Deux lignes pour tenir dans la colonne : étape d'abord, puis
                business et signature. Boutons de 28 px en 12 px. */}
            <div className="flex flex-col gap-1 mt-2 pt-2 border-t">
              <div className="flex items-center gap-1">
                {canReculer && onMoveStep && (
                  <Button variant="ghost" size="sm" className="text-xs h-7 px-2.5 gap-1 text-muted-foreground hover:text-foreground" onClick={(e) => { e.stopPropagation(); onMoveStep(prospect.id, "backward"); }}>
                    <ArrowLeft className="h-3 w-3" />Reculer
                  </Button>
                )}
                {canAvancer && onMoveStep && (
                  <Button variant="ghost" size="sm" className="text-xs h-7 px-2.5 gap-1 text-[hsl(var(--marque-gold-texte))] hover:text-[hsl(var(--marque-gold-texte))]" onClick={(e) => { e.stopPropagation(); onMoveStep(prospect.id, "forward"); }}>
                    <ArrowRight className="h-3 w-3" />Avancer
                  </Button>
                )}
              </div>
              <div className="flex items-center gap-1">
                {showBusiness && onBusiness && (
                  <Button variant="ghost" size="sm" className="text-xs h-7 px-2.5 gap-1 text-[hsl(var(--marque-gold))] hover:text-[hsl(var(--marque-gold))]" title="Saisir un business potentiel" onClick={(e) => { e.stopPropagation(); onBusiness(prospect.id); }}>
                    <Zap className="h-3 w-3" />Business
                  </Button>
                )}
                {etape === "r_sign" && onSign && (
                  <Button variant="ghost" size="sm" disabled={signatureEnCours} className="text-xs h-7 px-2.5 gap-1 text-[hsl(var(--marque-success-texte))] hover:text-[hsl(var(--marque-success-texte))]" title="Marquer le dossier signé : il sort du pipe" onClick={(e) => { e.stopPropagation(); onSign(prospect.id); }}>
                    {signatureEnCours ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle2 className="h-3 w-3" />}Signé
                  </Button>
                )}
              {(onReporter || onNoShow || onPerdre || onPause) && (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    {/* Un nom au bouton d'icône : un lecteur d'écran l'annoncerait
                        « bouton ». */}
                    <Button
                      variant="ghost" size="sm" className="h-7 w-7 p-0 ml-auto shrink-0"
                      aria-label={`Actions sur ${nomComplet(prospect.prenom, prospect.nom)}`}
                      title="Actions"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <MoreVertical className="h-3.5 w-3.5" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" onClick={(e) => e.stopPropagation()}>
                    {onReporter && (
                      <DropdownMenuItem className="text-xs gap-1.5" onClick={() => onReporter(prospect)}>
                        <CalendarClock className="h-3.5 w-3.5" />{prospect.rdv_manque ? "Replanifier le RDV" : "Reporter le RDV"}
                      </DropdownMenuItem>
                    )}
                    {/* Seulement une fois la date atteinte : un rendez-vous à venir
                        ne peut pas avoir été manqué, et le serveur le refuse. */}
                    {onNoShow && !prospect.rdv_manque && prospect.date_prochain_rdv
                      && prospect.date_prochain_rdv <= isoAujourdhui() && (
                      <DropdownMenuItem className="text-xs gap-1.5" onClick={() => onNoShow(prospect)}>
                        <CalendarX className="h-3.5 w-3.5" />RDV manqué
                      </DropdownMenuItem>
                    )}
                    {onPause && (
                      <DropdownMenuItem className="text-xs gap-1.5" onClick={() => onPause(prospect)}>
                        <PauseCircle className="h-3.5 w-3.5" />Mettre en pause
                      </DropdownMenuItem>
                    )}
                    {onPerdre && (
                      <DropdownMenuItem className="text-xs gap-1.5 text-destructive focus:text-destructive" onClick={() => onPerdre(prospect)}>
                        <XCircle className="h-3.5 w-3.5" />Marquer perdu
                      </DropdownMenuItem>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              )}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
