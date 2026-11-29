/**
 * Le foyer, dans la carte « Situation familiale » de la fiche.
 *
 * On peut désigner comme conjoint une personne QUI EXISTE DÉJÀ dans la base,
 * prospect ou client, et l'association des deux fait un foyer.
 *
 * Le conjoint qui n'est PAS dans la base se crée d'ici, et rien n'oblige à en
 * créer un (un client peut se dire marié sans que le conjoint soit suivi). D'où
 * les trois états que cette carte doit rendre lisibles :
 *
 * 1. marié sans conjoint au CRM : aucun foyer, c'est un choix valide (la
 *    cellule de l'union le montre, sans « Conjoint non enregistré » en
 *    double) ;
 * 2. conjoint rattaché depuis un contact existant ;
 * 3. conjoint créé depuis la saisie de l'union (nom, prénom, date de
 *    naissance), sans second formulaire.
 *
 * CE QUE ÇA FAIT, ET CE QUE ÇA NE FAIT PAS. Le rattachement pose le même
 * `foyer_id` sur les deux personnes : elles comptent pour un seul foyer
 * dans la Base client, et chaque fiche montre l'autre. Il ne FUSIONNE
 * rien : chacune garde sa fiche patrimoniale et son conseiller. Fusionner deux
 * patrimoines serait une décision produit à part entière (quel patrimoine fait
 * foi ? que devient un double comptage ?), elle n'est pas prise ici.
 *
 * Le conjoint saisi dans la fiche (`personne2`) est du texte ; c'est de lui que
 * naît la fiche du conjoint, qui fait foi ensuite.
 *
 * Le rattachement est MANUEL, jamais déduit d'un nom ou d'une adresse : le
 * critère automatique est une question ouverte.
 */
import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Home, Loader2, Scale, Search, UserPlus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import type { MembreFoyer } from "@/lib/api-base-client";
import {
  choisirBilanFoyer, creerConjointFoyer, detacherFoyer, rattacherFoyer,
} from "@/lib/api-base-client";
import { rechercherCrm } from "@/lib/api";
import { cheminFiche } from "@/lib/chemins";
import { deNom, nomComplet } from "@/lib/noms";
import { useFoyer, useInvaliderFoyer } from "@/hooks/useFoyer";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { useModePresentation } from "@/components/commun/ModePresentation";

/** Deux caractères avant d'interroger : une lettre seule ramènerait la
 *  moitié de la base pour rien. */
const LONGUEUR_MIN_RECHERCHE = 2;

const LIBELLE_STATUT: Record<string, string> = {
  lead: "Lead",
  prospect: "Prospect",
  client: "Client",
};

type Mode = "repos" | "recherche";

/** Le conjoint tel que l'union le saisit dans la
 *  fiche (la cellule « Conjoint » et l'onglet de la seconde personne). */
export type ConjointSaisi = {
  civilite: string; nom: string; prenom: string; dateNaissance: string;
  email: string; telephone: string;
};

export function FoyerSituationFamiliale({
  personneId,
  conjoint = null,
  conjointEnOnglet = false,
}: {
  personneId: string;
  /** Sur l'écran du foyer, le
   *  conjoint a son onglet, qui tient lieu de sa carte ; ce bloc ne le répète
   *  pas (« Foyer », nom, statut, retrait : « Séparer le foyer » est dans le
   *  menu « … »). Reste le choix du bilan, s'il est dû. */
  conjointEnOnglet?: boolean;
  /** L'union attend un conjoint qui n'a pas encore sa fiche. Sa saisie
   *  crée cette fiche (« Créer la fiche du conjoint ») ; sans elle (pas d'union
   *  en cours, ou conjoint déjà au foyer), seul le rattachement est proposé.
   *  Pas de « Conjoint non enregistré » : la cellule de l'union le dit déjà. */
  conjoint?: ConjointSaisi | null;
}) {
  /* Le statut (prospect, client) est interne, masqué en Présentation client. */
  const presentation = useModePresentation();
  const [mode, setMode] = useState<Mode>("repos");
  const [terme, setTerme] = useState("");

  const foyer = useFoyer(personneId);
  const invalider = useInvaliderFoyer();

  const resultats = useQuery({
    queryKey: ["crm", "recherche", terme] as const,
    queryFn: () => rechercherCrm(terme),
    enabled: mode === "recherche" && terme.trim().length >= LONGUEUR_MIN_RECHERCHE,
  });

  const revenirAuRepos = () => {
    setMode("repos");
    setTerme("");
  };

  const { compteRendu, refus } = useCompteRendu();
  const rattacher = useMutation({
    mutationFn: (autreId: string) => rattacherFoyer(personneId, autreId),
    onSuccess: () => {
      revenirAuRepos();
      invalider();
    },
    onError: (e) => refus(e, "Le rattachement a échoué."),
  });

  /* LE VERROU EST SYNCHRONE. Griser le bouton sur `creer.isPending`, qui n'arrive
     qu'au rendu suivant, laisserait partir un double clic deux fois, et le foyer
     gagnerait deux conjoints du même nom. Une référence se lève au premier clic,
     avant tout rendu. */
  const creationEnCours = useRef(false);
  /* La fiche du conjoint naît de ce que l'union a saisi, par la route de création
     du foyer, qui crée ET rattache d'un seul geste. E-mail et téléphone suivent
     (un conjoint né sans adresse ne recevrait ni mail de rendez-vous, ni lien de
     dépôt, ni document à signer). */
  const creer = useMutation({
    mutationFn: (saisi: ConjointSaisi) =>
      creerConjointFoyer(personneId, {
        civilite: saisi.civilite === "M." || saisi.civilite === "Mme" ? saisi.civilite : null,
        nom: saisi.nom.trim(),
        prenom: saisi.prenom.trim() || null,
        // Vides = absents : le serveur rogne et refuse une adresse qui ne peut
        // pas être routée, il n'exige pas qu'on en donne une.
        email: saisi.email.trim() || null,
        telephone: saisi.telephone.trim() || null,
        date_naissance: saisi.dateNaissance.trim() || null,
      }),
    onSuccess: () => {
      revenirAuRepos();
      invalider();
    },
    onError: (e) => refus(e, "La création a échoué."),
    onSettled: () => {
      creationEnCours.current = false;
    },
  });
  const lancerCreation = () => {
    if (!conjoint || !conjoint.nom.trim() || creationEnCours.current) return;
    creationEnCours.current = true;
    creer.mutate(conjoint);
  };

  /* Quand les deux membres avaient chacun un bilan rempli, l'écran DEMANDE lequel
     devient celui du foyer. L'autre n'est ni supprimé ni écrasé : il reste
     consultable depuis la section Patrimoine de sa fiche. */
  const choisirBilan = useMutation({
    mutationFn: (bilanPersonneId: string) =>
      choisirBilanFoyer(personneId, bilanPersonneId),
    onSuccess: () => {
      invalider();
    },
    onError: (e) => refus(e, "Le choix a échoué."),
  });

  /* La corbeille d'une ligne retire LA PERSONNE DE CETTE LIGNE, pas la personne
     dont on lit la fiche (`detacherFoyer(personneId)` laisserait un foyer d'une
     seule personne, le contraire de ce que dit le bouton). */
  const detacher = useMutation({
    mutationFn: async (membreId: string) => {
      await detacherFoyer(membreId);
      // Un foyer d'une seule personne n'est plus un foyer : retirer le
      // dernier autre membre le dissout. Sans ça, la fiche resterait
      // marquée « dans un foyer » sans conjoint, et la Base client aussi.
      if (membreId !== personneId && membres.length <= 1) {
        await detacherFoyer(personneId);
      }
    },
    onSuccess: () => {
      invalider();
    },
    onError: (e) => refus(e, "Le détachement a échoué."),
  });

  const membres = foyer.data?.membres ?? [];
  // La personne courante ne se propose jamais elle-même (le serveur la
  // refuserait en 422), ni un membre déjà rattaché.
  const dejaAuFoyer = new Set([personneId, ...membres.map((m) => m.id)]);
  const propositions = (resultats.data?.elements ?? []).filter(
    (e) => !dejaAuFoyer.has(e.id),
  );
  /* Qui porte le bilan du foyer, dit en clair : sans ça, le conseiller ne
     sait pas d'où vient ce qu'il lit, ni ce qu'il perdrait de vue en
     détachant cette personne. Muet tant qu'il n'y a pas de foyer ou qu'un
     choix reste à faire. */
  const bilanPersonneId = foyer.data?.bilan_personne_id ?? null;
  /** Ce qu'il faut savoir AVANT de retirer quelqu'un : de quel côté reste le
   *  bilan du foyer. `null` quand le bilan ne bouge de nulle part. */
  const messageDetachement = (membre: MembreFoyer): string | null => {
    if (bilanPersonneId === membre.id) {
      return `Le bilan du foyer est saisi sur la fiche ${deNom(nomComplet(membre.prenom, membre.nom))} : `
        + "il y reste, et cette fiche retrouvera le sien, qui peut être vide. "
        + "Retirer du foyer ?";
    }
    if (bilanPersonneId === personneId) {
      return "Le bilan du foyer a été saisi sur cette fiche : il y reste, "
        + "et l'autre membre retrouvera le sien. Retirer du foyer ?";
    }
    return null;
  };
  const membrePorteur = membres.find((m) => m.id === bilanPersonneId);
  const porteurDuBilan =
    membres.length === 0 || foyer.data?.choix_bilan_requis
      ? null
      : membrePorteur
        ? nomComplet(membrePorteur.prenom, membrePorteur.nom)
        : "cette fiche";

  /* Le foyer est complet, l'onglet du conjoint dit tout. */
  if (conjointEnOnglet && !foyer.data?.choix_bilan_requis && mode === "repos") {
    return <CompteRendu valeur={compteRendu} />;
  }

  /* DEUX VERBES, PARCE QUE DEUX GESTES : rattacher ne crée rien, créer fait
     naître une fiche (même opposition que `AjouterBeneficiaireModal`). Sans
     foyer, les deux gestes se posent sous la cellule de l'union, sans bloc
     « Foyer » qui la doublerait ; créer part de la saisie de l'union, il n'y a
     pas de second formulaire. */
  if (membres.length === 0 && !foyer.data?.choix_bilan_requis && mode === "repos") {
    /* Pendant le chargement, la place des boutons est tenue : sans elle, leur
       arrivée pousserait la page. Même hauteur (h-7), largeur approchante. */
    if (foyer.isPending) {
      return (
        <div role="status" className="flex flex-wrap gap-1.5">
          <span className="sr-only">Chargement du foyer…</span>
          {conjoint && <Skeleton className="h-7 w-48" />}
          <Skeleton className="h-7 w-52" />
        </div>
      );
    }
    return (
      <div className="space-y-2">
        <CompteRendu valeur={compteRendu} />
        <div className="flex flex-wrap gap-1.5">
          {conjoint && (
            /* Inactif sans nom, le bouton dit ce qui manque. L'infobulle est
               sur l'enveloppe : un bouton désactivé ne reçoit pas le survol
               (`disabled:pointer-events-none`). */
            <span title={conjoint.nom.trim() ? undefined : "À renseigner : nom du conjoint."}>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              disabled={!conjoint.nom.trim() || creer.isPending}
              onClick={lancerCreation}
            >
              {creer.isPending
                ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />
                : <UserPlus className="mr-1 h-3.5 w-3.5" />}
              Créer la fiche du conjoint
            </Button>
            </span>
          )}
          <Button
            size="sm"
            variant="outline"
            className="h-7 text-xs"
            onClick={() => setMode("recherche")}
          >
            <Search className="mr-1 h-3.5 w-3.5" />
            Rattacher un contact existant
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-2 rounded-md bg-muted/30 p-3">
      {/* LES QUATRE GESTES DU FOYER (rattacher, créer, choisir le porteur,
          détacher) disent leur refus ici, pas dans un toast. */}
      <CompteRendu valeur={compteRendu} />
      {!conjointEnOnglet && (
        <Label className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <Home className="h-3.5 w-3.5" />
          Foyer
        </Label>
      )}

      {foyer.isPending && (
        <p className="text-sm text-muted-foreground">Chargement…</p>
      )}

      {(conjointEnOnglet ? [] : membres).map((membre) => (
        <div
          key={membre.id}
          className="flex items-center justify-between gap-2 rounded-md border bg-background px-3 py-2"
        >
          <div className="flex min-w-0 items-center gap-2">
            {/* Le lien suit `cheminFiche` (pas `/prospects/{id}`, route
                inexistante). La bascule d'une fiche à l'autre vit aussi en tête
                de fiche, où elle suit le CGP de section en section. */}
            <Link
              to={cheminFiche(membre.statut, membre.id)}
              className="min-w-0 text-sm [overflow-wrap:anywhere] hover:underline"
            >
              {nomComplet(membre.prenom, membre.nom)}
            </Link>
            {!presentation && (
              <Badge variant="secondary" className="shrink-0">
                {LIBELLE_STATUT[membre.statut] ?? membre.statut}
              </Badge>
            )}
          </div>
          {/* La corbeille confirme toujours, dans la fenêtre des actifs. Le bilan
              ne suit pas la personne, il reste où il a été écrit : le copier
              compterait deux fois le même patrimoine dans la Base client. On le
              dit AVANT, jamais après, et on dit de quel côté il reste. */}
          <CorbeilleConfirmee
            className="h-7 w-7"
            libelle={`Retirer ${nomComplet(membre.prenom, membre.nom)} du foyer`}
            title="Retirer du foyer"
            question={`Retirer ${nomComplet(membre.prenom, membre.nom)} du foyer ?`}
            detail={messageDetachement(membre) ?? undefined}
            action="Retirer"
            disabled={detacher.isPending}
            surConfirmer={() => detacher.mutate(membre.id)}
          >
            {detacher.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : undefined}
          </CorbeilleConfirmee>
        </div>
      ))}

      {foyer.data?.choix_bilan_requis && (
        <div className="space-y-2 rounded-md border border-[hsl(var(--marque-warning,38_92%_50%))]/40 bg-muted/40 p-3">
          <p className="flex items-start gap-1.5 text-xs font-medium">
            <Scale className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            Deux bilans remplis : lequel garder ?
          </p>
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              disabled={choisirBilan.isPending}
              onClick={() => choisirBilan.mutate(personneId)}
            >
              Celui de cette fiche
            </Button>
            {membres.map((membre) => (
              <Button
                key={membre.id}
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                disabled={choisirBilan.isPending}
                onClick={() => choisirBilan.mutate(membre.id)}
              >
                Celui de {nomComplet(membre.prenom, membre.nom)}
              </Button>
            ))}
          </div>
        </div>
      )}

      {porteurDuBilan && !conjointEnOnglet && (
        /* La phrase ÉNUMÈRE ce qui est commun : elle doit suivre
           `CLES_COMMUNES`, sinon elle promet moins - ou plus - que le
           serveur ne partage. Les coordonnées en font partie, et le téléphone
           comme l'e-mail restent bien du côté de l'état civil, propre à
           chacun. */
        <p className="text-xs text-muted-foreground">
          Bilan et coordonnées portés par {porteurDuBilan}.
        </p>
      )}

      {mode === "recherche" && (
        <div className="space-y-2">
          <div className="relative">
            <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              autoFocus
              value={terme}
              onChange={(e) => setTerme(e.target.value)}
              placeholder="Nom, prénom, e-mail…"
              aria-label="Rechercher une personne à associer"
              className="h-8 pl-7 text-sm"
            />
          </div>
          {terme.trim().length >= LONGUEUR_MIN_RECHERCHE && (
            <div className="max-h-48 space-y-1 overflow-y-auto">
              {resultats.isPending && (
                <p className="text-xs text-muted-foreground">Recherche…</p>
              )}
              {resultats.data && propositions.length === 0 && (
                <p className="text-xs text-muted-foreground">
                  Aucune personne ne correspond.
                </p>
              )}
              {propositions.map((element) => (
                <button
                  key={element.id}
                  type="button"
                  disabled={rattacher.isPending}
                  onClick={() => rattacher.mutate(element.id)}
                  className="flex w-full items-center justify-between gap-2 rounded-md border bg-background px-3 py-2 text-left text-sm hover:bg-accent/5"
                >
                  <span className="truncate">
                    {nomComplet(element.prenom, element.nom)}
                  </span>
                  {/* Le statut d'un contact est commercial : masqué en présentation. */}
                  {!presentation && (
                    <Badge variant="secondary" className="shrink-0">
                      {LIBELLE_STATUT[element.statut] ?? element.statut}
                    </Badge>
                  )}
                </button>
              ))}
            </div>
          )}
          <Button
            size="sm"
            variant="ghost"
            className="h-7 text-xs"
            onClick={revenirAuRepos}
          >
            Annuler
          </Button>
        </div>
      )}

    </div>
  );
}
