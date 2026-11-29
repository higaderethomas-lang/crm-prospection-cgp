/**
 * Déclaration des agréments du cabinet (`PUT /cabinets/{id}/agrements`). Le
 * corps est COMPLET : le serveur remplace tout.
 *
 * Section « Catégorie et niveau de conseil » :
 * catégorie a/b/c (L. 521-2 II du code des assurances), niveau de conseil
 * 1/2/3 (L. 521-4 et L. 522-5). Le refus local reprend celui du serveur
 * (`cadre_conseil.controler_cadre`) : a/b + 3 exclu, c + 1 incohérent,
 * évaluation périodique seulement aux niveaux 2 et 3, mandataire d'intermédiaire
 * (MIA) verrouillé sur le cadre de son courtier mandant. Les champs nuls sont
 * PROPOSÉS d'après le cadre par défaut servi par le serveur
 * (`cadre_par_defaut`), jamais écrits sans « Enregistrer ».
 *
 * Deux agréments seulement, COA et carte T : ni CIF ni IOBSP dans ce
 * périmètre. Le courtier mandant d'un MIA n'est connu que si le serveur le
 * sert (`mandant`, nul sinon).
 */
import { useState } from "react";
import { Loader2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import {
  cleConformiteCabinet, declarerAgrements,
  type CategorieOriasAssurance, type CorpsAgrements,
  type EvaluationCabinet,
} from "@/lib/api-conformite-cabinet";
import { ApiError } from "@/lib/api-core";

type Categorie = "a" | "b" | "c";
type Niveau = 1 | 2 | 3;

const PROPOSE = "Proposé par défaut, modifiable";

const ASSURANCE: Array<[CategorieOriasAssurance, string]> = [
  ["coa", "Courtier COA"], ["ma", "Mandataire MA"], ["mia", "Mandataire d'intermédiaire MIA"],
];
const AIDE_CARTE_T =
  "Carte T détenue par son titulaire : vous fournissez l'attestation d'habilitation et la formation immobilière.";
const ASSOCIATIONS: Array<[string, string]> = [
  ["cncgp", "CNCGP"], ["anacofi", "ANACOFI"], ["cncef", "CNCEF"],
  ["compagnie_cgp_cif", "La Compagnie des CGP-CIF"], ["endya", "Endya"],
  ["planete_csca", "Planète CSCA"], ["autre", "Autre"],
];

/** Phrases d'aide sur les catégories et niveaux de conseil (code des assurances). */
const AIDE_CATEGORIE: Record<Categorie, string> = {
  a: "Vous travaillez exclusivement avec un ou plusieurs assureurs (contrat d'exclusivité).",
  b: "Pas d'exclusivité ; votre analyse ne porte pas sur un nombre suffisant de contrats du marché.",
  c: "Pas d'exclusivité ; vous fondez votre recommandation sur une analyse impartiale d'un nombre suffisant de contrats.",
};
const AIDE_NIVEAU: Record<Niveau, string> = {
  1: "Conseil de base : le contrat proposé est cohérent avec les exigences et besoins.",
  2: "Recommandation personnalisée : parmi plusieurs solutions cohérentes, celle retenue est la plus adaptée.",
  3: "Niveau 2 + analyse d'un nombre suffisant de contrats de producteurs différents (catégorie c seulement).",
};

/** Miroir de `RAISONS_COMBINAISON` (cadre_conseil.py). */
function refusCombinaison(categorie: Categorie, niveau: Niveau): string | null {
  if (niveau === 3 && categorie !== "c") return "Le niveau de conseil 3 est réservé à la catégorie c.";
  if (categorie === "c" && niveau === 1) {
    return "La catégorie c (analyse impartiale) suppose une recommandation personnalisée : niveau de conseil 2 ou 3.";
  }
  return null;
}

type Valeurs = Pick<EvaluationCabinet, "cabinet" | "cadre_par_defaut" | "mandant">;

function Mention() {
  return <span className="ml-2 text-xs text-muted-foreground">{PROPOSE}</span>;
}

function Contenu({ cabinetId, valeurs, onFermer }: {
  cabinetId: string; valeurs: Valeurs; onFermer: () => void;
}) {
  const client = useQueryClient();
  const { cabinet: cab, cadre_par_defaut: cadre, mandant } = valeurs;
  const [coa, setCoa] = useState(cab.agrement_coa);
  const [carteT, setCarteT] = useState(cab.agrement_carte_t);
  const [catAssurance, setCatAssurance] = useState<CategorieOriasAssurance | null>(
    cab.categorie_orias_assurance ?? cadre.categorie_orias_assurance,
  );
  const [catAssurancePropose, setCatAssurancePropose] = useState(cab.categorie_orias_assurance === null);
  const [association, setAssociation] = useState(cab.association ?? "");
  const [encaisse, setEncaisse] = useState(cab.encaisse_des_fonds);
  // Les champs nuls sont proposés d'après le cadre par défaut, et le disent tant
  // que le CGP n'y a pas touché.
  // MIA déjà enregistré : les champs verrouillés repartent du cadre du mandant,
  // sinon le CGP reste coincé devant un 422 qu'il ne peut pas corriger.
  const miaOuvert = cab.agrement_coa && cab.categorie_orias_assurance === "mia";
  const [categorie, setCategorie] = useState<Categorie>(
    miaOuvert ? cadre.categorie_courtier : (cab.categorie_courtier ?? cadre.categorie_courtier),
  );
  const [categoriePropose, setCategoriePropose] = useState(!miaOuvert && cab.categorie_courtier === null);
  const [niveau, setNiveau] = useState<Niveau>(
    miaOuvert ? cadre.niveau_conseil : (cab.niveau_conseil ?? cadre.niveau_conseil),
  );
  const [niveauPropose, setNiveauPropose] = useState(!miaOuvert && cab.niveau_conseil === null);
  const [evaluation, setEvaluation] = useState(cab.evaluation_periodique_souscrite && !miaOuvert);
  const [assureurs, setAssureurs] = useState<string[]>(cab.assureurs_plus_33_pct);
  const [nouvelAssureur, setNouvelAssureur] = useState("");
  const [occupe, setOccupe] = useState(false);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const { compteRendu, refus, effacer } = useCompteRendu();

  const mia = coa && catAssurance === "mia";
  const refusLocal = coa ? refusCombinaison(categorie, niveau) : null;
  const manque = coa && !catAssurance;
  const invalide = manque || refusLocal !== null;

  function choisirCatAssurance(code: CategorieOriasAssurance | null) {
    setCatAssurance(code);
    setCatAssurancePropose(false);
    if (code === "mia") {
      // Un mandataire d'intermédiaire reprend le cadre de son courtier mandant.
      setCategorie(cadre.categorie_courtier);
      setNiveau(cadre.niveau_conseil);
      setCategoriePropose(false);
      setNiveauPropose(false);
      setEvaluation(false);
    }
  }
  function choisirNiveau(n: Niveau) {
    setNiveau(n);
    setNiveauPropose(false);
    if (n === 1) setEvaluation(false);
  }
  function ajouterAssureur() {
    const nom = nouvelAssureur.trim();
    if (nom && !assureurs.includes(nom)) setAssureurs([...assureurs, nom]);
    setNouvelAssureur("");
  }

  async function enregistrer() {
    // Sans COA, la fiche garde ce que le DER y lit déjà (le serveur remplace
    // tout) : seule la catégorie ORIAS d'assurance retombe à null.
    const corps: CorpsAgrements = {
      agrement_coa: coa, agrement_carte_t: carteT,
      categorie_orias_assurance: coa ? catAssurance : null,
      association: association || null,
      encaisse_des_fonds: encaisse,
      categorie_courtier: coa ? categorie : cab.categorie_courtier,
      niveau_conseil: coa ? niveau : cab.niveau_conseil,
      evaluation_periodique_souscrite: coa ? evaluation : cab.evaluation_periodique_souscrite,
      assureurs_plus_33_pct: coa ? (categorie === "c" ? assureurs : []) : cab.assureurs_plus_33_pct,
    };
    setOccupe(true);
    effacer();
    setErreurs({});
    try {
      await declarerAgrements(cabinetId, corps);
      await client.invalidateQueries({ queryKey: cleConformiteCabinet(cabinetId) });
      onFermer();
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) {
        const connus = ["categorie_orias_assurance", "categorie_courtier", "niveau_conseil", "evaluation_periodique_souscrite"];
        const entrees = Object.entries(e.details ?? {}).map(([k, v]) => [k.replace(/^body\./, ""), v] as const);
        const parChamp = Object.fromEntries(entrees.filter(([k]) => connus.includes(k)));
        setErreurs(parChamp);
        // Un 422 sans détail reconnu dit quand même pourquoi, par sa phrase.
        if (Object.keys(parChamp).length === 0 || Object.keys(parChamp).length < entrees.length) {
          refus(e, "Impossible d'enregistrer les agréments.");
        }
        return;
      }
      refus(e, "Impossible d'enregistrer les agréments.");
    } finally {
      setOccupe(false);
    }
  }

  /* `role="alert"` : le refus d'un champ
     arrive après « Enregistrer », loin du bouton ; il s'annonce. */
  const Erreur = ({ cle }: { cle: string }) =>
    erreurs[cle] ? <p role="alert" className="typo-erreur-champ">{erreurs[cle]}</p> : null;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Déclarer vos agréments</DialogTitle>
        <DialogDescription className="sr-only">
          Votre checklist de conformité se compose d'après les agréments déclarés.
        </DialogDescription>
      </DialogHeader>

      <div className="space-y-5">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Agréments détenus</legend>
          <div className="grid grid-cols-2 gap-2">
            {([
              ["COA", coa, setCoa], ["Carte T", carteT, setCarteT],
            ] as const).map(([nom, coche, poser]) => (
              <label key={nom} className="flex items-center gap-2 text-sm">
                <input className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={coche} onChange={(e) => poser(e.target.checked)} />
                {nom}
              </label>
            ))}
          </div>
          {carteT && <p className="text-xs text-muted-foreground">{AIDE_CARTE_T}</p>}
        </fieldset>

        {coa && (
          <fieldset className="space-y-1.5">
            <legend className="text-sm font-medium">
              Catégorie ORIAS (assurance){catAssurancePropose && catAssurance && <Mention />}
            </legend>
            {ASSURANCE.map(([code, nom]) => (
              <label key={code} className="flex items-center gap-2 text-sm">
                <input
                  className="h-4 w-4 shrink-0 accent-primary" type="radio" name="cat-assurance" checked={catAssurance === code}
                  onChange={() => choisirCatAssurance(code)}
                />
                {nom}
              </label>
            ))}
            {catAssurance && (
              <Button type="button" size="sm" variant="ghost" onClick={() => choisirCatAssurance(null)}>
                Effacer la catégorie
              </Button>
            )}
            <Erreur cle="categorie_orias_assurance" />
            {/* Pourquoi « Enregistrer » est grisé : le bouton se désactivait sans dire ce qui manquait. */}
            {manque && (
              <p className="text-xs text-muted-foreground">
                Choisissez la catégorie ORIAS assurance pour enregistrer.
              </p>
            )}
          </fieldset>
        )}

        <div className="space-y-1">
          <Label htmlFor="association-pro">Association professionnelle</Label>
          <select
            id="association-pro"
            className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
            value={association}
            onChange={(e) => setAssociation(e.target.value)}
          >
            <option value="">Non renseignée</option>
            {association && !ASSOCIATIONS.some(([c]) => c === association) && (
              <option value={association}>{association}</option>
            )}
            {ASSOCIATIONS.map(([code, nom]) => <option key={code} value={code}>{nom}</option>)}
          </select>
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={encaisse} onChange={(e) => setEncaisse(e.target.checked)} />
          Le cabinet encaisse des fonds
        </label>

        {coa && (
          <section aria-label="Catégorie et niveau de conseil" className="space-y-4 rounded-lg border p-3">
            <h3 className="typo-section-title">Catégorie et niveau de conseil</h3>
            <p className="text-sm text-muted-foreground">
              Statut :{" "}
              {mia ? (mandant ? `Mandataire d'intermédiaire de ${mandant.nom}` : "Mandataire d'intermédiaire") : "Courtier en propre"}
            </p>
            {mia && (
              <p className="text-xs text-muted-foreground">
                Un mandataire d'intermédiaire reprend la catégorie et le niveau de conseil de son courtier mandant{mandant ? ` (${mandant.nom})` : ""}.
              </p>
            )}

            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">
                Catégorie de courtier{categoriePropose && <Mention />}
              </legend>
              {(["a", "b", "c"] as const).map((c) => (
                <div key={c}>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      className="h-4 w-4 shrink-0 accent-primary" type="radio" name="categorie-courtier" checked={categorie === c} disabled={mia}
                      aria-describedby={`aide-cat-${c}`}
                      onChange={() => { setCategorie(c); setCategoriePropose(false); }}
                    />
                    {`Catégorie ${c}`}
                  </label>
                  <p id={`aide-cat-${c}`} className="ml-6 text-xs text-muted-foreground">{AIDE_CATEGORIE[c]}</p>
                </div>
              ))}
              <Erreur cle="categorie_courtier" />
            </fieldset>

            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">
                Niveau de conseil{niveauPropose && <Mention />}
              </legend>
              {([1, 2, 3] as const).map((n) => (
                <div key={n}>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      className="h-4 w-4 shrink-0 accent-primary" type="radio" name="niveau-conseil" checked={niveau === n} disabled={mia}
                      aria-describedby={`aide-niv-${n}`}
                      onChange={() => choisirNiveau(n)}
                    />
                    {`Niveau de conseil ${n}`}
                  </label>
                  <p id={`aide-niv-${n}`} className="ml-6 text-xs text-muted-foreground">{AIDE_NIVEAU[n]}</p>
                </div>
              ))}
              {refusLocal && <p role="alert" className="typo-erreur-champ">{refusLocal}</p>}
              <Erreur cle="niveau_conseil" />
            </fieldset>

            <div className="space-y-1">
              <label className="flex items-center gap-2 text-sm">
                <input
                  className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={evaluation} disabled={niveau === 1}
                  onChange={(e) => setEvaluation(e.target.checked)}
                />
                Service d'évaluation périodique souscrit
              </label>
              {niveau === 1 && (
                <p className="ml-6 text-xs text-muted-foreground">
                  Proposé aux niveaux de conseil 2 et 3 seulement.
                </p>
              )}
              <Erreur cle="evaluation_periodique_souscrite" />
            </div>

            {categorie === "c" && (
              <div className="space-y-2">
                <Label htmlFor="assureur-33">Assureur à plus de 33 %</Label>
                <div className="flex gap-2">
                  <Input
                    id="assureur-33" value={nouvelAssureur}
                    onChange={(e) => setNouvelAssureur(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); ajouterAssureur(); } }}
                  />
                  <Button type="button" variant="outline" onClick={ajouterAssureur}>Ajouter</Button>
                </div>
                <ul className="flex flex-wrap gap-2">
                  {assureurs.map((nom) => (
                    <li key={nom} className="marque-badge marque-badge-neutre inline-flex items-center gap-1">
                      <span>{nom}</span>
                      <button
                        type="button" aria-label={`Retirer ${nom}`}
                        onClick={() => setAssureurs(assureurs.filter((a) => a !== nom))}
                      >
                        x
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        <CompteRendu valeur={compteRendu} />
      </div>

      <DialogFooter>
        <Button variant="outline" disabled={occupe} onClick={onFermer}>Annuler</Button>
        <Button disabled={invalide || occupe} onClick={() => void enregistrer()}>
          {occupe && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" aria-hidden="true" />}
          Enregistrer
        </Button>
      </DialogFooter>
    </>
  );
}

export default function DeclarationAgrements({ cabinetId, valeurs, ouvert, onFermer }: {
  cabinetId: string;
  valeurs: Valeurs;
  ouvert: boolean;
  onFermer: () => void;
}) {
  return (
    <Dialog open={ouvert} onOpenChange={(o) => { if (!o) onFermer(); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        {ouvert && <Contenu cabinetId={cabinetId} valeurs={valeurs} onFermer={onFermer} />}
      </DialogContent>
    </Dialog>
  );
}
