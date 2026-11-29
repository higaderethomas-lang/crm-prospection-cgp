/**
 * Les CRÉDITS du foyer (bloc 9.1), le bloc Charges d'emprunt.
 *
 * Un capital restant dû et une
 * mensualité suffisent à afficher une ligne, pas à calculer un endettement
 * ni à raisonner sur un rachat.
 *
 * RIEN N'EST BLOQUANT. Un crédit à trois champs est un crédit valide : il
 * compte dans le passif et l'endettement, et l'écran dit seulement ce qui
 * manque pour que l'outil calcule au lieu de recopier.
 *
 * Dans cet ordre : les deux totaux (passif total, total des mensualités) ;
 * la liste des crédits, une ligne chacun, la saisie dans une fenêtre
 * simplifiée (`FenetreCredit`) ; en conclusion « Capacité d'emprunt »,
 * marquée « Indicatif » (calcul de sensibilisation, jamais repris dans un
 * document signé). Pas de calculs sous chaque crédit, ni d'encart
 * « Mensualités qui se libèrent » : la date de fin de chaque ligne suffit.
 *
 * Capital restant dû et mensualité alignés à
 * droite, chacun à la verticale de son total : les totaux reposent sur la
 * grille des lignes (`TotauxLignesResume`), « Ajouter » au-dessus de la
 * colonne des corbeilles (`TotalEtAjoutDuBloc`). La colonne des
 * mensualités s'intitule « Mensualités ».
 *
 * Une ligne par crédit, au format des actifs :
 * le nom en gras, dessous en petit « établissement · détenteur · fin
 * MM/AAAA », à droite deux colonnes alignées, capital restant dû puis
 * mensualité. Pas de crayon : un clic sur la ligne ouvre le crédit ; une
 * corbeille grise, avec confirmation. Pas de triangle « Manque ».
 * Les prêts d'un même bien se groupent sous le nom du bien.
 */
import { Note } from "@/components/commun/Note";
import { SqueletteLignes } from "@/components/commun/Squelettes";
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { Landmark, Plus } from "lucide-react";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import {
  EnTeteLignesResume, LigneResume, TotalEtAjoutDuBloc, TotauxLignesResume,
} from "@/components/crm/LigneResume";
import { Button } from "@/components/ui/button";
import { EtatVide } from "@/components/commun/EtatVide";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import {
  FenetreCredit, libelleDuTitulaire, type BienDeCredit, type PersonneDeCredit,
} from "@/components/crm/FenetreCredit";
import { dateMoyenne, euros, jourDeParis, pourcentage } from "@/lib/formats";
import { capitalEmpruntable } from "@/lib/credit-inverse";
import {
  enregistrerCredit, estCreditImmobilier, libellesDesCredits, syntheseCredits, type Credit, type DetailCredit,
} from "@/lib/bilan-credits";
import type { ParametresBilan, ReferentielBilan } from "@/lib/bilan-revenus";

export function creditVierge(): Credit {
  return {
    id: `cre-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    type: "immo_rp", libelle: "", preteur: "", titulaire: "foyer", bien_id: null,
    /* Aucun champ pré-rempli, le type de prêt compris ; vide, il
       se calcule comme un amortissable. */
    nature: "", periodicite: "mensuelle", type_taux: "fixe",
    capital_initial: "", taux_nominal_pct: "", duree_mois: "", date_deblocage: "",
    /* La date du capital restant dû vaut le jour de Paris. */
    capital_restant_du: "", date_valorisation: jourDeParis(), mensualite: "",
    assurance: { presente: false, garanties: [] }, garantie: "aucune",
  };
}

/** « fin 01/2045 » : le mois et l'année de la date de fin. */
const finMoisAnnee = (iso: string | null): string => {
  const m = /^(\d{4})-(\d{2})/.exec(iso ?? "");
  return m ? `fin ${m[2]}/${m[1]}` : "";
};

/** L'unité d'un montant mensuel, en petit, collée au montant. */
const ParMois = () => <span className="text-xs font-normal text-muted-foreground">/mois</span>;

/** Une ligne de la liste : la ligne de résumé partagée
 *  (`LigneResume`, variante « crédits ») : le nom, « établissement · détenteur
 *  · fin », puis le capital restant dû et la mensualité dans leurs colonnes.
 *  Un clic l'ouvre ; la corbeille grise confirme. */
function LigneCredit({
  detail, nom, sousTitre, designe, onOuvrir, onSupprimer,
}: {
  detail: DetailCredit;
  nom: string;
  /** « BNP · Commun · fin 01/2045 ». */
  sousTitre: string;
  /** Désigné par le lien « N crédits rattachés » d'un bien : mis en avant. */
  designe: boolean;
  onOuvrir: () => void;
  onSupprimer: () => void;
}) {
  // Ramenée au mois : l'échéance d'un prêt trimestriel n'est pas une mensualité.
  const prelevee = !detail.termine && (detail.mensualiteAvecAssuranceEquivalente > 0 || detail.apresDiffere)
    ? euros(detail.mensualiteAvecAssuranceEquivalente) : null;
  const aVenir = detail.aVenir;
  /* Un crédit à venir ne prélève rien encore,
     le total des mensualités l'exclut et l'imprimé dit « - » : sa colonne aussi.
     Sa mensualité future passe en sous-ligne, au format du différé. */
  const parMois = aVenir ? null : prelevee;
  const vide = <span className="font-normal text-muted-foreground">-</span>;
  const differe = !detail.termine && detail.apresDiffere;
  return (
    <LigneResume
      variante="credits" id={`credit-${detail.credit.id}`} testId="ligne-credit"
      attributs={{ "data-designe": designe ? "true" : undefined }}
      classe={designe ? "ring-2 ring-accent/60" : ""}
      /* Le même geste se nomme comme sur les lignes d'actif. */
      libelleOuvrir={`Ouvrir le détail : ${nom}`}
      titre={nom} infobulle={nom}
      sousLigne={sousTitre || undefined}
      complement={(aVenir || differe) && (
        <p className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
          {/* Débloqué plus tard, hors passif et hors endettement : il le dit. */}
          {aVenir && (
            <span className="tabular-nums" data-testid="credit-a-venir">
              {/* Un différé total ne prélève rien d'abord : sa date, puis « puis … ». */}
              {prelevee && detail.mensualiteAvecAssuranceEquivalente > 0 && detail.credit.date_deblocage
                ? `à venir : ${prelevee}/mois à partir du ${dateMoyenne(detail.credit.date_deblocage)}`
                : `à venir${detail.credit.date_deblocage ? ` (déblocage le ${dateMoyenne(detail.credit.date_deblocage)})` : ""}`}
            </span>
          )}
          {/* Boucle 2 : pendant un différé, l'échéance d'après et sa date. */}
          {differe && (
            <span className="tabular-nums" data-testid="apres-differe">
              puis {euros(differe.mensualiteAvecAssuranceEquivalente)}/mois à partir du {dateMoyenne(differe.aPartirDu)}
            </span>
          )}
        </p>
      )}
      montant={(
        <span data-testid="credit-restant-du">
          {detail.capitalRestantDu > 0 ? euros(detail.capitalRestantDu) : vide}
        </span>
      )}
      secondaire={(
        <span data-testid="credit-par-mois">
          {parMois ?? vide}
          {/* « €/mois », écrite à toutes les largeurs : comme sous
              le total des mensualités, les chiffres tombent l'un sous l'autre. */}
          {parMois && <ParMois />}
        </span>
      )}
      actions={(
        /* Comme les actifs : gris, sans rouge, avec confirmation. */
        <CorbeilleConfirmee
          libelle={`Supprimer le crédit ${nom}`} question="Supprimer ce crédit ?" surConfirmer={onSupprimer}
        />
      )}
      surOuvrir={onOuvrir}
    />
  );
}

/** La mention des calculs de sensibilisation : jamais repris dans un document signé. */
function Indicatif() {
  return <span className="text-xs font-normal italic text-muted-foreground">Indicatif</span>;
}

/** La tuile d'un chiffre du bloc, au gabarit des tuiles de l'application
 *  (`p-3`, libellé à 12 px, un écart entre libellé et valeur) ; ni 11 px ni
 *  padding de 8 px. */
const TUILE = "space-y-1 rounded-lg bg-muted/30 p-3";
const LIBELLE_TUILE = "text-xs text-muted-foreground";
const VALEUR_TUILE = "text-sm font-semibold tabular-nums";

export function BlocCredits({
  credits, biens, personnes, referentiel, revenus, onChange,
  biensARattacher = [], onRattacher, creditsAOuvrir, children, lectureSeule = false,
}: {
  /** La fiche en lecture seule (responsable conformité) : la ligne ouvre le
   *  crédit en lecture, sans « Enregistrer » (la ligne n'est pas un
   *  bouton, le `fieldset` de la fiche ne l'éteint pas). */
  lectureSeule?: boolean;
  /** En tête du corps de la carte, comme dans les autres blocs du bilan (la case « Aucun »). */
  children?: ReactNode;
  credits: Credit[];
  /** `titulaire` : l'attribution du bien, traduite en position par la fiche.
   *  Absent = attribution non tranchée, rien ne se dérive. `type` et
   *  `description` font le libellé généré des crédits immobiliers. */
  biens: BienDeCredit[];
  /** Les biens qui portent un crédit restant dû SANS ligne dans ce bloc.
   *
   *  Proposé seulement dans la bulle du bien, repliée par défaut, le
   *  rattachement passerait inaperçu : le lien existe, personne ne le voit.
   *  Il se propose donc AUSSI ici, là où le manque se remarque. */
  biensARattacher?: { id: string; libelle: string; montant: number }[];
  onRattacher?: (id: string) => void;
  personnes: PersonneDeCredit[];
  referentiel: ReferentielBilan | undefined;
  /** `pensionsVersees` (annuel) : la méthode bancaire les ajoute aux charges. */
  revenus: { netRecurrent: number; netLocatif: number; brutLocatif?: number; pensionsVersees?: number };
  onChange: (credits: Credit[]) => void;
  /** Les crédits que le lien « N crédits rattachés » d'un bien désigne : ils
   *  arrivent mis en avant, le premier amené à l'écran (actif et crédit
   *  restent liés). */
  creditsAOuvrir?: string[];
}) {
  /* LE CRÉDIT EN FENÊTRE : celui qu'on modifie, ou le brouillon
     d'un nouveau, ajouté seulement à l'enregistrement. */
  const [enEdition, setEnEdition] = useState<{ credit: Credit; neuf: boolean } | null>(null);
  const [designes, setDesignes] = useState<Set<string>>(new Set());

  /* Le lien d'un bien arrive ici : les crédits désignés sont mis en avant, et
     le premier se montre. Un identifiant qui n'existe plus est ignoré. Le défilement
     attend que la carte soit rendue ouverte. */
  const demandes = (creditsAOuvrir ?? []).filter((id) => credits.some((c) => c.id === id));
  const cleDemandes = demandes.join("|");
  /* Les cartes n'existent qu'une fois le référentiel chargé : le défilement
     attend, sinon il viserait un élément absent. */
  const rendu = Boolean(referentiel?.parametres);
  useEffect(() => {
    if (demandes.length === 0 || !rendu) return;
    setDesignes(new Set(demandes));
    document.getElementById(`credit-${demandes[0]}`)?.scrollIntoView({ block: "center" });
    // `demandes` dérive de `cleDemandes` : seul un autre jeu de crédits, ou le
    // référentiel qui arrive, rejoue.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cleDemandes, rendu]);

  const parametres = referentiel?.parametres as ParametresBilan | undefined;
  if (!parametres) {
    return (
      <Card className="marque-card">
        <CardContent className="space-y-4 pt-4">
          {children}
          <SqueletteLignes />
        </CardContent>
      </Card>
    );
  }
  const resume = syntheseCredits(credits, parametres, revenus);
  /* Les taux réglés (Réglages > Hypothèses), sans
     repli recopié ici : un « ?? 3,5 » aurait survécu à un changement du défaut. */
  const tauxEmprunt20 = parametres.endettement.taux_reference_20_ans_pct;
  const tauxEmprunt25 = parametres.endettement.taux_reference_25_ans_pct;
  const seuilPct = pourcentage(parametres.endettement.seuil_max_pct, 0);
  /* « Quand le taux d'endettement dépasse 35 % » (le seuil réglé). */
  const auDelaDuSeuil = resume.tauxEndettementBancairePct !== null
    && resume.tauxEndettementBancairePct > parametres.endettement.seuil_max_pct;
  /* Le nom d'un crédit, partout dans le bloc ;
     deux prêts du même bien se distinguent (`libellesDesCredits`). */
  const noms = libellesDesCredits(
    credits, (credit) => biens.find((b) => b.id === credit.bien_id), referentiel?.credits?.types,
  );
  const nomDu = (credit: Credit) => noms[credit.id] ?? "Crédit";
  /* Les crédits immobiliers d'abord, ceux d'un même bien côte à côte
     (dans l'ordre des biens), les autres ensuite ; l'ordre de saisie sinon. */
  const rangDuBien = (credit: Credit) => {
    const rang = biens.findIndex((b) => b.id === credit.bien_id);
    return rang === -1 ? biens.length : rang;
  };
  const lignesOrdonnees = [...resume.lignes].sort((a, b) =>
    Number(estCreditImmobilier(b.credit)) - Number(estCreditImmobilier(a.credit))
    || (estCreditImmobilier(a.credit) ? rangDuBien(a.credit) - rangDuBien(b.credit) : 0));
  const prets = new Map<string, number>();
  for (const credit of credits) {
    if (credit.bien_id && estCreditImmobilier(credit)) prets.set(credit.bien_id, (prets.get(credit.bien_id) ?? 0) + 1);
  }

  /* LES DEUX ENTRÉES D'UN CRÉDIT : l'immobilier se crée depuis l'actif, ce
     qui n'est adossé à aucun bien se crée ici. Un crédit immobilier se crée
     aussi d'ici, le bien se choisit dans la fenêtre (son type suit le bien). */
  const ajouter = (immobilier: boolean) => setEnEdition({
    credit: { ...creditVierge(), type: immobilier ? "immo_rp" : "consommation" }, neuf: true,
  });
  /* Seuls les champs modifiés dans la fenêtre s'écrivent, sur le crédit
     courant : une ligne recopiée entière effaçait ce qui avait changé
     pendant que la fenêtre était ouverte (rebase de la fiche, autre onglet). */
  const enregistrer = (credit: Credit) => {
    if (enEdition) onChange(enregistrerCredit(credits, enEdition.neuf ? null : enEdition.credit, credit));
    setEnEdition(null);
  };

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="typo-card-title flex items-center gap-2">
            <Landmark className="h-4 w-4 text-accent" />
            Charges d'emprunt
          </CardTitle>
          {/* Pas de capital restant dû en tête : il doublerait le total
              « Passif total » juste dessous. */}
          {/* UN « Ajouter », comme chaque
              bloc ; le type se choisit dans son menu, comme les Titres de
              sociétés, parce qu'il décide de la fenêtre (le bien rattaché d'un
              crédit immobilier). Présent aussi en « Présentation client ». */}
          {/* « Ajouter » au-dessus de la colonne des corbeilles, comme les actifs. */}
          <TotalEtAjoutDuBloc ajout={(
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button type="button" size="sm" variant="outline" className="h-7 text-xs" aria-label="Ajouter à Charges d'emprunt" data-ajouter>
                  <Plus className="h-3.5 w-3.5 mr-1" />Ajouter
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => ajouter(true)}>Crédit immobilier</DropdownMenuItem>
                <DropdownMenuItem onSelect={() => ajouter(false)}>Autre crédit</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )} />
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {children}
        {/* CE QUI MANQUE ICI, dit avant les chiffres : un crédit saisi sur un
            bien mais absent de ce bloc fausse le passif et les mensualités
            affichés juste en dessous. */}
        {biensARattacher.length > 0 && onRattacher && (
          <div className="rounded-lg border border-dashed p-3 space-y-2">
            <p className="text-xs text-muted-foreground">
              {biensARattacher.length === 1
                ? "Crédit hors bloc, non compté :"
                : `${biensARattacher.length} crédits hors bloc, non comptés :`}
            </p>
            <div className="flex flex-wrap gap-2">
              {biensARattacher.map((bien) => (
                /* Le libellé passe à la ligne : `whitespace-nowrap` du
                   bouton partagé ferait sortir « Rattacher Maison, 210 m²,
                   Bordeaux Caudéran (…) » de l'écran à 390 px. */
                <Button
                  key={bien.id}
                  size="sm" variant="outline" className="h-auto min-h-7 max-w-full gap-1.5 whitespace-normal py-1 text-left text-xs"
                  onClick={() => onRattacher(bien.id)}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Rattacher {bien.libelle} ({euros(bien.montant)})
                </Button>
              ))}
            </div>
          </div>
        )}

        {/* Les DEUX TOTAUX en tête, des calculs simples. Le taux
            d'endettement ne se lit qu'une fois, dans la capacité d'emprunt.
            Sur la grille des lignes, chacun à la verticale de sa colonne. */}
        <TotauxLignesResume
          variante="credits" testId="totaux-emprunt"
          montant={(
            <>
              <span className={`${LIBELLE_TUILE} font-normal`}>Passif total</span>
              <span>{euros(resume.passifTotal)}</span>
            </>
          )}
          secondaire={(
            <>
              <TooltipProvider>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span tabIndex={0} className={`${LIBELLE_TUILE} ml-auto block w-fit cursor-help font-normal`}>Total des mensualités</span>
                  </TooltipTrigger>
                  <TooltipContent><p className="text-xs">Assurance comprise</p></TooltipContent>
                </Tooltip>
              </TooltipProvider>
              {/* Une somme de mensualités se lit par mois. */}
              <span className="block">{euros(resume.mensualitesAvecAssurance)}<ParMois /></span>
            </>
          )}
        />

        {credits.length === 0 ? (
          /* L'état vide commun, qui dit quoi faire. */
          <EtatVide texte="Aucun crédit." consigne="Ajoutez les prêts en cours du foyer." />
        ) : (
          <div className="space-y-2">
            {/* L'en-tête des deux colonnes, une fois, sur la grille des lignes ;
                « Mensualités », et non « Par mois ». */}
            <EnTeteLignesResume variante="credits" montant="Restant dû" secondaire="Mensualités" testId="entete-credits" />
            {lignesOrdonnees.map((detail, rang, lignes) => {
              const precedent = lignes[rang - 1];
              const immobilier = estCreditImmobilier(detail.credit);
              const bien = immobilier ? biens.find((b) => b.id === detail.credit.bien_id) : undefined;
              const groupe = bien && (prets.get(bien.id) ?? 0) > 1 ? bien : undefined;
              return (
                <Fragment key={detail.credit.id}>
                  {/* Les crédits immobiliers viennent de l'actif, les autres d'ici. */}
                  {(rang === 0 || estCreditImmobilier(precedent.credit) !== immobilier) && (
                    <p className="pt-1 text-xs font-medium text-muted-foreground">
                      {immobilier ? "Crédits immobiliers" : "Autres crédits"}
                    </p>
                  )}
                  {/* Plusieurs prêts sur un bien, groupés sous son nom ; un
                      prêt seul le dit déjà dans son libellé. */}
                  {groupe && precedent?.credit.bien_id !== groupe.id && (
                    <p className="pt-1 text-sm font-medium" data-testid="groupe-du-bien">{groupe.libelle}</p>
                  )}
                  <LigneCredit
                    detail={detail}
                    nom={nomDu(detail.credit)}
                    sousTitre={[
                      detail.credit.preteur?.trim(),
                      /* Rattaché à un bien qui dit son détenteur, c'est le sien ;
                         une personne seule n'a pas de détenteur à dire. Le bien
                         d'un enfant dit son prénom, pas « Commun ». */
                      bien?.detenteurEnfant ?? (personnes.length > 1
                        ? libelleDuTitulaire(bien?.titulaire ?? detail.credit.titulaire, personnes) : ""),
                      finMoisAnnee(detail.dateFin),
                    ].filter(Boolean).join(" · ")}
                    designe={designes.has(detail.credit.id)}
                    onOuvrir={() => setEnEdition({ credit: detail.credit, neuf: false })}
                    onSupprimer={() => onChange(credits.filter((c) => c.id !== detail.credit.id))}
                  />
                </Fragment>
              );
            })}
          </div>
        )}

        {/* La synthèse visuelle en fin de rubrique, en lecture seule. Les taux de référence se règlent dans les paramètres du
            bilan, sans intervention de l'éditeur. */}
        <div className="rounded-lg border p-3 space-y-2" data-testid="synthese-emprunt">
          <div className="flex items-center gap-2">
            <Note texte={`Ce que le client pourrait encore emprunter, avec les taux de référence du cabinet sur 20 et 25 ans et un taux d'endettement plafonné à ${seuilPct} des revenus. Lecture seule, indicative.`}><p className="w-fit text-xs font-medium text-muted-foreground" tabIndex={0}>Capacité d'emprunt</p></Note>
            <Indicatif />
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div className={TUILE}>
              <p className={LIBELLE_TUILE}>Taux d'endettement actuel</p>
              <p className={`${VALEUR_TUILE} ${auDelaDuSeuil ? "text-destructive" : ""}`}>{pourcentage(resume.tauxEndettementBancairePct, 1)}</p>
              {/* La base du taux, celle du
                  calcul (`revenusRetenusMensuels`), dite dès que le foyer a des
                  loyers : pondérés, elle diffère du revenu affiché dans Revenus. */}
              {resume.tauxEndettementBancairePct !== null && (revenus.netLocatif > 0 || (revenus.brutLocatif ?? 0) > 0) && (
                <p className={LIBELLE_TUILE} data-testid="base-endettement">
                  Revenus retenus {euros(resume.revenusRetenusMensuels)}/mois (loyers à {pourcentage(parametres.endettement.ponderation_locative_pct, 0)})
                </p>
              )}
            </div>
            {/* Au-delà du seuil, une seule ligne au lieu de trois cases à 0 € ; « Indicatif » reste dans le titre, une fois. */}
            {auDelaDuSeuil ? (
              <p className="col-span-2 flex items-center rounded-lg bg-muted/30 p-3 text-sm sm:col-span-3">
                Endettement au-delà de {seuilPct} : pas de capacité d'emprunt à date
              </p>
            ) : ([
              [`Mensualité disponible (jusqu'à ${seuilPct})`,
                resume.capaciteResiduelleMensuelle === null
                  ? "-" : <>{euros(Math.max(resume.capaciteResiduelleMensuelle, 0))}<ParMois /></>],
              ...([[20, tauxEmprunt20], [25, tauxEmprunt25]] as const).map(([annees, taux]) => [
                `Empruntable sur ${annees} ans${typeof taux === "number" ? ` (${pourcentage(taux, 1)})` : ""}`,
                resume.capaciteResiduelleMensuelle === null || typeof taux !== "number"
                  ? "-" : euros(capitalEmpruntable(resume.capaciteResiduelleMensuelle, taux, annees)),
              ]),
            ] as [string, ReactNode][]).map(([libelle, valeur]) => (
              <div key={libelle} className={TUILE}>
                <p className={LIBELLE_TUILE}>{libelle}</p>
                <p className={VALEUR_TUILE}>{valeur}</p>
              </div>
            ))}
          </div>
        </div>
      </CardContent>
      {enEdition && (
        <FenetreCredit
          key={enEdition.credit.id}
          credit={enEdition.credit}
          neuf={enEdition.neuf}
          lectureSeule={lectureSeule}
          biens={biens}
          personnes={personnes}
          onValider={enregistrer}
          onFermer={() => setEnEdition(null)}
          onSupprimer={() => {
            const id = enEdition.credit.id;
            setEnEdition(null);
            onChange(credits.filter((c) => c.id !== id));
          }}
        />
      )}
    </Card>
  );
}
