/**
 * Bouton « Préparer le mail » des modales de RDV : aperçu éditable du mail de
 * confirmation, ENVOI depuis la boîte
 * Gmail du CGP et copie dans le presse-papier.
 *
 * ENVOI RÉEL par le connecteur Google : « Envoyer » POSTe le mail composé.
 * Le mail part de la boîte du CGP, la
 * modale se ferme et le journal de la personne se rafraîchit : la
 * ligne « Mail envoyé » y apparaît.
 *
 * Le `mailto:` n'est pas mort, il est devenu un REPLI : il ne réapparaît
 * que sur un 409 `boite_non_connectee`, avec le chemin vers les Réglages.
 * Une boîte pas encore branchée ne doit priver personne d'envoyer son mail.
 *
 * LES TEXTES VIENNENT DU BACK : modèle effectif de
 * l'étape et signature effective, servis par `GET /reglages/mails-rdv`.
 * Le CGP qui les a réécrits dans les Réglages les retrouve ici mot pour
 * mot, et la modale ne peut plus diverger de la file automatique.
 * L'objet porte l'identité du CGP connecté (/moi).
 *
 * Portail de dépôt : la préparation RÉUTILISE le
 * lien vivant de la personne (GET d'état, jeton relisible) et n'en crée
 * un que s'il n'y en a aucun : composer un mail ne révoque plus jamais un
 * lien déjà transmis. Si la lecture et la création échouent, le mail se
 * prépare SANS lien, avec un avertissement discret dans l'aperçu : jamais
 * un mail bloqué par une panne annexe. Seules les étapes dont le mail
 * réclame des pièces (R0 par défaut) touchent au lien : les autres n'en
 * créent pas par effet de bord.
 *
 * INVITATION GOOGLE AGENDA : une case à
 * cocher pour l'invitation. Rien ne se DÉDUIT du type de rendez-vous : c'est
 * le conseiller qui sait.
 *
 * PRÉSENTIEL OU VISIO, JAMAIS LES DEUX : le lien de la visio, ou l'adresse
 * si c'est au domicile de la personne. Un rendez-vous a UN lieu : un bouton radio, pas deux
 * cases, pour que l'exclusion soit structurelle. Le lieu choisi pose son
 * ancre dans l'aperçu (`{lien_visio}` ou `{adresse}`) et retire l'autre ; le
 * serveur les résout à l'envoi et refuse les deux ensemble (422).
 *
 * L'AGENDA NE FAIT JAMAIS ÉCHOUER LE MAIL. Un conseiller qui a connecté sa
 * boîte avant l'ajout de l'agenda a un jeton sans autorisation d'agenda (Google ne
 * l'ajoute pas rétroactivement) : son mail part, la ligne du lien
 * disparaît, et la modale reste ouverte pour lui dire de reconnecter sa
 * boîte. Une phrase à l'écran, jamais un toast qui s'efface : c'est une
 * action à faire, pas une nouvelle à lire.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Textarea } from "@/components/ui/textarea";
import { Copy, Loader2, Mail, Send, Settings } from "lucide-react";
import {
  construireMailRdv, corpsAvecSignature, insererAncreAdresse, insererAncreVisio,
  modeleAvecLienDepot, lienMailto, retirerLigneAdresse, retirerLigneVisio,
} from "@/lib/mail-rdv";
import { etatLienDepot, urlPubliqueDepot } from "@/lib/api-lien-depot";
import { useEnvoiMailManuel } from "@/hooks/useEnvoiMailManuel";
import { rappelsMailConformite } from "@/lib/api-conformite";
import { useGenererLienDepot } from "@/hooks/useCrm";
import { useMoi } from "@/hooks/useMoi";
import { clesReglages, useReglagesMailsRdv } from "@/hooks/useReglages";
import type { EtapeOpportunite } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonGeste } from "@/components/commun/BoutonGeste";

/** Documents à faire signer après le RDV de chaque étape cible (source :
 *  le process de vente du cabinet).
 *  Table locale purement informative : aucun lien avec le module
 *  conformité. R-1 : rien à signer après une simple prise de contact.
 *  Affichée ici et pas dans MoveStepModal : le bloc mail est présent dans
 *  chaque modale de RDV, la ligne n'apparaît qu'une seule fois. */
/* Libellés alignés sur la liste des documents : la même
   chose ne se nomme plus de deux façons entre le mail, la checklist
   d'étape et l'enveloppe de conformité.

   PAS DE RLAB3 : le mémo LCB-FT ne décrit que deux niveaux, un troisième
   ne désignerait rien.

   ELLES DIVERGENT VOLONTAIREMENT sur un libellé, et le nom suit le cabinet.
   `DOCUMENTS_PAR_ETAPE` dit toujours « Rapport de conseil » : là-bas, le
   libellé est la CLÉ DE STOCKAGE (`conformite_etape.document`) et la valeur
   validée à l'écriture. Le renommer sans migration décocherait les cases
   déjà cochées et ferait refuser la nouvelle valeur. Ici, le libellé n'est
   que du texte dans un mail : il dit le nom du document du cabinet
   (`/moi`, `nom_rapport`) ; ce repli, lui, dit le nom sans cabinet.

   SERVIES PAR LE BACK : la source unique vit au back, à côté de la checklist, avec la
   garde qui apparie chaque document à sa ligne. Cette table n'est plus que
   le REPLI du premier rendu, avant que la réponse (statique, un chargement
   par session) n'arrive : la divergence au premier oubli ne peut plus durer
   qu'une requête. */
const RAPPELS_CONFORMITE: Partial<Record<EtapeOpportunite, string>> = {
  // Sans RLAB1 ni RLAB2 : le contrôle LCB-FT se signe par le
  // conseiller seul, le client n'a rien à en signer.
  r0: "À faire signer suite au RDV : DER",
  r1: "À faire signer suite au RDV : bilan patrimonial",
};

/** Au-delà de ce budget d'URL mailto: encodée, des clients mail tronquent
 *  l'objet ou le corps, voire refusent d'ouvrir (limites de ligne de
 *  commande Windows autour de 2000 caractères). On avertit, on ne bloque
 *  jamais : la copie couvre le cas. L'avertissement ne vaut que pour le
 *  REPLI mailto : l'envoi direct poste le mail entier, sa longueur ne le gêne pas. */

/** Ce que chaque motif rendu par le back veut dire au conseiller.
 *  Le mail est TOUJOURS parti quand l'un d'eux s'affiche : ces phrases
 *  parlent de l'invitation, jamais du mail. */
const MOTIFS_AGENDA: Record<string, string> = {
  scope_manquant: "Invitation non créée : reconnectez Google.",
  visio_indisponible: "Invitation sans lien Meet.",
  boite_non_connectee: "Invitation non créée : Google non connecté.",
  echec: "Invitation non créée.",
};

interface Props {
  /** Personne du mail (lead ou prospect) : porte le lien de dépôt. */
  personneId: string;
  email: string | null;
  prenom: string | null;
  nom: string;
  /** ISO (YYYY-MM-DD), "" tant que la date n'est pas choisie dans la modale. */
  dateRdv: string;
  /** Heure optionnelle du RDV, "HH:MM" ou null. */
  heureRdv?: string | null;
  etape: EtapeOpportunite;
  /** Appelé APRÈS un envoi réussi. La modale qui contient ce bloc s'en sert
   *  pour verrouiller sa fermeture : un mail
   *  annonçant un rendez-vous est parti chez le client, l'étape doit être
   *  enregistrée, sinon le CRM raconte autre chose que ce que le client a
   *  lu. Optionnel : le bloc s'utilise aussi hors d'une modale.
   *
   *  ATTENDU : la modale d'avancement y enchaîne le changement
   *  d'étape, pour que l'envoi et le passage au R suivant ne fassent qu'un
   *  geste. Voir `libelleEnvoi`. */
  onEnvoye?: () => void | Promise<void>;
  /** Ce que le bouton d'envoi ANNONCE, quand il fait plus qu'envoyer.
   *
   *  Envoyer le mail et l'invitation fait passer directement à l'étape
   *  suivante, sans reconfirmer : un CGP ne recliquerait pas.
   *  Envoyer la confirmation d'un rendez-vous EST la décision de passer à
   *  l'étape : deux boutons pour une décision, c'est un des deux qu'on
   *  oublie, et le CRM raconte alors autre chose que ce que le client a lu.
   *
   *  Le libellé est porté par l'appelant et non déduit ici : lui seul sait
   *  ce qu'il enchaîne, et un bouton doit dire ce qu'il fait. */
  libelleEnvoi?: string;
}

export function PreparerMailRdv({
  personneId, email, prenom, nom, dateRdv, heureRdv, etape, onEnvoye,
  libelleEnvoi = "Envoyer",
}: Props) {
  const [ouvert, setOuvert] = useState(false);
  const [sujet, setSujet] = useState("");
  const [corps, setCorps] = useState("");
  const [sansLien, setSansLien] = useState(false);
  // Occupé pendant TOUT le parcours de préparation :
  // `generation.isPending` ne couvrait pas la lecture du lien vivant, un
  // double-clic lançait deux flux et pouvait créer deux liens.
  const [preparation, setPreparation] = useState(false);
  // Invitation Google Agenda : demandée ou non. Décochée par
  // défaut : un client qui reçoit une invitation qu'on ne lui a pas
  // annoncée est une surprise, pas un service.
  const [agenda, setAgenda] = useState(false);
  // Le lieu du rendez-vous : présentiel OU visio,
  // jamais les deux. Nul = aucun lieu choisi (une invitation sans Meet ni
  // adresse). L'exclusion est STRUCTURELLE :
  // un radio ne peut pas tenir les deux, et le serveur la redouble (422).
  const [lieu, setLieu] = useState<"presentiel" | "visio" | null>(null);
  const [adresse, setAdresse] = useState("");
  const visio = lieu === "visio";
  // Le mail est parti mais l'invitation n'a pas suivi : la modale reste
  // ouverte pour porter la phrase, l'envoi n'est plus proposé.
  const { compteRendu, refus, effacer } = useCompteRendu();
  // Le geste d'envoi commun (hook partagé) ; le refus s'écrit dans le compte
  // rendu de la modale.
  const {
    envoi, refusBoite, envoyer: envoyerLeMail, copier: copierLeMail, effacer: effacerRefusBoite,
  } = useEnvoiMailManuel(personneId, { onRefus: refus });
  const [echecAgenda, setEchecAgenda] = useState<string | null>(null);
  const [mailParti, setMailParti] = useState(false);
  const generation = useGenererLienDepot(personneId);
  const qc = useQueryClient();
  // Identité du CGP connecté : objet du mail (/moi, chargé au niveau de
  // l'app avec staleTime Infinity : quasi toujours en cache). La signature,
  // elle, vient des réglages : elle est personnalisable.
  const { data: moi } = useMoi();
  // Modèles et signature EFFECTIFS du CGP : le texte du mail vient
  // du back, jamais d'une copie locale. Le CGP qui a réécrit son modèle
  // dans les Réglages le retrouve ici mot pour mot.
  const { data: reglagesMails } = useReglagesMailsRdv();
  // Le CGP est parti modifier son modèle dans l'autre onglet : à son
  // retour, on relit les réglages pour que l'aperçu montre son texte
  // neuf, et pas celui d'il y a deux minutes.
  useEffect(() => {
    if (!ouvert) return;
    const relire = () => {
      void qc.invalidateQueries({ queryKey: clesReglages.mailsRdv() });
    };
    window.addEventListener("focus", relire);
    return () => window.removeEventListener("focus", relire);
  }, [ouvert, qc]);
  const modele = reglagesMails?.modeles.find((m) => m.cle === etape);
  /* Les lignes de rappel viennent du serveur : la copie locale
     n'est plus que le repli du premier rendu. `staleTime: Infinity`, elles
     ne changent qu'avec un déploiement. */
  const { data: rappels } = useQuery({
    queryKey: ["conformite", "rappels-mail"],
    queryFn: async () => (await rappelsMailConformite()).lignes,
    staleTime: Infinity,
  });
  const rappelConformite = rappels?.[etape] ?? RAPPELS_CONFORMITE[etape];

  const motif = !email
    ? "Aucun email."
    : !dateRdv
      ? "Date du RDV requise."
      : !moi || !modele
        ? "Chargement…"
        : null;

  const preparer = async () => {
    if (!email || !dateRdv || !moi || !modele || !reglagesMails || preparation)
      return;
    setPreparation(true);
    effacerRefusBoite();
    setEchecAgenda(null);
    effacer();
    setMailParti(false);
    setAgenda(false);
    setLieu(null);
    setAdresse("");
    try {
      let lienDepot: string | null = null;
      // Seuls les mails qui réclament des pièces (R0 par défaut)
      // portent le lien : préparer un mail d'un modèle sans ancre n'en crée
      // pas par effet de bord. Dérivé du
      // modèle EFFECTIF : un CGP qui pose l'ancre ailleurs a son lien.
      const avecDepot = modeleAvecLienDepot(modele);
      if (avecDepot) {
        try {
          // Le lien vivant d'abord : celui que le client a
          // déjà reçu reste LE lien. Créé seulement s'il n'y en a aucun.
          const etatLien = await etatLienDepot(personneId);
          if (etatLien.chemin) {
            lienDepot = urlPubliqueDepot(etatLien.chemin);
          } else {
            const lien = await generation.mutateAsync({});
            lienDepot = urlPubliqueDepot(lien.chemin);
          }
        } catch {
          // Avertissement discret dans l'aperçu, le mail se prépare quand même.
        }
      }
      setSansLien(avecDepot && lienDepot === null);
      const mail = construireMailRdv({
        email, prenom, nom, dateRdv, heureRdv, lienDepot, modele,
        cgp: { prenom: moi.prenom, nom: moi.nom },
        signature: reglagesMails.signature.texte,
      });
      setSujet(mail.sujet);
      setCorps(mail.corps);
      setOuvert(true);
    } finally {
      setPreparation(false);
    }
  };

  // L'invitation exige un créneau, donc une heure : elle est optionnelle
  // sur un rendez-vous, pas dans un agenda. On le dit plutôt que
  // d'inventer une heure de début.
  const motifAgenda = !heureRdv
    ? "Heure requise pour l'invitation."
    : null;

  /** Choisir le lieu pose SON ancre dans l'aperçu et retire l'autre : le
   *  conseiller VOIT où le lien du Meet ou l'adresse atterriront, et peut
   *  les déplacer. Les deux lignes ne coexistent jamais dans le corps. */
  const choisirLieu = (choix: "presentiel" | "visio" | null) => {
    setLieu(choix);
    const sansAncres = retirerLigneAdresse(retirerLigneVisio(corps));
    setCorps(
      choix === "visio"
        ? insererAncreVisio(sansAncres)
        : choix === "presentiel"
          ? insererAncreAdresse(sansAncres)
          : sansAncres,
    );
  };

  const basculerAgenda = (coche: boolean) => {
    setAgenda(coche);
    // Pas d'invitation, pas de lieu : décocher efface le choix, sans quoi
    // une ancre resterait dans un mail qui ne crée aucun événement.
    if (!coche) {
      setAdresse("");
      choisirLieu(null);
    }
  };

  // Le repli `mailto:` ne passe par AUCUN serveur : c'est lui qui doit
  // poser la signature, sinon le client lirait « {signature} » en clair.
  // L'envoi par la boîte connectée, lui, la laisse au serveur.
  const hrefMailto = lienMailto({
    destinataire: email ?? "",
    sujet,
    corps: corpsAvecSignature(
      corps,
      reglagesMails?.signature.texte ?? "",
      // Le mailto: ne passe par AUCUN serveur : l'adresse, elle, est
      // connue ici, elle est donc substituée au lieu de disparaître.
      lieu === "presentiel" ? adresse.trim() || null : null,
    ),
  });

  const copier = async () => {
    // `false` : rien n'est copié, le bouton ne le confirme pas. Le refus
    // (presse-papier refusé hors HTTPS ou sans permission) s'écrit là où le
    // bouton est, pas dans un toast.
    if (!(await copierLeMail(sujet, corps))) return false;
  };

  const envoyer = async () => {
    if (!email || envoi || mailParti) return;
    const resultat = await envoyerLeMail(
      {
        destinataire: email,
        sujet,
        corps,
        // L'agenda ne part que s'il est demandé ET que le créneau est
        // complet : le back refuse une invitation sans heure (422).
        // L'adresse ne part qu'en présentiel renseigné : elle et la visio
        // ensemble sont refusées (422), et une adresse vide n'a rien à dire
        // au client.
        ...(agenda && heureRdv
          ? {
              agenda: {
                date_rdv: dateRdv,
                heure_rdv: heureRdv,
                avec_visio: visio,
                // Point 17 : la couleur de l'événement dit l'étape.
                etape,
                ...(lieu === "presentiel" && adresse.trim()
                  ? { adresse: adresse.trim() }
                  : {}),
              },
            }
          : {}),
      },
      // AVANT tout le reste, et attendu : l'appelant enchaîne ici le
      // changement d'étape. S'il échoue, il le dit lui-même et la modale
      // reste ouverte (verrou `mailEnvoye`) pour qu'on puisse le refaire à
      // la main : le mail, lui, est déjà parti. Le journal de la personne
      // est relu par le hook juste après.
      async () => { await onEnvoye?.(); },
    );
    if (!resultat) return;
    const motif = resultat.agenda?.motif ?? null;
    if (motif) {
      // Le mail est parti : la modale reste ouverte pour porter la
      // phrase, mais elle ne propose plus de l'envoyer une seconde fois.
      setMailParti(true);
      setEchecAgenda(MOTIFS_AGENDA[motif] ?? MOTIFS_AGENDA.echec);
      /* LA MODALE RESTE OUVERTE POUR LE DIRE. Pas de toast : on ne
         prévient pas l'appelant quand l'agenda a échoué, il ne ferme donc
         pas la modale, et le motif reste lisible ici. Le mail, lui, est bien parti : c'est ce que
         `mailParti` retient juste au-dessus. */
      return;
    }
    setOuvert(false);
  };

  return (
    <div className="space-y-1">
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="gap-1.5"
        disabled={!!motif || preparation}
        onClick={preparer}
      >
        {preparation
          ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
          : <Mail className="h-3.5 w-3.5" />}
        Préparer le mail
      </Button>
      {motif && <p className="text-xs text-muted-foreground">{motif}</p>}
      {rappelConformite && (
        <p className="text-xs text-muted-foreground">
          {rappelConformite}
        </p>
      )}

      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Mail className="h-5 w-5 text-accent" />
              Mail de confirmation
            </DialogTitle>
            <DialogDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>
                À : <span className="font-medium text-foreground">{email}</span>
              </span>
              {/* Vers les modèles, dans un NOUVEL onglet : cette modale s'ouvre
                  par-dessus l'avancée
                  d'étape, naviguer ferait perdre la saisie en cours. Au
                  retour sur l'onglet, les réglages se relisent (effet
                  ci-dessous) et le texte affiché suit la modification.

                  `?section=mails` EST OBLIGATOIRE, les Réglages étant
                  en onglets : Radix ne monte pas l'onglet
                  inactif, donc un lien nu ouvrait la page sur Compte et
                  « Modifier mes modèles » menait à un écran où aucun modèle
                  n'est visible. Avec le rail secondaire, `?rubrique=` est
                  OBLIGATOIRE aussi : sans elle
                  la page retombe sur la première rubrique de l'onglet, ici
                  la boîte Gmail, pas les modèles. Les cinq liens du CRM vers
                  les Réglages visent tous l'onglet Mails, chacun sa
                  rubrique : aucun ne peut rester nu. Celui-ci reste un
                  `<a target="_blank">` quand les autres sont passés en
                  `<Link>` : il ouvre un onglet, et le mail en
                  cours de rédaction survit. */}
              <a
                href="/reglages?section=mails&rubrique=modeles"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs text-muted-foreground underline underline-offset-2 hover:text-foreground"
              >
                <Settings className="h-3 w-3" />
                Modifier mes modèles
              </a>
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="mail-rdv-sujet" className="text-xs">Sujet</Label>
              <Input
                id="mail-rdv-sujet"
                value={sujet}
                onChange={(e) => setSujet(e.target.value)}
                className="h-9"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mail-rdv-corps" className="text-xs">Message</Label>
              <Textarea
                id="mail-rdv-corps"
                value={corps}
                onChange={(e) => setCorps(e.target.value)}
                rows={10}
                className="text-sm"
              />
            </div>
            {/* Invitation Google Agenda. Sous le corps et non dans
                l'en-tête : c'est une décision qui MODIFIE le texte affiché
                juste au-dessus (l'ancre du Meet y apparaît). */}
            <div className="space-y-2 rounded-md border p-3">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="mail-rdv-agenda"
                  checked={agenda}
                  disabled={!!motifAgenda || mailParti}
                  onCheckedChange={(v) => basculerAgenda(!!v)}
                />
                <Label htmlFor="mail-rdv-agenda" className="text-sm font-normal">
                  Envoyer aussi une invitation Google Agenda
                </Label>
              </div>
              {/* PRÉSENTIEL OU VISIO, JAMAIS LES DEUX. Un radio
                  plutôt que deux cases : l'exclusion devient structurelle,
                  elle ne dépend plus d'un garde à ne pas oublier. Aucun
                  choix par défaut : un lieu se décide, il ne se devine pas. */}
              <RadioGroup
                value={lieu ?? ""}
                onValueChange={(v) => choisirLieu(v as "presentiel" | "visio")}
                className="flex gap-4 pl-6"
                disabled={!agenda || mailParti}
              >
                <div className="flex items-center gap-2">
                  <RadioGroupItem value="presentiel" id="mail-rdv-presentiel" />
                  <Label htmlFor="mail-rdv-presentiel" className="text-sm font-normal">
                    Présentiel
                  </Label>
                </div>
                <div className="flex items-center gap-2">
                  <RadioGroupItem value="visio" id="mail-rdv-visio" />
                  <Label htmlFor="mail-rdv-visio" className="text-sm font-normal">
                    Visio (lien Google Meet)
                  </Label>
                </div>
              </RadioGroup>
              {agenda && lieu === "presentiel" && (
                <div className="space-y-1 pl-6">
                  <Label htmlFor="mail-rdv-adresse" className="text-xs">
                    Adresse du rendez-vous
                  </Label>
                  <Input
                    id="mail-rdv-adresse"
                    value={adresse}
                    onChange={(e) => setAdresse(e.target.value)}
                    disabled={mailParti}
                    maxLength={500}
                    placeholder="12 rue de la Paix, 75002 Paris"
                    className="h-9"
                  />
                </div>
              )}
              {motifAgenda ? (
                <p className="text-xs text-muted-foreground">{motifAgenda}</p>
              ) : (
                agenda && (
                  <p className="text-xs text-muted-foreground">
                    1 h dès {heureRdv?.replace(":", "h")}, invitation à {email}.
                  </p>
                )
              )}
            </div>
            <CompteRendu valeur={compteRendu} />
            {echecAgenda && (
              <p className="text-xs text-muted-foreground">
                {echecAgenda}{" "}
                <Link to="/reglages?section=mails&rubrique=boite-gmail" className="underline">
                  Ouvrir les Réglages
                </Link>
                .
              </p>
            )}
            {/* Réserve sur ce qui part, pas décoration : ce qui porte une
                réserve ou une conséquence est de la donnée. */}
            {sansLien && (
              <p className="text-xs text-muted-foreground">
                Mail parti sans lien de dépôt.
              </p>
            )}
            {refusBoite && (
              <p className="text-xs text-muted-foreground">
                {refusBoite}{" "}
                <Link to="/reglages?section=mails&rubrique=boite-gmail" className="underline">
                  Ouvrir les Réglages
                </Link>
                . En attendant, « Ouvrir » compose ce mail dans votre
                messagerie habituelle.
              </p>
            )}
          </div>
          <DialogFooter className="gap-2">
            {/* Le mail est parti : plus rien à envoyer ni à recopier, la
                modale n'est plus là que pour dire ce qui a manqué. */}
            {mailParti ? (
              <Button type="button" onClick={() => setOuvert(false)}>
                Fermer
              </Button>
            ) : (
              <>
                <BoutonGeste
                  type="button"
                  variant="outline"
                  className="gap-1.5"
                  icone={Copy}
                  classeIcone="h-3.5 w-3.5"
                  onGeste={copier}
                >
                  Copier
                </BoutonGeste>
                {/* Repli du 409 seulement : le chemin normal envoie. */}
                {refusBoite && (
                  <Button asChild variant="outline" className="gap-1.5">
                    <a href={hrefMailto} title="Ouvrir dans la messagerie" aria-label="Ouvrir dans la messagerie">
                      <Mail className="h-3.5 w-3.5" />
                      Ouvrir
                    </a>
                  </Button>
                )}
                <Button
                  type="button"
                  className="gap-1.5"
                  disabled={envoi}
                  onClick={envoyer}
                >
                  {envoi
                    ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    : <Send className="h-3.5 w-3.5" />}
                  {libelleEnvoi}
                </Button>
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
