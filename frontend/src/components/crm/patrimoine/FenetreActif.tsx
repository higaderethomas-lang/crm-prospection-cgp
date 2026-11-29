/**
 * LA FENÊTRE D'UN ACTIF : « Ajouter » l'ouvre sur une ligne neuve, un clic sur
 * la ligne de résumé la rouvre pour voir ou modifier le détail.
 *
 * La saisie s'écrit au fil de l'eau, comme partout dans la fiche :
 * l'enregistrement automatique reste le seul chemin vers le serveur, et la
 * forme du bilan ne change pas. « Enregistrer » ferme la fenêtre et laisse la
 * ligne de résumé. Sur une ligne NEUVE, « Annuler » la retire ; une ligne neuve
 * restée vide se retire aussi à la fermeture (l'appelant en juge, `surFermer`).
 *
 * Le focus revient à la ligne (`idLigne`), y compris pour un actif qu'on vient
 * d'ajouter, dont le bouton « Ajouter » n'est pas la ligne.
 *
 * La fenêtre se pose hors du `fieldset` de la fiche (portail) : la lecture
 * seule lui est redonnée ici.
 *
 * « Enregistrer » ne s'active qu'une fois le type et le montant (ou la
 * valorisation) saisis (`enregistrable`, l'appelant en juge). Tant que l'actif
 * est incomplet, un clic hors de la fenêtre ne la ferme pas (la saisie n'est pas
 * perdue sur un geste distrait) : plus d'actif sans montant dans la liste.
 *
 * Échap et la croix ne perdent jamais une saisie. Incomplet, l'actif reste ouvert
 * s'il porte une saisie que la fermeture retirerait (`aPerdre` : une ligne neuve
 * saisie au-delà de son type, prêt compris ; une ligne existante modifiée depuis
 * l'ouverture) ; sinon Échap et la croix valent « Annuler ». « Annuler » retire
 * une ligne neuve, et rend une ligne existante telle qu'à l'ouverture (l'appelant
 * garde la ligne d'avant) ; sur une ligne existante, il ne s'offre que tant
 * qu'elle est incomplète : complète, elle se ferme en gardant la saisie, faite au
 * fil de l'eau. Une ligne d'avant sans montant se lit, et se quitte, sans rien
 * écrire.
 *
 * La note du CGP (`note`), tout en bas, après les champs principaux ; masquée en
 * « Présentation client ».
 *
 * Le gabarit commun (`GabaritFenetre`) : le pied reste visible, seul le corps
 * défile. L'aide du pied ne dit que ce qui manque encore (`manquants`), et
 * part quand tout est saisi. Le pied commun (`PiedFenetre`) est le même que
 * ceux du crédit et du revenu.
 */
import { useRef, useState, type ReactNode } from "react";

import { useModePresentation } from "@/components/commun/ModePresentation";
import {
  CORPS_FENETRE, ENTETE_FENETRE, FENETRE_SAISIE, PiedFenetre, resteASaisir,
} from "@/components/commun/GabaritFenetre";
import { ChampNote } from "@/components/crm/patrimoine/ChampNote";
import { ConfirmationSuppression } from "@/components/crm/patrimoine/LigneActif";
import { focaliserApresSuppression, placeDeLaLigne, type PlaceDeLigne } from "@/lib/focus-suppression";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

export function FenetreActif({
  titre, description, idLigne, neuf, lectureSeule, children, surFermer, surSupprimer, surBlur,
  enregistrable = true, manquants, aPerdre = false, note,
}: {
  titre: string;
  description?: string;
  idLigne: string;
  neuf: boolean;
  lectureSeule: boolean;
  children: ReactNode;
  /** `annuler` : la ligne neuve part, la ligne existante revient à son état d'ouverture ;
   *  `enregistrer` : la fenêtre se ferme, la saisie gardée. */
  surFermer: (raison: "enregistrer" | "annuler") => void;
  /** La corbeille de la fenêtre (« où l'on peut supprimer le bien »). */
  surSupprimer?: () => void;
  surBlur?: () => void;
  /** Faux tant que le type et le montant ne sont pas saisis. */
  enregistrable?: boolean;
  /** Ce qui manque encore ; donné, il fait `enregistrable` et l'aide du pied. */
  manquants?: { type: boolean; montant: boolean };
  /** Vrai si fermer l'actif incomplet retirerait une saisie : Échap et la croix ne le ferment pas. */
  aPerdre?: boolean;
  /** La note de l'actif ; absente, pas de champ (disponibilités). */
  note?: { valeur: string; surMaj: (valeur: string) => void };
}) {
  const [confirmer, setConfirmer] = useState(false);
  // La note de l'actif, annotation interne, est masquée en présentation client.
  const presentation = useModePresentation();
  /* Supprimé depuis la fenêtre : le focus suit la même règle que la corbeille
     de la ligne, la ligne n'étant plus là. */
  const apresSuppression = useRef<PlaceDeLigne | null>(null);
  const pret = manquants ? !manquants.type && !manquants.montant : enregistrable;
  const incomplet = !pret && !lectureSeule;
  const aSaisir = incomplet ? resteASaisir("Type", manquants?.type ?? true, manquants?.montant ?? true) : null;
  return (
    <Dialog
      open
      onOpenChange={(ouvert) => {
        if (ouvert) return;
        if (!incomplet) surFermer("enregistrer");
        else if (!aPerdre) surFermer("annuler");
      }}
    >
      <DialogContent
        className={FENETRE_SAISIE}
        onCloseAutoFocus={(e) => {
          if (apresSuppression.current) {
            if (focaliserApresSuppression(apresSuppression.current)) e.preventDefault();
            apresSuppression.current = null;
            return;
          }
          const ligne = document.getElementById(idLigne);
          if (ligne) { e.preventDefault(); ligne.focus({ preventScroll: true }); }
        }}
        onBlur={surBlur}
        onInteractOutside={(e) => { if (incomplet) e.preventDefault(); }}
        {...(description ? {} : { "aria-describedby": undefined })}
      >
        <DialogHeader className={ENTETE_FENETRE}>
          <DialogTitle>{titre}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <div className={CORPS_FENETRE} data-testid="corps-fenetre">
          <fieldset disabled={lectureSeule} className="min-w-0 space-y-4">
            {children}
            {note && !presentation && <ChampNote valeur={note.valeur} surMaj={note.surMaj} />}
          </fieldset>
        </div>
        {/* Le pied commun. Pas d'« Annuler » sur une ligne existante
            complète : sa saisie est déjà écrite ; la place reste la même. */}
        <PiedFenetre
          lectureSeule={lectureSeule}
          surSupprimer={surSupprimer && !neuf ? () => setConfirmer(true) : undefined}
          surAnnuler={neuf || incomplet ? () => surFermer("annuler") : undefined}
          surEnregistrer={() => surFermer("enregistrer")}
          enregistrable={!incomplet}
          aSaisir={aSaisir}
          idAide={`${idLigne}-requis`}
        />
        {surSupprimer && (
          <ConfirmationSuppression
            ouverte={confirmer} surFermer={() => setConfirmer(false)}
            surConfirmer={() => { setConfirmer(false); apresSuppression.current = placeDeLaLigne(idLigne); surSupprimer(); }}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
