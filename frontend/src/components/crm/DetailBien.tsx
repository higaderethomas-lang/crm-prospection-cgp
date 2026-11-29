/**
 * LE PROJET BIEN PAR BIEN (prix, loyers, charges, crédit) : acquisition,
 * détention, loyers et charges d'exploitation, sous les champs de la ligne.
 *
 * Les loyers remontent seuls dans « Revenus », les charges dans « Charges », en
 * lecture : ils ne se saisissent qu'ici.
 *
 * Pas de charges détaillées par nature. Un seul champ, rien sur la résidence
 * principale. Les taxes foncières se saisissent une fois, au foyer, dans les
 * charges récurrentes.
 *
 * Sous les champs, une seule ligne « Rentabilité brute : X % · indicatif »
 * (loyers annuels ÷ prix d'achat). Ni rentabilité semi-nette, ni revenu
 * imposable (dans Revenus et Fiscalité), ni durée de détention, ni plus-value
 * latente. Le champ « Charges annuelles » ne se montre qu'au régime réel,
 * choisi ou appliqué par défaut ; au micro, il ne servirait qu'à la
 * semi-nette. La donnée saisie reste stockée.
 *
 * L'adresse prend toute la largeur de la fenêtre.
 *
 * L'unité dans la case seulement (pas de « (€) » au libellé) ;
 * « + Ajouter un détenteur » sous les étiquettes du détenteur, au style des
 * autres sous-ajouts.
 *
 * La liste des détenteurs se pose juste sous la rangée du champ
 * « Détenteur », pas sous toute la grille ; le bouton reste dans le champ.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import { X } from "lucide-react";

import { ChampAdresse } from "@/components/commun/ChampAdresse";
import ChampMontant from "@/components/commun/ChampMontant";
import { ChampDate } from "@/components/commun/ChampDate";
import { SousAjout } from "@/components/commun/GabaritFenetre";
import { ChampDetenteur } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { Champ, RangeeSouple } from "@/components/societe/champs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  controleParts, rentabiliteBrute, type AbattementsMicro, type DetenteurBien,
} from "@/lib/bilan-patrimoine";
import { memeQueLeDepart } from "@/lib/detenteurs-bien";
import { regimesDesBiens } from "@/lib/bilan-revenus";
import { montantEnNombre, pourcentage } from "@/lib/formats";

/** Le régime de droit, dit à l'écran. */
const LIBELLES_REGIME_DE_DROIT: Record<string, string> = {
  micro_foncier: "micro-foncier", micro_bic: "micro-BIC", reel: "réel",
};

export type { DetenteurBien };

/** Un détenteur possible : une personne ou une société du foyer. */
export type ChoixDetenteur = { cle: string; libelle: string };

/** Le choix « autre » : une saisie libre, pour qui n'est pas dans le foyer. */
const AUTRE = "libre";

export type DetailDuBien = {
  adresse?: string; dateAcquisition?: string; prixAchat?: string;
  modeDetention?: string; quotePart?: string; detenteurs?: DetenteurBien[];
  /** La société du foyer qui porte le bien en « Via une SCI » (`societe:<id>`). */
  sciDetentrice?: string;
  loyerAnnuel?: string; loyerMensuel?: string; regimeLocatif?: "" | "fonciers" | "bic";
  /** Micro ou réel ; les charges ne se déduisent qu'au réel (au micro,
   *  rentabilité seule). Elles cumulent toutes les charges du bien. */
  regimeFiscalLoyers?: "" | "micro" | "reel"; chargesDeductibles?: string;
  /** Clés d'avant, plus affichées ; reprises à l'ouverture (`moderniserFiche`),
   *  la taxe foncière sur la ligne du foyer, le reste en charges déductibles. */
  taxeFonciere?: string; chargesCopropriete?: string; fraisGestion?: string; autresChargesBien?: string;
  type?: string;
  /** La valorisation à date, saisie. */
  valeur?: string;
  /** Le dispositif, choisi parmi ceux du mode de location. */
  dispositifLocatif?: string;
};

/* Le mode de location (`regimeLocatif`, valeurs
   inchangées : `fonciers` pour la location nue, `bic` pour la meublée), puis le
   dispositif, propre à chaque mode. */
const DISPOSITIFS_LOCATIFS: Record<"fonciers" | "bic", { cle: string; libelle: string }[]> = {
  fonciers: [
    { cle: "droit_commun", libelle: "Aucun (droit commun)" },
    { cle: "robien", libelle: "Robien" },
    { cle: "scellier", libelle: "Scellier" },
    { cle: "pinel", libelle: "Pinel" },
    { cle: "denormandie", libelle: "Denormandie" },
    { cle: "malraux", libelle: "Malraux" },
    { cle: "monuments_historiques", libelle: "Monuments historiques" },
    { cle: "deficit_foncier", libelle: "Déficit foncier" },
  ],
  bic: [
    { cle: "lmnp", libelle: "LMNP (réel ou micro-BIC)" },
    { cle: "lmp", libelle: "LMP" },
    { cle: "censi_bouvard", libelle: "Censi-Bouvard" },
  ],
};

export const MODES_DETENTION = [
  { cle: "pleine_propriete", libelle: "Pleine propriété" },
  { cle: "communaute", libelle: "Communauté" },
  { cle: "indivision", libelle: "Indivision" },
  { cle: "nue_propriete", libelle: "Nue-propriété" },
  { cle: "usufruit", libelle: "Usufruit" },
  { cle: "sci", libelle: "Via une SCI" },
];

export function DetailBien({
  bien, surMaj, surDetenteurs, champsDuBien, etiquettesDetenteur, choixDetenteurs = [], abattements,
  valeurEnTete = false, sectionCredit, regimeParDefaut, detenteursDeDepart = [],
}: {
  /** Le détenteur retenu en étiquette, en lignes
   *  (`detenteursDepuisLEtiquette`) : au premier « Ajouter un détenteur », la
   *  liste s'ouvre sur elles, la ligne ajoutée dessous. */
  detenteursDeDepart?: DetenteurBien[];
  /** Le régime qui s'applique sans choix, lu sur le FOYER
   *  (`regimesDesBiens` : seuil de 15 000 € de loyers fonciers, 77 700 € de
   *  meublés) ; absent, il se lit sur ce bien seul. */
  regimeParDefaut?: string;
  /** La section Crédit du bien, sous la rentabilité brute. */
  sectionCredit?: ReactNode;
  /** La valorisation se saisit en tête, dans `champsDuBien` (type,
   *  montant, détenteur) ; elle ne se répète pas après la date d'achat. */
  valeurEnTete?: boolean;
  bien: DetailDuBien;
  /** Les abattements micro des paramètres du bilan, dits dans le menu
   *  du régime ; absents (référentiel pas encore lu), le menu les tait. */
  abattements?: AbattementsMicro;
  /** Les personnes et sociétés du foyer, parmi lesquelles se choisit un détenteur. */
  choixDetenteurs?: ChoixDetenteur[];
  /** Les champs communs du bien, posés en tête de la même grille ; en fonction,
   *  ils y placent le champ « Détenteur » (`etiquettesDetenteur` et le sous-ajout). */
  champsDuBien?: ReactNode | ((detenteur: ReactNode) => ReactNode);
  /** Les étiquettes du détenteur ; « + Ajouter un détenteur » se pose dessous. */
  etiquettesDetenteur?: ReactNode;
  surMaj: (champ: keyof DetailDuBien, valeur: string) => void;
  surDetenteurs: (detenteurs: DetenteurBien[]) => void;
}) {
  const locatif = bien.type === "Investissement locatif" || bien.type === "SCPI";
  /* Une SCPI est toujours en revenus fonciers (location nue) : pas de choix
     du régime. Une fiche ancienne qui portait
     « BIC » sur une SCPI est ramenée à « fonciers » : le calcul de l'impôt ne
     lit que cette valeur. */
  const scpi = bien.type === "SCPI";
  useEffect(() => {
    if (scpi && bien.regimeLocatif === "bic") surMaj("regimeLocatif", "fonciers");
    // Le dispositif suit le mode : un LMNP gardé sur une SCPI ramenée en location nue serait faux.
    if (scpi && bien.regimeLocatif === "bic" && bien.dispositifLocatif) surMaj("dispositifLocatif", "");
  }, [scpi, bien.regimeLocatif]); // eslint-disable-line react-hooks/exhaustive-deps
  /* Une valeur saisie reste corrigeable quel que soit le type : les loyers et
     charges remontent en lecture ailleurs, et renvoient ici. */
  const avecLoyers = locatif || Boolean(bien.loyerAnnuel || bien.loyerMensuel);
  const detenteurs = bien.detenteurs ?? [];
  const demembre = bien.modeDetention === "nue_propriete" || bien.modeDetention === "usufruit";
  const societes = choixDetenteurs.filter((c) => c.cle.startsWith("societe:"));
  const ecartParts = controleParts(bien.modeDetention, detenteurs, montantEnNombre);
  const rentabiliteBrut = avecLoyers ? rentabiliteBrute(bien, montantEnNombre) : null;
  /* Sans régime choisi, le calcul des revenus applique le régime de droit.
     Au réel (choisi, ou de droit),
     le champ de charges se montre, et le régime de droit se dit dessous. */
  const regimeDeDroit = bien.regimeFiscalLoyers ? null : regimeParDefaut ?? regimesDesBiens([bien])[0];
  const auReel = bien.regimeFiscalLoyers === "reel" || (!bien.regimeFiscalLoyers && regimeDeDroit === "reel");
  /* Le bouton reste dans le champ « Détenteur », sous les étiquettes ; la
     liste se pose juste sous la rangée de ce champ, dans la même grille et
     sur toute sa largeur. Sous toute la grille (adresse, prix, date, mode de
     détention), la ligne ajoutée apparaîtrait loin du bouton, après un saut. */
  /* Le focus va au menu du détenteur ajouté, jamais perdu. */
  const racine = useRef<HTMLDivElement>(null);
  const aFocaliser = useRef<number | null>(null);
  useEffect(() => {
    if (aFocaliser.current === null || aFocaliser.current !== detenteurs.length) return;
    racine.current?.querySelector<HTMLElement>(`[aria-label="Détenteur ${detenteurs.length}"]`)?.focus();
    aFocaliser.current = null;
  }, [detenteurs.length]);
  /* L'alerte des parts attend une saisie ; une
     liste déjà enregistrée la montre dès l'ouverture. */
  const [partsSaisies, setPartsSaisies] = useState(detenteurs.length > 0);
  const ajoutDetenteur = (
    <SousAjout onClick={() => {
      const depart = detenteurs.length === 0 ? detenteursDeDepart : detenteurs;
      aFocaliser.current = depart.length + 1;
      surDetenteurs([...depart, { nom: "", part: "", ref: "" }]);
    }}
    >
      Ajouter un détenteur
    </SousAjout>
  );
  const modifierDetenteur = (rang: number, champs: Partial<DetenteurBien>) =>
    surDetenteurs(detenteurs.map((d, i) => (i === rang ? { ...d, ...champs } : d)));
  const listeDetenteurs = detenteurs.length > 0 && (
    <div className="col-span-full space-y-2" data-testid="liste-detenteurs">
      {/* Les menus des détenteurs restent vides. Pas de « Détenteur » en tête
          de colonne, le champ au-dessus le dit
          déjà ; le nom accessible de chaque menu le porte (« Détenteur 1 »). */}
      <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground" aria-hidden>
        <span className="min-w-40 flex-1" />
        {demembre && <span className="w-40">Droit détenu</span>}
        <span className="w-20 text-right">Part</span>
        <span className="w-8" />
      </div>
      {detenteurs.map((detenteur, rang) => (
        <div key={rang} className="flex flex-wrap items-center gap-2">
          {/* Un détenteur se choisit dans le foyer : le lien reste vrai si la
              personne ou la société change de nom. « Autre » garde la saisie
              libre, et une ligne d'avant sans lien s'y lit telle quelle. */}
          <Select
            value={detenteur.ref || (detenteur.nom ? AUTRE : "")}
            onValueChange={(v) => {
              const choix = choixDetenteurs.find((c) => c.cle === v);
              modifierDetenteur(rang, choix ? { ref: v, nom: choix.libelle } : { ref: AUTRE });
            }}
          >
            <SelectTrigger className="h-8 min-w-40 flex-1 text-sm" aria-label={`Détenteur ${rang + 1}`}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {choixDetenteurs.map((c) => <SelectItem key={c.cle} value={c.cle}>{c.libelle}</SelectItem>)}
              <SelectItem value={AUTRE}>Autre (saisie libre)</SelectItem>
            </SelectContent>
          </Select>
          {(detenteur.ref === AUTRE || (!detenteur.ref && detenteur.nom)) && (
            <Input
              value={detenteur.nom} placeholder="Nom" aria-label={`Nom du détenteur ${rang + 1} (saisie libre)`} className="h-8 min-w-32 flex-1 text-sm"
              onChange={(e) => modifierDetenteur(rang, { nom: e.target.value })}
            />
          )}
          {demembre && (
            <Select
              value={detenteur.droit ?? ""}
              onValueChange={(v) => { setPartsSaisies(true); modifierDetenteur(rang, { droit: v as DetenteurBien["droit"] }); }}
            >
              <SelectTrigger className="h-8 w-40 text-sm" aria-label={`Droit du détenteur ${rang + 1}`}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="nue_propriete">Nue-propriété</SelectItem>
                <SelectItem value="usufruit">Usufruit</SelectItem>
              </SelectContent>
            </Select>
          )}
          <Input
            value={detenteur.part} placeholder="%" inputMode="decimal" aria-label={`Part du détenteur ${rang + 1}`} className="h-8 w-20 text-right"
            onChange={(e) => { setPartsSaisies(true); modifierDetenteur(rang, { part: e.target.value }); }}
          />
          <Button
            type="button" size="icon" variant="ghost" className="h-8 w-8 text-muted-foreground"
            aria-label={`Retirer le détenteur ${rang + 1}`}
            onClick={() => {
              /* Un retrait réarme l'alerte (« Joris 50 % »
                 seul doit se signaler) ; une liste revenue à l'étiquette d'où elle
                 est partie s'efface, l'étiquette revient. */
              setPartsSaisies(true);
              const reste = detenteurs.filter((_, i) => i !== rang);
              surDetenteurs(memeQueLeDepart(reste, detenteursDeDepart) ? [] : reste);
            }}
          >
            <X className="h-3.5 w-3.5" />
          </Button>
        </div>
      ))}
      {/* La place de l'alerte est gardée dès qu'une part se saisit : elle ne
          décale pas la fenêtre à la frappe. */}
      <div className="min-h-4" data-testid="alerte-parts">
        {ecartParts && partsSaisies && <p role="alert" className="typo-erreur-champ">{ecartParts}</p>}
      </div>
    </div>
  );
  /* Le champ « Détenteur » : les étiquettes (absentes quand la liste nomme le
     détenteur, ou sur une fiche seule), puis le bouton, en présentation aussi. */
  const champDetenteur = (
    <>
      <ChampDetenteur>{etiquettesDetenteur}<div>{ajoutDetenteur}</div></ChampDetenteur>
      {listeDetenteurs}
    </>
  );
  const montant = (champ: keyof DetailDuBien, label: string, unite?: string) => (
    <Champ label={label}>
      <ChampMontant
        value={String(bien[champ] ?? "")} className="h-9" unite={unite}
        onChange={(valeur) => surMaj(champ, valeur)}
      />
    </Champ>
  );
  return (
    <div className="space-y-3" ref={racine}>
      {/* Dans la même grille : séparés, le dernier champ du bien restait seul
          sur sa ligne, à côté de colonnes vides. `champsDuBien` se pose avec
          `Champ`, comme ici ; un `Field` n'a pas la même hauteur de libellé et
          décalerait la rangée. */}
      <RangeeSouple>
        {/* Désignation, adresse, prix d'achat,
            date d'achat, valorisation à date, mode de détention. */}
        {typeof champsDuBien === "function" ? champsDuBien(champDetenteur) : <>{champsDuBien}{champDetenteur}</>}
        {/* L'adresse complète se lit, sur deux colonnes dès que la
            fenêtre en loge deux ; toute la rangée l'aurait laissée seule à côté
            de cases vides. */}
        <Champ label="Adresse" className="sm:col-span-2">
          <ChampAdresse
            valeur={bien.adresse ?? ""} libelle="Adresse du bien"
            surSaisie={(texte) => surMaj("adresse", texte)}
            surChoix={(a) => surMaj("adresse", [a.adresse, a.codePostal, a.ville].filter(Boolean).join(", "))}
          />
        </Champ>
        {montant("prixAchat", "Prix d'achat")}
        <Champ label="Date d'achat">
          <ChampDate value={bien.dateAcquisition ?? ""} onChange={(v) => surMaj("dateAcquisition", v)} className="h-9" />
        </Champ>
        {!valeurEnTete && montant("valeur", "Valorisation à date")}
        <Champ label="Mode de détention">
          <Select value={bien.modeDetention ?? ""} onValueChange={(v) => surMaj("modeDetention", v)}>
            <SelectTrigger className="h-9 text-sm" aria-label="Mode de détention"><SelectValue /></SelectTrigger>
            <SelectContent>
              {MODES_DETENTION.map((m) => <SelectItem key={m.cle} value={m.cle}>{m.libelle}</SelectItem>)}
            </SelectContent>
          </Select>
        </Champ>
        {bien.modeDetention === "indivision" && (
          <Champ label="Quote-part (%)">
            <Input value={bien.quotePart ?? ""} inputMode="decimal" onChange={(e) => surMaj("quotePart", e.target.value)} className="h-9" />
          </Champ>
        )}
        {bien.modeDetention === "sci" && (
          <Champ label="SCI détentrice">
            <Select value={bien.sciDetentrice ?? ""} onValueChange={(v) => surMaj("sciDetentrice", v)}>
              <SelectTrigger className="h-9 text-sm" aria-label="SCI détentrice"><SelectValue /></SelectTrigger>
              <SelectContent>
                {societes.map((c) => <SelectItem key={c.cle} value={c.cle}>{c.libelle}</SelectItem>)}
              </SelectContent>
            </Select>
          </Champ>
        )}
      </RangeeSouple>

      {avecLoyers && (
        <RangeeSouple>
          {montant("loyerAnnuel", "Loyers annuels perçus", "€/an")}
          {!scpi && (
            <Champ label="Mode de location">
              <Select
                value={bien.regimeLocatif ?? ""}
                onValueChange={(v) => {
                  surMaj("regimeLocatif", v);
                  // Un dispositif de l'autre mode ne vaut plus rien.
                  if (bien.dispositifLocatif) surMaj("dispositifLocatif", "");
                }}
              >
                <SelectTrigger className="h-9 text-sm" aria-label="Mode de location"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="fonciers">Location nue</SelectItem>
                  <SelectItem value="bic">Location meublée</SelectItem>
                </SelectContent>
              </Select>
            </Champ>
          )}
          {!scpi && (
            <Champ label="Dispositif">
              {/* Aucun texte pré-affiché, le menu propose la liste du mode.
                  Sa place est gardée avant le choix du mode (éteint) : apparaître
                  décalerait « Imposition des loyers » d'une colonne. */}
              <Select
                value={bien.dispositifLocatif ?? ""} onValueChange={(v) => surMaj("dispositifLocatif", v)}
                disabled={bien.regimeLocatif !== "fonciers" && bien.regimeLocatif !== "bic"}
              >
                <SelectTrigger className="h-9 text-sm" aria-label="Dispositif">
                  {/* Éteint, il dit pourquoi ; ouvert, aucun texte. */}
                  <SelectValue placeholder={bien.regimeLocatif === "fonciers" || bien.regimeLocatif === "bic" ? undefined : "Après le mode de location"} />
                </SelectTrigger>
                <SelectContent>
                  {(bien.regimeLocatif === "fonciers" || bien.regimeLocatif === "bic" ? DISPOSITIFS_LOCATIFS[bien.regimeLocatif] : [])
                    .map((d) => <SelectItem key={d.cle} value={d.cle}>{d.libelle}</SelectItem>)}
                </SelectContent>
              </Select>
            </Champ>
          )}
          <Champ label="Imposition des loyers">
            <Select value={bien.regimeFiscalLoyers ?? ""} onValueChange={(v) => surMaj("regimeFiscalLoyers", v)}>
              <SelectTrigger className="h-9 text-sm" aria-label="Imposition des loyers"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="micro">
                  {bien.regimeLocatif === "bic" ? "Micro-BIC" : "Micro-foncier"}
                  {abattements ? ` (${pourcentage(bien.regimeLocatif === "bic" ? abattements.bic : abattements.foncier, 0)})` : ""}
                </SelectItem>
                <SelectItem value="reel">Réel</SelectItem>
              </SelectContent>
            </Select>
          </Champ>
          {/* Au réel seulement ; sans régime choisi, le régime de droit se dit. */}
          {auReel && (
            <div className="space-y-1">
              {montant("chargesDeductibles", "Charges annuelles", "€/an")}
              {!bien.regimeFiscalLoyers && (
                <p className="text-xs text-muted-foreground" data-testid="regime-par-defaut">
                  Régime par défaut : {LIBELLES_REGIME_DE_DROIT[regimeDeDroit ?? ""] ?? regimeDeDroit}
                </p>
              )}
            </div>
          )}
        </RangeeSouple>
      )}
      {/* Une seule ligne sous les champs d'un bien
          loué, sa place gardée tant qu'elle attend le prix ou les loyers (rien
          ne bouge pendant la saisie). Un calcul de sensibilisation,
          jamais repris dans un document signé. */}
      {avecLoyers && (
        <p className="min-h-5 text-sm text-muted-foreground" data-testid="rentabilite-du-bien">
          {rentabiliteBrut !== null && (
            <>
              Rentabilité brute :{" "}
              <strong className="font-semibold text-foreground tabular-nums" data-testid="rentabilite-brute">
                {(Math.round(rentabiliteBrut * 100) / 100).toString().replace(".", ",")} %
              </strong>
              {" "}· <span className="italic">indicatif</span>
            </>
          )}
        </p>
      )}
      {sectionCredit}
    </div>
  );
}
