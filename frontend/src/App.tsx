import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";
import RetourEnHautDePage from "@/components/commun/RetourEnHautDePage";
import FicheSociete from "@/pages/FicheSociete";
import { TooltipProvider } from "@/components/ui/tooltip";
import AppLayout from "@/components/AppLayout";
import GardeAuth from "@/components/GardeAuth";
import { optionsClientRequetes } from "@/lib/requetes";
import Login from "@/pages/Login";
import ChangerMotDePasse from "@/pages/ChangerMotDePasse";
import CRM from "@/pages/CRM";
import MonCabinet from "@/pages/MonCabinet";
import FicheClient from "@/pages/FicheClient";
import DepotPieces from "@/pages/DepotPieces";
import DepotIntrouvable from "@/pages/DepotIntrouvable";
import Reglages from "@/pages/Reglages";
import SuiviSignatures from "@/pages/SuiviSignatures";
import NotFound from "./pages/NotFound";

// Remonte la fiche quand l'identifiant change, pour ne pas garder les données
// de la fiche précédente.
function FicheClientWrapper() {
  const { id } = useParams<{ id: string }>();
  return <FicheClient key={id} />;
}

// Même remontage pour une société : ses saisies en attente portent sur CETTE
// société, et ne doivent pas suivre vers la suivante.
function FicheSocieteWrapper() {
  const { id } = useParams<{ id: string }>();
  return <FicheSociete key={id} />;
}

// Pas de nouvel essai sur un 404 ni un 403 (`lib/requetes.ts`).
const queryClient = new QueryClient(optionsClientRequetes());

const App = () => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <BrowserRouter>
        {/* Une nouvelle page repart du haut. */}
        <RetourEnHautDePage />
        <Routes>
          <Route path="/login" element={<Login />} />
          {/* Portail public de dépôt de pièces : hors GardeAuth comme /login,
              le client final n'a pas de compte. Ses appels passent par
              api-depot-public, jamais api-core. */}
          <Route path="/depot/:jeton" element={<DepotPieces />} />
          {/* Toute autre adresse sous `/depot` reste au portail : elle ne doit
              pas tomber dans le `*` du CRM, sous GardeAuth. */}
          <Route path="/depot/*" element={<DepotIntrouvable />} />
          <Route element={<GardeAuth />}>
            <Route path="/changer-mot-de-passe" element={<ChangerMotDePasse />} />
            <Route element={<AppLayout />}>
              <Route path="/" element={<Navigate to="/crm" replace />} />
              <Route path="/crm" element={<CRM />} />
              <Route path="/suivi-signatures" element={<SuiviSignatures />} />
              <Route path="/mon-cabinet" element={<MonCabinet />} />
              <Route path="/reglages" element={<Reglages />} />
              {/* Lead et prospect partagent la même fiche, qui ne lit que
                  l'identifiant. */}
              <Route path="/lead/:id/fiche" element={<FicheClientWrapper />} />
              <Route path="/prospect/:id/fiche" element={<FicheClientWrapper />} />
              {/* La fiche d'une personne morale : écran à part. */}
              <Route path="/societe/:id/fiche" element={<FicheSocieteWrapper />} />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Route>
        </Routes>
      </BrowserRouter>
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;
