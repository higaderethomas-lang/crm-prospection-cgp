/**
 * LES BÉNÉFICIAIRES EFFECTIFS.
 *
 * Sorti de `FicheSociete.tsx` avec la découpe en onglets : ce ne sont pas
 * quatre champs texte dans le JSONB, mais des PERSONNES du CRM reliées par
 * une table de liaison. Chaque ligne ouvre SA fiche, hors pipe.
 *
 * La carte porte le geste d'ajout (bouton « Ajouter » +
 * `AjouterBeneficiaireModal`), le sélecteur de signataire
 * (`SelecteurSignataire`, sous la liste : le signataire se lit avec les
 * personnes, pas avec la fiscalité), et les gestes de la liaison (corriger
 * la part, détacher).
 *
 * Le dirigeant est DÉJÀ bénéficiaire effectif dès la création de la
 * société côté serveur : sa
 * ligne porte un badge « Dirigeant », dans le même esprit que le badge
 * « Signataire » ci-dessous, pour qu'un conseiller comprenne pourquoi elle
 * ne se détache pas.
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Pencil, Plus, Users } from "lucide-react";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import ChampDecimal from "@/components/commun/ChampDecimal";
import { Label } from "@/components/ui/label";
import { pourcentage } from "@/lib/formats";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { AjouterBeneficiaireModal } from "@/components/societe/AjouterBeneficiaireModal";
import { SelecteurSignataire } from "@/components/societe/SelecteurSignataire";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";
import { cheminFiche } from "@/lib/chemins";
import { nomComplet } from "@/lib/noms";
import {
  corrigerBeneficiaire, detacherBeneficiaire, listerBeneficiaires,
  type BeneficiaireLie,
} from "@/lib/api-base-client";

/** Une part détenue vers son affichage : entière quand elle l'est
 *  (`45 %`, pas `45.00 %`), à deux décimales sinon. `null` ou un texte
 *  qui ne se lit pas en nombre rendent un tiret plutôt qu'un `NaN`. */
const partAffichee = (brut: string | null): string => {
  if (brut === null) return "-";
  const n = Number(brut);
  return Number.isNaN(n) ? "-" : pourcentage(n, n % 1 === 0 ? 0 : 2);
};

/** La somme des parts détenues, une valeur manquante ou illisible comptant
 *  pour zéro : elle ne doit jamais faire échouer le total des autres. */
const totalParts = (lignes: BeneficiaireLie[]): number =>
  lignes.reduce((t, l) => t + (Number(partConnue(l) ?? 0) || 0), 0);

/** La part saisie, à défaut celle que l'audit du dirigeant donne en direct
 *  (sans elle : « 0 % du capital couvert » pour une société détenue à 100 %
 *  en direct). */
const partConnue = (l: BeneficiaireLie): string | null =>
  l.part_detenue ?? l.part_auditee ?? null;

const totalAffiche = (total: number): string =>
  pourcentage(total, total % 1 === 0 ? 0 : 2);

export function BeneficiairesEffectifs({
  societeId, provenance, dirigeant, signataireId,
}: {
  societeId: string;
  provenance: string;
  /** Sous la main de `FicheSociete.tsx` (`ficheDirigeant.data?.personne`) :
   *  le sélecteur de signataire en a besoin, le dirigeant pouvant signer
   *  sans être bénéficiaire effectif. Propriété REQUISE (pas
   *  de `?`) : un appelant qui l'oublie doit ne pas compiler, plutôt que
   *  dégrader le sélecteur en silence. `undefined` reste une valeur valide
   *  (aucun dirigeant rattaché) ; `id` optionnel côté type, comme dans
   *  `CarteDirigeant`, pour une fiche pas encore chargée. */
  dirigeant: { id?: string; nom: string; prenom?: string | null } | undefined;
  /** Sous la main de `FicheSociete.tsx` (`fiche.data?.personne.signataire_id`) :
   *  seul lui dit qui signe déjà, `est_signataire` sur la liste ci-dessous
   *  ne suffisant pas quand c'est le dirigeant. Requis, même raison que
   *  `dirigeant` ci-dessus. */
  signataireId: string | null;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  /* Ajouter, corriger une part, détacher et désigner le signataire écrivent
     le dossier : sans la capacité, la carte se lit. */
  const ecritureDossier = useEcritureDossier();
  const [modaleOuverte, setModaleOuverte] = useState(false);
  /* LES DEUX GESTES DE LA LIAISON : corriger la part et détacher. Sans
     eux, un CGP qui constatait une erreur ne pouvait pas la réparer, trou
     de conformité LCB-FT. L'identité, elle, se
     corrige sur la fiche de la personne, jamais ici (le PATCH ne porte que
     la part). */
  const [partEnEdition, setPartEnEdition] = useState<BeneficiaireLie | null>(null);
  const [partSaisie, setPartSaisie] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const { compteRendu, refus, effacer } = useCompteRendu();
  const beneficiairesQ = useQuery({
    queryKey: ["societe", societeId, "beneficiaires"],
    queryFn: () => listerBeneficiaires(societeId),
  });

  const rafraichir = () => {
    queryClient.invalidateQueries({
      queryKey: ["societe", societeId, "beneficiaires"],
    });
    /* Détacher le signataire efface la désignation côté serveur : la fiche
       société est périmée, elle seule (`exact`, même raison que le
       sélecteur ci-dessous). */
    queryClient.invalidateQueries({
      queryKey: ["fiche-societe", societeId], exact: true,
    });
  };

  const enregistrerPart = async () => {
    if (!partEnEdition) return;
    setEnvoi(true);
    effacer();
    try {
      await corrigerBeneficiaire(
        partEnEdition.id, partSaisie === "" ? null : partSaisie,
      );
      setPartEnEdition(null);
      rafraichir();
    } catch (e) {
      /* Le dialogue se FERME sur refus, à dessein : le CompteRendu vit à
         l'endroit du geste (sous la liste), et un dialogue modal le
         cacherait. La part est un seul champ, se retaper coûte moins
         qu'un refus invisible. */
      refus(e, "La part n'a pas pu être corrigée.");
      setPartEnEdition(null);
    } finally {
      setEnvoi(false);
    }
  };

  const detacher = async (ligne: BeneficiaireLie) => {
    if (envoi) return;
    const nom = nomComplet(ligne.prenom, ligne.nom);
    setEnvoi(true);
    effacer();
    try {
      await detacherBeneficiaire(ligne.id);
      rafraichir();
    } catch (e) {
      refus(e, `${nom} n'a pas pu être détaché.`);
    } finally {
      setEnvoi(false);
    }
  };
  const lignes = beneficiairesQ.data ?? [];
  const total = totalParts(lignes);
  // Le sélecteur veut un id certain : sans lui, pas d'option à proposer.
  const dirigeantAvecId = dirigeant?.id
    ? { id: dirigeant.id, nom: dirigeant.nom, prenom: dirigeant.prenom }
    : undefined;

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="typo-card-title flex items-center gap-2">
            <Users className="h-4 w-4 text-accent" />Bénéficiaires effectifs
          </CardTitle>
          {/* LE VERBE NU : le bouton est sur
              la ligne du titre « Bénéficiaires effectifs » (bouton 213-249
              px, titre 221-241 px), qu'il répétait mot pour mot à huit
              centimètres de distance. Le complément reste là où il informe :
              au TITRE de la modale qu'ouvre ce bouton, et sur ses deux
              boutons de pied, « Rattacher » et « Créer », qui distinguent
              deux gestes que « Ajouter » ne dit pas. */}
{/* Un « Ajouter » sur la ligne d'un titre de carte a la forme de
              ceux de la fiche (Patrimoine, Revenus, Rendez-vous) : pilule
              blanche de 28 px. Il était vert plein ici et blanc là pour le
              même geste. */}
          {ecritureDossier && (
            <Button size="sm" variant="outline" className="h-7 gap-1.5 text-xs" onClick={() => setModaleOuverte(true)}>
              <Plus className="h-3.5 w-3.5" />Ajouter
            </Button>
          )}
        </div>
      </CardHeader>
      <AjouterBeneficiaireModal
        societeId={societeId}
        dirigeantId={dirigeant?.id}
        ouverte={modaleOuverte}
        onFermer={() => setModaleOuverte(false)}
        onCree={() => queryClient.invalidateQueries({
          queryKey: ["societe", societeId, "beneficiaires"],
        })}
      />
      <CardContent className="space-y-3">
        {beneficiairesQ.isError ? (
          <p className="text-sm text-muted-foreground">
            Bénéficiaires effectifs indisponibles pour le moment.
          </p>
        ) : beneficiairesQ.isPending ? (
          <div className="space-y-2 py-1">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : lignes.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Aucun bénéficiaire effectif rattaché à cette société.
          </p>
        ) : (
          <>
            <div className="space-y-2">
              {lignes.map((l) => {
                const estDirigeant = !!dirigeant?.id && l.personne_id === dirigeant.id;
                return (
                  <div
                    key={l.id}
                    className="flex items-center justify-between gap-3 p-3 rounded-lg border"
                  >
                    <p className="text-sm min-w-0">
                      <button
                        type="button"
                        onClick={() => navigate(
                          `${cheminFiche(l.statut, l.personne_id, l.nature)}${provenance}`,
                        )}
                        className="font-medium text-accent hover:underline"
                      >
                        {nomComplet(l.prenom, l.nom)}
                      </button>
                      {l.email ? ` · ${l.email}` : ""}
                      {l.telephone ? ` · ${l.telephone}` : ""}
                    </p>
                    <div className="flex shrink-0 items-center gap-2">
                      {estDirigeant && (
                        <Badge
                          variant="secondary"
                          className="text-xs"
                          title="Dirigeant de la société : reste bénéficiaire effectif tant qu'il la dirige, ne se détache pas ici."
                        >
                          Dirigeant
                        </Badge>
                      )}
                      {l.est_signataire && (
                        <Badge variant="secondary" className="text-xs">Signataire</Badge>
                      )}
                      <span className="text-sm font-medium">{partAffichee(partConnue(l))}</span>
                      {ecritureDossier && <Button
                        variant="ghost" size="sm" className="h-7 w-7 p-0"
                        aria-label={`Corriger la part de ${nomComplet(l.prenom, l.nom)}`}
                        title="Corriger la part détenue"
                        onClick={() => {
                          setPartSaisie(l.part_detenue ?? "");
                          setPartEnEdition(l);
                        }}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>}
                      {/* Le serveur répondrait 409 `dirigeant_indetachable`
                          à coup sûr : un bouton qui mène toujours à un
                          refus est un faux bouton. Le pourquoi est déjà sur
                          le badge « Dirigeant », il reste ici au survol. */}
                      {/* Corbeille grise, confirmée comme celle des actifs. */}
                      {ecritureDossier && <CorbeilleConfirmee
                        className="h-7 w-7"
                        libelle={`Détacher ${nomComplet(l.prenom, l.nom)}`}
                        title={estDirigeant
                          ? "Le dirigeant reste bénéficiaire effectif tant qu'il dirige la société."
                          : "Détacher de cette société"}
                        disabled={estDirigeant}
                        question={`Détacher ${nomComplet(l.prenom, l.nom)} des bénéficiaires effectifs de cette société ?`}
                        detail="Sa fiche et son dossier restent ; s'il en était le signataire, la désignation s'efface."
                        action="Détacher"
                        surConfirmer={() => { void detacher(l); }}
                      />}
                    </div>
                  </div>
                );
              })}
            </div>

            <CompteRendu valeur={compteRendu} />

            <p className="text-sm text-muted-foreground">
              {totalAffiche(total)} du capital couvert
            </p>

            {total > 100 && (
              <div
                role="alert"
                className="p-3 rounded-lg border border-[hsl(var(--marque-warning))] bg-[hsl(var(--marque-warning)/0.12)] flex items-start gap-2 text-sm"
              >
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>
                  Le total dépasse 100 % : une détention indirecte peut
                  légitimement dépasser, vérifier la saisie.
                </span>
              </div>
            )}
          </>
        )}

        {/* SOUS la liste, dans la carte en tête : le signataire se lit avec
            les personnes, pas avec la fiscalité. */}
        {/* LE DIALOGUE DE LA PART : un seul champ, celui que le PATCH
            accepte. Vide = part inconnue (tiret), jamais un zéro. */}
        <Dialog
          open={partEnEdition !== null}
          onOpenChange={(ouvert) => { if (!ouvert) setPartEnEdition(null); }}
        >
          <DialogContent className="sm:max-w-sm" aria-describedby={undefined}>
            <DialogHeader>
              <DialogTitle>
                {partEnEdition
                  ? `Part de ${nomComplet(partEnEdition.prenom, partEnEdition.nom)}`
                  : "Part détenue"}
              </DialogTitle>
            </DialogHeader>
            <div className="space-y-2">
              <Label htmlFor="part-detenue-edition">Part détenue (%)</Label>
              <ChampDecimal
                id="part-detenue-edition" min="0" max="100"
                value={partSaisie}
                onChange={(v) => setPartSaisie(v)}
              />
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setPartEnEdition(null)}>
                Annuler
              </Button>
              <Button onClick={enregistrerPart} disabled={envoi} className="gap-1.5">
                {envoi && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Enregistrer
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <fieldset disabled={!ecritureDossier} className="min-w-0">
        <SelecteurSignataire
          societeId={societeId}
          dirigeant={dirigeantAvecId}
          beneficiaires={lignes}
          signataireId={signataireId}
          onChange={() => {
            // La désignation change potentiellement DEUX choses : le badge
            // `est_signataire` d'une ligne (bénéficiaire ancien ou nouveau
            // signataire) et `personne.signataire_id`, lu par le parent sur
            // la fiche société elle-même (jamais sur celle-ci).
            queryClient.invalidateQueries({
              queryKey: ["societe", societeId, "beneficiaires"],
            });
            /* `exact` : le préfixe emportait aussi
               `["fiche-societe", id, "dirigeant", ...]`, relue pour rien,
               par-dessus la saisie d'exercice en cours sur l'onglet Bilan
               entreprise. Désigner un signataire ne change RIEN au bilan du
               dirigeant : seule la fiche de la société est périmée. */
            queryClient.invalidateQueries({
              queryKey: ["fiche-societe", societeId], exact: true,
            });
          }}
        />
        </fieldset>
      </CardContent>
    </Card>
  );
}
