/**
 * La pastille de statut d'un lead et son menu d'appel. Le statut n'est pas
 * choisi dans une liste, il DÉCOULE de l'appel qu'on enregistre (journal des
 * appels).
 *
 * Menu : « Annuler la dernière action » (s'il y a un appel), le groupe « A
 * décroché » (5 résultats, un formulaire chacun) et « N'a pas décroché » (3,
 * enregistrés en un clic).
 *
 * « RDV PRIS » OUVRE LA PLANIFICATION DU KANBAN : la semaine du conseiller,
 * l'heure et le mail de confirmation (`PlanifierRDVModal`), plus un
 * `datetime-local` nu. La confirmation passe par la promotion au R-1 : elle écrit
 * elle-même l'appel « RDV » du journal et fait du lead un prospect, en un geste.
 *
 * Un lead BLOQUÉ (pas intéressé depuis moins de deux mois, ou opposition)
 * montre une pastille rouge qui ne s'ouvre pas : le serveur refuserait de
 * toute façon (409 `lead_bloque`). L'annulation de la dernière action reste
 * possible depuis la fiche.
 */
import { useState } from "react";
import { Lock, Undo2 } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { FormulaireAppel, type SaisieAppel } from "@/components/crm/FormulaireAppel";
import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { useAnnulerDernierAppel, useEnregistrerAppel, usePromouvoirLead } from "@/hooks/useCrm";
import { messageErreur } from "@/lib/erreurs";
import { nomComplet } from "@/lib/noms";
import {
  CLASSE_PASTILLE, RESULTATS_APPEL, STATUTS_LEAD, resultatAppel,
} from "@/lib/statuts-lead";
import { dateCourte } from "@/lib/formats";
import type { Lead, ResultatAppel, StatutLead } from "@/lib/api-types";

export function PastilleStatutLead({ statut, className = "" }: {
  statut: StatutLead;
  className?: string;
}) {
  const def = STATUTS_LEAD.find((s) => s.code === statut) ?? STATUTS_LEAD[0];
  return (
    <span className={`statut-pastille ${CLASSE_PASTILLE[def.ton]} ${className}`}>
      <i aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
      {def.libelle}
    </span>
  );
}

export function StatutLeadMenu({ lead, nom, disabled = false, onFait }: {
  lead: Lead;
  /** Le nom du lead : sans lui, chaque ligne annonçait le même statut à un
   *  lecteur d'écran, sans dire de qui (R-UI-11). */
  nom?: string;
  disabled?: boolean;
  /** Appelé après un appel enregistré ou annulé, avec la phrase à afficher. */
  onFait?: (message: string) => void;
}) {
  const [ouvert, setOuvert] = useState(false);
  const [formulaire, setFormulaire] = useState<ResultatAppel | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [planifier, setPlanifier] = useState(false);
  const enregistrer = useEnregistrerAppel();
  const annuler = useAnnulerDernierAppel();
  const promouvoir = usePromouvoirLead();

  if (lead.opposition) {
    return (
      <span className={`statut-pastille ${CLASSE_PASTILLE.red}`}>
        <Lock aria-hidden className="h-3 w-3" />Opposition
      </span>
    );
  }
  if (lead.bloque_jusqu_au) {
    /* La date SOUS la pastille, au format des listes : « Bloqué · rappel
       le 23/01 » d'un tenant faisait 176 px, la colonne la plus large du
       tableau, et taisait l'année d'un rappel qui tombe souvent l'an
       prochain. */
    return (
      <span className="inline-flex flex-col items-start gap-1">
        <span className={`statut-pastille ${CLASSE_PASTILLE.red}`}>
          <Lock aria-hidden className="h-3 w-3" />Bloqué
        </span>
        <span className="text-xs text-muted-foreground">Rappel le {dateCourte(lead.bloque_jusqu_au)}</span>
      </span>
    );
  }
  if (disabled) return <PastilleStatutLead statut={lead.statut_lead} />;

  const fermer = () => {
    setOuvert(false);
    setFormulaire(null);
    setErreur(null);
  };

  const envoyer = async (resultat: ResultatAppel, saisie: SaisieAppel = {}) => {
    setErreur(null);
    try {
      await enregistrer.mutateAsync({ id: lead.id, corps: { resultat, ...saisie } });
      onFait?.(`Appel enregistré : ${resultatAppel(resultat).libelle}.`);
      fermer();
    } catch (e) {
      setErreur(messageErreur(e, "Erreur lors de l'enregistrement de l'appel."));
    }
  };

  const retirer = async () => {
    setErreur(null);
    try {
      await annuler.mutateAsync(lead.id);
      onFait?.("Dernière action annulée.");
      fermer();
    } catch (e) {
      setErreur(messageErreur(e, "Erreur lors de l'annulation."));
    }
  };

  const enCours = enregistrer.isPending || annuler.isPending;
  const option = (code: ResultatAppel) => {
    const def = resultatAppel(code);
    return (
      <button
        key={code} type="button" disabled={enCours}
        className="block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-muted disabled:opacity-50"
        onClick={() => {
          if (code === "rdv") {
            fermer();
            setPlanifier(true);
          } else if (def.exigeDate || def.exigeCommentaire || def.confirmation) setFormulaire(code);
          else void envoyer(code);
        }}
      >
        {def.libelle}
      </button>
    );
  };
  const entete = "px-3 pb-1 pt-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground";

  return (
    <>
    <Popover open={ouvert} onOpenChange={(o) => (o ? setOuvert(true) : fermer())}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`Statut de ${nom ?? "ce lead"} : ${STATUTS_LEAD.find((s) => s.code === lead.statut_lead)?.libelle ?? ""}`}
          className="rounded-full transition-transform hover:scale-[1.03] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <PastilleStatutLead statut={lead.statut_lead} />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 p-2" onClick={(e) => e.stopPropagation()}>
        {formulaire ? (
          <FormulaireAppel
            resultat={formulaire}
            enCours={enCours}
            onRetour={() => { setFormulaire(null); setErreur(null); }}
            onValider={(saisie) => void envoyer(formulaire, saisie)}
          />
        ) : (
          <div>
            {lead.dernier_appel && (
              <button
                type="button" disabled={enCours}
                className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium hover:bg-muted disabled:opacity-50"
                onClick={() => void retirer()}
              >
                <Undo2 aria-hidden className="h-3.5 w-3.5" />Annuler la dernière action
              </button>
            )}
            <p className={entete}>A décroché</p>
            {RESULTATS_APPEL.filter((r) => r.decroche).map((r) => option(r.code))}
            <p className={entete}>N'a pas décroché</p>
            {RESULTATS_APPEL.filter((r) => !r.decroche).map((r) => option(r.code))}
          </div>
        )}
        {erreur && <p role="alert" className="px-3 pt-2 typo-erreur-champ">{erreur}</p>}
      </PopoverContent>
    </Popover>
    {/* Le refus se lit dans la modale (elle le porte) ; le succès dans le
        compte rendu de l'écran, le lead quittant la liste. */}
    <PlanifierRDVModal
      lead={planifier ? lead : null}
      onClose={() => setPlanifier(false)}
      onConfirm={async (leadId, dateRDV, heureRDV, etape) => {
        await promouvoir.mutateAsync({
          id: leadId, corps: { date_rdv: dateRDV, heure_rdv: heureRDV, etape },
        });
        setPlanifier(false);
        onFait?.(`RDV pris : ${nom ?? nomComplet(lead.prenom, lead.nom)} passe en prospect au R-1.`);
      }}
    />
    </>
  );
}
