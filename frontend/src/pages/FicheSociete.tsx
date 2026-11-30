/**
 * La fiche PROSPECT SOCIÉTÉ.
 *
 * Certains clients ouvrent des contrats de capitalisation au nom de leur
 * société et non en nom propre. Les ordres, les contrats et la conformité
 * passent alors par la société.
 *
 * La fiche compte sept blocs.
 *
 * ÉCRAN À PART ET NON UN ONGLET DE `FicheClient`. Une morale n'a ni état
 * civil, ni foyer, ni questionnaire investisseur de particulier : greffer
 * une nature sur un écran de trois mille lignes aurait semé des « si morale »
 * partout, et le premier oublié aurait montré à un dirigeant le régime
 * matrimonial de sa holding.
 *
 * DEUX BLOCS NE SE STOCKENT PAS ICI, ils vivent chez le dirigeant :
 * - le bloc 01, son identité (« toute correction se fait sur la fiche PP et
 *   se répercute ici »), en lecture ;
 * - le bloc 02, la qualification de la société, prise dans l'audit par
 *   `societe_origine_id`, en lecture aussi - SAUF ses chiffres, qui se
 *   saisissent ici et partent dans la fiche du
 *   DIRIGEANT, jamais dans le JSONB de la morale.
 * En garder une copie ferait deux vérités qui divergeraient à la première
 * correction. C'est la même règle que le miroir d'identité, et la
 * saisie croisée ne l'enfreint pas : elle écrit à la source.
 *
 * SES BLOCS VIVENT DANS `components/societe/`. L'écran
 * garde ce qu'aucune carte ne peut porter : l'état de la fiche et son
 * enregistrement automatique, qui doivent survivre au changement d'onglet.
 *
 * ÉCRAN À ONGLETS : la fiche entreprise est une vraie fiche prospect,
 * construite comme une fiche personne physique (onglets à gauche, historique
 * des rendez-vous, journal, bilan entreprise, questionnaires dédiés), pas un
 * simple formulaire. `MenuFiche` et `sections-societe.ts` portent le menu et
 * sa résolution d'ancre.
 *
 * ONZE ONGLETS : les Bénéficiaires effectifs ont leur onglet, juste après
 * les objectifs de l'opération, plutôt qu'en tête de page.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Building2, Check, Loader2, User } from "lucide-react";

import { Button } from "@/components/ui/button";
import { MenuActionsFiche } from "@/components/crm/MenuActionsFiche";
import { useAncreSection } from "@/hooks/useAncreSection";
import { GRILLE_FICHE, MenuFiche, RANGEE_FICHE } from "@/components/crm/MenuFiche";
import { RendezVousSection } from "@/components/crm/RendezVousSection";
import { BandeauPropositions } from "@/components/crm/BandeauPropositions";
import { BandeauPropositionsPieces } from "@/components/crm/BandeauPropositionsPieces";
import { JournalSection } from "@/components/crm/JournalSection";
import { AtelierDER } from "@/components/crm/AtelierDER";
import { DossierReglementaireSection } from "@/components/crm/DossierReglementaireSection";
import { LienDepotSection } from "@/components/crm/LienDepotSection";
import { DriveDocumentsSection } from "@/components/crm/DriveDocumentsSection";
import { BeneficiairesEffectifs } from "@/components/societe/BeneficiairesEffectifs";
import { BilanEntreprise } from "@/components/societe/BilanEntreprise";
import { CarteDirigeant } from "@/components/societe/CarteDirigeant";
import { CarteQualification } from "@/components/societe/CarteQualification";
import { IdentiteFiscalite } from "@/components/societe/IdentiteFiscalite";
import { SansLigneAudit } from "@/components/societe/SansLigneAudit";
import { ObjectifsEntreprise, type AuditGroupe } from "@/components/societe/ObjectifsEntreprise";
import { ObjectifsOperation } from "@/components/societe/ObjectifsOperation";
import {
  donneesVierges, nomDesDetenteurs, rebaserDonnees, reprendreDonnees, type DonneesSociete,
  type SocieteAudit,
} from "@/components/societe/donnees";
import { clesCrm } from "@/hooks/useCrm";
import { useEnregistrementFiche } from "@/hooks/useEnregistrementFiche";
import { reprendreObjectifs } from "@/lib/objectifs";
import { EcritureDuDossier, useEcritureDossier } from "@/hooks/useMoi";
import { ApiError, lireFichePatrimoniale, versionDeLaFiche } from "@/lib/api";
import { messageErreur } from "@/lib/erreurs";
import { BANDEAU_FICHE, ACTIONS_ENTETE_FICHE, TITRE_ENTETE_FICHE } from "@/lib/entete-fiche";
import type { FichePatrimoniale } from "@/lib/api-types";
import {
  exercicesDe, rebaserExercices, type EcartExercice, type ExerciceSociete,
} from "@/lib/exercices-societe";
import { remettreLigneAudit, renommerSociete, supprimerSociete } from "@/lib/api-base-client";
import { consignerVisiteFiche, lireVisiteFiche } from "@/lib/lien-depot-visite";
import { nomComplet } from "@/lib/noms";
import { cheminFiche, origineFiche, suffixeProvenance } from "@/lib/chemins";
import {
  SECTION_PAR_DEFAUT, sectionsSociete, sectionSocieteDepuisAncre,
  type SectionSociete,
} from "@/lib/sections-societe";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { SqueletteFiche } from "@/components/commun/Squelettes";
import { fondreApresSquelette } from "@/lib/mouvement";

/** CE QUE LA FICHE DU DIRIGEANT PORTERAIT avec ces exercices-là : son
 *  document ENTIER, la seule ligne de société concernée corrigée.
 *
 *  Entier parce que le `PUT` REMPLACE le document : écrire les
 *  exercices veut dire renvoyer tout le bilan du dirigeant tel qu'on l'a lu.
 *  C'est le verrou optimiste qui protège l'opération, pas une écriture
 *  partielle qui n'existe pas.
 *
 *  Nul quand il n'y a rien à écrire : société née hors audit (pas de
 *  `societe_origine_id`), ou ligne d'audit supprimée depuis. Poser une
 *  ligne à ce moment-là ferait naître une société dans le patrimoine du
 *  dirigeant sans que personne ne l'ait demandé. */
function corpsDirigeantAvecExercices(
  ficheDirigeant: FichePatrimoniale | undefined,
  origineId: string | null,
  exercices: ExerciceSociete[],
  modifsLigne: Partial<SocieteAudit> = {},
  modifsGroupe: Partial<AuditGroupe> = {},
): Record<string, unknown> | null {
  if (!ficheDirigeant?.donnees || !origineId) return null;
  const lignes = (ficheDirigeant.donnees.societes ?? []) as SocieteAudit[];
  if (!lignes.some((l) => l.id === origineId)) return null;
  return {
    ...ficheDirigeant.donnees,
    ...modifsGroupe,
    societes: lignes.map((l) => (l.id === origineId ? { ...l, ...modifsLigne, exercices } : l)),
  };
}

export default function FicheSociete() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  /* D'OÙ L'ON VIENT, transporté jusqu'ici. Sans lui, la navigation bouclait
     entre fiche société et fiche dirigeant sans retour possible au pipe
     commercial.

     Le dirigeant porte sa propre provenance dans `?retour=` (voir chemins) ;
     ouvrir une société la perdait, et le retour au dirigeant le renvoyait
     sans elle. Son bouton retombait alors sur un pas d'historique, qui
     revenait à la société. On REND la provenance au dirigeant plutôt que de
     la deviner : c'est elle qui sort de la boucle. */
  const provenance = suffixeProvenance(location.search);
  /* La même provenance, lue comme une destination cette fois : celle du
     bouton retour de CETTE fiche. */
  const retour = origineFiche(new URLSearchParams(location.search).get("retour"));
  const revenir = () => {
    if (retour) navigate(retour.chemin);
    else navigate(-1);
  };
  const libelleRetour = retour ? `Retour ${retour.libelle}` : "Retour";
  /* L'ONGLET OUVERT (onglets à gauche, comme une fiche personne physique).
     Initialisé depuis l'ancre d'URL pour que les liens venus d'ailleurs
     ouvrent la bonne section sans
     un aller-retour ; sans ancre, l'onglet Rendez-vous - la vie de la
     relation avant les formulaires, même règle que la fiche client. */
  const [sectionActive, setSectionActive] = useState<SectionSociete>(
    () => sectionSocieteDepuisAncre(location.hash) ?? SECTION_PAR_DEFAUT,
  );
  /* ET ELLE SUIT LA NAVIGATION (même règle que la fiche physique) : les
     renvois posés sur la fiche mènent vraiment à l'onglet qu'ils nomment. */
  useAncreSection(sectionSocieteDepuisAncre, setSectionActive);
  /* CHANGER D'ONGLET EST UN PAS DE NAVIGATION (même règle que la fiche
     physique) : l'onglet vivait dans un état local, donc le
     bouton « précédent » du navigateur quittait la fiche au lieu de revenir
     à l'onglet d'avant. `search` est recopiée : `navigate({hash})` la
     viderait, et avec elle le `?retour=` d'où l'on vient. */
  /* LA SECTION SE POSE ICI AUSSI (même règle que la fiche physique) :
     `sectionSocieteDepuisAncre` ne résout que les entrées du
     menu, et l'atelier `der-document` n'en est pas. Le hash changeait,
     l'écran ne bougeait pas, et « Générer » ne menait nulle part. */
  /* La section s'ouvre par son début, même règle que la fiche personne :
     seulement si le haut du contenu est passé
     au-dessus du bord du `main` qui défile. */
  const contenuRef = useRef<HTMLDivElement>(null);
  const allerASection = (section: SectionSociete) => {
    setSectionActive(section);
    navigate({ hash: `#${section}`, search: location.search });
    const contenu = contenuRef.current;
    const bordDuCadre = contenu?.closest("main")?.getBoundingClientRect().top ?? 0;
    if (contenu && contenu.getBoundingClientRect().top < bordDuCadre) {
      contenu.scrollIntoView?.({ block: "start" });
    }
  };
  useEffect(() => {
    if (!location.hash) {
      navigate(
        { hash: `#${sectionActive}`, search: location.search },
        { replace: true },
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  /* Badge « N pièces reçues » du bloc Lien de dépôt : même lentille
     que la fiche client, lue une seule fois au montage puis consignée. */
  const [visitePrecedente] = useState<string | null>(() => lireVisiteFiche(id!));
  useEffect(() => {
    if (id) consignerVisiteFiche(id);
  }, [id]);
  const [donnees, setDonnees] = useState<DonneesSociete>(donneesVierges());
  /* LES EXERCICES SE SAISISSENT ICI. Ils ne
     vivent PAS dans `donnees` : leur place est la ligne d'audit du
     dirigeant, et en garder une copie sur la morale ferait les deux
     vérités que cet écran refuse partout ailleurs. Un état à part, donc, et
     un second enregistrement automatique, sur l'autre personne.

     NUL TANT QU'ILS NE SONT PAS LUS, et c'est un garde, pas une commodité :
     le corps envoyé au dirigeant MÊLE sa fiche (lue) et cet état (local).
     Entre le rendu où sa fiche arrive et celui où l'état la reprend, un
     tableau vierge se serait glissé dans son bilan - une fermeture d'onglet
     à cet instant (`keepalive`) aurait effacé ses chiffres. Nul, il n'y a
     rien à envoyer du tout. */
  const [exercices, setExercices] = useState<ExerciceSociete[] | null>(null);
  /* LA QUALIFICATION ET LES OBJECTIFS SE SAISISSENT ICI depuis que
     « Patrimoine professionnel » a quitté le bilan personnel. Seules les cases TOUCHÉES sont retenues : une relecture de la
     fiche du dirigeant ne les efface pas, et ce qu'on n'a pas touché reprend
     la version du serveur sans autre rebasage. */
  const [modifsLigne, setModifsLigne] = useState<Partial<SocieteAudit>>({});
  const [modifsGroupe, setModifsGroupe] = useState<Partial<AuditGroupe>>({});
  /* CE QUE LE SERVEUR PORTAIT À LA DERNIÈRE LECTURE, et ce qu'il y a à
     l'écran. Les deux servent à REBASER quand la fiche est relue sous les
     doigts du conseiller : une case touchée garde ce qu'on
     a tapé, une case intacte prend la version relue. En refs et non en état :
     les lire en dépendance d'effet ferait re-jouer la reprise à chaque
     frappe, donc ré-armer l'enregistrement et ne plus rien envoyer. */
  const baseExercices = useRef<ExerciceSociete[] | null>(null);
  const derniereLueDirigeant = useRef<FichePatrimoniale | null>(null);
  const exercicesRef = useRef<ExerciceSociete[] | null>(null);
  const baseDonnees = useRef<DonneesSociete | null>(null);
  const donneesRef = useRef<DonneesSociete | null>(null);
  /** Ce que la relecture portait de différent sur les cases qu'on avait
   *  tapées : le seul vrai conflit, montré plutôt que découvert plus tard. */
  const [ecrasesExercices, setEcrasesExercices] = useState<EcartExercice[]>([]);
  /* Assignées en EFFET, jamais en phase de rendu : une
     écriture de ref pendant le rendu est un effet de bord que le mode
     concurrent peut rejouer. Déclarés avant les effets qui les lisent. */
  useEffect(() => { exercicesRef.current = exercices; }, [exercices]);
  useEffect(() => { donneesRef.current = donnees; }, [donnees]);
  /* ENREGISTREMENT AUTOMATIQUE : les infos s'enregistrent sans bouton.
     Le mécanisme vit dans `useEnregistrementFiche` et se monte DEUX FOIS :
     la fiche de la société, et celle du dirigeant pour ses exercices. Deux
     documents, deux verrous optimistes, un seul mécanisme. */
  const { compteRendu, refus } = useCompteRendu();
  /* La correction de la RAISON SOCIALE. Elle ne passe PAS par
     l'enregistrement automatique de la fiche : le nom vit sur la ligne CRM
     de la morale, pas dans le JSONB du bilan, et le serveur l'écrit aussi
     sur la ligne d'audit du dirigeant. Un geste à part, donc, avec son
     propre état. */
  const qc = useQueryClient();
  const [edition, setEdition] = useState(false);
  const [nomSaisi, setNomSaisi] = useState("");
  const [renommage, setRenommage] = useState(false);
  /* La remise de la société au bilan de son dirigeant. */
  const [remise, setRemise] = useState(false);

  const fiche = useQuery({
    queryKey: ["fiche-societe", id],
    queryFn: () => lireFichePatrimoniale(id!),
    enabled: !!id,
    /* ON CHARGE UNE FOIS, mêmes options que la fiche client : un refetch en
       arrière-plan (retour d'onglet) rendait la
       fiche que le serveur sert, et l'effet ci-dessous resynchronisait
       l'état local dessus, par-dessus la saisie en cours. Un support
       ajouté disparaissait de l'écran au retour d'onglet. Le renommage
       invalide la clé explicitement, et c'est le seul moment où relire. */
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    // Un 404 ne se réessaie pas : trois
    // essais laissaient « Chargement » sept secondes avant « introuvable ».
    retry: (essais, e) => !(e instanceof ApiError && e.status === 404) && essais < 3,
  });

  /* LA CAPACITÉ D'ÉCRIRE LE DOSSIER, lue
     comme sur la fiche personne : sans elle, ni suppression, ni business
     potentiel, ni raison sociale à corriger, et les sections qui s'écrivent
     passent en lecture seule. Aucun enregistrement ne part non plus (un
     corps nul ne s'envoie pas) : le serveur refuserait en 403. Le signal
     est celui de CE dossier (`peut_ecrire`), `/moi` à défaut. */
  const ecritureDossier = useEcritureDossier(fiche.data?.peut_ecrire);
  const enregistrementSociete = useEnregistrementFiche(
    id, ecritureDossier ? donnees as unknown as Record<string, unknown> : null,
  );
  const { armer: armerSociete } = enregistrementSociete;

  /* La fiche du DIRIGEANT : son bloc 01 et la qualification du bloc 02 en
     lecture, ses exercices en SAISIE. On la lit plutôt
     que de la copier : « toute correction se fait sur la
     fiche PP et se répercute ici ». */
  const dirigeantId = fiche.data?.personne?.dirigeant_id ?? null;
  const ficheDirigeant = useQuery({
    queryKey: ["fiche-societe", id, "dirigeant", dirigeantId],
    queryFn: () => lireFichePatrimoniale(dirigeantId!),
    enabled: !!dirigeantId,
    /* MÊMES OPTIONS QUE LA FICHE DE LA SOCIÉTÉ depuis que les exercices s'y
       saisissent : un refetch d'arrière-plan (retour d'onglet) resynchronise
       l'état local, donc par-dessus une saisie en cours. Le rechargement
       explicite du bandeau de conflit est le seul moment où relire.
       `gcTime: 0` : rouvrir la société relit le dirigeant, jamais une copie
       d'il y a cinq minutes qui ferait croire la saisie perdue. */
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });

  /** La ligne d'audit dont cette société est née : le bloc 02 se lit là,
   *  ENTIER. Pas de double saisie : ce qui est rempli sur la fiche du
   *  dirigeant pré-remplit la fiche société. */

  const societeAudit = useMemo(() => {
    const origine = fiche.data?.personne?.societe_origine_id;
    const lignes = (ficheDirigeant.data?.donnees?.societes ?? []) as SocieteAudit[];
    const ligne = origine ? lignes.find((l) => l.id === origine) : undefined;
    return ligne ? { ...ligne, ...modifsLigne } : undefined;
  }, [fiche.data, ficheDirigeant.data, modifsLigne]);

  const auditGroupe = useMemo<AuditGroupe>(() => {
    const lue = (ficheDirigeant.data?.donnees ?? {}) as Partial<AuditGroupe>;
    return {
      lectureSituation: lue.lectureSituation ?? "",
      questionOuverteDirigeant: lue.questionOuverteDirigeant ?? "",
      objectifsEntreprise: reprendreObjectifs(lue.objectifsEntreprise),
      objectifsEntrepriseCommentaire: lue.objectifsEntrepriseCommentaire ?? "",
      fluxIntersocietes: lue.fluxIntersocietes ?? "",
      ...modifsGroupe,
    };
  }, [ficheDirigeant.data, modifsGroupe]);

  /** Qui détient celle-ci : la société du lien principal quand il est seul ;
   *  tous les liens, chacun avec sa part, quand il y en a plusieurs. Ne nommer
   *  que la société principale tairait la part détenue en direct que
   *  « Parties prenantes » affiche. */
  const nomDetenteur = useMemo(
    () => nomDesDetenteurs(societeAudit, (ficheDirigeant.data?.donnees?.societes ?? []) as SocieteAudit[]),
    [ficheDirigeant.data, societeAudit],
  );

  useEffect(() => {
    if (!fiche.data) return;
    const stockees = (fiche.data.donnees ?? {}) as Partial<DonneesSociete>;
    // Complétée des clés manquantes, et reprise : les supports de
    // trésorerie sans rien de saisi (ancienne grille) ne
    // s'affichent pas, `reprendreDonnees`.
    const servi = reprendreDonnees(stockees);
    /* RELUE, PAS RÉINITIALISÉE. Cet effet rejoue à chaque
       changement de `fiche.data`, et la fiche est invalidée par des gestes
       de l'écran lui-même (renommage de la raison sociale, désignation d'un
       signataire) : reposer la version du serveur telle quelle effaçait la
       saisie en cours, sans un envoi et sans un signal. Au premier chargement
       il n'y a rien à rebaser, la base est nulle. */
    const base = baseDonnees.current;
    const locale = donneesRef.current;
    const complet = base && locale ? rebaserDonnees(base, locale, servi) : servi;
    baseDonnees.current = servi;
    setDonnees(complet);
    /* Armé sur ce que le SERVEUR détient, pas sur la fusion : à l'ouverture
       les deux sont identiques et rien ne part (ouvrir une fiche ne doit
       jamais l'enregistrer) ; après une relecture, la fusion en diffère et
       c'est exactement ce qu'il reste à enregistrer. */
    armerSociete(
      servi as unknown as Record<string, unknown>, versionDeLaFiche(fiche.data),
    );
  }, [fiche.data, armerSociete]);

  /* ── LES EXERCICES, SUR LA FICHE DU DIRIGEANT ─────────────────────────
     Même mécanisme, autre personne, autre verrou. La lecture arme sans rien
     envoyer, exactement comme au-dessus. */
  const origineId = fiche.data?.personne?.societe_origine_id ?? null;
  const corpsDirigeant = useMemo(
    () => (exercices
      ? corpsDirigeantAvecExercices(
        ficheDirigeant.data, origineId, exercices, modifsLigne, modifsGroupe,
      )
      : null),
    [ficheDirigeant.data, origineId, exercices, modifsLigne, modifsGroupe],
  );
  /* SANS LES MIROIRS D'IDENTITÉ : cet écran ne
     montre nulle part l'état civil du dirigeant, il ne doit pas l'écrire.
     Sans ce drapeau, une frappe sur un chiffre d'affaires réappliquait le
     `personne1` lu à l'ouverture et annulait une correction de nom faite
     ailleurs entre-temps (PATCH lead, proposition OCR) - le verrou optimiste
     ne voit pas ce cas, il protège le document, pas la ligne CRM. */
  const enregistrementDirigeant = useEnregistrementFiche(
    dirigeantId, ecritureDossier ? corpsDirigeant : null, {
      miroirsIdentite: false,
      /* La fiche du dirigeant reste en cache : sans ça, y revenir montrerait
         l'ancienne ligne, et sa prochaine frappe l'enverrait par-dessus. */
      surEnregistre: (reponse) => {
        if (dirigeantId) qc.setQueryData(clesCrm.fichePatrimoniale(dirigeantId), reponse);
      },
    },
  );
  const { armer: armerDirigeant } = enregistrementDirigeant;
  const relireDirigeant = ficheDirigeant.refetch;

  const reprendreExercices = useCallback((lue: FichePatrimoniale) => {
    /* UNE FOIS PAR DOCUMENT LU. Le rechargement du bandeau applique la
       relecture lui-même, et l'effet ci-dessous la rejouerait sur le même
       objet : le second passage rebaserait la fusion sur elle-même et
       effacerait `ecrases` - l'écran cessait de dire ce que le serveur
       portait, au moment précis où il devait le dire. */
    if (derniereLueDirigeant.current === lue) return;
    derniereLueDirigeant.current = lue;
    const lignes = (lue.donnees?.societes ?? []) as SocieteAudit[];
    const servis = exercicesDe(
      origineId ? lignes.find((l) => l.id === origineId) : undefined,
    );
    /* MÊME REBASAGE QUE LA FICHE DE LA SOCIÉTÉ ci-dessus, et c'est ce qui
       fait du bouton « Recharger » autre chose qu'une perte : la saisie
       reste, les cases qu'on n'a pas touchées reprennent la version relue,
       et `ecrases` dit celles où le serveur portait autre chose. */
    const base = baseExercices.current;
    const locale = exercicesRef.current;
    const { exercices: complets, ecrases } = base && locale
      ? rebaserExercices(base, locale, servis)
      : { exercices: servis, ecrases: [] as EcartExercice[] };
    baseExercices.current = servis;
    setExercices(complets);
    setEcrasesExercices(ecrases);
    const corps = corpsDirigeantAvecExercices(lue, origineId, servis);
    if (corps) armerDirigeant(corps, versionDeLaFiche(lue));
  }, [origineId, armerDirigeant]);

  useEffect(() => {
    if (ficheDirigeant.data) reprendreExercices(ficheDirigeant.data);
  }, [ficheDirigeant.data, reprendreExercices]);

  /* LE RECHARGEMENT APRÈS UN CONFLIT. On ré-arme depuis ce que le serveur
     rend MAINTENANT, en GARDANT la saisie (`reprendreExercices` rebase) :
     c'est la demande du lot, « proposer de recharger sans perdre la saisie
     en cours ». Le geste est explicite parce qu'une relecture identique à
     la précédente (même objet en cache) ne rejouerait pas l'effet, et le
     bandeau resterait affiché sur un écran redevenu sain. */
  const rechargerExercices = useCallback(async () => {
    const { data } = await relireDirigeant();
    if (data) reprendreExercices(data);
  }, [relireDirigeant, reprendreExercices]);

  const poserExercice = useCallback(
    (rang: number, cle: keyof ExerciceSociete, valeur: string) =>
      setExercices((etat) => (etat ?? []).map(
        (e, r) => (r === rang ? { ...e, [cle]: valeur } : e),
      )),
    [],
  );

  const poser = <K extends keyof DonneesSociete>(cle: K, valeur: DonneesSociete[K]) =>
    setDonnees((etat) => ({ ...etat, [cle]: valeur }));

  /* L'ÉTAT DES DEUX ENREGISTREMENTS, sous un seul indicateur : l'écran dit
     qu'il enregistre, pas sur quelle fiche il écrit.
     ET LE PIRE DES DEUX GAGNE : sinon l'indicateur afficherait
     « Enregistré » (l'heure du plus récent des deux) pendant que l'autre
     serait en conflit ou en panne. Un indicateur qui ment est pire que pas
     d'indicateur : c'est lui qui dit au conseiller qu'il peut fermer. */
  const conflitEnregistrement =
    enregistrementSociete.conflit || enregistrementDirigeant.conflit;
  const panneEnregistrement =
    enregistrementSociete.enPanne || enregistrementDirigeant.enPanne;
  /* CE QUE L'ENREGISTREMENT AUTOMATIQUE N'A PAS PU FAIRE. Un toast ne
     suffit pas : la saisie continuerait de se remplir alors que plus rien
     ne part au serveur. Le hook expose le motif, la fiche l'écrit en tête,
     et il y reste tant que la panne dure. */
  const panneDite =
    enregistrementSociete.panneDite ?? enregistrementDirigeant.panneDite;
  const enregistrement = enregistrementSociete.enCours || enregistrementDirigeant.enCours;
  const enregistreLe = [
    enregistrementSociete.enregistreLe, enregistrementDirigeant.enregistreLe,
  ].filter((d): d is Date => d !== null).sort((a, b) => b.getTime() - a.getTime())[0]
    ?? null;

  /* Des <div> et non des <main> : la page
     se monte dans le <main> du gabarit, et deux <main> imbriqués brouillent
     la navigation des lecteurs d'écran. */
  if (fiche.isLoading) {
    // La forme de la fiche plutôt qu'une roue seule ; pas de
    // tuiles de synthèse sur une fiche société.
    return <SqueletteFiche tuiles={false} />;
  }
  /* INTROUVABLE SE DIT : une société d'un autre conseiller, inexistante ou
     un identifiant mal formé ne doit pas ouvrir une coquille éditable où la
     saisie se perdrait sans un mot. Même état que la fiche personne. */
  // `!fiche.data` : un rechargement en échec (après un renommage) ne
  // remplace pas la fiche déjà ouverte.
  if (fiche.isError && !fiche.data) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-24 text-center">
        <p className="text-sm text-muted-foreground">
          {fiche.error instanceof ApiError && fiche.error.status === 404
            ? "Société introuvable."
            : messageErreur(fiche.error, "Erreur lors du chargement de la fiche.")}
        </p>
        <Button variant="outline" size="sm" onClick={revenir}>{libelleRetour}</Button>
      </div>
    );
  }

  const personne = fiche.data?.personne;
  // En constante : la garde `personneId &&` du rendu vaut aussi dans les
  // rappels asynchrones qu'elle protège (une propriété ne s'y affine pas).
  const personneId = personne?.id;
  const dirigeant = ficheDirigeant.data?.personne;

  const renommer = async () => {
    const nom = nomSaisi.trim();
    /* Inchangé ou vidé : on referme sans écrire. Le serveur refuserait le
       vide (422) ; le dire par un toast d'erreur ferait passer un simple
       abandon pour une panne. */
    if (!nom || nom === personne?.nom) {
      setNomSaisi(personne?.nom ?? "");
      setEdition(false);
      return;
    }
    setRenommage(true);
    try {
      await renommerSociete(id!, nom);
      /* Les DEUX fiches sont périmées : celle de la société (son entête) et
         celle du dirigeant, dont la ligne d'audit porte le même nom et
         alimente la carte Qualification.
         NOMMÉES ET `exact`, plus le préfixe : le préfixe
         emporte tout ce qui commence par `["fiche-societe", id]`, y compris
         des clés que cet écran ne connaît pas, et une relecture qu'on n'a
         pas voulue tombe sur la saisie en cours. Les deux relectures ci-
         dessous, elles, sont voulues : ce sont les deux documents que le
         serveur vient de réécrire, et le rebasage garde la saisie. */
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["fiche-societe", id], exact: true }),
        qc.invalidateQueries({
          queryKey: ["fiche-societe", id, "dirigeant", dirigeantId], exact: true,
        }),
      ]);
      setEdition(false);
    } catch (e) {
      refus(e, "Le nom n'a pas pu être corrigé.");
    } finally {
      setRenommage(false);
    }
  };

  /* LA LIGNE D'AUDIT, LUE OU ABSENTE.
     Qualification, exercices et objectifs de l'entreprise y vivent ; sans
     elle, un seul état vide qui dit pourquoi et le geste (`SansLigneAudit`).
     Rien tant que la fiche du dirigeant se lit : l'état vide ne clignote pas
     avant la carte. */
  const ligneAudit: "lue" | "absente" | "illisible" | "en-attente" = societeAudit
    ? "lue"
    : !dirigeantId || ficheDirigeant.isSuccess ? "absente"
      : ficheDirigeant.isError ? "illisible" : "en-attente";
  const relireApresRemise = async () => {
    /* DANS CET ORDRE, sinon la reprise des exercices est oubliée : la fiche du
       dirigeant relue AVANT la société serait
       reprise sans ligne d'origine, puis jamais plus (même document), et
       rien de ce qui suit ne s'enregistrerait. */
    await qc.invalidateQueries({ queryKey: ["fiche-societe", id], exact: true });
    derniereLueDirigeant.current = null;
    await qc.invalidateQueries({
      queryKey: ["fiche-societe", id, "dirigeant", dirigeantId], exact: true,
    });
    // Sa propre fiche aussi : y revenir montrerait le bilan sans la ligne.
    if (dirigeantId) await qc.invalidateQueries({ queryKey: clesCrm.fichePatrimoniale(dirigeantId) });
  };
  const remettre = async () => {
    setRemise(true);
    try {
      await remettreLigneAudit(id!);
      await relireApresRemise();
    } catch (e) {
      // Remise faite ailleurs entre-temps : relire suffit.
      if (e instanceof ApiError && e.code === "societe_deja_rattachee") await relireApresRemise();
      else refus(e, "La société n'a pas pu être ajoutée au bilan du dirigeant.");
    } finally {
      setRemise(false);
    }
  };
  /* Le nom tel que les listes l'écrivent ; la saisie garde le brut. */
  const raisonSociale = personne?.nom ? nomComplet(null, personne.nom) : "Société";
  const sansLigneAudit = (titre: string, icone?: React.ReactNode) => (
    <SansLigneAudit
      titre={titre} icone={icone} dirigeant={dirigeant} peutEcrire={ecritureDossier}
      enCours={remise} surRemettre={() => void remettre()}
    />
  );
  /* La fiche du dirigeant illisible (hors périmètre, panne) : ni la carte ni
     un faux « pas de ligne » ; on le dit. */
  const ficheDirigeantIllisible = (titre: string) => (
    <SansLigneAudit
      titre={titre} dirigeant={undefined} illisible peutEcrire={false}
      enCours={false} surRemettre={() => {}}
    />
  );

  return (
    /* Plus de `max-w-5xl` : il fallait décaler la barre latérale pour voir
       tout le tableau. C'était le SEUL plafond de largeur de
       page de toute l'application - la fiche client, qui porte les mêmes
       tableaux, n'en a jamais eu - et il jetait deux cents pixels de large
       sur un écran d'ordinateur portable, exactement ce qui manquait au
       tableau des dettes. Un plafond de lecture se défend sur une colonne de
       texte, pas sur une grille de saisie à six colonnes.

       Plus de `p-6` propre non plus : le
       cadre de l'application porte déjà sa gouttière, et la fiche société
       se lisait rentrée de 24 px de chaque côté de la fiche personne. */
    <EcritureDuDossier.Provider value={ecritureDossier}>
    {/* Même grille que la fiche personne : le bandeau pleine largeur, puis le
        menu à gauche du contenu (`MenuFiche`). */}
    <div ref={fondreApresSquelette} className={GRILLE_FICHE}>
      <CompteRendu valeur={panneDite ? { ton: "refus", phrase: panneDite } : compteRendu} className="mb-3" />
      {/* L'EN-TÊTE DE LA FICHE PERSONNE :
          retour ; nom à gauche, gestes à droite sur la même ligne ; puis les
          fiches liées sous un filet, et la même marge avant le menu. Plus
          d'icône devant le nom : la fiche personne n'en a pas. Le nom suit la
          casse des listes (`nomComplet`), où la même société s'écrit en
          capitales.
          PAS DE « PRÉSENTATION CLIENT » ICI : ce mode est celui du
          bilan du foyer ; les onglets de cette fiche ne le connaissent pas,
          un bouton promettrait un masquage qui n'aurait pas lieu.
          LE BOUTON BUSINESS RESTE : seul chemin d'une société vers le pipe
          (elle naît hors pipe), là où la personne y entre par le pipe. */}
      <header className={BANDEAU_FICHE}>
        {/* Le retour, en clair au-dessus du titre ; repli sur un pas
            d'historique sans provenance. */}
        <Button
          variant="ghost"
          size="sm"
          onClick={revenir}
          aria-label={libelleRetour}
          className="-ml-2 mb-1 h-8 gap-1.5 text-xs text-muted-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          {libelleRetour}
        </Button>
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
          {/* Le nom d'abord, les actions passent dessous s'il ne tient pas
              (`lib/entete-fiche`). */}
          <div className={TITRE_ENTETE_FICHE}>
            {/* LA RAISON SOCIALE SE CORRIGE ICI, en place ; le serveur écrit les deux
                noms (ligne CRM et
                ligne d'audit du dirigeant). Passe à la ligne plutôt que
                d'être coupée. */}
            <h1 className="typo-page-title flex min-w-0 items-center gap-2 break-words">
              {!ecritureDossier ? (
                <span className="min-w-0 break-words">{raisonSociale}</span>
              ) : edition ? (
                <input
                  autoFocus
                  aria-label="Raison sociale"
                  value={nomSaisi}
                  disabled={renommage}
                  onChange={(e) => setNomSaisi(e.target.value)}
                  onBlur={renommer}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void renommer();
                    // Échap ABANDONNE : le `onBlur` qui suit ne doit pas
                    // enregistrer ce qu'on vient d'annuler.
                    if (e.key === "Escape") {
                      setNomSaisi(personne?.nom ?? "");
                      setEdition(false);
                    }
                  }}
                  className="min-w-0 flex-1 border-b border-border bg-transparent outline-none focus:border-accent"
                />
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setNomSaisi(personne?.nom ?? "");
                    setEdition(true);
                  }}
                  className="min-w-0 break-words text-left hover:underline"
                  title="Corriger la raison sociale"
                >
                  {raisonSociale}
                </button>
              )}
              {renommage && <Loader2 className="h-4 w-4 shrink-0 animate-spin" />}
            </h1>
          </div>
          <div className={ACTIONS_ENTETE_FICHE}>
            {/* L'INDICATEUR D'ABORD, comme sur la fiche personne. Les deux
                enregistrements (la société, et le dirigeant pour ses
                exercices) sous un seul indicateur, le pire des deux gagne ;
                muet au repos. */}
            <p
              className={`flex shrink-0 items-center gap-1.5 text-xs ${
                conflitEnregistrement || panneEnregistrement
                  ? "text-destructive" : "text-muted-foreground"
              }`}
            >
              {conflitEnregistrement ? (
                <>
                  <AlertTriangle className="h-3.5 w-3.5" />
                  Enregistrement interrompu : la fiche a changé ailleurs
                  {/* Le geste est ici, sur tous les onglets : la saisie est
                      gardée, seule la version change. */}
                  {enregistrementDirigeant.conflit && (
                    <button
                      type="button" className="underline underline-offset-2"
                      onClick={() => void rechargerExercices()}
                    >
                      Recharger
                    </button>
                  )}
                </>
              ) : panneEnregistrement ? (
                <><AlertTriangle className="h-3.5 w-3.5" />Enregistrement en échec</>
              ) : enregistrement ? (
                <><Loader2 className="h-3.5 w-3.5 animate-spin" />Enregistrement…</>
              ) : enregistreLe ? (
                <><Check className="h-3.5 w-3.5 text-[hsl(var(--marque-success))]" />Enregistré</>
              ) : null}
            </p>
            {/* La suppression dans le menu « … », avec la confirmation qui
                dit d'avance ce que le serveur fera. */}
            {personneId && ecritureDossier && (
              <MenuActionsFiche
                membres={[]}
                separerDepuis={null}
                suppressions={[{ personneId, libelle: "Supprimer la fiche", nom: personne.nom }]}
                surSupprimer={async () => {
                  try {
                    await supprimerSociete(personneId);
                    navigate(
                      dirigeant
                        ? `${cheminFiche(dirigeant.statut ?? "prospect", dirigeant.id ?? "")}${provenance}#bilan-patrimoine-pro`
                        : "/crm?tab=prospects",
                    );
                  } catch (e) {
                    refus(e, "La fiche n'a pas pu être supprimée.");
                  }
                }}
              />
            )}
          </div>
        </div>
        {/* LES FICHES LIÉES, comme la rangée des rattachements de la fiche
            personne : un bouton en haut pour retourner à la fiche du
            dirigeant, provenance comprise. Le filet est sous le bandeau
            (`BANDEAU_FICHE`) : sans dirigeant, la rangée vide ne
            prend plus de place. */}
        <div className="mt-4 flex flex-wrap items-center gap-3 empty:hidden">
          {dirigeant && (
            <Button
              variant="outline"
              size="sm"
              className="h-8 gap-1.5 text-xs"
              onClick={() => navigate(
                `${cheminFiche(dirigeant.statut ?? "prospect", dirigeant.id ?? "")}${provenance}#bilan-patrimoine-pro`,
              )}
            >
              <User className="h-3.5 w-3.5" />
              <span className="text-muted-foreground">Dirigeant</span>
              <span className="font-medium">
                {nomComplet(dirigeant.prenom, dirigeant.nom)}
              </span>
            </Button>
          )}
        </div>
      </header>

      {/* Même mise en page à deux colonnes que la fiche client (`MenuFiche`) :
          le menu latéral et le sélecteur sous `lg` disent la même
          chose, ils viennent du même composant. */}
      <div className={RANGEE_FICHE}>
        {/* LE MENU RESTE À L'ÉCRAN, comme sur la fiche personne, et ENTIER :
            `MenuFiche`
            porte sa colonne et son collage. */}
        <MenuFiche
          sections={sectionsSociete}
          active={sectionActive}
          // PAS `onChange={setSectionActive}` : un `Dispatch<SetStateAction<T>>`
          // passé tel quel casse l'inférence générique de `T extends string`
          // dans `MenuFiche` (`T` retombe sur `string`), et `tsc -b` sort en
          // TS2322. Piège consigné ici pour ne pas y retomber.
          onChange={(section) => allerASection(section)}
        />
        {/* L'écart sous le bandeau vient de `BANDEAU_FICHE`, comme la fiche personne. */}
        <div ref={contenuRef} className="flex-1 min-w-0 space-y-5 lg:col-start-2">
          {/* MÊME ONGLET QUE LA FICHE PHYSIQUE : la carte « Connaissance
              client » n'y est plus, elle doublait le commentaire de chaque
              rendez-vous. `connaissanceClient` reste dans le bilan, non
              affiché. */}
          {sectionActive === "rendez-vous" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
              {/* Pas de bouton « Débrief », sur aucune des deux fiches :
                  chaque rendez-vous porte son « Ajouter un compte rendu »,
                  qui écrit au même endroit. */}
              <RendezVousSection
                personneId={id!}
                conseillerId={fiche.data?.personne?.conseiller_id ?? null}
              />
            </fieldset>
          )}
          {sectionActive === "journal" && <JournalSection personneId={id!} />}
          {sectionActive === "societe-identite" && (
            <>
              {/* L'identité et la qualification de la société. L'analyse
                  d'un rendez-vous de société a son propre extracteur : ce
                  qu'elle n'a pas pu écrire (champ déjà saisi, parole
                  incertaine) s'arbitre ICI, dans l'onglet où le champ se
                  corrige. Le bandeau ne rend rien quand il n'a rien. */}
              <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
                <BandeauPropositions personneId={id!} section="societe-identite" morale />
                {ligneAudit === "lue" && (
                  <CarteQualification
                    societeAudit={societeAudit} nomDetenteur={nomDetenteur}
                    poser={(cle, valeur) => setModifsLigne((m) => ({ ...m, [cle]: valeur }))}
                  />
                )}
                {ligneAudit === "absente"
                  && sansLigneAudit("Qualification", <Building2 className="h-4 w-4 text-accent" />)}
                {ligneAudit === "illisible" && ficheDirigeantIllisible("Qualification")}
                <IdentiteFiscalite donnees={donnees} poser={poser} />
              </fieldset>
            </>
          )}
          {sectionActive === "societe-bilan" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
              <BandeauPropositions personneId={id!} section="societe-bilan" morale />
              {/* Les exercices ne se saisissent que s'il y a une ligne
                  d'audit où les ranger. Sans elle, l'onglet était une page
                  vide : l'état vide dit pourquoi et le geste. */}
              {ligneAudit === "absente" && sansLigneAudit("Exercices")}
              {ligneAudit === "illisible" && ficheDirigeantIllisible("Exercices")}
              <BilanEntreprise
                partie="situation"
                donnees={donnees}
                poser={poser}
                exercices={societeAudit && exercices ? {
                  valeurs: exercices,
                  poser: poserExercice,
                  conflit: enregistrementDirigeant.conflit,
                  recharger: () => void rechargerExercices(),
                  ecrases: ecrasesExercices,
                } : undefined}
              />
            </fieldset>
          )}
          {/* LES ACTIFS ET LES PASSIFS, chacun son onglet :
              la trésorerie est l'actif de la société, les dettes son passif. */}
          {sectionActive === "societe-actifs" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
              <BandeauPropositions personneId={id!} section="societe-actifs" morale />
              {/* Les exercices ne s'y affichent pas, mais le matelas de sécurité du
                  dernier exercice clos éclaire l'excédent à réorienter. */}
              <BilanEntreprise
                partie="actifs"
                donnees={donnees}
                poser={poser}
                exercices={societeAudit && exercices ? {
                  valeurs: exercices,
                  poser: poserExercice,
                  conflit: enregistrementDirigeant.conflit,
                  recharger: () => void rechargerExercices(),
                  ecrases: ecrasesExercices,
                } : undefined}
              />
            </fieldset>
          )}
          {sectionActive === "societe-passifs" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
              <BandeauPropositions personneId={id!} section="societe-passifs" morale />
              <BilanEntreprise partie="passifs" donnees={donnees} poser={poser} />
            </fieldset>
          )}
          {sectionActive === "societe-objectifs" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0 space-y-5">
              <BandeauPropositions personneId={id!} section="societe-objectifs" morale />
              <ObjectifsOperation donnees={donnees} poser={poser} />
              {/* Seulement si une ligne d'audit existe où les ranger ; sinon
                  l'état vide, DANS sa carte (et non sous la carte
                  voisine). */}
              {ligneAudit === "lue" && (
                <ObjectifsEntreprise
                  valeurs={auditGroupe}
                  poser={(cle, valeur) => setModifsGroupe((m) => ({ ...m, [cle]: valeur }))}
                />
              )}
              {ligneAudit === "absente" && sansLigneAudit("Projets de l'entreprise")}
              {ligneAudit === "illisible" && ficheDirigeantIllisible("Projets de l'entreprise")}
            </fieldset>
          )}
          {/* DANS SON ONGLET, juste après les objectifs de l'opération. */}
          {sectionActive === "societe-beneficiaires" && (
            <>
              {/* Un bénéficiaire entendu en rendez-vous ne devient JAMAIS
                  une fiche tout seul : il arrive ici en proposition, et
                  « Créer la fiche » fait naître la personne et sa liaison. */}
              <BandeauPropositions
                personneId={id!} section="societe-beneficiaires" morale
              />
              {/* LES PARTIES PRENANTES : le dirigeant,
                  puis les bénéficiaires effectifs. */}
              {/* Rien tant que le dirigeant se lit : pas de faux « aucun
                  dirigeant » avant sa carte. */}
              <CarteDirigeant
                dirigeant={dirigeant} provenance={provenance}
                enLecture={!!dirigeantId && !ficheDirigeant.isSuccess}
              />
              <BeneficiairesEffectifs
                societeId={id!}
                provenance={provenance}
                dirigeant={dirigeant}
                signataireId={personne?.signataire_id ?? null}
              />
            </>
          )}
          {sectionActive === "conformite-client" && (
            <>
              {/* Les propositions à arbitrer de la section, au-dessus. */}
              <BandeauPropositions personneId={id!} section="questionnaires" morale />
              <BandeauPropositionsPieces personneId={id!} section="questionnaires" />
              {/* Le même onglet que sur la fiche physique : la carte
                  Documents (sans bilan, une société n'en a pas). */}
              <div className="space-y-5">
                <DossierReglementaireSection
                  personneId={id!}
                  nomPersonne={personne?.nom}
                  allerAuDER={() => allerASection("der-document")}
                  morale
                />
              </div>
            </>
          )}
          {/* ═══ L'ATELIER DU DER, POUR UNE SOCIÉTÉ AUSSI ═══
              Même patron que la fiche personne physique : sa matière vient
              de la fiche du CABINET, jamais de celle de la personne, donc
              rien ne distingue une morale ici. */}
          {sectionActive === "der-document" && (
            <AtelierDER
              personneId={id!}
              onRetour={() => allerASection("conformite-client")}
            />
          )}
          {sectionActive === "lien-depot" && (
            <fieldset disabled={!ecritureDossier} className="min-w-0">
            <LienDepotSection
              personneId={id!}
              visitePrecedente={visitePrecedente}
              // Les pièces vivent dans le Drive, pas dans le dossier
              // réglementaire : même règle que la fiche personne physique.
              onVoirDossier={() => allerASection("drive")}
            />
            </fieldset>
          )}
          {sectionActive === "drive" && (
            <DriveDocumentsSection
              personneId={id!}
              /* L'ARGUMENT EST IGNORÉ, ET C'EST VOULU. `SectionBilan` est le
                 vocabulaire de la personne PHYSIQUE (`etat-civil`,
                 `patrimoine`, `revenus-charges`) : une morale n'en a aucun,
                 sa saisie tient dans un seul écran. Toute proposition issue
                 d'une pièce déposée atterrit donc sur « Identité &
                 fiscalité », le seul écran qui porte ses champs d'identité.
                 Ce n'est pas un contournement du passe-plat mais son
                 cas dégénéré : une fiche à une seule section de saisie. */
              allerALaSection={() => allerASection("societe-identite")}
            />
          )}
        </div>
      </div>
    </div>
    </EcritureDuDossier.Provider>
  );
}
