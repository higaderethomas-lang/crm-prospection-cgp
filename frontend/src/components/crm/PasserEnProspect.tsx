/**
 * « Passer en prospect » sur la fiche d'un LEAD : le geste a son propre bouton,
 * visible.
 *
 * LA MÊME PORTE QUE « Planifier RDV » de la liste des leads : la modale
 * `PlanifierRDVModal` et la promotion (`POST /leads/{id}/promotion`), qui exige
 * la date du premier rendez-vous ; l'étape d'entrée est toujours R-1. Le statut
 * change (lead devient prospect). Converti, le lead quitte sa fiche de lead pour
 * celle de prospect.
 */
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { UserCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { PlanifierRDVModal, type LeadAPlanifier } from "@/components/crm/PlanifierRDVModal";
import { usePromouvoirLead } from "@/hooks/useCrm";
import { cheminFiche } from "@/lib/chemins";

/** `libelle` : sur l'écran du foyer, le geste nomme le membre (« Passer
 *  <prénom> en prospect »), le geste vivant dans l'en-tête. */
export function PasserEnProspect({ lead, libelle = "Passer en prospect" }: { lead: LeadAPlanifier; libelle?: string }) {
  const [ouvert, setOuvert] = useState(false);
  const promouvoirM = usePromouvoirLead();
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <>
      <Button
        size="sm" variant="outline" className="h-8 shrink-0 gap-1.5 text-xs"
        onClick={() => setOuvert(true)}
      >
        <UserCheck className="h-3.5 w-3.5" />
        {libelle}
      </Button>
      <PlanifierRDVModal
        lead={ouvert ? lead : null}
        onClose={() => setOuvert(false)}
        onConfirm={async (leadId, dateRDV, heureRDV, etape) => {
          await promouvoirM.mutateAsync({
            id: leadId,
            corps: { date_rdv: dateRDV, heure_rdv: heureRDV, etape },
          });
          setOuvert(false);
          // La provenance (search) et l'onglet ouvert (hash) suivent.
          navigate(
            { pathname: cheminFiche("prospect", leadId), search: location.search, hash: location.hash },
            { replace: true },
          );
        }}
      />
    </>
  );
}
