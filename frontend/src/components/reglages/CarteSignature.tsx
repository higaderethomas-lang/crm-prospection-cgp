/**
 * Carte « Signature de mail » des Réglages.
 *
 * LE CGP N'ÉCRIT PAS DE HTML : il remplit des champs, le serveur assemble.
 * Cet écran est donc un formulaire, pas un éditeur riche. Deux raisons, les
 * mêmes qu'au back : un éditeur WYSIWYG produirait du balisage qu'aucune
 * boîte mail ne rendrait pareil, et un champ HTML brut demanderait au CGP
 * d'écrire du HTML.
 *
 * L'APERÇU EST CELUI DU SERVEUR, jamais une imitation locale. Le back rend
 * `signature.html` : exactement ce qui partira dans le mail. Le réassembler
 * en TypeScript aurait créé une deuxième vérité qui aurait divergé au
 * premier correctif de gabarit. Conséquence assumée et dite à l'écran :
 * l'aperçu se met à jour à l'enregistrement, pas à la frappe.
 *
 * Il s'affiche dans une iframe `sandbox` : le HTML vient de notre
 * assembleur, qui échappe tout, mais un aperçu isolé garantit qu'aucun
 * script ne s'exécuterait dans la session du CGP même si l'assembleur
 * régressait un jour. C'est aussi ce que fait une boîte mail.
 */
import { useRef, useState } from "react";
import { ChevronUp, ImagePlus, Info, Loader2, PenLine, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import type {
  SignatureMail, SignatureStructuree,
} from "@/lib/api-reglages";
import { messageErreur } from "@/lib/erreurs";
import { refusAdresseHttp, refusEmail, refusTelephone } from "@/lib/saisie-contact";
import {
  usePoserSignatureMail, usePoserSignatureStructuree,
  useReinitialiserSignatureMail, useSupprimerSignatureStructuree,
  useTeleverserImageSignature,
} from "@/hooks/useReglages";
import { BoutonEnregistrer } from "@/components/commun/ActionsCommunes";
import { ConfirmationGeste } from "@/components/commun/ConfirmationGeste";

/** Formats acceptés par le back (magic bytes). Le SVG en est absent
 *  et le restera : c'est un document XML qui porte du script. */
const FORMATS_IMAGE = "image/png,image/jpeg,image/gif,image/webp";

const SIGNATURE_VIDE: SignatureStructuree = {
  nom: "",
  titres: [],
  photo_url: "",
  logo_url: "",
  email: "",
  telephone: "",
  adresse: "",
  site_web: "",
  liens_sociaux: [],
  distinction: null,
  mentions_legales: "",
};

const DISTINCTION_VIDE = { surtitre: "", titre: "", sous_titre: "" };

/** Marque « personnalisé » / « par défaut » d'un réglage : le CGP doit
 *  savoir d'un coup d'oeil s'il lit son texte ou celui par défaut. Définie
 *  ici et importée par `CartesMailsRdv` : une seule formulation, sinon les
 *  deux marques du même écran finissent par ne plus se dire pareil. */
export function EtatPersonnalisation({ personnalise }: { personnalise: boolean }) {
  return (
    <Badge variant={personnalise ? "default" : "outline"} className="shrink-0">
      {personnalise ? "Personnalisé" : "Par défaut"}
    </Badge>
  );
}

/** Les champs de la signature dans les mots de l'écran : un refus 422 du
 *  serveur nomme le champ technique (`site_web`), le conseiller lit « Site
 *  web » au-dessus de sa saisie. */
const LIBELLES_SIGNATURE: Record<string, string> = {
  nom: "Nom affiché",
  titres: "Titres et fonctions",
  photo_url: "Photo du conseiller",
  logo_url: "Logo",
  email: "E-mail",
  telephone: "Téléphone",
  adresse: "Adresse",
  site_web: "Site web",
  libelle: "Réseau social",
  url: "Lien du réseau",
  surtitre: "Mention du haut",
  titre: "Intitulé",
  sous_titre: "Mention du bas",
  mentions_legales: "Mentions légales",
};

/** Ce que le serveur refuserait dans l'e-mail et le téléphone, dit
 *  sous le champ avant l'envoi. Seule une valeur MODIFIÉE se juge : une
 *  signature enregistrée avant ce contrôle s'affiche telle quelle et
 *  n'empêche pas d'enregistrer le reste. */
function refusSaisie(
  champs: SignatureStructuree,
  enregistree: SignatureStructuree | null,
): { email: string | null; telephone: string | null; site_web: string | null } {
  return {
    email: champs.email !== (enregistree?.email ?? "") ? refusEmail(champs.email) : null,
    telephone:
      champs.telephone !== (enregistree?.telephone ?? "") ? refusTelephone(champs.telephone) : null,
    site_web:
      champs.site_web !== (enregistree?.site_web ?? "") ? refusAdresseHttp(champs.site_web) : null,
  };
}

function Champ({
  id, libelle, valeur, onChange, placeholder, aide, erreur,
}: {
  id: string;
  libelle: string;
  valeur: string;
  onChange: (v: string) => void;
  placeholder?: string;
  aide?: string;
  erreur?: string | null;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-xs">{libelle}</Label>
      <Input
        id={id}
        value={valeur}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="h-9"
        aria-invalid={erreur ? true : undefined}
        aria-describedby={erreur ? `${id}-erreur` : undefined}
      />
      {aide && <p className="text-xs text-muted-foreground">{aide}</p>}
      {erreur && <p id={`${id}-erreur`} className="typo-erreur-champ">{erreur}</p>}
    </div>
  );
}

/** Dépôt d'une image : le serveur rend une URL publique stable,
 *  qu'on repose dans le champ. Tant que les champs ne sont pas
 *  enregistrés, l'image déposée ne signe encore rien. */
function ChampImage({
  id, libelle, url, onChange, aide, infobulle,
}: {
  id: string;
  libelle: string;
  url: string;
  onChange: (url: string) => void;
  aide?: string;
  /** Information sans autre support, portée par une icône à côté du libellé. */
  infobulle?: string;
}) {
  const televerserM = useTeleverserImageSignature();
  const [erreur, setErreur] = useState<string | null>(null);
  const champFichier = useRef<HTMLInputElement>(null);

  const deposer = async (fichier: File | undefined) => {
    if (!fichier) return;
    setErreur(null);
    try {
      const image = await televerserM.mutateAsync(fichier);
      onChange(image.url);
    } catch (e) {
      // Le back nomme le refus (413 trop lourde, 415 format) : son message
      // s'affiche tel quel, c'est lui qui dit quoi corriger.
      setErreur(messageErreur(e, "Le dépôt de l'image a échoué."));
    } finally {
      // Le même fichier redéposé après une erreur ne déclenche pas
      // `change` si la valeur de l'input n'est pas remise à zéro.
      if (champFichier.current) champFichier.current.value = "";
    }
  };

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-1">
        <Label htmlFor={id} className="text-xs">{libelle}</Label>
        {infobulle && (
          <TooltipProvider>
            <Tooltip>
              <TooltipTrigger
                type="button"
                aria-label={infobulle}
                className="inline-flex cursor-help rounded-sm text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Info className="h-3 w-3" />
              </TooltipTrigger>
              <TooltipContent className="max-w-xs">
                <p className="text-xs">{infobulle}</p>
              </TooltipContent>
            </Tooltip>
          </TooltipProvider>
        )}
      </div>
      <div className="flex items-center gap-2">
        <Input
          id={id}
          ref={champFichier}
          type="file"
          accept={FORMATS_IMAGE}
          onChange={(e) => void deposer(e.target.files?.[0])}
          className="h-9 text-xs"
        />
        {televerserM.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
        {url && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onChange("")}
            aria-label={`Retirer ${libelle.toLowerCase()}`}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        )}
      </div>
      {url && (
        <p className="truncate text-xs text-muted-foreground" title={url}>
          Image en place : <span className="font-mono">{url}</span>
        </p>
      )}
      {aide && <p className="text-xs text-muted-foreground">{aide}</p>}
      {erreur && <p className="text-sm text-destructive">{erreur}</p>}
    </div>
  );
}

/** Liste de champs texte ajoutables (titres). Bornée à 6 comme au back. */
function ListeTitres({
  titres, onChange,
}: { titres: string[]; onChange: (t: string[]) => void }) {
  return (
    // `flex flex-col` et pas `space-y-*` : le Label est un <label> et le
    // bouton d'ajout un <button>, deux éléments EN LIGNE. Tant qu'aucune
    // rangée (un bloc) ne s'intercale entre eux - c'est-à-dire tant que la
    // liste est vide - les marges verticales ne les séparent pas et ils se
    // chevauchent. L'étirement par défaut de
    // la colonne est GARDÉ : les rangées de saisie doivent prendre toute la
    // largeur, seul le bouton se recadre (`self-start`).
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs">Titres et fonctions</Label>
      {titres.map((titre, index) => (
        <div key={index} className="flex items-center gap-2">
          <Input
            value={titre}
            aria-label={`Titre ${index + 1}`}
            onChange={(e) =>
              onChange(titres.map((t, i) => (i === index ? e.target.value : t)))
            }
            className="h-9"
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label={`Retirer le titre ${index + 1}`}
            onClick={() => onChange(titres.filter((_, i) => i !== index))}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      {titres.length < 6 && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => onChange([...titres, ""])}
        >
          <Plus className="mr-1 h-3 w-3" />Ajouter un titre
        </Button>
      )}
    </div>
  );
}

function ListeReseaux({
  liens, onChange,
}: {
  liens: SignatureStructuree["liens_sociaux"];
  onChange: (l: SignatureStructuree["liens_sociaux"]) => void;
}) {
  return (
    // Même raison qu'au-dessus (ListeTitres) : sans réseau saisi, le label
    // et le bouton d'ajout se chevauchaient.
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs">Réseaux sociaux</Label>
      {liens.map((lien, index) => (
        <div key={index} className="flex items-center gap-2">
          <Input
            value={lien.libelle}
            aria-label={`Réseau ${index + 1}`}
            placeholder="LinkedIn"
            onChange={(e) =>
              onChange(
                liens.map((l, i) =>
                  i === index ? { ...l, libelle: e.target.value } : l,
                ),
              )
            }
            className="h-9 w-32"
          />
          <Input
            value={lien.url}
            aria-label={`Lien du réseau ${index + 1}`}
            placeholder="https://..."
            onChange={(e) =>
              onChange(
                liens.map((l, i) =>
                  i === index ? { ...l, url: e.target.value } : l,
                ),
              )
            }
            className="h-9"
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label={`Retirer le réseau ${index + 1}`}
            onClick={() => onChange(liens.filter((_, i) => i !== index))}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      {liens.length < 6 && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => onChange([...liens, { libelle: "", url: "" }])}
        >
          <Plus className="mr-1 h-3 w-3" />Ajouter un réseau
        </Button>
      )}
    </div>
  );
}

/** Mentions légales : REPRISES DU CABINET tant que le CGP n'écrit pas les
 *  siennes.
 *
 *  Ce sont les mêmes pour tous les conseillers d'un cabinet (obligation
 *  réglementaire) et elles sont déjà en base : les faire ressaisir par
 *  chacun produirait N versions divergentes de la même obligation.
 *
 *  LE TEXTE HÉRITÉ N'ENTRE JAMAIS DANS LE CHAMP. Le préremplir aurait figé
 *  une copie à l'enregistrement, et un renouvellement de RCP ne l'aurait
 *  plus atteinte : c'est exactement ce que la reprise supprime. Le champ
 *  reste vide, le serveur recompose à chaque envoi. */
function ChampMentionsLegales({
  valeur, mentionsCabinet, onChange,
}: {
  valeur: string;
  mentionsCabinet: string | undefined;
  onChange: (v: string) => void;
}) {
  const [ecrire, setEcrire] = useState(false);

  if (!valeur.trim() && mentionsCabinet && !ecrire) {
    return (
      <div className="space-y-1.5">
        <Label className="text-xs">Mentions légales</Label>
        <div className="rounded-md border bg-muted/40 p-3">
          <p className="text-xs font-medium">Reprises de votre cabinet</p>
          <p className="mt-1 whitespace-pre-line text-xs text-muted-foreground">
            {mentionsCabinet}
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setEcrire(true)}
        >
          Écrire mes propres mentions
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <Label htmlFor="signature-mentions" className="text-xs">
        Mentions légales
      </Label>
      <Textarea
        id="signature-mentions"
        value={valeur}
        onChange={(e) => onChange(e.target.value)}
        rows={5}
        className="text-sm"
      />
      {mentionsCabinet ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => {
            onChange("");
            setEcrire(false);
          }}
        >
          Revenir aux mentions de mon cabinet
        </Button>
      ) : null}
    </div>
  );
}

function FormulaireSignature({
  champs, mentionsCabinet, maj, refus,
}: {
  champs: SignatureStructuree;
  mentionsCabinet: string | undefined;
  maj: (modif: Partial<SignatureStructuree>) => void;
  refus: { email: string | null; telephone: string | null; site_web: string | null };
}) {
  const distinction = champs.distinction ?? DISTINCTION_VIDE;
  const majDistinction = (modif: Partial<typeof DISTINCTION_VIDE>) =>
    maj({ distinction: { ...distinction, ...modif } });

  return (
    <div className="space-y-4">
      <Champ
        id="signature-nom"
        libelle="Nom affiché"
        valeur={champs.nom}
        onChange={(nom) => maj({ nom })}
        placeholder="Prénom NOM"
        // Gardé : Enregistrer reste grisé tant que le
        // nom manque, et rien d'autre ne le dit.
        aide="Obligatoire."
      />
      <ListeTitres titres={champs.titres} onChange={(titres) => maj({ titres })} />
      <div className="grid gap-4 sm:grid-cols-2">
        <ChampImage
          id="signature-photo"
          libelle="Photo du conseiller"
          url={champs.photo_url}
          onChange={(photo_url) => maj({ photo_url })}
          // L'avertissement Outlook RESTE (il a son test) : c'est le seul
          // endroit où le CGP apprend que sa photo ronde sortira carrée chez
          // la moitié de ses destinataires. En infobulle.
          infobulle="Ronde, 110 px (carrée dans Outlook sur PC)."
        />
        <ChampImage
          id="signature-logo"
          libelle="Logo"
          url={champs.logo_url}
          onChange={(logo_url) => maj({ logo_url })}
          aide="180 px, 2 Mo max."
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Champ
          id="signature-email"
          libelle="E-mail"
          valeur={champs.email}
          onChange={(email) => maj({ email })}
          placeholder="prenom.nom@cabinet.fr"
          erreur={refus.email}
        />
        <Champ
          id="signature-telephone"
          libelle="Téléphone"
          valeur={champs.telephone}
          onChange={(telephone) => maj({ telephone })}
          placeholder="06 12 34 56 78"
          erreur={refus.telephone}
        />
      </div>
      <Champ
        id="signature-adresse"
        libelle="Adresse"
        valeur={champs.adresse}
        onChange={(adresse) => maj({ adresse })}
        placeholder="12 rue de la Bourse, 75002 Paris"
      />
      <Champ
        id="signature-site"
        libelle="Site web"
        valeur={champs.site_web}
        onChange={(site_web) => maj({ site_web })}
        placeholder="https://www.cabinet.fr"
        erreur={refus.site_web}
      />
      <ListeReseaux
        liens={champs.liens_sociaux}
        onChange={(liens_sociaux) => maj({ liens_sociaux })}
      />
      <div className="space-y-3 rounded-md border p-3">
        <p className="text-xs font-medium">Distinction (facultatif)</p>
        <Champ
          id="signature-distinction-surtitre"
          libelle="Mention du haut"
          valeur={distinction.surtitre}
          onChange={(surtitre) => majDistinction({ surtitre })}
          placeholder="Trophée or 2026"
        />
        <Champ
          id="signature-distinction-titre"
          libelle="Intitulé"
          valeur={distinction.titre}
          onChange={(titre) => majDistinction({ titre })}
          placeholder="Meilleur Groupement de Conseillers en Gestion de Patrimoine"
        />
        <Champ
          id="signature-distinction-sous-titre"
          libelle="Mention du bas"
          valeur={distinction.sous_titre}
          onChange={(sous_titre) => majDistinction({ sous_titre })}
          placeholder="Trophées du Patrimoine et de la Performance"
        />
      </div>
      <ChampMentionsLegales
        valeur={champs.mentions_legales}
        mentionsCabinet={mentionsCabinet}
        onChange={(mentions_legales) => maj({ mentions_legales })}
      />
    </div>
  );
}

/** L'aperçu : le HTML DU SERVEUR, dans une iframe isolée. Ce n'est pas une
 *  imitation, c'est ce qui partira.
 *
 *  HAUTEUR RÉGLÉE SUR CE QU'IL Y A DEDANS. Un cadre fixe de 224 px :
 *  une signature texte y tient en deux lignes et laisserait 180 px de
 *  blanc au milieu de la carte, juste au-dessus
 *  du champ qui répète le même texte. Deux hauteurs donc, et pas une : 112 px
 *  pour la signature texte, 192 px dès qu'une signature détaillée (photo,
 *  logo, distinction) est en place. Une signature plus longue que son cadre
 *  le fait défiler, comme dans une boîte mail. */
function Apercu({ html, detaillee }: { html: string; detaillee: boolean }) {
  return (
    <div className="space-y-2">
      {/* MÊME TRAITEMENT QUE SON VOISIN : ce mot
          étiquette l'aperçu comme « Signature simple (texte) » étiquette son
          champ, à trois blocs de là dans la même carte. Un seul style de
          libellé pour un seul rôle. */}
      <p className="text-sm font-medium leading-none">Aperçu</p>
      <iframe
        title="Aperçu de la signature"
        sandbox=""
        srcDoc={html}
        className={`w-full rounded-md border bg-white ${detaillee ? "h-48" : "h-28"}`}
      />
    </div>
  );
}

/** La signature libre en TEXTE, deuxième étage. Proposée seulement
 *  quand il n'y a pas de signature détaillée : celle-ci la remplacerait, et
 *  laisser un champ modifiable sans effet mentirait au CGP. */
function SignatureTexteLibre({
  texte, personnalisee,
}: { texte: string; personnalisee: boolean }) {
  const poserM = usePoserSignatureMail();
  const reinitialiserM = useReinitialiserSignatureMail();
  const [brouillon, setBrouillon] = useState<string | undefined>(undefined);
  const [erreur, setErreur] = useState<string | null>(null);
  const valeur = brouillon ?? texte;
  const occupe = poserM.isPending || reinitialiserM.isPending;

  const enregistrer = async () => {
    setErreur(null);
    try {
      await poserM.mutateAsync(valeur);
      setBrouillon(undefined);
    } catch (e) {
      setErreur(messageErreur(e, "L'enregistrement de la signature a échoué."));
      // `false` : le bouton ne confirme pas un enregistrement refusé.
      return false;
    }
  };

  const reinitialiser = async () => {
    setErreur(null);
    try {
      await reinitialiserM.mutateAsync();
      setBrouillon(undefined);
    } catch (e) {
      setErreur(messageErreur(e, "La réinitialisation a échoué."));
    }
  };

  return (
    <div className="space-y-3">
      <div className="space-y-2">
        <Label htmlFor="signature-mail">Signature simple (texte)</Label>
        <Textarea
          id="signature-mail"
          value={valeur}
          onChange={(e) => setBrouillon(e.target.value)}
          rows={4}
          className="text-sm"
        />
      </div>
      {erreur && <p className="text-sm text-destructive">{erreur}</p>}
      <div className="flex gap-2">
        <BoutonEnregistrer
          onClick={enregistrer}
          enCours={poserM.isPending}
          size="default"
          disabled={occupe || !valeur.trim() || valeur === texte}
        />
        <ConfirmationGeste
          titre="Réinitialiser votre signature ?"
          description="Votre texte sera perdu."
          action="Réinitialiser"
          onConfirmer={() => void reinitialiser()}
        >
          <Button
            variant="outline"
            disabled={occupe || !personnalisee}
          >
            {reinitialiserM.isPending
              ? <Loader2 className="h-4 w-4 animate-spin" />
              : "Réinitialiser"}
          </Button>
        </ConfirmationGeste>
      </div>
    </div>
  );
}

export function CarteSignature({ signature }: { signature: SignatureMail }) {
  const poserM = usePoserSignatureStructuree();
  const supprimerM = useSupprimerSignatureStructuree();
  // Brouillon local : `undefined` tant que le CGP n'a rien touché, la carte
  // suit alors ce que sert le serveur (et le suit après suppression).
  const [brouillon, setBrouillon] = useState<SignatureStructuree | undefined>(
    undefined,
  );
  const [compose, setCompose] = useState(false);
  // Le formulaire est-il DÉPLIÉ ? Toujours ouverts, les quinze champs
  // d'une signature structurée pousseraient tout le reste des Réglages
  // vers le bas. Fermé au départ : l'aperçu au-dessus
  // dit déjà ce qui part, on ne déplie que pour modifier.
  const [deplie, setDeplie] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  const champs = brouillon ?? signature.structuree ?? undefined;
  const detaillee = champs !== undefined && (compose || signature.structuree !== null);
  const occupe = poserM.isPending || supprimerM.isPending;
  const refus = champs
    ? refusSaisie(champs, signature.structuree)
    : { email: null, telephone: null, site_web: null };

  const maj = (modif: Partial<SignatureStructuree>) =>
    setBrouillon({ ...(champs ?? SIGNATURE_VIDE), ...modif });

  const composer = () => {
    setCompose(true);
    setDeplie(true);
    setBrouillon(signature.structuree ?? SIGNATURE_VIDE);
  };

  // Un brouillon en cours qui diffère de l'enregistré. Replier ne le PERD
  // pas (il reste en mémoire, redéplier le retrouve), mais le taire ferait
  // croire que tout est enregistré : la carte repliée le dit.
  const brouillonNonEnregistre =
    brouillon !== undefined &&
    JSON.stringify(brouillon) !== JSON.stringify(signature.structuree);

  const enregistrer = async () => {
    setErreur(null);
    try {
      await poserM.mutateAsync(champs ?? SIGNATURE_VIDE);
      setBrouillon(undefined);
      setCompose(false);
      // Replié après enregistrement : le geste est fini, l'aperçu au-dessus
      // montre le résultat, et les Réglages retrouvent leur hauteur.
      setDeplie(false);
    } catch (e) {
      // Le 422 du back nomme le champ fautif (URL hors http(s), nom vide) :
      // son message s'affiche, sous l'intitulé que l'écran donne au champ.
      setErreur(
        messageErreur(e, "L'enregistrement de la signature a échoué.", LIBELLES_SIGNATURE),
      );
    }
  };

  const supprimer = async () => {
    setErreur(null);
    try {
      await supprimerM.mutateAsync();
      setBrouillon(undefined);
      setCompose(false);
    } catch (e) {
      setErreur(messageErreur(e, "La suppression a échoué."));
    }
  };

  return (
    <Card>
      {/* `min-h-6` : LA MARQUE NE POUSSE PAS LE TITRE. Le badge fait 22 px,
          le titre 16 : la rangee centree prendrait la hauteur du badge et
          descendrait le titre de 3 px, si bien
          que « Signature de mail » et « Modeles de mails », posees cote a
          cote, ne partageraient pas la meme ligne. Une rangee d'au moins
          24 px accueille le badge sans grandir, et laisse le titre a 28 px du
          haut de la carte - avec ou sans marque. `flex-wrap` garde la marque
          sous le titre quand la largeur manque (375 px). */}
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <PenLine className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Signature de mail</CardTitle>
          <EtatPersonnalisation personnalise={signature.personnalisee} />
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <Apercu html={signature.html} detaillee={detaillee} />
        {detaillee && !deplie && (
          <div className="space-y-2">
            <Button variant="outline" onClick={() => setDeplie(true)}>
              <PenLine className="mr-2 h-4 w-4" />
              Modifier
            </Button>
            {brouillonNonEnregistre && (
              <p className="text-xs text-[hsl(var(--marque-warning-texte))]">
                Modifications en cours, pas encore enregistrées.
              </p>
            )}
          </div>
        )}
        {detaillee && deplie ? (
          <>
            <div className="flex justify-end">
              <Button
                variant="ghost"
                size="sm"
                className="h-7 gap-1.5 text-xs"
                onClick={() => setDeplie(false)}
              >
                <ChevronUp className="h-3.5 w-3.5" />
                Replier
              </Button>
            </div>
            <FormulaireSignature
              champs={champs}
              mentionsCabinet={signature.mentions_cabinet}
              maj={maj}
              refus={refus}
            />
            {erreur && <p className="text-sm text-destructive">{erreur}</p>}
            <div className="flex gap-2">
              <Button
                onClick={() => void enregistrer()}
                disabled={occupe || !champs.nom.trim() || !!refus.email || !!refus.telephone || !!refus.site_web}
              >
                {poserM.isPending
                  ? <Loader2 className="h-4 w-4 animate-spin" />
                  : "Enregistrer"}
              </Button>
              <ConfirmationGeste
                titre="Supprimer votre signature détaillée ?"
                description="Vos mails reprennent la signature simple."
                action="Supprimer"
                onConfirmer={() => void supprimer()}
              >
                <Button
                  variant="outline"
                  disabled={occupe || signature.structuree === null}
                >
                  {supprimerM.isPending
                    ? <Loader2 className="h-4 w-4 animate-spin" />
                    : "Supprimer"}
                </Button>
              </ConfirmationGeste>
            </div>
          </>
        ) : detaillee ? null : (
          <>
            <Button variant="outline" onClick={composer}>
              <ImagePlus className="mr-2 h-4 w-4" />
              Composer une signature détaillée
            </Button>
            {erreur && <p className="text-sm text-destructive">{erreur}</p>}
            <SignatureTexteLibre
              texte={signature.texte}
              personnalisee={signature.personnalisee}
            />
          </>
        )}
      </CardContent>
    </Card>
  );
}
