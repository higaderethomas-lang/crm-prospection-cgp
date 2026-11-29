/**
 * Compte Yousign du cabinet : un compte par cabinet, partagé par ses
 * conseillers, réglé par le titulaire seul. Rubrique « Signature
 * électronique » du rail Mon compte. Sans rapport avec
 * `CarteSignature.tsx`, qui règle la signature des e-mails.
 *
 * En-tête, bloc d'état en grille, gestes
 * outline, erreur en `text-destructive`, `CompteRendu` pour un succès qui ne
 * laisse pas de trace. Les refus du serveur sont déjà rédigés pour le
 * titulaire : ils passent tels quels. Le mot de passe ne vit que dans l'état
 * local du formulaire, vidé au succès ; le serveur ne le rend jamais.
 */
import { useState } from "react";
import { Loader2, PenLine } from "lucide-react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { MarqueToutLeCabinet } from "@/components/reglages/MarqueToutLeCabinet";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { ApiError } from "@/lib/api-core";
import type { EspaceYousign } from "@/lib/api-yousign";
import { messageErreur } from "@/lib/erreurs";
import { refusEmail } from "@/lib/saisie-contact";
import { dateCourte } from "@/lib/formats";
import {
  useCompteYousign, useEnregistrerCompteYousign, useSupprimerCompteYousign,
  useTesterCompteYousign,
} from "@/hooks/useCompteYousign";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonConnecter } from "@/components/commun/ActionsCommunes";

export function CarteCompteYousign() {
  const { data, isLoading, isError, error, refetch } = useCompteYousign();
  const enregistrerM = useEnregistrerCompteYousign();
  const testerM = useTesterCompteYousign();
  const supprimerM = useSupprimerCompteYousign();
  const { compteRendu, fait, effacer } = useCompteRendu();
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [consentement, setConsentement] = useState(false);
  /* Non nul après un 409 `espace_a_choisir` (ou un 422 `espace_inconnu`) :
     les espaces du compte, à choisir avant de renvoyer le même corps. */
  const [espaces, setEspaces] = useState<EspaceYousign[] | null>(null);
  const [espaceChoisi, setEspaceChoisi] = useState("");
  const [modification, setModification] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  const viderFormulaire = () => {
    setEmail("");
    setMotDePasse("");
    setConsentement(false);
    setEspaces(null);
    setEspaceChoisi("");
  };

  const connecter = async () => {
    setErreur(null);
    effacer();
    try {
      await enregistrerM.mutateAsync({
        email: email.trim(),
        mot_de_passe: motDePasse,
        workspace_id: espaceChoisi || null,
        consentement,
      });
      viderFormulaire();
      setModification(false);
      // Le mot de passe vient de partir au serveur : il ne doit pas traîner
      // plus longtemps que nécessaire dans les `variables` de la mutation.
      enregistrerM.reset();
    } catch (e) {
      /* L'ESPACE SE CHOISIT PUIS LE MÊME CORPS REPART. `e.message` et non
         `messageErreur` : `espace_inconnu` est un 422 dont `details` porte une
         LISTE d'objets, que `messageErreur` déplierait en « [object Object] ».
         E-mail, mot de passe et case restent saisis. */
      if (e instanceof ApiError && (e.code === "espace_a_choisir" || e.code === "espace_inconnu")) {
        // Liste vide ou absente : `null`, pas `[]` - sinon le Select
        // resterait vide et « Connecter » grisé pour toujours.
        const liste = (e.details as { espaces?: EspaceYousign[] } | undefined)?.espaces ?? [];
        setEspaces(liste.length ? liste : null);
        setEspaceChoisi("");
        setErreur(e.message);
        return false;
      }
      setErreur(messageErreur(e, "L'enregistrement du compte Youtrust (Yousign) a échoué."));
      return false;
    }
  };

  const tester = async () => {
    setErreur(null);
    effacer();
    try {
      const resultat = await testerM.mutateAsync();
      if (resultat.etat === "connecte") fait("Connexion à Youtrust (Yousign) vérifiée.");
      // `a_reconnecter` : l'état est déjà écrit au cache et son message
      // s'affiche dans le bloc d'état ; un second message ferait doublon.
    } catch (e) {
      setErreur(messageErreur(e, "Le test de la connexion a échoué."));
    }
  };

  const supprimer = async () => {
    setErreur(null);
    effacer();
    try {
      await supprimerM.mutateAsync();
      viderFormulaire();
      setModification(false);
    } catch (e) {
      setErreur(messageErreur(e, "La suppression du compte Youtrust (Yousign) a échoué."));
    }
  };

  const formulaireVisible = Boolean(data?.modifiable && (!data.configure || modification));
  // Une adresse sans forme d'adresse laisserait « Connecter » actif :
  // le défaut se dit sous le champ, avant tout appel.
  const refusAdresse = refusEmail(email);
  const pret = email.trim() !== "" && !refusAdresse && motDePasse !== "" && consentement
    && (espaces === null || espaceChoisi !== "");

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <PenLine className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Signature électronique</CardTitle>
          <MarqueToutLeCabinet cabinetNom={data?.cabinet_nom} />
        </div>
        <p className="text-sm text-muted-foreground">
          Prérequis : compte Youtrust (Yousign) à mot de passe, sans double
          authentification.
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        {isLoading ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement du compte…</span>
            <Skeleton className="h-4 w-full max-w-sm" />
            <Skeleton className="h-4 w-2/3 max-w-xs" />
          </div>
        ) : isError ? (
          error instanceof ApiError && error.code === "aucun_cabinet" ? (
            // Un rattachement, pas une panne : réessayer ne changerait rien.
            <p className="text-sm text-muted-foreground">{error.message}</p>
          ) : (
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-destructive">
                {messageErreur(error, "L'état du compte Youtrust (Yousign) n'a pas pu être chargé.")}
              </p>
              <Button variant="outline" size="sm" onClick={() => void refetch()}>
                Réessayer
              </Button>
            </div>
          )
        ) : data && !data.configure ? (
          <p className="text-sm text-muted-foreground">
            Aucun compte enregistré.
          </p>
        ) : data ? (
          <div className="space-y-2">
            <div className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1 text-sm">
              <span className="text-muted-foreground">Statut</span>
              <span>
                {data.etat === "connecte" ? (
                  <span className="marque-badge marque-badge-success">Connecté</span>
                ) : (
                  <span className="marque-badge marque-badge-warning">À reconnecter</span>
                )}
              </span>
              <span className="text-muted-foreground">Compte</span>
              <span className="font-mono">{data.email_masque ?? "-"}</span>
              <span className="text-muted-foreground">Espace de travail</span>
              <span>{data.espace?.nom ?? "-"}</span>
              <span className="text-muted-foreground">Dernier contrôle</span>
              <span>{dateCourte(data.dernier_controle_le)}</span>
              {data.consentement_par && (
                <>
                  <span className="text-muted-foreground">Autorisé par</span>
                  <span>{`${data.consentement_par}, le ${dateCourte(data.consentement_le)}`}</span>
                </>
              )}
            </div>
            {data.etat === "a_reconnecter" && data.message && (
              <p className="text-sm text-destructive">{data.message}</p>
            )}
          </div>
        ) : null}

        {data && !data.modifiable && (
          <p className="text-sm text-muted-foreground">
            Modifiable par le titulaire seul.
          </p>
        )}

        {data?.modifiable && data.configure && !modification && (
          <div className="flex items-center gap-2">
            <Button
              variant="outline" size="sm"
              onClick={() => void tester()}
              disabled={testerM.isPending}
            >
              {testerM.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Tester la connexion"}
            </Button>
            <Button
              variant="outline" size="sm"
              onClick={() => { setErreur(null); effacer(); setModification(true); }}
            >
              Modifier
            </Button>
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="outline" size="sm" disabled={supprimerM.isPending}>
                  {supprimerM.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Supprimer"}
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Supprimer le compte Youtrust (Yousign) du cabinet ?</AlertDialogTitle>
                  <AlertDialogDescription>
                    Les documents se signeront hors outil.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Annuler</AlertDialogCancel>
                  {/* Rouge : suppression du compte du cabinet. */}
                  <AlertDialogAction
                    className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                    onClick={() => void supprimer()}
                  >
                    Supprimer
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        )}

        {formulaireVisible && (
          <div className="max-w-md space-y-4">
            <div className="space-y-2">
              <Label htmlFor="yousign-email">E-mail du compte Youtrust (Yousign)</Label>
              <Input
                id="yousign-email"
                type="email"
                autoComplete="off"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={refusAdresse ? true : undefined}
                aria-describedby={refusAdresse ? "yousign-email-erreur" : undefined}
              />
              {refusAdresse && (
                <p id="yousign-email-erreur" className="typo-erreur-champ">{refusAdresse}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="yousign-mot-de-passe">Mot de passe du compte Youtrust (Yousign)</Label>
              {/* `new-password` : sans lui, le navigateur propose d'y coller
                  le mot de passe de connexion à l'application. */}
              <Input
                id="yousign-mot-de-passe"
                type="password"
                autoComplete="new-password"
                value={motDePasse}
                onChange={(e) => setMotDePasse(e.target.value)}
              />
            </div>
            {espaces !== null && (
              <div className="space-y-2">
                <Label htmlFor="yousign-espace">Espace de travail</Label>
                <Select value={espaceChoisi} onValueChange={setEspaceChoisi}>
                  <SelectTrigger id="yousign-espace" aria-label="Espace de travail">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {espaces.map((espace) => (
                      <SelectItem key={espace.id} value={espace.id}>{espace.nom}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            <div className="flex items-start gap-2">
              <Checkbox
                id="yousign-consentement"
                checked={consentement}
                onCheckedChange={(v) => setConsentement(v === true)}
              />
              <Label htmlFor="yousign-consentement" className="text-sm font-normal leading-snug">
                J'autorise CRM Prospection à utiliser ce compte Youtrust (Yousign) pour le cabinet
              </Label>
            </div>
            {erreur && <p className="text-sm text-destructive">{erreur}</p>}
            <div className="flex items-center gap-2">
              <BoutonConnecter
                onClick={connecter}
                enCours={enregistrerM.isPending}
                disabled={!pret}
                size="default"
              />
              {modification && (
                <Button
                  variant="outline"
                  onClick={() => { viderFormulaire(); setErreur(null); setModification(false); }}
                >
                  Annuler
                </Button>
              )}
            </div>
          </div>
        )}

        {/* Formulaire fermé : les seuls gestes possibles sont Tester et
            Supprimer, dont l'erreur reste ici. Formulaire ouvert : l'erreur
            de Connecter est déjà affichée dans le bloc `max-w-md` ci-dessus. */}
        {!formulaireVisible && erreur && <p className="text-sm text-destructive">{erreur}</p>}
        <CompteRendu valeur={compteRendu} />
      </CardContent>
    </Card>
  );
}
