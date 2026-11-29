/**
 * LE DESSIN COMMUN DES CARTES DE LA CONFORMITÉ CLIENT.
 *
 * Une carte (`CarteConformite`), son bandeau d'état éventuel
 * (`BandeauConformite`), son étiquette, puis des LIGNES toutes pareilles
 * (`LigneConformite`) : un rond d'état à gauche, un titre à 14 px de même
 * graisse pour toutes, une phrase d'état à 13 px en gris dessous, un geste
 * discret à droite. Le DER n'est plus en gras, aucune ligne ne porte de gros
 * bouton plein : le seul geste plein de l'onglet est « Envoyer en signature »,
 * dans le bandeau.
 *
 * Les documents, la LCB-FT, les questionnaires et les versions du bilan
 * passent tous par ici : une ligne de plus se dessine comme les autres sans
 * qu'on y pense.
 */
import type { ReactNode } from "react";

import { RubriqueCliquable } from "@/components/commun/RubriqueCliquable";
import type { Rond } from "@/lib/etat-conformite-client";

const NOM_ROND: Record<Rond, string> = {
  a_faire: "À faire",
  en_cours: "En cours",
  fait: "Fait",
};

/** Le rond d'état : vide à faire, demi doré en cours, vert coché fait.
 *  `libelle` remplace le nom lu (« Signé », « En attente »). */
export function RondEtat({ etat, libelle, taille = 22 }: {
  etat: Rond;
  libelle?: string;
  taille?: number;
}) {
  return (
    <svg
      role="img" aria-label={libelle ?? NOM_ROND[etat]} data-rond={etat}
      width={taille} height={taille} viewBox="0 0 22 22" className="shrink-0"
    >
      {etat === "fait" ? (
        <>
          <circle cx="11" cy="11" r="10" className="fill-[hsl(var(--marque-success))]" />
          <path
            d="m6.5 11.2 3 3 6-6" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
            className="stroke-[hsl(var(--card))]"
          />
        </>
      ) : etat === "en_cours" ? (
        <>
          <circle cx="11" cy="11" r="9.5" fill="none" strokeWidth="2" className="stroke-[hsl(var(--marque-gold))]" />
          <path d="M11 1.5a9.5 9.5 0 0 1 0 19z" className="fill-[hsl(var(--marque-gold))]" />
        </>
      ) : (
        <circle cx="11" cy="11" r="9.5" fill="none" strokeWidth="2" className="stroke-[hsl(var(--muted-foreground)/0.45)]" />
      )}
    </svg>
  );
}

/** Une carte de la conformité client : un bandeau facultatif, une étiquette
 *  en petites capitales, des lignes. */
export function CarteConformite({
  libelle, etiquette, bandeau, actions, apresBandeau, sousEtiquette, children, testId,
}: {
  /** Le nom accessible de la carte (« Documents à signer »). */
  libelle: string;
  /** L'étiquette visible au-dessus des lignes (« Documents »). */
  etiquette: string;
  bandeau?: ReactNode;
  /** Gestes qui portent sur toute la carte, sur la ligne de l'étiquette. */
  actions?: ReactNode;
  /** Ce qui se pose sous le bandeau, avant l'étiquette (l'enveloppe en
   *  cours et son pilotage). */
  apresBandeau?: ReactNode;
  /** Ce qui se pose sous l'étiquette, avant les lignes (le motif d'un envoi
   *  impossible). */
  sousEtiquette?: ReactNode;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <section aria-label={libelle} className="marque-card overflow-hidden" data-testid={testId}>
      {bandeau}
      {apresBandeau}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pb-1 pt-4 sm:px-6">
        <p className="typo-section-title">{etiquette}</p>
        {actions}
      </div>
      {sousEtiquette}
      <div className="divide-y divide-border/60">{children}</div>
    </section>
  );
}

/** Le bandeau de tête d'une carte : l'état à gauche, le geste à droite, sur
 *  la même ligne. `teinte` dit la phase : neutre en préparation, dorée en
 *  attente de signature, verte une fois signé. */
export function BandeauConformite({ teinte = "neutre", children, geste, testId }: {
  teinte?: "neutre" | "or" | "succes";
  children: ReactNode;
  geste?: ReactNode;
  testId?: string;
}) {
  const fond = teinte === "succes"
    ? "bg-[hsl(var(--marque-success)/0.08)]"
    : teinte === "or"
      ? "bg-[hsl(var(--marque-gold)/0.16)]"
      : "bg-muted/30";
  return (
    <div
      data-testid={testId} data-teinte={teinte}
      className={`flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-border/60 px-4 py-5 sm:px-6 ${fond}`}
    >
      <div className="min-w-0 flex-1 basis-64">{children}</div>
      {geste && <div className="flex min-w-0 flex-wrap items-center gap-2">{geste}</div>}
    </div>
  );
}

/** La barre en segments du bandeau : un segment par étape, autant de pleins
 *  que d'étapes prêtes. */
export function SegmentsEtapes({ pretes }: { pretes: boolean[] }) {
  /* Une jauge, pas une carte des étapes : les segments pleins d'abord, comme
     la maquette (« 2 étapes sur 3 prêtes », deux pleins puis un vide). */
  const ordonnes = [...pretes].sort((a, b) => Number(b) - Number(a));
  return (
    <div className="mt-2 flex gap-1" aria-hidden data-testid="segments-etapes">
      {ordonnes.map((pret, i) => (
        <span
          key={i} data-pret={pret}
          className={`h-1.5 w-14 rounded-full ${pret ? "bg-[hsl(var(--marque-success))]" : "bg-muted"}`}
        />
      ))}
    </div>
  );
}

/** Une ligne : rond, titre, phrase d'état, geste. La ligne entière ouvre ce
 *  qu'elle désigne quand `onOuvrir` est fourni (`RubriqueCliquable`) ; les
 *  gestes passent par-dessus. */
export function LigneConformite({
  rond, libelleRond, titre, etat, geste, sous, onOuvrir, libelleOuvrir, testId,
}: {
  rond: ReactNode | Rond;
  libelleRond?: string;
  titre: string;
  /** La phrase d'état, à 13 px en gris. */
  etat?: ReactNode;
  geste?: ReactNode;
  /** Ce qui se lit sous la phrase d'état (la levée de doute d'un gel, un
   *  refus de geste). */
  sous?: ReactNode;
  onOuvrir?: () => void;
  libelleOuvrir?: string;
  testId?: string;
}) {
  return (
    <div data-testid={testId ?? "ligne-conformite"} data-ligne={titre}>
      <RubriqueCliquable
        onOuvrir={onOuvrir}
        libelleOuvrir={libelleOuvrir ?? `Ouvrir ${titre}`}
        className="px-4 py-4 sm:px-6"
      >
        {/* À 390 px, le geste passe sous la phrase : le rond reste en face
            du titre plutôt que de flotter entre les deux. */}
        <div className="grid w-full grid-cols-[24px_minmax(0,1fr)] items-start gap-x-4 gap-y-2 sm:grid-cols-[24px_minmax(0,1fr)_auto] sm:items-center">
          <span className="mt-0.5 flex sm:mt-0">
            {typeof rond === "string" ? <RondEtat etat={rond as Rond} libelle={libelleRond} /> : rond}
          </span>
          <div className="min-w-0">
            <p className="rubrique-nom text-sm font-medium text-foreground" data-testid="titre-ligne">{titre}</p>
            {etat && <div className="mt-0.5 text-[13px] text-muted-foreground" data-testid="etat-ligne">{etat}</div>}
            {sous}
          </div>
          {geste && (
            <div className="col-start-2 flex min-w-0 flex-wrap items-center justify-start gap-1.5 sm:col-start-auto sm:justify-end">
              {geste}
            </div>
          )}
        </div>
      </RubriqueCliquable>
    </div>
  );
}

/** Le geste discret en lien (« Ouvrir », « Voir », « Télécharger »). */
export const CLASSE_GESTE_LIEN = "h-9 px-1.5 text-[13px] font-medium";
