/**
 * Page plein écran du changement de mot de passe. Elle reste pour le
 * changement FORCÉ (mot de passe initial à usage unique, garde `GardeAuth`) ;
 * le changement volontaire vit désormais dans Réglages > Compte, sur le
 * même formulaire (`FormulaireMotDePasse`).
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { FormulaireMotDePasse } from "@/components/reglages/CarteCompte";
import { abonnerSession, deconnexion, doitChangerMotDePasse, type Session } from "@/lib/auth";
import { EnTeteApplication, PiedDePageApplication } from "@/components/commun/IdentiteApplication";

export default function ChangerMotDePasse() {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const navigate = useNavigate();

  useEffect(() => abonnerSession(setSession), []);

  if (session === undefined) {
    return null;
  }

  const force = doitChangerMotDePasse(session);

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 marque-atmosphere p-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="space-y-4">
          <EnTeteApplication />
          {/* Un `h1`, comme les autres écrans du produit : `CardTitle` rend
              un `h3` de 16 px, et cette page n'aurait donc aucun titre de
              niveau 1. */}
          <h1 className="typo-page-title">
            {force ? "Choisissez votre mot de passe" : "Changer mon mot de passe"}
          </h1>
        </CardHeader>
        <CardContent className="space-y-4">
          <FormulaireMotDePasse
            onSucces={() => navigate("/", { replace: true })}
            secondaire={
              !force ? (
                // `min-h-11` : la norme de cible tactile du portail public
                // (44 px), appliquée aussi aux écrans hors application.
                <Button type="button" variant="outline" className="min-h-11" onClick={() => navigate("/")}>
                  Annuler
                </Button>
              ) : undefined
            }
          />
          {force && (
            <button
              type="button"
              className="text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground"
              onClick={async () => {
                await deconnexion();
                navigate("/login", { replace: true });
              }}
            >
              Se déconnecter
            </button>
          )}
        </CardContent>
      </Card>
      <PiedDePageApplication />
    </main>
  );
}
