/**
 * Une adresse du portail qui ne mène à rien : `/depot/`, `/depot/<jeton>/questionnaire`,
 * une famille mal tapée (`/questionnaire/connaissanc`), un risque sans contrat.
 *
 * Ces adresses tombaient dans la route `*`
 * de l'application, sous `GardeAuth`, et le client final lisait l'écran de
 * connexion du conseiller (« Connexion | Email | Mot de passe »). Le portail
 * est la seule surface sans compte du produit : il garde son cadre et ne
 * montre jamais la porte du CRM.
 *
 * Derrière un jeton, le message du lien mort disait faux, le lien était valable. Seule la PAGE est inconnue :
 * on le dit, et on renvoie au lien lui-même, qui dira s'il a expiré. Sans
 * jeton (`/depot/`), le lien est bien inutilisable : message du lien mort.
 */
import { Link, useLocation } from "react-router-dom";

import { Card, CardContent } from "@/components/ui/card";
import { EnTeteApplication, PiedDePageApplication } from "@/components/commun/IdentiteApplication";
import { MESSAGE_LIEN_INVALIDE } from "@/lib/api-depot-public";

export default function DepotIntrouvable() {
  const { pathname } = useLocation();
  const jeton = pathname.split("/")[2] ?? "";
  return (
    <main className="min-h-screen marque-atmosphere px-4 py-8 flex flex-col items-center">
      <div className="w-full max-w-lg space-y-6">
        <EnTeteApplication />
        <Card className="marque-card">
          <CardContent className="space-y-3 p-5">
            {/* Un `h1`, comme les autres pages publiques : sans lui, un lecteur d'écran qui parcourt
                les titres ne trouvait rien. */}
            <h1 className="typo-page-title">{jeton ? "Page introuvable" : "Lien expiré"}</h1>
            {jeton ? (
              <>
                <p className="text-sm text-foreground">
                  Cette page n'existe pas. Ouvrez le lien que votre conseiller vous a envoyé.
                </p>
                <Link
                  to={`/depot/${encodeURIComponent(jeton)}`}
                  className="text-sm font-medium text-primary underline-offset-4 hover:underline"
                >
                  Retour
                </Link>
              </>
            ) : (
              <p className="text-sm text-foreground">{MESSAGE_LIEN_INVALIDE}</p>
            )}
          </CardContent>
        </Card>
        <PiedDePageApplication />
      </div>
    </main>
  );
}
