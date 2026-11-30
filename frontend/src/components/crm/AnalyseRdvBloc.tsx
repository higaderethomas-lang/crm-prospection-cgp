/**
 * Analyse IA d'un rendez-vous : le compte rendu du rendez-vous se dépose
 * (transcription texte, PDF ou audio), le back transcrit l'audio (Voxtral)
 * puis analyse : bilan patrimonial pré-rempli, résumé appendu au
 * commentaire du rendez-vous, propositions en attente.
 *
 * UN SEUL DÉPÔT : « Déposer le compte rendu ou l'audio ». Le fichier part à
 * la voie que son type désigne (la transcription en texte ou en PDF,
 * l'audio d'un enregistrement).
 *
 * L'IA EST FACULTATIVE : sans clé Mistral (`ia_disponible` faux dans `/moi`,
 * ou 409 `mistral_non_configure` au geste), le dépôt se dit désactivé et
 * renvoie vers Réglages.
 *
 * Choix d'UI :
 * - bloc volontairement discret sous le commentaire : l'analyse est un
 *   raccourci, pas le geste principal ;
 * - le POST est synchrone et peut durer 30 à 60 s : l'orbe d'attente dit ce
 *   qui travaille (« listening » pendant la transcription d'un audio,
 *   « working » pendant l'analyse du texte), le bouton se gèle sans changer
 *   de nom, et les autres cartes gèlent leur dépôt (prop `desactive` posée
 *   par la section : deux analyses en parallèle se disputeraient le bilan) ;
 * - encart d'erreur ambre sous le bouton, là où le conseiller agit ;
 * - au succès, un récapitulatif s'écrit sous le bloc et les invalidations
 *   rechargent tout : le commentaire mis à jour réapparaît seul.
 */
import { useEffect, useState } from "react";
import { FileText, type LucideIcon } from "lucide-react";
import { OrbeAttente } from "@/components/commun/OrbeAttente";
import { IaDesactivee } from "@/components/commun/IaDesactivee";
import { messageErreur, estRefusSansCle } from "@/lib/erreurs";
import { useAnalyserAudioRdv, useAnalyserTranscriptPdfRdv, useAnalyserTranscriptRdv } from "@/hooks/useCrm";
import { useIaDisponible } from "@/hooks/useMoi";
import type { AnalyseRendezVousReponse } from "@/lib/api-types";
import { estUnAudio, recapAnalyse, type OccupationRdv } from "@/lib/analyse-rdv";

/** Limite client sur tout fichier déposé (audio, transcription PDF ou
 *  texte) : au-delà, message clair sans appel serveur ni lecture du
 *  fichier. */
const TAILLE_MAX_FICHIER_OCTETS = 25 * 1024 * 1024;
/** Le même plafond dit à l'écran : tous les messages de refus s'en
 *  dérivent, jamais de « 25 » en dur. */
const TAILLE_MAX_FICHIER_MO = TAILLE_MAX_FICHIER_OCTETS / (1024 * 1024);

/** Bouton de dépôt d'un fichier (audio ou transcription) : un label stylé
 *  en bouton contour, l'input file caché dedans. Fichier uniquement, pas de
 *  collage manuel. */
function BoutonFichierAnalyse({
  accept, libelle, occupe, desactive, icone: Icone, onFichier,
}: {
  accept: string;
  libelle: string;
  occupe: boolean;
  desactive: boolean;
  icone: LucideIcon;
  onFichier: (fichier: File) => void;
}) {
  const inactif = occupe || desactive;
  return (
    <label
      className={`relative inline-flex h-7 items-center gap-1.5 rounded-md border border-input bg-background px-2.5 text-xs font-medium transition-colors focus-within:ring-2 focus-within:ring-ring ${
        inactif ? "cursor-default opacity-50" : "cursor-pointer hover:bg-muted/40"
      }`}
    >
      <Icone className="h-3 w-3" />
      {libelle}
      <input
        type="file"
        accept={accept}
        className="sr-only"
        disabled={inactif}
        onChange={(e) => {
          const fichier = e.target.files?.[0];
          if (fichier) onFichier(fichier);
          // Redéposer le même fichier doit re-déclencher onChange.
          e.target.value = "";
        }}
      />
    </label>
  );
}

/** Les formats acceptés, réunis sur le seul dépôt : la transcription (texte
 *  ou PDF) et l'audio. */
const FORMATS_DEPOT = ".txt,.md,.vtt,.pdf,text/plain,application/pdf,audio/*,.mp3,.m4a,.wav,.ogg,.webm";

export function AnalyseRdvBloc({ personneId, rdvId, desactive, onOccupation }: {
  personneId: string;
  rdvId: string;
  /** Une autre carte est occupée (analyse en cours) : dépôt gelé. */
  desactive: boolean;
  onOccupation: (rdvId: string, type: OccupationRdv | null) => void;
}) {
  const [voie, setVoie] = useState<"aucune" | "audio" | "transcript">("aucune");
  const [erreur, setErreur] = useState<string | null>(null);
  /* Le 409 `mistral_non_configure` vaut le signal de `/moi` : la clé a pu
     être retirée depuis le chargement de l'écran. */
  const [sansCle, setSansCle] = useState(false);
  const [reussite, setReussite] = useState<string | null>(null);
  const analyseTranscript = useAnalyserTranscriptRdv(personneId);
  const analyseTranscriptPdf = useAnalyserTranscriptPdfRdv(personneId);
  const analyseAudio = useAnalyserAudioRdv(personneId);
  const iaDisponible = useIaDisponible() && !sansCle;
  const occupe = voie !== "aucune";

  // L'occupation remonte au parent en effet (jamais pendant le rendu). La
  // libération appartient au parent (il ne l'accepte que de la carte
  // occupante).
  const occupation: OccupationRdv | null = occupe ? "analyse" : null;
  useEffect(() => {
    onOccupation(rdvId, occupation);
  }, [rdvId, occupation, onOccupation]);

  /* Le récapitulatif de l'analyse s'écrit là où son refus s'écrit déjà :
     l'analyse tourne plusieurs secondes, elle doit dire ce qu'elle a
     trouvé. */
  const reussir = (reponse: AnalyseRendezVousReponse) => setReussite(recapAnalyse(reponse));
  const echouer = (e: unknown) => {
    // 409 dédié : aucune clé Mistral n'est utilisable, l'analyse est
    // indisponible pour tout le monde.
    if (estRefusSansCle(e)) {
      setSansCle(true);
      setErreur(null);
      return;
    }
    setErreur(messageErreur(e, "Analyse du rendez-vous échouée."));
  };
  const finir = () => {
    setVoie("aucune");
  };

  const deposerAudio = (fichier: File) => {
    // Une voie gelée refuse aussi le dépôt lui-même : l'attribut disabled
    // de l'input ne suffit pas à lui seul.
    if (desactive || occupe || !iaDisponible) return;
    if (fichier.size > TAILLE_MAX_FICHIER_OCTETS) {
      setErreur(`Fichier audio trop lourd : ${TAILLE_MAX_FICHIER_MO} Mo maximum. Déposez un enregistrement plus court, ou sa transcription.`);
      return;
    }
    setErreur(null);
    setVoie("audio");
    analyseAudio.mutate(
      { rdvId, fichier },
      { onSuccess: reussir, onError: echouer, onSettled: finir },
    );
  };

  const deposerTranscript = async (fichier: File) => {
    if (desactive || occupe || !iaDisponible) return;
    const estPdf = fichier.type === "application/pdf" || /\.pdf$/i.test(fichier.name);
    // Plafond AVANT toute lecture : même refus pour le PDF et la
    // transcription texte, dérivé de la constante.
    if (fichier.size > TAILLE_MAX_FICHIER_OCTETS) {
      setErreur(`${estPdf ? "PDF" : "Fichier de transcription"} trop lourd : ${TAILLE_MAX_FICHIER_MO} Mo maximum.`);
      return;
    }
    // PDF (export Teams, Zoom, Tactiq...) : le serveur extrait la couche
    // texte lui-même, le front n'essaie pas de lire le binaire.
    if (estPdf) {
      setErreur(null);
      setVoie("transcript");
      analyseTranscriptPdf.mutate(
        { rdvId, fichier },
        { onSuccess: reussir, onError: echouer, onSettled: finir },
      );
      return;
    }
    // La voie s'occupe AVANT la lecture : un second dépôt pendant
    // fichier.text() est refusé, et un échec de lecture se dit dans
    // l'encart au lieu d'un rejet silencieux.
    setErreur(null);
    setVoie("transcript");
    let texte: string;
    try {
      texte = await fichier.text();
    } catch {
      setErreur("Lecture du fichier de transcription impossible. Redéposez-le.");
      setVoie("aucune");
      return;
    }
    if (!texte.trim()) {
      setErreur("Le fichier de transcription est vide.");
      setVoie("aucune");
      return;
    }
    analyseTranscript.mutate(
      { rdvId, transcript: texte },
      { onSuccess: reussir, onError: echouer, onSettled: finir },
    );
  };

  return (
    <div className="mt-2 border-t border-dashed pt-2">
      {/* Un seul indicateur à l'écran pendant le travail : l'orbe, pas la
          roue du bouton. Le libellé dit la voie ; le détail, la durée. */}
      {occupe && (
        <OrbeAttente
          etat={voie === "audio" ? "listening" : "working"}
          className="mb-2 py-3"
          libelle={voie === "audio" ? "Transcription de l'enregistrement…" : "Analyse du compte rendu…"}
          detail={voie === "audio" ? "Puis analyse du texte : 30 secondes à une minute." : "30 secondes à une minute."}
        />
      )}
      <BoutonFichierAnalyse
        accept={FORMATS_DEPOT}
        libelle="Déposer le compte rendu ou l'audio"
        occupe={occupe}
        desactive={desactive || !iaDisponible}
        icone={FileText}
        onFichier={(fichier) => {
          if (estUnAudio(fichier)) deposerAudio(fichier);
          else void deposerTranscript(fichier);
        }}
      />
      {!iaDisponible && <IaDesactivee quoi="Analyse par IA" className="mt-1 text-xs text-muted-foreground" />}
      {reussite && !erreur && (
        <p role="status" className="text-xs text-muted-foreground">{reussite}</p>
      )}
      {erreur && (
        <div className="mt-1.5 rounded-md bg-[hsl(var(--marque-warning)/0.12)] px-2.5 py-1.5 text-xs text-[hsl(var(--marque-warning-texte))]">
          {erreur}
        </div>
      )}
    </div>
  );
}
