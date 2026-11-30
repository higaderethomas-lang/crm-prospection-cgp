/**
 * Pièces justificatives du dossier : déposées par le
 * client (pièce d'identité, justificatif de domicile, RIB, avis
 * d'imposition, autre), à distinguer de `document_genere` (généré par
 * l'application depuis un gabarit). Premier dossier du Drive, avec dépôt,
 * retypage, analyse et suppression.
 * Enregistrement explicite, jamais de débounce.
 *
 * Chaque ligne se titre par le NOM MÉTIER de la pièce (écrit par
 * le serveur sur le référentiel des pièces) et porte le nom du fichier
 * d'origine juste dessous : le CGP comprend d'un coup d'oeil ce qu'il a
 * reçu sans perdre ce que le client a envoyé.
 */
import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  AlertTriangle, ExternalLink, Loader2, Paperclip, ScanLine, Trash2, Upload,
} from "lucide-react";
import { DossierDrive } from "@/components/crm/DossierDrive";
import { ApiError } from "@/lib/api-core";
import { amener } from "@/lib/amener";
import { messageErreur, estRefusSansCle } from "@/lib/erreurs";
import { dateCourte } from "@/lib/formats";
import { LIBELLES_SECTION_BILAN, sectionProposition, type SectionBilan } from "@/lib/champs-bilan";
import { CHAMPS_LUS_EN_GRISE } from "@/lib/valeurs-de-l-avis";
import {
  clesCrm, useAnalyserPiece, usePropositionsPieces, useRetyperPiece,
} from "@/hooks/useCrm";
import {
  LIBELLES_TYPE_PIECE,
  listerPieces,
  listerTypesPieceDepot,
  ouvrirPiece,
  supprimerPiece,
  TAILLE_MAX_PIECE_OCTETS,
  televerserPiece,
  type GraviteVerdict,
  type ListePieces,
  type Piece,
  type TypePiece,
  type TypePieceDepot,
} from "@/lib/api-base-client";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";
import { useModePresentation } from "@/components/commun/ModePresentation";
import { IaDesactivee } from "@/components/commun/IaDesactivee";

/* Erreurs : format unifié lib/erreurs, SAUF le type de fichier
 * refusé : le 422 porte `{"mime":...}`, et
 * « Type de fichier non accepté. (mime : text/plain) » nommait un mot
 * technique là où le portail client dit quoi envoyer. Même phrase des deux
 * côtés (`routers/depot`, refus 415 du portail). */
const PHRASE_TYPE_REFUSE =
  "Ce type de fichier n'est pas accepté : envoyez un PDF ou une photo (JPEG ou PNG).";

function estTypeRefuse(e: unknown): boolean {
  return e instanceof ApiError && e.status === 422 && !!e.details?.mime;
}

function tailleLisible(octets: number): string {
  if (octets < 1024) return `${octets} o`;
  if (octets < 1024 * 1024) return `${Math.round(octets / 1024)} Ko`;
  return `${(octets / (1024 * 1024)).toFixed(1)} Mo`;
}

/* Les 5 valeurs de l'enum HISTORIQUE `piece_dossier.type`. Elle n'est
   pas ce que le conseiller CHOISIT - il choisit dans le
   référentiel fin, le seul que la fiche affiche et que l'analyse lit -
   mais l'API la demande toujours. Elle se déduit donc du type fin, ici, comme
   le portail la déduit chez lui (`routers/depot._TYPES_CGP_COMMUNS`). */
const TYPES_PIECE: TypePiece[] = [
  "piece_identite",
  "justificatif_domicile",
  "rib",
  "avis_imposition",
  "autre",
];

/** Valeur du sélecteur quand le conseiller ne veut rien préciser : la lecture
 *  au dépôt classe la pièce elle-même. Une chaîne vide ferait planter
 *  le Select de Radix, d'où une sentinelle. */
const TYPE_A_DETECTER = "a-detecter";

/** L'enum grossier qui correspond à un type fin, « autre » à défaut. */
function typeGrossier(typePiece: string): TypePiece {
  return TYPES_PIECE.includes(typePiece as TypePiece)
    ? (typePiece as TypePiece)
    : "autre";
}

/* Le temps qu'une passe OCR de fond met à poser ses propositions. La règle
   déterministe, elle, a déjà répondu quand le dépôt rend la main.
   raccourci: un rafraîchissement unique et différé plutôt qu'un canal qui
   dirait quand la passe a fini ; plafond : une passe plus lente que ce délai
   se voit au prochain passage sur la fiche. */
const DELAI_OCR_DE_FOND_MS = 15_000;

/* Conformité. La couleur se décide sur `gravite`, JAMAIS sur le
 * texte.
 * Classes maison `.marque-badge-*` (index.css), comme ConformiteBadges. */
const CLASSE_GRAVITE: Record<GraviteVerdict, string> = {
  bloquant: "marque-badge-destructive",
  avertissement: "marque-badge-warning",
  information: "bg-muted text-muted-foreground",
};

const LIBELLE_GRAVITE: Record<GraviteVerdict, string> = {
  bloquant: "Bloquant",
  avertissement: "À vérifier",
  information: "Info",
};

function estBloquante(piece: Piece): boolean {
  return (piece.verdicts ?? []).some((v) => v.gravite === "bloquant");
}

/* Le référentiel des pièces, servi par le serveur et trié par
 * libellé pour les sélecteurs, l'id restant la valeur envoyée. Pas de copie
 * front : une copie divergerait. Statique côté serveur : lu une fois. */
function useTypesPieceDepot(): TypePieceDepot[] {
  const { data } = useQuery({
    queryKey: ["referentiel", "pieces-depot"],
    queryFn: listerTypesPieceDepot,
    staleTime: Infinity,
  });
  return useMemo(
    () => [...(data?.elements ?? [])].sort((a, b) => a.libelle.localeCompare(b.libelle, "fr")),
    [data],
  );
}

/* Le NOM MÉTIER de la pièce : « Justificatif de domicile » là où
 * le client a envoyé « attestation de domicileEDF.pdf ». Le serveur le
 * calcule sur le référentiel des pièces, source unique du mot ; à défaut, le
 * référentiel servi, puis l'id tel quel (cacher l'information serait pire).
 * Le fichier, lui, n'est jamais renommé : son nom reste sous le titre. */
function nomMetier(piece: Piece, types: TypePieceDepot[]): string {
  if (piece.libelle_affiche) return piece.libelle_affiche;
  if (!piece.type_piece) return LIBELLES_TYPE_PIECE[piece.type];
  return types.find((t) => t.id === piece.type_piece)?.libelle ?? piece.type_piece;
}

function Verdicts({ piece }: { piece: Piece }) {
  const verdicts = piece.verdicts ?? [];

  /* Trois états, pas deux. `analyse_le` nul = pièce JAMAIS contrôlée : on
   * n'écrit rien, surtout pas « conforme » (une CNI périmée passerait sans
   * que rien ne le dise). */
  if (!piece.analyse_le) return null;

  /* CE QUE CETTE PHRASE COUVRE, ET RIEN DE PLUS. Une liste de
   * verdicts vide sur une pièce analysée dit une seule chose : les règles
   * qui EXISTENT pour ce document se sont tues. Elle ne dit pas que le
   * document a été vérifié. Le référentiel compte 23 types de pièces
   * et la lecture n'en reconnaît que DEUX : sur une pièce d'identité et un
   * justificatif de domicile, quatre à cinq règles tournent (validité,
   * faces, titulaire, fraîcheur, adresse) ; sur un RIB ou un avis
   * d'imposition, il n'en reste que deux, le type déclaré contre le type lu
   * et le nom porté contre la fiche. Rien sur le contenu.
   *
   * « Rien à signaler » se lirait comme un quitus réglementaire sur une
   * pièce dont presque rien n'a été regardé. « Aucune anomalie détectée »
   * rapporte le geste - une détection a tourné, elle n'a rien levé - au lieu
   * d'affirmer un état du document.
   *
   * Elle n'empiète pas sur le cas voisin : le verdict
   * `controle_sans_conclusion` (« ce document ne s'est pas laissé lire, rien
   * n'y a été vérifié ») dit qu'aucune détection n'a PU tourner, et il sort
   * alors ici comme n'importe quel verdict.
   *
   * Une phrase, pas deux : aucun sous-titre gris n'énumère ce qui a été
   * regardé (règle produit, pas de métacommentaire à l'écran). */
  if (verdicts.length === 0) {
    return (
      <p className="mt-2 text-xs text-muted-foreground">
        Contrôlée le {dateCourte(piece.analyse_le)} : aucune anomalie détectée.
      </p>
    );
  }

  return (
    <ul className="mt-2 space-y-1">
      {verdicts.map((verdict) => (
        <li
          key={`${verdict.code}-${verdict.champ ?? ""}`}
          className="flex items-start gap-2 text-xs"
        >
          <span
            className={`marque-badge ${CLASSE_GRAVITE[verdict.gravite]} shrink-0`}
            title={verdict.code}
          >
            {LIBELLE_GRAVITE[verdict.gravite]}
          </span>
          <span className="flex-1 min-w-0">{verdict.texte_cgp}</span>
          <span className="shrink-0 text-muted-foreground">
            {dateCourte(verdict.calcule_le)}
          </span>
        </li>
      ))}
    </ul>
  );
}

/* LES REFUS SE LISENT SUR LA LIGNE ET SOUS LE DÉPÔT, pas en toast (aucun
   Toaster n'est monté) : sinon une pièce trop lourde serait refusée sans un
   mot, un renommage impossible laisserait le menu revenir tout seul à sa
   valeur d'avant, et « ouvrir » ne ferait rien. */
function LignePiece({ piece, cle, personneId }: {
  piece: Piece;
  cle: readonly unknown[];
  personneId: string;
}) {
  const { compteRendu, refus } = useCompteRendu();
  // Une pièce déposée avant les contrôles, ou déposée par le CGP lui-même,
  // ne s'est jamais relue. Le bouton la relance : lecture déterministe
  // locale d'abord, IA en second.
  const analyse = useAnalyserPiece(personneId);
  /* La lecture d'un type qui exige l'OCR refuse sans clé Mistral (409
     `mistral_non_configure`) : la ligne le dit et renvoie vers Réglages. */
  const [sansCle, setSansCle] = useState(false);
  // Le portail rend le typage facultatif côté client.
  // Une pièce arrivée « Sans précision » n'est analysable par rien tant que
  // le conseiller ne l'a pas nommée : ce sélecteur est ce rattrapage.
  const retypage = useRetyperPiece(personneId);
  const typesPieceDepot = useTypesPieceDepot();
  const qc = useQueryClient();
  /* Renommer, relire et retirer écrivent le dossier : sans la
     capacité, la pièce s'ouvre et rien d'autre. */
  const ecritureDossier = useEcritureDossier();

  const ouvrir = async () => {
    try {
      // Ouverture dans le geste utilisateur, avant le premier `await` :
      // `ouvrirPiece` (api-base-client) porte la garde, cf. son commentaire.
      await ouvrirPiece(piece);
    } catch (e) {
      refus(e, "Erreur d'ouverture de la pièce.");
    }
  };

  const suppression = useMutation({
    mutationFn: () => supprimerPiece(piece.id),
    onSuccess: () => {
      qc.setQueryData<ListePieces>(
        cle,
        (ancien) => ancien && { elements: ancien.elements.filter((p) => p.id !== piece.id) },
      );
      qc.invalidateQueries({ queryKey: cle });
    },
    onError: (e) => refus(e, "Erreur lors de la suppression."),
  });

  // Le titre est le nom métier ; sans type connu il EST le nom du fichier,
  // et la ligne de dessous ne le répète pas.
  const titre = nomMetier(piece, typesPieceDepot);
  const fichierEnSecond = titre !== piece.nom_fichier;

  return (
    <div
      data-piece={piece.id}
      data-bloquante={estBloquante(piece) || undefined}
      className={`p-3 rounded-lg border ${
        estBloquante(piece) ? "border-destructive/40 bg-destructive/5" : ""
      }`}
    >
      <CompteRendu valeur={compteRendu} className="pb-1" />
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium truncate" title={titre}>
            {titre}
          </p>
          {/* Le nom d'origine, en second rang : le dossier doit pouvoir
              montrer que le client a envoyé CE fichier-là. Tronqué à
              l'écran, il se relit en entier au survol. */}
          <p
            className="text-xs text-muted-foreground truncate"
            title={piece.nom_fichier}
          >
            {fichierEnSecond ? `${piece.nom_fichier} · ` : ""}
            {tailleLisible(piece.taille_octets)}
          </p>
          <p className="text-xs text-muted-foreground">
            {dateCourte(piece.televerse_le)}
            {piece.deposee_par_client
              ? " · déposée par le client"
              : piece.televerse_par_nom
                ? ` · ${piece.televerse_par_nom}`
                : ""}
          </p>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {ecritureDossier && <Select
            value={piece.type_piece ?? ""}
            onValueChange={(typePiece) =>
              retypage.mutate(
                { pieceId: piece.id, typePiece },
                {
                  /* AUCUN COMPTE RENDU DE SUCCÈS : le nouveau nom apparaît
                     sur la ligne, dans le même rendu. Le dire une seconde
                     fois serait le métacommentaire que le produit refuse. */
                  onError: (e) =>
                    refus(e, "Renommage impossible."),
                },
              )
            }
            disabled={retypage.isPending}
          >
            <SelectTrigger
              className="h-7 w-[190px] text-xs"
              title="Type de la pièce : le nommer la rend analysable"
            >
              <SelectValue placeholder="Sans type" />
            </SelectTrigger>
            <SelectContent>
              {typesPieceDepot.map((t) => (
                <SelectItem key={t.id} value={t.id}>{t.libelle}</SelectItem>
              ))}
            </SelectContent>
          </Select>}
          <Button
            variant="ghost" size="sm" className="h-7 px-2"
            onClick={ouvrir} title={`Ouvrir ${piece.nom_fichier}`}
          >
            <ExternalLink className="h-3.5 w-3.5" />
          </Button>
          {ecritureDossier && <Button
            variant="ghost" size="sm" className="h-7 px-2"
            disabled={analyse.isPending}
            title={
              piece.analyse_le
                ? `Relire ${piece.nom_fichier}`
                : `Analyser ${piece.nom_fichier}`
            }
            onClick={() => {
              setSansCle(false);
              analyse.mutate(piece.id, {
                onError: (e) => {
                  if (estRefusSansCle(e)) setSansCle(true);
                  else refus(e, "Analyse impossible.");
                },
              });
            }}
          >
            {analyse.isPending
              ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
              : <ScanLine className="h-3.5 w-3.5" />}
          </Button>}
          {ecritureDossier && <AlertDialog>
            <AlertDialogTrigger asChild>
              {/* « RETIRER », PAS « SUPPRIMER » : l'infobulle
                  disait l'inverse de la modale qu'elle ouvre, pour un geste
                  qui n'efface rien (ligne conservée en base, fichier
                  conservé au stockage). Le mot faux est celui qui partait :
                  un CGP retirant le RIB d'un client ayant demandé
                  l'effacement pensait l'avoir honoré. */}
              <Button
                variant="ghost" size="sm"
                className="h-7 px-2 text-muted-foreground"
                title={`Retirer ${piece.nom_fichier} du dossier`}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Retirer « {piece.nom_fichier} » du dossier ?</AlertDialogTitle>
                {/* Ce que fait vraiment le DELETE : la LIGNE reste en
                    base (suppression douce) et le FICHIER reste au Storage,
                    qu'aucun écran ne peut plus atteindre. L'ancien texte
                    ("le fichier reste conservé en base") était faux des deux
                    côtés et laissait croire au geste inverse de celui qu'on
                    fait : un CGP retirant le RIB d'un client ayant demandé
                    l'effacement pensait l'avoir honoré. */}
                <AlertDialogDescription>
                  « {piece.nom_fichier} » disparaît du dossier, sans être effacé.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Annuler</AlertDialogCancel>
                <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={() => suppression.mutate()}>Retirer</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>}
        </div>
      </div>
      {sansCle && <IaDesactivee quoi="Lecture de cette pièce par IA" className="pb-1 text-xs text-muted-foreground" />}
      <Verdicts piece={piece} />
    </div>
  );
}

/**
 * Ce que la lecture des pièces attend encore d'un arbitrage, en une ligne
 * discrète : les propositions ne s'affichent QUE dans les sections du bilan
 * (là où le champ se corrige), un CGP qui vient de déposer une pièce n'a
 * aucune raison d'y penser. Le compteur ne tranche rien, il emmène. Sans
 * `allerALaSection` (section montée hors de la fiche), il reste une
 * information, sans bouton mort.
 */
function CompteurPropositions({ personneId, allerALaSection }: {
  personneId: string;
  allerALaSection?: (section: SectionBilan) => void;
}) {
  const propositionsQ = usePropositionsPieces(personneId);
  /* Ce que l'avis propose se lit en grisé dans le champ : rien à
     « trancher » ici. */
  const enAttente = (propositionsQ.data?.elements ?? []).filter(
    (p) => p.statut === "proposee" && !CHAMPS_LUS_EN_GRISE.has(p.champ),
  );
  if (enAttente.length === 0) return null;

  const sections = [...new Set(enAttente.map((p) => sectionProposition(p.champ)))];
  // Sous le titre du dossier, avant son contenu : porte son propre retrait
  // pour ne laisser aucun espace vide quand il n'a rien à dire.
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-3 pb-2 text-xs text-muted-foreground">
      <span>
        {enAttente.length === 1
          ? "1 proposition à trancher"
          : `${enAttente.length} propositions à trancher`}
      </span>
      {allerALaSection && sections.map((section) => (
        <Button
          key={section}
          variant="link"
          size="sm"
          className="h-auto p-0 text-xs text-accent"
          onClick={() => allerALaSection(section)}
        >
          {LIBELLES_SECTION_BILAN[section]}
        </Button>
      ))}
    </div>
  );
}

export function PiecesDossierSection({ personneId, allerALaSection }: {
  personneId: string;
  /** Renvoi vers la section du bilan où la proposition s'arbitre.
   *  Fourni par la fiche, qui seule sait changer de section. */
  allerALaSection?: (section: SectionBilan) => void;
}) {
  const qc = useQueryClient();
  /* LE REFUS DU DÉPÔT, sous la zone de dépôt : un fichier de plus de 10 Mo
     refusé par un toast muet laisserait le conseiller voir son bouton ne
     rien faire. */
  const { compteRendu, refus, effacer } = useCompteRendu();
  const cle = clesCrm.piecesDossier(personneId);
  const inputRef = useRef<HTMLInputElement>(null);
  const zoneDepot = useRef<HTMLDivElement>(null);
  /* Défaut « à détecter » et non plus « Pièce d'identité » : un défaut qui
     NOMME un type fait déposer un avis d'imposition déclaré carte d'identité
     dès que le conseiller ne touche pas au sélecteur, et la pièce part alors
     avec un verdict `type_inattendu` qu'il n'a pas mérité. */
  const [typePiece, setTypePiece] = useState<string>(TYPE_A_DETECTER);
  const [fichier, setFichier] = useState<File | null>(null);
  const typesPieceDepot = useTypesPieceDepot();
  // Déposer est une écriture du dossier.
  const ecritureDossier = useEcritureDossier();
  const presentation = useModePresentation();

  const requeteListe = useQuery({
    queryKey: cle,
    queryFn: () => listerPieces(personneId),
  });
  const elements = requeteListe.data?.elements ?? [];
  const nbARevoir = elements.filter(estBloquante).length;

  const televersement = useMutation({
    mutationFn: (f: File) =>
      televerserPiece(
        personneId,
        typeGrossier(typePiece),
        f,
        typePiece === TYPE_A_DETECTER ? undefined : typePiece,
      ),
    onSuccess: () => {
      setFichier(null);
      if (inputRef.current) inputRef.current.value = "";
      qc.invalidateQueries({ queryKey: cle });
      /* Le dépôt ANALYSE : ce qu'il a lu est déjà en base quand cette
         réponse arrive, propositions comprises. Sans cette invalidation, le
         compteur « à trancher » resterait celui d'avant. */
      qc.invalidateQueries({
        queryKey: clesCrm.propositionsPieces(personneId),
      });
      /* L'état civil rempli par la BANDE
         est écrit dans le bilan, pas proposé : sans cette invalidation, la
         case reste vide à l'écran alors qu'elle est remplie en base.
         Toutes les fiches : l'écran d'un foyer montre celle du porteur, pas
         forcément celle de la personne du dépôt. */
      qc.invalidateQueries({ queryKey: ["fiche-patrimoniale"] });
      /* La passe OCR de fond pose ses propositions plus tard : une relecture
         unique et différée. */
      window.setTimeout(() => {
        qc.invalidateQueries({ queryKey: cle });
        qc.invalidateQueries({
          queryKey: clesCrm.propositionsPieces(personneId),
        });
      }, DELAI_OCR_DE_FOND_MS);
    },
    onError: (e) =>
      estTypeRefuse(e)
        ? refus(null, PHRASE_TYPE_REFUSE)
        : refus(e, "Erreur lors du dépôt de la pièce."),
  });

  const choisirFichier = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFichier(e.target.files?.[0] ?? null);
  };

  const deposer = () => {
    if (!fichier) return;
    // Un geste neuf efface le compte rendu du précédent : le refus
    // d'un .txt restait sous la zone après le dépôt réussi d'un PDF.
    effacer();
    // Refus local, avant tout aller-retour réseau : au-delà
    // de 12 Mo de corps total le proxy coupe la connexion en 413 sans corps
    // JSON, avant même l'API. Un fichier déjà au-dessus du plafond métier
    // n'a donc jamais intérêt à partir.
    if (fichier.size > TAILLE_MAX_PIECE_OCTETS) {
      refus(null, "Fichier trop volumineux : 10 Mo maximum.");
      return;
    }
    televersement.mutate(fichier);
  };

  return (
    <DossierDrive
      titre="Pièces du dossier client"
      nombre={requeteListe.isSuccess ? elements.length : undefined}
      /* Le Drive se montre en « Présentation client » ; les propositions de
         la lecture des pièces sont un arbitrage interne. */
      enTete={presentation ? undefined : (
        <CompteurPropositions
          personneId={personneId}
          allerALaSection={allerALaSection}
        />
      )}
    >
        {requeteListe.isLoading && (
          <div className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}

        {requeteListe.isError && (
          <p className="py-4 text-sm text-destructive">
            {messageErreur(requeteListe.error, "Erreur lors du chargement des pièces.")}
          </p>
        )}

        {/* Bandeau de tête : ce qu'un conseiller doit voir quand il dépose
            une CNI périmée. Compté sur la
            gravité, jamais sur le texte. Même patron que BandeauErreur. */}
        {nbARevoir > 0 && (
          <div className="flex items-center gap-3 p-3 rounded-lg border border-destructive/40 bg-destructive/5 text-sm">
            <AlertTriangle className="h-4 w-4 text-destructive shrink-0" />
            <p className="flex-1">
              {/* Le clic mène à la première pièce en cause, puis au dépôt :
                  c'est là qu'on la remplace. */}
              <button
                type="button"
                className="underline decoration-dotted underline-offset-2"
                onClick={() => amener(document.querySelector("[data-bloquante]"))}
              >
                {nbARevoir > 1
                  ? `${nbARevoir} pièces à revoir`
                  : "1 pièce à revoir"}
              </button>{" "}
              : dossier non recevable.
            </p>
            {ecritureDossier && (
              <Button
                variant="outline" size="sm"
                onClick={() => amener(zoneDepot.current, { focus: false })}
              >
                Redéposer
              </Button>
            )}
          </div>
        )}

        {requeteListe.isSuccess && elements.length === 0 && (
          <p className="py-2 text-sm text-muted-foreground">Aucune pièce déposée.</p>
        )}

        <div className="space-y-2">
          {elements.map((piece) => (
            <LignePiece key={piece.id} piece={piece} cle={cle} personneId={personneId} />
          ))}
        </div>

        {ecritureDossier && <div ref={zoneDepot} className="flex items-center gap-2 flex-wrap pt-2 border-t">
          <Select value={typePiece} onValueChange={setTypePiece}>
            <SelectTrigger
              className="h-9 w-[220px]"
              title="Type de la pièce, ou détection à la lecture du document"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={TYPE_A_DETECTER}>À détecter</SelectItem>
              {typesPieceDepot.map((t) => (
                <SelectItem key={t.id} value={t.id}>{t.libelle}</SelectItem>
              ))}
            </SelectContent>
          </Select>

          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.jpg,.jpeg,.png"
            aria-label="Déposer un fichier"
            className="hidden"
            onChange={choisirFichier}
          />
          <Button
            variant="outline" size="sm" className="gap-1.5"
            onClick={() => inputRef.current?.click()}
          >
            <Upload className="h-3.5 w-3.5" />
            {fichier ? fichier.name : "Choisir un fichier"}
          </Button>

          <Button
            size="sm"
            disabled={!fichier || televersement.isPending}
            onClick={deposer}
            className="gap-1.5"
          >
            {televersement.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Paperclip className="h-3.5 w-3.5" />
            )}
            Déposer
          </Button>
        </div>}
        <CompteRendu valeur={compteRendu} />
    </DossierDrive>
  );
}
