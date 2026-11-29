/**
 * Bloc 01 : LE DIRIGEANT, repris automatiquement.
 *
 * Il ne stocke rien : le bloc se LIT chez le dirigeant (toute correction se
 * fait sur la fiche PP et se répercute ici).
 */
import { useEffect, useRef } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { User } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { amener } from "@/lib/amener";
import { nomComplet } from "@/lib/noms";
import { cheminFiche } from "@/lib/chemins";

import { CARTE_DIRIGEANT, CHEMIN_RATTACHER_DIRIGEANT, type EtatCarteAAmener } from "./SansLigneAudit";

export function CarteDirigeant({
  dirigeant, provenance, enLecture = false,
}: {
  /** La fiche du dirigeant se lit encore : la carte se tait. */
  enLecture?: boolean;
  dirigeant: {
    id?: string; prenom?: string | null; nom?: string;
    email?: string | null; telephone?: string | null; statut?: string | null;
  } | undefined;
  provenance: string;
}) {
  /* « Comment le rattacher » (Qualification, Exercices, Projets) mène ICI, pas
     seulement à l'onglet : la carte vient sous les yeux.
     La demande se consomme (remplacée par la même adresse, sans état) : un
     rechargement ou un retour sur cette entrée ne la rejoue pas ; deux clics
     de suite sur le lien l'amènent les deux fois. */
  const { state, search, hash } = useLocation();
  const navigate = useNavigate();
  const visee = (state as EtatCarteAAmener)?.carteAAmener === CARTE_DIRIGEANT;
  const carte = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!visee) return;
    amener(carte.current);
    navigate({ search, hash }, { replace: true, state: null });
  }, [visee, search, hash, navigate]);
  return (
    <Card ref={carte} id={CARTE_DIRIGEANT} className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <User className="h-4 w-4 text-accent" />Le dirigeant
          {/* Le badge dit d'où vient ce qu'on lit : sans dirigeant, il n'y a
              rien de repris. */}
          {dirigeant && !enLecture && <Badge variant="secondary" className="text-xs">Repris automatiquement</Badge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {enLecture ? null : dirigeant ? (
          <>
            <p className="text-sm">
              {/* Un lien, pas un bouton : la carte vit dans le `fieldset`
                  de lecture seule de l'onglet, qui éteint les
                  boutons, jamais une navigation. */}
              <Link
                to={`${cheminFiche(dirigeant.statut ?? "prospect", dirigeant.id ?? "")}${provenance}#bilan-patrimoine-pro`}
                className="font-medium text-accent hover:underline"
              >
                {nomComplet(dirigeant.prenom, dirigeant.nom)}
              </Link>
              {dirigeant.email ? ` · ${dirigeant.email}` : ""}
              {dirigeant.telephone ? ` · ${dirigeant.telephone}` : ""}
            </p>
            {/* Ce bloc est en lecture seule : toute correction se fait sur
                la fiche PP et se répercute ici. Le nom cliquable mène à la
                correction.

                DEUX CHEMINS VERS LA FICHE, pas un doublon : le bouton d'entête
                (« Dirigeant ») bascule entre fiches liées depuis n'importe quel
                onglet, un geste atteignable d'un coup d'oeil. Le nom cliquable
                ouvre la fiche directement sur Patrimoine professionnel, où se
                tiennent ses sociétés : le champ dirigeant est un lien vers la
                fiche individuelle. */}
          </>
        ) : (
          /* UN SEUL ÉTAT VIDE, QUI DIT LE GESTE : le rattachement en
             rôle Dirigeant, depuis la fiche de celui-ci. DIT ICI SEULEMENT :
             Qualification, Exercices
             et Projets de l'entreprise y renvoient en une ligne
             (`SansLigneAudit`, « Comment le rattacher »). */
          <div className="space-y-2" data-testid="sans-dirigeant">
            <p className="text-sm">
              Aucun dirigeant rattaché. La qualification, les exercices et les projets de l'entreprise s'enregistrent à son bilan.
            </p>
            <p className="text-sm text-muted-foreground leading-relaxed">{CHEMIN_RATTACHER_DIRIGEANT}</p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
