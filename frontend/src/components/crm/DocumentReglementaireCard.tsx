/**
 * Carte d'un document réglementaire (libellés canoniques des types de
 * documents) : statut, éditeur de contenu, actions contextuelles selon le
 * cycle de vie (brouillon -> finalise -> envoye_signature -> signe/refuse).
 * Composant réutilisé par DossierReglementaireSection (fiche personne,
 * types de personne).
 */
import { useEcritureDossier } from "@/hooks/useMoi";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  ChevronDown, Loader2, FileText, CheckCircle2, XCircle, RotateCcw,
} from "lucide-react";
import {
  BoutonGenerer,
} from "@/components/commun/ActionsCommunes";
import { BoutonPdf } from "@/components/commun/BoutonsPdf";
import { ApiError } from "@/lib/api";
import { messageErreur } from "@/lib/erreurs";
import { BadgeEtatDocument } from "@/components/crm/BadgeEtatDocument";
import { BadgeAMettreAJour } from "@/components/crm/BadgeAMettreAJour";
import { EnTeteFenetreDocument } from "@/components/crm/EnTeteFenetreDocument";
import { GestesDocument } from "@/components/crm/GestesDocument";
import { useContenuDocument } from "@/hooks/useContenuDocument";
import { RubriqueCliquable } from "@/components/commun/RubriqueCliquable";
import { ApercuPdfDocument, CLE_APERCU_PDF } from "@/components/crm/ApercuPdfDocument";
import {
  Dialog, DialogContent, DialogHeader,
} from "@/components/ui/dialog";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { clesCrm } from "@/hooks/useCrm";
import { clesEnvoisQuestionnaires } from "@/hooks/useEnvoisQuestionnaires";
import { isoAujourdhui } from "@/lib/date-locale";
import { EditeurTexteRiche } from "@/components/crm/EditeurTexteRiche";
import {
  confirmerSignature,
  creerDocumentGenere,
  editerDocumentGenere,
  finaliserDocumentGenere,
  listerDocumentsGeneres,
  telechargerPdfDocument,
  annulerEnvoiSignature,
  refuserSignature,
  TYPES_COMPOSES,
  type DocumentGenere,
  type TypeDocumentReglementaire,
} from "@/lib/api-reglementaire";
import { ChampDateIso } from "@/components/commun/ChampDate";

const DEBOUNCE_EDITION_MS = 600;
/* Durée d'affichage de « Enregistré » avant retour à l'état neutre : sans
   elle le libellé reste à l'écran indéfiniment, longtemps après l'écriture. */
const AFFICHAGE_ENREGISTRE_MS = 3000;

function dateDuJour(): string {
  return isoAujourdhui();
}

/* Un document réglementaire vide ne se finalise pas : en v1 aucun gabarit
   n'est publié, « Créer » puis « Finaliser » produirait un PDF blanc figé
   pour de bon. Le texte brut suffit à trancher, les balises de structure de
   Tiptap (<p></p>) ne sont pas du contenu. */
function estVide(html: string): boolean {
  return !html.replace(/<[^>]*>/g, "").replace(/&nbsp;/g, " ").trim();
}

export function DocumentReglementaireCard({
  personneId,
  type,
  titre,
  replieParDefaut = false,
  ouvrirAilleurs,
  lecture: lectureDemandee = false,
}: {
  personneId: string;
  type: TypeDocumentReglementaire;
  titre: string;
  /** CE DOCUMENT NE SE RÉDIGE PAS ICI. Certains documents (le bilan
   *  patrimonial) sont COMPOSÉS depuis la fiche : leur contenu ne se tape
   *  pas dans un éditeur riche, et le
   *  chevron qui déplie celui-ci n'ouvre donc rien d'utile. La ligne perd
   *  son chevron et son badge, et porte à la place le bouton qui mène là où
   *  le document se fabrique vraiment. */
  ouvrirAilleurs?: () => void;
  /** Naître REPLIÉE plutôt qu'ouverte. Réservé aux écrans étroits (un
   *  tiroir) : en pleine largeur, la fiche les veut
   *  ouvertes. Le conseiller déplie ce qu'il traite, dans les deux cas. */
  replieParDefaut?: boolean;
  /** CONSULTATION SEULE. La carte devient une LIGNE : son nom, son état
   *  daté, et de quoi l'ouvrir ou la télécharger. Ni éditeur, ni « Créer »,
   *  ni finalisation, ni envoi, ni confirmation de signature.
   *
   *  POURQUOI CE MODE EXISTE : un écran qui montre l'état FINAL d'un dossier
   *  signé ne propose pas de gestes de fabrication sur des documents déjà
   *  produits et signés. */
  lecture?: boolean;
}) {
  /* SANS LA CAPACITÉ D'ÉCRIRE LE DOSSIER,
     la carte se lit, où qu'elle soit montée : le responsable conformité ne
     génère, n'annule ni ne dépose rien, le serveur le refuserait (403). */
  const ecritureDossier = useEcritureDossier();
  const lecture = lectureDemandee || !ecritureDossier;
  const qc = useQueryClient();
  const [enCours, setEnCours] = useState(false);
  /* La fenêtre d'aperçu du document figé : le clic sur la
     rubrique l'ouvre, en consultation. */
  const [apercuOuvert, setApercuOuvert] = useState(false);
  const [dateSignature, setDateSignature] = useState(dateDuJour);
  const [enregistrement, setEnregistrement] = useState<
    "idle" | "en_cours" | "enregistre" | "echec"
  >("idle");
  const minuteurEdition = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Dernier HTML non encore envoyé, hors fermeture du setTimeout : la
  // finalisation et le démontage doivent pouvoir le récupérer.
  const dernierHtml = useRef<string | null>(null);
  const docRef = useRef<DocumentGenere | undefined>(undefined);
  // Contenu local le plus récent (l'éditeur n'est pas contrôlé et la liste
  // n'est pas re-fetchée à chaque frappe) : sert à savoir si le document est
  // vide sans attendre l'aller-retour serveur, et à remonter l'éditeur sur
  // la DERNIÈRE saisie après un repli (la liste servie, elle, est en retard
  // d'autant de frappes). Étiqueté par le document : une nouvelle version
  // repart du contenu serveur, jamais du brouillon local de la précédente.
  const [contenuLocal, setContenuLocal] = useState<{ docId: string; html: string } | null>(null);
  /* REPLIABLE : un brouillon affiché doit pouvoir se replier. Ouvert par
     défaut : le brouillon qu'on vient de créer se rédige tout de suite.

     SAUF LÀ OÙ L'ÉCRAN EST ÉTROIT (`replieParDefaut`). Dans un tiroir, six
     cartes ouvertes font un mur dans une colonne de 600 px ; sur la fiche,
     en pleine largeur, on les veut ouvertes - les deux ont raison chez eux. */
  const [deplie, setDeplie] = useState(!replieParDefaut);

  const cleListe = useMemo(() => clesCrm.documentsReglementaires(personneId), [personneId]);
  const requete = useQuery({
    queryKey: cleListe,
    queryFn: () => listerDocumentsGeneres(personneId),
  });

  const doc = requete.data?.elements.find((d) => d.type === type);
  docRef.current = doc;
  /* LE CONTENU SE LIT AU DÉPLI, document par document :
     la liste ne le porte plus. */
  const contenuServeur = useContenuDocument(personneId, doc, deplie);

  const contenuCourant =
    contenuLocal && contenuLocal.docId === doc?.id
      ? contenuLocal.html
      : contenuServeur ?? "";
  /* L'éditeur n'est pas contrôlé (`key` plus bas) : il ne se monte qu'une
     fois le contenu arrivé, sans quoi il garderait la page blanche du
     premier rendu. */
  const contenuPret =
    (contenuLocal !== null && contenuLocal.docId === doc?.id)
    || contenuServeur !== undefined;

  const rafraichir = useCallback(
    () => Promise.all([
      qc.invalidateQueries({ queryKey: cleListe }),
      // Un questionnaire porte l'état de SA pièce : « Remplis » le
      // relit, sinon il restait « Envoyé en signature ».
      qc.invalidateQueries({ queryKey: clesEnvoisQuestionnaires(personneId) }),
    ]),
    [qc, cleListe, personneId],
  );
  /* Après le dépôt de l'exemplaire signé, l'aperçu en cache serait
     encore la finalisation non signée (`staleTime: Infinity`) : il sort du
     cache, son blob se révoque, et la fenêtre relira l'exemplaire. */
  const docId = doc?.id;
  const exemplaireDepose = useCallback(() => {
    if (docId) qc.removeQueries({ queryKey: [CLE_APERCU_PDF, docId] });
    return rafraichir();
  }, [qc, docId, rafraichir]);

  /* Un 409 dit « quelqu'un (ou un autre onglet) a déjà fait avancer ce
     document » : la carte affiche un état périmé, elle
     propose des actions qui échoueront toutes. On recharge. */
  /* LE REFUS S'ÉCRIT SUR LA CARTE, pas en toast : aucun Toaster n'est
     monté, et les huit gestes qui passent par ici (créer, enregistrer,
     finaliser, envoyer en signature, confirmer, refuser, annuler l'envoi)
     seraient muets sur refus. Le cas le plus trompeur est justement le 409
     ci-dessous : la carte se rechargerait sous les yeux du conseiller sans
     qu'un mot explique pourquoi son geste n'a pas eu lieu. */
  const { compteRendu, refus, effacer } = useCompteRendu();
  const signalerErreur = useCallback(
    async (e: unknown, defaut: string) => {
      refus(e, defaut);
      if (e instanceof ApiError && e.status === 409) await rafraichir();
    },
    [rafraichir, refus],
  );

  /* Envoie tout de suite l'édition en attente au lieu de l'annuler : le
     minuteur de 600 ms était perdu à la finalisation (PDF rendu depuis un
     contenu amputé de la dernière phrase) comme au démontage (changement de
     section, fermeture du tiroir). Le fetch survit au démontage.

     Rend `false` si l'écriture a échoué : l'appelant ne doit surtout pas
     enchaîner sur une finalisation, qui figerait le PDF sur un contenu amputé
     de la dernière saisie, définitivement. */
  const enregistrerMaintenant = useCallback(async (): Promise<boolean> => {
    if (minuteurEdition.current) clearTimeout(minuteurEdition.current);
    minuteurEdition.current = null;
    const html = dernierHtml.current;
    const document = docRef.current;
    if (html === null || !document) return true;
    dernierHtml.current = null;
    try {
      await editerDocumentGenere(document.id, html);
      setEnregistrement("enregistre");
      return true;
    } catch (e) {
      // L'édition retourne en attente : elle repartira au prochain flush
      // (frappe suivante, finalisation, démontage) au lieu d'être perdue.
      // Sauf sur 409 : le document n'est plus éditable, le rejeu échouerait
      // à coup sûr et n'apporterait qu'un second toast.
      const perime = e instanceof ApiError && e.status === 409;
      if (!perime && dernierHtml.current === null) dernierHtml.current = html;
      // Avant le signalement : sur 409 il recharge la liste, et une frappe
      // arrivée entre-temps aurait déjà repassé l'indicateur à « en_cours ».
      setEnregistrement("echec");
      await signalerErreur(e, "Erreur lors de l'enregistrement.");
      return false;
    }
  }, [signalerErreur]);

  useEffect(() => {
    return () => {
      void enregistrerMaintenant();
    };
  }, [enregistrerMaintenant]);

  useEffect(() => {
    if (enregistrement !== "enregistre") return;
    const minuteur = setTimeout(() => setEnregistrement("idle"), AFFICHAGE_ENREGISTRE_MS);
    return () => clearTimeout(minuteur);
  }, [enregistrement]);

  /* CRÉER SUFFIT POUR UN DOCUMENT COMPOSÉ : une fois créé, il est créé,
     sans manipulation de plus pour le figer.

     Le DER et le bilan ne se RÉDIGENT pas : leur contenu est composé depuis
     la fiche et le cabinet. Il n'y a donc rien à relire entre la création et
     le figeage, et l'étape « Finaliser » ne demanderait qu'un clic de plus
     pour figer un texte que personne n'a touché. La création l'enchaîne.

     LES AUTRES GARDENT LEUR BROUILLON, et c'est délibéré : un document
     rédigé se relit, et figer sans relire rendrait
     opposable un texte jamais lu. Ce qui est figé ne se corrige plus, il
     faut en refaire une version.

     Le figeage échoue sans casser la création : le document existe en
     brouillon, la carte le montre, et le geste reste possible. */
  const creer = async () => {
    setEnCours(true);
    effacer();
    try {
      const cree = await creerDocumentGenere(personneId, type);
      if (compose) {
        try {
          await finaliserDocumentGenere(cree.id);
        } catch (e) {
          await signalerErreur(e, `Le document ${titre} est créé, mais n'a pas pu être figé.`);
        }
      }
      // Attendu : sinon le bouton se réactive avant l'arrivée de la liste
      // rafraîchie et un second clic crée un doublon.
      await rafraichir();
    } catch (e) {
      await signalerErreur(e, `Erreur lors de la création du document ${titre}.`);
    } finally {
      setEnCours(false);
    }
  };

  // Débounce à la main (pas de nouvelle dépendance) : une frappe clavier ne
  // déclenche plus un aller-retour HTTP complet à chaque caractère. Pas de
  // rafraichir() ici : re-fetcher la liste entière écraserait une saisie en
  // cours (l'éditeur Tiptap porte déjà son propre état, non contrôlé par
  // `document.contenu_html`) - seules les actions de cycle de vie
  // (finaliser, envoyer, confirmer, refuser) invalident la liste.
  const editer = (contenuHtml: string) => {
    if (!doc) return;
    dernierHtml.current = contenuHtml;
    setContenuLocal({ docId: doc.id, html: contenuHtml });
    if (minuteurEdition.current) clearTimeout(minuteurEdition.current);
    setEnregistrement("en_cours");
    minuteurEdition.current = setTimeout(() => {
      void enregistrerMaintenant();
    }, DEBOUNCE_EDITION_MS);
  };

  const finaliser = async () => {
    if (!doc) return;
    setEnCours(true);
    effacer();
    try {
      if (!(await enregistrerMaintenant())) {
        // Le contenu figé et le PDF sont définitifs : plutôt rien figer du
        // tout que figer un texte amputé de la dernière saisie.
        refus(
          null,
          "Finalisation annulée : la dernière saisie n'a pas pu être enregistrée.",
        );
        return;
      }
      await finaliserDocumentGenere(doc.id);
      await rafraichir();
    } catch (e) {
      await signalerErreur(e, "Erreur lors de la finalisation.");
    } finally {
      setEnCours(false);
    }
  };

  const confirmer = async () => {
    if (!doc) return;
    setEnCours(true);
    effacer();
    try {
      await confirmerSignature(doc.id, dateSignature);
      await rafraichir();
    } catch (e) {
      await signalerErreur(e, "Erreur lors de la confirmation de la signature.");
    } finally {
      setEnCours(false);
    }
  };

  const refuser = async () => {
    if (!doc) return;
    setEnCours(true);
    effacer();
    try {
      await refuserSignature(doc.id);
      await rafraichir();
    } catch (e) {
      await signalerErreur(e, "Erreur lors du refus de la signature.");
    } finally {
      setEnCours(false);
    }
  };

  /* ANNULER L'ENVOI. Une adresse fausse ou un signataire qui change : sans
     ce geste, il faudrait attendre un refus ou l'échéance. */
  const annulerEnvoi = async () => {
    if (!doc) return;
    setEnCours(true);
    effacer();
    try {
      await annulerEnvoiSignature(doc.id);
      await rafraichir();
    } catch (e) {
      await signalerErreur(e, "L'envoi n'a pas pu être annulé.");
    } finally {
      setEnCours(false);
    }
  };
  const telecharger = async () => {
    if (!doc) return;
    try {
      await telechargerPdfDocument(doc.id);
    } catch (e) {
      refus(e, "Erreur lors du téléchargement du PDF.");
    }
  };

  // Rien à montrer : la liste est chargée et ne rend aucun document. Ni le
  // chargement ni l'erreur ne comptent, ils ont leur mot à dire dans le corps.
  const vide = requete.isSuccess && !doc;
  // Composé depuis la fiche : il se lit, il ne s'édite pas.
  const compose = TYPES_COMPOSES.includes(type);

  /* LA LIGNE DE CONSULTATION : le nom, l'état daté, et de quoi
     l'ouvrir ou le télécharger. Rien à replier - il n'y a pas de corps -,
     rien à fabriquer. Un document jamais produit se dit tel quel : sur un
     dossier signé, c'est un CONSTAT réglementaire, pas un geste à proposer.

     Elle sort AVANT le rendu ordinaire plutôt que de le cribler de gardes :
     douze conditions supplémentaires dans le corps auraient fait deux écrans
     dans un seul composant, et la moindre en oubli aurait laissé passer un
     bouton d'écriture sur un état final. */
  if (lecture) {
    return (
      /* UNE LIGNE, PAS UNE CARTE : toutes les rubriques se ressemblent.

          En consultation, une `Card` - fond blanc, ombre portée - au milieu
          de lignes simplement bordées paraîtrait d'un autre rang que ses
          voisines, alors que les pièces du dossier sont de même nature. Le
          gabarit est celui des voisines, au pixel près. */
      <div className="rubrique-conformite">
        {/* `flex-1` : SANS LUI, LA LIGNE SE TASSE À GAUCHE ; les boutons vont
            à droite. Ce conteneur est l'unique enfant d'une rubrique en
            `flex justify-between` : faute de grandir, son `justify-between`
            intérieur n'aurait aucune largeur à répartir, et le badge comme le
            bouton resteraient collés au titre, quand les voisines poussent
            les leurs au bord droit. */}
        <div className="min-w-0 flex-1 text-sm font-medium">
          {/* LA RUBRIQUE ENTIÈRE OUVRE LE DOCUMENT, EN FENÊTRE : pas d'icône
              « ouvrir dans un autre onglet » ; on clique pour lire dans une
              modale, ou on télécharge.

              Pas de nom en texte mort à côté de deux boutons, ni de troisième
              chemin - un onglet - vers la même page. Reste le clic, qui
              montre, et le bouton, qui descend le
              fichier. Sans document produit, rien à ouvrir : la ligne reste
              une ligne. */}
          <RubriqueCliquable
            className="flex items-center justify-between gap-3"
            /* Sans document, pas de bouton :
               « Non produit » ouvrait un clic qui ne faisait rien. */
            onOuvrir={doc ? () => setApercuOuvert(true) : undefined}
            libelleOuvrir={doc ? `Ouvrir ${titre}` : titre}
          >
            <span className="flex min-w-0 grow basis-full items-center gap-2 sm:basis-0">
              <FileText className="h-4 w-4 text-accent shrink-0" />
              <span className="rubrique-nom truncate">{titre}</span>
            </span>
            {doc ? (
              <>
                {/* L'ÉTAT ET SA DATE, du badge commun à toutes les pièces
                    (`BadgeEtatDocument`) : même mot et même couleur ici, sur
                    la conformité client et dans les fenêtres de document. */}
                <BadgeEtatDocument
                  etat={doc.statut}
                  date={doc.statut === "signe" ? doc.signe_le : null}
                />
                {doc.a_mettre_a_jour && <BadgeAMettreAJour />}
                {doc.statut !== "brouillon" && (
                  <GestesDocument
                    documentId={doc.id}
                    titre={titre}
                    sansOnglet
                    depotExemplaire={ecritureDossier && !!doc.depot_exemplaire_possible}
                    onExemplaireDepose={exemplaireDepose}
                  />
                )}
              </>
            ) : requete.isLoading ? (
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-muted-foreground" />
            ) : requete.isError ? (
              /* UNE LECTURE RATÉE N'EST PAS UNE ABSENCE : « Non
                 produit » est une affirmation opposable, elle ne se prononce
                 pas sur un dossier qu'on n'a pas réussi à lire. */
              <span className="shrink-0 text-xs text-muted-foreground">État non lu</span>
            ) : (
              <span className="shrink-0 text-xs text-muted-foreground">Non produit</span>
            )}
          </RubriqueCliquable>
        </div>
        {/* Le PDF EN FENÊTRE, pas dans un onglet : le dossier reste ouvert
            derrière, et on revient d'un Échap. */}
        <Dialog open={apercuOuvert} onOpenChange={setApercuOuvert}>
          <DialogContent className="max-w-4xl sm:max-w-4xl" aria-describedby={undefined}>
            <DialogHeader>
              {/* L'EN-TÊTE COMMUN AUX FENÊTRES DE DOCUMENT : l'état daté et le
                  téléchargement, comme la fenêtre du questionnaire. Avec son
                  seul titre, le conseiller qui l'ouvre pour vérifier une
                  signature devrait la refermer pour lire l'état sur la ligne,
                  et rouvrir le dossier pour descendre le PDF. */}
              <EnTeteFenetreDocument
                titre={titre}
                etat={doc?.statut}
                date={doc?.statut === "signe" ? doc.signe_le : null}
                actions={doc && (
                  <BoutonPdf libelle="Télécharger" nomAccessible={`Télécharger ${titre}`} onClick={telecharger} />
                )}
              />
            </DialogHeader>
            <CompteRendu valeur={compteRendu} />
            {apercuOuvert && doc && (
              <ApercuPdfDocument
                documentId={doc.id}
                title={titre}
                className="h-[70vh] w-full rounded-lg border border-border bg-white"
              />
            )}
          </DialogContent>
        </Dialog>
      </div>
    );
  }

  return (
    <Card className="marque-card">
      {/* UN DOCUMENT PAS ENCORE GÉNÉRÉ S'OUVRE COMME LES AUTRES : dans la
          conformité client, les cartes sont dépliées, et on clique dessus
          pour générer les documents. Les cartes ne répètent pas leur titre
          dans leur bouton, et le corps vide dit quelque chose : ce qui
          manque, et le geste qui le crée (pas « cinq pavés vides »).

          LE BOUTON NE SE DOUBLE PAS. Ouvert, il vit dans le corps ; replié,
          il remonte dans l'entête. Un même geste offert deux fois sur la
          même carte ferait douter qu'il s'agisse du même. */}
      <CardHeader className={!deplie || ouvrirAilleurs ? "py-3" : "pb-2"}>
        {/* À 390 PX, LE NOM GARDE SA LIGNE :
            la rangée ne passait pas à la ligne et le nom, en base nulle, se
            tassait à zéro derrière le badge et « Télécharger », qui sortait
            de l'écran. Sous `sm`, le nom prend la ligne entière
            (`basis-full`), l'état et les gestes passent dessous. */}
        <CardTitle className="typo-card-title flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
          {/* LE DOCUMENT QUI SE FABRIQUE AILLEURS : ni chevron ni éditeur,
              un seul geste. « Créer » tant qu'il n'existe pas ou qu'il est
              encore brouillon, « Validé » ensuite - le document est figé, et le bouton
              le dit plutôt qu'un « Ouvrir » qui ne distingue pas un
              brouillon fraîchement créé d'un document validé. */}
          {ouvrirAilleurs ? (
            <>
              {/* LA LIGNE ENTIÈRE MÈNE À L'ATELIER : un clic sur la ligne DER
                  ou bilan patrimonial y redirige, sans viser le bouton. Le
                  titre n'est pas un texte mort à côté d'un bouton ; il est la
                  cible. */}
              <button
                type="button"
                onClick={ouvrirAilleurs}
                className="flex min-w-0 grow basis-full items-center gap-2 sm:basis-0 rounded-md text-left hover:underline"
              >
                <FileText className="h-4 w-4 text-accent shrink-0" />
                <span className="truncate">{titre}</span>
              </button>
              {/* L'ÉTAT SUR CETTE LIGNE : un document signé porte son badge
                  « Signé », DER et bilan patrimonial compris. Sans lui, les
                  documents qui se fabriquent dans leur atelier seraient les
                  SEULS sans badge, et la conformité client ne dirait nulle
                  part que le dossier est signé. */}
              {/* PAS SUR UN BROUILLON : sa ligne porte « Générer », et
                  l'état d'un document qui reste à fabriquer se lit à ce
                  bouton. Le badge
                  dit ce que le bouton ne dit pas : figé, parti, signé. */}
              {doc && doc.statut !== "brouillon" && (
                <BadgeEtatDocument
                  etat={doc.statut}
                  date={doc.statut === "signe" ? doc.signe_le : null}
                />
              )}
              {doc?.a_mettre_a_jour && <BadgeAMettreAJour />}
              {/* CE QU'ON VIENT CHERCHER SUR UN DOCUMENT PRÊT : l'ouvrir dans
                  un autre onglet et le télécharger, directement depuis la
                  conformité. Un bouton « Validé » ne ferait que répéter le
                  badge d'à côté.
                  Tant qu'il n'existe pas, le seul geste reste « Créer ». */}
              {doc && doc.statut !== "brouillon" ? (
                <GestesDocument
              documentId={doc.id}
              titre={titre}
              depotExemplaire={ecritureDossier && !!doc.depot_exemplaire_possible}
              onExemplaireDepose={exemplaireDepose}
            />
              ) : (
                /* « GÉNÉRER » ET NON « CRÉER » : le mot du CTA partagé, le
                   même dans l'atelier où ce bouton mène. Deux mots pour un
                   geste feraient douter
                   qu'il s'agisse du même. */
                <BoutonGenerer precision={titre} onClick={ouvrirAilleurs} />
              )}
            </>
          ) : (
          <>
          {/* UN DOCUMENT QUI N'EXISTE PAS NE SE DÉPLIE PAS : le chevron
              promettrait un contenu et rendrait une phrase qui répète
              l'absence (« pas encore généré ») ; le geste utile, « Créer », est
              déjà sur la ligne. Le titre redevient un vrai bouton dès que
              le document existe.

              Replier FLUSHE la saisie en attente : l'éditeur se démonte,
              son minuteur ne doit pas être le seul à la porter. */}
          {vide ? (
            <span className="flex min-w-0 grow basis-full items-center gap-2 sm:basis-0">
              <FileText className="h-4 w-4 text-accent shrink-0" />
              <span className="truncate">{titre}</span>
            </span>
          ) : (
            <button
              type="button"
              aria-expanded={deplie}
              onClick={() => {
                if (deplie) void enregistrerMaintenant();
                setDeplie((ouvert) => !ouvert);
              }}
              className="flex min-w-0 grow basis-full items-center gap-2 sm:basis-0 text-left"
            >
              <FileText className="h-4 w-4 text-accent shrink-0" />
              <span className="truncate">{titre}</span>
              <ChevronDown
                className={`h-4 w-4 shrink-0 text-muted-foreground transition-transform ${deplie ? "rotate-180" : ""}`}
              />
            </button>
          )}
          {doc && (
            <BadgeEtatDocument
              etat={doc.statut}
              date={doc.statut === "signe" ? doc.signe_le : null}
            />
          )}
          {doc?.a_mettre_a_jour && <BadgeAMettreAJour />}
          {/* OUVRIR ET TÉLÉCHARGER, SUR LA LIGNE, directement depuis la
              conformité client. Dès que le PDF
              existe, c'est-à-dire dès la finalisation - un brouillon n'en a
              pas. */}
          {doc && doc.statut !== "brouillon" && (
            <GestesDocument
              documentId={doc.id}
              titre={titre}
              depotExemplaire={ecritureDossier && !!doc.depot_exemplaire_possible}
              onExemplaireDepose={exemplaireDepose}
            />
          )}
          {vide && (
            <BoutonGenerer precision={titre} enCours={enCours} onClick={creer} />
          )}
          </>
          )}
        </CardTitle>
        {/* SOUS LE TITRE, ET NON DANS LE CORPS : la carte se replie, et
            « Créer » comme « Ouvrir » se cliquent sur la ligne du titre.
            Un refus posé dans le corps serait invisible pour eux. */}
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      {/* PAS DE CORPS TANT QUE LE DOCUMENT N'EXISTE PAS. Il ne porterait
          qu'une phrase, « Pas encore généré », qui répète l'absence, et le
          bouton « Créer » qui vit sur la ligne du titre en permanence. Une
          carte qui se déplie pour
          ne rien dire se lit comme une panne.

          `vide` reste faux tant que la liste charge ou qu'elle a échoué :
          le chargement et l'erreur gardent donc leur corps, et
          « Créer » ne s'y propose jamais - il ferait un doublon d'un
          document existant mais non chargé. */}
      {deplie && !ouvrirAilleurs && !vide && (
      <CardContent className="space-y-3">
        {requete.isLoading && (
          <div className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}

        {/* Une liste en erreur n'affiche jamais l'état vide métier :
            proposer « Créer » ici ferait créer un doublon d'un document déjà
            existant mais non chargé (réseau coupé, 500, jeton expiré). */}
        {requete.isError && (
          <div className="py-4 text-sm text-destructive flex items-center gap-2 flex-wrap">
            <span>{messageErreur(requete.error, "Erreur lors du chargement du document.")}</span>
            <Button
              size="sm"
              variant="outline"
              className="gap-1.5"
              disabled={requete.isFetching}
              onClick={() => requete.refetch()}
            >
              {requete.isFetching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
              Réessayer
            </Button>
          </div>
        )}

        {doc && (
          <>
            {compose ? (
              /* UN DOCUMENT COMPOSÉ NE SE RETOUCHE PAS À LA MAIN (dans
                 l'éditeur riche, ses tableaux s'aplatiraient en une ligne et
                 ses mentions réglementaires s'offriraient à la frappe). Il se
                 lit tel qu'il
                 sortira, dans une page A4, et se régénère depuis la fiche
                 cabinet par l'enveloppe Conformité client.
                 `sandbox=""` : rien de ce qu'il porte ne doit pouvoir en
                 sortir. */
              <>
                <iframe
                  title={`Aperçu : ${titre}`}
                  sandbox=""
                  srcDoc={contenuServeur ?? ""}
                  className="h-[60vh] w-full rounded-md border bg-white"
                />
              </>
            ) : !contenuPret ? (
              <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" aria-label="Chargement du document" />
            ) : (
              /* `key` : l'éditeur Tiptap n'est pas contrôlé, `useEditor` ne
                  réapplique jamais `content` après le montage. Sans remontage,
                  un changement de document (nouvelle version) laisserait le
                  texte de l'ancien à l'écran, et la première frappe PATCherait
                  tout cet ancien HTML dans le nouveau brouillon. */
              <EditeurTexteRiche
                key={doc.id}
                /* Le contenu LOCAL, pas celui de la liste : après un repli,
                   l'éditeur remonte et la liste servie n'a pas vu les
                   frappes (elle n'est pas re-fetchée à l'édition). Remonter
                   sur elle afficherait un texte amputé et PATCherait ce
                   texte-là à la frappe suivante. */
                contenu={contenuCourant}
                onChange={editer}
                lecture_seule={doc.statut !== "brouillon"}
              />
            )}
            {doc.statut === "brouillon" && !compose && (
              /* L'échec ne repasse jamais à l'état neutre : un indicateur
                 vide (ou « Enregistré ») ferait croire au CGP que sa saisie
                 est en base alors qu'elle n'est qu'en mémoire. */
              <p
                className={`text-xs min-h-[1rem] ${enregistrement === "echec" ? "text-destructive" : "text-muted-foreground"}`}
                role="status"
                aria-live="polite"
              >
                {enregistrement === "en_cours"
                  ? "Enregistrement…"
                  : enregistrement === "enregistre"
                    ? "Enregistré"
                    : enregistrement === "echec"
                      ? "Non enregistré"
                      : ""}
              </p>
            )}
            <div className="flex items-center gap-2 flex-wrap">
              {doc.statut === "brouillon" && (
                /* Seule action irréversible du cycle : contenu figé pour de
                   bon, PDF rendu et stocké, aucun retour en arrière côté
                   serveur. Confirmation explicite, comme les autres gestes
                   sans rattrapage du CRM. */
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button
                      size="sm"
                      disabled={enCours || estVide(contenuCourant)}
                      title={estVide(contenuCourant) ? "Rédigez le contenu du document avant de le finaliser." : undefined}
                      className="gap-1.5"
                    >
                      {enCours ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                      Finaliser
                    </Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Finaliser {titre} ?</AlertDialogTitle>
                      <AlertDialogDescription>
                        Action irréversible.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Annuler</AlertDialogCancel>
                      <AlertDialogAction onClick={finaliser}>Confirmer</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              )}
              {/* **La règle, comme partout ailleurs** : `FileDown`
                  et le nom du document, jamais l'action - « Télécharger le PDF »
                  disait deux fois ce que l'icône dit déjà. Le document, ici,
                  c'est le titre de la carte. */}
              {doc.statut !== "brouillon" && (
                <BoutonPdf libelle={titre} onClick={telecharger} />
              )}
              {/* Refusé et signé sont des états terminaux côté serveur :
                  sans ce bouton, un refus de signature ou une réémission
                  après changement de donnée est un cul-de-sac. Le nouveau
                  document prend la place du précédent dans la carte (tri
                  genere_le desc). */}
              {(doc.statut === "refuse" || doc.statut === "signe") && (
                <Button size="sm" disabled={enCours} onClick={creer} className="gap-1.5">
                  {enCours ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
                  {/* Le mot de l'assistant d'envoi pour le même geste :
                      un geste,
                      un libellé. « Régénérer », un seul mot, celui du
                      questionnaire à refaire (`BoutonRegenerer`). */}
                  Régénérer
                </Button>
              )}
              {/* PAS D'ENVOI UNITAIRE : un document de la personne part avec
                  l'enveloppe Conformité client. */}
              {doc.statut === "envoye_signature" && (
                <>
                  <ChampDateIso
                    aria-label="Date de signature"
                    className="h-9 w-auto"
                    // Une pièce réglementaire ne se signe pas dans le futur.
                    max={dateDuJour()}
                    value={dateSignature}
                    onChange={(v) => setDateSignature(v)}
                  />
                  <Button
                    size="sm"
                    // Saisie au clavier : `max` ne la borne pas.
                    disabled={enCours || dateSignature > dateDuJour()}
                    onClick={confirmer}
                    className="gap-1.5"
                  >
                    {enCours ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                    {/* Le verbe nu, comme sur l'enveloppe. */}
                    Confirmer
                  </Button>
                  {/* Grisé, il dit pourquoi. */}
                  {dateSignature > dateDuJour() && (
                    <p role="alert" className="typo-erreur-champ">
                      La date de signature ne peut pas être future.
                    </p>
                  )}
                  {/* CES DEUX-LÀ SE CONFIRMENT. « Finaliser »,
                      juste au-dessus, confirme depuis toujours ; refuser et
                      annuler un envoi PARTI CHEZ LE CLIENT partaient au
                      premier clic. `EnveloppeEnCours` porte les mêmes deux
                      fenêtres sur le même geste vu par l'enveloppe : elles
                      sont reprises mot pour mot, « Garder » compris. */}
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button size="sm" disabled={enCours} variant="outline" className="gap-1.5 text-destructive">
                        {enCours ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <XCircle className="h-3.5 w-3.5" />}
                        Refuser
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Refuser la signature de {titre} ?</AlertDialogTitle>
                        <AlertDialogDescription>
                          Refus définitif : nouvelle version à produire.
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Garder</AlertDialogCancel>
                        <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={refuser}>Refuser</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button size="sm" disabled={enCours} variant="ghost" className="gap-1.5">
                        {/* Le verbe nu, comme sur l'enveloppe. */}
                        Annuler
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Annuler l'envoi de {titre} ?</AlertDialogTitle>
                        <AlertDialogDescription>
                          Échéance et signataires effacés.{" "}
                          Le lien reçu par le client ne mène plus nulle part.
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Garder</AlertDialogCancel>
                        <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={annulerEnvoi}>Annuler</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                </>
              )}
            </div>
          </>
        )}
      </CardContent>
      )}
    </Card>
  );
}
