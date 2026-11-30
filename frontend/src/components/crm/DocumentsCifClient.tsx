/**
 * Les documents CIF du client, sous ceux de la conformité client : les
 * conditions de la mission, la lettre de mission et la convention RTO.
 *
 * RIEN POUR UN CABINET SANS CIF : la liste des documents du client dit si
 * son cabinet est CIF (`cabinet_cif`) ; sans lui, ce composant ne rend rien et
 * ne lit rien de plus : un cabinet COA seul garde l'écran et les requêtes
 * d'avant. La convention RTO est facultative : elle se propose, elle ne compte
 * pas parmi les étapes du dossier.
 *
 * LES CONDITIONS DE LA MISSION se règlent AVANT de générer la lettre : elles
 * partent pré-remplies avec celles du cabinet (« Mon cabinet ») et
 * s'enregistrent dans le dossier du client (`donnees.mission_cif`), que la
 * lettre de mission préfère à celles du cabinet.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";

import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { clesCrm } from "@/hooks/useCrm";
import { useEcritureDossier } from "@/hooks/useMoi";
import { MODES_MISSION_CIF, type ConditionsMissionCif } from "@/lib/api-conformite-cabinet";
import {
  enregistrerMissionCif, libellesTypeReglementaire, lireMissionCif, type MissionCifClient,
} from "@/lib/api-reglementaire";
import { NOM_RAPPORT_PAR_DEFAUT } from "@/lib/nom-rapport";

/** Sans conditions ni au dossier ni au cabinet : une mission d'un an, suivie. */
const PAR_DEFAUT: ConditionsMissionCif = {
  mode_remuneration: "honoraires", honoraires_montant: "", duree_mois: 12, suivi_periodique: true,
};

const CLASSE_SELECT = "flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm";

function ConditionsMission({ personneId, mission, lecture }: {
  personneId: string;
  mission: MissionCifClient;
  lecture: boolean;
}) {
  const qc = useQueryClient();
  const depart = mission.conditions_client ?? mission.conditions_cabinet ?? PAR_DEFAUT;
  const [mode, setMode] = useState(depart.mode_remuneration);
  const [montant, setMontant] = useState(depart.honoraires_montant);
  const [duree, setDuree] = useState(String(depart.duree_mois));
  const [suivi, setSuivi] = useState(depart.suivi_periodique);
  const [occupe, setOccupe] = useState(false);
  const { compteRendu, fait, refus, effacer } = useCompteRendu();

  const independant = mission.conseil_cif_independant === true;
  const dureeMois = Number(duree);
  const dureeValide = Number.isInteger(dureeMois) && dureeMois > 0;
  const refusMode = independant && mode !== "honoraires"
    ? "Un conseil indépendant n'est rémunéré que par honoraires."
    : null;
  /* Même règle que la fiche du cabinet et le serveur : avec des honoraires,
     un montant, sinon la lettre imprimerait « d'un montant de , ». */
  const refusMontant = mode !== "commissions" && !montant.trim()
    ? "Le montant des honoraires est requis avec des honoraires."
    : null;

  async function enregistrer() {
    effacer();
    setOccupe(true);
    try {
      const lu = await enregistrerMissionCif(personneId, {
        mode_remuneration: mode, honoraires_montant: montant.trim(), duree_mois: dureeMois,
        suivi_periodique: suivi,
      });
      qc.setQueryData(clesCrm.missionCif(personneId), lu);
      fait("Conditions enregistrées : la lettre de mission les reprendra.");
    } catch (e) {
      refus(e, "Les conditions de la mission n'ont pas pu être enregistrées.");
    } finally {
      setOccupe(false);
    }
  }

  return (
    <section aria-label="Conditions de la mission" className="space-y-3 rounded-lg border p-3">
      <div>
        <h3 className="typo-section-title">Conditions de la mission</h3>
        <p className="text-xs text-muted-foreground">
          {mission.conditions_client
            ? "Propres à ce client, reprises par la lettre de mission."
            : "Reprises de la fiche du cabinet : ajustez-les pour ce client avant de générer la lettre de mission."}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="space-y-1">
          <Label htmlFor={`mission-mode-${personneId}`} className="text-xs">Mode de rémunération</Label>
          <select
            id={`mission-mode-${personneId}`} className={CLASSE_SELECT} value={mode} disabled={lecture}
            onChange={(e) => setMode(e.target.value as ConditionsMissionCif["mode_remuneration"])}
          >
            {MODES_MISSION_CIF.map(([code, nom]) => <option key={code} value={code}>{nom}</option>)}
          </select>
          {refusMode && <p role="alert" className="typo-erreur-champ">{refusMode}</p>}
        </div>
        <div className="space-y-1">
          <Label htmlFor={`mission-montant-${personneId}`} className="text-xs">Montant des honoraires</Label>
          <Input
            id={`mission-montant-${personneId}`} value={montant} disabled={lecture}
            placeholder="900 € HT" aria-invalid={refusMontant !== null}
            onChange={(e) => setMontant(e.target.value)}
          />
          {refusMontant && !lecture && <p role="alert" className="typo-erreur-champ">{refusMontant}</p>}
        </div>
        <div className="space-y-1">
          <Label htmlFor={`mission-duree-${personneId}`} className="text-xs">Durée (mois)</Label>
          <Input
            id={`mission-duree-${personneId}`} inputMode="numeric" value={duree} disabled={lecture}
            aria-invalid={!dureeValide}
            onChange={(e) => setDuree(e.target.value.replace(/\D/g, ""))}
          />
        </div>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input
          className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={suivi} disabled={lecture}
          onChange={(e) => setSuivi(e.target.checked)}
        />
        Suivi périodique
      </label>
      <CompteRendu valeur={compteRendu} />
      {!lecture && (
        <div className="flex justify-end">
          <Button
            size="sm" variant="outline" disabled={occupe || !dureeValide || refusMode !== null || refusMontant !== null}
            onClick={() => void enregistrer()}
          >
            {occupe && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" aria-hidden="true" />}
            Enregistrer les conditions
          </Button>
        </div>
      )}
    </section>
  );
}

export function DocumentsCifClient({ personneId, cabinetCif }: {
  personneId: string;
  /** Le cabinet du client est CIF (`cabinet_cif` de la liste des documents). */
  cabinetCif: boolean;
}) {
  const ecritureDossier = useEcritureDossier();
  const mission = useQuery({
    queryKey: clesCrm.missionCif(personneId),
    queryFn: () => lireMissionCif(personneId),
    enabled: cabinetCif,
  });
  // Pas de CIF, ou la lecture n'a pas répondu : rien de plus qu'avant.
  if (!cabinetCif || !mission.data?.cabinet_cif) return null;
  const libelles = libellesTypeReglementaire(NOM_RAPPORT_PAR_DEFAUT);
  return (
    <div className="space-y-3 px-4 py-3 sm:px-6" data-testid="documents-cif">
      <ConditionsMission personneId={personneId} mission={mission.data} lecture={!ecritureDossier} />
      <DocumentReglementaireCard
        personneId={personneId} type="lettre_mission" titre={libelles.lettre_mission} replieParDefaut
      />
      <DocumentReglementaireCard
        personneId={personneId} type="convention_rto" titre={libelles.convention_rto} replieParDefaut
      />
    </div>
  );
}
