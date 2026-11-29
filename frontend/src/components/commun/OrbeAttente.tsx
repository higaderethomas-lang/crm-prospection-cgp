/**
 * L'orbe d'attente : la sphère de points de `thinking-orbs` (MIT) à la
 * place de la roue qui tourne, là où le conseiller attend plusieurs
 * secondes une machine qui travaille pour lui : lecture d'un document,
 * analyse d'un lot de pièces, envoi d'une enveloppe. Les boutons
 * gardent leur roue (`Loader2`) : l'attente y dure moins d'une seconde.
 *
 * Un état par métier, pas par écran : `listening` écoute un enregistrement,
 * `searching` lit un document, `composing` rédige, `working` analyse,
 * `connecting` envoie. Le libellé dit la même chose en français ; l'orbe
 * n'est qu'une image (`aria-hidden`), le texte porte le sens (`role=status`).
 *
 * Trois tailles : 64 (un bloc, libellé dessous), 32 (une zone de dépôt),
 * 20 (une ligne d'état). L'encre suit la couleur du texte de l'endroit
 * (`currentColor`, vert de la charte par défaut, crème sur une carte verte) : la
 * librairie ne lit que `#rrggbb` ou `rgb()`, on lui passe la couleur calculée.
 * Thème forcé en clair : l'application n'applique jamais `.dark`. Mouvement
 * réduit : la librairie pose une image fixe d'elle-même.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ThinkingOrb } from "thinking-orbs";
import { cn } from "@/lib/utils";

export type EtatOrbe = "listening" | "working" | "searching" | "composing" | "connecting";

export type TailleOrbe = 64 | 32 | 20;

/** La couleur calculée d'un élément, si la librairie sait la lire. */
function encreDe(element: HTMLElement): string | undefined {
  const couleur = getComputedStyle(element).color;
  return /^(rgba?\(|#)/.test(couleur) ? couleur : undefined;
}

export function OrbeAttente({ etat, taille = 64, libelle, detail, className }: {
  etat: EtatOrbe;
  taille?: TailleOrbe;
  /** Ce que la machine fait, au présent : « Transcription de l'enregistrement… ». */
  libelle: ReactNode;
  /** Une ligne sous le libellé (64 et 32 seulement). */
  detail?: ReactNode;
  className?: string;
}) {
  const conteneur = useRef<HTMLDivElement>(null);
  const [encre, setEncre] = useState<string | undefined>(undefined);
  useEffect(() => {
    if (conteneur.current) setEncre(encreDe(conteneur.current));
  }, []);

  const orbe = (
    <ThinkingOrb
      state={etat}
      size={taille}
      // `light` et non `auto` : l'application n'applique jamais la classe
      // `.dark`, et en `auto` la librairie lirait le réglage sombre de l'OS
      // du conseiller pour peindre une encre claire sur nos cartes claires.
      theme="light"
      color={encre}
      aria-hidden="true"
      className="shrink-0"
      data-testid="orbe-attente"
    />
  );

  if (taille === 20) {
    return (
      <div
        ref={conteneur}
        role="status"
        className={cn("inline-flex items-center gap-2 text-xs text-primary", className)}
      >
        {orbe}
        <span className="text-muted-foreground">{libelle}</span>
      </div>
    );
  }

  if (taille === 32) {
    return (
      <div
        ref={conteneur}
        role="status"
        className={cn("flex items-center gap-3 text-primary", className)}
      >
        {orbe}
        <div className="min-w-0">
          <p className="text-sm font-medium text-foreground">{libelle}</p>
          {detail && <p className="typo-micro">{detail}</p>}
        </div>
      </div>
    );
  }

  return (
    <div
      ref={conteneur}
      role="status"
      className={cn("flex flex-col items-center gap-2 py-4 text-center text-primary", className)}
    >
      {orbe}
      <p className="text-sm font-medium text-foreground">{libelle}</p>
      {detail && <p className="typo-micro">{detail}</p>}
    </div>
  );
}
