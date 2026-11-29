/**
 * Les REVENUS du foyer, saisis par catégorie (bloc 9.3).
 *
 * ## Le brut et le net, liés
 *
 * Aller à l'essentiel pendant la découverte : une catégorie, un détenteur,
 * le brut, et le net qui se calcule dès que le brut est posé (taux de passage du
 * cabinet). Corrigé à la main, le net est gardé ; retoucher le brut le recalcule.
 * Le foyer, le taux d'endettement et le bilan imprimé lisent le même net.
 *
 * Ce qui remonte des actifs et des sociétés se lit ici et se corrige à sa
 * source : une donnée saisie une seule fois.
 *
 * Savoir si c'est traitements et salaires, BNC ou BIC compte beaucoup. Le
 * bilan ne portait qu'un montant global par
 * personne : la catégorie décide de la fiscalité, des leviers, des produits
 * éligibles, et c'est elle qui fait voir d'un coup d'oeil un TNS
 * sur-fiscalisé ou un profil à fort BNC candidat au PER.
 *
 * ## Le patron des sections de patrimoine
 *
 * Revenus et charges suivent le même design que le patrimoine personnel et
 * professionnel : des lignes qu'on ouvre d'un clic pour les modifier, et des
 * encadrés où choisir les paramètres.
 *
 * C'était un TABLEAU en `text-xs`, avec des `<select>` bruts de navigateur :
 * huit colonnes serrées où chaque champ tenait dans 100 px, et rien qui
 * ressemblait au reste du bilan. Désormais, comme
 * les actifs et les crédits : **une ligne compacte par revenu** qui se lit
 * sans ouvrir (détenteur, catégorie, net imposable, régime), et la saisie
 * dans une petite fenêtre (`FenetreRevenu`) qu'un clic sur la ligne rouvre.
 *
 * ## Vierge, sauf les revenus du patrimoine
 *
 * L'étiquette s'ouvre vierge. Plus de ligne « Revenu annuel déclaré »
 * projetée de l'état civil, plus de revenu proposé depuis l'avis : le CGP
 * ajoute chaque revenu professionnel, détenteur toujours visible. Seuls
 * les loyers des biens remontent, avec un lien vers le bien d'origine ; jamais
 * la rémunération ni les dividendes du bilan société. Le loyer se lit
 * ici, en lecture seule, et se corrige sur le bien.
 */
import { useMemo, useState, type ReactNode } from "react";
import {
  Cell, Pie, PieChart, ResponsiveContainer, Tooltip,
} from "recharts";
import {
  AlertTriangle, Link2, TrendingUp,
} from "lucide-react";
import { EtatVide } from "@/components/commun/EtatVide";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { euros, montantEnNombre, pourcentage } from "@/lib/formats";
import { pourcentagesEntiers } from "@/lib/bilan-patrimoine";
import {
  PALETTE_GRAPHES, styleItemTooltip, styleLabelTooltip, styleTooltip,
} from "@/lib/graphes";
import {
  doublons, lignesDuBilan, synthese, titulaireDuRevenu,
  type BaremeAbattement, type LigneRevenu, type ParametresBilan, type ReferentielBilan,
  type TitulaireRevenu,
} from "@/lib/bilan-revenus";
import { NON_ATTRIBUE, detenteurParDefaut, type ContexteDetenteur } from "@/lib/detenteur";
import { FenetreRevenu } from "@/components/crm/revenus/FenetreRevenu";
import { EnTeteLignesResume, LigneResume } from "@/components/crm/LigneResume";
import { DIVERS, LIBELLE_COMMUN, libelleRegime } from "@/lib/revenus-saisie";
import { BarresParPersonne, CLASSE_VOLET_BARRES } from "@/components/crm/BarresParPersonne";
import { detenteursDuFoyer, repartitionAffichable, repartitionParPersonne } from "@/lib/repartition-par-personne";

/** Une couleur par catégorie, stable d'un rendu à l'autre : le conseiller
 *  reconnaît la part de ses BNC sans relire la légende. C'est la palette
 *  commune des graphes, plutôt que des HSL bruts hors charte. */
const COULEURS = PALETTE_GRAPHES;


function identifiantLigne(): string {
  /* `crypto.randomUUID` n'existe pas dans tous les contextes de test :
     l'identifiant n'a qu'à être unique dans la fiche, pas universel. */
  return `rev-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

/* LA LIGNE DE LA LISTE : une ligne compacte par revenu, sur la ligne de
   résumé partagée avec les actifs et les crédits (`LigneResume`, variante
   « revenus ») : la catégorie en gras, le détenteur en petit dessous (comme
   « établissement · détenteur » d'un actif), le net imposable dans la
   colonne fixe du montant, le régime dans la sienne. Un loyer : le loyer brut en montant, au micro comme au réel, les frais
   réels entre parenthèses dans le régime (« Réel (frais 5 000 €/an) », au
   format de « Micro-foncier (30 %) ») : toutes les lignes gardent la même
   hauteur. La saisie vit dans la fenêtre (`FenetreRevenu`). */
const CATEGORIES_SAISIE: { code: string; libelle: string }[] = [
  { code: "traitements_salaires", libelle: "Traitements et salaires" },
  { code: "bic", libelle: "BIC" },
  { code: "bnc", libelle: "BNC" },
  { code: "fonciers", libelle: "Revenus fonciers" },
  { code: "ba", libelle: "Bénéfices agricoles" },
  { code: "rcm_dividendes", libelle: "Revenus mobiliers" },
  { code: "pensions_retraites", libelle: "Pensions / rentes" },
  { code: "plus_values", libelle: "Plus-values" },
  { code: "prestations_sociales", libelle: "Allocations" },
  { code: DIVERS, libelle: "Autre" },
];

/** L'anneau et sa légende côte à côte, au patron de la synthèse du
 *  patrimoine (`SynthesePatrimoine`) : pastille, nom, part, montant, en 14 px.
 *  La légende de Recharts n'écrirait que les noms, à 11 px. */
function Anneau({ parts, nom }: { parts: { code: string; nom: string; valeur: number; couleur?: string }[]; nom: string }) {
  const couleurDe = (part: { couleur?: string }, rang: number) => part.couleur ?? COULEURS[rang % COULEURS.length];
  // La somme des parts fait 100 %, comme la légende du patrimoine.
  const pourcents = pourcentagesEntiers(parts.map((part) => part.valeur));
  return (
    <div className="space-y-3">
      <p className="text-xs font-medium text-muted-foreground">{nom}</p>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="h-40 w-40 shrink-0" role="img" aria-label={nom}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                isAnimationActive={false}
                data={parts} dataKey="valeur" nameKey="nom"
                innerRadius={48} outerRadius={76} paddingAngle={2}
                stroke="hsl(var(--card))" strokeWidth={2}
              >
                {parts.map((part, rang) => (
                  <Cell key={part.code} fill={couleurDe(part, rang)} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={styleTooltip} itemStyle={styleItemTooltip} labelStyle={styleLabelTooltip}
                formatter={(valeur: number) => euros(valeur)}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <ul
          className="grid w-fit max-w-full grid-cols-[0.5rem_minmax(0,auto)_auto_auto] items-center gap-x-3 gap-y-1.5 text-sm"
          data-testid="legende-anneau" aria-label={`Légende : ${nom}`}
        >
          {parts.map((part, rang) => (
            <li key={part.code} className="col-span-4 grid grid-cols-subgrid items-center">
              <span aria-hidden className="h-2 w-2 rounded-full" style={{ backgroundColor: couleurDe(part, rang) }} />
              {/* « Traitements et salaires » se coupait à 1 280 px : le nom passe
                  à la ligne plutôt que de se tronquer. */}
              <span className="min-w-0 break-words" title={part.nom}>{part.nom}</span>
              <span className="text-right tabular-nums text-muted-foreground">{pourcentage(pourcents[rang], 0)}</span>
              {/* Des revenus annuels. */}
              <span className="text-right tabular-nums">{euros(part.valeur)}<span className="text-xs text-muted-foreground">/an</span></span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** Un revenu neuf, catégorie vide ; il n'entre dans la fiche
 *  qu'à « Enregistrer », catégorie et montant renseignés. */
function revenuNeuf(titulaire: TitulaireRevenu): LigneRevenu {
  return {
    id: identifiantLigne(),
    titulaire,
    categorie: "",
    regime: null,
    libelle: "",
    montant_brut: "",
    montant_net: "",
    montant_imposable: "",
    periodicite: "annuelle",
    recurrent: true,
    abattement: "auto",
  };
}

function estDerivee(ligne: LigneRevenu): boolean {
  return !!ligne.origine && ligne.origine !== "saisie";
}

/** Le régime d'un loyer remonté, tel que le bien le porte. Sans choix sur le bien, le dire, comme Fiscalité : la ligne
 *  dérivée porte un régime estimé qui ne doit pas passer pour un choix. */
function libelleRegimeDuLoyer(
  ligne: LigneRevenu, biens: Parameters<typeof lignesDuBilan>[1], parametres: ParametresBilan | undefined,
  fraisReels: number,
): string {
  const rang = Number(/^bien:(\d+):/.exec(ligne.source ?? "")?.[1]);
  const bien = Number.isInteger(rang) ? biens?.[rang] : undefined;
  /* Le montant est le loyer brut ; les frais réels se disent
     entre parenthèses, au format du micro, réel de droit compris (régime non
     choisi au-delà du seuil). */
  const frais = fraisReels > 0 ? ` (frais ${euros(fraisReels)}/an)` : "";
  const abattement = (cle: string, defaut: number) =>
    (parametres?.revenus?.[cle] as BaremeAbattement | undefined)?.abattement_pct ?? defaut;
  /* Sans choix sur le bien, le régime que le calcul
     retient (de droit : réel au-delà de 15 000 € de loyers fonciers du foyer),
     celui que la Fiscalité applique ; « à choisir » reste dit. Jumelle :
     `_regime_du_loyer` (bilan imprimé). */
  if (!bien?.regimeFiscalLoyers) {
    if (ligne.regime === "micro_foncier") return `Régime à choisir · micro-foncier retenu (${abattement("micro_foncier", 30)} %)`;
    if (ligne.regime === "micro_bic") return `Régime à choisir · micro-BIC retenu (${abattement("micro_bic_service", 50)} %)`;
    if (ligne.regime === "reel") return `Régime à choisir · réel retenu${frais}`;
    return `Régime à choisir sur le bien${frais}`;
  }
  if (ligne.regime === "micro_foncier") return `Micro-foncier (${abattement("micro_foncier", 30)} %)`;
  if (ligne.regime === "micro_bic") return `Micro-BIC (${abattement("micro_bic_service", 50)} %)`;
  return `Réel${frais}`;
}

export function BlocRevenus({
  lignes, biens, personnes, referentiel, referentielEnErreur, onChange, surAllerALaSource, children,
  personneOuverte = personnes.length > 1 ? null : personnes[0]?.cle ?? null, couple = false,
  lectureSeule = false, communDuFoyer = personnes.length > 1 || couple,
}: {
  /** Le foyer a-t-il un « Commun » ? Deux personnes, ou une personne mariée
   *  (la règle du patrimoine par détenteur, `resolutionDetenteurs.commun`) ;
   *  sinon le commun d'une personne seule est à elle, sans ligne à part. */
  communDuFoyer?: boolean;
  /** La fiche en lecture seule (responsable conformité) : la fenêtre, posée
   *  hors du `fieldset` de la fiche, s'ouvre pour lire. */
  lectureSeule?: boolean;
  /** Le foyer fiscal commun (`foyerADeuxParts`) ; deux plafonds
   *  pour les salaires rattachés au « foyer » seulement dans ce cas. */
  couple?: boolean;
  /** La personne de l'onglet affiché (la référente sans onglet choisi) ;
   *  `null` quand ce n'est aucune personne de la fiche : un revenu ajouté va au foyer. */
  personneOuverte?: TitulaireRevenu | null;
  /** En tête du corps de la carte, comme dans les autres blocs du bilan (le manque à compléter). */
  children?: ReactNode;
  /** Ce qui est STOCKÉ (`fiche.revenus`). Les dérivées n'en font pas
   *  partie : elles se recalculent, elles ne s'écrivent jamais. */
  lignes: LigneRevenu[];
  biens: Parameters<typeof lignesDuBilan>[1];
  /** Dans l'ordre du foyer, le référent en tête. */
  personnes: { cle: TitulaireRevenu; libelle: string }[];
  referentiel: ReferentielBilan | undefined;
  referentielEnErreur?: boolean;
  onChange: (lignes: LigneRevenu[]) => void;
  /** Le pictogramme de lien d'un revenu remonté amène à son actif d'origine. */
  surAllerALaSource?: (source: string) => void;
}) {
  const parametres = referentiel?.parametres as ParametresBilan | undefined;
  const categories = useMemo(
    () => referentiel?.revenus.categories ?? [], [referentiel?.revenus.categories],
  );
  const parCode = useMemo(
    () => new Map(categories.map((c) => [c.code, c])), [categories],
  );

  const toutes = useMemo(() => lignesDuBilan(lignes, biens), [lignes, biens]);
  const resume = parametres ? synthese(toutes, parametres, couple) : null;
  const alertes = doublons(toutes);

  /* Le détenteur proposé, et « Commun »
     réservé aux revenus fonciers et de capitaux. */
  const ctxDetenteur: ContexteDetenteur<TitulaireRevenu> = {
    personnes: personnes.map((p) => p.cle), commun: "foyer", personneOuverte, coupleEnCommunaute: false,
  };
  /* Le revenu ouvert dans la fenêtre ; un neuf n'est pas encore dans la fiche. */
  const [ouvert, setOuvert] = useState<{ ligne: LigneRevenu; neuf: boolean } | null>(null);
  const ajouter = () => {
    setOuvert({
      ligne: revenuNeuf(detenteurParDefaut(ctxDetenteur, { famille: "revenu", categorie: "" })),
      neuf: true,
    });
  };
  const enregistrer = (ligne: LigneRevenu) => {
    onChange(lignes.some((l) => l.id === ligne.id)
      ? lignes.map((l) => (l.id === ligne.id ? ligne : l))
      : [...lignes, ligne]);
    setOuvert(null);
  };
  const supprimer = (ligne: LigneRevenu) => onChange(lignes.filter((l) => l.id !== ligne.id));
  /* Le revenu détenu à deux se dit « Commun ». */
  const nomDuTitulaire = (cle: TitulaireRevenu) => personnes.find((p) => p.cle === cle)?.libelle
    ?? (cle === "foyer" ? LIBELLE_COMMUN : NON_ATTRIBUE);

  const details = resume?.details ?? [];
  const cumul = (cle: (ligne: LigneRevenu) => string, nom: (code: string) => string) => {
    const parts = new Map<string, number>();
    for (const { ligne, net } of details) {
      parts.set(cle(ligne), (parts.get(cle(ligne)) ?? 0) + net);
    }
    return [...parts.entries()]
      .map(([code, valeur]) => ({ code, nom: nom(code), valeur: Math.round(valeur) }))
      .filter((part) => part.valeur > 0)
      .sort((a, b) => b.valeur - a.valeur);
  };
  const libelleCategorie = (code: string) =>
    CATEGORIES_SAISIE.find((c) => c.code === code)?.libelle ?? parCode.get(code)?.libelle ?? code;
  const repartition = cumul((ligne) => ligne.categorie, libelleCategorie);
  /* La répartition par personne en barres (`lib/repartition-par-personne`),
     même visuel que le patrimoine.
     Les nets déjà comptés par ligne, sans rien recalculer : la somme des lignes
     est le total de l'en-tête. Le référent en tête, ses couleurs. */
  /* Les lignes somment le total affiché de l'en-tête, à l'euro. Seule
     et sans commun, le revenu du foyer est le sien. */
  const cleDuCommun = personnes.length === 1 && !communDuFoyer ? personnes[0].cle : "foyer";
  const parPersonne = repartitionParPersonne(detenteursDuFoyer({
    personnes, commun: { cle: "foyer", libelle: LIBELLE_COMMUN }, couple: personnes.length > 1,
  }), details.map(({ ligne, net }) => ({
    /* Un titulaire hors des trois compte au foyer, comme au serveur. */
    cle: titulaireDuRevenu(ligne.titulaire) === "foyer" ? cleDuCommun : ligne.titulaire, montant: net,
  })), NON_ATTRIBUE, resume?.foyer.net);
  /* Les catégories de la fenêtre : celles de référence, puis celle d'une ligne
     d'avant, qui la garde dans son menu. */
  const categoriesDe = (ligne: LigneRevenu) => (
    ligne.categorie === "" || CATEGORIES_SAISIE.some((c) => c.code === ligne.categorie)
      ? CATEGORIES_SAISIE
      : [...CATEGORIES_SAISIE, { code: ligne.categorie, libelle: libelleCategorie(ligne.categorie) }]
  );

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="typo-card-title flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-accent" />
            Revenus
          </CardTitle>
          <div className="flex flex-wrap items-center justify-end gap-3">
            {/* Rien de saisi n'est pas « 0 € ». */}
            {resume && toutes.length > 0 && (
              <span className="text-base font-semibold tabular-nums" data-testid="revenus-net-foyer">
                {/* Sans aucun net saisi, un tiret (un net estimé depuis un brut
                    seul ne compte pas). L'unité est écrite. */}
                {resume.details.some((d) => !d.netEstime)
                  ? <>{euros(resume.foyer.net)}<span className="text-xs font-normal text-muted-foreground">/an</span></>
                  : "-"}
              </span>
            )}
            <BoutonAjouter onClick={ajouter} disabled={!referentiel} />
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {children}
        {!referentiel && (
          <p className="text-sm text-muted-foreground">
            {referentielEnErreur ? "Les catégories de revenus n'ont pas pu être chargées." : "Chargement…"}
          </p>
        )}

        {alertes.length > 0 && (
          <div className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/5 p-2 text-xs">
            <AlertTriangle className="h-3.5 w-3.5 mt-0.5 text-destructive shrink-0" />
            <span>
              {alertes.length === 1 ? "Une ligne saisie fait" : `${alertes.length} lignes saisies font`}
              {" "}double emploi avec un revenu déjà connu du bilan
              {" "}({alertes.map((a) => a.libelle).join(", ")}). Les deux sont comptées :
              retirez celle qui est en trop, ou modifiez la ligne d'origine.
            </span>
          </div>
        )}

        {toutes.length === 0 ? (
          /* L'état vide commun, qui dit quoi faire. */
          referentiel && <EtatVide texte="Aucun revenu." consigne="Ajoutez les revenus du foyer." />
        ) : (
          <div className="space-y-2">
            {/* L'en-tête des colonnes, sur la grille des lignes. */}
            <EnTeteLignesResume variante="revenus" montant="Net imposable" secondaire="Régime" testId="entete-revenus" />
            {details.map(({ ligne, brut, net, netEstime, abattement: calcul }) => {
              const remontee = estDerivee(ligne);
              const cle = ligne.source ?? ligne.id;
              const categorie = remontee && ligne.origine === "bien_locatif" ? "Loyers" : libelleCategorie(ligne.categorie);
              /* Un loyer se titre « Loyers · T2 Tours » ; une
                 ligne saisie porte sa précision (« Autre ») ou son intitulé d'avant. */
              const saisie = ligne.libelle?.trim() ?? "";
              /* Un intitulé qui redit la catégorie ne se répète
                 pas (« Traitements et salaires · Traitements et salaires »). */
              const precision = ligne.origine === "bien_locatif"
                ? (ligne.libelle ?? "").replace(/^Loyers - /, "")
                : saisie.toLocaleLowerCase("fr") === categorie.toLocaleLowerCase("fr") ? "" : saisie;
              const titre = precision ? `${categorie} · ${precision}` : categorie;
              /* Sous « Net imposable », le
                 montant que le total somme ; un loyer, à son brut (au micro comme au
                 réel), ses frais réels entre parenthèses dans le régime, au format du
                 micro (« Micro-foncier (30 %) »). Une ligne saisie aux frais réels
                 suit le même format. Les frais saisis, non bornés aux recettes : un
                 déficit foncier se lit (l'imposable, lui, s'arrête à zéro). */
              const frais = calcul.methode === "frais_reels" ? montantEnNombre(ligne.frais_reels) : 0;
              const regime = remontee
                ? (ligne.origine === "bien_locatif" ? libelleRegimeDuLoyer(ligne, biens, parametres, frais) : "")
                : `${libelleRegime(ligne, parametres)}${ligne.abattement === "frais_reels" && frais > 0 ? ` (${euros(frais)}/an)` : ""}`;
              /* La fenêtre s'ouvre sur la ligne STOCKÉE : celle de `details` porte des
                 valeurs recalculées (régime foncier du foyer) qu'un simple
                 « Enregistrer » figerait dans la fiche. */
              const rouvrir = () => setOuvert({ ligne: lignes.find((l) => l.id === ligne.id) ?? ligne, neuf: false });
              return (
                <LigneResume
                  key={cle} variante="revenus" testId="ligne-revenu"
                  idZone={remontee ? undefined : `revenu-${ligne.id}`}
                  // Le même geste se nomme comme sur les lignes d'actif.
                  libelleOuvrir={`Ouvrir le détail : ${titre}`}
                  classe={remontee ? "bg-muted/20" : ""}
                  titre={titre} infobulle={titre}
                  avantTitre={remontee && (surAllerALaSource && ligne.source ? (
                    /* Le lien amène au bien d'origine. Cible de 26 px autour
                       d'une icône de 14 px (pseudo-élément, sans décaler la ligne). */
                    <button
                      type="button"
                      className="relative shrink-0 rounded text-muted-foreground transition-colors after:absolute after:-inset-1.5 hover:text-foreground active:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      aria-label={`Aller au bien d'origine de ${ligne.libelle ?? titre}`} title="Aller au bien d'origine"
                      onClick={() => surAllerALaSource(ligne.source as string)}
                    >
                      <Link2 className="h-3.5 w-3.5" />
                    </button>
                  ) : (
                    <Link2 aria-label="repris" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  ))}
                  sousLigne={<span data-testid="detenteur-du-revenu">{nomDuTitulaire(titulaireDuRevenu(ligne.titulaire))}</span>}
                  montant={(
                    /* Un net estimé depuis un brut seul ne compte pas : un tiret.
                       L'unité figure sur chaque montant. */
                    <span data-testid="montant-du-revenu">
                      {!remontee && netEstime ? (
                        <span title={brut > 0 ? `Net à saisir : l'ancien brut (${euros(brut)}) ne compte pas` : undefined}>-</span>
                      ) : (
                        <span>{euros(net)}<span className="text-xs font-normal text-muted-foreground">/an</span></span>
                      )}
                    </span>
                  )}
                  secondaire={<span title={regime || undefined} data-testid="regime-du-revenu">{regime}</span>}
                  actions={!remontee && (
                    /* Une ligne saisie, reprise ou non, se supprime : corbeille
                       grise, avec confirmation. */
                    <CorbeilleConfirmee
                      libelle={`Supprimer le revenu ${titre}`} question="Supprimer ce revenu ?"
                      surConfirmer={() => supprimer(ligne)}
                    />
                  )}
                  /* Un loyer remonté se lit ici et se corrige sur le bien. */
                  surOuvrir={remontee ? undefined : rouvrir}
                />
              );
            })}
          </div>
        )}
        {ouvert && (
          <FenetreRevenu
            key={ouvert.ligne.id}
            ligne={ouvert.ligne} neuf={ouvert.neuf} lectureSeule={lectureSeule}
            personnes={personnes} ctxDetenteur={ctxDetenteur}
            categories={categoriesDe(ouvert.ligne)} parametres={parametres}
            // La fenêtre nomme le régime comme la colonne (seuil du foyer).
            regimeRetenu={ouvert.neuf ? undefined : details.find((d) => d.ligne.id === ouvert.ligne.id)?.ligne.regime}
            surEnregistrer={enregistrer}
            surSupprimer={() => { supprimer(ouvert.ligne); setOuvert(null); }}
            surFermer={() => setOuvert(null)}
          />
        )}

        {/* LA RÉPARTITION, conservée : le discours commercial (revenus
            professionnels ou locatifs, part de chacun dans le foyer). */}
        {/* À gauche le camembert par catégorie, à droite les barres par
            personne, derrière un fin trait vertical. Le volet de droite part
            du haut, trait sur toute la hauteur (pas centré) : « Répartition par catégorie » et « Répartition par
            personne » sur la même ligne. */}
        {(repartition.length > 1 || repartitionAffichable(parPersonne)) && (
          <div className="grid gap-6 border-t border-border/60 pt-4 lg:grid-cols-2">
            {repartition.length > 1 && <Anneau parts={repartition} nom="Répartition par catégorie" />}
            {repartitionAffichable(parPersonne) && (
              <div className={`self-stretch ${repartition.length > 1 ? CLASSE_VOLET_BARRES : ""}`} data-testid="volet-par-personne">
                <BarresParPersonne
                  repartition={parPersonne} titre="Répartition par personne" testId="repartition-par-personne"
                  unite="/an"
                />
              </div>
            )}
          </div>
        )}

      </CardContent>
    </Card>
  );
}
