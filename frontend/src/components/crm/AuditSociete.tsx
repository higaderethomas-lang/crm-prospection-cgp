/**
 * L'AUDIT D'UNE SOCIÉTÉ dans « Patrimoine professionnel » (bloc 02) :
 * l'essentiel à plat, le reste sous « Détails ».
 *
 * L'essentiel (raison sociale, activité, % de détention, valorisation) :
 * activité, nature réelle, forme
 * juridique, chiffre d'affaires du dernier exercice clos et valorisation. La
 * raison sociale, le rôle et la détention se saisissent dans l'entête de la
 * ligne (`SocietesRattachees`).
 *
 * Le stockage ne bouge pas : la ligne `societes[]` du bilan, la même que le
 * bilan société édite (`CarteQualification`). Une société RATTACHÉE à une
 * fiche déjà dans l'outil (`societeFicheId`) relit ses chiffres à la source
 * (`bilan_foyer.societes_rattachees_a_jour`).
 *
 * **Les mêmes champs, rattachée ou non** : une société rattachée à un client
 * ou un prospect a les mêmes champs qu'une société non rattachée. Ses champs
 * de société s'écrivent À LA SOURCE, après une courte pause de frappe : la valeur
 * se lit partout, bilan société compris. Le mandat reste propre à la fiche.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";

import ChampMontant from "@/components/commun/ChampMontant";
import { Field, FieldRow } from "@/components/commun/ChampsFiche";
import { ChampFormeJuridique } from "@/components/societe/ChampFormeJuridique";
import { NATURES_SOCIETE } from "@/components/societe/donnees";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { CLES_SOCIETE_A_LA_SOURCE, ecrireAuditSociete } from "@/lib/api";
import { messageErreur } from "@/lib/erreurs";
import {
  LIGNES_EXERCICE_AUDIT, RANG_DERNIER_EXERCICE_CLOS, exercicesDe, type ExerciceSociete,
} from "@/lib/exercices-societe";
import { estHolding } from "@/lib/groupe-societes";
import type { NatureSociete, SocietePro } from "@/pages/FicheClient";

export function AuditSociete({ societe, onChange, toujoursOuvert = false }: {
  societe: SocietePro;
  /** La société ENTIÈRE, corrigée. */
  onChange: (societe: SocietePro) => void;
  /** Sans la capacité d'écrire le dossier, rien ne se replie. */
  toujoursOuvert?: boolean;
}) {
  const [details, setDetails] = useState(false);
  /* Sans la capacité d'écrire le dossier (`toujoursOuvert`), rien ne part. */
  const source = useEcritureALaSource(toujoursOuvert ? undefined : societe.societeFicheId);
  /* LA LIGNE CORRIGÉE, ET SA SOURCE : l'écran montre la frappe tout de suite
     (onChange), la source la reçoit après la pause. */
  const corriger = (corrigee: SocietePro) => {
    onChange(corrigee);
    source.envoyer(societe, corrigee);
  };

  const poser = (champ: keyof SocietePro, valeur: string) => corriger({ ...societe, [champ]: valeur });
  /* Un exercice se modifie par son RANG, jamais par son millésime : deux
     exercices peuvent porter la même année saisie à tort. */
  const poserExercice = (champ: keyof ExerciceSociete, valeur: string) =>
    corriger({
      ...societe,
      exercices: exercicesDe(societe).map((e, r) =>
        r === RANG_DERNIER_EXERCICE_CLOS ? { ...e, [champ]: valeur } : e),
    });
  const dernierClos = exercicesDe(societe)[RANG_DERNIER_EXERCICE_CLOS];
  const ouvert = toujoursOuvert || details;
  const nom = societe.nom || "la société";

  return (
    <div className="space-y-3">
      {source.erreur && (
        <p role="alert" className="typo-erreur-champ">{source.erreur}</p>
      )}
      <FieldRow>
        <Field label="Activité de l'entreprise">
          <Input
            value={societe.activite ?? ""} aria-label={`Activité de ${nom}`}
            onChange={(e) => poser("activite", e.target.value)}
            className="h-9"
          />
        </Field>
        {/* LES DEUX, et pas l'une à la place de l'autre : le métier d'un côté,
            ce qu'est l'entité pour le conseil de l'autre. C'est la nature qui
            ouvre le volet holding. */}
        <Field label="Nature réelle de la société">
          <Select value={societe.nature ?? ""} onValueChange={(v) => poser("nature", v as NatureSociete)}>
            <SelectTrigger className="h-9 text-sm" aria-label={`Nature réelle de ${nom}`}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {NATURES_SOCIETE.map((n) => <SelectItem key={n.cle} value={n.cle}>{n.libelle}</SelectItem>)}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Forme juridique">
          <ChampFormeJuridique value={societe.forme} onChange={(forme) => poser("forme", forme)} nom={nom} />
        </Field>
        {/* LE CA À PLAT, c'est là que se détecte l'opportunité : celui du
            dernier exercice clos, pas une
            case de plus. */}
        {/* L'unité dans la case seulement. */}
        <Field label="Chiffre d'affaires (dernier exercice clos)">
          <ChampMontant
            value={dernierClos.chiffreAffaires} placeholder="€" className="h-9"
            aria-label={`Chiffre d'affaires de ${nom}`}
            onChange={(montant) => poserExercice("chiffreAffaires", montant)}
          />
        </Field>
        <Field label="Valorisation estimée">
          <ChampMontant
            value={societe.valorisation} placeholder="€" className="h-9"
            aria-label={`Valorisation de ${nom}`}
            onChange={(montant) => poser("valorisation", montant)}
          />
        </Field>
      </FieldRow>

      <button
        type="button"
        onClick={() => setDetails((d) => !d)}
        className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1"
        aria-expanded={ouvert}
      >
        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${ouvert ? "rotate-180" : ""}`} />
        Détails
      </button>

      {ouvert && (
        <>
          <div className="space-y-2">
            <p className="typo-section-title">Identification</p>
            <FieldRow>
              <Field label="SIRET (14 chiffres)">
                <Input value={societe.siret ?? ""} onChange={(e) => poser("siret", e.target.value)} className="h-9" />
              </Field>
              <Field label="Date de création">
                <Input value={societe.dateCreation ?? ""} onChange={(e) => poser("dateCreation", e.target.value)} className="h-9" />
              </Field>
              <Field label="Date de clôture (jour et mois)">
                <Input value={societe.dateCloture ?? ""} onChange={(e) => poser("dateCloture", e.target.value)} placeholder="31/12" className="h-9" />
              </Field>
            </FieldRow>
            <FieldRow>
              <Field label="Siège - n° et rue">
                <Input value={societe.siegeAdresse ?? ""} onChange={(e) => poser("siegeAdresse", e.target.value)} className="h-9" />
              </Field>
              <Field label="Code postal">
                <Input value={societe.siegeCodePostal ?? ""} onChange={(e) => poser("siegeCodePostal", e.target.value)} className="h-9" />
              </Field>
              <Field label="Commune">
                <Input value={societe.siegeCommune ?? ""} onChange={(e) => poser("siegeCommune", e.target.value)} className="h-9" />
              </Field>
              <Field label="Banque principale">
                <Input value={societe.banquePrincipale ?? ""} onChange={(e) => poser("banquePrincipale", e.target.value)} className="h-9" />
              </Field>
            </FieldRow>
          </div>

          {/* QUATRE CASES, UN SEUL EXERCICE : le dernier clos, celui dont le CA est à plat.
              Les quatre exercices et les huit lignes se saisissent sur le
              bilan société. */}
          <div className="space-y-2">
            <p className="typo-section-title">Chiffres du dernier exercice clos</p>
            <FieldRow>
              {LIGNES_EXERCICE_AUDIT.map((ligne) => (
                <Field key={ligne.cle} label={ligne.libelle}>
                  <ChampMontant
                    aria-label={ligne.libelle} value={dernierClos[ligne.cle]}
                    onChange={(montant) => poserExercice(ligne.cle, montant)}
                    placeholder="€" className="h-9"
                  />
                </Field>
              ))}
            </FieldRow>
          </div>

          {/* Le volet holding ne s'affiche que sur une holding. */}
          {estHolding(societe) && (
            <div className="space-y-2">
              <p className="typo-section-title">Si holding</p>
              <FieldRow>
                <Field label="Revenus d'activité commerciale directe (N-1)">
                  <ChampMontant value={societe.holdingRevenusCommerciaux ?? ""} onChange={(m) => poser("holdingRevenusCommerciaux", m)} placeholder="€" className="h-9" />
                </Field>
                <Field label="Revenus de dividendes (N-1)">
                  <ChampMontant value={societe.holdingRevenusDividendes ?? ""} onChange={(m) => poser("holdingRevenusDividendes", m)} placeholder="€" className="h-9" />
                </Field>
                <Field label="Part commerciale (% du CA)">
                  <Input value={societe.holdingPartCommerciale ?? ""} onChange={(e) => poser("holdingPartCommerciale", e.target.value)} className="h-9" />
                </Field>
              </FieldRow>
            </div>
          )}

          <div className="space-y-2">
            <p className="typo-section-title">Ce que la société fait remonter</p>
            <Field label="Flux">
              <Textarea
                value={societe.remontees ?? ""} rows={3} className="text-sm"
                onChange={(e) => poser("remontees", e.target.value)}
              />
            </Field>
          </div>

          {/* LE MANDAT SOCIAL, EN SECONDAIRE : le statut compte davantage
              que le mandat. */}
          <div className="space-y-2">
            <p className="typo-section-title">Mandat social</p>
            <FieldRow>
              <Field label="Mandat exercé (facultatif)">
                <Input value={societe.mandatExerce ?? ""} onChange={(e) => poser("mandatExerce", e.target.value)} className="h-9" />
              </Field>
            </FieldRow>
          </div>
        </>
      )}
    </div>
  );
}

/** Pause de frappe avant d'écrire à la source : une écriture par champ saisi,
 *  pas une par touche. */
const PAUSE_AVANT_ECRITURE_MS = 800;

type Attente = Record<string, unknown> & {
  exercices?: Record<string, Record<string, string>>;
};

/** Ce qui a changé entre deux états de la ligne, en champs de la SOCIÉTÉ.
 *  Les exercices, case par case : renvoyer le tableau entier effacerait un
 *  exercice corrigé entre-temps sur le bilan société. */
function changements(avant: SocietePro, apres: SocietePro): Attente {
  const champs: Attente = {};
  for (const cle of CLES_SOCIETE_A_LA_SOURCE) {
    if (cle === "exercices") continue;
    const valeur = apres[cle as keyof SocietePro];
    if (valeur !== avant[cle as keyof SocietePro]) champs[cle] = valeur ?? "";
  }
  const exAvant = exercicesDe(avant);
  exercicesDe(apres).forEach((exercice, rang) => {
    for (const [champ, valeur] of Object.entries(exercice)) {
      if (valeur !== (exAvant[rang] as Record<string, unknown>)?.[champ]) {
        champs.exercices = champs.exercices ?? {};
        champs.exercices[String(rang)] = {
          ...champs.exercices[String(rang)], [champ]: String(valeur ?? ""),
        };
      }
    }
  });
  return champs;
}

/** Deux attentes réunies, la plus récente l'emportant champ par champ. */
function reunir(ancienne: Attente, recente: Attente): Attente {
  const exercices = { ...(ancienne.exercices ?? {}) };
  for (const [rang, cases] of Object.entries(recente.exercices ?? {})) {
    exercices[rang] = { ...exercices[rang], ...cases };
  }
  const reunie: Attente = { ...ancienne, ...recente };
  if (Object.keys(exercices).length > 0) reunie.exercices = exercices;
  return reunie;
}

/**
 * L'écriture à la source d'une société rattachée. Ne garde que
 * les champs DE LA SOCIÉTÉ qui ont changé, les regroupe pendant la frappe, et
 * part à la pause.
 *
 * - **Une écriture en vol à la fois** : la suivante part à la réponse, sans
 *   quoi la plus ancienne pouvait arriver la dernière et gagner.
 * - **Un échec ne perd rien** : les champs refusés reviennent en attente
 *   (sous ce qui a été saisi depuis), l'erreur reste affichée tant qu'il en
 *   reste, et la saisie suivante les renvoie.
 * - Ce qui attend part au démontage, et à la fermeture de l'onglet
 *   (`pagehide`, `keepalive`).
 *
 * Sans `societeFicheId`, ne fait rien : la ligne est la source.
 */
function useEcritureALaSource(societeFicheId: string | undefined) {
  const qc = useQueryClient();
  const enAttente = useRef<Attente>({});
  const enVol = useRef(false);
  const minuterie = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  const partir = useCallback((keepalive = false) => {
    minuterie.current = null;
    if (!societeFicheId || enVol.current) return;
    const champs = enAttente.current;
    if (Object.keys(champs).length === 0) return;
    enAttente.current = {};
    enVol.current = true;
    let echec = false;
    ecrireAuditSociete(societeFicheId, champs, { keepalive })
      .then(() => {
        setErreur(null);
        /* La fiche du dirigeant en cache est périmée : y revenir doit
           relire la valeur écrite. Toutes les fiches : sur un foyer, le
           dirigeant se lit dans le bilan du porteur. */
        qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
      })
      .catch((e) => {
        echec = true;
        enAttente.current = reunir(champs, enAttente.current);
        setErreur(messageErreur(e, "La société n'a pas pu être mise à jour à la source."));
      })
      .finally(() => {
        enVol.current = false;
        /* Ce qui s'est accumulé pendant le vol part maintenant, sauf après
           un échec : il attend la prochaine saisie, plutôt que de boucler. */
        if (!echec && !keepalive && !minuterie.current && Object.keys(enAttente.current).length > 0) {
          minuterie.current = setTimeout(() => partir(), PAUSE_AVANT_ECRITURE_MS);
        }
      });
  }, [societeFicheId, qc]);

  useEffect(() => {
    const sortie = () => partir(true);
    window.addEventListener("pagehide", sortie);
    return () => {
      window.removeEventListener("pagehide", sortie);
      if (minuterie.current) clearTimeout(minuterie.current);
      partir();
    };
  }, [partir]);

  const envoyer = (avant: SocietePro, apres: SocietePro) => {
    if (!societeFicheId) return;
    const champs = changements(avant, apres);
    if (Object.keys(champs).length === 0) return;
    enAttente.current = reunir(enAttente.current, champs);
    if (minuterie.current) clearTimeout(minuterie.current);
    minuterie.current = setTimeout(() => partir(), PAUSE_AVANT_ECRITURE_MS);
  };

  return { envoyer, erreur };
}
