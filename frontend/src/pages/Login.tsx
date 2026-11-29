import { useRef, useState, type FormEvent } from "react";
import { useLocation, useNavigate, useSearchParams, type Location } from "react-router-dom";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import ChampMotDePasse from "@/components/commun/ChampMotDePasse";
import { connexion } from "@/lib/auth";
import { secouer } from "@/lib/mouvement";
import { EnTeteApplication, PiedDePageApplication } from "@/components/commun/IdentiteApplication";

interface EtatRedirection {
  from?: Location;
}

// Message affiché quand l'API a éjecté l'utilisateur avec le code
// `compte_non_provisionne` : jeton valide mais compte inconnu ou désactivé
// côté application.
const MESSAGE_COMPTE_NON_PROVISIONNE =
  "Compte non provisionné ou désactivé. Contactez l'administrateur.";

// Le second motif que l'API pose dans l'URL (`api-core.ts`) : le jeton n'a
// plus cours. Sans cette phrase, l'éjection au milieu d'une saisie
// afficherait un formulaire de connexion nu, indiscernable
// d'une déconnexion volontaire.
const MESSAGE_SESSION_EXPIREE =
  "Votre session a expiré, reconnectez-vous.";

const MESSAGE_IDENTIFIANTS_INVALIDES = "Identifiants invalides.";

/**
 * La phrase d'un refus de connexion, selon ce que le serveur a répondu
 * (401 `identifiants_invalides` pour un email ou un mot de passe faux).
 */
function messageEchecConnexion(raison: unknown): string {
  const status = (raison as { status?: number })?.status;
  if (status === 400 || status === 401) return MESSAGE_IDENTIFIANTS_INVALIDES;
  if (status === 429) return "Trop de tentatives, réessayez dans quelques minutes.";
  if (status && status >= 500) return "Service indisponible, réessayez dans un instant.";
  return "Erreur réseau, réessayez.";
}

/**
 * La destination de retour, telle qu'on accepte de la relire.
 *
 * `retour` vient de l'URL, donc de l'extérieur : seul un chemin interne est
 * suivi. Un `//exemple.test` ou un `https://…` est un site tiers, pas un
 * écran du produit - on retombe sur l'accueil plutôt que d'emmener le
 * conseiller ailleurs avec sa session fraîche.
 */
function retourInterne(valeur: string | null): string | null {
  if (!valeur) return null;
  if (!valeur.startsWith("/") || valeur.startsWith("//")) return null;
  return valeur;
}

export default function Login() {
  const [searchParams] = useSearchParams();
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const motif = searchParams.get("motif");
  const [erreur, setErreur] = useState<string | null>(
    motif === "compte_non_provisionne"
      ? MESSAGE_COMPTE_NON_PROVISIONNE
      : motif === "session_expiree"
        ? MESSAGE_SESSION_EXPIREE
        : null,
  );
  const [chargement, setChargement] = useState(false);
  // Le refus qui met les champs en cause, et lui seul : une panne réseau ou
  // un 429 ne disent rien de la saisie.
  const identifiantsRefuses = erreur === MESSAGE_IDENTIFIANTS_INVALIDES;
  const navigate = useNavigate();
  const location = useLocation();

  // Trois sources, dans cet ordre : le `retour` de l'API (éjection hors
  // routeur, seul chemin qui survit à un rechargement complet), l'état posé par
  // le routeur quand la redirection reste interne, puis l'accueil.
  const destination =
    retourInterne(searchParams.get("retour")) ??
    (location.state as EtatRedirection | null)?.from?.pathname ??
    "/";

  const champs = useRef<HTMLDivElement>(null);

  async function gererSoumission(evenement: FormEvent) {
    evenement.preventDefault();
    setErreur(null);
    setChargement(true);
    try {
      await connexion(email, motDePasse);
      navigate(destination, { replace: true });
    } catch (raison) {
      setErreur(messageEchecConnexion(raison));
      // Les deux champs font « non » : le
      // refus se voit avant d'être lu, et se rejoue à chaque tentative.
      secouer(champs.current);
      // Le mot de passe est le plus souvent fautif : le focus y revient,
      // sélectionné, pour une ressaisie immédiate.
      const champ = document.getElementById("mot-de-passe");
      if (champ instanceof HTMLInputElement) {
        champ.focus();
        champ.select();
      }
    } finally {
      setChargement(false);
    }
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 marque-atmosphere p-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="space-y-4">
          <EnTeteApplication />
          {/* Un `h1`, comme les autres écrans du produit : `CardTitle` rend
              un `h3` de 16 px, et cette page n'aurait donc AUCUN titre de
              niveau 1 - un lecteur d'écran qui parcourt les titres tomberait
              sur un h3
              orphelin. `typo-page-title` porte les 24 px / 600 de
              l'échelle. */}
          <h1 className="typo-page-title">Connexion</h1>
        </CardHeader>
        <CardContent>
          <form onSubmit={gererSoumission} className="space-y-4">
            <div ref={champs} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              {/* `min-h-11` : la norme de cible tactile du portail public
                  (44 px, `FormulaireDepotClient`), appliquée aussi aux
                  écrans hors application. `text-base md:text-sm` reste le
                  garde-fou du
                  zoom iOS : sous 640 px la saisie est à 16 px, en deçà
                  Safari zoome la page au focus. */}
              <Input
                id="email"
                type="email"
                autoComplete="email"
                className="min-h-11"
                value={email}
                onChange={(evenement) => setEmail(evenement.target.value)}
                aria-invalid={identifiantsRefuses || undefined}
                aria-describedby={identifiantsRefuses ? "erreur-connexion" : undefined}
                autoFocus
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="mot-de-passe">Mot de passe</Label>
              {/* Le champ commun, avec sa bascule d'affichage. */}
              <ChampMotDePasse
                id="mot-de-passe"
                autoComplete="current-password"
                className="min-h-11"
                value={motDePasse}
                onChange={setMotDePasse}
                aria-invalid={identifiantsRefuses || undefined}
                aria-describedby={identifiantsRefuses ? "erreur-connexion" : undefined}
                required
              />
            </div>
            </div>
            {erreur && (
              <Alert id="erreur-connexion" variant="destructive">
                <AlertDescription>{erreur}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" className="min-h-11 w-full" disabled={chargement}>
              {chargement ? "Connexion…" : "Se connecter"}
            </Button>
          </form>
        </CardContent>
      </Card>
      <PiedDePageApplication />
    </main>
  );
}
