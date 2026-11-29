/**
 * Les trois briques d'affichage de la fiche société : un champ nommé, une
 * rangée, et des couples libellé/valeur en lecture.
 *
 * Sorties de `FicheSociete.tsx` avec la découpe en onglets :
 * les six cartes s'en servent toutes.
 */

/** Un libellé et son champ, RELIÉS.
 *
 *  Sans ce lien, un lecteur d'écran annonce un
 *  champ sans nom, et un test ne peut pas viser autre chose qu'une position
 *  dans le DOM. Un `htmlFor` ne convient pas ici, il pointerait le `<div>`
 *  d'enrobage et ne nommerait toujours rien ; c'est l'enveloppement natif qui
 *  relie, et il vaut pour un `<Input>` comme pour un `<Select>` de shadcn. */
export function Champ({ label, children, className = "" }: {
  label: string;
  children: React.ReactNode;
  /** Sur la grille de la rangée : `col-span-full` pour un champ pleine largeur. */
  className?: string;
}) {
  return (
    <label className={`block space-y-1.5 ${className}`}>
      <span className="block text-xs text-muted-foreground font-medium leading-none">
        {label}
      </span>
      {children}
    </label>
  );
}

/** UNE RANGÉE QUI COMPTE SA PLACE : autant de
 *  colonnes que la carte en loge, jamais un champ seul sur sa ligne à côté d'un
 *  grand vide quand il restait de la largeur. `auto-fill` : une colonne garde sa
 *  largeur d'une carte à l'autre, même quand elle a moins de champs. */
export function RangeeSouple({ children, largeur = "13rem" }: {
  children: React.ReactNode;
  /** La largeur plancher d'une colonne. */
  largeur?: string;
}) {
  return (
    <div
      className="grid gap-3"
      style={{ gridTemplateColumns: `repeat(auto-fill, minmax(min(${largeur}, 100%), 1fr))` }}
    >
      {children}
    </div>
  );
}

export function Rangee({ children }: { children: React.ReactNode }) {
  return <div className="grid grid-cols-1 md:grid-cols-3 gap-3">{children}</div>;
}

/** Des couples libellé/valeur, en lecture. Une valeur vide ne s'affiche
 *  PAS : une ligne vide se lirait comme un champ à remplir ici, alors que
 *  tout se corrige dans l'audit du dirigeant. */
export function Lignes({ valeurs }: { valeurs: [string, string | undefined][] }) {
  const remplies = valeurs.filter(([, v]) => (v ?? "").trim() !== "");
  if (remplies.length === 0) return null;
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1">
      {remplies.map(([libelle, valeur]) => (
        <p key={libelle} className="text-sm">
          <span className="text-muted-foreground">{libelle} : </span>
          <span className="font-medium">{valeur}</span>
        </p>
      ))}
    </div>
  );
}
