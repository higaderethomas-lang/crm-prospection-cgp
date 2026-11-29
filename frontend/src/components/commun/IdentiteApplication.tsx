/**
 * Identité de l'application sur les pages servies sans session (connexion,
 * changement du mot de passe, portail de dépôt) : un logo textuel et le nom.
 */
import logo from "@/assets/logo.svg";

export const NOM_APPLICATION = "CRM Prospection";

/** Logo et nom, en tête d'une page publique. L'image ne porte pas de nom
 *  accessible : le mot est écrit à côté (une seule annonce). */
export function EnTeteApplication() {
  return (
    <div className="flex items-center gap-3">
      <img src={logo} alt="" className="h-10 w-10 flex-shrink-0" />
      <span className="text-lg font-semibold text-foreground">{NOM_APPLICATION}</span>
    </div>
  );
}

/** Pied de page sobre d'une page publique. */
export function PiedDePageApplication() {
  return (
    <footer className="text-center text-xs leading-relaxed text-muted-foreground">
      <p>{NOM_APPLICATION}</p>
    </footer>
  );
}
