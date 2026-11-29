/**
 * Le mail de demande de pièces, ouvert prérempli dans le
 * circuit du mail manuel de l'application : aperçu éditable, envoi depuis la
 * boîte Gmail du CGP (`POST /personnes/{id}/mails`), copie, et le
 * repli `mailto:` quand la boîte n'est pas connectée.
 *
 * Un lien de dépôt est personnel : plusieurs destinataires, un mail chacun,
 * lus l'un après l'autre.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Copy, Loader2, Mail, Send } from "lucide-react";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { clesCrm } from "@/hooks/useCrm";
import { useEnvoiMailManuel } from "@/hooks/useEnvoiMailManuel";
import { lienMailto } from "@/lib/mail-rdv";
import type { MailDemande } from "@/lib/api-lien-depot";

function UnMail({
  mail, titre, dernier, onSuivant,
}: {
  mail: MailDemande;
  titre: string;
  dernier: boolean;
  onSuivant: () => void;
}) {
  const qc = useQueryClient();
  const destinataire = mail.destinataires[0] ?? "";
  const [sujet, setSujet] = useState(mail.sujet);
  const [corps, setCorps] = useState(mail.corps);
  const { envoi, refusBoite, refusEnvoi: refus, envoyer: envoyerLeMail, copier: copierLeMail } =
    useEnvoiMailManuel(mail.personne_id);

  const envoyer = async () => {
    if (!destinataire) return;
    const trace = await envoyerLeMail({ destinataire, sujet, corps }, () => {
      // Le lien de dépôt porte la date de départ du dernier mail.
      void qc.invalidateQueries({ queryKey: clesCrm.lienDepot(mail.personne_id) });
    });
    if (trace) onSuivant();
  };

  const copier = async () => {
    await copierLeMail(sujet, corps);
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2">
          <Mail className="h-5 w-5 text-accent" />
          {titre}
        </DialogTitle>
        <DialogDescription>
          À :{" "}
          {destinataire
            ? <span className="font-medium text-foreground">{destinataire}</span>
            : "aucune adresse mail connue : copiez le message."}
        </DialogDescription>
      </DialogHeader>
      <div className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="mail-demande-sujet" className="text-xs">Sujet</Label>
          <Input
            id="mail-demande-sujet" value={sujet} className="h-9"
            onChange={(e) => setSujet(e.target.value)}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="mail-demande-corps" className="text-xs">Message</Label>
          <Textarea
            id="mail-demande-corps" value={corps} rows={14}
            className="text-sm leading-relaxed"
            onChange={(e) => setCorps(e.target.value)}
          />
        </div>
        {refusBoite && (
          <p className="text-xs text-muted-foreground">
            {refusBoite}{" "}
            <Link to="/reglages?section=mails&rubrique=boite-gmail" className="underline">
              Ouvrir les Réglages
            </Link>
            .
          </p>
        )}
        {refus && <p className="typo-erreur-champ">{refus}</p>}
      </div>
      <DialogFooter className="gap-2">
        <Button type="button" variant="outline" className="gap-1.5" onClick={() => void copier()}>
          <Copy className="h-3.5 w-3.5" />
          Copier
        </Button>
        {(refusBoite || refus) && destinataire && (
          <Button asChild variant="outline" className="gap-1.5">
            <a href={lienMailto({ destinataire, sujet, corps })} title="Ouvrir dans la messagerie">
              <Mail className="h-3.5 w-3.5" />
              Ouvrir
            </a>
          </Button>
        )}
        {!dernier && (
          <Button type="button" variant="ghost" onClick={onSuivant}>Passer au suivant</Button>
        )}
        <Button type="button" className="gap-1.5" disabled={!destinataire || envoi} onClick={() => void envoyer()}>
          {envoi ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
          Envoyer
        </Button>
      </DialogFooter>
    </>
  );
}

export function ModaleMailPrerempli({
  mails, onFermer,
}: {
  mails: MailDemande[];
  onFermer: () => void;
}) {
  const [index, setIndex] = useState(0);
  const mail = mails[index];
  if (!mail) return null;
  const dernier = index >= mails.length - 1;
  const titre = mails.length > 1 ? `Mail ${index + 1} sur ${mails.length}` : "Demande de pièces";
  return (
    <Dialog open onOpenChange={(ouvert) => { if (!ouvert) onFermer(); }}>
      <DialogContent className="sm:max-w-3xl">
        <UnMail
          key={index} mail={mail} titre={titre} dernier={dernier}
          onSuivant={() => (dernier ? onFermer() : setIndex(index + 1))}
        />
      </DialogContent>
    </Dialog>
  );
}
