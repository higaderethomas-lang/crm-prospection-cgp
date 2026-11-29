/**
 * Bloc « Lien de dépôt » de la fiche prospect/client.
 *
 * Trois états servis par le back (vivant / expiré / jamais créé). Le lien
 * VIVANT est affiché en clair EN PERMANENCE avec son bouton Copier : le
 * jeton est relisible côté serveur (GET d'état, `chemin`), pas un « clair une
 * seule fois ». Les gestes du CGP : générer (obtenir ou créer, ne révoque jamais)
 * et révoquer.
 *
 * UN SEUL LIEN PAR CLIENT, QU'ON RECOPIE : pas de bouton « Renouveler ». Il
 * fabriquerait un lien de plus à chaque clic là où le geste réel est « je le
 * renvoie », et le CGP se retrouverait avec un historique de liens morts chez le
 * même client. Le renouvellement reste possible en deux temps - révoquer, puis
 * générer - ce qui est le bon coût pour une action qui tue un lien déjà chez le
 * client.
 *
 * SEULE EXCEPTION : le lien vivant dont le JETON N'EST PLUS RELISIBLE. La
 * base ne garde du jeton qu'une empreinte et une copie chiffrée ; sans clé
 * au moment de la création, cette copie est nulle et le lien ne peut plus
 * être ni affiché, ni copié, ni renvoyé - par personne. Il n'y a alors rien
 * à préserver, et la carte offre directement « Générer un nouveau lien »
 * (`renouveler: true`), le seul cas où l'écran remplace un lien vivant.
 *
 * Badge « N pièces reçues » : comparaison de dates (pièce arrivée après la
 * visite précédente de la fiche, heuristique lib/lien-depot-visite),
 * jamais un drapeau « lu » : il revient de lui-même au dépôt suivant.
 *
 * PIÈCES À CHOISIR, PAS À LIRE (migration 0147) : le conseiller choisit les
 * pièces qu'il demande à son client dans une liste exhaustive. Pas de liste figée
 * (ce que le calcul par étape du pipe réclame), mais `PiecesDemandeesSelecteur`,
 * une checklist du référentiel entier que le CGP ajuste lui-même - vivante : un
 * ajout se reflète sur le lien déjà envoyé, sans en renvoyer un nouveau.
 *
 * LE QUESTIONNAIRE INVESTISSEUR N'Y EST PAS : ce n'est pas le lieu. Son geste vit
 * avec les autres questionnaires du dossier réglementaire.
 */
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { useState } from "react";
import {
  CheckCircle2, Copy, ExternalLink, FolderOpen, Link2, Loader2, Mail,
} from "lucide-react";
import { messageErreur } from "@/lib/erreurs";
import { dateCourte } from "@/lib/formats";
import { mailLienDepot, urlPubliqueDepot } from "@/lib/api-lien-depot";
import type { MailDemande } from "@/lib/api-lien-depot";
import { ModaleMailPrerempli } from "@/components/commun/ModaleMailPrerempli";
import { nbPiecesNouvelles } from "@/lib/lien-depot-visite";
import { PiecesDemandeesSelecteur } from "@/components/crm/PiecesDemandeesSelecteur";
import { useEtatLienDepot, useGenererLienDepot, useRevoquerLienDepot } from "@/hooks/useCrm";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonGeste } from "@/components/commun/BoutonGeste";

function pieces(nb: number): string {
  return nb > 1 ? `${nb} pièces reçues` : `${nb} pièce reçue`;
}

export function LienDepotSection({
  personneId,
  visitePrecedente,
  onVoirDossier,
}: {
  personneId: string;
  /** Horodatage ISO de la visite précédente de la fiche (nul : première
   *  visite), lu par la fiche AVANT de consigner la visite courante. */
  visitePrecedente: string | null;
  /** Bascule vers le Drive de la fiche, qui porte TOUTES les pièces du
   *  dossier (celles du client, celles du cabinet) et les documents
   *  générés. La navigation appartient à la fiche :
   *  cette section ne connaît pas ses voisines. */
  onVoirDossier: () => void;
}) {
  const requeteEtat = useEtatLienDepot(personneId);
  const generation = useGenererLienDepot(personneId);
  const revocation = useRevoquerLienDepot(personneId);

  const etat = requeteEtat.data;

  /* `renouveler: false` PARTOUT SAUF UN CAS : l'écran obtient ou crée le lien
     courant, il n'en remplace jamais un vivant - c'est la règle « un seul lien
     par client, qu'on recopie ». L'exception est le lien vivant dont le jeton
     n'est plus relisible : il n'y a rien à préserver, personne ne peut plus le
     transmettre. */
  const generer = async ({ renouveler = false } = {}) => {
    try {
      await generation.mutateAsync({ renouveler });
      // Le lien s'affiche via le GET d'état, invalidé par la mutation :
      // aucun clair à retenir localement (jeton relisible).
    } catch (e) {
      refus(e, "Le lien n'a pas pu être généré.");
    }
  };

  const revoquer = async () => {
    try {
      await revocation.mutateAsync();
    } catch (e) {
      refus(e, "La révocation a échoué.");
    }
  };

  const { compteRendu, refus } = useCompteRendu();

  const copier = async () => {
    if (!etat?.chemin) return false;
    try {
      await navigator.clipboard.writeText(urlPubliqueDepot(etat.chemin));
    } catch {
      /* Le presse-papier refuse hors HTTPS ou sans permission : le dire à
         côté du bouton, aucun toast ne s'affichant. Et `false` pour que le bouton
         NE confirme PAS. */
      refus(null, "La copie dans le presse-papier a échoué.");
      return false;
    }
  };

  /* ENVOYER LE LIEN PAR MAIL : le serveur prépare le mail (lien vivant, pièces
     encore attendues rangées par rubrique), ouvert dans le circuit du mail
     manuel : aperçu modifiable, envoi depuis la boîte Gmail du CGP, copie, repli
     messagerie. */
  const [mail, setMail] = useState<MailDemande | null>(null);
  const [preparation, setPreparation] = useState(false);
  const preparerMail = async () => {
    if (preparation) return;
    setPreparation(true);
    try {
      setMail(await mailLienDepot(personneId));
    } catch (e) {
      refus(e, "Le mail n'a pas pu être préparé.");
    } finally {
      setPreparation(false);
    }
  };

  const badgeAllume = nbPiecesNouvelles(etat, visitePrecedente) > 0;

  return (
    <Card className="marque-card">
      {/* LE DOSSIER EN HAUT À DROITE, pas en lien souligné en bas de carte après
          la liste des pièces. On y va pour CONSULTER ce qui est arrivé, c'est un
          geste de tête de carte, pas une note de pied. */}
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="typo-card-title flex items-center gap-2">
            <Link2 className="h-4 w-4 text-accent" />Lien de dépôt
            {badgeAllume && etat && (
              <Badge variant="outline" className="border-accent/30 bg-accent/10 text-accent">
                {pieces(etat.nb_pieces_recues)}
              </Badge>
            )}
          </CardTitle>
          {/* TOUS LES GESTES SUR LA LIGNE DU TITRE, à côté de « Pièces du
              dossier » : en pied de carte, sous la liste des pièces, on ne les
              chercherait pas. */}
          <div className="flex flex-wrap items-center gap-2">
            {etat?.etat === "aucun" && (
              <Button size="sm" className="gap-1.5" disabled={generation.isPending} onClick={() => generer()}>
                {generation.isPending
                  ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  : <Link2 className="h-3.5 w-3.5" />}
                {/* Le verbe nu : la carte s'appelle « Lien de dépôt », elle porte
                    l'objet. */}
                Générer
              </Button>
            )}

            {etat?.etat === "expire" && (
              <Button size="sm" className="gap-1.5" disabled={generation.isPending} onClick={() => generer()}>
                {generation.isPending
                  ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  : <Link2 className="h-3.5 w-3.5" />}
                Générer
              </Button>
            )}

            {etat?.etat === "vivant" && (
              <>
                {/* PAS DE « RENOUVELER » : un lien créé se renvoie autant de fois
                    qu'il faut, sans en créer de nouveaux à chaque fois. Un lien
                    par client, qu'on copie et recopie à chaque rendez-vous.

                    Le geste n'est pas perdu, il est devenu explicite : un
                    lien compromis se RÉVOQUE, et la carte propose alors
                    « Générer ». Deux clics au lieu d'un, pour une
                    action qui tuait un lien déjà parti chez le client -
                    c'est le bon prix. */}
                {etat.revocable && (
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        variant="outline" size="sm"
                        className="text-destructive hover:text-destructive"
                        disabled={revocation.isPending}
                      >
                        Révoquer
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Révoquer le lien de dépôt ?</AlertDialogTitle>
                        <AlertDialogDescription>
                          Le client ne peut plus déposer.
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Annuler</AlertDialogCancel>
                        <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" onClick={revoquer}>Révoquer</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                )}
              </>
            )}
            {/* PAS UN `<button>` NATIF : la section vit dans le `fieldset` de
                lecture seule des fiches, qui désactive tout bouton qu'il
                contient. Mener au Drive n'écrit rien : même technique que
                « Ouvrir le bilan conservé ». */}
            <Button asChild variant="outline" size="sm" className="h-7 gap-1.5 text-xs">
              <span
                role="button"
                tabIndex={0}
                onClick={onVoirDossier}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onVoirDossier();
                  }
                }}
              >
                <FolderOpen className="h-3.5 w-3.5" />Pièces du dossier
              </span>
            </Button>
          </div>
        </div>
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      <CardContent className="space-y-3">
        {requeteEtat.isLoading && (
          <div className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />Chargement…
          </div>
        )}

        {requeteEtat.isError && (
          <p className="py-2 text-sm text-destructive">
            {messageErreur(requeteEtat.error, "Erreur lors du chargement du lien de dépôt.")}
          </p>
        )}

        {etat?.etat === "aucun" && (
          <p className="text-sm text-muted-foreground">
            
            Aucun lien de dépôt.
          
          </p>
        )}

        {/* LE LIEN D'ABORD : c'est ce qu'on vient chercher. Il passe au-dessus
            des dates de création et d'ouverture, dans un champ pleine largeur,
            avec son bouton de copie. Aucune phrase ne commente l'état du lien :
            le badge et la date d'expiration le disent. */}
        {etat?.etat === "vivant" && (
          <div className="space-y-2">
            {etat.chemin ? (
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  readOnly
                  aria-label="Lien à transmettre au client"
                  value={urlPubliqueDepot(etat.chemin)}
                  className="h-9 min-w-[16rem] flex-1 text-xs"
                  onFocus={(e) => e.currentTarget.select()}
                />
                {/* « Copier le lien », comme partout ailleurs : aucun autre lien
                    de la carte n'est à distinguer, un suffixe désaccorderait ce
                    bouton de ses jumeaux. */}
                <BoutonGeste
                  icone={Copy}
                  classeIcone="h-3.5 w-3.5"
                  variant="outline"
                  size="sm"
                  className="h-9 gap-1.5 shrink-0"
                  onGeste={copier}
                  title="Copier le lien"
                  aria-label="Copier le lien"
                >
                  Copier
                </BoutonGeste>
                {/* L'OUVRIR, pour le montrer au client en face de soi. Nouvel
                    onglet : la fiche en cours ne se perd pas, et `noreferrer`
                    n'envoie pas l'adresse de l'application au portail public. */}
                <Button asChild variant="outline" size="sm" className="h-9 gap-1.5 shrink-0">
                  <a
                    href={urlPubliqueDepot(etat.chemin)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />Ouvrir
                  </a>
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-9 gap-1.5 shrink-0"
                  disabled={preparation}
                  aria-busy={preparation || undefined}
                  onClick={() => void preparerMail()}
                >
                  {preparation
                    ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                    : <Mail className="h-3.5 w-3.5" aria-hidden />}
                  Envoyer par mail
                </Button>
              </div>
            ) : (
              /* LE JETON N'EST PAS RELISIBLE : UN GESTE, PAS UNE PHRASE.

                 Le lien ne PEUT pas être affiché ici, et ce n'est pas un
                 choix d'écran : la base ne garde du jeton qu'une empreinte
                 (`jeton_empreinte`, un hachage) et une copie chiffrée
                 (`jeton_chiffre`). Sans clé au moment de la création (cas
                 possible sur un poste de développement), la copie chiffrée est
                 nulle, et l'empreinte ne se remonte pas. Aucun serveur ne peut
                 rendre ce lien, pas même en base : c'est le prix de ne pas
                 stocker en clair un jeton qui ouvre le dossier d'un client.

                 Un paragraphe pour expliquer ça n'aide personne. Le bouton
                 refait le lien en un clic - et le suivant s'affiche, se
                 copie et s'ouvre normalement. */
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  className="h-9 gap-1.5"
                  disabled={generation.isPending}
                  onClick={() => generer({ renouveler: true })}
                >
                  {generation.isPending
                    ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    : <Link2 className="h-3.5 w-3.5" />}
                  Générer un nouveau lien
                </Button>
              </div>
            )}
            {/* NI ÉCHÉANCE, NI SÉPARATEURS : le lien n'expire jamais, c'est le
                cabinet qui le révoque. Une date de fin annoncerait une mort qui
                n'a pas lieu, et un point médian empilerait des mentions. Reste la
                seule information qui bouge : la dernière ouverture. */}
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <span className="marque-badge marque-badge-success">Lien actif</span>
              <span>
                {etat.ouvert_le
                  ? `Ouvert le ${dateCourte(etat.ouvert_le)}`
                  : "Jamais ouvert"}
              </span>
              {etat.nb_pieces_recues > 0 && (
                <span>
                  {pieces(etat.nb_pieces_recues)}, dernière le{" "}
                  {dateCourte(etat.derniere_piece_le)}
                </span>
              )}
            </p>
          </div>
        )}

        {etat?.etat === "expire" && (
          <div className="space-y-1.5">
            {/* Mention explicite de l'expiration. */}
            <p className="text-sm font-medium text-destructive">
              Lien expiré depuis le {dateCourte(etat.expire_le)}.
            </p>
            {etat.nb_pieces_recues > 0 && (
              <p className="text-xs text-muted-foreground">
                {pieces(etat.nb_pieces_recues)} via ce lien · dernière le{" "}
                {dateCourte(etat.derniere_piece_le)}
              </p>
            )}
          </div>
        )}

        {/* La checklist du référentiel entier, à cocher par le CGP
            (migration 0147) : remplace la liste figée de ce que le calcul par
            étape réclamait. Indépendante de l'état du lien : le choix se pose
            même sans lien vivant, il n'attend que d'être transmis. */}
        <div className="space-y-1.5 pt-2 border-t">
          <p className="text-xs font-medium">Pièces à déposer</p>
          <PiecesDemandeesSelecteur personneId={personneId} />
        </div>
        {etat && etat.nb_pieces_recues > 0
          && requeteEtat.data?.pieces_manquantes?.length === 0 && (
          <p className="flex items-center gap-2 pt-2 border-t text-xs text-[hsl(var(--marque-success))]">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
            Toutes les pièces demandées sont au dossier.
          </p>
        )}

      </CardContent>
      {mail && <ModaleMailPrerempli mails={[mail]} onFermer={() => setMail(null)} />}
    </Card>
  );
}
