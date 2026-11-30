/**
 * Réglages personnels de l'utilisateur connecté : mot de passe, compte de
 * signature électronique (Yousign), clé Mistral et consommation de l'IA,
 * boîte d'envoi Gmail (connexion Google), signature et modèles de mails. L'onglet « Cabinet » porte les réglages qui
 * engagent le cabinet entier (seuils LCB-FT, hypothèses du bilan).
 *
 * L'ONGLET VIT DANS L'URL (`?section=`), la rubrique aussi (`?rubrique=`). Le
 * retour d'OAuth Google dépose l'utilisateur sur `/reglages?google=<motif>` :
 * sans cela il retomberait sur l'onglet Compte, et la carte qui doit lire le
 * motif ne serait même pas montée.
 */
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Loader2, Mail, Settings } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Label } from "@/components/ui/label";
import { ConfirmationGeste } from "@/components/commun/ConfirmationGeste";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { GuideConnexionGoogle } from "@/components/reglages/GuideConnexionGoogle";
import { CartesMailsRdv } from "@/components/reglages/CartesMailsRdv";
import { CarteCompteYousign } from "@/components/reglages/CarteCompteYousign";
import { RailReglages, type EntreeRail } from "@/components/reglages/RailReglages";
import { CarteSeuilsLcbft } from "@/components/reglages/CarteSeuilsLcbft";
import { CarteParametresBilan, CarteParametresPlateforme } from "@/components/reglages/CarteParametresBilan";
import { BoutonDeconnexion, CarteMotDePasse } from "@/components/reglages/CarteCompte";
import { CarteCleMistral } from "@/components/reglages/CarteCleMistral";
import { CarteConsommationMistral } from "@/components/reglages/CarteConsommationMistral";
import { ApiError } from "@/lib/api";
import { demarrerConnexionGoogle } from "@/lib/api-reglages";
import { messageErreur } from "@/lib/erreurs";
import { useEstAdminGroupe, useMoi } from "@/hooks/useMoi";
import {
  useActiverEnvoisGoogle, useCouperEnvoisGoogle, useDeconnecterBoiteGoogle,
  useStatutBoiteGoogle,
} from "@/hooks/useReglages";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";

/** Résultat du retour OAuth : le callback back redépose le CGP sur
 *  /reglages?google=<motif>, en navigation. */
const MESSAGES_RETOUR_GOOGLE: Record<string, { ok: boolean; message: string }> = {
  ok: { ok: true, message: "Compte Google connecté." },
  refus: { ok: false, message: "Autorisation refusée par Google : le compte n'a pas été connecté." },
  invalide: { ok: false, message: "Le lien de connexion a expiré : relancez la connexion." },
  erreur: { ok: false, message: "La connexion à Google a échoué : réessayez." },
  autre_adresse: {
    ok: false,
    message:
      "Boîte Google refusée : son adresse est différente de celle de votre compte. Connectez la boîte de l'adresse avec laquelle vous vous connectez à l'application.",
  },
};

const SECTIONS = ["compte", "mails", "cabinet"] as const;
type Section = (typeof SECTIONS)[number];

/** Une entrée par carte existante, ordre de lecture. */
const ID_HYPOTHESES_PLATEFORME = "hypotheses-plateforme";

const RUBRIQUES: Record<Section, { titre: string; entrees: EntreeRail[] }> = {
  compte: {
    titre: "Mon compte",
    entrees: [
      { id: "mot-de-passe", libelle: "Mot de passe" },
      { id: "signature-electronique", libelle: "Signature électronique" },
      /* La clé Mistral (administrateur et titulaire d'un cabinet) et la
         consommation de l'IA (tout utilisateur, sur son périmètre). */
      { id: "cles-api", libelle: "Clés API" },
    ],
  },
  mails: {
    titre: "Mes e-mails",
    entrees: [
      { id: "boite-gmail", libelle: "Boîte d'envoi Gmail" },
      { id: "signature", libelle: "Signature" },
      { id: "modeles", libelle: "Modèles de mails" },
    ],
  },
  cabinet: {
    titre: "Le cabinet",
    entrees: [
      { id: "seuils-lcbft", libelle: "Seuils LCB-FT" },
      { id: "hypotheses-bilan", libelle: "Hypothèses du bilan" },
      /* Administrateur du groupe seul : le rail la retire pour les autres. */
      { id: ID_HYPOTHESES_PLATEFORME, libelle: "Hypothèses, tous les cabinets" },
    ],
  },
};

/** La rubrique qu'une URL demande, dans l'onglet donné : celle qu'elle nomme
 *  si l'onglet la connaît, sinon la première (même repli qu'un rail qui
 *  n'aurait jamais vu cet id - lien cassé, ancien favori). */
function rubriqueDemandee(section: Section, params: URLSearchParams): string {
  const entrees = RUBRIQUES[section].entrees;
  const demandee = params.get("rubrique");
  return entrees.some((e) => e.id === demandee) ? (demandee as string) : entrees[0].id;
}

/**
 * La boîte d'envoi : UNE LIGNE, pas une carte de formulaire.
 *
 * Son état tient en trois choses (connectée ou non, quelle adresse, envois
 * ouverts ou coupés) et ses deux gestes sont des bascules. Empilées, elles
 * faisaient 180 px de haut en face d'une colonne deux fois plus longue ;
 * alignées, elles tiennent sur une rangée pleine largeur au-dessus des deux
 * cartes qu'elles commandent.
 */
function LigneBoiteGmail() {
  const statutQ = useStatutBoiteGoogle();
  const deconnecterM = useDeconnecterBoiteGoogle();
  const activerM = useActiverEnvoisGoogle();
  const couperM = useCouperEnvoisGoogle();
  const [searchParams, setSearchParams] = useSearchParams();
  const [lancement, setLancement] = useState(false);
  const { compteRendu, fait } = useCompteRendu();
  const [erreur, setErreur] = useState<string | null>(null);
  const [confirmerCoupure, setConfirmerCoupure] = useState(false);

  /* Retour du parcours OAuth, puis l'URL se nettoie (le motif ne doit pas
     rejouer à chaque re-rendu ni survivre à un partage de lien).

     LE MOTIF S'ÉCRIT DANS LA CARTE, pas en toast (aucun Toaster n'est
     monté) : sinon le conseiller reviendrait de chez Google sans savoir si
     la connexion a abouti. Un ÉCHEC prend la place de
     l'erreur, un succès celle du compte rendu : la carte montre déjà la
     boîte connectée, mais elle ne dit pas d'où vient ce changement. */
  const motifRetour = searchParams.get("google");
  useEffect(() => {
    if (!motifRetour) return;
    const retour = MESSAGES_RETOUR_GOOGLE[motifRetour] ?? MESSAGES_RETOUR_GOOGLE.erreur;
    if (retour.ok) fait(retour.message);
    else setErreur(retour.message);
    const suivants = new URLSearchParams(searchParams);
    suivants.delete("google");
    setSearchParams(suivants, { replace: true });
  }, [motifRetour, searchParams, setSearchParams, fait]);

  const connecter = async () => {
    setErreur(null);
    setLancement(true);
    try {
      const { url_autorisation } = await demarrerConnexionGoogle();
      window.location.assign(url_autorisation);
      // Pas de setLancement(false) : la page part chez Google.
    } catch (e) {
      setLancement(false);
      setErreur(messageErreur(e, "Impossible de démarrer la connexion Google."));
    }
  };

  const deconnecter = async () => {
    setErreur(null);
    try {
      await deconnecterM.mutateAsync();
    } catch (e) {
      setErreur(messageErreur(e, "La déconnexion a échoué."));
    }
  };

  const activer = async () => {
    setErreur(null);
    try {
      await activerM.mutateAsync();
    } catch (e) {
      setErreur(messageErreur(e, "L'activation des envois a échoué."));
    }
  };

  const couper = async () => {
    setErreur(null);
    try {
      await couperM.mutateAsync();
    } catch (e) {
      setErreur(messageErreur(e, "La désactivation des envois a échoué."));
    }
  };

  // Installation sans identifiants Google (statut 200, configuree: false) :
  // message d'information et PAS de bouton :
  // cliquer ne mènerait qu'à une erreur rouge. Le 503 du même code reste
  // couvert en repli si un vieux back répond encore l'ancienne forme.
  const nonConfigure =
    (statutQ.data && !statutQ.data.configuree) ||
    (statutQ.error instanceof ApiError && statutQ.error.code === "google_non_configure");

  // Le guide n'accompagne que le bouton de connexion : une fois la boîte
  // connectée il n'a plus rien à expliquer, et sans identifiants posés la
  // connexion n'est pas ouverte du tout.
  const guideVisible =
    !statutQ.isLoading && !nonConfigure && !statutQ.isError && !statutQ.data?.connectee;

  return (
    <>
      <Card>
        <CardContent className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4">
          <div className="flex min-w-0 items-center gap-2">
            <Mail className="h-4 w-4 shrink-0 text-accent" />
            <CardTitle className="typo-card-title">Envoi d'emails Gmail</CardTitle>
          </div>
          {statutQ.isLoading ? (
            // Un état nommé, pas un spinner muet.
            <div role="status">
              <span className="sr-only">Chargement de la boîte d'envoi…</span>
              <Skeleton className="h-5 w-48" />
            </div>
          ) : nonConfigure ? (
            <p className="text-sm text-muted-foreground">
              L'envoi n'est pas configuré sur cette installation.
            </p>
          ) : statutQ.isError ? (
            <div className="flex items-center gap-3">
              <p className="text-sm text-destructive">
                {messageErreur(statutQ.error, "L'état du compte Google n'a pas pu être chargé.")}
              </p>
              <Button variant="outline" size="sm" onClick={() => void statutQ.refetch()}>
                Réessayer
              </Button>
            </div>
          ) : statutQ.data?.connectee ? (
            // `ml-auto` sur le groupe de droite : l'adresse reste contre le
            // titre, les deux gestes se rangent au bord de la carte.
            <>
              {statutQ.data.adresse && (
                <span className="truncate font-mono text-sm text-muted-foreground">
                  {statutQ.data.adresse}
                </span>
              )}
              {/* Google Drive : le CGP sait si l'accès est autorisé, et s'il
                  doit reconnecter. Rien quand le serveur ne sait pas. */}
              {statutQ.data.drive_autorise != null && (
                <span
                  data-testid="badge-drive"
                  className={`marque-badge ${statutQ.data.drive_autorise ? "marque-badge-success" : "marque-badge-warning"}`}
                >
                  {statutQ.data.drive_autorise ? "Google Drive autorisé" : "Google Drive à autoriser"}
                </span>
              )}
              <div className="ml-auto flex items-center gap-3">
                <Label htmlFor="envois-google" className="text-sm">
                  Envois programmés
                </Label>
                <span
                  className={`marque-badge ${
                    statutQ.data.envois_actifs
                      ? "marque-badge-success"
                      : "marque-badge-warning"
                  }`}
                >
                  {statutQ.data.envois_actifs ? "Activé" : "Désactivé"}
                </span>
                {/* Activer part au clic ; COUPER se confirme : ce
                    geste arrête tous les mails programmés du conseiller, et
                    rien ne le rappelle ensuite à l'écran que ce badge. */}
                <Switch
                  id="envois-google"
                  checked={statutQ.data.envois_actifs}
                  onCheckedChange={(coche) => {
                    if (coche) void activer();
                    else setConfirmerCoupure(true);
                  }}
                  disabled={activerM.isPending || couperM.isPending}
                  aria-label="Envoi des emails programmés"
                  className="data-[state=checked]:bg-[hsl(var(--marque-success))]"
                />
                <AlertDialog open={confirmerCoupure} onOpenChange={setConfirmerCoupure}>
                  <AlertDialogContent aria-describedby={undefined}>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Couper les envois programmés ?</AlertDialogTitle>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Annuler</AlertDialogCancel>
                      <AlertDialogAction onClick={() => void couper()}>Couper</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
                <ConfirmationGeste
                  titre="Déconnecter la boîte Gmail ?"
                  description="Plus aucun mail ne part de cette boîte."
                  action="Déconnecter"
                  onConfirmer={() => void deconnecter()}
                >
                  <Button
                    variant="outline" size="sm"
                    disabled={deconnecterM.isPending}
                  >
                    {deconnecterM.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Déconnecter"}
                  </Button>
                </ConfirmationGeste>
              </div>
            </>
          ) : (
            <Button size="sm" className="ml-auto" onClick={() => void connecter()} disabled={lancement}>
              {lancement ? <Loader2 className="h-4 w-4 animate-spin" /> : "Connecter"}
            </Button>
          )}
          {statutQ.data?.connectee && statutQ.data.drive_autorise === false && (
            <p className="flex w-full flex-wrap items-center gap-3 text-sm text-muted-foreground" data-testid="drive-a-reconnecter">
              <span>
                Reconnectez votre compte Google en cochant Google Drive : d'ici là, les supports R1 et R2 se
                téléchargent en PowerPoint au lieu d'être créés en Google Slides.
              </span>
              <Button variant="outline" size="sm" onClick={() => void connecter()} disabled={lancement}>
                {lancement ? <Loader2 className="h-4 w-4 animate-spin" /> : "Reconnecter"}
              </Button>
            </p>
          )}
          {erreur && <p className="w-full text-sm text-destructive">{erreur}</p>}
          <CompteRendu valeur={compteRendu} className="w-full" />
        </CardContent>
      </Card>
      {guideVisible && <GuideConnexionGoogle />}
    </>
  );
}

/** L'onglet qu'une URL demande : `?section=` s'il est connu, l'onglet Mails
 *  au retour d'un parcours Google (c'est là que vit la boîte d'envoi qui lit
 *  le motif), le Compte à défaut. */
function sectionDemandee(params: URLSearchParams): Section {
  const demandee = params.get("section");
  if (SECTIONS.includes(demandee as Section)) return demandee as Section;
  return params.get("google") ? "mails" : "compte";
}

export default function Reglages() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { estAdmin } = useEstAdminGroupe();
  /* Le droit de régler la clé Mistral, servi par `/moi` : la carte attend
     de le connaître. Champ absent (back pas encore à jour) : la carte se
     montre et se tait d'elle-même sur un 403. */
  const moiQ = useMoi();
  const peutReglerIa = moiQ.data !== undefined && moiQ.data.peut_regler_ia !== false;

  /* L'ONGLET COURANT EST UN ÉTAT, l'URL n'est qu'une façon d'y entrer.
     Le déduire de l'URL à chaque rendu paraît plus simple et ne l'est
     pas : la boîte Gmail EFFACE `?google=ok` dès qu'elle a lu le motif, et
     l'onglet Mails se serait refermé sous le conseiller au retour de Google,
     emportant avec lui le message qu'il venait d'ouvrir. */
  const [section, setSection] = useState<Section>(() =>
    sectionDemandee(searchParams),
  );

  /* Une URL qui NOMME un onglet le gagne, même en cours de route (lien
     partagé, palette de commandes, retour arrière). Une URL muette ne
     referme rien : c'est ce qui distingue ce cas du nettoyage ci-dessus. */
  const sectionUrl = searchParams.get("section");
  useEffect(() => {
    if (SECTIONS.includes(sectionUrl as Section)) setSection(sectionUrl as Section);
  }, [sectionUrl]);

  /* La rubrique, MÊME PATRON que l'onglet ci-dessus : un état, une URL qui
     en nomme une connue LA GAGNE en cours de route (effet ci-dessous), une
     URL muette ou une rubrique d'un autre onglet ne referme rien. Changer
     d'onglet remet la première rubrique du nouvel onglet (`changerSection`) :
     sans ça, un id qui n'existe pas dans l'onglet visé viderait la colonne
     de droite. */
  const [rubrique, setRubrique] = useState<string>(() =>
    rubriqueDemandee(section, searchParams),
  );

  const rubriqueUrl = searchParams.get("rubrique");
  useEffect(() => {
    if (RUBRIQUES[section].entrees.some((e) => e.id === rubriqueUrl)) {
      setRubrique(rubriqueUrl as string);
    }
  }, [rubriqueUrl, section]);

  const changerSection = (valeur: string) => {
    const nouvelleSection = valeur as Section;
    const premiereRubrique = RUBRIQUES[nouvelleSection].entrees[0].id;
    setSection(nouvelleSection);
    setRubrique(premiereRubrique);
    const suivants = new URLSearchParams(searchParams);
    suivants.set("section", valeur);
    suivants.set("rubrique", premiereRubrique);
    setSearchParams(suivants, { replace: true });
  };

  const changerRubrique = (id: string) => {
    setRubrique(id);
    const suivants = new URLSearchParams(searchParams);
    suivants.set("section", section);
    suivants.set("rubrique", id);
    setSearchParams(suivants, { replace: true });
  };

  /* CE QUI S'AFFICHE, PAS FORCÉMENT `rubrique`. Une navigation interne qui
     ne nomme QUE la section (un lien
     `?section=mails` sans `?rubrique=`, par exemple depuis un autre écran)
     change `section` via l'effet ci-dessus, mais l'effet sur `rubrique` ne
     retombe sur la première entrée QUE si l'URL nomme une rubrique connue de
     la section courante - une URL muette ne touche à rien. `rubrique` reste
     alors celui de l'ANCIEN onglet (ex. `cles-api`, qui n'existe pas dans
     Mails) : le rail n'a plus d'entrée active et la colonne de droite est
     vide. `courante` est dérivée à chaque rendu, jamais stockée : si
     `rubrique` n'appartient pas à l'onglet affiché, la première entrée de cet
     onglet la remplace, à l'affichage seulement. */
  /* Les rubriques réservées à l'administrateur du groupe ne comptent que pour
     lui : un lien vers l'une d'elles, ouvert par un autre rôle, retombe sur la
     première entrée visible au lieu d'une colonne vide. */
  const reservees = [ID_HYPOTHESES_PLATEFORME];
  const visibles = RUBRIQUES[section].entrees.filter((e) => estAdmin || !reservees.includes(e.id));
  const courante = visibles.some((e) => e.id === rubrique) ? rubrique : visibles[0].id;

  return (
    <div className="w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent/10">
            <Settings className="h-5 w-5 text-accent" />
          </div>
          <h1 className="typo-page-title">Réglages</h1>
        </div>
        <BoutonDeconnexion />
      </div>

      <Tabs value={section} onValueChange={changerSection} className="space-y-4">
        <TabsList>
          <TabsTrigger value="compte">Compte</TabsTrigger>
          <TabsTrigger value="mails">Mails</TabsTrigger>
          <TabsTrigger value="cabinet">Cabinet</TabsTrigger>
        </TabsList>

        {/* Chaque onglet : le rail à gauche, la rubrique courante seule à
            droite. */}
        <TabsContent value="compte">
          <div className="grid items-start gap-6 lg:grid-cols-[232px_minmax(0,1fr)]">
            <RailReglages
              titre={RUBRIQUES.compte.titre}
              entrees={RUBRIQUES.compte.entrees}
              courante={courante}
              onChoisir={changerRubrique}
            />
            <div className="min-w-0">
              {courante === "mot-de-passe" && <CarteMotDePasse />}
              {/* Compte Yousign du CABINET : visible de tout membre, modifiable par le
                  titulaire seul ; la carte le dit elle-même. */}
              {courante === "signature-electronique" && <CarteCompteYousign />}
              {courante === "cles-api" && (
                <div className="space-y-6">
                  {peutReglerIa && <CarteCleMistral />}
                  <CarteConsommationMistral />
                </div>
              )}
            </div>
          </div>
        </TabsContent>

        <TabsContent value="mails">
          <div className="grid items-start gap-6 lg:grid-cols-[232px_minmax(0,1fr)]">
            <RailReglages
              titre={RUBRIQUES.mails.titre}
              entrees={RUBRIQUES.mails.entrees}
              courante={courante}
              onChoisir={changerRubrique}
            />
            <div className="min-w-0">
              {courante === "boite-gmail" && <LigneBoiteGmail />}
              {courante === "signature" && <CartesMailsRdv rubrique="signature" />}
              {courante === "modeles" && <CartesMailsRdv rubrique="modeles" />}
            </div>
          </div>
        </TabsContent>

        {/* Cabinet : LA SEULE SECTION QUI NE SOIT PAS PERSONNELLE. Tout le
            reste de cet écran règle l'utilisateur connecté ; ces cartes
            engagent le cabinet entier, et chacune le dit par sa marque. */}
        <TabsContent value="cabinet">
          <div className="grid items-start gap-6 lg:grid-cols-[232px_minmax(0,1fr)]">
            <RailReglages
              titre={RUBRIQUES.cabinet.titre}
              entrees={estAdmin
                ? RUBRIQUES.cabinet.entrees
                : RUBRIQUES.cabinet.entrees.filter((e) => e.id !== ID_HYPOTHESES_PLATEFORME)}
              courante={courante}
              onChoisir={changerRubrique}
            />
            <div className="min-w-0">
              {courante === "seuils-lcbft" && <CarteSeuilsLcbft />}
              {courante === "hypotheses-bilan" && <CarteParametresBilan />}
              {courante === ID_HYPOTHESES_PLATEFORME && estAdmin && <CarteParametresPlateforme />}
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
