/**
 * UNE LIGNE DE RÉSUMÉ PAR ACTIF : lecture descendante, épurée, la même pour tous
 * les blocs du patrimoine. Un clic sur la ligne (ou Entrée, Espace) ouvre la
 * fenêtre du détail.
 *
 * Lignes compactes. À gauche, sur deux lignes, le nom en gras puis, en petit,
 * « établissement · détenteur ». Le montant à droite, en gras, à la verticale du
 * total du bloc (`TotalEtAjoutDuBloc`) ; « Dupliquer » et la corbeille dans la
 * colonne fixe sous « Ajouter ».
 *
 * LA GRILLE est celle de toutes les lignes de résumé, crédits et revenus
 * compris : `components/crm/LigneResume.tsx` (variante « actifs »). L'icône de
 * note suit le nom, sur sa ligne : plus de colonne vide pour elle.
 *
 * Deux actions rapides, discrètes et en gris : « Dupliquer » et la corbeille,
 * qui demande confirmation. Pas de « Dupliquer » sur un bien immobilier : ses
 * crédits et ses loyers s'y rattachent par son rang, une copie les doublerait
 * ou les perdrait. La colonne des actions a la même largeur sur toutes les
 * lignes d'actifs : la corbeille d'un bien tombe sous celle d'un placement.
 * Présentes en « Présentation client » (la fiche y reste modifiable) ; l'icône de
 * note, annotation interne, y est masquée.
 */
import { useRef, useState, type ReactNode } from "react";
import { Baby, Copy, StickyNote, Trash2 } from "lucide-react";

import { ConfirmationSuppression } from "@/components/commun/CorbeilleConfirmee";
import { useModePresentation } from "@/components/commun/ModePresentation";
import { LigneResume } from "@/components/crm/LigneResume";
import { Button } from "@/components/ui/button";
import { focaliserApresSuppression, placeDeLaLigne, type PlaceDeLigne } from "@/lib/focus-suppression";
import { replierLigne } from "@/lib/mouvement";

/** Le détenteur retenu, en clair dans le sous-titre ; un enfant porte son pictogramme. */
export function EtiquetteDetenteur({ libelle, enfant = false }: { libelle: string; enfant?: boolean }) {
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1 align-bottom" data-testid="etiquette-detenteur" title={libelle}>
      {enfant && <Baby aria-label="Enfant" className="h-3 w-3 shrink-0" />}
      {/* Une répartition à plusieurs noms longs se coupe, entière au survol. */}
      <span className="truncate">{libelle}</span>
    </span>
  );
}

/* La confirmation vit avec la corbeille commune. */
export { ConfirmationSuppression };

export function LigneActif({
  id, nom, titre, sousTitre, etiquette, montant, note, complement, classe = "", question,
  surOuvrir, surDupliquer, surSupprimer,
}: {
  /** L'identifiant DOM de la zone ouvrable : le focus y revient à la fermeture de la fenêtre. */
  id: string;
  /** Le nom accessible de l'actif (« Livret A »). */
  nom: string;
  titre: ReactNode;
  /** En petit, sous le titre : l'établissement (ou le type). */
  sousTitre?: ReactNode;
  /** Le détenteur retenu, après le sous-titre (« Generali · Romy »). */
  etiquette?: ReactNode;
  montant: ReactNode;
  /** La note du CGP ; remplie, une icône la signale (jamais son texte). */
  note?: string;
  /** Une ligne discrète sous la ligne (le crédit d'un bien). */
  complement?: ReactNode;
  classe?: string;
  /** La question de la corbeille, « Supprimer cet actif ? » par défaut. */
  question?: string;
  surOuvrir: () => void;
  /** Absent : pas de « Dupliquer » (un bien immobilier, P2-10). */
  surDupliquer?: () => void;
  /** Absent : la ligne n'a pas de corbeille (une société, qui se retire de son bilan). */
  surSupprimer?: () => void;
}) {
  const presentation = useModePresentation();
  const [confirmer, setConfirmer] = useState(false);
  /* Après une suppression, le focus va à la ligne
     suivante, sinon au bouton « Ajouter » du bloc (`lib/focus-suppression`). */
  const apresSuppression = useRef<PlaceDeLigne | null>(null);
  const poserFocusApres = () => focaliserApresSuppression(apresSuppression.current);
  /* La note d'un actif est une annotation interne : masquée en « Présentation client ». */
  const noteVisible = !presentation && (note ?? "").trim() !== "";
  return (
    <LigneResume
      variante="actifs" testId="ligne-actif" idZone={id} classe={classe}
      libelleOuvrir={`Ouvrir le détail : ${nom}`}
      decritPar={noteVisible ? `${id}-note` : undefined}
      titre={titre}
      /* Un clic sur l'icône ouvre l'actif, comme la ligne entière. */
      apresTitre={noteVisible && (
        <>
          <StickyNote aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted-foreground" data-testid="icone-note" />
          <span id={`${id}-note`} className="sr-only">Avec une note</span>
        </>
      )}
      sousLigne={(sousTitre || etiquette) && <>{sousTitre}{sousTitre && etiquette && " · "}{etiquette}</>}
      complement={complement}
      montant={montant}
      actions={(
        <>
          {surDupliquer && (
            <Button
              type="button" size="icon" variant="ghost" className="h-8 w-8 text-muted-foreground"
              aria-label={`Dupliquer ${nom}`} title="Dupliquer (une copie à compléter)" onClick={surDupliquer}
            >
              <Copy className="h-3.5 w-3.5" />
            </Button>
          )}
          {surSupprimer && (
            <Button
              type="button" size="icon" variant="ghost" className="h-8 w-8 text-muted-foreground"
              aria-label={`Supprimer ${nom}`} title="Supprimer" onClick={() => { apresSuppression.current = null; setConfirmer(true); }}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
        </>
      )}
      surOuvrir={surOuvrir}
    >
      <ConfirmationSuppression
        ouverte={confirmer} surFermer={() => setConfirmer(false)} question={question}
        focusApres={() => {
          const pose = poserFocusApres();
          apresSuppression.current = null;
          return pose;
        }}
        surConfirmer={() => {
          setConfirmer(false);
          apresSuppression.current = placeDeLaLigne(id);
          // La ligne se replie au lieu de sauter.
          replierLigne(document.getElementById(id));
          surSupprimer?.();
          // Au rendu suivant ; la fermeture de la confirmation le repose (`focusApres`).
          setTimeout(poserFocusApres, 0);
        }}
      />
    </LigneResume>
  );
}
