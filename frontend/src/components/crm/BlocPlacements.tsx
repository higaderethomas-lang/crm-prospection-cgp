/**
 * UN BLOC DU PATRIMOINE PERSONNEL : disponibilités,
 * épargne investie, épargne retraite ou placements alternatifs. Mêmes gestes
 * pour tous (détenteur, duplication, corbeille), seuls les champs changent : le
 * rendement connu d'un livret alourdirait la saisie, la date d'ouverture d'un
 * assurance-vie donne son antériorité fiscale.
 *
 * Pas de ligne qui se déplie dans la page. Une ligne de résumé par actif
 * (`LigneActif`), le détail dans une fenêtre (`FenetreActif`). Dans la
 * fenêtre : type, montant, détenteur, établissement, puis le reste.
 *
 * Le total de chaque bloc en gras, en haut à droite, disponibilités
 * comprises ; plus de « Part fonds euros » (la clé reste stockée) ; une note
 * par actif hors disponibilités ; « Enregistrer » actif une fois le type et
 * le montant saisis ; l'alerte d'un livret réglementé en double.
 */
import type { ReactNode } from "react";

import ChampMontant from "@/components/commun/ChampMontant";
import { SousAjout } from "@/components/commun/GabaritFenetre";
import { useFrappeEnCours } from "@/hooks/useFrappeEnCours";
import { rendementDeLaLigne } from "@/lib/rendement-support";
import { Champ, RangeeSouple } from "@/components/societe/champs";
import { ChampDetenteur } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { TotalEtAjoutDuBloc } from "@/components/crm/LigneResume";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ChampDate } from "@/components/commun/ChampDate";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  COMPTES_COURANTS, blocDuPlacement, encoursDuPlacement, typesProposes, type BlocPlacement,
} from "@/lib/bilan-patrimoine";
import { euros, pourcentage } from "@/lib/formats";
import { memeSaisie, rienDeSaisi } from "@/lib/saisie-actif";

/** Un versement libre, hors programmation (montant saisi, date ISO ou JJ/MM/AAAA). */
export type VersementComplementaire = { montant: string; date: string };

export type LignePlacement = {
  type: string; etablissement: string; encours: string; dateOuverture: string;
  bloc?: BlocPlacement;
  /** Désignation libre (alternatifs, « Autre »). */
  libelle?: string;
  versementMensuel?: string;
  /** La case « versements réguliers » ; le montant ne s'affiche que cochée.
   *  « Versements programmés » oui / non ; « non » dit un non choisi, « » rien
   *  de répondu (lu comme non partout). */
  versementsReguliers?: "oui" | "non" | "";
  /** Le versement initial (libellé « Versement initial (€) ») ;
   *  la clé garde son nom d'avant. Les mensualités sont dans `versementMensuel`. */
  totalVersements?: string;
  /** Facultatifs, plusieurs lignes, comptés dans le rendement. */
  versementsComplementaires?: VersementComplementaire[];
  rendement?: string;
  clauseBeneficiaire?: "" | "standard" | "personnalisee";
  /** Plus à l'écran : la répartition se dit dans la note. */
  partFondsEuros?: string;
  /** La note du CGP, interne, jamais imprimée. */
  note?: string;
};

const TITRES: Record<BlocPlacement, string> = {
  disponibilites: "Disponibilités bancaires",
  investie: "Supports financiers",
  retraite: "Épargne retraite",
  alternatifs: "Placements alternatifs",
};

/** Les champs tapés qui nourrissent le rendement proposé. */
const CHAMPS_DU_RENDEMENT: (keyof LignePlacement)[] = ["dateOuverture", "totalVersements", "encours", "versementMensuel"];

/* L'unité dans la case seulement, jamais
   « (€) » dans le libellé en plus du « € » de la case ; « Valorisation » pour
   tout ce qui se valorise (plus de « Valeur estimée »). */
const NOM_ENCOURS: Record<BlocPlacement, string> = {
  disponibilites: "Montant",
  investie: "Valorisation à date",
  retraite: "Valorisation à date",
  alternatifs: "Valorisation à date",
};

/** L'identifiant DOM de la ligne de résumé d'un placement (retour du focus). */
const idLignePlacement = (rang: number) => `placement-${rang}`;

export function BlocPlacements<L extends LignePlacement>({
  bloc, icone, placements, ouvert, enNombre, classeLigne, detenteur, etiquette, surOuvrir, surFermer, surMaj,
  surDupliquer, surSupprimer, surAjouter, lectureSeule, children, pied, montantHorsLignes = 0, alerte,
}: {
  bloc: BlocPlacement;
  icone: ReactNode;
  /** La liste ENTIÈRE : les rangs restent ceux de `placementsFinanciers`. */
  placements: L[];
  /** La ligne dont la fenêtre est ouverte (`neuf` : elle vient d'être ajoutée ;
   *  `avant` : une ligne existante telle qu'à l'ouverture, que « Annuler » lui rend). */
  ouvert: { rang: number; neuf: boolean; avant?: L } | null;
  enNombre: (montant: string) => number;
  classeLigne: (ligne: L) => string;
  /** Le choix du détenteur, dans la fenêtre (étiquettes). */
  detenteur: (ligne: L, rang: number) => ReactNode;
  /** L'étiquette du détenteur retenu, sur la ligne de résumé. */
  etiquette: (ligne: L) => ReactNode;
  surOuvrir: (rang: number) => void;
  surFermer: (raison: "enregistrer" | "annuler") => void;
  surMaj: (rang: number, champ: keyof LignePlacement, valeur: string | VersementComplementaire[]) => void;
  surDupliquer: (rang: number) => void;
  surSupprimer: (rang: number) => void;
  surAjouter: () => void;
  lectureSeule: boolean;
  /** Ce qui se lit sous le titre, avant les lignes. */
  children?: ReactNode;
  /** Ce qui se lit sous les lignes. */
  pied?: ReactNode;
  /** Ce que le bloc porte hors de ses lignes (les liquidités d'avant, reprises en
   *  lignes à l'ouverture) : le total en tête dit tout ce qu'il contient. */
  montantHorsLignes?: number;
  /** L'alerte, non bloquante, de la ligne ouverte (« Romy a déjà un Livret A. »). */
  alerte?: (rang: number) => string | null;
}) {
  const lignes = placements
    .map((ligne, rang) => ({ ligne, rang }))
    .filter(({ ligne }) => blocDuPlacement(ligne) === bloc)
    /* Une ligne neuve n'existe qu'après
       « Enregistrer » : derrière sa fenêtre, ni ligne « Type à choisir » ni sa
       valeur au total. La fenêtre la lit toujours (`enCours`). */
    .filter(({ rang }) => !(ouvert?.neuf && ouvert.rang === rang))
    /* Le compte courant d'abord, séparé des livrets. Les
       rangs restent ceux de la liste : seul l'affichage se trie. */
    .sort((a, b) => Number(COMPTES_COURANTS.includes(b.ligne.type)) - Number(COMPTES_COURANTS.includes(a.ligne.type)));
  /* Un encours négatif, « - » sur sa ligne, ne se retranche
     pas du total ; en disponibilités, c'est un découvert : il se lit sur sa
     ligne et se déduit. */
  const total = lignes.reduce((somme, { ligne }) => somme + encoursDuPlacement(ligne, enNombre), montantHorsLignes);
  const detaille = bloc === "investie" || bloc === "retraite";
  /* Pas de rendement proposé pendant la frappe
     d'un champ qui le nourrit ; il se calcule quand le champ perd le focus. */
  const frappe = useFrappeEnCours<number>();
  /* Une ligne porte le nom de son type (Livret A, LDDS...), jamais
     un « Ligne 4 » qui ne dit rien. Sans type choisi, elle le demande. */
  const nomDe = (ligne: L) => ligne.libelle || ligne.type || "Type à choisir";
  const enCours = ouvert && blocDuPlacement(placements[ouvert.rang] ?? {}) === bloc && placements[ouvert.rang]
    ? { ...ouvert, ligne: placements[ouvert.rang] } : null;

  const fenetre = (rang: number, ligne: L, neuf: boolean, avant?: L) => {
    const nom = nomDe(ligne);
    // Ce qu'Échap ou la croix retireraient d'une ligne incomplète.
    const aPerdre = neuf ? !rienDeSaisi(ligne, ["attribution", "bloc", "type"]) : avant !== undefined && !memeSaisie(ligne, avant);
    /* Aucun texte gris d'exemple, il se
       lisait comme une case remplie (`garde-placeholders-actifs`). */
    const texte = (champ: keyof LignePlacement, label: string) => (
      <Champ label={label}>
        <Input
          value={String(ligne[champ] ?? "")} className="h-9"
          onChange={(e) => surMaj(rang, champ, e.target.value)}
        />
      </Champ>
    );
    const montant = (champ: keyof LignePlacement, label: string, unite?: string) => (
      <Champ label={label}>
        <ChampMontant
          value={String(ligne[champ] ?? "")} className="h-9" unite={unite}
          onChange={(valeur) => {
            if (CHAMPS_DU_RENDEMENT.includes(champ)) frappe.signaler(rang);
            surMaj(rang, champ, valeur);
          }}
        />
      </Champ>
    );
    const regulier = ligne.versementsReguliers === "oui" || enNombre(ligne.versementMensuel ?? "") > 0;
    // Fiche seule sans enfant : personne d'autre à qui attribuer, pas de champ.
    const choixDuDetenteur = detenteur(ligne, rang);
    const message = alerte?.(rang) ?? null;
    return (
      <FenetreActif
        /* Une copie (« Dupliquer ») est neuve mais porte déjà son nom. */
        titre={neuf ? `Ajouter : ${TITRES[bloc]}` : `${TITRES[bloc]} : ${nom}`}
        idLigne={idLignePlacement(rang)} neuf={neuf} lectureSeule={lectureSeule}
        surFermer={surFermer} surSupprimer={() => surSupprimer(rang)} surBlur={frappe.relacher}
        manquants={{ type: ligne.type.trim() === "", montant: (ligne.encours ?? "").trim() === "" }} aPerdre={aPerdre}
        note={bloc === "disponibilites" ? undefined : { valeur: ligne.note ?? "", surMaj: (v) => surMaj(rang, "note", v) }}
      >
        <RangeeSouple>
          {/* 1. type, 2. montant, 3. détenteur, 4. établissement, puis le reste.
              Le libellé libre (« Autre » ; désignation d'un alternatif) suit le type. */}
          <Champ label="Type">
            <Select value={ligne.type} onValueChange={(v) => surMaj(rang, "type", v)}>
              <SelectTrigger className="h-9 text-sm" aria-label={`Type de ${nom}`}><SelectValue /></SelectTrigger>
              <SelectContent>
                {typesProposes(bloc, ligne.type).map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}
              </SelectContent>
            </Select>
          </Champ>
          {(bloc === "alternatifs" || ligne.type === "Autre") && texte(
            "libelle", bloc === "alternatifs" ? "Désignation" : "Précisez",
          )}
          {montant("encours", NOM_ENCOURS[bloc])}
          {choixDuDetenteur && <ChampDetenteur>{choixDuDetenteur}</ChampDetenteur>}
          {texte("etablissement", "Établissement")}
          {(detaille || ligne.dateOuverture) && (
            <Champ label="Date d'ouverture">
              <ChampDate
                value={ligne.dateOuverture ?? ""} className="h-9"
                onChange={(v) => { frappe.signaler(rang); surMaj(rang, "dateOuverture", v); }}
              />
            </Champ>
          )}
          {/* Le TRI pose ce montant à la date
              d'ouverture et ajoute chaque versement mensuel à sa date ;
              « Total des versements » invitait à y saisir le cumul, mensualités
              comprises, comptées alors deux fois. La clé stockée ne change pas. */}
          {detaille && montant("totalVersements", "Versement initial")}
          {/* Pas de « Versements réguliers » sur les
              disponibilités ; un montant d'avant reste lisible et corrigeable.
              Sur les supports, « Versements programmés » oui / non, puis le
              montant par mois. Une ligne d'avant qui porte un montant arrive sur « Oui ». */}
          {bloc === "disponibilites" && enNombre(ligne.versementMensuel ?? "") > 0
            && montant("versementMensuel", "Montant des versements", "€/mois")}
          {(bloc === "investie" || bloc === "retraite") && (
            <>
              <div className="space-y-1.5">
                <span className="block text-xs font-medium leading-none text-muted-foreground">Versements programmés</span>
                <div role="group" aria-label={`Versements programmés de ${nom}`} className="flex h-9 items-center gap-1">
                  {(["oui", "non"] as const).map((choix) => {
                    const appuye = choix === "oui" ? regulier : !regulier && ligne.versementsReguliers === "non";
                    return (
                      <button
                        key={choix} type="button" aria-pressed={appuye}
                        onClick={() => {
                          surMaj(rang, "versementsReguliers", choix);
                          if (choix === "non") surMaj(rang, "versementMensuel", "");
                        }}
                        className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${appuye ? "bg-primary/10 text-primary border-primary/20" : "bg-muted/30 text-muted-foreground border-transparent hover:bg-muted/50"}`}
                      >
                        {choix === "oui" ? "Oui" : "Non"}
                      </button>
                    );
                  })}
                </div>
              </div>
              {regulier && montant("versementMensuel", "Montant des versements", "€/mois")}
            </>
          )}
          {detaille && (() => {
            /* Les versements ponctuels, chacun
               avec sa date ; sans eux le rendement proposé est trop élevé. */
            const versements = ligne.versementsComplementaires ?? [];
            const maj = (liste: VersementComplementaire[]) => surMaj(rang, "versementsComplementaires", liste);
            return (
              <div className="col-span-full space-y-2" data-testid="versements-complementaires">
                <span className="block text-xs font-medium leading-none text-muted-foreground">Versements complémentaires (facultatif)</span>
                {versements.map((v, i) => (
                  <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-3">
                    <Champ label="Montant">
                      <ChampMontant
                        value={v.montant} className="h-9"
                        onChange={(montantSaisi) => { frappe.signaler(rang); maj(versements.map((x, j) => (j === i ? { ...x, montant: montantSaisi } : x))); }}
                      />
                    </Champ>
                    <Champ label="Date du versement">
                      <ChampDate
                        value={v.date} className="h-9"
                        onChange={(date) => { frappe.signaler(rang); maj(versements.map((x, j) => (j === i ? { ...x, date } : x))); }}
                      />
                    </Champ>
                    <CorbeilleConfirmee
                      className="h-9 w-9"
                      libelle={`Supprimer le versement complémentaire ${i + 1} de ${nom}`}
                      question="Supprimer ce versement ?"
                      surConfirmer={() => maj(versements.filter((_, j) => j !== i))}
                    />
                  </div>
                ))}
                {/* Le sous-ajout de toutes les fenêtres, sous le dernier versement. */}
                <SousAjout
                  aria-label={`Ajouter un versement complémentaire à ${nom}`}
                  onClick={() => maj([...versements, { montant: "", date: "" }])}
                >
                  Ajouter un versement
                </SousAjout>
              </div>
            );
          })()}
          {detaille && (() => {
            /* Le rendement annualisé se calcule
               depuis les versements, la valorisation, les versements
               programmés et la date d'ouverture. Rien tant que la
               saisie est incomplète ou en cours de frappe.
               Un seul libellé, « Rendement
               connu (%) », pour l'assurance-vie comme pour le PER ; le calcul se
               lit dessous en lecture seule, « Indicatif », sans « Valider » (il ne
               s'écrit jamais dans le champ). Un rendement connu saisi prime : le
               calcul ne s'affiche plus. */
            const indicatif = (ligne.rendement ?? "").trim() === "" && !frappe.enFrappe(rang)
              ? rendementDeLaLigne(ligne, enNombre, new Date()) : undefined;
            return (
              <div className="space-y-1">
                {texte("rendement", "Rendement connu (%)")}
                {indicatif !== undefined && (
                  <p className="text-xs text-muted-foreground" data-testid="rendement-indicatif">
                    {/* « indicatif » une seule fois, à la forme de
                        « Rentabilité brute : X % · indicatif » (fenêtre du bien). */}
                    Rendement calculé : <span className="tabular-nums text-foreground">{pourcentage(indicatif, 1)}</span>
                    {" · "}<span className="italic">indicatif</span>
                  </p>
                )}
              </div>
            );
          })()}
          {/^assurance[ -]vie$/i.test(ligne.type) && (
            <Champ label="Clause bénéficiaire">
              <Select
                value={ligne.clauseBeneficiaire ?? ""}
                onValueChange={(v) => surMaj(rang, "clauseBeneficiaire", v)}
              >
                <SelectTrigger className="h-9 text-sm" aria-label={`Clause bénéficiaire de ${nom}`}><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="standard">Standard</SelectItem>
                  <SelectItem value="personnalisee">Personnalisée</SelectItem>
                </SelectContent>
              </Select>
            </Champ>
          )}
        </RangeeSouple>
        {message && (
          <p role="status" className="rounded-lg border border-[hsl(var(--marque-warning))] bg-[hsl(var(--marque-warning)/0.12)] px-3 py-2 text-xs" data-testid="alerte-livret">
            {message}
          </p>
        )}
      </FenetreActif>
    );
  };

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="typo-card-title flex items-center gap-2 [&>svg]:shrink-0">{icone}{TITRES[bloc]}</CardTitle>
          {/* Le total à la verticale des montants des lignes, « Ajouter »
              au-dessus de leurs actions. Rien de saisi n'est pas « 0 € ».
              « Ajouter » reste en « Présentation client ». */}
          <TotalEtAjoutDuBloc
            total={total !== 0 ? euros(total) : null}
            ajout={<BoutonAjouter aria-label={`Ajouter à ${TITRES[bloc]}`} onClick={surAjouter} data-ajouter />}
          />
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        {children}
        {lignes.map(({ ligne, rang }) => {
          const nom = nomDe(ligne);
          const encours = encoursDuPlacement(ligne, enNombre);
          // « établissement · détenteur » ; un libellé libre garde son type en petit.
          const sousTitre = (ligne.etablissement ?? "").trim() || (ligne.libelle ? ligne.type : "");
          return (
            <LigneActif
              key={rang} id={idLignePlacement(rang)} nom={nom}
              titre={nom} sousTitre={sousTitre || undefined} etiquette={etiquette(ligne)}
              montant={encours !== 0 ? euros(encours) : <span className="font-normal text-muted-foreground">-</span>}
              note={bloc === "disponibilites" ? undefined : ligne.note}
              classe={classeLigne(ligne)}
              surOuvrir={() => surOuvrir(rang)}
              surDupliquer={() => surDupliquer(rang)}
              surSupprimer={() => surSupprimer(rang)}
            />
          );
        })}
        {/* Le total des disponibilités, calculé depuis les lignes,
            se lit dans le pied (grisé, non modifiable). */}
        {pied}
      </CardContent>
      {enCours && fenetre(enCours.rang, enCours.ligne, enCours.neuf, enCours.avant)}
    </Card>
  );
}
