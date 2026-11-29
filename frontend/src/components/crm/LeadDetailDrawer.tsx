import { useCallback, useEffect, useState } from "react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { useValeurCourante } from "@/hooks/useValeurCourante";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Factory, Linkedin, Phone, Building2, MessageSquare, Save, ExternalLink, UserRound, Lock, Undo2, Copy, History, ShieldCheck, PhoneCall } from "lucide-react";
import {
  useAjouterInteraction, useAnnulerDernierAppel, useAppelsLead, useEnregistrerAppel,
  useInteractions, useModifierLead, usePromouvoirLead, useSupprimerLead,
} from "@/hooks/useCrm";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { ConfirmationSuppressionFiche } from "@/components/crm/ConfirmationSuppressionFiche";
import { useEcritureDossier, useMoi } from "@/hooks/useMoi";
import { dateCourte, dateHeure, dateHeureParis, dateParis, montantCompact } from "@/lib/formats";
import { UserCheck } from "lucide-react";
import {
  LIBELLES_ORIGINE, type AppelLead, type Lead, type ProfilLead, type ResultatAppel,
} from "@/lib/api-types";
import { PastilleStatutLead } from "@/components/crm/StatutLeadMenu";
import { FormulaireAppel, type SaisieAppel } from "@/components/crm/FormulaireAppel";
import { PlanifierRDVModal } from "@/components/crm/PlanifierRDVModal";
import { RESULTATS_APPEL, resultatAppel } from "@/lib/statuts-lead";
import { nomComplet, nomFamille, prenomAffiche } from "@/lib/noms";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import BandeauRefus, { refusChargement } from "@/components/commun/BandeauRefus";
import { ChampDateIso } from "@/components/commun/ChampDate";

interface Props {
  lead: Lead | null;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  /** La phrase d'un geste qui ferme la fiche (« RDV pris » : le lead devient
   *  prospect), dite par l'écran qui l'ouvrait. */
  onFait?: (message: string) => void;
}

/** Bloc du tiroir : une carte arrondie, en tête une tuile d'icône (beige
 *  ou verte), l'intitulé et le geste éventuel à droite, puis le contenu. */
function Section({ titre, icone, ton = "beige", action, children }: {
  titre: string;
  icone?: React.ReactNode;
  ton?: "beige" | "verte";
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="space-y-3 rounded-card border bg-card p-4">
      <div className="flex min-h-8 items-center gap-3">
        {icone && (
          /* Noms de classe entiers : Tailwind ne voit pas un nom composé. */
          <div aria-hidden className={`${ton === "verte" ? "tuile-verte" : "tuile-beige"} flex size-8 shrink-0 items-center justify-center rounded-xl [&>svg]:size-4`}>
            {icone}
          </div>
        )}
        <h3 className="typo-section-title">{titre}</h3>
        {action && <div className="ml-auto">{action}</div>}
      </div>
      {children}
    </section>
  );
}

/** Les champs du formulaire, en chaînes (vide = absent), tels que les
 *  inputs les tiennent. */
interface ValeursFormulaire {
  nom: string;
  prenom: string;
  dateNaissance: string;
  titre: string;
  entreprise: string;
  linkedin: string;
  telephone: string;
  email: string;
  /** « dirigeant », « salarie » ou vide (profil inconnu). */
  profil: string;
  ville: string;
  forme: string;
  siren: string;
  naf: string;
  effectif: string;
  activite: string;
  /** Migration 0217 : lignes du fichier de phoning. */
  exercice: string;
  region: string;
  autres: string;
  /** Montants en euros, tels que tapés (vide = absent). */
  ca: string;
  resultat: string;
}

const VALEURS_VIDES: ValeursFormulaire = {
  nom: "", prenom: "", dateNaissance: "", titre: "", entreprise: "",
  linkedin: "", telephone: "", email: "",
  profil: "", ville: "", forme: "", siren: "", naf: "", effectif: "",
  activite: "", exercice: "", region: "", autres: "", ca: "", resultat: "",
};

/** Les champs de la sous-section « Société » : un seul état, recopié d'un
 *  bloc, plutôt que neuf `useState` de plus. */
type ChampsSociete = Pick<ValeursFormulaire,
  "profil" | "ville" | "forme" | "siren" | "naf" | "effectif" | "activite"
  | "exercice" | "region" | "autres" | "ca" | "resultat">;

const nombreOuVide = (n: number | null | undefined) => (n == null ? "" : String(n));

function valeursDuLead(l: Lead): ValeursFormulaire {
  return {
    nom: l.nom,
    prenom: l.prenom || "",
    dateNaissance: l.date_naissance || "",
    titre: l.titre_poste || "",
    entreprise: l.entreprise || "",
    linkedin: l.linkedin_url || "",
    telephone: l.telephone || "",
    email: l.email || "",
    profil: l.profil_lead || "",
    ville: l.entreprise_ville || "",
    forme: l.entreprise_forme || "",
    siren: l.entreprise_siren || "",
    naf: l.entreprise_naf || "",
    effectif: l.entreprise_effectif || "",
    activite: l.entreprise_activite || "",
    exercice: l.entreprise_exercice || "",
    region: l.entreprise_region || "",
    autres: l.entreprise_autres || "",
    ca: nombreOuVide(l.entreprise_ca),
    resultat: nombreOuVide(l.entreprise_resultat),
  };
}

/** La société commerciale homonyme de la holding se range dans le bloc
 *  « Holding / Société ». */
const nomDeSociete = (s: string | null | undefined) =>
  (s ?? "").trim().toLowerCase().replace(/\s+/g, " ").replace(/[.,]/g, "");

/** Un numéro hors de France (métropole et DOM) est « À vérifier ». */
function telephoneAVerifier(telephone: string): boolean {
  const compact = telephone.replace(/[\s.()/-]/g, "");
  if (!compact) return false;
  return !/^0[1-9]\d{8}$/.test(compact)
    && !/^(?:\+|00)(?:33|262|590|594|596)/.test(compact);
}

/** Un montant tapé vers un nombre : vide donne `null`, illisible donne `NaN`. */
function montantTape(texte: string): number | null {
  const net = texte.replace(/\s/g, "").replace(",", ".");
  return net === "" ? null : Number(net);
}

/** Une ligne « libellé, valeur » des blocs de lecture. */
function Ligne({ libelle, valeur }: { libelle: string; valeur: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 text-sm">
      <span className="text-muted-foreground">{libelle}</span>
      <span className="text-right font-medium">{valeur || "-"}</span>
    </div>
  );
}

/* LA SAISIE SUR PLACE du bloc « Holding / Société ». Au repos, un champ a
   l'air d'une ligne de lecture ; son cadre n'apparaît qu'au survol et au
   focus. */
const CHAMP_DISCRET =
  "border-transparent bg-transparent shadow-none hover:border-input focus-visible:border-input focus-visible:bg-background disabled:cursor-default disabled:opacity-100 placeholder:font-normal placeholder:text-muted-foreground/70";

/** Une ligne « libellé, champ » du bloc Holding / Société. */
function LigneSaisie({ id, libelle, valeur, onChange }: {
  id: string; libelle: string; valeur: string; onChange: (v: string) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <Label htmlFor={id} className="shrink-0 font-normal text-muted-foreground">{libelle}</Label>
      <Input
        id={id} value={valeur} placeholder="-" onChange={(e) => onChange(e.target.value)}
        className={`h-7 min-w-0 max-w-[60%] px-1.5 text-right font-medium ${CHAMP_DISCRET}`}
      />
    </div>
  );
}

/** Un montant en grand : « 4,2 M€ » au repos, le nombre brut au focus. */
function MontantSaisie({ id, libelle, valeur, onChange, gras }: {
  id: string; libelle: string; valeur: string; onChange: (v: string) => void; gras?: boolean;
}) {
  const [focus, setFocus] = useState(false);
  const n = montantTape(valeur);
  const affiche = focus || valeur === "" || Number.isNaN(n) ? valeur : montantCompact(n);
  return (
    <div className="min-w-0">
      <Label htmlFor={id} className="text-xs font-normal text-muted-foreground">{libelle}</Label>
      <Input
        id={id} value={affiche} placeholder="-" inputMode="decimal"
        onFocus={() => setFocus(true)} onBlur={() => setFocus(false)}
        onChange={(e) => onChange(e.target.value)}
        className={`h-9 px-1.5 text-2xl md:text-2xl ${gras ? "font-bold" : "font-semibold"} ${CHAMP_DISCRET}`}
      />
    </div>
  );
}

export function LeadDetailDrawer({ lead, open, onOpenChange, onFait }: Props) {
  const [nom, setNom] = useState("");
  const [prenom, setPrenom] = useState("");
  const [dateNaissance, setDateNaissance] = useState("");
  const [titre, setTitre] = useState("");
  const [entreprise, setEntreprise] = useState("");
  const [linkedin, setLinkedin] = useState("");
  const [telephone, setTelephone] = useState("");
  const [email, setEmail] = useState("");
  const [societe, setSociete] = useState<ChampsSociete>({
    profil: "", ville: "", forme: "", siren: "", naf: "", effectif: "",
    activite: "", exercice: "", region: "", autres: "", ca: "", resultat: "",
  });
  const majSociete = (cle: keyof ChampsSociete, valeur: string) =>
    setSociete((s) => ({ ...s, [cle]: valeur }));
  const { compteRendu, fait, refus, effacer } = useCompteRendu();
  const [newComment, setNewComment] = useState("");
  const modifierLeadM = useModifierLead();
  const supprimerLeadM = useSupprimerLead();
  const [confirmerSuppression, setConfirmerSuppression] = useState(false);
  // Le droit sur CE lead, servi par la liste ; `/moi` à défaut
  // (lu ici aussi : le tiroir peut monter avant la coque qui le charge).
  useMoi();
  const ecritureDossier = useEcritureDossier(lead?.peut_ecrire);
  const ajouterInteractionM = useAjouterInteraction();
  const saving = modifierLeadM.isPending || ajouterInteractionM.isPending;

  /* LE LEAD À JOUR : le CRM passe la copie prise au clic de la ligne, jamais
     relue. Un appel enregistré ou annulé change le statut, le blocage et le
     dernier appel : le serveur renvoie le lead recalculé, on l'affiche
     (pastille, grille, message de blocage) sans attendre la liste. */
  const [frais, setFrais] = useState<{ id: string; lead: Lead } | null>(null);
  const courant = lead && frais && frais.id === lead.id ? frais.lead : lead;
  // Une nouvelle copie du lead (liste relue, badge du tableau, réouverture)
  // est plus récente que ce que ce tiroir a gardé : elle reprend la main.
  useEffect(() => { setFrais(null); }, [lead]);
  const [formulaireAppel, setFormulaireAppel] = useState<ResultatAppel | null>(null);
  // « RDV pris » : la planification du kanban (agenda, heure, mail), puis la
  // promotion au R-1.
  const [planifierRdv, setPlanifierRdv] = useState(false);
  const promouvoirM = usePromouvoirLead();
  const appelsQ = useAppelsLead(lead?.id ?? null, open);
  const enregistrerAppelM = useEnregistrerAppel();
  const annulerAppelM = useAnnulerDernierAppel();
  const appelEnCours = enregistrerAppelM.isPending || annulerAppelM.isPending;
  // Du plus récent au plus ancien, même si le serveur change d'ordre.
  const appels: AppelLead[] = [...(appelsQ.data ?? [])]
    .sort((a, b) => b.appele_le.localeCompare(a.appele_le));

  const interactionsQ = useInteractions(lead?.id ?? null, open);
  /* LE CHARGEMENT DU JOURNAL : son échec se dit, sinon un journal vide se
     lirait comme un lead sans historique. */
  const refusJournal = refusChargement([
    [interactionsQ.error, "Erreur de chargement du journal."],
    [appelsQ.error, "Erreur de chargement des appels."],
  ]);
  const interactions = interactionsQ.data?.elements ?? [];

  // Les champs se recopient du lead quand on CHANGE de lead, jamais quand le
  // même est relu (invalidation) : la saisie en cours serait écrasée.
  const leadCourant = useValeurCourante(lead);
  const leadId = lead?.id;
  /* LA RÉFÉRENCE DE COMPARAISON : ce qui est connu
     comme enregistré. Comparer au `lead` reçu en prop ne marche pas : le
     CRM passe la copie prise au clic de la ligne, jamais relue, et après un
     enregistrement réussi « Fermer » demanderait encore « Quitter sans
     enregistrer ? ». La référence se recale à l'ouverture d'un lead, après
     un enregistrement réussi. */
  const [reference, setReference] = useState<ValeursFormulaire>(VALEURS_VIDES);
  // Les setters d'état sont stables : la recopie l'est aussi.
  const remplir = useCallback((v: ValeursFormulaire) => {
    setNom(v.nom);
    setPrenom(v.prenom);
    setDateNaissance(v.dateNaissance);
    setTitre(v.titre);
    setEntreprise(v.entreprise);
    setLinkedin(v.linkedin);
    setTelephone(v.telephone);
    setEmail(v.email);
    setSociete({
      profil: v.profil, ville: v.ville, forme: v.forme, siren: v.siren, naf: v.naf,
      effectif: v.effectif, activite: v.activite, exercice: v.exercice,
      region: v.region, autres: v.autres, ca: v.ca, resultat: v.resultat,
    });
    setReference(v);
  }, []);
  const recopier = useCallback((l: Lead) => {
    remplir(valeursDuLead(l));
    setNewComment("");
    setFormulaireAppel(null);
    setPlanifierRdv(false);
  }, [remplir]);
  useEffect(() => {
    const l = leadCourant.current;
    if (l) recopier(l);
  }, [leadId, leadCourant, recopier]);

  /* UNE SAISIE NE SE PERD PAS SANS UN MOT : « Fermer », Échap et le voile
     ne jettent pas les modifications non enregistrées. Le formulaire est
     comparé à la référence ci-dessus : il ne compte que ce que le conseiller
     a tapé et n'a pas encore envoyé. */
  const [confirmerAbandon, setConfirmerAbandon] = useState(false);
  const formulaire: ValeursFormulaire = {
    nom, prenom, dateNaissance, titre, entreprise, linkedin, telephone, email,
    ...societe,
  };
  const modifie = !!lead && (
    (Object.keys(formulaire) as (keyof ValeursFormulaire)[])
      .some((cle) => formulaire[cle] !== reference[cle])
    || newComment.trim() !== ""
  );
  const demanderFermeture = (ouvert: boolean) => {
    if (!ouvert && modifie && ecritureDossier) {
      setConfirmerAbandon(true);
      return;
    }
    onOpenChange(ouvert);
  };

  if (!lead || !courant) return null;
  const leadAffiche: Lead = courant;
  // Les blocs de LECTURE (en-tête, société) montrent ce qui est enregistré,
  // pas la saisie en cours : changer « Profil » ne bascule rien avant
  // « Enregistrer ».
  const vu = valeursDuLead(leadAffiche);

  const opposition = leadAffiche.opposition === true || leadAffiche.statut_lead === "opposition";
  // Bloqué par un « pas intéressé » récent : l'opposition reste enregistrable
  // (droit RGPD, le serveur l'accepte toujours).
  const bloque = !opposition && !!leadAffiche.bloque_jusqu_au;
  // Société commerciale à part seulement si elle n'est pas la holding.
  const societeOp = leadAffiche.societe_op_nom
    && nomDeSociete(leadAffiche.societe_op_nom) !== nomDeSociete(leadAffiche.entreprise)
    ? leadAffiche.societe_op_nom : null;
  const anneeNaissance = vu.dateNaissance ? vu.dateNaissance.slice(0, 4) : leadAffiche.annee_naissance;

  const enregistrerAppel = async (resultat: ResultatAppel, saisie: SaisieAppel = {}) => {
    effacer();
    try {
      const maj = await enregistrerAppelM.mutateAsync({ id: lead.id, corps: { resultat, ...saisie } });
      setFrais({ id: lead.id, lead: maj });
      setFormulaireAppel(null);
      fait(`Appel enregistré : ${resultatAppel(resultat).libelle}.`);
    } catch (e) {
      refus(e, "Erreur lors de l'enregistrement de l'appel.");
    }
  };

  const annulerDernierAppel = async () => {
    effacer();
    try {
      const maj = await annulerAppelM.mutateAsync(lead.id);
      setFrais({ id: lead.id, lead: maj });
      setFormulaireAppel(null);
      fait("Dernière action annulée.");
    } catch (e) {
      refus(e, "Erreur lors de l'annulation.");
    }
  };

  /* « RDV PRIS » N'EST PAS UN APPEL NU : c'est la
     planification du kanban, puis la promotion au R-1, qui écrit
     elle-même l'appel « RDV » du journal. Le lead devient prospect : sa
     fiche de lead se ferme (un PATCH partirait en 404). D'où le refus sur
     une saisie non enregistrée, qui se perdrait sans un mot. */
  const prendreRdv = () => {
    effacer();
    if (modifie) {
      refus(null, "Enregistrez la fiche avant de prendre le RDV.");
      return;
    }
    setFormulaireAppel(null);
    setPlanifierRdv(true);
  };

  const copierNumero = async () => {
    effacer();
    try {
      await navigator.clipboard.writeText(telephone.trim());
      fait("Numéro copié.");
    } catch {
      refus(null, "Le numéro n'a pas pu être copié.");
    }
  };

  // Invalidations (liste des leads, stats filtrées par équipe, journal des
  // interactions) : déclarées par les hooks de useCrm, plus ici.
  /* CE QUE LES GESTES DE CE TIROIR ONT FAIT, DANS SON PIED. Un `toast`
     serait muet (aucun Toaster n'est monté) : l'enrichissement tournerait
     sans dire ce qu'il a trouvé, « Enregistrer » ne signalerait aucun refus,
     et une suppression refusée laisserait le tiroir ouvert sans explication. */
  const handleSave = async () => {
    effacer();
    /* Dit ici, comme à l'ajout, plutôt qu'au retour du serveur :
       « nom ne peut pas être effacé. (Nom : valeur requise) » doublerait
       l'information, en minuscule. */
    if (!nom.trim()) {
      refus(null, "Le nom est obligatoire.");
      return;
    }
    const ca = montantTape(societe.ca);
    const resultatNet = montantTape(societe.resultat);
    if (Number.isNaN(ca) || Number.isNaN(resultatNet)) {
      refus(null, "Le chiffre d'affaires et le résultat doivent être des nombres.");
      return;
    }
    // Ce qui part, tel que le serveur l'enregistre (noms et contacts nettoyés
    // de leurs espaces) : c'est la nouvelle référence si l'envoi réussit.
    const envoye: ValeursFormulaire = {
      ...formulaire,
      // La forme que le serveur range (« Prénom NOM »).
      nom: nomFamille(nom),
      prenom: prenomAffiche(prenom),
      telephone: telephone.trim(),
      email: email.trim(),
    };
    try {
      const maj = await modifierLeadM.mutateAsync({
        id: lead.id,
        corps: {
          nom: envoye.nom,
          prenom: envoye.prenom || null,
          date_naissance: dateNaissance || null,
          telephone: envoye.telephone || null,
          /* L'email n'est pas modifiable sur la fiche : il ne part pas,
             le PATCH partiel le laisse tel quel en base (une copie périmée
             l'aurait écrasé). */
          titre_poste: titre || null,
          entreprise: entreprise || null,
          linkedin_url: linkedin || null,
          /* Pas de `conseiller_id` : l'attribution se fait dans Mon cabinet
             > Gestion des leads. Le PATCH partiel le
             laisse tel quel ; une copie périmée désassignerait le lead. */
          profil_lead: (societe.profil || null) as ProfilLead | null,
          entreprise_ville: societe.ville.trim() || null,
          entreprise_forme: societe.forme.trim() || null,
          entreprise_siren: societe.siren.trim() || null,
          entreprise_naf: societe.naf.trim() || null,
          entreprise_effectif: societe.effectif.trim() || null,
          entreprise_activite: societe.activite.trim() || null,
          entreprise_exercice: societe.exercice.trim() || null,
          entreprise_region: societe.region.trim() || null,
          entreprise_autres: societe.autres.trim() || null,
          entreprise_ca: ca,
          entreprise_resultat: resultatNet,
        },
      });
      // Enregistré : le formulaire montre ce qui est en base, et rien ne
      // reste « modifié » (Fermer ne demande pas de confirmation).
      remplir(envoye);
      // Le lecteur voit ce qui est enregistré, pas la copie du clic.
      if (maj?.id === lead.id) setFrais({ id: lead.id, lead: maj });
      if (newComment.trim()) {
        await ajouterInteractionM.mutateAsync({ personneId: lead.id, texte: newComment.trim() });
        setNewComment("");
      }
      /* LE SUCCÈS SE DIT ICI : le tiroir
         reste ouvert, la liste qui change est cachée derrière lui ; sans une
         phrase, rien ne distinguerait un enregistrement d'un clic perdu. */
      fait("Enregistré.");
    } catch (e) {
      refus(e, "Erreur d'enregistrement.");
    }
  };

  return (
    <>
    <AlertDialog open={confirmerAbandon} onOpenChange={setConfirmerAbandon}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Quitter sans enregistrer ?</AlertDialogTitle>
          <AlertDialogDescription>
            Les modifications de {nomComplet(lead.prenom, lead.nom)} seront perdues.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Continuer la saisie</AlertDialogCancel>
          <AlertDialogAction
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            onClick={() => {
              // Le formulaire revient à ce qui est enregistré (la référence,
              // pas la copie du clic) : rouvert, il ne ressortira pas la
              // saisie abandonnée.
              remplir(reference);
              setNewComment("");
              effacer();
              onOpenChange(false);
            }}
          >
            Quitter sans enregistrer
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    <PlanifierRDVModal
      lead={planifierRdv ? leadAffiche : null}
      onClose={() => setPlanifierRdv(false)}
      onConfirm={async (leadId, dateRDV, heureRDV, etape) => {
        await promouvoirM.mutateAsync({
          id: leadId, corps: { date_rdv: dateRDV, heure_rdv: heureRDV, etape },
        });
        setPlanifierRdv(false);
        onFait?.(`RDV pris : ${nomComplet(leadAffiche.prenom, leadAffiche.nom)} passe en prospect au R-1.`);
        onOpenChange(false);
      }}
    />
    <Sheet open={open} onOpenChange={demanderFermeture}>
      {/* Colonne flex : le pied Fermer/Enregistrer reste visible sans
          scroller, seule la zone centrale défile si elle déborde. */}
      {/* gap-0 : neutralise le gap-4 de sheetVariants (composant partagé),
          sans effet tant qu'aucun Sheet n'était en flex ; on gère l'espacement
          nous-mêmes (pt-4 du corps, pt-3 du pied) pour ne pas le doubler. */}
      {/* Un `Sheet` est un dialogue Radix : sans description, il faut le dire
          (même règle que `components/ui/dialog.tsx`), sinon l'attribut
          `aria-describedby` pointe sur un élément qui n'existe pas. */}
      {/* Encart FLOTTANT, pas un volet collé au bord : les quatre
          coins sont arrondis et l'ombre portée le détache de l'écran. */}
      <SheetContent
        className="inset-y-3 right-3 h-[calc(100%-1.5rem)] w-[calc(100%-1.5rem)] sm:max-w-xl flex flex-col gap-0 rounded-card border shadow-flottant"
        aria-describedby={undefined}
      >
        {/* QUI EST LE LEAD, une seule fois : « Prénom NOM » en titre, puis le
            poste, l'année de naissance, la pastille de statut et l'étiquette
            du profil. */}
        <SheetHeader className="space-y-0 border-b pb-4 pr-8">
          <div className="flex items-start gap-2.5">
            <UserRound className="mt-0.5 h-5 w-5 shrink-0 text-accent" />
            <div className="min-w-0 space-y-1">
              <SheetTitle className="text-left text-base leading-tight">
                {nomComplet(lead.prenom, lead.nom)}
              </SheetTitle>
              <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                {vu.titre && <span>{vu.titre}</span>}
                {anneeNaissance && <span>né en {anneeNaissance}</span>}
                <PastilleStatutLead statut={leadAffiche.statut_lead} />
                {vu.profil && (
                  <span className="rounded-full border px-2 py-0.5 text-xs">
                    {vu.profil === "dirigeant" ? "Dirigeant" : "Salarié"}
                  </span>
                )}
              </div>
            </div>
          </div>
        </SheetHeader>
        <BandeauRefus messages={refusJournal} />

        {/* px-1/-mx-1 : l'overflow rognerait sinon l'anneau de focus des
            champs (il déborde de quelques px), constaté sur Titre/Poste. */}
        {/* Lecture seule sans la capacité d'écrire le dossier :
            chaque `fieldset` de saisie éteint ses champs ; les gestes de
            lecture (copier le numéro) restent possibles. */}
        <div className="min-w-0 flex-1 overflow-y-auto space-y-4 pt-4 px-1 -mx-1">
          {/* Téléphone en grand et éditable. L'email reste en base et
              n'est pas touché par « Enregistrer ». */}
          <Section
            titre="Téléphone" icone={<Phone />} ton="verte"
          >
            <fieldset disabled={!ecritureDossier} className="min-w-0">
              <Label htmlFor="telephone" className="sr-only">Téléphone</Label>
              <div className="flex items-center gap-2">
                <Input id="telephone" type="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="06 12 34 56 78" className="h-10 bg-background font-mono text-lg font-semibold" />
                {telephoneAVerifier(telephone) && (
                  <span className="marque-badge marque-badge-warning shrink-0 text-xs">À vérifier</span>
                )}
              </div>
            </fieldset>
            <Button
              type="button" size="sm" className="gap-1.5 rounded-full"
              disabled={!telephone.trim()}
              onClick={() => void copierNumero()}
            >
              <Copy className="h-3.5 w-3.5" />Copier le numéro
            </Button>
            {/* L'email sous le numéro, en lecture seule. Il ne part pas
                dans « Enregistrer ». */}
            {leadAffiche.email && <p className="text-sm text-muted-foreground">{leadAffiche.email}</p>}
          </Section>

          {/* UN SEUL BLOC « Holding / Société » pour tous les profils :
              dirigeant, salarié ou inconnu, la
              société est la même fiche ; « Fonction » porte le vrai métier
              de la personne. Saisie sur place, envoyée par « Enregistrer ». */}
          <Section titre="Holding / Société" icone={<Building2 />}>
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-3">
              <Label htmlFor="entreprise" className="sr-only">Nom de la société</Label>
              <Input
                id="entreprise" value={entreprise} placeholder="Nom de la société"
                onChange={(e) => setEntreprise(e.target.value)}
                className={`h-8 px-1.5 text-sm font-semibold ${CHAMP_DISCRET}`}
              />
              <div className="grid grid-cols-2 gap-3">
                <MontantSaisie id="entreprise-ca" libelle="CA Holding / Société" valeur={societe.ca} onChange={(v) => majSociete("ca", v)} />
                <MontantSaisie id="entreprise-resultat" libelle="Résultat Holding / Société" valeur={societe.resultat} onChange={(v) => majSociete("resultat", v)} gras />
              </div>
              <div className="space-y-0.5">
                <LigneSaisie id="titre-poste" libelle="Fonction" valeur={titre} onChange={setTitre} />
                {/* Les lignes et l'ordre du fichier de phoning.
                    Effectif, activité et autres sociétés sont ceux de la
                    société commerciale : ici quand elle est la holding (ou
                    inconnue), sinon dans son propre bloc. */}
                {([
                  ["entreprise-exercice", "Exercice", "exercice"],
                  ["entreprise-forme", "Forme", "forme"],
                  ["entreprise-naf", "NAF", "naf"],
                  ["entreprise-siren", "SIREN", "siren"],
                  ["entreprise-ville", "Ville", "ville"],
                  ["entreprise-region", "Région", "region"],
                  ...(societeOp ? [] : [
                    ["entreprise-effectif", "Effectif", "effectif"],
                    ["entreprise-activite", "Activité", "activite"],
                    ["entreprise-autres", "Autres sociétés", "autres"],
                  ] as const),
                ] as const).map(([id, libelle, cle]) => (
                  <LigneSaisie key={id} id={id} libelle={libelle} valeur={societe[cle]} onChange={(v) => majSociete(cle, v)} />
                ))}
              </div>
            </fieldset>
            {vu.linkedin && (
              <a
                href={vu.linkedin} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-primary underline-offset-4 hover:underline"
              >
                <Linkedin className="h-4 w-4" />Profil LinkedIn
              </a>
            )}
            {leadAffiche.commentaire_import && (
              <div className="tuile-beige rounded-xl p-3">
                <p className="text-xs">Commentaire d'import</p>
                <p className="mt-1 whitespace-pre-wrap text-sm">{leadAffiche.commentaire_import}</p>
              </div>
            )}
          </Section>

          {societeOp && (
            <Section titre="Société commerciale" icone={<Factory />}>
              <p className="text-sm font-semibold">{societeOp}</p>
              <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-0.5">
                {/* `pr-1.5` : la valeur s'aligne sur celles des champs
                    dessous, qui portent ce retrait. */}
                <div className="pr-1.5">
                  <Ligne libelle="CA" valeur={leadAffiche.societe_op_ca == null ? null : montantCompact(leadAffiche.societe_op_ca)} />
                </div>
                {([
                  ["entreprise-effectif", "Effectif", "effectif"],
                  ["entreprise-activite", "Activité", "activite"],
                  ["entreprise-autres", "Autres sociétés", "autres"],
                ] as const).map(([id, libelle, cle]) => (
                  <LigneSaisie key={id} id={id} libelle={libelle} valeur={societe[cle]} onChange={(v) => majSociete(cle, v)} />
                ))}
              </fieldset>
            </Section>
          )}

          {/* L'appel : la grille des huit résultats, ou la raison pour
              laquelle on ne peut pas appeler. Le lecteur sans droit
              d'écriture n'a rien à enregistrer. */}
          {ecritureDossier && (
            <Section titre="Enregistrer l'appel" icone={<PhoneCall />} ton="verte">
              {opposition ? (
                <p className="flex items-center gap-1.5 text-sm font-medium text-destructive">
                  <Lock aria-hidden className="h-3.5 w-3.5" />Opposition : numéro bloqué définitivement
                </p>
              ) : (
                <>
                  {bloque && (
                    <p className="flex items-center gap-1.5 text-sm font-medium text-destructive">
                      <Lock aria-hidden className="h-3.5 w-3.5" />
                      Bloqué · rappel possible le {dateCourte(leadAffiche.bloque_jusqu_au as string)}
                    </p>
                  )}
                  <div role="group" aria-label="Enregistrer l'appel" className="space-y-2">
                    {([true, false] as const).map((decroche) => {
                      // Bloqué par un « pas intéressé » : seule l'opposition
                      // reste offerte (droit RGPD, le serveur l'accepte
                      // toujours).
                      const resultats = RESULTATS_APPEL
                        .filter((r) => r.decroche === decroche)
                        .filter((r) => !bloque || r.code === "opposition");
                      if (resultats.length === 0) return null;
                      return (
                        <div key={String(decroche)}>
                          {!bloque && (
                            <p className="mb-1.5 text-xs text-muted-foreground">
                              {decroche ? "A décroché" : "N'a pas décroché"}
                            </p>
                          )}
                          <div className="flex flex-wrap gap-1.5">
                            {resultats.map((r) => (
                              <Button
                                key={r.code} type="button" variant="outline" size="sm"
                                disabled={appelEnCours}
                                aria-pressed={formulaireAppel === r.code}
                                onClick={() => {
                                  if (r.code === "rdv") prendreRdv();
                                  else if (r.exigeDate || r.exigeCommentaire || r.confirmation) setFormulaireAppel(r.code);
                                  else void enregistrerAppel(r.code);
                                }}
                              >
                                {r.libelle}
                              </Button>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {formulaireAppel && (
                    <FormulaireAppel
                      key={formulaireAppel}
                      resultat={formulaireAppel}
                      enCours={appelEnCours}
                      onRetour={() => setFormulaireAppel(null)}
                      onValider={(saisie) => void enregistrerAppel(formulaireAppel, saisie)}
                    />
                  )}
                </>
              )}
            </Section>
          )}

          {/* Le journal des appels (heure de Paris). « Annuler la dernière
              action » reste offert sur une opposition ou un hors cible : on
              corrige ainsi un clic malheureux. */}
          <Section
            titre="Historique des appels (heure de Paris)" icone={<History />}
            action={
              ecritureDossier && appels.length > 0 ? (
                <Button
                  type="button" variant="ghost" size="sm"
                  className="h-7 gap-1 text-xs text-destructive hover:text-destructive"
                  disabled={appelEnCours}
                  onClick={() => void annulerDernierAppel()}
                >
                  <Undo2 aria-hidden className="h-3 w-3" />Annuler la dernière action
                </Button>
              ) : undefined
            }
          >
            {appelsQ.isLoading ? (
              <p className="text-sm text-muted-foreground">Chargement…</p>
            ) : appels.length > 0 ? (
              <ol className="space-y-2">
                {appels.map((a) => (
                  <li key={a.id} className="rounded-lg border bg-background p-2.5">
                    <div className="flex items-baseline justify-between gap-2">
                      <b className="text-sm">{resultatAppel(a.resultat).libelle}</b>
                      <span className="text-xs text-muted-foreground">
                        {dateHeureParis(a.appele_le)}
                        {a.auteur_nom ? ` · ${a.auteur_nom}` : ""}
                      </span>
                    </div>
                    {a.date_prevue && (
                      <div className="text-xs text-muted-foreground">Prévu le {dateHeureParis(a.date_prevue)}</div>
                    )}
                    {a.commentaire && <p className="text-sm whitespace-pre-wrap">{a.commentaire}</p>}
                  </li>
                ))}
                {leadAffiche.commentaire_import && (
                  <li className="rounded-lg border border-dashed bg-background p-2.5">
                    <div className="text-xs text-muted-foreground">Commentaire d'import</div>
                    <p className="text-sm whitespace-pre-wrap">{leadAffiche.commentaire_import}</p>
                  </li>
                )}
              </ol>
            ) : leadAffiche.commentaire_import ? (
              <ol>
                <li className="rounded-lg border border-dashed bg-background p-2.5">
                  <div className="text-xs text-muted-foreground">Commentaire d'import</div>
                  <p className="text-sm whitespace-pre-wrap">{leadAffiche.commentaire_import}</p>
                </li>
              </ol>
            ) : (
              <p className="text-sm text-muted-foreground">Aucun appel pour l'instant.</p>
            )}
          </Section>

          {/* Commentaires, sous l'historique des appels */}
          <Section titre="Historique des commentaires" icone={<MessageSquare />}>
            {interactionsQ.isLoading ? (
              <p className="text-sm text-muted-foreground">Chargement…</p>
            ) : interactions.length > 0 ? (
              <div className="space-y-2 max-h-36 overflow-y-auto">
                {interactions.map((i) => (
                  <div key={i.id} className="rounded-lg border bg-background p-2.5">
                    <div className="typo-micro uppercase tracking-wider text-muted-foreground mb-1">
                      {dateHeure(i.date)}
                      {i.auteur_nom ? ` · ${i.auteur_nom}` : ""}
                    </div>
                    <p className="text-sm whitespace-pre-wrap">{i.texte}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">Aucun commentaire.</p>
            )}
            <fieldset disabled={!ecritureDossier} className="min-w-0">
              <Label className="text-xs">Nouveau commentaire</Label>
              <Textarea
                value={newComment}
                onChange={(e) => setNewComment(e.target.value)}
                placeholder="Ajouter un commentaire…"
                rows={2}
                className="mt-1 text-sm bg-background"
              />
            </fieldset>
          </Section>

          {/* Identité (les imports LinkedIn polluent le nom, ex.
              "Prénom CPA Auditeur NOM" pour NOM). La société et la
              fonction se corrigent dans le bloc « Holding / Société ».
              Pas de champ « Assigné à » : l'attribution
              se fait dans Mon cabinet > Gestion des leads, la colonne
              Conseiller du tableau la montre. */}
          <Section titre="Identité" icone={<UserCheck />}>
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label className="text-xs">Prénom</Label>
                  <Input value={prenom} onChange={(e) => setPrenom(e.target.value)} onBlur={(e) => setPrenom(prenomAffiche(e.target.value))} placeholder="Prénom" className="h-9 mt-1 bg-background" />
                </div>
                <div>
                  <Label className="text-xs">Nom</Label>
                  {/* La casse se forme à la sortie du champ (« Prénom NOM »). */}
                  <Input value={nom} onChange={(e) => setNom(e.target.value)} onBlur={(e) => setNom(nomFamille(e.target.value))} placeholder="Nom" className="h-9 mt-1 bg-background" />
                </div>
                <div>
                  <Label htmlFor="profil-lead" className="text-xs">Profil</Label>
                  <select
                    id="profil-lead" value={societe.profil}
                    onChange={(e) => majSociete("profil", e.target.value)}
                    className="mt-1 h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                  >
                    <option value="" />
                    <option value="dirigeant">Dirigeant</option>
                    <option value="salarie">Salarié</option>
                  </select>
                </div>
                {/* Anniversaires clients. */}
                <div>
                  <Label htmlFor="date-naissance" className="text-xs">Date de naissance</Label>
                  <ChampDateIso id="date-naissance" value={dateNaissance} onChange={(v) => setDateNaissance(v)} className="h-9 mt-1 bg-background" />
                </div>
              </div>
              <div>
                <Label className="text-xs flex items-center gap-1.5"><Linkedin className="h-3 w-3" />URL LinkedIn</Label>
                <div className="flex gap-1.5 mt-1">
                  <Input value={linkedin} onChange={(e) => setLinkedin(e.target.value)} placeholder="https://linkedin.com/in/..." className="h-9 bg-background" />
                  {linkedin && (
                    <Button asChild variant="outline" size="icon" className="h-9 w-9 shrink-0">
                      <a href={linkedin} target="_blank" rel="noopener noreferrer" aria-label="Ouvrir le profil LinkedIn"><ExternalLink className="h-3.5 w-3.5" /></a>
                    </Button>
                  )}
                </div>
              </div>
            </fieldset>
          </Section>

          {/* Données et RGPD : lecture seule. Aucune case « information
              donnée ». */}
          <Section titre="Données et RGPD" icone={<ShieldCheck />} ton="verte">
            <div className="space-y-1.5">
              <Ligne libelle="Source" valeur={leadAffiche.source_donnees || (leadAffiche.origine ? LIBELLES_ORIGINE[leadAffiche.origine] : null)} />
              <Ligne libelle="Base légale" valeur={leadAffiche.base_legale} />
              <Ligne libelle="Date de collecte" valeur={leadAffiche.date_collecte ? dateCourte(leadAffiche.date_collecte) : null} />
              <Ligne libelle="Date de purge" valeur={leadAffiche.date_purge ? dateCourte(leadAffiche.date_purge) : null} />
              <Ligne libelle="Information donnée le" valeur={leadAffiche.info_donnee_le ? dateParis(leadAffiche.info_donnee_le) : null} />
            </div>
          </Section>
        </div>

        {/* LE GESTE DESTRUCTEUR À GAUCHE, loin des deux autres : un
            bouton pour supprimer le lead. Un lead saisi deux fois, ou sur un
            mauvais nom, resterait sinon à vie. Collé à « Enregistrer », il se
            cliquerait par ricochet ; en `ghost`, il ne prétend pas être
            l'action principale du tiroir.

            IL NE DEVINE RIEN : la confirmation lit ce que le serveur ferait :
            suppression, archivage d'une fiche qui
            porte une trace opposable, ou refus (dirige une société, porte le
            bilan d'un foyer), et c'est SON message qui s'affiche. */}
        <div className="mt-3 flex items-center justify-between gap-2 border-t pt-3">
          {ecritureDossier && <>
            <Button
              variant="ghost" size="sm"
              disabled={supprimerLeadM.isPending}
              className="text-xs text-destructive hover:text-destructive"
              onClick={() => setConfirmerSuppression(true)}
            >
              {supprimerLeadM.isPending ? "Suppression…" : "Supprimer le lead"}
            </Button>
            {/* LE NOM ENREGISTRÉ, pas celui du formulaire : une correction
                non enregistrée annoncerait la suppression d'un nom qui
                n'existe nulle part. */}
            <ConfirmationSuppressionFiche
              personneId={lead.id}
              nom={nomComplet(lead.prenom, lead.nom)}
              ouvert={confirmerSuppression}
              surOuvert={setConfirmerSuppression}
              surConfirmer={async () => {
                try {
                  await supprimerLeadM.mutateAsync(lead.id);
                  // Le tiroir se ferme APRÈS : ouvert sur une ligne qui
                  // n'existe plus, il montrerait un formulaire dont
                  // chaque enregistrement partirait en 404.
                  onOpenChange(false);
                } catch (e) {
                  refus(e, "Le lead n'a pas pu être supprimé.");
                }
              }}
            />
          </>}
          <CompteRendu valeur={compteRendu} className="mr-auto" />
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => demanderFermeture(false)}>Fermer</Button>
            {/* Rien à envoyer, rien à cliquer */}
            {ecritureDossier && (
              <Button onClick={handleSave} disabled={saving || !modifie}>
                <Save className="h-3.5 w-3.5 mr-1.5" />
                {saving ? "Enregistrement…" : "Enregistrer"}
              </Button>
            )}
          </div>
        </div>
      </SheetContent>
    </Sheet>
    </>
  );
}
