/**
 * Garde de route : lit la session (le jeton du `localStorage`), s'abonne à
 * ses changements (déconnexion, 401 du serveur, autre onglet) et redirige vers
 * /login en mémorisant la destination initiale. Un compte au mot de passe
 * provisoire (`doit_changer_mdp` dans le jeton) est mené à
 * /changer-mot-de-passe avant toute autre page.
 *
 * Sans session, la garde tente d'abord la connexion automatique
 * (`CONNEXION_AUTOMATIQUE` côté serveur) ; refusée, elle renvoie au login.
 */
import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import {
  abonnerSession,
  connexionAutomatique,
  doitChangerMotDePasse,
  lireSession,
  type Session,
} from "@/lib/auth";

// Un seul essai par montage : après une déconnexion ou un 401, la garde
// renvoie au login au lieu de rouvrir la session d'elle-même.
type EssaiAutomatique = "en_cours" | "refuse" | "fait";

function GardeAuth() {
  const [session, setSession] = useState<Session | null>(() => lireSession());
  const [essai, setEssai] = useState<EssaiAutomatique | null>(null);
  const location = useLocation();

  useEffect(() => abonnerSession(setSession), []);

  useEffect(() => {
    if (session || essai !== null) return;
    setEssai("en_cours");
    void connexionAutomatique().then((ouverte) => {
      // Ouverte : `poserJeton` a notifié l'abonnement, la session arrive.
      setEssai(ouverte ? "fait" : "refuse");
    });
  }, [session, essai]);

  if (!session) {
    if (essai === null || essai === "en_cours") return null;
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (doitChangerMotDePasse(session) && location.pathname !== "/changer-mot-de-passe") {
    return <Navigate to="/changer-mot-de-passe" replace />;
  }

  return <Outlet />;
}

export default GardeAuth;
