/**
 * Les CTA de l'application, écrits UNE fois.
 *
 * **La règle** : les boutons qui font la même action se ressemblent partout,
 * pour que le conseiller se repère. Pas un bouton par onglet pour le même
 * geste, et pas de longues phrases : une icône et un mot clé, une petite
 * précision si besoin.
 *
 * D'où deux règles, que ce module rend mécaniques :
 *
 * 1. **Un geste = un composant = un mot.** Un même geste ne s'écrit pas dans
 *    cinq ateliers avec cinq compléments différents (« Créer le DER »,
 *    « Générer le document »...). Le contexte porte l'objet, le bouton porte
 *    le verbe.
 * 2. **Icône + mot.** Jamais de phrase. Ce que le bouton fait précisément, s'il
 *    faut le dire, se dit à l'infobulle et au nom accessible - pas dans une
 *    étiquette qui pousse le reste de la ligne hors de sa place.
 *
 * CE MODULE NE DÉCIDE DE RIEN D'AUTRE. Il ne connaît ni route, ni requête, ni
 * état : l'appelant lui passe un `onClick` et un `enCours`. C'est ce qui permet
 * de le monter aussi bien dans un atelier que dans une ligne de liste, sans
 * qu'il tire quoi que ce soit derrière lui.
 *
 * Voisin de `BoutonsPdf` (même dossier, même intention) : celui-là sort des
 * documents PDF, celui-ci porte les gestes d'écriture et de partage. Les deux
 * répondent à la même règle.
 */
import {
  Check,
  Copy,
  FilePlus2,
  Loader2,
  LogIn,
  Mail,
  Save,
  Send,
  ShieldCheck,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { useConfirmationGeste } from "@/components/commun/BoutonGeste";

type Taille = "sm" | "default";

interface ProprietesCta {
  /** Rendre `false` empêche le check de confirmation : c'est ainsi qu'un
   *  geste qui a échoué et l'a dit par `CompteRendu` évite de se faire
   *  confirmer à l'écran (voir `BoutonGeste`). */
  onClick: () => unknown | Promise<unknown>;
  disabled?: boolean;
  size?: Taille;
  /** Le geste est en vol : l'icône tourne et le bouton reste fermé. */
  enCours?: boolean;
  /** CE QUE LE GESTE VISE, pour l'infobulle et le nom accessible seulement -
   *  jamais dans l'étiquette. « Générer » sur cinq documents de la même page se
   *  distinguent par leur contexte à l'oeil, par cette précision au clavier et
   *  au lecteur d'écran. */
  precision?: string;
  /** L'ICÔNE SEULE, sur une ligne de liste. Le libellé y
   *  pousserait le nom de l'objet hors de sa place ; l'infobulle et le nom
   *  accessible, eux, restent en toutes lettres. `precision` devient alors
   *  obligatoire de fait : sans elle, une rangée d'icônes muettes ne se
   *  distingue plus au clavier. */
  compact?: boolean;
  /** Le geste PRINCIPAL de sa ligne : plein, et non bordé. */
  primaire?: boolean;
  /** Pas de check après le clic. À réserver aux gestes qui n'aboutissent
   *  PAS au clic : ceux qui ouvrent une modale, où le check clignoterait
   *  derrière la fenêtre qui vient de s'ouvrir. */
  sansConfirmation?: boolean;
  /** La pilule bordée au lieu de la pleine (lignes de la conformité client :
   *  un seul geste plein par écran, « Envoyer en signature »). */
  variant?: "default" | "outline";
  /** Classes de plus sur le bouton (l'aplat grisé d'un envoi pas encore
   *  prêt). */
  className?: string;
}

function classeIcone(size: Taille): string {
  return size === "sm" ? "h-3.5 w-3.5 mr-1.5" : "h-4 w-4 mr-2";
}

function Cta({
  mot, nomComplet, Icone, onClick, disabled, size = "sm", enCours, precision, variant,
  compact = false, primaire, sansConfirmation = false, className,
}: ProprietesCta & {
  mot: string;
  /** Le geste en toutes lettres, pour l'infobulle et le lecteur d'écran,
   *  quand l'étiquette n'en garde que le verbe (« Copier » à l'oeil,
   *  « Copier le lien » au clavier). */
  nomComplet?: string;
  Icone: typeof Copy;
}) {
  const base = nomComplet ?? mot;
  const nom = precision ? `${base} - ${precision}` : base;
  const nomme = compact || !!precision || !!nomComplet;
  /* LE GESTE ACCUSE RÉCEPTION : un bouton dont l'action se passe le signale
     sur lui-même, partout. Posé ICI plutôt que sur chaque appelant : ces
     CTA sont montés dans
     toute l'application, et c'est exactement ce que ce module existe pour
     faire - un geste, un composant, une seule règle à changer. */
  const { confirme, confirmer } = useConfirmationGeste();
  const cliquer = async () => {
    try {
      const rendu = await onClick();
      if (!sansConfirmation && rendu !== false) confirmer();
    } catch {
      /* Le refus est dit par l'appelant (CompteRendu) : ne pas confirmer
         suffit. Ré-émettre ferait une erreur non capturée à chaque clic. */
    }
  };
  const taille = compact ? "h-3.5 w-3.5" : classeIcone(size);
  return (
    <Button
      variant={primaire ? "default" : variant}
      size={size}
      onClick={cliquer}
      disabled={disabled || enCours}
      aria-busy={enCours ? true : undefined}
      className={[compact ? "h-8 w-8 shrink-0 p-0" : "", className ?? ""].join(" ").trim() || undefined}
      title={nomme ? nom : undefined}
      aria-label={nomme ? nom : undefined}
    >
      {enCours ? (
        <Loader2 className={`${taille} animate-spin`} aria-hidden />
      ) : confirme ? (
        <Check className={taille} aria-hidden />
      ) : (
        <Icone className={taille} aria-hidden />
      )}
      {!compact && mot}
    </Button>
  );
}

/** GÉNÉRER un document, et non « Créer » : le mot dit ce qui se passe
 *  vraiment - le document n'est pas saisi, il est COMPOSÉ depuis la fiche et
 *  le cabinet. Un seul mot, partout. */
export function BoutonGenerer(proprietes: ProprietesCta) {
  return <Cta mot="Générer" Icone={FilePlus2} {...proprietes} />;
}

/** RELANCER : le renvoi du même mail, vers le même lien. Distinct d'« Envoyer »
 *  parce que le conseiller doit savoir que ce n'est pas un premier envoi. */
export function BoutonRelancer(proprietes: ProprietesCta) {
  return <Cta mot="Relancer" Icone={Mail} variant="outline" {...proprietes} />;
}

/** ENREGISTRER : écrire ce qui vient d'être saisi. Le geste le plus muet du
 *  produit - rien ne s'ouvre, rien ne se déplace, la valeur est simplement
 *  en base - et c'est pour lui que le check compte le plus. Le mot vient
 *  d'un seul endroit. */
export function BoutonEnregistrer(proprietes: ProprietesCta) {
  return <Cta mot="Enregistrer" Icone={Save} {...proprietes} />;
}

/** CONNECTER un compte externe (Yousign) : ouvre une session chez un
 *  tiers, ce qu'« Enregistrer » ne dit pas - d'où une icône de connexion
 *  plutôt que la disquette, même règle (icône, spinner, coche) que les
 *  autres CTA de ce module. */
export function BoutonConnecter(proprietes: ProprietesCta) {
  return <Cta mot="Connecter" Icone={LogIn} {...proprietes} />;
}

/** ENVOYER EN SIGNATURE : ce qui part chez le client pour être signé. Le seul
 *  geste du lot qui engage - d'où son mot entier, et l'avion en papier.
 *  SANS CHECK : il ouvre le wizard, il n'envoie rien lui-même. */
export function BoutonEnvoyerSignature(proprietes: ProprietesCta) {
  return (
    <Cta mot="Envoyer en signature" Icone={Send} size="default" sansConfirmation {...proprietes} />
  );
}

/** CONTRÔLER : ouvrir le questionnaire LCB-FT et figer un contrôle.
 *  Le même dessin que « Générer » sur le DER et le bilan (un bouton vert,
 *  comme les autres).
 *  SANS CHECK : c'est une modale qui s'ouvre, rien n'est encore acquis. */
export function BoutonControler(proprietes: ProprietesCta) {
  return <Cta mot="Contrôler" Icone={ShieldCheck} sansConfirmation {...proprietes} />;
}

