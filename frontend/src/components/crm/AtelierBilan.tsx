/* L'ATELIER DU BILAN À SIGNER.
 *
 * Un clic sur le bilan patrimonial ouvre cet atelier : on y voit les
 * informations manquantes, on les remplit, puis on voit l'aperçu et on
 * télécharge le bilan.
 *
 * Trois temps, dans cet ordre, parce que c'est l'ordre du rendez-vous :
 * ce qui manque, ce que ça donne, ce qu'on emporte.
 *
 * CE QUI MANQUE VIENT DU SERVEUR (`/bilan-patrimonial/apercu`), pas
 * d'un calcul d'écran : c'est le même verdict que celui imprimé sur
 * l'exemplaire de travail, et deux verdicts qui divergeraient feraient
 * signer un bilan que l'écran croyait complet.
 *
 * LA SAISIE ÉCRIT DANS LA FICHE, par le `set` de la fiche elle-même : même
 * enregistrement automatique, même verrou optimiste, même journal. L'atelier
 * n'a pas d'état à lui et ne sait pas enregistrer : il ne peut donc pas
 * diverger de la fiche.
 *
 * CE QUI EST ICI ET CE QUI N'Y EST PAS : un bloc qui manque est un bloc
 * VIDE, et ce qu'on y fait d'abord, c'est poser les premières lignes.
 * L'atelier les pose. La gestion fine (attributions, réordonnancement,
 * suppression, blocs déjà remplis) reste dans les onglets du bilan, à un
 * clic. La refaire ici donnerait deux éditeurs pour la même donnée.
 *
 * LE CYCLE CRÉER/RECOMPOSER/FIGER VIT DANS `useAtelierDocument`, partagé
 * avec `AtelierDER.tsx` plutôt que copié. Ce qui reste ici est propre au bilan :
 * les blocs manquants, la
 * carte de titre, le rafraîchissement manuel de l'aperçu.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft, Check, Loader2, PencilLine,
  RefreshCw, } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApercuPdfDocument } from "@/components/crm/ApercuPdfDocument";
import { TableauObjectifs } from "@/components/commun/TableauObjectifs";
import { objectifVierge, reprendreObjectifs } from "@/lib/objectifs";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { apercuDuBilan, type ManqueBilan } from "@/lib/api-bilan";
import { BoutonGenerer } from "@/components/commun/ActionsCommunes";
import { GestesDocument } from "@/components/crm/GestesDocument";
import { useAtelierDocument } from "@/hooks/useAtelierDocument";
import { projeterCreditsHistoriques } from "@/lib/bilan-credits";
import CompteRendu from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";

type CleManque =
  | "etat_civil"
  | "revenus"
  | "charges"
  | "objectifs";

/** Les charges du foyer, dans l'ordre où le conseiller les demande. La CASE
 *  COMMUNE seulement : l'atelier pose le montant du foyer, la répartition
 *  entre les deux membres se fait dans l'onglet. */
const CHARGES: { cle: string; libelle: string }[] = [
  { cle: "impotRevenu", libelle: "Impôt sur le revenu" },
  { cle: "taxeFonciere", libelle: "Taxes foncières" },
  { cle: "chargesEmprunt", libelle: "Charges d'emprunt (annuel)" },
  { cle: "loyerCharges", libelle: "Loyer et charges d'habitation" },
  { cle: "pensionsAlimentaires", libelle: "Pensions alimentaires versées" },
  // « Employé à domicile » : le même libellé partout à l'écran.
  { cle: "salariesDomicile", libelle: "Employé à domicile" },
  { cle: "donsAssociations", libelle: "Dons aux associations" },
  { cle: "prevoyanceCharges", libelle: "Prévoyance" },
  { cle: "autresCharges", libelle: "Autres charges" },
];

/** Le bloc Crédits est rempli : la charge d'emprunt en vient (même
 *  lecture que `mensualitesDeCreditAnnuelles`), et la case `chargesEmprunt`
 *  d'avant n'est plus lue. La proposer quand même faisait saisir un montant
 *  ignoré. */
function creditsSaisis(valeurs: Record<string, unknown>): boolean {
  const saisis = Array.isArray(valeurs.credits) ? valeurs.credits : [];
  const lignes = saisis.length > 0
    ? saisis
    : projeterCreditsHistoriques(valeurs.creditsEnCours as never);
  return lignes.length > 0;
}

export interface AtelierBilanProps {
  personneId: string;
  /** La fiche telle que l'écran la tient, et son setter. L'atelier ne
   *  duplique ni l'un ni l'autre. */
  valeurs: Record<string, unknown>;
  poser: (cle: string, valeur: unknown) => void;
  /** L'éditeur de revenus, monté par la fiche avec tout son contexte
   *  (sociétés, biens, référentiel, charges). Passé plutôt que reconstruit :
   *  c'est le MÊME composant que l'onglet Revenus. */
  editeurRevenus: React.ReactNode;
  /** Les objectifs proposés, repris de la fiche. */
  objectifsProposes: readonly string[];
  /** Ouvrir l'onglet du bilan qui gère ce bloc en détail. */
  onAllerA: (section: string) => void;
  /** Revenir au dossier réglementaire. L'atelier n'est pas une entrée de
   *  menu : on y entre par la ligne du bilan,
   *  on en sort par cette flèche. Sans elle, l'écran serait un cul-de-sac. */
  onRetour: () => void;
  /** LE NUMÉRO D'ENREGISTREMENT DE LA FICHE. La fiche s'enregistre toute
   *  seule après chaque saisie ; sans ce numéro, l'atelier tiendrait son
   *  verdict et son aperçu jusqu'à « Revérifier », et un bloc rempli
   *  resterait « à compléter » sous les yeux du conseiller. La fiche incrémente ce
   *  numéro à chaque enregistrement réussi, il entre dans la clé de cache,
   *  et tout se remet à jour tout seul. */
  versionFiche?: number;
}

type EtatBilan =
  | "absent" | "brouillon" | "finalise" | "envoye_signature" | "signe" | "refuse";

/** Ce que l'écran DIT de l'état, et le geste qui vient. Pas de geste = le
 *  document n'attend plus rien ici.
 *
 *  AUCUN ENVOI D'ICI : les signatures n'ont qu'un point de sortie, l'onglet
 *  conformité, et DER, questionnaires et bilan partent en UNE enveloppe. Le
 *  document figé renvoie donc à la Conformité client, qui le coche. Le
 *  conseiller signe en premier, puis le client. */
const ETAPES: Record<EtatBilan, { dit: string; geste?: string; renvoi?: string }> = {
  absent: {
    dit: "Le document n'existe pas encore. Il naîtra du bilan tel qu'il est aujourd'hui.",
    geste: "Générer",
  },
  brouillon: {
    /* UN BROUILLON EST UN ACCIDENT : « Générer » fige
       dans la foulée (`useAtelierDocument`). On n'y arrive
       plus que si le rendu du PDF a échoué. */
    /* MÊME MOT QUE LA CRÉATION : le geste EST le même (composer puis
       figer), et
       « Produire le PDF » aurait fait un second vocabulaire pour un état
       d'exception que le conseiller croise une fois sur cent. */
    dit: "Le PDF n'a pas pu être produit. Relancez : le document est déjà là.",
    geste: "Générer",
  },
  finalise: {
    /* `dit` et `renvoi` ne sont plus rendus (il n'y a plus de carte
       d'état) : la table les garde pour ses autres états, et
       les retirer ici seul ferait un trou dans une table qui se lit d'un
       coup d'oeil. */
    dit: "Document prêt. Il part avec l'enveloppe Conformité client : le conseiller signe, puis le client.",
    renvoi: "Aller à la Conformité client",
  },
  envoye_signature: { dit: "Envoyé en signature. Le suivi vit dans le dossier réglementaire." },
  signe: { dit: "Signé par le conseiller et le client." },
  refuse: { dit: "Refusé. Le suivi vit dans le dossier réglementaire." },
};

export function AtelierBilan({
  personneId, valeurs, poser, editeurRevenus, objectifsProposes, onAllerA,
  onRetour, versionFiche = 0,
}: AtelierBilanProps) {
  /* SANS LA CAPACITÉ D'ÉCRIRE LE DOSSIER, l'atelier se lit : ce
     qui manque se nomme sans se saisir, et rien ne se génère. Comme les
     sections du bilan de la fiche, en lecture seule pour le même rôle. */
  const ecritureDossier = useEcritureDossier();
  const [rafraichi, setRafraichi] = useState(0);
  const apercu = useQuery({
    queryKey: ["bilan", "apercu", personneId, versionFiche, rafraichi],
    queryFn: () => apercuDuBilan(personneId),
    // Le verdict précédent RESTE AFFICHÉ pendant que le suivant se compose :
    // un bloc qui disparaît puis revient à chaque frappe enregistrée ferait
    // clignoter la page sous les doigts du conseiller.
    placeholderData: (precedent) => precedent,
  });

  /* L'ÉTAT DU DOCUMENT ET LE PAS SUIVANT, en une table. Le cycle est celui
     du document réglementaire ; l'atelier n'en refait aucune règle, il n'offre que
     le geste qui vient : générer, figer. L'envoi n'est pas un geste
     d'ici. Un document signé ou refusé n'en attend plus. */
  /* Le téléchargement du hook n'est plus lu ici : `GestesDocument` porte
     les deux gestes, celui-là et l'ouverture en onglet. */
  const { doc, fige, enCours, avancer, refus } =
    useAtelierDocument(personneId, "bilan_patrimonial");
  const etat: EtatBilan = !doc ? "absent" : (doc.statut as EtatBilan);

  const manques: ManqueBilan[] = apercu.data?.manques ?? [];
  const complet = apercu.isSuccess && manques.length === 0;

  return (
    <div id="bilan-document" className="scroll-mt-20 space-y-6">
      {/* CE QUE LE DERNIER GESTE N'A PAS PU FAIRE (recomposer ou figer) :
          le hook expose le refus, l'atelier l'écrit, plutôt qu'un bouton
          qui rendrait la main sans un mot. */}
      <CompteRendu valeur={refus ? { ton: "refus", phrase: refus } : null} />
      <Button variant="ghost" size="sm" onClick={onRetour} className="-ml-2">
        <ArrowLeft className="h-4 w-4" />
        {/* Le nom de l'onglet d'où l'on vient : le
            DER et le bilan sont des documents de la personne, ils vivent
            donc du côté client. */}
        Retour à la conformité client
      </Button>

      {/* PAS DE BANDEAU DE TITRE : une carte entière pour répéter
          « Bilan patrimonial » juste sous le
          bouton de retour qui dit d'où l'on vient : le document est en
          dessous, il se nomme lui-même. */}

      {/* ─── 1. CE QUI RESTE À COMPLÉTER ─── */}
      <Card className="marque-card">
        <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
          <CardTitle className="typo-card-title flex items-center gap-2">
            {/* Dit une fois, dans le titre : la ligne « Bilan complet. »
                dessous le répéterait. */}
            {complet && <Check className="h-4 w-4 text-[hsl(var(--marque-success))]" />}
            {/* DEUX NOTIONS, DEUX NOMS.
                Cette liste est celle du DOCUMENT (le serveur : les blocs que
                l'imprimé ne peut pas encore remplir, état civil, objectifs,
                profil investisseur) ; la jauge du menu et la Conformité client
                listent les champs indispensables de la COMPLÉTUDE du bilan
                (`completudeBilan`), qui bloque l'envoi en signature.
                « Le bilan est complet » ici contredirait une jauge à 80 %. */}
            {complet ? "Le document est complet" : "Ce qui reste à compléter pour le document"}
          </CardTitle>
          <Button
            variant="ghost" size="sm"
            onClick={() => setRafraichi((n) => n + 1)}
            disabled={apercu.isFetching}
          >
            {apercu.isFetching
              ? <Loader2 className="h-4 w-4 animate-spin" />
              : <RefreshCw className="h-4 w-4" />}
            Revérifier maintenant
          </Button>
        </CardHeader>
        <CardContent className="space-y-6">
          {apercu.isLoading && (
            <p className="text-sm text-muted-foreground">Lecture du bilan…</p>
          )}
          {manques.map((manque) => (
            <BlocAComplete
              key={manque.cle}
              manque={manque}
              valeurs={valeurs}
              poser={poser}
              editeurRevenus={editeurRevenus}
              objectifsProposes={objectifsProposes}
              onAllerA={onAllerA}
              lecture={!ecritureDossier}
            />
          ))}
        </CardContent>
      </Card>

      {/* PAS DE CARTE D'ÉTAT : le document n'a qu'un état visible (il
          existe, ou il reste à créer), et un bouton « aller à la
          conformité » doublerait la flèche de retour en haut de page.

          Le GESTE est monté dans l'en-tête de l'aperçu
          avec l'ouverture et le téléchargement : les trois boutons du
          document, au même endroit. */}

      {/* ─── 2. L'APERÇU ─── */}
      {/* DANS LA PAGE, SANS GESTE DE FERMETURE : un simple aperçu du
          document, dans le même esprit que l'affichage d'un document
          signé, plutôt qu'un onglet à refermer. Tant que rien n'est figé, c'est
          le bilan du jour qui s'affiche ; dès que le document l'est, c'est
          SON PDF, celui qui part en signature, et il ne bouge plus. Un
          aperçu de ce qui partira, pas une action de création. */}
      <Card className="marque-card">
        {/* LES GESTES EN HAUT À DROITE DU BLOC, et non dans une carte sous
            l'aperçu qu'il faudrait chercher après tout le document. */}
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="typo-card-title">
              {fige ? "Le document" : "Aperçu"}
            </CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              {fige && doc && (
                <GestesDocument documentId={doc.id} titre="le bilan patrimonial" />
              )}
              {/* Le seul geste qui reste : créer le document, ou reprendre
                  un rendu PDF qui a échoué. */}
              {/* LE CTA PARTAGÉ (`commun/ActionsCommunes`) :
                  « Générer » s'écrit une fois pour toute l'application, et ce
                  qu'il vise passe à l'infobulle. */}
              {ecritureDossier && ETAPES[etat]?.geste && (
                <BoutonGenerer
                  precision="le bilan patrimonial"
                  enCours={enCours}
                  onClick={avancer}
                />
              )}
            </div>
          </div>
          {/* PAS DE PHRASE DE DESCRIPTION : pas de petit texte gris qui
              décrit ce que l'aperçu montre déjà. Le titre du bloc dit lequel des deux états on regarde
              (« Aperçu » ou « Le document »). */}
        </CardHeader>
        <CardContent>
          {fige && doc ? (
            <ApercuPdfDocument
              documentId={doc.id}
              title="Aperçu du document figé"
              className="h-[calc(100vh-18rem)] min-h-[32rem] w-full rounded-md border bg-white"
            />
          ) : (
            /* `sandbox=""` : le document ne porte ni script ni lien, et
               rien de ce qu'il porte ne doit pouvoir en sortir. */
            <iframe
              title="Aperçu du bilan patrimonial"
              sandbox=""
              srcDoc={apercu.data?.contenu_html ?? ""}
              className="h-[calc(100vh-18rem)] min-h-[32rem] w-full rounded-md border bg-white"
            />
          )}
        </CardContent>
      </Card>

      {/* PAS DE CARTE « CE QU'ON EMPORTE » sous l'aperçu : le
          téléchargement est dans l'en-tête de l'aperçu, avec l'ouverture en
          onglet. La route est authentifiée par jeton, d'où un bouton et
          jamais un `<a href>`, qui rendrait 401. */}

    </div>
  );
}

/** Un bloc manquant, et de quoi le remplir sans quitter l'atelier. */
function BlocAComplete({
  manque, valeurs, poser, editeurRevenus, objectifsProposes, onAllerA, lecture,
}: {
  /** Sans la capacité d'écrire le dossier : les champs s'éteignent, le
   *  renvoi vers la section de la fiche reste. */
  lecture: boolean;
  manque: ManqueBilan;
  valeurs: Record<string, unknown>;
  poser: (cle: string, valeur: unknown) => void;
  editeurRevenus: React.ReactNode;
  objectifsProposes: readonly string[];
  onAllerA: (section: string) => void;
}) {
  const texte = (cle: string) => String(valeurs[cle] ?? "");

  return (
    <section className="space-y-3 border-t pt-4 first:border-t-0 first:pt-0">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-medium flex items-center gap-2">
          <PencilLine className="h-4 w-4 text-accent" />
          {manque.libelle}
        </h3>
        <div className="flex items-center gap-2">
        {/* « Ajouter » dans l'en-tête du bloc, comme
            dans l'onglet Objectifs. */}
        {manque.cle === "objectifs" && !lecture && (
          <BoutonAjouter
            aria-label="Ajouter un objectif"
            onClick={() => poser("objectifs", [...reprendreObjectifs(valeurs.objectifs), objectifVierge()])}
          />
        )}
        {/* Une clé que l'écran ne connaît pas encore (le serveur en ajoute
            une, l'onglet n'est pas déployé) : pas de bouton plutôt qu'un
            bouton qui ne mène nulle part. Le bloc reste listé - savoir
            qu'il manque vaut mieux que ne rien savoir. */}
        {SECTION_DU_BLOC[manque.cle as CleManque] && (
          <Button
            variant="ghost" size="sm"
            onClick={() => onAllerA(SECTION_DU_BLOC[manque.cle as CleManque])}
          >
            Gérer en détail
          </Button>
        )}
        </div>
      </div>
      <fieldset disabled={lecture} className="min-w-0 space-y-3">

      {manque.cle === "revenus" && editeurRevenus}

      {manque.cle === "charges" && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {CHARGES.map((charge) => (
            charge.cle === "chargesEmprunt" && creditsSaisis(valeurs) ? (
              // Le champ cède la place au bloc Crédits : le dire, sinon il
              // disparaît sans un mot.
              <p key={charge.cle} className="text-xs text-muted-foreground self-end">
                {charge.libelle} : bloc Crédits.
              </p>
            ) : (
            <div key={charge.cle} className="space-y-1">
              <Label htmlFor={`atelier-${charge.cle}`} className="text-xs">
                {charge.libelle}
              </Label>
              <Input
                id={`atelier-${charge.cle}`}
                inputMode="decimal"
                placeholder="0"
                value={texte(charge.cle)}
                onChange={(e) => poser(charge.cle, e.target.value)}
              />
            </div>
            )
          ))}
        </div>
      )}

      {/* LE MÊME TABLEAU QUE L'ONGLET OBJECTIFS : un
          objectif porte son horizon et son montant, et l'atelier n'a pas de
          raison d'en demander moins que la fiche. Il écrit dans la fiche
          par son `poser`, comme le reste de l'atelier : PAS D'ÉTAT LOCAL,
          donc pas de divergence possible.

          Ce qui rend l'aller-retour possible sans état : `reprendreObjectifs`
          garde les lignes VIDES (`lib/objectifs`). Les filtrer supprimerait
          la ligne que le bouton vient de poser avant de l'afficher, et le
          bouton paraîtrait mort. C'est le serveur qui les épure, à l'écriture. */}
      {manque.cle === "objectifs" && (
        /* Les mêmes colonnes que l'onglet Objectifs
           (priorité, objectif, horizon). Un montant déjà saisi reste
           stocké et imprimé. */
        <TableauObjectifs
          lignes={reprendreObjectifs(valeurs.objectifs)}
          onChange={(lignes) => poser("objectifs", lignes)}
          propositions={objectifsProposes}
          sansMontant
        />
      )}

      {/* Un bloc d'actifs vide ne manque pas ; pas
          d'éditeur de biens ni de placements ici. */}
      </fieldset>
    </section>
  );
}

/** L'onglet qui gère chaque bloc en détail. */
const SECTION_DU_BLOC: Record<CleManque, string> = {
  etat_civil: "bilan-etat-civil",
  revenus: "bilan-revenus",
  charges: "bilan-charges",
  objectifs: "bilan-objectifs",
};
