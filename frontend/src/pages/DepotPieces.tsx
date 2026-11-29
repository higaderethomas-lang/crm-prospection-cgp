/**
 * Portail public de dépôt de pièces, /depot/:jeton. Seul écran
 * de l'application qui ne s'adresse pas au conseiller : vocabulaire du
 * client, aucune session, aucun jeton d'auth (api-depot-public).
 *
 * Structure et textes :
 * - « Bonjour {prénom}, » (sans virgule pendante quand le prénom manque) ;
 * - les pièces attendues, dites dans les mots du client (le back les
 *   écrit, mêmes phrases que le futur mail de relance) ;
 * - une pièce part dès qu'elle est choisie, une par une : le client voit
 *   chaque fichier aboutir (bien reçue / déjà reçue) ou échouer avec le
 *   message du serveur, jamais un « envoi impossible » global ;
 * - contrôle de conformité au dépôt : une pièce
 *   périmée est REFUSÉE, en rouge, avec la consigne de la redéposer ; un
 *   avertissement s'affiche en ambre sous la pièce acceptée. Les pièces
 *   déjà déposées portent aussi leurs verdicts : le client revient sur
 *   son lien et voit l'état de son dossier ;
 * - « Déjà reçues » titre chaque pièce par son NOM MÉTIER (écrit
 *   par le serveur), le nom du fichier envoyé restant dessous : le client
 *   voit ce que le conseiller a compris de son document ;
 * - lien mort (inconnu, expiré, révoqué) : écran au message unique.
 *
 * Contraintes du téléphone : cibles tactiles 44 px
 * (min-h-11), aucun débordement horizontal en 375 px, et 16 px sur les
 * champs de saisie seuls (en dessous, Safari iOS zoome la page à la prise
 * de focus). La règle des 16 px ne vaut que pour
 * eux. Boutons, options et sélecteurs Radix ne prennent pas de saisie,
 * donc pas de zoom : ils écrivent en 14 px comme le reste de la page,
 * sinon le portail est plus gros que ce qu'il dit.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  FolderOpen, Loader2, Upload, UserRound,
} from "lucide-react";
import { EnTeteApplication, PiedDePageApplication } from "@/components/commun/IdentiteApplication";
import { CocheReussite } from "@/components/commun/CocheReussite";
import { SqueletteLignes } from "@/components/commun/Squelettes";
import { prenomAffiche } from "@/lib/noms";
import FormulaireDepotClient from "@/components/depot/FormulaireDepotClient";
import DriveDepot from "@/components/depot/DriveDepot";
import { dateCourte } from "@/lib/formats";
import {
  VOLETS_DEPOT, type VoletDepot, voletDepuisUrl,
} from "@/lib/volets-depot";
import {
  deposerPieceDepot,
  ErreurDepotApi,
  estRefusDePiece,
  lireVueDepot,
  messageDepot,
  MESSAGE_CHARGEMENT,
  MESSAGE_LIEN_INVALIDE,
  retirerPieceDepot,
  type PieceRecueDepot,
  type VerdictDepot,
  type VueDepot,
} from "@/lib/api-depot-public";

/** Le verdict « une seule face » du contrôle au dépôt. */
const CODE_FACE_MANQUANTE = "cni_face_manquante";

/** Valeur du sélecteur quand le client ne précise pas le type (Radix
 *  interdit la chaîne vide) : traduite en `null` avant l'envoi. */
const SANS_TYPE = "aucun";

/** Les deux volets, dans l'ordre du parcours : qui je suis, ce que
 *  j'apporte. Leur icône est celle de la fiche du
 *  conseiller pour les mêmes objets - le client et lui parlent du même
 *  dossier. */
const ONGLETS: { cle: VoletDepot; icone: typeof UserRound }[] = [
  { cle: "coordonnees", icone: UserRound },
  { cle: "pieces", icone: FolderOpen },
];

/** Ce que le client doit faire d'une pièce refusée : elle
 *  n'est PAS au dossier. Le message du serveur dit ce qui ne va pas
 *  (« votre pièce a expiré le... »), celui-ci dit quoi faire. */
const CONSIGNE_REFUS =
  "Pièce refusée : à redéposer.";

/** La couleur d'un verdict vient de sa gravité, jamais de son code : le
 *  serveur ajoute un contrôle, le front n'a rien à apprendre. Rouge sur
 *  bloquant (à refaire), ambre sur avertissement (accepté, à surveiller). */
function classeVerdict(gravite: VerdictDepot["gravite"]): string {
  if (gravite === "bloquant") return "text-destructive";
  if (gravite === "avertissement") return "text-[hsl(var(--marque-warning-texte))]";
  return "text-muted-foreground";
}

/** Le NOM MÉTIER d'une pièce reçue : « Justificatif de domicile »
 *  plutôt que « IMG_4821.jpg ». Le serveur l'écrit sur le référentiel
 *  des pièces et retombe déjà sur le nom du fichier sans type connu ; le repli
 *  local ne sert que pour un corps d'un back antérieur. */
function nomAffiche(piece: PieceRecueDepot): string {
  return piece.libelle_affiche || piece.nom_fichier;
}

/**
 * Le libellé d'une pièce attendue, sa précision à la ligne.
 *
 * « Votre pièce d'identité en cours de
 * validité : carte d'identité (recto-verso) ou passeport » se coupait au
 * trait d'union - « recto- » en fin de ligne, « verso » à la suivante.
 * Le navigateur casse volontiers un mot composé, et c'est le seul endroit
 * de la phrase où la coupure se remarque.
 *
 * La précision qui suit le deux-points prend donc sa propre ligne, et la
 * césure tombe là où la phrase respire. Les autres libellés du référentiel
 * n'ont pas de deux-points : ils restent d'un bloc.
 */
function LibellePieceAttendue({ texte }: { texte: string }) {
  const coupure = texte.indexOf(" : ");
  if (coupure < 0) return <span className="min-w-0 break-words">{texte}</span>;
  return (
    <span className="min-w-0 break-words">
      {texte.slice(0, coupure + 2)}
      <span className="block">{texte.slice(coupure + 3)}</span>
    </span>
  );
}

/** Les pièces reconnues hors demande que le client a choisi de GARDER :
 *  la question ne revient pas à la relecture de la page.
 *  raccourci: mémorisé dans ce navigateur seulement (aucune trace serveur),
 *  la question revient sur un autre appareil. Upgrade : une route qui le
 *  dise au conseiller, si le cas remonte. */
const CLE_PIECES_GARDEES = "depot-pieces-gardees";

function lirePiecesGardees(): Set<string> {
  try {
    const brut = window.localStorage.getItem(CLE_PIECES_GARDEES);
    const liste: unknown = brut ? JSON.parse(brut) : [];
    return new Set(Array.isArray(liste) ? liste.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function ecrirePiecesGardees(ids: Set<string>): void {
  try {
    window.localStorage.setItem(CLE_PIECES_GARDEES, JSON.stringify([...ids]));
  } catch {
    /* stockage bloqué (webview) : la question reviendra, rien ne casse */
  }
}

interface ResultatEnvoi {
  nom: string;
  ok: boolean;
  detail: string;
  /** Refusée par le contrôle de conformité : rien n'est au dossier, le
   *  client doit en déposer une autre (et pas retenter la même). */
  refusee?: boolean;
  /** Acceptée, mais le contrôle a quelque chose à dire. */
  verdicts?: VerdictDepot[];
}

/** Échec de chargement de la vue. Le lien mort (404) et la panne
 *  (réseau, 500, proxy) sont deux écrans distincts : la panne se retente,
 *  le lien mort jamais. Confondre les deux ferait régénérer au CGP un lien
 *  déjà parti par mail. */
interface ErreurChargement {
  lienMort: boolean;
  message: string;
}

export default function DepotPieces() {
  const { jeton } = useParams<{ jeton: string }>();
  /* LE VOLET OUVERT VIENT DU LIEN : un lien envoyé pour remplir un
     questionnaire ouvre directement cet onglet.
     ET IL Y RESTE : changer de volet écrit `?volet=`. Dans un état local,
     le bouton arrière du navigateur - et le balayage du téléphone, geste
     naturel là où ce portail se lit - faisait SORTIR du portail au lieu de
     revenir à l'onglet précédent. L'URL commande, dans les deux sens. */
  const [parametres, setParametres] = useSearchParams();
  const volet = voletDepuisUrl(`?${parametres.toString()}`);
  const setVolet = (cible: VoletDepot) => {
    const suivants = new URLSearchParams(parametres);
    suivants.set("volet", cible);
    setParametres(suivants);
  };
  const [vue, setVue] = useState<VueDepot | null>(null);
  const [erreur, setErreur] = useState<ErreurChargement | null>(null);
  const [typeChoisi, setTypeChoisi] = useState<string>(SANS_TYPE);
  const [depotEnCours, setDepotEnCours] = useState(false);
  // Fichiers envoyés pendant la session, avec leur sort : sans ce retour,
  // le client renvoie sa pièce trois fois ou croit avoir échoué.
  const [envois, setEnvois] = useState<ResultatEnvoi[]>([]);
  /* OÙ EN EST LE LOT : sous un seul « Envoi en cours... », sans rang ni
     nom, le client ne saurait ni combien de fichiers restent ni lequel
     tarde. */
  const [progression, setProgression] = useState<{ rang: number; total: number; nom: string } | null>(null);
  // Un fichier glissé au-dessus de la zone de dépôt (ordinateur).
  const [survol, setSurvol] = useState(false);
  // Un tour par lot déposé : le drive relit sa liste (sinon la pièce n'y
  // apparaît qu'après un F5).
  const [tourDeDepot, setTourDeDepot] = useState(0);
  /* LE RETRAIT PAR LE CLIENT : la pièce visée
     par la confirmation, l'envoi en cours, et le refus du serveur, lu dans
     la fenêtre qui reste ouverte (409 : le conseiller s'en est servi). */
  const [aRetirer, setARetirer] = useState<PieceRecueDepot | null>(null);
  const [retraitEnCours, setRetraitEnCours] = useState(false);
  const [refusRetrait, setRefusRetrait] = useState<string | null>(null);
  const [gardees, setGardees] = useState<Set<string>>(lirePiecesGardees);

  const fermerRetrait = () => {
    if (retraitEnCours) return;
    setRefusRetrait(null);
    setARetirer(null);
  };

  const confirmerRetrait = async () => {
    if (!jeton || !aRetirer?.id) return;
    setRetraitEnCours(true);
    setRefusRetrait(null);
    try {
      await retirerPieceDepot(jeton, aRetirer.id);
      setARetirer(null);
      // La pièce redevient attendue, et le drive la perd aussi.
      await charger();
      setTourDeDepot((tour) => tour + 1);
    } catch (e) {
      // Lien mort ou pièce déjà partie : la vue est périmée, elle se relit
      // (un lien mort bascule sur l'écran du message unique).
      if (e instanceof ErreurDepotApi && e.status === 404) {
        setARetirer(null);
        await charger();
        setTourDeDepot((tour) => tour + 1);
        return;
      }
      setRefusRetrait(messageDepot(e, "Suppression impossible, réessayez."));
    } finally {
      setRetraitEnCours(false);
    }
  };

  const garder = (id: string) => {
    const suivantes = new Set(gardees);
    suivantes.add(id);
    setGardees(suivantes);
    ecrirePiecesGardees(suivantes);
  };

  const charger = useCallback(async () => {
    setErreur(null);
    try {
      setVue(await lireVueDepot(jeton as string));
    } catch (e) {
      const lienMort = e instanceof ErreurDepotApi && e.status === 404;
      if (lienMort) {
        // Le lien vient de mourir (révoqué en cours de session, par
        // exemple) : la vue périmée n'a plus rien à montrer, l'écran du
        // message unique prend toute la place.
        setVue(null);
      }
      setErreur({
        lienMort,
        message: messageDepot(e, lienMort ? MESSAGE_LIEN_INVALIDE : MESSAGE_CHARGEMENT),
      });
    }
  }, [jeton]);

  useEffect(() => {
    void charger();
  }, [charger]);

  /* UN FICHIER LÂCHÉ HORS DE LA ZONE NE QUITTE PAS LE PORTAIL : le
     navigateur ouvre par défaut tout fichier lâché sur la
     page, et le client perdrait son lien de dépôt pour une visée ratée de
     quelques pixels. Au niveau de la fenêtre, glisser et lâcher sont neutres ;
     la zone de dépôt garde son propre geste. */
  const zoneDepot = useRef<HTMLDivElement>(null);
  /* La coche de « Déjà reçues » se retrace à chaque pièce DE PLUS : le
     client voit que son envoi est arrivé. Une
     pièce retirée ne la rejoue pas, ce ne serait pas une réussite ; un
     retour sur l'onglet ou un rechargement non plus (la carte se remonte,
     mais la réception n'est plus fraîche : au-delà de deux secondes, la
     coche se pose déjà tracée). Le premier chargement ne compte pas. */
  const nbRecues = vue?.pieces_recues.length ?? 0;
  const recuesAvant = useRef<number | null>(null);
  const receptions = useRef(0);
  const derniereReception = useRef(-Infinity);
  if (vue && recuesAvant.current !== null && nbRecues > recuesAvant.current) {
    receptions.current += 1;
    derniereReception.current = performance.now();
  }
  if (vue) recuesAvant.current = nbRecues;
  const receptionFraiche = performance.now() - derniereReception.current < 2000;
  useEffect(() => {
    const neutraliser = (e: DragEvent) => {
      // La zone a son propre geste : la fenêtre ne repasse pas derrière elle
      // (son `dropEffect` écraserait celui de la zone, et le lâcher n'aurait
      // jamais lieu).
      if (e.target instanceof Node && zoneDepot.current?.contains(e.target)) return;
      e.preventDefault();
      if (e.type === "dragover" && e.dataTransfer) e.dataTransfer.dropEffect = "none";
    };
    window.addEventListener("dragover", neutraliser);
    window.addEventListener("drop", neutraliser);
    return () => {
      window.removeEventListener("dragover", neutraliser);
      window.removeEventListener("drop", neutraliser);
    };
  }, []);

  // Envoi séquentiel, un fichier à la fois : chaque ligne dit son sort, un
  // refus (413, 415, 429) n'arrête pas les suivants. Puis la vue est
  // rechargée : la pièce déposée rejoint « Déjà reçues » et sort des
  // attendues ; si ce rechargement échoue, la vue affichée reste et un
  // bandeau Réessayer le dit (un échec muet tromperait le client). Le
  // rechargement se fait AVANT de relâcher depotEnCours : deux lots ne
  // s'entrelacent pas, un rechargement retardataire n'écrase jamais une
  // vue plus fraîche.
  const envoyerFichiers = async (fichiers: File[]) => {
    if (fichiers.length === 0 || !jeton || depotEnCours) return;
    setDepotEnCours(true);
    for (const [rang, fichier] of fichiers.entries()) {
      setProgression({ rang: rang + 1, total: fichiers.length, nom: fichier.name });
      try {
        const reponse = await deposerPieceDepot(
          jeton,
          fichier,
          typeChoisi === SANS_TYPE ? null : typeChoisi,
        );
        setEnvois((prev) => [
          ...prev,
          {
            nom: fichier.name,
            ok: true,
            detail: reponse.deja_presente ? "déjà reçue" : "bien reçue",
            verdicts: reponse.verdicts ?? [],
          },
        ]);
      } catch (e) {
        setEnvois((prev) => [
          ...prev,
          {
            nom: fichier.name,
            ok: false,
            detail: messageDepot(e, "envoi impossible"),
            // Un refus de conformité n'est pas une panne : le message dit
            // ce qui ne va pas, la consigne dit quoi faire.
            refusee: estRefusDePiece(e),
          },
        ]);
      }
    }
    setProgression(null);
    // Le type choisi ne vaut que pour le lot qu'il accompagnait : remis à
    // « Sans précision » après chaque dépôt, jamais appliqué en silence au
    // fichier suivant.
    setTypeChoisi(SANS_TYPE);
    await charger();
    setTourDeDepot((tour) => tour + 1);
    setDepotEnCours(false);
  };

  const cadre = (contenu: React.ReactNode, large = false) => (
    <main className="min-h-screen marque-atmosphere px-4 py-8 flex flex-col items-center">
      {/* Étroit tant qu'il n'y a qu'une colonne (chargement, lien mort),
          large dès que le rail des onglets prend sa place à gauche. */}
      <div className={`w-full space-y-6 ${large ? "max-w-lg sm:max-w-3xl" : "max-w-lg"}`}>
        {/* Nom et pied de page du cabinet : le portail demande des pièces
            d'identité, il doit dire qui les demande. */}
        <EnTeteApplication />
        {contenu}
        <PiedDePageApplication />
      </div>
    </main>
  );

  if (erreur && !vue) {
    return cadre(
      <Card className="marque-card">
        <CardContent className="space-y-4 p-5">
          <p className="text-sm text-foreground">{erreur.message}</p>
          {/* Une panne se retente ; un lien mort, jamais. */}
          {!erreur.lienMort && (
            <button
              type="button"
              onClick={() => void charger()}
              className="inline-flex min-h-11 w-full items-center justify-center rounded-lg bg-accent px-5 text-sm font-semibold text-accent-foreground transition-colors hover:bg-accent/90"
            >
              Réessayer
            </button>
          )}
        </CardContent>
      </Card>,
    );
  }

  if (!vue) {
    return cadre(
      <SqueletteLignes lignes={4} className="py-4" />,
    );
  }

  /* « Une seule face » dit l'état du DOSSIER, pas du fichier (le serveur
     l'efface partout à l'arrivée de la seconde face) : le bandeau d'un envoi
     passé ne le redit que si la vue rechargée le porte encore (sinon le
     client lirait qu'il lui manque la face qu'il vient d'envoyer). */
  const faceManquanteAuDossier = vue.pieces_recues.some((piece) =>
    (piece.verdicts ?? []).some((v) => v.code === CODE_FACE_MANQUANTE));
  // Vue périmée (rechargement en échec) : elle ne sait rien du dernier
  // envoi, le bandeau garde ce que le serveur a répondu.
  const verdictToujoursVrai = (verdict: VerdictDepot) =>
    verdict.code !== CODE_FACE_MANQUANTE || faceManquanteAuDossier || Boolean(erreur);

  return cadre(
    <>
      <div>
        <h1 className="typo-page-title">
          {vue.prenom ? `Bonjour ${prenomAffiche(vue.prenom)},` : "Bonjour"}
        </h1>
      </div>

      {/* Échec d'un rechargement en cours de session :
          la vue affichée reste, mais l'échec se dit et se retente ; muet,
          il laissait le client sur une liste périmée sans le savoir. */}
      {erreur && !erreur.lienMort && (
        <Card className="marque-card border-destructive/40">
          <CardContent className="space-y-3 p-4">
            <p className="text-sm text-foreground">{erreur.message}</p>
            <button
              type="button"
              onClick={() => void charger()}
              className="inline-flex min-h-11 w-full items-center justify-center rounded-lg border border-border px-5 text-sm font-semibold transition-colors hover:bg-muted"
            >
              Réessayer
            </button>
          </CardContent>
        </Card>
      )}

      <div className="sm:flex sm:items-start sm:gap-8">
        {/* LE RAIL DES ONGLETS, à gauche comme sur la fiche du conseiller.
            En dessous de `sm`, il redevient
            une rangée sous le titre : un rail fixe sur un téléphone mange la
            moitié de l'écran, et le portail est d'abord lu là.

            CETTE RANGÉE REVIENT À LA LIGNE au lieu de défiler
            horizontalement. Mesuré à 390 px : `scrollWidth` 505
            pour 390 de large, « Questionnaires » naissait à 99 px hors de
            l'écran, et après défilement c'est « Coordonnées » qui se
            coupait - à toute position, un onglet sur trois était tronqué.
            Les trois tâches du portail doivent se lire d'un coup d'oeil sur
            le téléphone où il se lit d'abord ; un onglet qu'on ne voit pas
            n'existe pas, et rien ne signalait qu'il fallait pousser la
            rangée du doigt. Deux lignes plutôt qu'un défilement caché : les
            libellés restent entiers, ce que le défilement protégeait
            (« Pièces et dossiers » ne se coupe toujours pas). */}
        <nav
          aria-label="Sections"
          className="-mx-4 mb-4 flex flex-wrap gap-2 px-4 pb-1 sm:mx-0 sm:mb-0 sm:w-52 sm:shrink-0 sm:flex-col sm:flex-nowrap sm:px-0 sm:pb-0"
        >
          {ONGLETS.map(({ cle, icone: Icone }) => (
            <button
              key={cle}
              type="button"
              onClick={() => setVolet(cle)}
              aria-current={volet === cle ? "page" : undefined}
              className={`inline-flex min-h-11 shrink-0 items-center gap-2 rounded-lg px-3 text-sm font-medium transition-colors sm:w-full sm:justify-start ${
                volet === cle
                  ? "bg-accent/10 text-[hsl(var(--marque-gold-texte))]"
                  : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
              }`}
            >
              <Icone className="h-4 w-4 shrink-0" />
              <span className="whitespace-nowrap">{VOLETS_DEPOT[cle]}</span>
            </button>
          ))}
        </nav>

        {/* `min-w-0` : sans lui, un nom de fichier long fait déborder la
            colonne au lieu de se tronquer, le contenu intrinsèque servant
            de plancher à un élément flex. */}
        <div className="min-w-0 flex-1 space-y-6">

      {volet === "pieces" && (
      <>
      <Card className="marque-card">
        <CardHeader className="pb-2">
          <CardTitle className="typo-card-title">Vos pièces</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {vue.pieces_attendues.length > 0 ? (
            <ul className="space-y-2">
              {vue.pieces_attendues.map((piece) => (
                <li key={piece.type} className="flex items-start gap-2.5 text-sm leading-relaxed">
                  <span
                    aria-hidden
                    className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-accent"
                  />
                  <LibellePieceAttendue texte={piece.libelle_client} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Aucune pièce attendue.</p>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="depot-type" className="text-xs text-muted-foreground">
              Type de document (facultatif)
            </Label>
            <Select value={typeChoisi} onValueChange={setTypeChoisi}>
              {/* 44 px de haut : réglage téléphone, pas un goût. Le texte,
                  lui, suit la page : ce déclencheur est un bouton Radix,
                  aucune saisie, donc aucun zoom iOS à craindre. */}
              <SelectTrigger
                id="depot-type"
                aria-label="Type de document (facultatif)"
                className="min-h-11 w-full text-sm"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={SANS_TYPE} className="text-sm">
                  Sans précision
                </SelectItem>
                {vue.pieces_attendues.map((piece) => (
                  <SelectItem key={piece.type} value={piece.type} className="text-sm">
                    {piece.libelle_client}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* LE bouton par lequel la pièce part : un label sur l'input file,
              l'envoi démarre au choix des fichiers. Pas d'attribut capture :
              le client choisit entre photo et fichier existant. sr-only et
              pas hidden : l'input reste focusable, le dépôt s'atteint au
              clavier.

              LA ZONE ACCEPTE AUSSI UN GLISSER-DÉPOSER : sur ordinateur, le
              client a ses relevés sur le bureau, et le sélecteur de fichiers
              ne suffit pas. Le
              bouton reste le geste principal, et le seul au téléphone ;
              la zone l'entoure, la phrase ne s'affiche qu'à partir de `sm`. */}
          <div
            ref={zoneDepot}
            data-survol={survol || undefined}
            className="space-y-2 rounded-lg sm:border-2 sm:border-dashed sm:border-border sm:p-4 sm:data-[survol=true]:border-accent sm:data-[survol=true]:bg-accent/5"
            onDragOver={(e) => {
              /* TOUJOURS `preventDefault` : rendu avant
                 lui pendant un envoi, le glisser retombait sur le geste du
                 navigateur, et le lâcher OUVRAIT le fichier dans l'onglet, le
                 client quittait le portail. Pendant l'envoi, le curseur dit
                 « interdit » et le lâcher est ignoré. */
              e.preventDefault();
              if (depotEnCours) {
                e.dataTransfer.dropEffect = "none";
                return;
              }
              setSurvol(true);
            }}
            onDragLeave={(e) => {
              // Quitter un enfant de la zone n'est pas quitter la zone.
              if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setSurvol(false);
            }}
            onDrop={(e) => {
              e.preventDefault();
              setSurvol(false);
              if (depotEnCours) return;
              void envoyerFichiers(Array.from(e.dataTransfer.files));
            }}
          >
          <label className="relative flex w-full">
            <input
              type="file"
              multiple
              accept="application/pdf,image/jpeg,image/png"
              aria-label="Déposer une pièce"
              className="peer sr-only"
              disabled={depotEnCours}
              onChange={(e) => {
                // Copie de la FileList AVANT de réarmer l'input : remettre
                // value à vide peut vider la liste vivante chez certains
                // navigateurs. Réarmé, re-choisir le même fichier
                // redéclenche onChange (corriger un refus, par exemple).
                const fichiers = Array.from(e.target.files ?? []);
                e.target.value = "";
                void envoyerFichiers(fichiers);
              }}
            />
            <span
              className={`peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2 inline-flex min-h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-accent px-5 text-sm font-semibold text-accent-foreground transition-colors hover:bg-accent/90 ${depotEnCours ? "pointer-events-none opacity-70" : ""}`}
            >
              {depotEnCours ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />Envoi en cours…
                </>
              ) : (
                <>
                  <Upload className="h-4 w-4" />Déposer une pièce
                </>
              )}
            </span>
          </label>
          {/* Le rang et le nom du fichier en cours, tant que le lot part. */}
          <p aria-live="polite" className="break-words text-center text-xs text-muted-foreground">
            {progression
              ? `Envoi ${progression.rang} sur ${progression.total} : ${progression.nom}`
              : <span className="hidden sm:inline">ou glissez vos fichiers ici (PDF, JPEG, PNG)</span>}
          </p>
          </div>

          {envois.length > 0 && (
            /* Chaque fichier qui arrive s'annonce. */
            <ul aria-live="polite" className="space-y-1.5">
              {envois.map((envoi, i) => (
                <li key={i} className="space-y-1">
                  <p
                    className={`break-words text-sm ${envoi.ok ? "text-[hsl(var(--marque-success))]" : "text-destructive"}`}
                  >
                    {envoi.ok ? "✓" : "✕"} {envoi.nom} : {envoi.detail}
                  </p>
                  {/* Pièce refusée par le contrôle : dire explicitement
                      qu'elle n'est pas arrivée, sinon le client repart en
                      croyant son dossier complet. */}
                  {envoi.refusee && (
                    <p className="break-words pl-4 text-sm text-destructive">
                      {CONSIGNE_REFUS}
                    </p>
                  )}
                  {(envoi.verdicts ?? []).filter(verdictToujoursVrai).map((verdict) => (
                    <p
                      key={verdict.code}
                      className={`break-words pl-4 text-sm ${classeVerdict(verdict.gravite)}`}
                    >
                      {verdict.texte}
                    </p>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {vue.pieces_recues.length > 0 && (
        <Card className="marque-card">
          <CardHeader className="pb-2">
            <CardTitle className="typo-card-title flex items-center gap-2">
              <CocheReussite key={receptions.current} anime={receptionFraiche} className="h-4 w-4 text-accent" />Déjà reçues
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {vue.pieces_recues.map((piece, i) => (
                <li key={piece.id ?? i} className="space-y-1">
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <span className="min-w-0 truncate font-medium">
                      {nomAffiche(piece)}
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      <span className="text-xs text-muted-foreground">
                        {dateCourte(piece.deposee_le)}
                      </span>
                      {/* Retirer une pièce déposée par erreur :
                          elle ne part chez le conseiller qu'après confirmation. */}
                      {/* Pas pendant un envoi : le rechargement du retrait
                          écraserait la vue que le lot relit à sa fin.
                          `active:` sur ces trois gestes : au doigt, le survol
                          n'existe pas, l'appui est le seul retour. */}
                      {piece.id && (
                        <button
                          type="button"
                          onClick={() => setARetirer(piece)}
                          disabled={depotEnCours}
                          aria-label={`Supprimer ${nomAffiche(piece)}`}
                          className="inline-flex min-h-11 items-center rounded-lg px-2 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-destructive active:bg-muted disabled:opacity-50"
                        >
                          Supprimer
                        </button>
                      )}
                    </span>
                  </div>
                  {/* Reconnue, et rien de ce qu'on lui demande :
                      on lui pose la question, on ne décide pas pour lui. */}
                  {piece.id && piece.hors_demande && !gardees.has(piece.id) && (
                    <div className="space-y-1.5 rounded-lg border border-border p-3">
                      <p className="break-words text-xs text-[hsl(var(--marque-warning-texte))]">
                        {`Ce document semble être « ${piece.hors_demande} », qui ne fait pas partie des pièces demandées. Est-ce une erreur ?`}
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => setARetirer(piece)}
                          disabled={depotEnCours}
                          aria-label={`Supprimer ce document : ${nomAffiche(piece)}`}
                          className="inline-flex min-h-11 items-center justify-center rounded-lg border border-border px-4 text-sm font-semibold transition-colors hover:bg-muted active:bg-muted disabled:opacity-50"
                        >
                          Supprimer
                        </button>
                        <button
                          type="button"
                          onClick={() => garder(piece.id as string)}
                          className="inline-flex min-h-11 items-center justify-center rounded-lg px-4 text-sm font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:bg-muted"
                        >
                          Le garder
                        </button>
                      </div>
                    </div>
                  )}
                  {/* Le fichier envoyé, en second rang : le client
                      reconnaît ce qu'il a choisi sur son téléphone. Rien
                      n'est répété quand le titre EST déjà ce nom-là. */}
                  {nomAffiche(piece) !== piece.nom_fichier && (
                    <p
                      className="truncate text-xs text-muted-foreground"
                      title={piece.nom_fichier}
                    >
                      {piece.nom_fichier}
                    </p>
                  )}
                  {/* Le client revient sur son lien : il retrouve l'état de
                      ce qu'il a envoyé, sans avoir à redéposer pour le
                      savoir. */}
                  {(piece.verdicts ?? []).map((verdict) => (
                    <p
                      key={verdict.code}
                      className={`break-words text-xs ${classeVerdict(verdict.gravite)}`}
                    >
                      {verdict.texte}
                    </p>
                  ))}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* LE DRIVE : ce qu'il a déposé et les documents qui lui sont
          destinés. Dans l'onglet « Pièces et dossiers », dont
          il est le second mot : ce qu'on dépose et ce qu'on récupère sont le
          même dossier vu des deux côtés.

          Sous le dépôt, jamais au-dessus : le geste premier du portail reste
          d'envoyer ce qu'on lui demande. */}
      {jeton && <DriveDepot jeton={jeton} tourDeDepot={tourDeDepot} />}

      {/* Même fenêtre que les suppressions de l'outil (ConfirmerSuppression),
          sans `lib/erreurs` : le portail n'importe rien qui charge lib/auth. */}
      <AlertDialog open={aRetirer !== null} onOpenChange={(ouvert) => { if (!ouvert) fermerRetrait(); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Supprimer cette pièce ?</AlertDialogTitle>
            <AlertDialogDescription>Votre conseiller ne la recevra pas.</AlertDialogDescription>
          </AlertDialogHeader>
          {refusRetrait && <p role="alert" className="text-sm text-destructive">{refusRetrait}</p>}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={retraitEnCours}>Annuler</AlertDialogCancel>
            {/* Bouton ordinaire : `AlertDialogAction` fermerait la fenêtre
                avant la réponse, et le refus 409 se perdrait. */}
            <Button variant="destructive" onClick={() => void confirmerRetrait()} disabled={retraitEnCours} aria-busy={retraitEnCours || undefined}>
              {retraitEnCours && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
              Supprimer
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      </>
      )}

      {/* LES COORDONNÉES ONT LEUR VOLET : un onglet à elles rend inutile
          tout pli sous les pièces. Ouvertes, puisque c'est ce qu'on est
          venu voir. */}
      {volet === "coordonnees" && jeton && (
        <FormulaireDepotClient
          jeton={jeton}
          vue={vue}
          onSoumis={() => void charger()}
        />
      )}
        </div>
      </div>
    </>,
    true,
  );
}
