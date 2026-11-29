/**
 * LES AGA ET LES BSPCE, au patrimoine personnel : un salarié doit pouvoir en
 * saisir, sans que les titres viennent d'une société rattachée. Une ligne dit le type de titre, la
 * société émettrice (n'importe laquelle, en clair), le nombre de titres et la
 * valeur estimée, qui compte au patrimoine comme les autres titres.
 *
 * Un Dirigeant ou un TNS peut aussi les rattacher à SA société : le menu
 * propose alors les sociétés du foyer (`societesPropres`), et la ligne garde
 * leur `id` ; son nom se lit à jour sur la société.
 *
 * L'AJOUT SE FAIT EN TÊTE DE CARTE : « Ajouter » en haut à droite, comme
 * les blocs de placements. Pas de bouton sous les lignes.
 *
 * Une ligne de résumé par titre (type, société
 * émettrice en petit, détenteur retenu, valeur en gras), le détail dans une
 * fenêtre ; « Dupliquer » et la corbeille, avec confirmation.
 *
 * Une note par titre ; « Enregistrer » actif une fois le type et la
 * valorisation saisis.
 *
 * « Ajouter » ouvre la fenêtre, le type (AGA, BSPCE, Autre) se choisit
 * dedans, comme dans tous les autres blocs ; le détenteur proposé suit la
 * règle commune (`detenteurParDefaut`), donné par l'appelant ; « Valorisation
 * à date », comme les autres actifs.
 */
import type { ReactNode } from "react";
import { Plus } from "lucide-react";

import ChampMontant from "@/components/commun/ChampMontant";
import { ChampDetenteur } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { Champ, RangeeSouple } from "@/components/societe/champs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { euros, montantEnNombre } from "@/lib/formats";
import { memeSaisie } from "@/lib/saisie-actif";
import {
  TYPES_TITRE_ATTRIBUE, type TitreAttribue, type TypeTitreAttribue,
} from "@/pages/FicheClient";

/** La valeur du menu pour une société hors du foyer. */
const AUTRE_SOCIETE = "autre";

/** Un titre neuf : le type vide, choisi dans la fenêtre. */
export function titreVierge(attribution: TitreAttribue["attribution"]): TitreAttribue {
  return {
    id: crypto.randomUUID(), type: "", societe: "", nombre: "", valeur: "", attribution,
  };
}

/** « Ajouter » de l'en-tête de la carte : le même bouton que les blocs de placements. */
export function AjouterTitreAttribue({ onAjouter }: { onAjouter: () => void }) {
  return (
    <Button type="button" size="sm" variant="outline" className="h-7 text-xs" aria-label="Ajouter à Titres de sociétés" onClick={onAjouter} data-ajouter>
      <Plus className="h-3.5 w-3.5 mr-1" />Ajouter
    </Button>
  );
}

export function LignesTitresAttribues({
  titres, societesPropres, onChange, detenteur, etiquette, classeLigne, ouvert, surOuvrir, surFermer, lectureSeule = false,
}: {
  titres: TitreAttribue[];
  /** Les sociétés du foyer, offertes à un Dirigeant ou un TNS ; `null` sinon. */
  societesPropres: { id: string; nom: string }[] | null;
  onChange: (titres: TitreAttribue[]) => void;
  /** À qui est le titre, en étiquettes, dans la fenêtre. */
  detenteur?: (rang: number, titre: TitreAttribue) => ReactNode;
  /** L'étiquette du détenteur retenu, sur la ligne de résumé. */
  etiquette?: (titre: TitreAttribue) => ReactNode;
  /** La lentille de lecture (« Mettre en avant »). */
  classeLigne?: (titre: TitreAttribue) => string;
  /** Le titre dont la fenêtre est ouverte, par son identifiant (`avant` : un titre
   *  existant tel qu'à l'ouverture, que « Annuler » lui rend). */
  ouvert: { id: string; neuf: boolean; avant?: TitreAttribue } | null;
  surOuvrir: (ouvert: { id: string; neuf: boolean; avant?: TitreAttribue }) => void;
  surFermer: () => void;
  lectureSeule?: boolean;
}) {
  const poser = (rang: number, corrige: Partial<TitreAttribue>) =>
    onChange(titres.map((t, i) => (i === rang ? { ...t, ...corrige } : t)));
  const retirer = (rang: number) => onChange(titres.filter((_, i) => i !== rang));
  const propres = societesPropres ?? [];
  /* Sans titre, rien : un conteneur vide décalerait le bas de la carte. */
  if (titres.length === 0) return null;
  const rangOuvert = ouvert ? titres.findIndex((t) => t.id === ouvert.id) : -1;
  const nomDe = (titre: TitreAttribue) => [titre.type, titre.societe.trim()].filter(Boolean).join(" ");
  const idLigne = (titre: TitreAttribue) => `titre-${titre.id}`;

  const fenetre = (rang: number, neuf: boolean) => {
    const titre = titres[rang];
    const numero = rang + 1;
    const propre = propres.find((s) => s.id === titre.societeId);
    const choixDuDetenteur = detenteur?.(rang, titre);
    // Comme un placement : un titre neuf part sur « Annuler », ou s'il est resté vide.
    const vide = titre.societe.trim() === "" && !titre.societeId && titre.nombre.trim() === "" && titre.valeur.trim() === "";
    const avant = ouvert?.avant;
    const fermer = (raison: "enregistrer" | "annuler") => {
      surFermer();
      if (neuf && (raison === "annuler" || vide)) retirer(rang);
      else if (!neuf && raison === "annuler" && avant && titre !== avant) onChange(titres.map((t, i) => (i === rang ? avant : t)));
    };
    return (
      <FenetreActif
        titre={neuf ? "Ajouter : Titres de sociétés" : `Titres de sociétés : ${nomDe(titre)}`}
        idLigne={idLigne(titre)} neuf={neuf} lectureSeule={lectureSeule}
        surFermer={fermer} surSupprimer={() => { surFermer(); retirer(rang); }}
        manquants={{ type: !titre.type, montant: titre.valeur.trim() === "" }}
        aPerdre={neuf ? !vide || (titre.note ?? "").trim() !== "" : avant !== undefined && !memeSaisie(titre, avant)}
        note={{ valeur: titre.note ?? "", surMaj: (v) => poser(rang, { note: v }) }}
      >
        <RangeeSouple>
          {/* Type, montant, détenteur, puis la société et le nombre. */}
          <Champ label="Type">
            <Select value={titre.type} onValueChange={(v) => poser(rang, { type: v as TypeTitreAttribue })}>
              <SelectTrigger className="h-9 text-sm" aria-label={`Type du titre ${numero}`}><SelectValue /></SelectTrigger>
              <SelectContent>
                {TYPES_TITRE_ATTRIBUE.map((type) => <SelectItem key={type} value={type}>{type}</SelectItem>)}
              </SelectContent>
            </Select>
          </Champ>
          <Champ label="Valorisation à date">
            <ChampMontant
              value={titre.valeur} aria-label={`Valorisation à date du titre ${numero}`} className="h-9" unite="€"
              onChange={(montant) => poser(rang, { valeur: montant })}
            />
          </Champ>
          {choixDuDetenteur && <ChampDetenteur>{choixDuDetenteur}</ChampDetenteur>}
          {propres.length > 0 && (
            <Champ label="Société">
              <Select
                value={propre ? propre.id : AUTRE_SOCIETE}
                onValueChange={(v) => {
                  const choisie = propres.find((s) => s.id === v);
                  poser(rang, choisie
                    ? { societeId: choisie.id, societe: choisie.nom }
                    : { societeId: undefined });
                }}
              >
                <SelectTrigger className="h-9 text-sm" aria-label={`Société du titre ${numero}`}><SelectValue /></SelectTrigger>
                <SelectContent>
                  {propres.map((s) => <SelectItem key={s.id} value={s.id}>{s.nom || "Société sans nom"}</SelectItem>)}
                  <SelectItem value={AUTRE_SOCIETE}>Autre société</SelectItem>
                </SelectContent>
              </Select>
            </Champ>
          )}
          {!propre && (
            <Champ label="Société émettrice">
              <Input
                value={titre.societe} aria-label={`Société émettrice du titre ${numero}`} className="h-9"
                onChange={(e) => poser(rang, { societe: e.target.value })}
              />
            </Champ>
          )}
          <Champ label="Nombre de titres">
            <Input
              value={titre.nombre} inputMode="numeric"
              aria-label={`Nombre de titres ${numero}`} className="h-9"
              onChange={(e) => poser(rang, { nombre: e.target.value.replace(/[^\d\s]/g, "") })}
            />
          </Champ>
        </RangeeSouple>
      </FenetreActif>
    );
  };

  return (
    <div className="space-y-2">
      {titres.map((titre, rang) => {
        /* Le titre neuf vit dans sa fenêtre ; sa
           ligne (« Type à choisir », « - ») n'apparaît derrière qu'enregistré. */
        if (ouvert?.neuf && ouvert.id === titre.id) return null;
        const valeur = montantEnNombre(titre.valeur);
        const nombre = titre.nombre.trim();
        return (
          <LigneActif
            key={titre.id} id={idLigne(titre)} nom={nomDe(titre)}
            titre={titre.type || "Type à choisir"}
            sousTitre={[titre.societe.trim(), nombre ? `${nombre} titres` : ""].filter(Boolean).join(" · ") || undefined}
            etiquette={etiquette?.(titre)}
            montant={valeur > 0 ? euros(valeur) : <span className="font-normal text-muted-foreground">-</span>}
            note={titre.note}
            classe={classeLigne?.(titre) ?? ""}
            surOuvrir={() => surOuvrir({ id: titre.id, neuf: false, avant: titre })}
            surDupliquer={() => {
              // La note est celle du titre copié ; la copie part sans.
              const copie = { ...titre, id: crypto.randomUUID(), note: undefined };
              onChange([...titres.slice(0, rang + 1), copie, ...titres.slice(rang + 1)]);
              surOuvrir({ id: copie.id, neuf: true });
            }}
            surSupprimer={() => retirer(rang)}
          />
        );
      })}
      {rangOuvert >= 0 && fenetre(rangOuvert, ouvert!.neuf)}
    </div>
  );
}
