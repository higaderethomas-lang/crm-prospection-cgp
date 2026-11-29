/**
 * Rubrique « Compte » des Réglages : le mot de passe et la déconnexion vivent
 * dans la page, pas dans la barre du haut. Le formulaire de mot de passe est
 * partagé avec /changer-mot-de-passe, page conservée pour le changement forcé à
 * la première connexion (App.tsx).
 */
import { useState, type FormEvent, type ReactNode } from "react";
import { KeyRound, LogOut } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { changerMotDePasse, deconnexion } from "@/lib/auth";
import { ApiError } from "@/lib/api-core";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import CriteresMotDePasse, { criteresManquants } from "@/components/commun/CriteresMotDePasse";
import ChampMotDePasse, { AccordConfirmation } from "@/components/commun/ChampMotDePasse";

// Validation client avant appel réseau. Retourne le message d'erreur, ou
// null si le nouveau mot de passe est acceptable.
export function validerNouveauMotDePasse(
  motDePasseActuel: string,
  nouveauMotDePasse: string,
  confirmation: string,
): string | null {
  const manquants = criteresManquants(nouveauMotDePasse);
  if (manquants.length > 0) {
    return `Le mot de passe doit contenir : ${manquants.join(", ")}.`;
  }
  if (nouveauMotDePasse !== confirmation) {
    return "La confirmation ne correspond pas au nouveau mot de passe.";
  }
  if (nouveauMotDePasse === motDePasseActuel) {
    return "Le nouveau mot de passe doit être différent de l'actuel.";
  }
  return null;
}

function messageErreur(raison: unknown): string {
  // Réponse du back (403, 409, 422 `mot_de_passe_refuse`...) : son message
  // est écrit pour l'utilisateur. « Erreur réseau » reste pour l'absence de
  // réponse.
  if (raison instanceof ApiError) return raison.message;
  const code = (raison as { code?: string })?.code;
  const status = (raison as { status?: number })?.status;
  const message = (raison as { message?: string })?.message;
  if (code === "identifiants_invalides" || code === "mot_de_passe_invalide" || status === 401) {
    return "Mot de passe actuel invalide.";
  }
  if (status === 422 && message) return message;
  if (status === 429) return "Trop de tentatives, réessayez dans quelques minutes.";
  return "Erreur réseau, réessayez.";
}

/**
 * Le formulaire de changement de mot de passe (`POST /mot-de-passe/changement`,
 * même route pour le changement volontaire et le provisoire). Deux hôtes : la
 * carte des Réglages et la page plein écran du changement forcé.
 */
export function FormulaireMotDePasse({
  onSucces,
  secondaire,
  deuxColonnes = false,
}: {
  onSucces: () => void;
  /** Action posée à côté du bouton de soumission (ex. : Annuler). */
  secondaire?: ReactNode;
  /** LE NOUVEAU MOT DE PASSE ET SA CONFIRMATION SUR UNE SEULE RANGÉE. Porté
   *  par l'hôte et non par un point de rupture d'écran : les deux hôtes de ce
   *  formulaire n'ont pas la même largeur au même moment. La carte des
   *  Réglages tient la moitié d'une page de 1 152 px, la page du changement
   *  forcé est une carte de 384 px centrée - un `sm:grid-cols-2` aurait
   *  coupé celle-là en deux colonnes de 180 px sur le même écran. */
  deuxColonnes?: boolean;
}) {
  const [motDePasseActuel, setMotDePasseActuel] = useState("");
  const [nouveauMotDePasse, setNouveauMotDePasse] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [chargement, setChargement] = useState(false);

  async function gererSoumission(evenement: FormEvent) {
    evenement.preventDefault();
    setErreur(null);

    const messageValidation = validerNouveauMotDePasse(motDePasseActuel, nouveauMotDePasse, confirmation);
    if (messageValidation) {
      setErreur(messageValidation);
      return;
    }

    setChargement(true);
    try {
      await changerMotDePasse(motDePasseActuel, nouveauMotDePasse);
    } catch (raison) {
      setErreur(messageErreur(raison));
      setChargement(false);
      return;
    }
    // Si la reconnexion qui suit a échoué, la session est oubliée et la garde
    // renvoie au login, nouveau mot de passe en place.

    // Dans la carte des Réglages, le CGP reste sur place : les champs se
    // vident pour ne pas garder un mot de passe affichable à l'écran.
    setMotDePasseActuel("");
    setNouveauMotDePasse("");
    setConfirmation("");
    setChargement(false);
    onSucces();
  }

  return (
    <form onSubmit={gererSoumission} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="mot-de-passe-actuel">Mot de passe actuel</Label>
        <ChampMotDePasse
          id="mot-de-passe-actuel"
          autoComplete="current-password"
          value={motDePasseActuel}
          onChange={setMotDePasseActuel}
          required
        />
      </div>
      <div className={deuxColonnes ? "grid gap-4 sm:grid-cols-2" : "space-y-4"}>
        <div className="space-y-2">
          <Label htmlFor="nouveau-mot-de-passe">Nouveau mot de passe</Label>
          <ChampMotDePasse
            id="nouveau-mot-de-passe"
            autoComplete="new-password"
            value={nouveauMotDePasse}
            onChange={setNouveauMotDePasse}
            required
          />
          <CriteresMotDePasse valeur={nouveauMotDePasse} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="confirmation-mot-de-passe">Confirmation</Label>
          <ChampMotDePasse
            id="confirmation-mot-de-passe"
            autoComplete="new-password"
            value={confirmation}
            onChange={setConfirmation}
            required
          />
          <AccordConfirmation nouveau={nouveauMotDePasse} confirmation={confirmation} />
        </div>
      </div>
      {erreur && (
        <Alert variant="destructive">
          <AlertDescription>{erreur}</AlertDescription>
        </Alert>
      )}
      {/* `flex-1` SEULEMENT SUR LA PAGE ÉTROITE.
          Dans la carte des Réglages, le bouton s'étirait sur les 518 px de la
          colonne quand « Enregistrer », son voisin de rangée, en fait 138 :
          deux actions principales côte à côte, quatre fois plus large l'une
          que l'autre. Sur la page du changement forcé (carte de 384 px, un
          seul geste possible), le bouton pleine largeur reste juste. */}
      <div className="flex items-center gap-2">
        <Button
          type="submit"
          className={deuxColonnes ? undefined : "flex-1"}
          disabled={chargement}
        >
          {chargement ? "Changement…" : "Changer"}
        </Button>
        {secondaire}
      </div>
    </form>
  );
}

export function CarteMotDePasse() {
  // Le succès ne laisse aucune trace visible (les champs se vident) : il
  // s'écrit à l'endroit du geste, doctrine CompteRendu.
  const { compteRendu, fait } = useCompteRendu();
  return (
    <Card>
      {/* Le motif d'en-tete de l'application (MonCabinet, Conformite,
          Administration) : `pb-2`, l'icone SOEUR du titre dans une rangee de
          24 px, `typo-card-title`. Cette carte etait la derniere des
          Reglages a garder l'en-tete shadcn nu - 24 px d'air sous son titre
          contre 12 a cote, mesure a 12 px d'ecart entre deux cartes posees
          cote a cote. */}
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <KeyRound className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Mot de passe</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <FormulaireMotDePasse
          deuxColonnes
          onSucces={() => fait("Mot de passe changé.")}
        />
        <CompteRendu valeur={compteRendu} />
      </CardContent>
    </Card>
  );
}

/**
 * La déconnexion, en un bouton et pas en une carte.
 *
 * Elle occupait une carte entière - en-tête, icône, titre « Session » - pour
 * un seul bouton, et cette carte laissait un vide de 200 px sous elle dans sa
 * colonne. Un geste isolé qui ne se règle pas n'est pas un réglage : il monte
 * en tête de page, à droite du titre, atteignable depuis n'importe quel
 * onglet.
 */
export function BoutonDeconnexion() {
  return (
    <Button variant="outline" size="sm" onClick={() => void deconnexion()}>
      <LogOut className="mr-1.5 h-4 w-4" />
      Se déconnecter
    </Button>
  );
}
