/**
 * L'ÉTAT CIVIL DE L'AUTRE MEMBRE DU FOYER, sur l'écran unique. L'écran se lit sur le porteur du bilan ;
 * l'état civil de l'autre membre vit sur SA ligne et s'écrit par la route
 * étroite (`PUT .../fiche-patrimoniale/etat-civil`), jamais par le
 * PUT complet du porteur.
 *
 * Même rythme que la fiche (débounce de `DELAI_SAUVEGARDE_MS`, réessai après
 * `DELAI_REESSAI_MS`), même indicateur. La version est celle de la ligne
 * propre du membre (`?propre=true`) ; un refus de version relit cette ligne
 * et rebase la saisie champ à champ, puis renvoie. Quitter l'onglet emporte
 * la saisie restante ; un refus à ce moment-là se relit et se rejoue une
 * fois, comme `rejouerEnregistrementRefuse` de la fiche.
 *
 * Reste un import de `pages/FicheClient` (`PersonneForm`, `fusionnerFiche`) :
 * le formulaire et le pré-remplissage CRM sont ceux de la fiche, et les
 * sortir déplacerait une large part de la page (même cycle que les autres
 * composants de `components/crm` qui en importent).
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import {
  DELAI_REESSAI_MS, DELAI_SAUVEGARDE_MS, IndicateurEnregistrement, type EtatEnregistrement,
} from "@/components/commun/IndicateurEnregistrement";
import { clesCrm } from "@/hooks/useCrm";
import { useEcritureDossier } from "@/hooks/useMoi";
import { ecrireEtatCivilMembre, lireFichePatrimoniale } from "@/lib/api";
import type { FichePatrimoniale } from "@/lib/api-types";
import { estFichePerimee, messageErreur } from "@/lib/erreurs";
import { PersonneForm, fusionnerFiche, type FicheStockee, type PersonneData } from "@/pages/FicheClient";

/** Refus de version d'affilée avant de passer en erreur : une relecture qui
 *  échoue, ou qui rend la même version, ne fait pas tourner l'envoi en boucle. */
const REFUS_DE_VERSION_MAX = 3;

/** Sous le préfixe de la fiche de la personne : une invalidation de sa fiche
 *  (réassignation du conseiller, analyse de rendez-vous) la relit aussi. */
const cleFichePropre = (personneId: string) =>
  [...clesCrm.fichePatrimoniale(personneId), "propre"] as const;

/** La ligne PROPRE d'un membre : son état civil, sa version, sa personne CRM. */
export function useFichePropre(personneId: string, enabled = true) {
  return useQuery({
    queryKey: cleFichePropre(personneId),
    queryFn: () => lireFichePatrimoniale(personneId, { propre: true }),
    enabled: enabled && !!personneId,
    // Comme la fiche : une saisie en cours ne se fait pas écraser par un
    // refetch d'arrière-plan.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
}

/** L'état civil tel que l'écran le montre : la saisie, et le CRM à défaut
 *  (même pré-remplissage que la fiche, `fusionnerFiche`). La complétude du
 *  bilan du foyer le lit aussi : la seconde personne du bilan, c'est lui. */
export function etatCivilServi(fiche: FichePatrimoniale): PersonneData {
  return fusionnerFiche((fiche.donnees ?? {}) as FicheStockee, fiche.personne).personne1;
}

/** Rebase champ à champ : un champ que l'écran n'a pas touché depuis la
 *  base prend la valeur distante, un champ en cours de saisie garde la
 *  sienne. */
function rebaser(base: PersonneData, locale: PersonneData, distante: PersonneData): PersonneData {
  const resultat = { ...distante };
  for (const cle of Object.keys(locale) as (keyof PersonneData)[]) {
    if (JSON.stringify(locale[cle]) !== JSON.stringify(base[cle])) {
      (resultat as Record<string, unknown>)[cle] = locale[cle];
    }
  }
  return resultat;
}

const memes = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** L'état civil d'un membre, lu et écrit sur SA ligne : la saisie locale,
 *  l'état de l'enregistrement et le geste de modification. Partagé par
 *  l'onglet d'état civil et par la ligne de retraite de l'étiquette Revenus ;
 *  les deux ne sont jamais montés ensemble
 *  (une section à la fois), chacun emporte sa saisie en sortie. */
export function useEtatCivilDuMembre(personneId: string) {
  const queryClient = useQueryClient();
  const ecriture = useEcritureDossier();
  const ficheQ = useFichePropre(personneId);
  const [personne, setPersonne] = useState<PersonneData | null>(null);
  const [etat, setEtat] = useState<EtatEnregistrement>("repos");
  const personneRef = useRef<PersonneData | null>(null);
  /** Le dernier état civil connu du serveur (lu ou accepté). */
  const base = useRef<PersonneData | null>(null);
  const version = useRef<string | null>(null);
  /** Le document que cet écran vient de poser lui-même dans le cache. */
  const poseParNous = useRef<FichePatrimoniale | null>(null);
  const minuterie = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** L'envoi en vol : la sortie part derrière lui, jamais à côté. */
  const enVol = useRef<Promise<void> | null>(null);
  const refusDeSuite = useRef(0);
  /** Faux après le démontage : plus aucune minuterie ni aucun état posé. */
  const monte = useRef(true);
  const sauvegarderRef = useRef<() => void>(() => {});

  useEffect(() => {
    personneRef.current = personne;
  });

  const programmer = useCallback((delai: number = DELAI_SAUVEGARDE_MS) => {
    if (!monte.current) return;
    if (minuterie.current) clearTimeout(minuterie.current);
    minuterie.current = setTimeout(() => sauvegarderRef.current(), delai);
  }, []);
  const poserEtat = useCallback((suivant: EtatEnregistrement) => {
    if (monte.current) setEtat(suivant);
  }, []);

  /** Ce que le serveur a ACCEPTÉ, posé dans le cache : l'onglet remonté le
   *  relit tel quel. Jamais avant la réponse. */
  const poserEnCache = useCallback((personne1: PersonneData, updatedAt: string | null) => {
    queryClient.setQueryData<FichePatrimoniale>(cleFichePropre(personneId), (avant) => {
      if (!avant) return avant;
      const apres = { ...avant, donnees: { ...(avant.donnees ?? {}), personne1 }, updated_at: updatedAt };
      poseParNous.current = apres;
      return apres;
    });
  }, [personneId, queryClient]);

  /** Le chargement, puis le rebase de chaque relecture (invalidation, 409). */
  const appliquer = useCallback((fiche: FichePatrimoniale) => {
    const distante = etatCivilServi(fiche);
    version.current = fiche.updated_at ?? null;
    const locale = personneRef.current;
    if (locale === null || base.current === null) {
      base.current = distante;
      setPersonne(distante);
      return;
    }
    const rebasee = rebaser(base.current, locale, distante);
    base.current = distante;
    personneRef.current = rebasee;
    setPersonne(rebasee);
    if (!memes(rebasee, distante)) {
      poserEtat("modifie");
      programmer();
    }
  }, [poserEtat, programmer]);

  useEffect(() => {
    if (ficheQ.data && ficheQ.data !== poseParNous.current) appliquer(ficheQ.data);
  }, [ficheQ.data, appliquer]);

  const sauvegarder = useCallback(async () => {
    const locale = personneRef.current;
    if (!ecriture || !locale || base.current === null || enVol.current) return;
    if (memes(locale, base.current)) {
      // Une saisie revenue à sa valeur n'a rien à envoyer : l'indicateur se tait.
      if (monte.current) setEtat((avant) => (avant === "modifie" ? "repos" : avant));
      return;
    }
    poserEtat("en_cours");
    const envoi = (async () => {
      try {
        const reponse = await ecrireEtatCivilMembre(personneId, locale, version.current);
        version.current = reponse.updated_at ?? version.current;
        base.current = locale;
        refusDeSuite.current = 0;
        poserEnCache(locale, version.current);
        if (!memes(personneRef.current, locale)) {
          poserEtat("modifie");
          programmer();
        } else {
          poserEtat("enregistre");
        }
      } catch (e) {
        if (estFichePerimee(e)) {
          /* La ligne de ce membre a changé ailleurs : on la relit, le rebase
             garde la saisie, le débounce la renvoie. Rebase explicite : une
             relecture identique garde la même référence en cache, et l'effet
             de chargement ne repasserait pas. Au-delà de trois refus d'affilée
             (relecture en échec, même version), l'écran le dit et ne
             réessaie qu'au rythme d'une panne. */
          refusDeSuite.current += 1;
          const aBout = refusDeSuite.current >= REFUS_DE_VERSION_MAX;
          poserEtat(aBout ? "erreur" : "modifie");
          if (!monte.current) return;
          await queryClient.invalidateQueries({ queryKey: cleFichePropre(personneId) });
          const relue = queryClient.getQueryData<FichePatrimoniale>(cleFichePropre(personneId));
          if (relue && monte.current) appliquer(relue);
          if (aBout) poserEtat("erreur");
          programmer(aBout ? DELAI_REESSAI_MS : DELAI_SAUVEGARDE_MS);
          return;
        }
        poserEtat("erreur");
        programmer(DELAI_REESSAI_MS);
      }
    })();
    enVol.current = envoi;
    try {
      await envoi;
    } finally {
      enVol.current = null;
    }
  }, [appliquer, ecriture, personneId, poserEnCache, poserEtat, programmer, queryClient]);

  useEffect(() => {
    sauvegarderRef.current = () => void sauvegarder();
  }, [sauvegarder]);

  /* QUITTER L'ONGLET, L'ÉCRAN OU LA PAGE emporte ce qui n'est pas parti
     (`keepalive`), derrière l'envoi en vol s'il y en a un. Le cache ne
     reçoit la saisie qu'acceptée. Un refus de version se relit et se rejoue
     une fois sur la ligne fraîche ; un second échec relit la ligne pour
     l'onglet remonté (plus d'écran pour le dire). */
  useEffect(() => {
    monte.current = true;
    const partir = () => {
      if (minuterie.current) clearTimeout(minuterie.current);
      const envoyer = async () => {
        const locale = personneRef.current;
        const connue = base.current;
        if (!ecriture || !locale || connue === null || memes(locale, connue)) return;
        try {
          const reponse = await ecrireEtatCivilMembre(personneId, locale, version.current, { keepalive: true });
          version.current = reponse.updated_at ?? version.current;
          base.current = locale;
          poserEnCache(locale, version.current);
        } catch (e) {
          if (!estFichePerimee(e)) throw e;
          const distante = await lireFichePatrimoniale(personneId, { propre: true });
          const rebasee = rebaser(connue, locale, etatCivilServi(distante));
          const reponse = await ecrireEtatCivilMembre(
            personneId, rebasee, distante.updated_at ?? null, { keepalive: true },
          );
          version.current = reponse.updated_at ?? distante.updated_at ?? null;
          base.current = rebasee;
          poserEnCache(rebasee, version.current);
        }
      };
      void (enVol.current ?? Promise.resolve())
        .catch(() => {})
        .then(envoyer)
        .catch(() => {
          void queryClient.invalidateQueries({ queryKey: cleFichePropre(personneId) });
        });
    };
    window.addEventListener("pagehide", partir);
    return () => {
      window.removeEventListener("pagehide", partir);
      monte.current = false;
      partir();
    };
  }, [ecriture, personneId, poserEnCache, queryClient]);

  const modifier = (patch: Partial<PersonneData>) => {
    // Sans droit d'écriture, rien ne part : rien ne s'annonce non plus. Les
    // champs sont déjà désactivés par le `fieldset` de la fiche.
    if (!ecriture) return;
    setPersonne((avant) => (avant ? { ...avant, ...patch } : avant));
    setEtat("modifie");
    programmer();
  };

  return { ficheQ, personne, etat, modifier };
}

export function EtatCivilMembre({ personneId, adresseDomicile, situationFamiliale, personnesRattachees }: {
  personneId: string;
  /** L'adresse du foyer, clé commune écrite
   *  par la fiche du porteur ; l'onglet du conjoint la montre aussi. */
  adresseDomicile?: ReactNode;
  /** La situation familiale et les personnes
   *  rattachées, du foyer (écrites par la fiche du porteur), montrées et
   *  modifiables depuis l'onglet du conjoint aussi. */
  situationFamiliale?: ReactNode;
  personnesRattachees?: ReactNode;
}) {
  const { ficheQ, personne, etat, modifier } = useEtatCivilDuMembre(personneId);

  if (ficheQ.isError && !personne) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-12 text-center">
        <p className="text-sm text-muted-foreground">
          {messageErreur(ficheQ.error, "Erreur lors du chargement de la fiche.")}
        </p>
        <Button size="sm" onClick={() => void ficheQ.refetch()}>Réessayer</Button>
      </div>
    );
  }
  if (!personne) return null;

  /* La carte commence au même endroit que dans
     l'onglet du porteur, qui n'a pas d'indicateur à lui (le sien est dans
     l'en-tête). L'indicateur du membre sortait sur sa propre rangée, AU-DESSUS
     de la carte : elle descendait d'une rangée à chaque changement d'onglet.
     Il se pose hors du flux, à droite de la rangée des onglets (le panneau a
     `mt-3` sous une barre de `h-10`), sans capter les clics des onglets ; sous
     `sm`, où il les recouvrirait, il se tait. */
  return (
    <div className="relative">
      <PersonneForm
        person={personne}
        setPerson={(champ, valeur) => modifier({ [champ]: valeur } as Partial<PersonneData>)}
        setPersonne={modifier}
        adresseDomicile={adresseDomicile}
        situationFamiliale={situationFamiliale}
        personnesRattachees={personnesRattachees}
        /* La seconde personne du bilan du foyer : ses clés de complétude
           (`civilite2`...), que le lien d'un champ manquant rejoint. */
        rang="p2"
      />
      <div className="pointer-events-none absolute bottom-full right-0 mb-3 hidden h-10 items-center sm:flex">
        <IndicateurEnregistrement etat={etat} />
      </div>
    </div>
  );
}
