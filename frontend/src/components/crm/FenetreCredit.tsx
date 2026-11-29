/**
 * LA FENÊTRE D'UN CRÉDIT, celle du bloc Charges d'emprunt. Ses champs
 * (`ChampsDuPret`) servent aussi la section Crédit de la fenêtre du bien
 * (`CreditDuBien`), sans seconde fenêtre.
 *
 * - Immobilier (`estCreditImmobilier` : de type immobilier, ou rattaché à un
 *   bien sans type qui dise le contraire) : bien rattaché · type de prêt ·
 *   établissement prêteur · détenteur · capital emprunté · date de début ·
 *   durée · taux · mensualité · capital restant dû · date de fin (calculée).
 *   Le libellé se génère depuis le bien (`libelleDuCredit`).
 * - Autre crédit : libellé libre · établissement prêteur · détenteur ·
 *   capital emprunté · date de début · durée · taux · mensualité · capital
 *   restant dû · date de fin (calculée).
 *
 * Règles :
 * - aucun champ pré-rempli ni proposé en grisé ; la mensualité et le capital
 *   restant dû ne se montrent calculés (toujours saisissables) qu'avec taux,
 *   durée, capital emprunté et date de début saisis. Pas d'alerte « Manque : … ».
 * - pas de « Le libellé se génère depuis le bien rattaché. ».
 * - un prêt créé depuis la fenêtre du bien (`origine: "bien"`) n'a
 *   ni « Bien rattaché » ni « Répartition » : il suit le bien.
 * - rattaché à un bien qui dit son détenteur, la
 *   répartition se lit, reprise du bien, sans menu.
 * - « Type de prêt » Amortissable · PTZ · In fine · Autre (`nature`) ;
 *   PTZ pose le taux à 0 %, en lecture, et le libellé « PTZ · nom du bien ».
 *
 * RIEN N'EST DÉTRUIT : la fenêtre ne réécrit que ce qu'on y touche ; une
 * nature d'avant (relais, différé) se lit « Autre » et reste stockée tant
 * qu'on ne change pas le type.
 *
 * LA MENSUALITÉ se lit et se saisit telle que la banque la prélève, assurance
 * comprise. Le stockage reste celui d'avant : `mensualite` hors assurance, la
 * prime à part (`assurance.prime_mensuelle`, ou un taux d'assurance d'avant).
 *
 * UNE ÉCHÉANCE NON MENSUELLE SE NOMME : « Échéance
 * trimestrielle » ou « Échéance annuelle », prime de la période comprise.
 *
 * `date_valorisation` n'a pas de champ : un capital restant dû saisi la pose
 * au jour de Paris, et un capital d'avant sans date la prend à
 * l'enregistrement.
 *
 * Dessin :
 * - la mensualité et le capital restant dû calculés ne se servent pas en
 *   placeholder gris (lus comme des champs vides) : le champ reste vide et
 *   saisissable, la valeur calculée se lit dessous, « Calculée : 1 109 € »,
 *   hors du libellé du champ.
 * - « Date de fin (calculée) » en bas, après ce qui se calcule, dans
 *   les deux fenêtres ; pas d'aide qui redise le placeholder du libellé ;
 *   « Enregistrer » éteint tant qu'aucun montant (capital emprunté, mensualité
 *   ou capital restant dû) n'est saisi, et l'aide du pied le dit.
 * - « Détenteur », comme les actifs et les revenus (ni « Répartition » ni
 *   « Titulaire » ; la clé stockée reste `titulaire`).
 * - le gabarit commun (`GabaritFenetre`), pied toujours visible.
 * - le pied commun (`PiedFenetre`), avec « Supprimer » sur un crédit
 *   existant ; un seul composant de champs pour les deux fenêtres
 *   (`ChampsDuPret`).
 */
import { useRef, useState, type ReactNode } from "react";

import ChampMontant from "@/components/commun/ChampMontant";
import { Field } from "@/components/commun/ChampsFiche";
import { ConfirmationSuppression } from "@/components/commun/CorbeilleConfirmee";
import {
  CORPS_FENETRE, ENTETE_FENETRE, FENETRE_SAISIE, PiedFenetre,
} from "@/components/commun/GabaritFenetre";
import { RangeeSouple } from "@/components/societe/champs";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  ECHEANCES_PAR_AN, detailCredit, estCreditImmobilier, libelleDuCredit, mensualiteEtCrdCalculables,
  typeDeCreditDuBien, type Credit,
} from "@/lib/bilan-credits";
import { estRenseigne, type TitulaireRevenu } from "@/lib/bilan-revenus";
import { focaliserApresSuppression, placeDeLaLigne, type PlaceDeLigne } from "@/lib/focus-suppression";
import { dateMoyenne, euros, jourDeParis, montantEnNombre } from "@/lib/formats";
import { ChampDateIso } from "@/components/commun/ChampDate";

export type BienDeCredit = {
  id: string;
  libelle: string;
  /** Le type et le nom du bien : ils font le libellé généré. */
  type?: string;
  description?: string;
  /** L'attribution du bien, traduite en position : la répartition reprise du bien. */
  titulaire?: TitulaireRevenu;
  /** Un bien au nom d'un enfant, que la position ne
   *  dit pas : son prénom, le détenteur que ses crédits affichent (comme la
   *  ligne du bien et les barres, qui le rangent à « Enfants »). */
  detenteurEnfant?: string;
};
export type PersonneDeCredit = { cle: TitulaireRevenu; libelle: string };

/** Le titulaire commun se dit « Commun », comme
 *  sur les actifs et au bilan imprimé (« Les deux » avant) ; la clé stockée
 *  reste `foyer`. */
const LIBELLE_COMMUN = "Commun";

const LIBELLES_TITULAIRES_D_AVANT: Record<string, string> = { indivision: "Indivision", foyer: LIBELLE_COMMUN };

/** Le nom d'un titulaire de crédit, par prénom (« Commun » pour le foyer). */
export function libelleDuTitulaire(titulaire: string | undefined, personnes: PersonneDeCredit[]): string {
  return personnes.find((p) => p.cle === titulaire)?.libelle
    ?? LIBELLES_TITULAIRES_D_AVANT[titulaire ?? ""] ?? LIBELLE_COMMUN;
}

/** Le nom du champ de l'échéance, selon la périodicité du prêt. */
const LIBELLES_ECHEANCE: Record<string, string> = {
  trimestrielle: "Échéance trimestrielle", annuelle: "Échéance annuelle",
};

/** Les types de prêt proposés, stockés dans `nature`. */
const TYPES_DE_PRET = [
  { cle: "amortissable", libelle: "Amortissable" },
  { cle: "ptz", libelle: "PTZ" },
  { cle: "in_fine", libelle: "In fine" },
  { cle: "autre", libelle: "Autre" },
];

/** La valeur du menu « Type de prêt » : une nature d'avant hors de la liste
 *  (relais, différé) se lit « Autre » ; vide, le menu est vide. */
function typeDePret(nature: string | undefined): string {
  if (!nature) return "";
  return TYPES_DE_PRET.some((t) => t.cle === nature) ? nature : "autre";
}

/** Un libellé et son champ : `Field` dans la fenêtre du crédit, `Champ` dans
 *  celle du bien (même grille que les champs du bien). */
type CadreDeChamp = (props: { label: string; children: ReactNode }) => ReactNode;

/** Le prêt créé depuis la fenêtre du bien. */
export const ORIGINE_BIEN = "bien";

type ProprietesDuPret = {
  credit: Credit;
  maj: (patch: Partial<Credit>) => void;
  biens: BienDeCredit[];
  personnes: PersonneDeCredit[];
  immobilier: boolean;
  /** Ni bien rattaché ni détenteur. */
  depuisLeBien?: boolean;
  Cadre?: CadreDeChamp;
};

/**
 * LES CHAMPS D'UN PRÊT, pour l'une et l'autre fenêtre : un seul composant,
 * une seule grille (`RangeeSouple`), le même ordre de champs. La fenêtre du
 * bien n'a ni bien rattaché ni détenteur (le prêt suit le bien), les autres champs
 * y gardent leur ordre relatif.
 */
export function ChampsDuPret(props: ProprietesDuPret) {
  return <RangeeSouple>{champsDuCredit(props)}</RangeeSouple>;
}

/** Les champs d'un crédit, dans l'ordre de saisie. */
function champsDuCredit({
  credit, maj, biens, personnes, immobilier, depuisLeBien = false, Cadre = Field,
}: ProprietesDuPret): ReactNode[] {
  const detail = detailCredit(credit, undefined);
  /* La prime est stockée au mois ; l'échéance d'un prêt trimestriel ou annuel
     la compte pour toute sa période. */
  const prime = detail.mensualiteAssurance * (12 / (ECHEANCES_PAR_AN[credit.periodicite ?? ""] ?? 12));
  const libelleEcheance = LIBELLES_ECHEANCE[credit.periodicite ?? ""] ?? "Mensualité";
  const bien = biens.find((b) => b.id === credit.bien_id);
  // Ni mensualité ni capital restant dû calculés avant les quatre données saisies.
  const calculable = mensualiteEtCrdCalculables(credit);
  const ptz = credit.nature === "ptz";
  const ptzAZero = ptz && estRenseigne(credit.taux_nominal_pct) && montantEnNombre(credit.taux_nominal_pct) === 0;
  /* Rattaché à un bien qui dit son détenteur, la répartition
     est la sienne, en lecture. */
  const repartitionDuBien = immobilier && bien?.titulaire !== undefined;

  const titulaires = [
    ...personnes,
    { cle: "foyer", libelle: LIBELLE_COMMUN },
    ...(personnes.some((p) => p.cle === credit.titulaire) || credit.titulaire === "foyer"
      ? []
      : [{ cle: credit.titulaire, libelle: LIBELLES_TITULAIRES_D_AVANT[credit.titulaire] ?? credit.titulaire }]),
  ];

  /* Un taux négatif n'est pas un prêt ; il
     se dit sous le champ et ne s'enregistre pas. */
  const tauxNegatif = estRenseigne(credit.taux_nominal_pct) && montantEnNombre(credit.taux_nominal_pct) < 0;
  const crdCalcule = !estRenseigne(credit.capital_restant_du) && detail.capitalRestantDuCalcule !== null
    ? euros(detail.capitalRestantDuCalcule) : "";
  const mensualiteCalculee = !estRenseigne(credit.mensualite) && calculable && detail.mensualiteCalculee
    ? euros(detail.mensualiteCalculee + prime) : "";
  /** La valeur calculée, en lecture, sous son champ et hors de son libellé. */
  const calcul = (id: string, testId: string, texte: string) => (
    <p id={id} className="text-xs text-muted-foreground tabular-nums" data-testid={testId}>{texte}</p>
  );
  const idMensualite = `${credit.id}-mensualite-calculee`;
  const idCrd = `${credit.id}-crd-calcule`;

  const champs: Record<string, ReactNode> = {
    bien: (
      <Cadre key="bien" label="Bien rattaché">
        <Select
          value={credit.bien_id ?? ""}
          onValueChange={(v) => {
            const choisi = biens.find((b) => b.id === v);
            /* Le type suit le bien (résidence principale,
               secondaire, locatif) ; un bien d'un autre type, ou un prêt
               relais, garde le sien. */
            const type = typeDeCreditDuBien(choisi?.type);
            maj({
              bien_id: v,
              ...(type !== "autre" && credit.type !== "relais" ? { type } : {}),
              titulaire: choisi?.titulaire ?? credit.titulaire,
            });
          }}
        >
          <SelectTrigger aria-label="Bien rattaché" className="h-9 text-sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            {biens.map((b) => <SelectItem key={b.id} value={b.id}>{b.libelle}</SelectItem>)}
          </SelectContent>
        </Select>
        {/* Sans bien, le crédit s'enregistre non rattaché ;
            le bien se crée au Patrimoine. */}
        {biens.length === 0 && (
          <p className="text-xs text-muted-foreground" data-testid="aucun-bien">
            Aucun bien au patrimoine : créez-le dans Patrimoine pour le rattacher, ou enregistrez le crédit sans bien.
          </p>
        )}
      </Cadre>
    ),
    nature: (
      <Cadre key="nature" label="Type de prêt">
        <Select
          value={typeDePret(credit.nature)}
          onValueChange={(v) => maj({
            nature: v,
            /* PTZ : taux à 0 %, posé ; le quitter retire ce 0 qu'il avait posé. */
            ...(v === "ptz" ? { taux_nominal_pct: "0" } : ptz ? { taux_nominal_pct: "" } : {}),
          })}
        >
          <SelectTrigger aria-label="Type de prêt" className="h-9 text-sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            {TYPES_DE_PRET.map((t) => <SelectItem key={t.cle} value={t.cle}>{t.libelle}</SelectItem>)}
          </SelectContent>
        </Select>
      </Cadre>
    ),
    libelle: (
      <Cadre key="libelle" label="Libellé">
        <Input aria-label="Libellé du crédit" className="h-9"
          value={credit.libelle ?? ""} onChange={(e) => maj({ libelle: e.target.value })} />
      </Cadre>
    ),
    preteur: (
      <Cadre key="preteur" label="Établissement prêteur">
        <Input aria-label="Établissement prêteur" className="h-9"
          value={credit.preteur ?? ""} onChange={(e) => maj({ preteur: e.target.value })} />
      </Cadre>
    ),
    titulaire: repartitionDuBien ? (
      <Cadre key="titulaire" label="Détenteur">
        <p
          className="h-9 truncate rounded-md border border-input bg-muted px-3 text-sm leading-9 text-muted-foreground"
          aria-label="Détenteur du crédit" title="Repris du détenteur du bien"
        >
          {libelleDuTitulaire(bien?.titulaire, personnes)}
        </p>
      </Cadre>
    ) : (
      <Cadre key="titulaire" label="Détenteur">
        <Select value={credit.titulaire} onValueChange={(v) => maj({ titulaire: v as Credit["titulaire"] })}>
          <SelectTrigger aria-label="Détenteur du crédit" className="h-9 text-sm">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {titulaires.map((t) => <SelectItem key={t.cle} value={t.cle}>{t.libelle}</SelectItem>)}
          </SelectContent>
        </Select>
      </Cadre>
    ),
    capital: (
      <Cadre key="capital" label="Capital emprunté">
        <ChampMontant aria-label="Capital emprunté" className="h-9"
          value={credit.capital_initial ?? ""} onChange={(m) => maj({ capital_initial: m })} />
      </Cadre>
    ),
    debut: (
      <Cadre key="debut" label="Date de début">
        <ChampDateIso aria-label="Date de début" className="h-9"
          value={credit.date_deblocage ?? ""}
          /* La fin se déduit du début et de la durée : une fin d'avant ne prime plus. */
          onChange={(v) => maj({ date_deblocage: v, date_fin: "" })} />
      </Cadre>
    ),
    duree: (
      <Cadre key="duree" label="Durée (mois)">
        <Input aria-label="Durée (mois)" inputMode="numeric" className="h-9"
          value={credit.duree_mois ?? ""} onChange={(e) => maj({ duree_mois: e.target.value, date_fin: "" })} />
      </Cadre>
    ),
    mensualite: (
      <div key="mensualite" className="space-y-1">
      <Cadre label={libelleEcheance}>
        <ChampMontant
          aria-label={libelleEcheance} className="h-9"
          aria-describedby={mensualiteCalculee ? idMensualite : undefined}
          value={estRenseigne(credit.mensualite)
            ? String(Math.round((montantEnNombre(credit.mensualite) + prime) * 100) / 100) : ""}
          onChange={(m) => maj({
            mensualite: m === "" || prime === 0
              ? m
              : String(Math.max(Math.round((montantEnNombre(m) - prime) * 100) / 100, 0)),
          })}
        />
      </Cadre>
      {mensualiteCalculee && calcul(idMensualite, "mensualite-calculee", `Calculée : ${mensualiteCalculee}`)}
      {/* Pendant un différé, l'échéance d'après et sa date. */}
      {detail.apresDiffere && (
        <p className="text-xs text-muted-foreground" data-testid="apres-differe">
          puis {euros(detail.apresDiffere.mensualiteAvecAssuranceEquivalente)}/mois à partir du {dateMoyenne(detail.apresDiffere.aPartirDu)}
        </p>
      )}
      </div>
    ),
    taux: (
      <Cadre key="taux" label="Taux (%)">
        {ptzAZero ? (
          /* Un PTZ est à 0 %, posé ; le type de prêt le change. Un PTZ
             d'avant sans taux saisi garde un champ libre (rien ne se calcule sinon). */
          <Input aria-label="Taux (%)" className="h-9 bg-muted text-muted-foreground" readOnly aria-readonly="true"
            tabIndex={-1} value="0" title="Prêt à taux zéro" />
        ) : (
          <Input aria-label="Taux (%)" inputMode="decimal" className="h-9"
            aria-invalid={tauxNegatif || undefined}
            value={credit.taux_nominal_pct ?? ""} onChange={(e) => maj({ taux_nominal_pct: e.target.value })} />
        )}
        {tauxNegatif && (
          <p className="text-xs text-destructive" data-testid="taux-negatif">Un taux ne peut pas être négatif.</p>
        )}
      </Cadre>
    ),
    crd: (
      <div key="crd" className="space-y-1">
      <Cadre label="Capital restant dû">
        <ChampMontant aria-label="Capital restant dû" className="h-9"
          aria-describedby={crdCalcule ? idCrd : undefined}
          value={credit.capital_restant_du ?? ""}
          /* Le capital saisi est celui du jour. */
          onChange={(m) => maj({ capital_restant_du: m, date_valorisation: jourDeParis() })} />
      </Cadre>
      {crdCalcule && calcul(idCrd, "crd-calcule", `Calculé : ${crdCalcule}`)}
      </div>
    ),
    fin: (
      <Cadre key="fin" label="Date de fin (calculée)">
        <p className="h-9 text-sm leading-9 tabular-nums text-muted-foreground" aria-label="Date de fin (calculée)">
          {/* Incomplet, le tiret dit « pas encore calculée ». */}
          {detail.dateFin ? dateMoyenne(detail.dateFin) : "-"}
        </p>
      </Cadre>
    ),
  };
  /* Les quatre données à saisir d'abord (capital, début, durée, taux), puis
     ce qui s'en calcule (mensualité, capital restant dû). La date de fin, en lecture, en
     dernier, sous ce qui se calcule, pour les deux fenêtres. */
  const ordre = immobilier
    ? [...(depuisLeBien ? [] : ["bien"]), "nature", "preteur", ...(depuisLeBien ? [] : ["titulaire"]),
      "capital", "debut", "duree", "taux", "mensualite", "crd", "fin"]
    : ["libelle", "preteur", "titulaire", "capital", "debut", "duree", "taux", "mensualite", "crd", "fin"];
  return ordre.map((cle) => champs[cle]);
}

/** Un crédit s'enregistre avec au moins un montant saisi (capital
 *  emprunté, mensualité ou capital restant dû) ; un crédit sans montant
 *  s'imprimerait « 0 € ». */
const creditAvecMontant = (credit: Credit): boolean =>
  estRenseigne(credit.capital_initial) || estRenseigne(credit.mensualite) || estRenseigne(credit.capital_restant_du);

/** Un taux négatif ne s'enregistre pas (C7). */
const tauxNegatifDu = (credit: Credit): boolean =>
  estRenseigne(credit.taux_nominal_pct) && montantEnNombre(credit.taux_nominal_pct) < 0;

/** Un capital restant dû saisi sans date prend le jour de Paris. */
export const dateDuCapitalSaisi = (credit: Credit): Credit =>
  (estRenseigne(credit.capital_restant_du) && !estRenseigne(credit.date_valorisation)
    ? { ...credit, date_valorisation: jourDeParis() }
    : credit);

export function FenetreCredit({
  credit, biens, personnes, onValider, onFermer, onSupprimer, neuf = false, lectureSeule = false,
}: {
  /** Fiche en lecture seule : les champs s'éteignent, « Fermer » seul. */
  lectureSeule?: boolean;
  /** Le crédit à modifier, ou le brouillon d'un nouveau. */
  credit: Credit;
  /** Un brouillon ouvert par « Crédit immobilier » : son type n'est encore
   *  qu'une valeur par défaut, le titre ne la dit pas avant le choix du bien. */
  neuf?: boolean;
  biens: BienDeCredit[];
  personnes: PersonneDeCredit[];
  onValider: (credit: Credit) => void;
  onFermer: () => void;
  /** « Supprimer » au pied, confirmé (la corbeille de la ligne fait de même). */
  onSupprimer?: () => void;
}) {
  const [confirmer, setConfirmer] = useState(false);
  /* Supprimé depuis la fenêtre : le focus va à la ligne suivante, sinon à
     « Ajouter » (même règle que les actifs). */
  const apresSuppression = useRef<PlaceDeLigne | null>(null);
  /* Un titulaire vide ou absent ferait un `SelectItem value=""` (Radix lève) :
     il se replie sur « Commun ». */
  const [brouillon, setBrouillon] = useState<Credit>(
    () => (credit.titulaire ? credit : { ...credit, titulaire: "foyer" }),
  );
  // Le genre de fenêtre se fixe à l'ouverture : choisir un bien ne la change pas.
  const [immobilier] = useState(() => estCreditImmobilier(credit));
  /* Un prêt créé depuis la fenêtre du bien le suit ; ni « Bien
     rattaché » ni « Répartition » ici non plus. */
  const [depuisLeBien] = useState(() => credit.origine === ORIGINE_BIEN && Boolean(credit.bien_id));
  const maj = (patch: Partial<Credit>) => setBrouillon((b) => ({ ...b, ...patch }));

  const bien = biens.find((b) => b.id === brouillon.bien_id);
  /* Neuf et sans bien, « Prêt résidence principale » serait une supposition
     (le type par défaut du brouillon). */
  /* Un ajout se dit « Ajouter : … » jusqu'à
     l'enregistrement, comme les fenêtres d'actif et de revenu ; le nom du
     crédit ne le fait pas passer pour un crédit existant. */
  const titre = neuf
    ? `Ajouter : ${immobilier ? "Crédit immobilier" : "Autre crédit"}`
    : immobilier ? libelleDuCredit(brouillon, bien) : brouillon.libelle?.trim() || "Autre crédit";
  const tauxNegatif = tauxNegatifDu(brouillon);
  const sansMontant = !creditAvecMontant(brouillon);

  const enregistrer = () => {
    if (tauxNegatif || sansMontant) return;
    /* Rattaché à un bien qui dit son détenteur, le crédit le reprend. */
    const titulaire = immobilier && bien?.titulaire !== undefined ? bien.titulaire : brouillon.titulaire;
    onValider(dateDuCapitalSaisi({ ...brouillon, titulaire }));
  };

  return (
    <Dialog open onOpenChange={(ouvert) => { if (!ouvert) onFermer(); }}>
      <DialogContent
        className={FENETRE_SAISIE}
        /* Plus de sous-titre, ni sur le crédit immobilier ni sur l'autre crédit. */
        aria-describedby={undefined}
        onCloseAutoFocus={(e) => {
          if (!apresSuppression.current) return;
          if (focaliserApresSuppression(apresSuppression.current)) e.preventDefault();
          apresSuppression.current = null;
        }}
      >
        <DialogHeader className={ENTETE_FENETRE}>
          <DialogTitle>{titre}</DialogTitle>
        </DialogHeader>
        <div className={CORPS_FENETRE} data-testid="corps-fenetre">
          {/* Posée hors du `fieldset` de la fiche (portail) : la lecture seule lui est redonnée ici. */}
          {/* La grille des fenêtres d'actif, celle du crédit dans la fenêtre du bien. */}
          <fieldset disabled={lectureSeule} className="min-w-0 [&_label]:whitespace-nowrap">
            <ChampsDuPret credit={brouillon} maj={maj} biens={biens} personnes={personnes} immobilier={immobilier} depuisLeBien={depuisLeBien} />
          </fieldset>
        </div>
        <PiedFenetre
          lectureSeule={lectureSeule}
          /* La fenêtre du crédit supprime aussi, comme celles de l'actif et
             du revenu ; un crédit neuf n'a rien à supprimer. */
          surSupprimer={onSupprimer && !neuf ? () => setConfirmer(true) : undefined}
          surAnnuler={onFermer}
          surEnregistrer={lectureSeule ? onFermer : enregistrer}
          enregistrable={!tauxNegatif && !sansMontant}
          aSaisir={sansMontant ? "Capital, mensualité ou restant dû à saisir" : null}
          idAide={`${brouillon.id}-requis`}
        />
        {onSupprimer && (
          <ConfirmationSuppression
            ouverte={confirmer} surFermer={() => setConfirmer(false)} question="Supprimer ce crédit ?"
            surConfirmer={() => {
              setConfirmer(false);
              apresSuppression.current = placeDeLaLigne(`credit-${credit.id}`);
              onSupprimer();
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
