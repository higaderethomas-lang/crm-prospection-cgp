/**
 * Formulaire public du portail : les COORDONNÉES, et les
 * deux questionnaires PAR CLIENT quand le conseiller les a envoyés.
 *
 * LES QUESTIONNAIRES NE SONT PAS SYSTÉMATIQUES : vingt et une questions
 * posées à quelqu'un qui veut juste envoyer sa carte d'identité sont le
 * meilleur moyen qu'il ne fasse ni l'un ni l'autre. Ils s'envoient À LA
 * DEMANDE : le conseiller pousse quand il veut, et
 * ils n'apparaissent ici que dans ce cas. Sans demande, le serveur ne sert
 * pas les définitions, et cette page ne montre que les coordonnées.
 *
 * CE SONT LES DEUX QUESTIONNAIRES PAR CLIENT (Connaissance & Expérience,
 * Préférences de durabilité) : les seuls qu'un client peut remplir seul
 * dès le R0. Le questionnaire Risque & Capacité suppose des contrats
 * présentés : il se remplit en rendez-vous et n'arrive jamais ici.
 *
 * LES QUESTIONS NE SE POSENT PAS ICI : ce pavé ne
 * porte que les coordonnées et un renvoi vers les pages dédiées,
 * une question par écran. Vingt et une questions déroulées
 * d'un bloc se voient de haut en bas, et ce qui se voit s'abandonne.
 *
 * S'OUVRE PRÉ-REMPLI : ce que le conseiller a saisi sur la fiche du
 * prospect se retrouve dans le lien de dépôt, et la personne n'a qu'à
 * valider, sans double saisie. Si le client modifie ce qui est écrit et
 * envoie, ça corrige la fiche : ce que le client envoie fait foi.
 *
 * CE QUE ÇA COÛTE, dit et accepté : ce portail est la seule surface sans
 * compte du produit, et un lien volé - mail transféré, boîte partagée,
 * téléphone déverrouillé - rend donc email, téléphone et adresse en
 * clair. Un récapitulatif masqué a été proposé, il a été écarté : le point
 * de la demande est justement que le client n'ait rien à retaper. Ce n'est
 * pas un défaut à corriger dans trois mois en remettant un formulaire
 * vide.
 *
 * CE QUI NE PRÉ-REMPLIT PAS, et c'est une asymétrie assumée : les
 * questionnaires ne rendent AUCUNE réponse (reprise sans jamais rendre
 * les réponses). Seul leur ÉTAT descend. Ni niveau ni
 * profil ne s'affichent JAMAIS ici : c'est une donnée de conseil, elle
 * reste chez le conseiller.
 *
 * VIDER N'EFFACE PAS : un champ que le client efface n'est pas envoyé, et
 * la valeur conservée revient à l'écran après l'envoi. Motif : ce canal
 * peut corriger une donnée, pas la détruire ; un pouce qui glisse
 * emporterait sinon l'email par lequel on lui renvoie un lien, sans
 * annulation possible et sans que le conseiller en soit averti.
 *
 * Mêmes contraintes téléphone que le reste de la page :
 * cibles tactiles 44 px (min-h-11), aucun débordement en 375 px, et 16 px
 * sur les champs de saisie. Ces derniers gardent leur 16 px sur téléphone
 * et retombent à 14 px à partir de `md` : le zoom iOS ne
 * guette que le téléphone, et sur un bureau ces cinq champs écriraient
 * plus gros que les questions qu'ils accompagnent.
 */
import { useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Loader2 } from "lucide-react";
import { CocheReussite } from "@/components/commun/CocheReussite";
import { dateCourte } from "@/lib/formats";
import {
  messageDepot,
  soumettreFormulaireDepot,
  type CoordonneesDepot,
  type VueDepot,
} from "@/lib/api-depot-public";

/** Les champs du bloc coordonnées, dans l'ordre d'affichage. Liste blanche
 *  du serveur : jamais l'état civil. Elle sert aux deux sens :
 *  ce qui se relit est ce qui se corrige. */
const CHAMPS_COORDONNEES: {
  cle: keyof CoordonneesDepot;
  libelle: string;
  type: string;
  /** Ce que le navigateur peut remplir seul : sur
   *  un téléphone, l'adresse se propose au lieu de se retaper. */
  autoComplete: string;
}[] = [
  { cle: "email", libelle: "Adresse e-mail", type: "email", autoComplete: "email" },
  { cle: "telephone", libelle: "Téléphone", type: "tel", autoComplete: "tel" },
  // La ligne de voie : un dossier
  // d'entrée en relation sans adresse n'en est pas un. Elle précède la
  // ville et le code postal, comme sur une enveloppe.
  { cle: "adresse", libelle: "Adresse postale", type: "text", autoComplete: "street-address" },
  // LE CODE POSTAL AVANT LA VILLE : l'ordre d'une
  // adresse française, « 69002 Lyon », celui que le client a dans les doigts.
  { cle: "code_postal", libelle: "Code postal", type: "text", autoComplete: "postal-code" },
  { cle: "ville", libelle: "Ville", type: "text", autoComplete: "address-level2" },
];

/** Ce que le client LIT sous un champ qu'on ne saura pas poser. Mêmes
 *  phrases que le serveur (`MESSAGES_COORDONNEE` du
 *  routeur depot) : le refus se dit une fois, dans les mêmes mots, que la
 *  page l'ait vu ou que le corps soit parti quand même.
 *
 *  Sans cela, un e-mail saisi « pas-un-email » partirait bel et bien (le
 *  `type="email"` d'un champ hors `<form>` ne bloque aucune soumission),
 *  le serveur rendrait 422 « Demande mal formée. » et le client lirait ce
 *  jargon sous son bouton, sans savoir lequel des cinq champs partis
 *  ensemble est en cause. */
const MESSAGES_INVALIDE: Record<keyof CoordonneesDepot, string> = {
  email: "Cette adresse e-mail ne semble pas valide.",
  telephone: "Ce numéro de téléphone ne semble pas valide.",
  adresse: "Cette adresse ne semble pas valide.",
  ville: "Ce nom de ville ne semble pas valide.",
  code_postal: "Ce code postal ne semble pas valide.",
};

/** Borne du serveur (`services/coordonnees.py`), reprise ici pour que le
 *  refus se lise à côté du champ plutôt qu'en bas de page. */
const LONGUEUR_MAX = 200;

/** Les formes de chaque champ, copies de `services/coordonnees.py` (`jean@`,
 *  un téléphone `abc` ou un code postal `ABCDE` ne se rangent pas sur la
 *  personne). L'e-mail est la
 *  forme d'`AdresseMail` (`schemas/adresses_mail.py`). */
const FORMES: Partial<Record<keyof CoordonneesDepot, (v: string) => boolean>> = {
  email: (v) => /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[A-Za-z]{2,}$/.test(v),
  telephone: (v) =>
    /^\+?[\d\s.\-()/]+$/.test(v) && (v.match(/\d/g)?.length ?? 0) >= 6,
  code_postal: (v) => /^(?=.*\d)[A-Za-z0-9][A-Za-z0-9 -]{1,9}$/.test(v),
  ville: (v) => /^[\p{L}\p{N}]([\p{L}\p{N}]|[\s'’.\-()])*$/u.test(v),
};

/** Le message d'un champ, ou null s'il se pose.
 *
 *  Les MÊMES gardes que `coordonnee_inexploitable` côté serveur, dans le
 *  même ordre : trop long, puis la forme du champ. Un champ VIDE n'est jamais
 *  invalide (vider n'efface pas : il ne part pas). Les retours à la ligne
 *  du serveur n'ont pas d'équivalent ici, un `<input>` n'en porte pas. */
function messageInvalide(cle: keyof CoordonneesDepot, valeur: string): string | null {
  const epuree = valeur.trim();
  if (!epuree) return null;
  if (epuree.length > LONGUEUR_MAX) return MESSAGES_INVALIDE[cle];
  const forme = FORMES[cle];
  if (forme && !forme(epuree)) return MESSAGES_INVALIDE[cle];
  return null;
}

/** Ce que le serveur a de la personne, en chaînes prêtes pour les champs.
 *  Clé absente ou nulle (back plus ancien, champ jamais saisi) : chaîne
 *  vide, jamais « null » affiché au client. */
function valeursServies(vue: VueDepot): Record<string, string> {
  const servies = vue.formulaire.coordonnees;
  return Object.fromEntries(
    CHAMPS_COORDONNEES.map(({ cle }) => [cle, servies?.[cle] ?? ""]),
  );
}

interface Props {
  jeton: string;
  vue: VueDepot;
  /** Rechargement de la vue par la page, après une soumission réussie. */
  onSoumis: () => void;
  /** Ouvert d'emblée quand le formulaire EST le volet qu'on vient de choisir
   *  (portail en onglets) : replier ce qu'on est venu voir
   *  demande un clic pour rien. */
}

export default function FormulaireDepotClient({
  jeton, vue, onSoumis,
}: Props) {
  /* Replié à l'arrivée quand il partage la page : elle doit s'ouvrir sur les
     gestes qui comptent, déposer ses pièces et remplir son profil. Les
     coordonnées sont déjà pré-remplies, les vérifier est un geste de
     contrôle,
     pas de saisie. */
  const [coordonnees, setCoordonnees] = useState<Record<string, string>>(() =>
    valeursServies(vue),
  );
  // Ce que le serveur détient, à jour de nos propres envois. Sert à
  // remettre à l'écran un champ que le client a vidé : le serveur l'a
  // gardé, l'écran ne doit pas laisser croire à une suppression. Une ref
  // et non un état : rien ne se réaffiche à sa mise à jour, et surtout la
  // saisie en cours n'est jamais écrasée par un rechargement de la vue
  // (la page recharge à chaque pièce déposée).
  const serveur = useRef<Record<string, string>>(valeursServies(vue));
  const [envoiEnCours, setEnvoiEnCours] = useState(false);
  const [resultat, setResultat] = useState<{ ok: boolean; message: string } | null>(null);
  /* Le refus, CHAMP PAR CHAMP : les cinq partent
     ensemble, un message global ne dit pas lequel corriger. */
  const [invalides, setInvalides] = useState<Record<string, string>>({});

  const soumettre = async () => {
    // Rien ne part tant qu'un champ ne se pose pas : le serveur rendrait le
    // même refus, mais la page ne saurait plus le mettre où il se corrige.
    const fautifs: Record<string, string> = {};
    for (const { cle } of CHAMPS_COORDONNEES) {
      const message = messageInvalide(cle, coordonnees[cle] ?? "");
      if (message) fautifs[cle] = message;
    }
    setInvalides(fautifs);
    if (Object.keys(fautifs).length > 0) {
      setResultat(null);
      return;
    }
    setEnvoiEnCours(true);
    setResultat(null);
    try {
      // Un champ vidé ne part pas : le serveur ne l'effacerait pas de
      // toute façon, et l'envoyer le ferait entrer dans la trace
      // de ce que le client a confirmé.
      const posees = Object.fromEntries(
        Object.entries(coordonnees)
          .map(([cle, valeur]) => [cle, valeur.trim()])
          .filter(([, valeur]) => valeur !== ""),
      );
      const reponse = await soumettreFormulaireDepot(jeton, { coordonnees: posees });
      // Le serveur détient maintenant ce qu'il avait, écrasé par ce qu'on
      // vient de poser. Les champs vidés retrouvent donc leur valeur à
      // l'écran : vider n'efface pas, et l'écran doit le montrer plutôt
      // que le laisser croire.
      serveur.current = { ...serveur.current, ...posees };
      setCoordonnees(serveur.current);
      const restantes = reponse.champs_manquants.length;
      setResultat({
        ok: true,
        message:
          restantes === 0
            ? "C'est enregistré, merci."
            : `C'est enregistré, merci. Il reste ${restantes} question${restantes > 1 ? "s" : ""} sans réponse : vous pouvez compléter à tout moment avec ce lien.`,
      });
      onSoumis();
    } catch (e) {
      setResultat({ ok: false, message: messageDepot(e, "L'envoi n'a pas abouti. Réessayez.") });
    }
    setEnvoiEnCours(false);
  };

  return (
    <Card className="marque-card">
      {/* REPLIÉ PAR DÉFAUT : « j'aimerais
          avoir mes coordonnées personnelles, cliquer dessus et que tout ça
          apparaisse, ça permettra que la première page soit moins dense ».
          Une dizaine de champs déroulés d'entrée noyaient les deux gestes
          qui comptent, déposer ses pièces et remplir son profil.

          Un <button> et non un <div> cliquable : c'est ce qui donne le
          focus au clavier, l'annonce aux lecteurs d'écran et la touche
          Entrée, gratuitement. `aria-expanded` dit l'état. */}
      {/* TOUJOURS DÉPLIÉ : replié, la carte ne
          montrait qu'un titre et un bouton, et la page n'avait plus aucune
          information. Le repli est retiré, pas caché : plus de chevron,
          plus d'état à deviner. */}
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title">
          Vos coordonnées personnelles
        </CardTitle>
      </CardHeader>
      <CardContent id="coordonnees-client" className="space-y-3">
        {/* Pas de « un champ laissé vide ne modifie rien », qui décrit un
            formulaire vide : sur un formulaire pré-rempli, le client voit ce
            qu'il efface, et cette phrase ne lui dirait pas ce qui arrive
            s'il le fait. */}
        {vue.formulaire.coordonnees_soumises_le && (
          <p className="text-sm text-muted-foreground leading-relaxed">
            Enregistrées le {dateCourte(vue.formulaire.coordonnees_soumises_le)}.
          </p>
        )}
        {CHAMPS_COORDONNEES.map(({ cle, libelle, type, autoComplete }) => (
          <div key={cle} className="space-y-1.5">
            <Label htmlFor={`coord-${cle}`} className="text-xs text-muted-foreground">
              {libelle}
            </Label>
            <Input
              id={`coord-${cle}`}
              type={type}
              autoComplete={autoComplete}
              value={coordonnees[cle]}
              /* LA FORME SE DIT EN QUITTANT LA CASE, et pas seulement à
                 l'envoi : le client
                 corrige son adresse tant qu'il l'a sous les yeux, au lieu de
                 la retrouver signalée en bas d'un formulaire envoyé. */
              onBlur={(e) => {
                const message = messageInvalide(cle, e.target.value);
                if (message) setInvalides((prev) => ({ ...prev, [cle]: message }));
              }}
              aria-invalid={invalides[cle] ? true : undefined}
              aria-describedby={invalides[cle] ? `coord-${cle}-erreur` : undefined}
              onChange={(e) => {
                const valeur = e.target.value;
                setCoordonnees((prev) => ({ ...prev, [cle]: valeur }));
                // Le message tombe dès que la saisie le dément : le laisser
                // sous un champ qu'on vient de corriger le fait chercher
                // deux fois.
                setInvalides((prev) => {
                  if (!prev[cle] || messageInvalide(cle, valeur)) return prev;
                  const { [cle]: _corrige, ...reste } = prev;
                  return reste;
                });
              }}
              className="min-h-11 text-base md:text-sm"
            />
            {invalides[cle] && (
              <p
                id={`coord-${cle}-erreur`}
                className="text-sm leading-relaxed text-destructive"
              >
                {invalides[cle]}
              </p>
            )}
          </div>
        ))}

        <button
          type="button"
          disabled={envoiEnCours}
          onClick={() => void soumettre()}
          className={`inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-full bg-primary px-5 text-sm font-semibold text-primary-foreground shadow-pilule transition-colors hover:bg-primary/90 ${envoiEnCours ? "pointer-events-none opacity-70" : ""}`}
        >
          {envoiEnCours ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />Envoi en cours…
            </>
          ) : (
            "Envoyer mes informations"
          )}
        </button>

        {resultat && (
          <p
            // Annoncé : le portail n'a aucun hôte de notification.
            role="status"
            className={`flex items-start gap-2 text-sm leading-relaxed ${resultat.ok ? "text-[hsl(var(--marque-success))]" : "text-destructive"}`}
          >
            {resultat.ok && <CocheReussite className="mt-0.5 h-4 w-4 shrink-0" />}
            <span className="min-w-0 break-words">{resultat.message}</span>
          </p>
        )}
      </CardContent>
    </Card>
  );
}
