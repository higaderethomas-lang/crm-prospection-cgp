/**
 * Le formulaire des informations d'un cabinet (fiche réglementaire du DER).
 *
 * Un seul formulaire, deux portes : la fiche cabinet de l'admin groupe
 * (`/admin/cabinet/:id`) et « Mon cabinet », où le titulaire saisit lui-même
 * sa fiche réglementaire. `avecRattachement` distingue les deux : réseau,
 * statut et agréments sont réservés à l'admin groupe, et le serveur refuse ces
 * champs à un titulaire. Un champ qu'on ne peut pas enregistrer ne s'affiche
 * pas.
 *
 * Six sections, dans l'ordre du document d'entrée en relation : identité,
 * immatriculations et conseil, assurance et garantie, rémunération et liens,
 * réclamations et médiation, données personnelles. Un cabinet CIF en a deux
 * de plus, après la rémunération : « Mission CIF » (les conditions par
 * défaut de la lettre de mission, ajustables par client) et « Convention
 * RTO » (sa rémunération et son barème). Un cabinet COA seul ne les voit pas.
 *
 * Le PATCH ne porte que les champs modifiés : envoyer l'état complet
 * écraserait une valeur qu'un autre écran vient de changer, et ferait porter à
 * ce formulaire des champs qu'il n'a pas édités.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { isoAujourdhui } from "@/lib/date-locale";
import { refusEmail, refusTelephone } from "@/lib/saisie-contact";
import {
  modifierCabinetAdmin,
  type CabinetDetail, type CategorieCourtier,
  type LigneBaremeRto, type ModeRemuneration, type NiveauConseil, type PatchCabinetCorps,
  type RtoRemuneration, type StatutCabinet,
} from "@/lib/api-administration";
import { MODES_MISSION_CIF, type ConditionsMissionCif } from "@/lib/api-conformite-cabinet";
import {
  LIBELLES_CATEGORIE, LIBELLES_MODE_REMUNERATION, LIBELLES_NIVEAU,
} from "@/components/administration/FicheCabinet";
import { ChampDateIso } from "@/components/commun/ChampDate";

const FORMES_JURIDIQUES = ["SAS", "SASU", "SARL", "EURL", "SA", "EI"];

/** Les modes de rémunération, dans l'ordre du DER (migration 0146) : le
 *  cabinet en coche un ou plusieurs, « combinaison » n'est plus une valeur,
 *  c'est la coche des deux premiers. */
const MODES_REMUNERATION: ModeRemuneration[] = ["honoraires", "commission", "autre"];

/** Formes juridiques courantes, plus celle déjà enregistrée si elle est autre. */
function formesAvec(valeur: string | null): string[] {
  if (!valeur || FORMES_JURIDIQUES.includes(valeur)) return FORMES_JURIDIQUES;
  return [valeur, ...FORMES_JURIDIQUES];
}

/** Texte du formulaire vers le corps PATCH : le vide est un effacement. */
const texteOuNul = (valeur: string): string | null => valeur.trim() || null;

/** Les champs texte de la fiche, tels que le serveur les nomme : un seul
 *  tableau pour l'état du formulaire et pour le diff du PATCH. */
const CHAMPS_TEXTE = [
  "nom_commercial", "forme_juridique", "siren", "rcs", "code_naf", "adresse",
  "telephone", "email", "site_internet", "code_orias", "numero_cncef",
  "date_adhesion", "rcp_assureur", "rcp_numero_police", "rcp_date_expiration",
  "rcp_date_debut",
  "garantie_financiere_assureur", "garantie_financiere_numero",
  "remuneration_precision", "liens_financiers", "reclamation_adresse",
  "reclamation_email", "reclamation_responsable", "reclamation_procedure_url",
  "mediateur_nom", "mediateur_adresse", "mediateur_email", "mediateur_site",
  "rgpd_responsable", "rgpd_dpo",
] as const;
type ChampTexte = (typeof CHAMPS_TEXTE)[number];

type Champs = Record<ChampTexte, string> & {
  nom: string;
  capital_social: string;
  /* Les plafonds de la RC pro (DER en tableau) : des montants,
     saisis et refusés comme le capital social. */
  rcp_montant_sinistre: string;
  rcp_montant_annee: string;
  categorie_courtier: CategorieCourtier | "";
  niveau_conseil: NiveauConseil | "";
  encaisse_des_fonds: boolean;
  /* Les sur-commissions (migration 0146) : la case, et le texte qui
     s'imprimera. Le formulaire part de la mention servie, défaut compris :
     le cabinet corrige un texte, il n'en écrit pas un depuis rien. */
  percoit_sur_commissions: boolean;
  mention_sur_commissions: string;
  /* Les modes retenus (migration 0146), dans l'ordre de
     `MODES_REMUNERATION` : le diff du PATCH compare deux listes, elles
     doivent être rangées de la même façon des deux côtés. */
  modes_remuneration: ModeRemuneration[];
  statut: StatutCabinet;
  agrement_coa: boolean;
  agrement_carte_t: boolean;
  /* CIF : les conditions par défaut de la mission, en texte le temps de la
     saisie (vide = non renseigné), et la RTO. */
  mission_mode: ConditionsMissionCif["mode_remuneration"] | "";
  mission_montant: string;
  mission_duree: string;
  mission_suivi: boolean;
  rto_remuneration: RtoRemuneration | "";
  rto_bareme: LigneBaremeRto[];
};

function champsDe(cabinet: CabinetDetail): Champs {
  const textes = Object.fromEntries(
    // Les dates arrivent en ISO court, format attendu par `input[date]`.
    CHAMPS_TEXTE.map((champ) => [champ, cabinet[champ] ?? ""]),
  ) as Record<ChampTexte, string>;
  return {
    ...textes,
    nom: cabinet.nom,
    capital_social: cabinet.capital_social === null ? "" : String(cabinet.capital_social),
    rcp_montant_sinistre:
      cabinet.rcp_montant_sinistre === null ? "" : String(cabinet.rcp_montant_sinistre),
    rcp_montant_annee:
      cabinet.rcp_montant_annee === null ? "" : String(cabinet.rcp_montant_annee),
    categorie_courtier: cabinet.categorie_courtier ?? "",
    niveau_conseil: cabinet.niveau_conseil ?? "",
    encaisse_des_fonds: cabinet.encaisse_des_fonds,
    percoit_sur_commissions: cabinet.percoit_sur_commissions,
    mention_sur_commissions: cabinet.mention_sur_commissions,
    modes_remuneration: MODES_REMUNERATION.filter(
      (mode) => cabinet.modes_remuneration.includes(mode),
    ),
    statut: cabinet.statut,
    agrement_coa: cabinet.agrement_coa,
    agrement_carte_t: cabinet.agrement_carte_t,
    mission_mode: cabinet.conditions_mission_cif?.mode_remuneration ?? "",
    mission_montant: cabinet.conditions_mission_cif?.honoraires_montant ?? "",
    mission_duree: cabinet.conditions_mission_cif ? String(cabinet.conditions_mission_cif.duree_mois) : "",
    mission_suivi: cabinet.conditions_mission_cif?.suivi_periodique ?? false,
    rto_remuneration: cabinet.rto_remuneration ?? "",
    rto_bareme: cabinet.rto_bareme ?? [],
  };
}

/** Les conditions de mission saisies : un objet complet, rien (tout vide), ou
 *  le motif du refus (saisie partielle, indépendant hors honoraires). */
function missionSaisie(
  champs: Champs, independant: boolean,
): { conditions: ConditionsMissionCif | null; refus: string | null } {
  const montant = champs.mission_montant.trim();
  const duree = champs.mission_duree.trim();
  if (!champs.mission_mode && !montant && !duree) return { conditions: null, refus: null };
  const dureeMois = Number(duree);
  if (!champs.mission_mode || !Number.isInteger(dureeMois) || dureeMois <= 0
    || (champs.mission_mode !== "commissions" && !montant)) {
    return {
      conditions: null,
      refus: "Mission CIF : renseignez le mode de rémunération, le montant des honoraires et la durée en mois.",
    };
  }
  if (independant && champs.mission_mode !== "honoraires") {
    return { conditions: null, refus: "Mission CIF : un conseil indépendant n'est rémunéré que par honoraires." };
  }
  return {
    conditions: {
      mode_remuneration: champs.mission_mode, honoraires_montant: montant,
      duree_mois: dureeMois, suivi_periodique: champs.mission_suivi,
    },
    refus: null,
  };
}

/* LES FORMATS DE LA FICHE. SIREN `ABC`, ORIAS `x`, site `pas une url`
   partiraient jusqu'au DER. Le serveur refuse
   (source de vérité, `schemas/administration.py`) ; l'écran le dit AVANT,
   sous le champ. Recopie de ses règles, sans en ajouter. Seul ce qui CHANGE
   est contrôlé : une valeur fausse déjà en base s'affiche, se corrige, et
   n'empêche pas d'enregistrer un autre champ. */
const MOTIF_ADRESSE_WEB =
  /^(https?:\/\/)?([^\s/@:.?#]+\.)+[A-Za-z]{2,}(:\d+)?([/?#]\S*)?$/i;

const chiffres = (nombre: number) => (valeur: string): string | null =>
  /^\d+$/.test(valeur.replace(/\s/g, "")) && valeur.replace(/\s/g, "").length === nombre
    ? null
    : `${nombre} chiffres attendus.`;

const adresseWeb = (valeur: string): string | null =>
  MOTIF_ADRESSE_WEB.test(valeur.trim())
    ? null
    : "Adresse web invalide (exemple : https://www.cabinet.fr).";

const FORMATS: Partial<Record<ChampTexte, (valeur: string) => string | null>> = {
  siren: chiffres(9),
  code_orias: chiffres(8),
  telephone: refusTelephone,
  email: refusEmail,
  reclamation_email: refusEmail,
  mediateur_email: refusEmail,
  site_internet: adresseWeb,
  reclamation_procedure_url: adresseWeb,
  mediateur_site: adresseWeb,
  // Nomenclature NAF rév. 2, point facultatif.
  code_naf: (valeur) =>
    /^\d{2}\.?\d{2}[A-Z]$/i.test(valeur.replace(/\s/g, ""))
      ? null
      : "4 chiffres et une lettre attendus (exemple : 6622Z).",
  date_adhesion: (valeur) =>
    valeur > isoAujourdhui() ? "Ne peut pas être dans le futur." : null,
};

/** Intitulés de l'écran pour un refus du serveur : jamais « capital_social
 *  doit valoir au moins 0 » sous la fiche. */
const LIBELLES: Record<string, string> = {
  nom: "Raison sociale",
  capital_social: "Capital social",
  siren: "SIREN",
  code_naf: "Code NAF",
  code_orias: "Code ORIAS",
  telephone: "Téléphone",
  email: "Email du cabinet",
  site_internet: "Site internet",
  date_adhesion: "Date d'adhésion",
  rcp_date_debut: "Début de garantie RCP",
  rcp_date_expiration: "Expiration RCP",
  rcp_montant_sinistre: "Plafond par sinistre",
  rcp_montant_annee: "Plafond par année",
  reclamation_email: "Email du service réclamation",
  reclamation_procedure_url: "Procédure de réclamation",
  mediateur_email: "Email du médiateur",
  mediateur_site: "Site du médiateur",
  mention_sur_commissions: "Mention imprimée sur le DER",
};

/** Le capital saisi : un nombre (« 10 000 », « 10000,50 »), rien, ou une
 *  faute de frappe. Une saisie non numérique n'est PAS un effacement : le
 *  formulaire la refuse avant d'envoyer, sinon un capital déjà en base
 *  partirait en silence sur « 10k ». */
function capitalSaisi(valeur: string): { nombre: number | null; invalide: boolean } {
  if (valeur.trim() === "") return { nombre: null, invalide: false };
  const nombre = Number(valeur.replace(/\s/g, "").replace(",", "."));
  return Number.isNaN(nombre) ? { nombre: null, invalide: true } : { nombre, invalide: false };
}

function Section({ titre, children }: { titre: string; children: ReactNode }) {
  return (
    <section aria-label={titre} className="space-y-4">
      {/* Même titre de section que la fiche en lecture (`FicheCabinet`), et
          par la même classe : une recopie rendait 2,14:1 sur blanc, sous le
          seuil AA de 4,5. */}
      <h3 className="typo-section-title border-b border-border/60 pb-1">
        {titre}
      </h3>
      {children}
    </section>
  );
}

/** Les listes déroulantes n'ont pas d'identifiant de champ : le libellé accessible les retrouve. */
const LIBELLES_SELECTS: Record<string, string> = {
  forme_juridique: "Forme juridique",
  categorie_courtier: "Catégorie de courtier",
  niveau_conseil: "Niveau de conseil",
};

export default function ModalInfosCabinet({
  cabinet, ouvert, onFerme, onEnregistre, avecRattachement = false, champCible = null,
}: {
  cabinet: CabinetDetail;
  ouvert: boolean;
  onFerme: () => void;
  onEnregistre: () => void;
  /** Réseau, statut et agréments : admin groupe seulement. */
  avecRattachement?: boolean;
  /** Le champ à amener sous les yeux à l'ouverture (clic sur un manque du DER). */
  champCible?: string | null;
}) {
  const { compteRendu: crFormulaire, refus: refuserFormulaire, effacer: effacerFormulaire } = useCompteRendu();
  const [champs, setChamps] = useState<Champs>(() => champsDe(cabinet));
  const champsCourants = useRef<Champs>(champs);
  champsCourants.current = champs;
  const [enregistrement, setEnregistrement] = useState(false);
  /** Les refus de format, champ par champ, écrits sous le champ. */
  const [refusChamps, setRefusChamps] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!ouvert) return;
    setChamps(champsDe(cabinet));
    setRefusChamps({});
    effacerFormulaire();
  }, [ouvert, cabinet, effacerFormulaire]);

  /* Un manque cliqué : le dialogue monte son contenu au tick suivant, le
     champ est donc cherché après coup. Un champ sans correspondance (ex. un
     manque que le formulaire ne porte pas) laisse simplement le dialogue ouvert. */
  useEffect(() => {
    if (!ouvert || !champCible) return;
    const minuterie = window.setTimeout(() => {
      const cible = document.getElementById(`cabinet-${champCible}`)
        ?? document.querySelector<HTMLElement>(`[aria-label="${LIBELLES_SELECTS[champCible] ?? ""}"]`);
      cible?.scrollIntoView({ block: "center" });
      cible?.focus();
    }, 100);
    return () => window.clearTimeout(minuterie);
  }, [ouvert, champCible]);

  const modifier = <C extends keyof Champs>(champ: C, valeur: Champs[C]) => {
    setChamps((prec) => ({ ...prec, [champ]: valeur }));
    // Corriger le champ efface son refus ; les dates de la RCP vont par deux.
    setRefusChamps((prec) => {
      const lie = champ === "rcp_date_expiration" ? "rcp_date_debut"
        : champ === "categorie_courtier" ? "niveau_conseil" : null;
      if (!(champ in prec) && !(lie && lie in prec)) return prec;
      const suivant = { ...prec };
      delete suivant[champ as string];
      if (champ === "rcp_date_expiration") delete suivant.rcp_date_debut;
      if (champ === "categorie_courtier") delete suivant.niveau_conseil;
      return suivant;
    });
  };

  /** Ce qui, parmi les champs MODIFIÉS, n'a pas le format attendu. */
  const refusDeFormat = (): Record<string, string> => {
    const refus: Record<string, string> = {};
    for (const [champ, verifier] of Object.entries(FORMATS) as [ChampTexte, (v: string) => string | null][]) {
      const valeur = champs[champ].trim();
      if (!valeur || valeur === (cabinet[champ] ?? "")) continue;
      const motif = verifier(valeur);
      if (motif) refus[champ] = motif;
    }
    for (const champ of ["rcp_montant_sinistre", "rcp_montant_annee"] as const) {
      const { nombre } = capitalSaisi(champs[champ]);
      if (nombre !== null && nombre !== cabinet[champ] && nombre <= 0) {
        refus[champ] = "Doit être supérieur à 0.";
      }
    }
    // La borne du serveur (`CapitalOptionnel`, au moins 0), dite avant
    // l'envoi comme les plafonds RCP.
    const capital = capitalSaisi(champs.capital_social).nombre;
    if (capital !== null && capital !== cabinet.capital_social && capital < 0) {
      refus.capital_social = "Doit valoir au moins 0.";
    }
    const debut = champs.rcp_date_debut;
    const fin = champs.rcp_date_expiration;
    const datesTouchees =
      debut !== (cabinet.rcp_date_debut ?? "") || fin !== (cabinet.rcp_date_expiration ?? "");
    if (datesTouchees && debut && fin && debut > fin) {
      refus.rcp_date_debut = "Doit précéder la date d'expiration.";
    }
    // Le niveau 3 n'existe qu'en catégorie c, sinon le DER se
    // contredit. Même règle que le serveur : seul ce qui a bougé se contrôle.
    const conseilTouche =
      champs.categorie_courtier !== (cabinet.categorie_courtier ?? "")
      || champs.niveau_conseil !== (cabinet.niveau_conseil ?? "");
    if (conseilTouche && champs.niveau_conseil === 3
      && champs.categorie_courtier !== "" && champs.categorie_courtier !== "c") {
      refus.niveau_conseil = "Le niveau 3 est réservé à la catégorie c.";
    }
    // La catégorie c (analyse impartiale) suppose le niveau 2 ou 3.
    if (conseilTouche && champs.niveau_conseil === 1 && champs.categorie_courtier === "c") {
      refus.niveau_conseil = "La catégorie c suppose le niveau de conseil 2 ou 3.";
    }
    // Un CIF sans COA ne reçoit pas de fonds de ses clients (même règle que
    // le serveur, `fiche_cabinet.refus_statut`) ; avec le COA, l'encaissement
    // se fait au titre de l'assurance.
    const statutTouche =
      champs.encaisse_des_fonds !== cabinet.encaisse_des_fonds
      || champs.agrement_coa !== cabinet.agrement_coa;
    if (statutTouche && cabinet.agrement_cif && !champs.agrement_coa && champs.encaisse_des_fonds) {
      refus.encaisse_des_fonds = "Un CIF sans agrément COA ne reçoit pas de fonds de ses clients.";
    }
    return refus;
  };

  /** Le refus d'un champ, sous lui. */
  const refusSous = (champ: string) =>
    refusChamps[champ] ? (
      <p className="typo-erreur-champ">{refusChamps[champ]}</p>
    ) : null;

  const fermer = () => onFerme();

  const enregistrer = () => {
    effacerFormulaire();
    const refus = refusDeFormat();
    setRefusChamps(refus);
    if (Object.keys(refus).length > 0) return;
    const corps: PatchCabinetCorps = {};
    if (champs.nom.trim() !== cabinet.nom) corps.nom = champs.nom.trim();

    for (const champ of CHAMPS_TEXTE) {
      const valeur = texteOuNul(champs[champ]);
      if (valeur !== cabinet[champ]) corps[champ] = valeur;
    }
    const capital = capitalSaisi(champs.capital_social);
    if (capital.invalide) {
      refuserFormulaire(null, "Capital social : un montant en euros est attendu, par exemple 10 000.");
      return;
    }
    if (capital.nombre !== cabinet.capital_social) corps.capital_social = capital.nombre;
    for (const champ of ["rcp_montant_sinistre", "rcp_montant_annee"] as const) {
      const montant = capitalSaisi(champs[champ]);
      if (montant.invalide) {
        refuserFormulaire(
          null,
          `${champ === "rcp_montant_sinistre" ? "Plafond RCP par sinistre" : "Plafond RCP par année"} : un montant en euros est attendu, par exemple 1 500 000.`,
        );
        return;
      }
      if (montant.nombre !== cabinet[champ]) corps[champ] = montant.nombre;
    }
    if (champs.modes_remuneration.length === 0) {
      refuserFormulaire(null, "Modes de rémunération : un cabinet est rémunéré d'une façon au moins, cochez-en une.");
      return;
    }
    const categorie = champs.categorie_courtier || null;
    if (categorie !== cabinet.categorie_courtier) corps.categorie_courtier = categorie;
    const niveau = champs.niveau_conseil || null;
    if (niveau !== cabinet.niveau_conseil) corps.niveau_conseil = niveau;
    if (champs.encaisse_des_fonds !== cabinet.encaisse_des_fonds) {
      corps.encaisse_des_fonds = champs.encaisse_des_fonds;
    }
    if (champs.percoit_sur_commissions !== cabinet.percoit_sur_commissions) {
      corps.percoit_sur_commissions = champs.percoit_sur_commissions;
    }
    if (champs.mention_sur_commissions.trim() !== cabinet.mention_sur_commissions) {
      // Vidée, la mention retombe sur le texte par défaut.
      corps.mention_sur_commissions = texteOuNul(champs.mention_sur_commissions);
    }
    if (
      champs.modes_remuneration.join() !== MODES_REMUNERATION
        .filter((mode) => cabinet.modes_remuneration.includes(mode)).join()
    ) {
      corps.modes_remuneration = champs.modes_remuneration;
    }

    if (cabinet.agrement_cif) {
      const mission = missionSaisie(champs, cabinet.conseil_cif_independant === true);
      if (mission.refus) {
        refuserFormulaire(null, mission.refus);
        return;
      }
      if (JSON.stringify(mission.conditions) !== JSON.stringify(cabinet.conditions_mission_cif ?? null)) {
        corps.conditions_mission_cif = mission.conditions;
      }
      const remuneration = champs.rto_remuneration || null;
      if (remuneration !== (cabinet.rto_remuneration ?? null)) corps.rto_remuneration = remuneration;
      // Une ligne vide ne s'imprime pas : elle ne s'enregistre pas.
      const bareme = champs.rto_bareme
        .map((l) => ({ libelle: l.libelle.trim(), montant: l.montant.trim() }))
        .filter((l) => l.libelle || l.montant);
      if (JSON.stringify(bareme) !== JSON.stringify(cabinet.rto_bareme ?? [])) corps.rto_bareme = bareme;
    }

    if (avecRattachement) {
      if (champs.statut !== cabinet.statut) corps.statut = champs.statut;
      if (champs.agrement_coa !== cabinet.agrement_coa) corps.agrement_coa = champs.agrement_coa;
      if (champs.agrement_carte_t !== cabinet.agrement_carte_t) {
        corps.agrement_carte_t = champs.agrement_carte_t;
      }
    }

    if (Object.keys(corps).length === 0) {
      fermer();
      return;
    }

    /* Sans compte rendu de succès : `onEnregistre` ferme la fenêtre et recharge
       la fiche, qui montre les valeurs neuves. Le refus, lui, garde la fenêtre
       ouverte avec la saisie, et c'est là qu'il s'écrit. */
    setEnregistrement(true);
    modifierCabinetAdmin(cabinet.id, corps)
      .then(onEnregistre)
      .catch((e) => refuserFormulaire(e, "Modification impossible.", LIBELLES))
      .finally(() => setEnregistrement(false));
  };

  /** Un champ texte étiqueté : le libellé visible est le nom du champ. */
  const champTexte = (
    champ: ChampTexte, libelle: string,
    options: { type?: string; aide?: string; multiligne?: boolean } = {},
  ) => (
    <div className="space-y-1.5">
      <Label htmlFor={`cabinet-${champ}`} className="text-xs">{libelle}</Label>
      {/* `multiligne` : une phrase de 1 148 px dans un champ d'une
          ligne de 620 px ne se relisait qu'en y entrant. La zone REPLIE la
          phrase, elle n'y met pas de saut de ligne : le DER et la lettre de
          mission l'impriment dans un paragraphe, où un saut disparaîtrait. */}
      {options.multiligne ? (
        <Textarea
          id={`cabinet-${champ}`}
          rows={3}
          value={champs[champ]}
          aria-invalid={champ in refusChamps}
          onChange={(e) => modifier(champ, e.target.value.replace(/\s*\n\s*/g, " "))}
        />
      ) : options.type === "date" ? (
        /* Le champ de date de l'outil, pas le calendrier du navigateur. */
        <ChampDateIso
          id={`cabinet-${champ}`}
          value={champs[champ]}
          aria-invalid={champ in refusChamps || undefined}
          onChange={(v) => modifier(champ, v)}
        />
      ) : (
      <Input
        id={`cabinet-${champ}`}
        type={options.type ?? "text"}
        value={champs[champ]}
        aria-invalid={champ in refusChamps}
        onChange={(e) => modifier(champ, e.target.value)}
      />
      )}
      {refusSous(champ)}
      {options.aide && <p className="text-xs text-muted-foreground">{options.aide}</p>}
    </div>
  );

  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>Informations du cabinet</DialogTitle>
        </DialogHeader>

        <div className="space-y-6 py-2">
          <Section titre="Identité">
            <div className="space-y-1.5">
              <Label htmlFor="cabinet-nom" className="text-xs">Raison sociale</Label>
              <Input
                id="cabinet-nom"
                value={champs.nom}
                onChange={(e) => modifier("nom", e.target.value)}
              />
            </div>

            {/*
              Nom commercial : la raison sociale
              est générée PRENOM-NOM-COURTAGE à la création, et ce n'est pas
              sous ce nom-là qu'un cabinet se présente. Laissé vide, rien ne
              change : les documents affichent la raison sociale.
            */}
            {champTexte("nom_commercial", "Nom commercial")}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label className="text-xs">Forme juridique</Label>
                <Select
                  value={champs.forme_juridique || "aucune"}
                  onValueChange={(v) => modifier("forme_juridique", v === "aucune" ? "" : v)}
                >
                  <SelectTrigger className="text-sm" aria-label="Forme juridique"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="aucune" className="text-sm">Non renseignée</SelectItem>
                    {formesAvec(cabinet.forme_juridique).map((forme) => (
                      <SelectItem key={forme} value={forme} className="text-sm">{forme}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cabinet-capital_social" className="text-xs">Capital social (€)</Label>
                <Input
                  id="cabinet-capital_social"
                  inputMode="decimal"
                  value={champs.capital_social}
                  onChange={(e) => modifier("capital_social", e.target.value)}
                  aria-invalid={"capital_social" in refusChamps}
                />
                {refusSous("capital_social")}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {champTexte("siren", "SIREN")}
              {champTexte("rcs", "Ville du RCS")}
              {champTexte("code_naf", "Code NAF")}
            </div>

            {champTexte("adresse", "Adresse du siège")}

            {/* Deux colonnes et non trois : à 197 px, l'email et le site du
                cabinet se couperaient au bureau. */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {champTexte("telephone", "Téléphone", { type: "tel" })}
              {champTexte("email", "Email du cabinet", { type: "email" })}
              {champTexte("site_internet", "Site internet", { type: "url" })}
            </div>
          </Section>

          <Section titre="Immatriculations et conseil">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {champTexte("code_orias", "Code ORIAS")}
              {champTexte("numero_cncef", "N° CNCEF")}
              {champTexte("date_adhesion", "Date d'adhésion", { type: "date" })}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label className="text-xs">Catégorie de courtier</Label>
                <Select
                  value={champs.categorie_courtier || "aucune"}
                  onValueChange={(v) =>
                    modifier("categorie_courtier", v === "aucune" ? "" : (v as CategorieCourtier))}
                >
                  <SelectTrigger className="text-sm" aria-label="Catégorie de courtier"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="aucune" className="text-sm">Non renseignée</SelectItem>
                    {(Object.keys(LIBELLES_CATEGORIE) as CategorieCourtier[]).map((cle) => (
                      <SelectItem key={cle} value={cle} className="text-sm">{LIBELLES_CATEGORIE[cle]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Niveau de conseil</Label>
                <Select
                  value={champs.niveau_conseil === "" ? "aucun" : String(champs.niveau_conseil)}
                  onValueChange={(v) =>
                    modifier("niveau_conseil", v === "aucun" ? "" : (Number(v) as NiveauConseil))}
                >
                  <SelectTrigger
                    className="text-sm"
                    aria-label="Niveau de conseil"
                    aria-invalid={"niveau_conseil" in refusChamps}
                  ><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="aucun" className="text-sm">Non renseigné</SelectItem>
                    {([1, 2, 3] as NiveauConseil[]).map((niveau) => (
                      <SelectItem key={niveau} value={String(niveau)} className="text-sm">{LIBELLES_NIVEAU[niveau]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {refusSous("niveau_conseil")}
              </div>
            </div>
          </Section>

          <Section titre="Assurance et garantie">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {champTexte("rcp_assureur", "Assureur RCP")}
              {champTexte("rcp_numero_police", "N° police RCP")}
              {champTexte("rcp_date_expiration", "Expiration RCP", { type: "date" })}
            </div>
            {/* La RC pro en tableau sur le DER : période et
                plafonds. Facultatifs, le DER imprime la ligne d'avant sans eux. */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {champTexte("rcp_date_debut", "Début de garantie RCP", { type: "date" })}
              <div className="space-y-1.5">
                <Label htmlFor="cabinet-rcp_montant_sinistre" className="text-xs">Plafond par sinistre (€)</Label>
                <Input
                  id="cabinet-rcp_montant_sinistre"
                  inputMode="decimal"
                  value={champs.rcp_montant_sinistre}
                  aria-invalid={"rcp_montant_sinistre" in refusChamps}
                  onChange={(e) => modifier("rcp_montant_sinistre", e.target.value)}
                />
                {refusSous("rcp_montant_sinistre")}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cabinet-rcp_montant_annee" className="text-xs">Plafond par année (€)</Label>
                <Input
                  id="cabinet-rcp_montant_annee"
                  inputMode="decimal"
                  value={champs.rcp_montant_annee}
                  aria-invalid={"rcp_montant_annee" in refusChamps}
                  onChange={(e) => modifier("rcp_montant_annee", e.target.value)}
                />
                {refusSous("rcp_montant_annee")}
              </div>
            </div>
            <label className="flex items-center gap-2">
              <Checkbox
                checked={champs.encaisse_des_fonds}
                onCheckedChange={(c) => modifier("encaisse_des_fonds", c === true)}
              />
              <span className="text-sm">Le cabinet encaisse des fonds (garantie financière obligatoire)</span>
            </label>
            {refusSous("encaisse_des_fonds")}
            {champs.encaisse_des_fonds && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {champTexte("garantie_financiere_assureur", "Assureur de la garantie financière")}
                {champTexte("garantie_financiere_numero", "N° de la garantie financière")}
              </div>
            )}
          </Section>

          <Section titre="Rémunération et liens">
            <div className="space-y-1.5">
              <Label className="text-xs">Modes de rémunération</Label>
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                {MODES_REMUNERATION.map((mode) => (
                  <label key={mode} className="flex items-center gap-2">
                    <Checkbox
                      checked={champs.modes_remuneration.includes(mode)}
                      onCheckedChange={(c) =>
                        modifier(
                          "modes_remuneration",
                          MODES_REMUNERATION.filter((m) =>
                            m === mode ? c === true : champs.modes_remuneration.includes(m),
                          ),
                        )}
                    />
                    <span className="text-sm">{LIBELLES_MODE_REMUNERATION[mode]}</span>
                  </label>
                ))}
              </div>
            </div>
            {champTexte("remuneration_precision", "Précision sur la rémunération", {
              multiligne: true,
            })}
            {/*
              Les surcommissions : une case à cocher, et si elle l'est, une
              phrase qui se met automatiquement. La phrase est un
              paramètre, servie avec son défaut : on la corrige, on ne la
              réécrit pas depuis rien.
            */}
            <label className="flex items-center gap-2">
              <Checkbox
                checked={champs.percoit_sur_commissions}
                onCheckedChange={(c) => modifier("percoit_sur_commissions", c === true)}
              />
              <span className="text-sm">Perception de surcommissions</span>
            </label>
            {champs.percoit_sur_commissions && (
              <div className="space-y-1.5">
                <Label htmlFor="cabinet-mention_sur_commissions" className="text-xs">
                  Mention imprimée sur le DER
                </Label>
                <Textarea
                  id="cabinet-mention_sur_commissions"
                  rows={8}
                  value={champs.mention_sur_commissions}
                  onChange={(e) => modifier("mention_sur_commissions", e.target.value)}
                />
              </div>
            )}
            {champTexte("liens_financiers", "Liens financiers avec un assureur", {
              aide: "Participation de plus de 10 %.",
            })}
          </Section>

          {cabinet.agrement_cif && (
            <Section titre="Mission CIF">
              <p className="text-xs text-muted-foreground">
                Les conditions par défaut de la lettre de mission, ajustables pour chaque client.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="cabinet-mission_mode" className="text-xs">Mode de rémunération</Label>
                  <select
                    id="cabinet-mission_mode"
                    className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    value={champs.mission_mode}
                    onChange={(e) => modifier("mission_mode", e.target.value as Champs["mission_mode"])}
                  >
                    <option value=""></option>
                    {MODES_MISSION_CIF.map(([code, nom]) => <option key={code} value={code}>{nom}</option>)}
                  </select>
                  {cabinet.conseil_cif_independant === true && (
                    <p className="text-xs text-muted-foreground">Conseil indépendant : honoraires seulement.</p>
                  )}
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="cabinet-mission_montant" className="text-xs">Montant des honoraires</Label>
                  <Input
                    id="cabinet-mission_montant" placeholder="900 € HT" value={champs.mission_montant}
                    onChange={(e) => modifier("mission_montant", e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="cabinet-mission_duree" className="text-xs">Durée (mois)</Label>
                  <Input
                    id="cabinet-mission_duree" inputMode="numeric" value={champs.mission_duree}
                    onChange={(e) => modifier("mission_duree", e.target.value.replace(/\D/g, ""))}
                  />
                </div>
              </div>
              <label className="flex items-center gap-2">
                <Checkbox
                  checked={champs.mission_suivi}
                  onCheckedChange={(c) => modifier("mission_suivi", c === true)}
                />
                <span className="text-sm">Suivi périodique</span>
              </label>
            </Section>
          )}

          {cabinet.agrement_cif && (
            <Section titre="Convention RTO">
              <div className="space-y-1.5">
                <Label htmlFor="cabinet-rto_remuneration" className="text-xs">Rémunération de la RTO</Label>
                <select
                  id="cabinet-rto_remuneration"
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                  value={champs.rto_remuneration}
                  onChange={(e) => modifier("rto_remuneration", e.target.value as Champs["rto_remuneration"])}
                >
                  <option value=""></option>
                  <option value="aucune">Pas de rémunération par le client</option>
                  <option value="honoraires">Honoraires</option>
                </select>
              </div>
              <div className="space-y-2">
                <p className="text-xs font-medium">Barème, imprimé en annexe de la convention</p>
                {champs.rto_bareme.map((ligne, i) => (
                  <div key={i} className="flex gap-2">
                    <Input
                      aria-label={`Libellé de la ligne ${i + 1}`} placeholder="Ordre de souscription"
                      value={ligne.libelle}
                      onChange={(e) => modifier("rto_bareme", champs.rto_bareme.map(
                        (l, j) => (j === i ? { ...l, libelle: e.target.value } : l),
                      ))}
                    />
                    <Input
                      aria-label={`Montant de la ligne ${i + 1}`} placeholder="25 € par ordre"
                      value={ligne.montant}
                      onChange={(e) => modifier("rto_bareme", champs.rto_bareme.map(
                        (l, j) => (j === i ? { ...l, montant: e.target.value } : l),
                      ))}
                    />
                    <Button
                      type="button" variant="ghost" size="sm" aria-label={`Retirer la ligne ${i + 1}`}
                      onClick={() => modifier("rto_bareme", champs.rto_bareme.filter((_, j) => j !== i))}
                    >
                      Retirer
                    </Button>
                  </div>
                ))}
                <Button
                  type="button" variant="outline" size="sm"
                  onClick={() => modifier("rto_bareme", [...champs.rto_bareme, { libelle: "", montant: "" }])}
                >
                  Ajouter une ligne
                </Button>
              </div>
            </Section>
          )}

          <Section titre="Réclamations et médiation">
            {champTexte("reclamation_adresse", "Adresse du service réclamation")}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {champTexte("reclamation_email", "Email du service réclamation", { type: "email" })}
              {champTexte("reclamation_responsable", "Responsable des réclamations")}
            </div>
            {champTexte("reclamation_procedure_url", "Procédure de réclamation (URL)", { type: "url" })}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {champTexte("mediateur_nom", "Médiateur de la consommation")}
              {champTexte("mediateur_adresse", "Adresse du médiateur")}
              {champTexte("mediateur_email", "Email du médiateur", { type: "email" })}
              {champTexte("mediateur_site", "Site du médiateur", { type: "url" })}
            </div>
          </Section>

          <Section titre="Données personnelles">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {champTexte("rgpd_responsable", "Responsable du traitement")}
              {champTexte("rgpd_dpo", "Délégué à la protection des données")}
            </div>
          </Section>

          {avecRattachement && (
            <div className="space-y-4 border-t pt-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Statut</Label>
                  <Select
                    value={champs.statut}
                    onValueChange={(v) => modifier("statut", v as StatutCabinet)}
                  >
                    <SelectTrigger className="text-sm"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="actif" className="text-sm">Actif</SelectItem>
                      <SelectItem value="inactif" className="text-sm">Inactif</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                <label className="flex items-center gap-2">
                  <Checkbox
                    checked={champs.agrement_coa}
                    onCheckedChange={(c) => modifier("agrement_coa", c === true)}
                  />
                  <span className="text-sm">COA</span>
                </label>
                <label className="flex items-center gap-2">
                  <Checkbox
                    checked={champs.agrement_carte_t}
                    onCheckedChange={(c) => modifier("agrement_carte_t", c === true)}
                  />
                  <span className="text-sm">Carte T</span>
                </label>
              </div>
            </div>
          )}
        </div>

        <CompteRendu valeur={crFormulaire} />

        <DialogFooter>
          <Button variant="outline" onClick={fermer} disabled={enregistrement}>Annuler</Button>
          <Button onClick={enregistrer} disabled={enregistrement || champs.nom.trim() === ""}>
            {enregistrement && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
            Enregistrer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
