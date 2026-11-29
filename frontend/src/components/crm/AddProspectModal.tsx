import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { messageErreur } from "@/lib/erreurs";
import { ApiError, enregistrerFichePatrimoniale, lireFichePatrimoniale, versionDeLaFiche } from "@/lib/api";
import { creerConjointFoyer } from "@/lib/api-base-client";
import { ChampDate } from "@/components/commun/ChampDate";
import { clesCrm, useCreerProspect, useReferentielConseillers } from "@/hooks/useCrm";
import { invaliderFoyer } from "@/hooks/useFoyer";
import { noteDateNaissance } from "@/lib/date-locale";
import { SITUATIONS_A_LA_SAISIE, celluleConjoint } from "@/lib/situation-familiale";
import {
  LIBELLES_ORIGINE,
  type Civilite, type OriginePersonne,
  type ReferentielCabinet,
} from "@/lib/api-types";
import { nomComplet, nomFamille, prenomAffiche } from "@/lib/noms";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useMoi } from "@/hooks/useMoi";
import { cabinetRetenu, cabinetsDeCreation, conseillersDeCreation } from "@/lib/cabinets-de-creation";
import { AvertissementDoublons } from "@/components/crm/AvertissementDoublons";
import { useDoublonsAvantCreation } from "@/hooks/useDoublonsAvantCreation";
import { ChampDateIso } from "@/components/commun/ChampDate";
import { Field } from "@/components/commun/ChampsFiche";
import { CORPS_FENETRE, ENTETE_FENETRE, FENETRE_SAISIE, PIED_FENETRE } from "@/components/commun/GabaritFenetre";

/** Les champs dont une saisie se perd à la fermeture. */
const CHAMPS_SAISIS = [
  "prenom", "nom", "email", "telephone", "date_rdv", "situation", "date_union", "conjoint_prenom", "conjoint_nom",
] as const;

const schema = z.object({
  // Facultative : un « M. » par défaut partirait dans les documents et les
  // mails sans que personne l'ait choisi.
  civilite: z.string(),
  prenom: z.string().trim().min(1, "Prénom requis").max(80),
  nom: z.string().trim().min(1, "Nom requis").max(80),
  email: z.string().trim().email("Email invalide").max(255).optional().or(z.literal("")),
  telephone: z.string().trim().max(30).optional().or(z.literal("")),
  origine: z.string().optional().or(z.literal("")),
  conseiller_id: z.string().optional(),
  date_rdv: z.string().optional().or(z.literal("")),
});

/* L'essentiel seulement. Code postal, ville,
   profession et notes / objectifs se complètent dans la fiche au R0 (les
   colonnes restent en base). */
/* La situation familiale se renseigne dès la
   création ; en cas d'union, sa date et le conjoint, dont la fiche naît alors
   (route de création du foyer, comme « Créer la fiche du conjoint »). */
const FORM_INITIAL = {
  civilite: "", prenom: "", nom: "", email: "", telephone: "",
  origine: "", conseiller_id: "", cabinet_id: "", date_rdv: "",
  situation: "", date_union: "", conjoint_prenom: "", conjoint_nom: "",
};

/** Ce qui reste à faire après la création du prospect, et ce qui est déjà
 *  fait : un réessai ne recrée ni le prospect, ni une fiche écrite. */
type SuiteDeCreation = { id: string; ficheEcrite: boolean };

export function AddProspectModal({
  open, onClose, cabinets, onCree,
}: {
  open: boolean;
  onClose: () => void;
  /** Depuis « Nouveau client » du menu, la fiche créée s'ouvre. */
  onCree?: (personneId: string) => void;
  /* Fournis par CRM.tsx (même source que la barre de filtres et les autres
     modales : un seul câblage). */
  cabinets: ReferentielCabinet[];
}) {
  const [form, setForm] = useState(FORM_INITIAL);
  const [saving, setSaving] = useState(false);
  const creerProspectM = useCreerProspect();
  const queryClient = useQueryClient();
  /* Le prospect est créé mais sa situation familiale ou son conjoint
     n'ont pas suivi ; « Réessayer » ne refait que ce qui manque. Une
     référence pour le réessai, lue au clic ; l'état pour l'affichage. */
  const [suite, setSuite] = useState<SuiteDeCreation | null>(null);
  const suiteRef = useRef<SuiteDeCreation | null>(null);
  const poserSuite = (valeur: SuiteDeCreation | null) => {
    suiteRef.current = valeur;
    setSuite(valeur);
  };
  /** La cellule de l'union (« Date du mariage »...), celle de la fiche. Un
   *  conjoint ACTUEL seulement : le précédent se saisit dans la fiche. */
  const cellule = celluleConjoint(form.situation);
  const union = cellule !== null && !cellule.precedent;

  /* Formulaire vierge à chaque ouverture : un cabinet choisi puis annulé ne
     doit pas survivre au prospect suivant.

     LE PREMIER CABINET EST PRÉSÉLECTIONNÉ quand il y en a plusieurs. Sans
     `cabinet_id`, le serveur ne tranche que si le conseiller désigné n'a
     qu'un cabinet, et rend sinon 409 `cabinet_ambigu` une fois le
     formulaire entièrement rempli. Un défaut qui échoue n'est pas un défaut.

     Préselection plutôt que choix obligatoire : le champ montre en toutes
     lettres le cabinet retenu et se change d'un clic, là où un sélecteur vide
     ajouterait un refus de plus à chaque création pour un champ auquel
     personne ne pense. Le cabinet du dernier prospect créé serait plus fin,
     mais il demande une préférence stockée que rien ne porte aujourd'hui. */
  /* DÉPENDANCES PRIMITIVES, jamais le tableau : `CRM.tsx` passe
     `data?.cabinets ?? []`, donc un tableau NEUF à chaque rendu tant que la
     requête n'a pas répondu. Dépendre de la référence rejouait l'effet à
     chaque rendu et effaçait la saisie en cours. */
  const nbCabinets = cabinets.length;
  const premierCabinet = cabinets[0]?.id ?? "";
  useEffect(() => {
    if (open) {
      setForm({
        ...FORM_INITIAL,
        cabinet_id: nbCabinets > 1 ? premierCabinet : "",
      });
      suiteRef.current = null;
      setSuite(null);
    }
  }, [open, nbCabinets, premierCabinet]);

  const { data: conseillers = [] } = useReferentielConseillers();

  /* LE CONSEILLER CONNECTÉ EST PRÉSÉLECTIONNÉ, plutôt que « Non assigné ».
     Même doctrine que le cabinet juste au-dessus : le champ montre le retenu
     en toutes lettres et se change d'un clic. Effet séparé et SANS remise à
     zéro : `/moi` et le référentiel peuvent répondre après l'ouverture, on ne
     pose alors le défaut que sur un champ encore vide, jamais sur une saisie.
     Déclaré APRÈS l'effet de réinitialisation : le même cycle d'ouverture
     vide d'abord, présélectionne ensuite. */
  const { data: moi } = useMoi();
  const moiId = moi?.id ?? "";
  // Ceux pour qui l'on crée, pas ceux qu'on lit.
  const proposables = conseillersDeCreation(conseillers, cabinets, moiId);
  const moiEstConseiller = proposables.some((c) => c.id === moiId);
  useEffect(() => {
    if (open && moiEstConseiller) {
      setForm((f) => (f.conseiller_id === "" ? { ...f, conseiller_id: moiId } : f));
    }
    // `nbCabinets` : quand les cabinets arrivent APRÈS l'ouverture, l'effet
    // de réinitialisation rejoue et remet le champ à vide ; sans cette
    // dépendance, la présélection ne le suivait pas.
  }, [open, moiEstConseiller, moiId, nbCabinets]);

  /* LE MENU NE PROPOSE QUE LES CABINETS OÙ L'ON CRÉE POUR CE CONSEILLER :
     ceux que la garde accepte et où il est
     rattaché ; un seul possible est présélectionné. */
  const cabinetsPossibles = cabinetsDeCreation(cabinets, form.conseiller_id, moiId, conseillers);
  const cabinetEnvoye = nbCabinets > 1 ? cabinetRetenu(cabinetsPossibles, form.cabinet_id) : "";

  const doublons = useDoublonsAvantCreation();
  const { oublier } = doublons;
  useEffect(() => { if (open) oublier(); }, [open, oublier]);
  /* L'avertissement vit au bas du corps qui défile ; quand il paraît,
     il vient à l'écran, à côté de « Ajouter quand même » qui reste au pied. */
  const avertissementRef = useRef<HTMLDivElement>(null);
  const nbDoublons = doublons.correspondances.length;
  useEffect(() => {
    if (nbDoublons > 0) avertissementRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [nbDoublons]);

  const set = (k: string, v: string) => {
    setForm(f => ({ ...f, [k]: v }));
    // Une saisie qui change se revérifie : l'avertissement portait sur l'autre.
    if (["nom", "prenom", "telephone", "email", "cabinet_id"].includes(k)) oublier();
  };

  /* UN CLIC À CÔTÉ NE JETTE PAS LA SAISIE : la modale ne se ferme pas au
     clic extérieur. Annuler et Échap restent des gestes délibérés. */
  const saisieEnCours = CHAMPS_SAISIS.some((k) => form[k].trim() !== "");

  /* LES REFUS DE CE FORMULAIRE, DANS SON PIED, pas en `toast.error` (muet) :
     sinon un champ mal rempli, un cabinet ambigu ou un 422 du serveur
     laissent le bouton « Enregistrer » rendre la main sans un mot, et le
     conseiller clique à nouveau sur le même formulaire. */
  const { compteRendu, refus, effacer } = useCompteRendu();

  /** La situation familiale sur la fiche du prospect créé, puis le
   *  conjoint, créé et rattaché d'un seul geste (route du foyer). La fiche
   *  d'abord : le foyer formé, le bilan se lit sur elle. `miroirsIdentite`
   *  faux : cet écran n'écrit pas l'identité de la fiche. */
  const completerLaFamille = async (etat: SuiteDeCreation) => {
    if (!form.situation) return;
    if (!etat.ficheEcrite) {
      const fiche = await lireFichePatrimoniale(etat.id);
      await enregistrerFichePatrimoniale(etat.id, {
        ...(fiche.donnees ?? {}),
        situationMatrimoniale: form.situation,
        ...(union && form.date_union.trim() ? { dateUnion: form.date_union.trim() } : {}),
      }, { version: versionDeLaFiche(fiche), miroirsIdentite: false });
      etat.ficheEcrite = true;
    }
    if (union && form.conjoint_nom.trim()) {
      await creerConjointFoyer(etat.id, {
        nom: nomFamille(form.conjoint_nom.trim()),
        prenom: prenomAffiche(form.conjoint_prenom.trim()) || null,
      });
      invaliderFoyer(queryClient);
      void queryClient.invalidateQueries({ queryKey: clesCrm.prospects() });
      void queryClient.invalidateQueries({ queryKey: clesCrm.kanban() });
    }
  };

  /** Après la création : la famille, puis la fenêtre se ferme. Un échec garde
   *  la fenêtre ouverte et le dit ; le prospect, lui, existe déjà. */
  const finir = async (etat: SuiteDeCreation) => {
    try {
      await completerLaFamille(etat);
    } catch (e) {
      poserSuite({ ...etat });
      const quoi = etat.ficheEcrite
        ? "la fiche du conjoint n'a pas pu être créée"
        : "sa situation familiale n'a pas pu être enregistrée";
      const detail = e instanceof ApiError ? ` (${messageErreur(e, "")})` : "";
      refus(null, `Le prospect est créé, mais ${quoi}${detail}. Réessayez, ou complétez-la dans sa fiche.`);
      return;
    }
    poserSuite(null);
    setForm(FORM_INITIAL);
    onClose();
    onCree?.(etat.id);
  };

  /** Fermer après une création dont la suite a échoué : le prospect existe,
   *  sa fiche s'ouvre comme après une création réussie. */
  const fermer = () => {
    // L'écriture de la famille en cours ne se coupe pas (Échap, croix) : son
    // échec n'aurait plus de fenêtre où se dire.
    if (saving) return;
    const enSuspens = suiteRef.current;
    if (!enSuspens) {
      onClose();
      return;
    }
    poserSuite(null);
    setForm(FORM_INITIAL);
    onClose();
    onCree?.(enSuspens.id);
  };

  const handleSave = async () => {
    effacer();
    if (suiteRef.current) {
      setSaving(true);
      try {
        await finir(suiteRef.current);
      } finally {
        setSaving(false);
      }
      return;
    }
    const parsed = schema.safeParse(form);
    if (!parsed.success) {
      refus(null, parsed.error.issues[0]?.message || "Formulaire invalide.");
      return;
    }
    /* Un prénom de conjoint sans nom ne créerait rien, sans un mot. */
    if (union && form.conjoint_prenom.trim() && !form.conjoint_nom.trim()) {
      refus(null, "Nom du conjoint requis pour créer sa fiche.");
      return;
    }
    setSaving(true);
    try {
      const libre = await doublons.peutCreer({
        nom: form.nom.trim(),
        prenom: form.prenom.trim(),
        telephone: form.telephone.trim() || null,
        email: form.email.trim() || null,
      }, cabinetEnvoye || undefined);
      if (!libre) return;
      const cree = await creerProspectM.mutateAsync({
        civilite: (form.civilite || undefined) as Civilite | undefined,
        prenom: form.prenom.trim(),
        nom: form.nom.trim(),
        email: form.email.trim() || undefined,
        telephone: form.telephone.trim() || undefined,
        origine: (form.origine || undefined) as OriginePersonne | undefined,
        conseiller_id: form.conseiller_id || undefined,
        cabinet_id: cabinetEnvoye || undefined,
        date_rdv: form.date_rdv || undefined,
        // Un prospect ajouté à la main démarre toujours au R-1 : l'étape
        // d'entrée ne se choisit pas.
        etape: "r_moins_1",
      });
      await finir({ id: cree.id, ficheEcrite: false });
    } catch (e) {
      /* `messageErreur` DÉPLIE DÉJÀ LE 422 champ par champ, et il en
         nomme TOUS les champs là où ce bloc n'en gardait que le premier.
         Reste le seul cas qui demande une phrase à nous : `cabinet_ambigu`,
         dont le message serveur ne dit pas le geste. */
      if (e instanceof ApiError && e.code === "cabinet_ambigu") {
        refus(null, "Cabinet ambigu : choisissez le cabinet de rattachement.");
      } else {
        refus(e, "Erreur inattendue.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && fermer()}>
      {/* Le gabarit des fenêtres de saisie (`GabaritFenetre`). Si la fenêtre
          défile entière, « Ajouter » sort du cadre à 695 px de haut :
          en-tête et pied fixes, seul le
          corps défile ; libellés (`Field`) et champs de 36 px communs. */}
      <DialogContent
        className={FENETRE_SAISIE}
        aria-describedby={undefined}
        onInteractOutside={(e) => { if (saisieEnCours) e.preventDefault(); }}
      >
        <DialogHeader className={ENTETE_FENETRE}>
          <DialogTitle>Ajouter un prospect</DialogTitle>
        </DialogHeader>

        <div className={CORPS_FENETRE} data-testid="corps-fenetre">

        {/* Une colonne sous 640 px : à 390, deux colonnes
            tronquaient les listes (« Cabinet de… »). */}
        {/* Après une création dont la suite a échoué, la saisie est figée :
            « Réessayer » rejoue ce qui manque, telle quelle. */}
        <fieldset disabled={suite !== null} className="min-w-0 space-y-4">
        <div className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2">
          {/* Les libellés nomment leur champ (`Field`, `ui/libelle-champ`).
              Civilité et Origine restent vides tant que rien n'est
              choisi, sans texte de remplacement (« - Non renseignée - »). */}
          <Field label="Civilité">
            <Select value={form.civilite} onValueChange={(v) => set("civilite", v)}>
              <SelectTrigger className="h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="M.">M.</SelectItem>
                <SelectItem value="Mme">Mme</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          <Field label="Prénom *">
            <Input id="prospect-prenom" className="h-9" value={form.prenom} onChange={(e) => set("prenom", e.target.value)} onBlur={(e) => set("prenom", prenomAffiche(e.target.value))} maxLength={80} />
          </Field>
          <Field label="Nom *">
            {/* La casse se forme à la sortie du champ (« Prénom NOM »). */}
            <Input id="prospect-nom" className="h-9" value={form.nom} onChange={(e) => set("nom", e.target.value)} onBlur={(e) => set("nom", nomFamille(e.target.value))} maxLength={80} />
          </Field>

          <Field label="Téléphone">
            <Input className="h-9" value={form.telephone} onChange={(e) => set("telephone", e.target.value)} maxLength={30} />
          </Field>
          <Field label="Email">
            <Input type="email" className="h-9" value={form.email} onChange={(e) => set("email", e.target.value)} maxLength={255} />
          </Field>
          <Field label="Origine">
            <Select value={form.origine} onValueChange={(v) => set("origine", v)}>
              <SelectTrigger className="h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                {Object.entries(LIBELLES_ORIGINE).map(([valeur, libelle]) => (
                  <SelectItem key={valeur} value={valeur}>{libelle}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>

          <Field label="Date prochain RDV">
            <ChampDateIso id="prospect-date-rdv" className="h-9" value={form.date_rdv} onChange={(v) => set("date_rdv", v)} />
          </Field>
          {/* « Non assigné » reste une option : c'est un choix (aucun
              conseiller), pas un texte de remplacement. */}
          <Field label="Conseiller">
            <Select value={form.conseiller_id || "none"} onValueChange={(v) => set("conseiller_id", v === "none" ? "" : v)}>
              <SelectTrigger className="h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="none">- Non assigné -</SelectItem>
                {proposables.map((c) => (
                  <SelectItem key={c.id} value={c.id}>{nomComplet(c.prenom, c.nom)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>

          {/* Un seul cabinet visible : le serveur tranche seul, rien ne
              s'affiche. A plusieurs (compte admin ou responsable), le champ
              porte TOUJOURS un cabinet : le premier par défaut, changeable
              d'un clic. Pas d'option « Automatique » :
              elle prendrait 409 cabinet_ambigu sur un conseiller rattaché à
              plusieurs cabinets, et sur un prospect sans conseiller désigné. */}
          {cabinets.length > 1 && cabinetsPossibles.length > 0 && (
            <Field label="Cabinet de rattachement">
              <Select value={cabinetEnvoye} onValueChange={(v) => set("cabinet_id", v)}>
                <SelectTrigger className="h-9"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {cabinetsPossibles.map((c) => (
                    <SelectItem key={c.id} value={c.id}>{c.nom}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          )}

        </div>

        {/* La situation familiale dès la
            création ; une union ouvre sa date et le conjoint, dont la fiche
            naît avec celle-ci. Mêmes libellés que la fiche. Vide tant
            que rien n'est choisi ; la date en un seul champ. */}
        <div className="grid grid-cols-1 gap-x-6 gap-y-4 border-t pt-4 sm:grid-cols-2">
          <Field label="Situation matrimoniale">
            <Select value={form.situation} onValueChange={(v) => set("situation", v)}>
              <SelectTrigger id="prospect-situation" className="h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                {SITUATIONS_A_LA_SAISIE.map((situation) => (
                  <SelectItem key={situation} value={situation}>{situation}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          {union && cellule && (
            <>
              <Field label={cellule.date}>
                <ChampDate id="prospect-date-union" className="h-9" value={form.date_union} onChange={(v) => set("date_union", v)} />
                {form.date_union.length >= 10 && noteDateNaissance(form.date_union) && (
                  <p role="status" className="typo-erreur-champ">{noteDateNaissance(form.date_union)}</p>
                )}
              </Field>
              <Field label="Prénom du conjoint">
                <Input id="prospect-conjoint-prenom" className="h-9" value={form.conjoint_prenom} onChange={(e) => set("conjoint_prenom", e.target.value)} onBlur={(e) => set("conjoint_prenom", prenomAffiche(e.target.value))} maxLength={80} />
              </Field>
              <Field label="Nom du conjoint">
                <Input id="prospect-conjoint-nom" className="h-9" value={form.conjoint_nom} onChange={(e) => set("conjoint_nom", e.target.value)} onBlur={(e) => set("conjoint_nom", nomFamille(e.target.value))} maxLength={80} />
              </Field>
            </>
          )}
        </div>

        </fieldset>

        <div ref={avertissementRef} className="mt-4 empty:hidden">
          <AvertissementDoublons correspondances={doublons.correspondances} />
        </div>
        </div>
        <DialogFooter className={`${PIED_FENETRE} flex-col items-stretch sm:flex-row sm:items-center sm:space-x-0`} data-testid="pied-fenetre">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={fermer} disabled={saving}>{suite ? "Fermer" : "Annuler"}</Button>
          <Button onClick={handleSave} disabled={saving}>
            {saving ? "Enregistrement…" : suite ? "Réessayer" : doublons.averti ? "Ajouter quand même" : "Ajouter"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
