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
 * Trois statuts : CIF, COA et carte T (pas d'IOBSP). Au moins CIF ou COA.
 * Le CIF coché demande son association agréée AMF (cinq valeurs), le numéro
 * d'adhérent et la nature du conseil (indépendant ou non) ; un CIF sans COA
 * ne reçoit pas de fonds de ses clients, « encaisse des fonds » se décoche et
 * se grise. CIF et COA : l'encaissement reste possible au titre de
 * l'assurance (garantie financière).
 * Ce sont des statuts : seul le titulaire (ou l'admin groupe) les déclare, le
 * serveur refuse les autres (403). Les modifier fait passer les DER et
 * lettres de mission déjà signés « à mettre à jour ». Le courtier mandant
 * d'un MIA n'est connu que si le serveur le sert (`mandant`, nul sinon).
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
import Avertissement from "@/components/commun/Avertissement";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import {
  cleConformiteCabinet, declarerAgrements,
  type AssociationCif, type CategorieOriasAssurance, type CorpsAgrements,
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
/** Les associations CIF agréées par l'AMF (`AssociationCifEnum`). */
const ASSOCIATIONS_CIF: Array<[AssociationCif, string]> = [
  ["cncef", "CNCEF"], ["cncgp", "CNCGP"], ["anacofi", "ANACOFI"],
  ["compagnie_cgp_cif", "La Compagnie des CGP-CIF"], ["autre", "Autre"],
];
const RAPPEL_STATUTS =
  "Modifier vos statuts fait passer les DER et lettres de mission déjà signés « à mettre à jour » : vous les referez signer en revoyant vos clients.";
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
  const [cif, setCif] = useState(cab.agrement_cif ?? false);
  const [associationCif, setAssociationCif] = useState<AssociationCif | "">(cab.association_cif ?? "");
  const [numeroCif, setNumeroCif] = useState(cab.numero_adherent_cif ?? "");
  const [independant, setIndependant] = useState<boolean | null>(cab.conseil_cif_independant ?? null);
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
  // Même règle que le serveur (`fiche_cabinet.refus_statut`) : seul un CIF
  // sans COA ne peut pas encaisser de fonds.
  const sansFonds = cif && !coa;
  const refusLocal = coa ? refusCombinaison(categorie, niveau) : null;
  const manque = coa && !catAssurance;
  const sansStatut = !cif && !coa;
  const manqueCif = cif && (!associationCif || independant === null);
  const invalide = manque || refusLocal !== null || sansStatut || manqueCif;

  // Un CIF sans COA ne reçoit pas de fonds de ses clients : la case se
  // décoche quand la combinaison y mène. CIF et COA, elle reste telle quelle.
  function choisirCif(coche: boolean) {
    setCif(coche);
    if (coche && !coa) setEncaisse(false);
  }
  function choisirCoa(coche: boolean) {
    setCoa(coche);
    if (!coche && cif) setEncaisse(false);
  }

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
    // Sans CIF, les champs CIF restent ceux de la fiche (le serveur remplace
    // tout) : décocher n'efface pas l'association déjà déclarée.
    const corps: CorpsAgrements = {
      agrement_cif: cif,
      association_cif: cif ? (associationCif || null) : (cab.association_cif ?? null),
      numero_adherent_cif: cif ? (numeroCif.trim() || null) : (cab.numero_adherent_cif ?? null),
      conseil_cif_independant: cif ? independant : (cab.conseil_cif_independant ?? null),
      agrement_coa: coa, agrement_carte_t: carteT,
      categorie_orias_assurance: coa ? catAssurance : null,
      association: association || null,
      encaisse_des_fonds: sansFonds ? false : encaisse,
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
        const connus = [
          "agrement_cif", "association_cif", "conseil_cif_independant", "encaisse_des_fonds",
          "categorie_orias_assurance", "categorie_courtier", "niveau_conseil", "evaluation_periodique_souscrite",
        ];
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
          <div className="grid grid-cols-3 gap-2">
            {([
              ["CIF", cif, choisirCif], ["COA", coa, choisirCoa], ["Carte T", carteT, setCarteT],
            ] as const).map(([nom, coche, poser]) => (
              <label key={nom} className="flex items-center gap-2 text-sm">
                <input className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={coche} onChange={(e) => poser(e.target.checked)} />
                {nom}
              </label>
            ))}
          </div>
          {carteT && <p className="text-xs text-muted-foreground">{AIDE_CARTE_T}</p>}
          <Erreur cle="agrement_cif" />
          {sansStatut && (
            <p className="text-xs text-muted-foreground">Cochez au moins CIF ou COA pour enregistrer.</p>
          )}
        </fieldset>

        {cif && (
          <section aria-label="Conseiller en investissements financiers" className="space-y-3 rounded-lg border p-3">
            <h3 className="typo-section-title">Conseiller en investissements financiers</h3>
            <div className="space-y-1">
              <Label htmlFor="association-cif">Association CIF</Label>
              <select
                id="association-cif"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                value={associationCif}
                onChange={(e) => setAssociationCif(e.target.value as AssociationCif | "")}
              >
                <option value="">Non renseignée</option>
                {ASSOCIATIONS_CIF.map(([code, nom]) => <option key={code} value={code}>{nom}</option>)}
              </select>
              <Erreur cle="association_cif" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="numero-adherent-cif">Numéro d'adhérent CIF</Label>
              <Input id="numero-adherent-cif" value={numeroCif} onChange={(e) => setNumeroCif(e.target.value)} />
            </div>
            <fieldset className="space-y-1.5">
              <legend className="text-sm font-medium">Nature du conseil</legend>
              {([[true, "Conseil indépendant"], [false, "Conseil non indépendant"]] as const).map(([valeur, nom]) => (
                <label key={nom} className="flex items-center gap-2 text-sm">
                  <input
                    className="h-4 w-4 shrink-0 accent-primary" type="radio" name="conseil-cif"
                    checked={independant === valeur} onChange={() => setIndependant(valeur)}
                  />
                  {nom}
                </label>
              ))}
              <Erreur cle="conseil_cif_independant" />
            </fieldset>
            {manqueCif && (
              <p className="text-xs text-muted-foreground">
                Choisissez l'association CIF et la nature du conseil pour enregistrer.
              </p>
            )}
          </section>
        )}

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

        <div className="space-y-1">
          <label className="flex items-center gap-2 text-sm">
            <input
              className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={encaisse && !sansFonds} disabled={sansFonds}
              onChange={(e) => setEncaisse(e.target.checked)}
            />
            Le cabinet encaisse des fonds
          </label>
          {sansFonds && (
            <p className="ml-6 text-xs text-muted-foreground">Un CIF sans agrément COA ne reçoit pas de fonds de ses clients.</p>
          )}
          <Erreur cle="encaisse_des_fonds" />
        </div>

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

        {/* Re-déclarer change des statuts : les documents déjà signés le
            disent ensuite (« À mettre à jour »), sans rien bloquer. */}
        {cab.agrements_declares_le !== null && (
          <Avertissement>{RAPPEL_STATUTS}</Avertissement>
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
