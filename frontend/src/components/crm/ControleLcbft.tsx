/**
 * Le contrôle LCB-FT vu du conseiller.
 *
 * CE N'EST PAS UN QUESTIONNAIRE INVESTISSEUR. Les questionnaires sont
 * des déclarations du client ; le LCB-FT est un contrôle INTERNE : le
 * conseiller le remplit, en répond et s'y engage. Rien de ce qui s'affiche
 * ici ne descend au portail ni dans un mail.
 *
 * Deux niveaux, un seul composant : le niveau CLIENT dans l'enveloppe
 * Conformité client de l'onglet Dossier réglementaire, sous le rapport
 * LCB-FT dont il est la matière, le niveau
 * OPÉRATION sur la ligne de business potentiel qui le déclenche (« pas de
 * RLAB = pas d'exécution » : le contrôle précède l'exécution) et, une fois
 * le contrat né, sous le document LCB-FT de sa souscription (Conformité
 * produit).
 *
 * Le conseiller LIT le calcul avant de s'engager : « Évaluer » demande au
 * serveur le niveau (sans rien écrire), puis seulement il peut retenir un
 * niveau PLUS sévère, motiver, cocher son engagement et figer. Une ligne
 * neuve à chaque contrôle, jamais une retouche.
 *
 * IL NE SORT QUE S'IL EST DÛ, et il sort alors automatiquement. Le serveur décide
 * (`requis` de l'état client,
 * `lcbft_requis` de la ligne de business potentiel) à partir de la résidence
 * fiscale, de la PPE et du versement de la proposition ; l'écran affiche, il
 * ne devine pas. Un contrôle déjà figé reste lisible même si plus rien ne
 * déclenche. Le versement ne se demande pas au conseiller : le CRM
 * l'impose au questionnaire quand il le connaît (`prefill`).
 */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, FileText, Loader2, ShieldCheck, Video,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { SqueletteLignes } from "@/components/commun/Squelettes";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import ChampDecimal from "@/components/commun/ChampDecimal";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { clesLcbft, useDefinitionLcbft, useEtatLcbft } from "@/hooks/useLcbft";
import {
  enregistrerControleLcbft, evaluerLcbft, lireCriblage, statuerCorrespondance,
  LIBELLE_NIVEAU_LCBFT, NIVEAUX_LCBFT,
  type ControleLcbft as Controle, type CorrespondanceCriblage,
  type EvaluationLcbft, type ModeleLcbft,
  type NiveauLcbft, type QuestionLcbft, type ReponsesLcbft,
} from "@/lib/api-lcbft";
import type { MotifLcbft } from "@/lib/api-types";
import { messageErreur } from "@/lib/erreurs";
import { dateCourte, dateMoyenne, euros } from "@/lib/formats";
import { BadgeLcbftClient } from "@/components/crm/ConformiteBadges";
import { BadgeEtatDocument } from "@/components/crm/BadgeEtatDocument";
import { BoutonControler } from "@/components/commun/ActionsCommunes";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { GestesQuestionnaireFige } from "@/components/commun/GestesQuestionnaireFige";
import { RubriqueCliquable } from "@/components/commun/RubriqueCliquable";
import { LigneConformite } from "@/components/crm/LigneConformite";
import { etapeLcbft, statutGel as gelLePlusGrave } from "@/lib/etat-conformite-client";

/** Le détail des 422 du contrôle arrive sous le champ technique `reponses`
 *  (routeur lcbft, `champs_invalides`) : sans intitulé d'écran, le refus se
 *  lirait « (reponses : Cohérence de l'opération... ) », clé technique en
 *  tête d'un message par ailleurs lisible. Même patron que
 *  les autres écrans : l'écran passe ses intitulés à `messageErreur`. */
const LIBELLES_DETAIL_LCBFT: Record<string, string> = {
  reponses: "Questions sans réponse",
};

/** Pourquoi le contrôle est dû, en une ligne : les cas du mémo lus dans le
 *  dossier. Rien quand rien ne déclenche. */
function MotifsDeclenchement({ motifs }: { motifs: MotifLcbft[] }) {
  if (motifs.length === 0) return null;
  return (
    <p className="text-xs text-muted-foreground">
      À faire : {motifs.map((m) => m.libelle).join(", ")}.
    </p>
  );
}

const VARIANTE_NIVEAU: Record<NiveauLcbft, "secondary" | "default" | "destructive"> = {
  normale: "secondary",
  renforcee: "default",
  refus_propose: "destructive",
};

function BadgeNiveau({ niveau }: { niveau: NiveauLcbft }) {
  return (
    <Badge variant={VARIANTE_NIVEAU[niveau] ?? "secondary"}>
      {LIBELLE_NIVEAU_LCBFT[niveau] ?? niveau}
    </Badge>
  );
}

/** Un justificatif se dit par le cas qui l'exige (les cas marqués d'un
 *  astérisque au formulaire RLAB 2), jamais par son code technique : le libellé
 *  vient du serveur, qui y met les seuils du cabinet. */
function libelleJustificatif(code: string, resultat: EvaluationLcbft): string {
  return resultat.couperets.find((c) => c.motif === code)?.libelle ?? code;
}

/** Ce que le moteur a dit : le niveau, ce qui l'a produit, ce qu'il
 *  impose. Lu tel quel pour un contrôle figé comme pour une évaluation.
 *
 *  Une rubrique de résultat visuelle, cohérente avec le reste : le score en pastille
 *  `marque-badge` comme les états des autres écrans, la visio en pastille
 *  dédiée, et les motifs dans un bloc bordé plutôt qu'en lignes nues.
 *  L'infobulle porte ce que « Risque 2/5 » abrège, pas de sous-titre gris. */
function ResumeNiveau({ resultat }: { resultat: EvaluationLcbft }) {
  return (
    <div className="space-y-2.5 text-sm">
      <div className="flex items-center gap-2 flex-wrap">
        <BadgeNiveau niveau={resultat.niveau} />
        <span
          className="marque-badge marque-badge-neutre tabular-nums"
          title="Score de risque / seuil de vigilance renforcée"
        >
          Risque {resultat.score}/{resultat.seuil_renforcee}
        </span>
        {resultat.visio_requise && (
          <span
            className="marque-badge marque-badge-info gap-1"
            title="Visioconférence obligatoire avant toute souscription"
          >
            <Video className="h-3 w-3" aria-hidden />
            Visio obligatoire
          </span>
        )}
      </div>
      {resultat.couperets.length > 0 && (
        <ul className="space-y-1.5 rounded-card border bg-muted/20 p-3">
          {/* La gravité colore l'icône : rouge quand le cas propose le
              refus, ambre pour la vigilance renforcée - le même code
              couleur que le tableau de conformité. */}
          {resultat.couperets.map((c) => (
            <li key={c.motif} className="flex items-start gap-2 text-xs">
              <AlertTriangle
                className={`h-3.5 w-3.5 mt-0.5 shrink-0 ${
                  c.niveau === "refus_propose" ? "text-destructive" : "text-[hsl(var(--marque-warning-texte))]"
                }`}
                aria-hidden
              />
              <span>{c.libelle}</span>
            </li>
          ))}
        </ul>
      )}
      {resultat.justificatifs_requis.length > 0 && (
        <p className="text-xs">
          Justificatif à joindre au RLAB 2 pour :{" "}
          {resultat.justificatifs_requis.map((code) => libelleJustificatif(code, resultat)).join(" ; ")}.
        </p>
      )}
    </div>
  );
}

function ResumeControle({ controle }: { controle: Controle }) {
  return (
    <div className="space-y-2">
      <ResumeNiveau resultat={controle} />
      {controle.niveau_retenu && controle.niveau_retenu !== controle.niveau_calcule && (
        <p className="text-xs">
          {/* L'AUTEUR, PAS SON RÔLE : le
              responsable conformité qui retient un niveau n'est pas « le
              conseiller ». Celui qui s'engage est celui qui retient. */}
          Calculé : {LIBELLE_NIVEAU_LCBFT[controle.niveau_calcule]}. Retenu
          {controle.engage_par_nom ? ` par ${controle.engage_par_nom}` : ""} :{" "}
          {LIBELLE_NIVEAU_LCBFT[controle.niveau_retenu]}
          {controle.retenu_motif ? ` (${controle.retenu_motif})` : ""}.
        </p>
      )}
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <ShieldCheck className="h-3.5 w-3.5" />
        Engagement de {controle.engage_par_nom ?? "?"} le {dateMoyenne(controle.engagement_le)}.
      </p>
    </div>
  );
}

const LIBELLE_STATUT_CORRESPONDANCE: Record<CorrespondanceCriblage["statut"], string> = {
  a_lever: "À lever",
  levee: "Levée",
  retenue: "Retenue",
};

const CLASSE_BADGE_CORRESPONDANCE: Record<CorrespondanceCriblage["statut"], string> = {
  a_lever: "marque-badge marque-badge-destructive",
  levee: "marque-badge marque-badge-neutre",
  retenue: "marque-badge marque-badge-destructive",
};

/**
 * Les correspondances du criblage, et la LEVÉE DE DOUTE.
 *
 * POURQUOI : le 422 `criblage_moins_severe` répond au conseiller « Levez la
 * correspondance, ou reprenez la réponse ». Sans cet écran, une
 * correspondance posée par le cron resterait « à lever » pour toujours.
 *
 * JAMAIS L'OUTIL NE STATUE : les homonymes sont garantis sur les noms
 * courants, et plus d'un quart du registre n'a pas de date exploitable. Le
 * conseiller lit le nom, les motifs publiés par le Trésor, puis lève ou
 * retient avec son motif écrit. Une correspondance statuée se corrige en
 * statuant autrement : l'écran n'offre alors que le geste inverse.
 *
 * LE COMPTE RENDU AU GESTE : la décision fait souvent cesser le contrôle
 * d'être dû, et la fenêtre ne doit pas se démonter avec sa ligne sans rien
 * dire. Elle reste ouverte, et la phrase
 * confirme ce qui vient d'être décidé ; le refus s'écrit au même endroit.
 */
function CorrespondancesCriblage({
  correspondances, quandStatuee, peutStatuer,
}: {
  correspondances: CorrespondanceCriblage[];
  quandStatuee: () => Promise<void>;
  /** `peut_controler_lcbft` : sans lui, la décision se
   *  lit, elle ne se prend pas. */
  peutStatuer: boolean;
}) {
  const [geste, setGeste] = useState<{ id: string; statut: "levee" | "retenue" } | null>(null);
  const [motif, setMotif] = useState("");
  const [enCours, setEnCours] = useState(false);
  const { compteRendu, fait, refus, effacer } = useCompteRendu();

  if (correspondances.length === 0) return null;

  const ouvrir = (id: string, statut: "levee" | "retenue") => {
    effacer();
    setMotif("");
    setGeste((g) => (g && g.id === id && g.statut === statut ? null : { id, statut }));
  };

  const statuer = async () => {
    if (!geste || motif.trim() === "") return;
    setEnCours(true);
    effacer();
    try {
      await statuerCorrespondance(geste.id, geste.statut, motif.trim());
      setGeste(null);
      setMotif("");
      await quandStatuee();
      fait(geste.statut === "levee" ? "Gel levé." : "Gel retenu.");
    } catch (e) {
      refus(e, "La décision n'a pas pu être enregistrée.");
    } finally {
      setEnCours(false);
    }
  };

  return (
    <div className="space-y-3 rounded-card border bg-muted/20 p-3">
      <p className="text-xs font-medium">Correspondances au registre national des gels</p>
      {correspondances.map((c) => (
        <div key={c.id} className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <AlertTriangle
              className={`h-3.5 w-3.5 shrink-0 ${
                c.statut === "levee" ? "text-muted-foreground" : "text-destructive"
              }`}
              aria-hidden
            />
            <span className="font-medium">{c.nom_registre}</span>
            {c.source === "alias" && <span className="text-muted-foreground">par alias</span>}
            {c.date_naissance_registre && (
              <span className="text-muted-foreground">
                né(e) le {dateMoyenne(c.date_naissance_registre)}
              </span>
            )}
            <span className={CLASSE_BADGE_CORRESPONDANCE[c.statut]}>
              {LIBELLE_STATUT_CORRESPONDANCE[c.statut]}
            </span>
            {/* LA BORDURE EST POSÉE À LA MAIN (`border-input`, celle des
                selects de la même fenêtre) : dans cette charte, ni `outline`
                ni `secondary` ne rendent un bouton visible sur fond clair -
                mesuré au navigateur, fond blanc et bordure à
                0px, la pilule ne tenait que par son libellé. Le geste
                inverse reste offert sur une ligne statuée : une
                correspondance se corrige en statuant autrement. */}
            <span className="ml-auto flex items-center gap-1.5">
              {peutStatuer && c.statut !== "levee" && (
                <Button variant="secondary" size="sm"
                  className="h-7 px-2 border border-input"
                  onClick={() => ouvrir(c.id, "levee")}>
                  Lever
                </Button>
              )}
              {peutStatuer && c.statut !== "retenue" && (
                <Button variant="secondary" size="sm"
                  className="h-7 px-2 border border-input"
                  onClick={() => ouvrir(c.id, "retenue")}>
                  Retenir
                </Button>
              )}
            </span>
          </div>
          {c.motifs_registre && (
            <p className="text-xs text-muted-foreground">{c.motifs_registre}</p>
          )}
          {c.fondements.length > 0 && (
            <p className="text-xs text-muted-foreground">{c.fondements.join(" ; ")}</p>
          )}
          {c.statut !== "a_lever" && c.statue_le && (
            <p className="text-xs">
              {LIBELLE_STATUT_CORRESPONDANCE[c.statut]}{c.statue_par_nom ? ` par ${c.statue_par_nom}` : ""} le{" "}
              {dateMoyenne(c.statue_le)}
              {c.motif ? ` : ${c.motif}` : ""}.
            </p>
          )}
          {geste?.id === c.id && (
            <div className="flex items-end gap-2 pt-1">
              <div className="flex-1 space-y-1">
                <Label htmlFor={`criblage-motif-${c.id}`} className="text-xs">
                  Motif de la décision
                </Label>
                <Textarea
                  id={`criblage-motif-${c.id}`}
                  value={motif}
                  onChange={(e) => setMotif(e.target.value)}
                  rows={2}
                />
              </div>
              <Button
                onClick={statuer}
                disabled={motif.trim() === "" || enCours}
                className="gap-1.5"
              >
                {enCours && <Loader2 className="h-4 w-4 animate-spin" />}
                {geste.statut === "levee" ? "Lever" : "Retenir"}
              </Button>
            </div>
          )}
        </div>
      ))}
      <CompteRendu valeur={compteRendu} />
    </div>
  );
}

/** Une question conditionnelle n'est posée que quand sa condition tient
 *  (fonction d'une PPE, identité d'un tiers payeur). */
function questionPosee(question: QuestionLcbft, reponses: ReponsesLcbft): boolean {
  if (!question.si) return true;
  return question.si.valeurs.includes(reponses[question.si.cle] as string | boolean);
}

const CLASSE_SELECT = "flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm";

/* Un menu sans réponse s'ouvre VIDE, sans
   « Choisir » ; il ne propose que les réponses prévues. Cette option vide,
   cachée et inactive, n'est là que pour qu'un `<select>` contrôlé sans valeur
   n'affiche pas sa première réponse : React la sélectionnerait à défaut d'une
   option de valeur "", et le CGP lirait une réponse qu'il n'a pas donnée. Une
   réponse donnée ne s'efface plus d'ici ; elle se change. */
const SANS_REPONSE = <option value="" disabled hidden />;

/* Un `<select>` NATIF plutôt que le Select de shadcn : dix-neuf questions
   d'affilée se remplissent au clavier, et le formulaire se teste sans
   simuler les gestes d'un menu flottant. C'est un formulaire de contrôle,
   pas une vitrine. */
function ChampQuestion({
  question, valeur, poser,
}: {
  question: QuestionLcbft;
  valeur: string | number | boolean | null | undefined;
  poser: (valeur: string | number | boolean | null) => void;
}) {
  const id = `lcbft-${question.cle}`;
  const libelle = question.obligatoire ? question.question : `${question.question} (facultatif)`;
  let champ: JSX.Element;
  if (question.type === "single") {
    champ = (
      <select id={id} className={CLASSE_SELECT} value={typeof valeur === "string" ? valeur : ""}
        onChange={(e) => poser(e.target.value === "" ? null : e.target.value)}>
        {SANS_REPONSE}
        {question.options.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
      </select>
    );
  } else if (question.type === "bool") {
    champ = (
      <select id={id} className={CLASSE_SELECT}
        value={valeur === true ? "oui" : valeur === false ? "non" : ""}
        onChange={(e) => poser(e.target.value === "" ? null : e.target.value === "oui")}>
        {SANS_REPONSE}
        <option value="oui">Oui</option>
        <option value="non">Non</option>
      </select>
    );
  } else if (question.type === "montant") {
    champ = (
      <ChampDecimal id={id} min={0} className="h-9"
        value={typeof valeur === "number" ? valeur : ""}
        onChange={(v) => poser(v === "" ? null : Number(v))} />
    );
  } else {
    champ = (
      <Input id={id} className="h-9" maxLength={300} value={typeof valeur === "string" ? valeur : ""}
        onChange={(e) => poser(e.target.value === "" ? null : e.target.value)} />
    );
  }
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs">{libelle}</Label>
      {champ}
    </div>
  );
}

/** Les montants que le CRM impose au contrôle (proposition, acte de gestion)
 *  et que la définition ne sert pas : ils ne se demandent plus au conseiller
 *  Libellés du moteur (`services/lcbft.py`, `QUESTIONS`). */
const MONTANTS_IMPOSES: [string, string][] = [
  ["montant_versement", "Montant du versement"],
  ["montant_versement_12_mois", "Cumul des versements sur douze mois"],
];

function FormulaireLcbft({
  personneId, modele, quandFige, reponsesImposees,
  peutStatuer,
}: {
  personneId: string;
  modele: ModeleLcbft;
  /** `peut_controler_lcbft` de l'état, lu par l'appelant :
   *  « Lever » et « Retenir » suivent la règle de « Contrôler ». */
  peutStatuer: boolean;
  quandFige: () => void;
  /** Ce que l'ACTE impose, servi par le back : le
   *  montant du rachat ou du versement, le cumul sur douze mois, la
   *  précocité d'un rachat. Ces réponses-là ne se saisissent pas, elles
   *  sont dans l'acte : les redemander ferait recopier au conseiller un
   *  chiffre que le CRM connaît, avec le risque d'erreur que ça porte. */
  reponsesImposees?: ReponsesLcbft;
}) {
  const client = useQueryClient();
  const definition = useDefinitionLcbft();
  /* Le criblage du jour pré-remplit la question du gel des avoirs :
     c'est une constatation machine, pas une appréciation du conseiller. */
  const criblage = useQuery({
    queryKey: ["personne", personneId, "criblage"],
    queryFn: () => lireCriblage(personneId),
  });
  const [reponses, setReponses] = useState<ReponsesLcbft>({});
  const [evaluation, setEvaluation] = useState<EvaluationLcbft | null>(null);
  const [retenu, setRetenu] = useState<"" | NiveauLcbft>("");
  const [motif, setMotif] = useState("");
  const [engagement, setEngagement] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [enCours, setEnCours] = useState(false);

  useEffect(() => {
    if (!criblage.data) return;
    setReponses((r) => r.gel_avoirs === undefined ? { ...r, gel_avoirs: criblage.data.etat } : r);
  }, [criblage.data]);

  /* Les réponses que l'ACTE impose, posées une fois à l'ouverture. Même
     règle que le criblage juste au-dessus : ce qui est une constatation
     machine se pose, ce qui est une appréciation reste au conseiller - et
     il peut corriger, ces champs restent éditables. `??=` par clé, jamais
     un remplacement du bloc : une saisie déjà faite ne se perd pas si la
     requête de l'acte revient. */
  const imposees = JSON.stringify(reponsesImposees ?? {});
  useEffect(() => {
    const valeurs = JSON.parse(imposees) as ReponsesLcbft;
    if (Object.keys(valeurs).length === 0) return;
    setReponses((r) => {
      const suite = { ...r };
      for (const [cle, valeur] of Object.entries(valeurs)) {
        if (suite[cle] === undefined) suite[cle] = valeur;
      }
      return suite;
    });
  }, [imposees]);

  /* Toute réponse qui bouge PÉRIME l'évaluation : le niveau retenu et
     l'engagement se sont donnés sur un calcul qui n'existe plus. */
  const poser = (cle: string, valeur: string | number | boolean | null) => {
    setReponses((r) => ({ ...r, [cle]: valeur }));
    setEvaluation(null);
    setRetenu("");
    setEngagement(false);
  };

  /* Ce qui part au serveur : sur un contrôle client, jamais une réponse à
     une question d'opération, même préremplie. Le 422 désignerait un champ
     que l'écran ne montre pas. */
  /* Une question conditionnelle masquée ne part pas : la réponse tapée
     avant que sa condition ne tombe n'a plus d'objet. */
  const masquees = new Set(
    (definition.data?.questions ?? []).filter((q) => !questionPosee(q, reponses)).map((q) => q.cle),
  );
  const reponsesEnvoyees = (): ReponsesLcbft => {
    if (!definition.data) return reponses;
    const operation = new Set(
      modele === "lcbft_client"
        ? definition.data.questions.filter((q) => q.operation).map((q) => q.cle)
        : [],
    );
    return Object.fromEntries(
      Object.entries(reponses).filter(([cle]) => !operation.has(cle) && !masquees.has(cle)),
    ) as ReponsesLcbft;
  };

  const evaluer = async () => {
    setErreur(null);
    setEnCours(true);
    try {
      setEvaluation(await evaluerLcbft(personneId, reponsesEnvoyees(), modele));
    } catch (e) {
      setErreur(messageErreur(e, "L'évaluation n'a pas abouti.", LIBELLES_DETAIL_LCBFT));
    } finally {
      setEnCours(false);
    }
  };

  const figer = async () => {
    if (!evaluation) return;
    setErreur(null);
    setEnCours(true);
    try {
      await enregistrerControleLcbft(personneId, {
        modele,
        reponses: reponsesEnvoyees(),
        engagement: true,
        niveau_retenu: retenu || null,
        retenu_motif: retenu ? motif.trim() : null,
      });
      await client.invalidateQueries({ queryKey: clesLcbft(personneId) });
      quandFige();
    } catch (e) {
      setErreur(messageErreur(e, "Le contrôle n'a pas pu être figé.", LIBELLES_DETAIL_LCBFT));
    } finally {
      setEnCours(false);
    }
  };

  /* On MONTE, jamais on ne descend : seuls les niveaux au moins
     aussi sévères que le calcul sont proposés. */
  const rangCalcule = evaluation ? NIVEAUX_LCBFT.indexOf(evaluation.niveau) : 0;
  const plusSeveres = NIVEAUX_LCBFT.filter((_, rang) => rang > rangCalcule);
  const motifManquant = retenu !== "" && motif.trim() === "";
  const peutFiger = !!evaluation && engagement && !motifManquant && !enCours;

  if (definition.isLoading) {
    return <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />Chargement du questionnaire…</p>;
  }
  if (!definition.data) {
    return <p className="text-sm text-muted-foreground">{messageErreur(definition.error, "Le questionnaire n'a pas pu être chargé.")}</p>;
  }

  return (
    <div className="space-y-4">
      <div className="grid items-end gap-3 sm:grid-cols-2">
        {/* Le montant que le CRM impose se LIT avant de s'engager,
            plutôt que de partir dans l'évaluation sans paraître. Il ne
            se saisit pas. */}
        {MONTANTS_IMPOSES.filter(([cle]) => typeof reponses[cle] === "number").map(([cle, libelle]) => (
          <div key={cle} className="space-y-1">
            <Label htmlFor={`lcbft-${cle}`} className="text-xs">{libelle}</Label>
            <Input id={`lcbft-${cle}`} className="h-9" value={euros(reponses[cle] as number)} disabled readOnly />
          </div>
        ))}
        {/* Les questions d'un acte restent au contrôle d'affaire : le
            contrôle client n'a pas d'opération. */}
        {definition.data.questions.filter((q) => (modele !== "lcbft_client" || !q.operation) && questionPosee(q, reponses)).map((q) => (
          <ChampQuestion key={q.cle} question={q} valeur={reponses[q.cle]} poser={(v) => poser(q.cle, v)} />
        ))}
        {/* « ÉVALUER » DANS LA GRILLE, SUR LA LIGNE DU DERNIER CHAMP, en
            bas à droite. Sous la grille, il coûterait une rangée entière,
            celle qui ferait apparaître la barre de défilement.
            Il occupe la case laissée libre par le nombre impair de
            questions ; à nombre pair, il prend la sienne, toujours à
            droite. `items-end` aligne son bas sur celui des champs, dont
            le libellé peut tenir sur deux lignes. */}
        {!evaluation && (
          <div className="flex justify-end">
            <Button onClick={evaluer} disabled={enCours} className="gap-1.5">
              {enCours && <Loader2 className="h-4 w-4 animate-spin" />}Évaluer
            </Button>
          </div>
        )}
      </div>
      {criblage.data && (
        <CorrespondancesCriblage
          correspondances={criblage.data.correspondances}
          peutStatuer={peutStatuer}
          quandStatuee={async () => {
            /* La décision change la constatation : l'état recriblé remplace
               la réponse `gel_avoirs` (via `poser`, qui périme l'évaluation
               en cours : le niveau retenu et l'engagement se sont donnés sur
               un couperet qui n'existe plus), et l'état LCB-FT se recharge :
               le déclenchement du contrôle client lit les correspondances. */
            const neuf = await criblage.refetch();
            if (neuf.data) poser("gel_avoirs", neuf.data.etat);
            await client.invalidateQueries({ queryKey: clesLcbft(personneId) });
          }}
        />
      )}
      {criblage.data && !criblage.data.registre_disponible && (
        <p className="text-xs text-muted-foreground">
          Registre des gels indisponible ou périmé : criblage non concluant.
        </p>
      )}
      {erreur && <p className="text-sm text-destructive">{erreur}</p>}

      {/* LE RÉSULTAT ET L'ENGAGEMENT : le résumé du moteur en tête, puis la décision du
          conseiller en grille (niveau retenu et son motif côte à côte),
          et la ligne d'engagement fermée par le bouton, séparée d'un filet.
          Le `<select>` natif reste : même `CLASSE_SELECT` que les dix-neuf
          questions au-dessus, changer de composant ici jurerait. */}
      {evaluation && (
        <div className="space-y-4 rounded-card border p-4">
          <ResumeNiveau resultat={evaluation} />
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="lcbft-retenu" className="text-xs">Niveau retenu</Label>
              <select id="lcbft-retenu" className={CLASSE_SELECT} value={retenu}
                onChange={(e) => setRetenu(e.target.value as "" | NiveauLcbft)}>
                <option value="">Celui du calcul ({LIBELLE_NIVEAU_LCBFT[evaluation.niveau]})</option>
                {plusSeveres.map((n) => <option key={n} value={n}>{LIBELLE_NIVEAU_LCBFT[n]}</option>)}
              </select>
            </div>
            {retenu !== "" && (
              <div className="space-y-1">
                <Label htmlFor="lcbft-motif" className="text-xs">Motif du niveau retenu</Label>
                <Textarea id="lcbft-motif" value={motif} onChange={(e) => setMotif(e.target.value)} rows={2} />
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3">
            <div className="flex items-center gap-2">
              <Checkbox id="lcbft-engagement" checked={engagement} onCheckedChange={(c) => setEngagement(c === true)} />
              <Label htmlFor="lcbft-engagement" className="text-xs">
                Je m'engage sur ce niveau de vigilance (engagement interne horodaté)
              </Label>
            </div>
            {/* Le verbe nu : la fenêtre est
                celle du contrôle, « le contrôle » le redisait. */}
            <Button onClick={figer} disabled={!peutFiger} className="gap-1.5">
              {enCours && <Loader2 className="h-4 w-4 animate-spin" />}Figer
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}


/** La levée de doute d'un gel, qui, quand, motif : une ligne,
 *  la même en lecture et dans la carte. */
function DecisionGel({ decision: c, className = "" }: { decision: CorrespondanceCriblage; className?: string }) {
  return (
    <p className={`text-xs ${className}`}>
      Gel {c.statut === "levee" ? "levé" : "retenu"} le {dateCourte(c.statue_le)}
      {c.statue_par_nom ? ` par ${c.statue_par_nom}` : ""}{c.motif ? ` : ${c.motif}` : ""}.
    </p>
  );
}

export function ControleLcbft({
  personneId, modele, variante = "carte",
  reponsesImposees, requis = false, motifs: motifsOperation = [], lecture = false,
}: {
  personneId: string;
  modele: ModeleLcbft;
  /** CONSULTATION SEULE (tiroir d'une affaire signée) :
   *  l'état et le PDF du dernier contrôle restent, ni « Contrôler » ni
   *  rubrique cliquable. */
  lecture?: boolean;
  /** Niveau OPÉRATION seulement : `lcbft_requis` et `lcbft_motifs` de la
   *  ligne de business potentiel. Le niveau client les ignore, il lit
   *  `requis` et `motifs` de l'état. Sans `requis`, l'opération se
   *  tait comme le client, et ce n'est pas à chaque écran d'appelant d'y penser. */
  requis?: boolean;
  motifs?: MotifLcbft[];
  /** Ce que l'ACTE DE GESTION impose au questionnaire.
   *  Servi par le back sur chaque événement d'affaire
   *  (`lcbft_prefill`) : montant du rachat ou du versement, cumul sur douze
   *  mois, précocité. Passe-plat jusqu'au formulaire. */
  reponsesImposees?: ReponsesLcbft;
  /** `ligne` (dans « Conformité client ») : le contrôle prend la place et le dessin d'une ligne
   *  document de l'enveloppe, repliable, avec « Nouveau contrôle » à
   *  droite là où un document affiche son statut. `carte` : la carte
   *  pleine, pour la ligne de business potentiel. */
  variante?: "carte" | "ligne" | "conformite";
}) {
  const etat = useEtatLcbft(personneId);
  const [ouvert, setOuvert] = useState(false);
  const estClient = modele === "lcbft_client";
  const historique = (etat.data?.historique ?? []).filter((c) => c.modele === modele);
  const dernier = etat.data?.client ?? null;
  const titre = estClient ? "Contrôle LCB-FT client" : "Contrôle LCB-FT de l'affaire";
  const enLigne = variante === "ligne";
  /* Le geste suit la règle du serveur (`peut_controler_lcbft`) : écrire le dossier,
     ou porter la conformité de son cabinet. */
  const peutControler = !lecture && etat.data?.peut_controler_lcbft !== false;
  /* AUCUN NIVEAU NE SORT S'IL N'EST PAS DÛ. Le serveur le dit :
     `requis` de l'état pour le client, `lcbft_requis` de la ligne pour
     l'opération, passé en prop. Tant que le client n'a pas sa réponse, rien :
     une ligne qui apparaît puis disparaît se lirait comme une alerte. Un
     contrôle déjà figé reste lisible, quoi que le dossier déclenche
     aujourd'hui. */
  const motifs = estClient ? etat.data?.motifs ?? [] : motifsOperation;
  const du = estClient ? !!etat.data?.requis : requis;
  /* Ce que la FICHE sait (résidence fiscale, situation, PPE) sous ce que
     l'appelant impose, pour les deux contrôles : le contrôle d'un acte ne
     reçoit pas que les montants de l'acte, la fiche est reprise aussi. */
  const imposees: ReponsesLcbft = { ...(etat.data?.prefill ?? {}), ...(reponsesImposees ?? {}) };
  /* LE GEL SE LIT SUR LA FICHE. Le badge de la liste Clients signés, même priorité (le
     retenu prime), en tête de la ligne : la fiche ouverte depuis la tuile
     « Gels à lever » doit dire le gel. Et la levée de doute reste
     lisible, qui, quand, motif : elle fait cesser le contrôle d'être dû, et
     la ligne ne doit pas disparaître avec la seule trace de la décision. */
  const correspondances = estClient ? etat.data?.correspondances ?? [] : [];
  const statutGel = correspondances.some((c) => c.statut === "retenue")
    ? "correspondance_retenue"
    : correspondances.some((c) => c.statut === "a_lever")
      ? "correspondance_a_lever"
      : null;
  const decisions = correspondances.filter((c) => c.statut !== "a_lever" && c.statue_le);
  if (estClient && !etat.data) return null;
  /* `ouvert` : la fenêtre reste montée pendant qu'on y travaille, même si la
     décision qu'on vient d'y prendre rend le contrôle non dû. */
  if (!du && !dernier && correspondances.length === 0 && !ouvert) return null;

  const fenetre = (
    <Dialog open={ouvert} onOpenChange={setOuvert}>
      {/* PLUS LARGE, POUR TENIR SANS SCROLL : tout sur une page, et les
          questions longues sur une seule ligne. En
          `3xl`, un libellé comme « Opération complexe, inhabituelle ou
          sans justification économique » passait à la ligne et poussait
          son champ d'un cran, décalant les deux colonnes l'une par
          rapport à l'autre. `max-h` reste : c'est un filet pour les
          petits écrans, pas la mise en page attendue. */}
      <DialogContent aria-describedby={undefined} className="max-w-5xl sm:max-w-5xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{titre}</DialogTitle>
        </DialogHeader>
        {ouvert && (
          <FormulaireLcbft
            personneId={personneId} modele={modele}
            quandFige={() => setOuvert(false)}
            reponsesImposees={imposees}
            peutStatuer={peutControler}
          />
        )}
      </DialogContent>
    </Dialog>
  );

  /* LA LIGNE DE LA CONFORMITÉ CLIENT : le dessin de ses voisines DER et bilan, rond
     d'état, titre, phrase d'état (« Contrôlé le ... · vigilance normale ·
     aucun gel »), un geste. Les gestes : « Contrôler » (en
     mot tant que rien n'est figé, en icône ensuite pour un nouveau contrôle),
     le PDF du contrôle figé (« Voir », téléchargement en icône), la rubrique
     entière qui ouvre le contrôle, la levée de doute d'un gel sous la
     phrase. */
  if (variante === "conformite") {
    const etape = etapeLcbft(etat.data);
    const gel = gelLePlusGrave(correspondances);
    const motGel = gel === "retenue" ? "gel retenu"
      : gel === "a_lever" ? "gel à lever"
        : correspondances.some((c) => c.statut === "levee") ? "gel levé" : "aucun gel";
    const phrase = dernier
      ? `Contrôlé le ${dateMoyenne(dernier.valide_le ?? dernier.engagement_le)} · ${(LIBELLE_NIVEAU_LCBFT[dernier.niveau] ?? dernier.niveau).toLocaleLowerCase("fr")} · ${motGel}`
      : gel ? `Jamais contrôlé · ${motGel}` : "Jamais contrôlé";
    return (
      <>
        <LigneConformite
          rond={etape?.rond ?? "a_faire"}
          titre={titre}
          etat={phrase}
          onOuvrir={peutControler ? () => setOuvert(true) : undefined}
          libelleOuvrir={`Ouvrir le ${titre}`}
          sous={decisions.length > 0 && (
            <div className="mt-1 space-y-0.5 text-muted-foreground">
              {decisions.map((c) => <DecisionGel key={c.id} decision={c} />)}
            </div>
          )}
          geste={(
            <>
              {/* Le geste en mot au bout de la ligne : « Contrôler » tant que
                  rien n'est figé, « Voir » ensuite (le nouveau contrôle passe
                  alors en icône, devant). */}
              {peutControler && (
                <BoutonControler
                  precision="LCB-FT" variant="outline" compact={!!dernier}
                  onClick={() => setOuvert(true)}
                />
              )}
              {dernier && <GestesQuestionnaireFige envoiId={dernier.id} titre={titre} enLigne />}
            </>
          )}
          testId="ligne-lcbft-client"
        />
        {fenetre}
      </>
    );
  }

  /* EN LECTURE, LA LIGNE DE SES VOISINES : dans le tiroir d'une affaire
     signée, DER et bilan sont des `rubrique-conformite` grises ; une carte
     blanche détonnerait. Un contrôle dû jamais figé dit
     « À faire », comme la LCB-FT de l'affaire juste en dessous. */
  if (enLigne && lecture) {
    return (
      <div className="rubrique-conformite">
        <p className="flex min-w-0 items-center gap-2 font-medium">
          <FileText className="h-4 w-4 text-accent shrink-0" aria-hidden />
          <span className="truncate">{estClient ? "LCB-FT client" : "LCB-FT de l'affaire"}</span>
        </p>
        <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
          {statutGel && <BadgeLcbftClient statut={statutGel} />}
          {dernier ? (
            <>
              <BadgeNiveau niveau={dernier.niveau} />
              <GestesQuestionnaireFige envoiId={dernier.id} titre={titre} />
            </>
          ) : du && <BadgeEtatDocument etat="a_faire" />}
        </div>
        {decisions.map((c) => <DecisionGel key={c.id} decision={c} className="basis-full" />)}
      </div>
    );
  }

  return (
    <Card className="marque-card">
      {/* EXACTEMENT LE GABARIT DU DER ET DU BILAN : mêmes dimensions, même
          dessin, et le bloc entier est cliquable.

          `py-3` et non `pb-2` : c'est la hauteur de `DocumentReglementaireCard`
          en lecture, et c'est elle qui centre le contenu dans la carte, avec
          `pb-2`, la ligne se collait au haut du bloc et son voisin ne lui
          ressemblait plus.

          LA RUBRIQUE ENTIÈRE OUVRE LE CONTRÔLE, les boutons par-dessus :
          cliquer « Télécharger » télécharge, cliquer ailleurs ouvre. En LIGNE
          seulement : la carte pleine (fenêtre du contrôle, ligne de business
          potentiel) porte déjà le formulaire, la rendre cliquable ouvrirait ce
          qui est ouvert. */}
      <CardHeader className={enLigne ? "py-3" : "pb-2"}>
        <RubriqueCliquable
          onOuvrir={enLigne && peutControler ? () => setOuvert(true) : undefined}
          libelleOuvrir={`Ouvrir le ${titre}`}
          className={enLigne ? "text-sm font-medium" : "pointer-events-none [&>button]:hidden"}
        >
          {enLigne ? (
            /* NI PLIER NI DÉPLIER : le bloc tient en trois lignes (l'état
               du dernier contrôle et ce qui le déclenche), un chevron ferait
               payer un clic pour les lire. Les lignes documents
               voisines ne se replient plus non plus.

               « LCB-FT CLIENT » et non « LCB-FT » (même demande : « on va
               préciser que c'est client, parce qu'il en existe un autre
               pour l'affaire »). L'abréviation nue laissait deviner
               lequel des deux contrôles on regardait. */
            <p className="flex min-w-0 grow basis-full items-center gap-2 sm:basis-0 text-sm font-medium">
              <FileText className="h-4 w-4 text-accent shrink-0" aria-hidden />
              <span className="rubrique-nom truncate">
                {estClient ? "LCB-FT client" : "LCB-FT de l'affaire"}
              </span>
            </p>
          ) : (
            <CardTitle className="typo-card-title">{titre}</CardTitle>
          )}
          {/* `min-w-0 flex-wrap` et non `shrink-0` : à 390 px, la rangée
              passerait sous le nom en gardant sa largeur entière, et
              « Contrôler » sortirait de l'écran. Elle se replie dans la
              largeur de la carte. */}
          <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
            {enLigne && statutGel && <BadgeLcbftClient statut={statutGel} />}
            {enLigne && dernier && <BadgeNiveau niveau={dernier.niveau} />}
            {/* UNE FOIS CONTRÔLÉ, C'EST UN DOCUMENT, comme le DER et le
                bilan : il s'ouvre dans un nouvel onglet ou se télécharge.
                Le contrôle figé EST un questionnaire figé, il a donc déjà
                son PDF : c'est
                la même route que les trois autres questionnaires, aucun
                document de plus à fabriquer. */}
            {enLigne && dernier && (
              <GestesQuestionnaireFige envoiId={dernier.id} titre={titre} />
            )}
            {/* LE MÊME BOUTON QUE LE DER ET LE BILAN (même demande : « tu
                mets contrôler et un petit icône [...] un bouton vert pour
                contrôler, comme pour les autres »). C'était une pilule
                blanche « Nouveau contrôle » : deux mots et une autre
                couleur pour un geste de même rang que ses voisins. */}
            {peutControler && (
              <BoutonControler precision="LCB-FT" onClick={() => setOuvert(true)} />
            )}
          </div>
        </RubriqueCliquable>
      </CardHeader>
      {/* LA SEULE EXCEPTION À « RIEN SOUS LE TITRE » : la levée de doute
          d'un gel est une pièce que le contrôle vient lire. */}
      {enLigne && decisions.length > 0 && (
        <CardContent className="space-y-1 pb-3 pt-0">
          {decisions.map((c) => <DecisionGel key={c.id} decision={c} />)}
        </CardContent>
      )}
      {/* RIEN SOUS LE TITRE DANS LA LIGNE DE CONFORMITÉ : le titre et les
          boutons. « Aucun contrôle figé. » redirait ce que le bouton
          vert annonce, et le motif de déclenchement relevait du contrôle
          lui-même, où il est déjà rappelé. La carte PLEINE (ligne de
          business potentiel, fenêtre du contrôle) garde tout : c'est là
          qu'on travaille le dossier. */}
      {!enLigne && (
      <CardContent className="space-y-3">
        {etat.isLoading ? (
          <SqueletteLignes />
        ) : dernier ? (
          <>
            <ResumeControle controle={dernier} />
            <MotifsDeclenchement motifs={motifs} />
          </>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">Aucun contrôle figé.</p>
            <MotifsDeclenchement motifs={motifs} />
          </>
        )}
        {historique.length > 1 && (
          <div className="space-y-1 border-t pt-2">
            <p className="text-xs font-medium">Contrôles précédents</p>
            <ul className="space-y-0.5">
              {historique.slice(1).map((c) => (
                <li key={c.id} className="text-xs text-muted-foreground flex items-center gap-2">
                  <span>{dateMoyenne(c.valide_le)}</span>
                  <span>{LIBELLE_NIVEAU_LCBFT[c.niveau]}</span>
                  <span>{c.engage_par_nom ?? ""}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
      )}
      {fenetre}
    </Card>
  );
}
