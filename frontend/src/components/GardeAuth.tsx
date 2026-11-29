/**
 * Garde de route : lit la session (le jeton du `localStorage`), s'abonne à
 * ses changements (déconnexion, 401 du serveur, autre onglet) et redirige vers
 * /login en mémorisant la destination initiale. Un compte au mot de passe
 * provisoire (`doit_changer_mdp` dans le jeton) est mené à
 * /changer-mot-de-passe avant toute autre page.
 */
import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { abonnerSession, doitChangerMotDePasse, lireSession, type Session } from "@/lib/auth";

function GardeAuth() {
  const [session, setSession] = useState<Session | null>(() => lireSession());
  const location = useLocation();

  useEffect(() => abonnerSession(setSession), []);

  if (!session) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (doitChangerMotDePasse(session) && location.pathname !== "/changer-mot-de-passe") {
    return <Navigate to="/changer-mot-de-passe" replace />;
  }

  return <Outlet />;
}

export default GardeAuth;
