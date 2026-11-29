/**
 * LA LIGNE DE RÉSUMÉ DES LISTES, une seule pour les actifs (`LigneActif`), les
 * crédits (`BlocCredits`) et les revenus (`BlocRevenus`).
 *
 * Actifs : une seule
 * colonne de montants, ALIGNÉE À DROITE, À LA VERTICALE DU SOUS-TOTAL du bloc
 * (« 345 000 €, 225 000 € et 150 000 € alignés sous 720 000 € ») ; Dupliquer
 * et la corbeille dans une colonne fixe sous « Ajouter ». Ces montants un peu
 * plus grands (16 px), en gras. Même règle pour
 * les crédits, capital restant dû et mensualité chacun sous son total.
 *
 * LA RÈGLE D'ALIGNEMENT, par la structure (rien ne se mesure) : la ligne, le
 * total d'un bloc (`TotalEtAjoutDuBloc`, dans l'en-tête de la carte) et les
 * totaux des crédits (`TotauxLignesResume`) ont le même encart
 * (`ENCART_LIGNE` : bordure de 1 px, 12 px de chaque côté) et la même colonne
 * d'actions au bord droit (`6rem`, la place d'« Ajouter », écart `gap-x-4`).
 * Le montant est collé au bord droit de ce qui reste (colonne `auto` en
 * dernier, aligné à droite) : les bords droits tombent au même pixel, quelle
 * que soit la largeur de la carte ou du nombre. Une colonne secondaire
 * (la mensualité) a une largeur fixe : le restant dû se cale juste avant.
 *
 * LES COLONNES :
 *   - actifs : [nom et montant : `1fr`] [actions : `6rem`] ; dans la zone,
 *     [nom `1fr`] [montant `auto`] ;
 *   - crédits : pareil, la zone en ligne [nom `1fr`] [restant dû `auto`]
 *     [mensualité `9rem`] dès que la ligne a 36rem ; en dessous, la mensualité
 *     passe sous le restant dû, à droite elle aussi ;
 *   - revenus (règle à part) : nom
 *     `24rem`, montant `8rem` juste après, régime `12rem`, puis l'espace
 *     élastique ; leur montant garde 14 px et, sous 22rem, se cale à gauche
 *     (`CELLULE_MONTANT_REVENUS`).
 *
 * SOUS 22rem (un téléphone), le montant des actifs et des crédits passe sous
 * le nom, toujours calé à droite : la colonne des montants ne change pas de
 * bord. Le nom garde toute la largeur et passe à la ligne au lieu de se
 * couper. Mesuré sous Chromium : une carte de 330 px porte « 12 345 678 € » sans débordement ;
 * `raccourci:` un montant à 9 chiffres sur un écran de 320 px peut déborder
 * de la zone (la colonne d'actions garde 6rem pour rester sous « Ajouter »).
 *
 * La ligne n'est pas un `button` : la fiche en lecture seule (responsable
 * conformité) est un `fieldset` désactivé, qui éteindrait aussi l'ouverture.
 * La zone (nom, montant, secondaire) porte le rôle de bouton ; un clic n'importe
 * où sur la ligne ouvre l'élément, sauf sur ses boutons et ce qui vient d'un
 * portail (la confirmation de la corbeille).
 *
 * Les classes sont écrites en entier : Tailwind ne lit que des chaînes
 * littérales.
 */
import type { KeyboardEvent, MouseEvent, ReactNode } from "react";

export type VarianteLigne = "actifs" | "credits" | "revenus";

/** Les classes d'une variante. L'encart va sur l'élément extérieur (la ligne
 *  ou l'en-tête), le conteneur de requête sur son enfant nu
 *  (`CONTENEUR_REQUETE`), `grille` sur le petit-enfant. */
interface ClassesLigne {
  grille: string;
  zone: string;
  nom: string;
  /** La cellule du montant principal. */
  montant: string;
  secondaire: string;
  entete: string;
}

/** Commun à toutes les variantes, empilé. La colonne des actions a sa largeur
 *  fixe dans chaque variante, empilée comme en ligne : une ligne sans
 *  corbeille (un loyer remonté) ne décale pas le montant. */
const ZONE_EMPILEE = "grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-0.5 [@container(max-width:22rem)]:grid-cols-1";
/* `row-end-auto` (et non `row-span-1`, qui remet aussi le début à `auto`) :
   le nom reste posé en première rangée. */
/* Au téléphone (zone empilée, sous 22rem), la
   colonne d'actions garde ses 6rem sous « Ajouter » ; le titre, la sous-ligne
   (« Résidence principale · James et Sonia ») et le complément (« Crédit ·
   reste 207 439 € ») passent à la ligne au lieu de se couper : le détenteur,
   le montant restant dû et le rang d'un prêt (« (1) », « (2) ») se lisent. */
/* Pas seulement au téléphone. À 1 280 px, la carte
   des revenus n'a que 39rem : son nom tombe à ~13rem et « Loyers · Appartement
   indivis » se couperait, comme « Prêt résidence principale · Maison commune »
   chez les crédits. Le titre, la sous-ligne et le complément passent donc à la
   ligne à toutes les largeurs ; ils restent entiers au survol (`title`). */
const NOM = "col-start-1 row-start-1 min-w-0 space-y-0.5 [&_.truncate]:whitespace-normal [&_.truncate]:break-words";
const NOM_EMPILE = `${NOM} row-span-2 [@container(max-width:22rem)]:row-end-auto`;
const SECONDAIRE_EMPILEE = "col-start-2 row-start-2 min-w-0 whitespace-nowrap text-xs tabular-nums text-muted-foreground [@container(max-width:22rem)]:col-start-1 [@container(max-width:22rem)]:row-start-3 [@container(max-width:22rem)]:text-left";
/** Le montant principal des actifs et des crédits :
 *  16 px, en gras, comme le total du bloc ; calé à droite à toutes les largeurs. */
export const CELLULE_MONTANT = "col-start-2 row-start-1 flex min-w-0 flex-col items-end whitespace-nowrap text-right text-base font-semibold tabular-nums [@container(max-width:22rem)]:col-start-1 [@container(max-width:22rem)]:row-start-2";
/** Celui des revenus, règle à part (14 px, à gauche sous 22rem). */
const CELLULE_MONTANT_REVENUS = "col-start-2 row-start-1 flex min-w-0 flex-col items-end whitespace-nowrap text-right text-sm font-semibold tabular-nums [@container(max-width:22rem)]:col-start-1 [@container(max-width:22rem)]:row-start-2 [@container(max-width:22rem)]:items-start [@container(max-width:22rem)]:text-left";

export const CLASSES_LIGNE_RESUME: Record<VarianteLigne, ClassesLigne> = {
  /* [nom, montant] [actions sous « Ajouter »] ; le montant au bord droit de la zone. */
  actifs: {
    grille: "grid grid-cols-[minmax(0,1fr)_6rem] items-center gap-x-4",
    zone: ZONE_EMPILEE,
    /* Sans colonne secondaire, le nom n'occupe qu'une rangée : le montant se centre sur lui. */
    nom: NOM,
    montant: CELLULE_MONTANT,
    /* Pas de colonne secondaire ni d'en-tête de colonnes : le total du bloc en tient lieu. */
    secondaire: "hidden",
    entete: "hidden",
  },
  /* Le restant dû puis la mensualité, chacun sous son total
     (`TotauxLignesResume`) ; la mensualité, un montant, au même format. */
  credits: {
    grille: "grid grid-cols-[minmax(0,1fr)_6rem] items-center gap-x-4",
    zone: `${ZONE_EMPILEE} [@container(min-width:36rem)]:grid-cols-[minmax(0,1fr)_auto_9rem]`,
    nom: `${NOM_EMPILE} [@container(min-width:36rem)]:row-end-auto`,
    montant: CELLULE_MONTANT,
    secondaire: "col-start-2 row-start-2 min-w-0 whitespace-nowrap text-right text-base font-semibold tabular-nums [@container(max-width:22rem)]:col-start-1 [@container(max-width:22rem)]:row-start-3 [@container(min-width:36rem)]:col-start-3 [@container(min-width:36rem)]:row-start-1",
    entete: "hidden [@container(min-width:36rem)]:block",
  },
  revenus: {
    grille: `grid grid-cols-[minmax(0,1fr)_2rem] items-center gap-x-4 [@container(min-width:39rem)]:grid-cols-[minmax(0,24rem)_8rem_12rem_minmax(0,1fr)_2rem]`,
    zone: `${ZONE_EMPILEE} [@container(min-width:39rem)]:col-span-4 [@container(min-width:39rem)]:grid-cols-subgrid`,
    nom: `${NOM_EMPILE} [@container(min-width:39rem)]:row-end-auto`,
    montant: CELLULE_MONTANT_REVENUS,
    /* Dans sa colonne de 12rem, le régime passe à la
       ligne (« Régime à choisir · réel retenu (frais 4 000 €/an) ») ; empilé, il
       reste tronqué, sinon sa colonne `auto` écraserait le nom. */
    secondaire: `${SECONDAIRE_EMPILEE} truncate text-right [@container(min-width:39rem)]:col-start-3 [@container(min-width:39rem)]:row-start-1 [@container(min-width:39rem)]:text-left [@container(min-width:39rem)]:text-sm [@container(min-width:39rem)]:whitespace-normal [@container(min-width:39rem)]:break-words`,
    entete: "hidden [@container(min-width:39rem)]:block",
  },
};

/** L'encart d'une ligne (bordure de 1 px, 12 px de chaque côté). Le
 *  total d'un bloc le reprend, bordure transparente, pour tomber sur les mêmes
 *  colonnes. */
export const ENCART_LIGNE = "border px-3";
/** Le conteneur de requête : un enveloppant NU, entre l'encart et la grille ;
 *  sa largeur de contenu est celle de l'encart, les paliers ne changent pas.
 *  Le `fieldset` de la fiche, lui, ne doit recevoir aucune insertion directe
 *  (`FicheClient`, `data-pile-bilan`), sous peine d'une ligne vide. */
export const CONTENEUR_REQUETE = "[container-type:inline-size]";
/** Les en-têtes de colonnes, partout le même style : 12 px, casse de phrase. */
export const STYLE_ENTETE = "text-xs font-medium text-muted-foreground";

/** L'en-tête des colonnes de nombres, sur la grille des lignes (masqué empilé).
 *  Pas de titre sur la colonne du nom : la carte le dit déjà. */
export function EnTeteLignesResume({ variante, montant, secondaire, testId }: {
  variante: VarianteLigne; montant: string; secondaire?: string; testId?: string;
}) {
  const classes = CLASSES_LIGNE_RESUME[variante];
  return (
    <div aria-hidden data-testid={testId} className={`${ENCART_LIGNE} border-transparent`}>
      <div className={CONTENEUR_REQUETE}>
      <div className={classes.entete}>
        <div data-grille-entete className={`${classes.grille} ${STYLE_ENTETE}`}>
          <div className={classes.zone}>
            <span className="col-start-1" />
            <span className="col-start-2 row-start-1 text-right">{montant}</span>
            {secondaire !== undefined && (
              <span className={`col-start-3 row-start-1 ${variante === "credits" ? "text-right" : ""}`}>{secondaire}</span>
            )}
          </div>
          <span />
        </div>
      </div>
      </div>
    </div>
  );
}

/** Le total d'un bloc d'actifs et son « Ajouter », dans l'en-tête de
 *  la carte, sur les colonnes des lignes : le total à la verticale des
 *  montants, « Ajouter » au-dessus de Dupliquer et de la corbeille. Même encart
 *  que la ligne, même colonne d'actions (`6rem`), même écart. Pas de conteneur
 *  de requête ici : un élément à largeur de contenu en aurait une nulle.
 *  `ml-auto` : passé à la ligne sous le titre (téléphone), il reste à droite.
 *  En « Présentation client », « Ajouter » s'efface et sa case reste : le total
 *  ne bouge pas, les actions des lignes non plus. */
export function TotalEtAjoutDuBloc({ total, ajout }: {
  /** Absent : rien de saisi, pas de « 0 € » (RF-CONF-15) ; la case reste. */
  total?: ReactNode;
  /** Le bouton « Ajouter » du bloc. */
  ajout?: ReactNode;
}) {
  return (
    <div data-total-bloc className={`${ENCART_LIGNE} ml-auto border-transparent`}>
      <div className="grid grid-cols-[auto_6rem] items-center gap-x-4">
        <span className="whitespace-nowrap text-right text-base font-semibold tabular-nums">{total}</span>
        <div className="flex items-center justify-end">{ajout}</div>
      </div>
    </div>
  );
}

/** Les totaux d'une liste à deux colonnes de nombres (les crédits :
 *  passif total, total des mensualités), sur la grille de ses lignes, dans les
 *  mêmes cellules : chaque total à la verticale de sa colonne, à toutes les
 *  largeurs (empilés, ils s'empilent comme les lignes). Le libellé au-dessus
 *  de la valeur, en petit. */
export function TotauxLignesResume({ variante, montant, secondaire, testId }: {
  variante: VarianteLigne; montant: ReactNode; secondaire?: ReactNode; testId?: string;
}) {
  const classes = CLASSES_LIGNE_RESUME[variante];
  return (
    <div data-testid={testId} className={`${ENCART_LIGNE} rounded-lg border-transparent bg-muted/30 py-3`}>
      <div className={CONTENEUR_REQUETE}>
        <div data-grille-totaux className={classes.grille}>
          <div className={classes.zone}>
            <span className={classes.nom} />
            <div className={classes.montant}>{montant}</div>
            {secondaire !== undefined && <div className={classes.secondaire}>{secondaire}</div>}
          </div>
          <span />
        </div>
      </div>
    </div>
  );
}

export function LigneResume({
  variante, id, idZone, libelleOuvrir, decritPar, titre, infobulle, avantTitre, apresTitre,
  sousLigne, complement, montant, secondaire, actions, surOuvrir, classe = "", testId, attributs, children,
}: {
  variante: VarianteLigne;
  /** L'identifiant de la ligne (le défilement vers un crédit désigné). */
  id?: string;
  /** L'identifiant de la zone ouvrable (le focus y revient à la fermeture). */
  idZone?: string;
  /** Le nom accessible de la zone (« Ouvrir le détail : Livret A »). */
  libelleOuvrir?: string;
  decritPar?: string;
  titre: ReactNode;
  /** Le titre entier au survol, quand il se tronque. */
  infobulle?: string;
  /** Avant le titre, sur sa ligne (le lien vers le bien d'un loyer remonté). */
  avantTitre?: ReactNode;
  /** Après le titre, sur sa ligne (l'icône de note). */
  apresTitre?: ReactNode;
  /** En petit sous le titre : établissement, détenteur. */
  sousLigne?: ReactNode;
  /** Des lignes discrètes en plus (le crédit d'un bien, le différé d'un prêt). */
  complement?: ReactNode;
  montant: ReactNode;
  /** La colonne secondaire, dans les variantes qui en ont une. */
  secondaire?: ReactNode;
  /** Les boutons, calés au bord droit. */
  actions?: ReactNode;
  /** Absent : la ligne se lit seulement (un revenu remonté d'un bien). */
  surOuvrir?: () => void;
  classe?: string;
  testId?: string;
  attributs?: Record<`data-${string}`, string | undefined>;
  /** Hors grille : la confirmation de la corbeille (un portail). */
  children?: ReactNode;
}) {
  const classes = CLASSES_LIGNE_RESUME[variante];
  const ouvrable = surOuvrir !== undefined;
  const surClic = (e: MouseEvent<HTMLDivElement>) => {
    const cible = e.target as HTMLElement;
    if (!surOuvrir || !e.currentTarget.contains(cible) || cible.closest("button")) return;
    surOuvrir();
  };
  const surTouche = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); surOuvrir?.(); }
  };
  return (
    <div
      id={id} data-ligne data-testid={testId} {...attributs}
      onClick={surClic}
      className={`${ENCART_LIGNE} rounded-lg py-2.5 transition-[opacity,background-color] ${ouvrable ? "cursor-pointer hover:bg-muted/30" : ""} ${classe}`}
    >
      <div className={CONTENEUR_REQUETE} data-conteneur-ligne>
      <div data-grille-ligne className={classes.grille}>
        <div
          id={idZone}
          {...(ouvrable ? { role: "button", tabIndex: 0, "aria-label": libelleOuvrir, onKeyDown: surTouche } : {})}
          aria-describedby={decritPar}
          className={`${classes.zone} rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`}
        >
          <div className={classes.nom}>
            <p className="flex min-w-0 items-center gap-2 text-sm" title={infobulle}>
              {avantTitre}
              <span className="truncate font-semibold">{titre}</span>
              {apresTitre}
            </p>
            {sousLigne && (
              <p className="truncate text-xs text-muted-foreground" data-testid="sous-titre-ligne">{sousLigne}</p>
            )}
            {complement}
          </div>
          <div className={classes.montant}>{montant}</div>
          {secondaire !== undefined && <div className={classes.secondaire}>{secondaire}</div>}
        </div>
        <div className="flex items-center justify-end">{actions}</div>
      </div>
      </div>
      {children}
    </div>
  );
}
