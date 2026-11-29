/**
 * Dépôt groupé de « Ma conformité » : toutes les pièces d'un coup. Les fichiers partent un par un à
 * `POST .../pieces/rangement` (3 en parallèle au plus, progression « Analyse
 * 4 / 16 ») dans un récapitulatif ouvert dès le dépôt, que chaque résultat
 * rejoint à son retour :
 *   - Rangées : brouillon `lue` créé, destination, valeurs clés, contrôles ;
 *     type et cible modifiables (retrait du brouillon puis `pieces/lecture`
 *     avec le même fichier), « Écarter » retire le brouillon ;
 *   - À ranger à la main : rien n'est stocké, le CGP choisit le type ;
 *   - « Tout ranger » valide chaque brouillon avec ses valeurs lues (corps de
 *     `DialogueDepotPiece`) ; un refus reste « À compléter » et s'ouvre dans
 *     le dialogue de dépôt.
 * Rien n'est validé sans ce clic (règle : aucune valeur lue ne s'écrit sans
 * la validation du CGP). Fermer sans ranger retire les brouillons, après une
 * confirmation dans le dialogue.
 */
import { useEffect, useRef, useState, type DragEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FolderUp, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { OrbeAttente } from "@/components/commun/OrbeAttente";
import DialogueDepotPiece from "@/components/conformite-cabinet/DialogueDepotPiece";
import { champsDe, corpsDepuisLues } from "@/lib/champs-pieces-cabinet";
import {
  LIGNES_DECLARATION, LIGNES_SANS_GESTE,
  abandonnerLecture, cleConformiteCabinet, lirePiece, rangerPiece, validerPiece,
  type EvaluationCabinet, type LecturePiece,
} from "@/lib/api-conformite-cabinet";
import { messageErreur } from "@/lib/erreurs";

/** Miroir de `mappage.PIECES` : pièces portées par une personne, par un partenaire. */
const PAR_PERSONNE = new Set(["formation", "attestation_habilitation", "casier_judiciaire"]);
const PAR_PARTENAIRE = new Set(["conventions_partenaires"]);
const PARALLELE = 3;
const ACCEPTE = "application/pdf,image/jpeg,image/png";

type Etat = "range" | "a_ranger" | "a_completer";

interface Element {
  cle: string;
  fichier: File;
  etat: Etat;
  code: string | null;
  utilisateurId: string | null;
  assureurId: string | null;
  certitude: "sure" | "a_confirmer";
  motif: string | null;
  /** Le brouillon `lue` créé au serveur, s'il existe. */
  lecture: LecturePiece | null;
  occupe?: boolean;
}

interface Choix { code: string | null; utilisateurId: string | null; assureurId: string | null }

type Options = Array<[string, string]>;

/** Types, personnes et partenaires proposés, lus dans l'évaluation : les
 *  lignes de pièce (la formation par agrément se dépose comme `formation`),
 *  les personnes et assureurs de leur détail. */
function optionsDe(evaluation: EvaluationCabinet) {
  const pieces = new Map<string, string>();
  const personnes = new Map<string, string>();
  const partenaires = new Map<string, string>();
  for (const ligne of evaluation.blocs.flatMap((b) => b.lignes)) {
    if (LIGNES_DECLARATION.has(ligne.code) || LIGNES_SANS_GESTE.has(ligne.code)) continue;
    if (ligne.code.startsWith("formation_")) pieces.set("formation", "Attestation de formation");
    else pieces.set(ligne.code, ligne.libelle);
    for (const d of ligne.detail) {
      if (d.utilisateur_id) personnes.set(d.utilisateur_id, d.libelle);
      if (d.assureur_id) partenaires.set(d.assureur_id, d.libelle);
    }
  }
  return { pieces, personnes, partenaires };
}

const complet = (c: Choix): c is Choix & { code: string } =>
  !!c.code
  && (!PAR_PERSONNE.has(c.code) || !!c.utilisateurId)
  && (!PAR_PARTENAIRE.has(c.code) || !!c.assureurId);

function valeurLisible(v: unknown): string | null {
  if (v === null || v === undefined || v === "") return null;
  if (Array.isArray(v)) return v.length ? v.join(", ") : null;
  if (typeof v === "boolean") return v ? "Oui" : "Non";
  return String(v);
}

/** Les trois premières valeurs lues, avec le libellé du champ de relecture. */
function valeursCles(code: string, lues: Record<string, unknown>): string[] {
  return champsDe(code)
    .map((c) => [c.libelle, valeurLisible(lues[c.cle])] as const)
    .filter(([, v]) => v !== null)
    .slice(0, 3)
    .map(([l, v]) => `${l} : ${v}`);
}

const pluriel = (n: number, un: string, plusieurs: string) => `${n} ${n > 1 ? plusieurs : un}`;

/** Retrait sans se plaindre : un brouillon `lue` n'a aucun effet sur l'évaluation. */
function retirer(cabinetId: string, pieceId: string): Promise<void> {
  return Promise.resolve(abandonnerLecture(cabinetId, pieceId)).catch(() => undefined);
}

function Selecteurs({ element, options, onChoix }: {
  element: Element;
  options: ReturnType<typeof optionsDe>;
  onChoix: (c: Choix) => void;
}) {
  const nom = element.fichier.name;
  const choix: Choix = { code: element.code, utilisateurId: element.utilisateurId, assureurId: element.assureurId };
  const classe = "h-9 rounded-md border border-input bg-background px-2 text-sm";
  const liste = (o: Map<string, string>): Options => [...o.entries()];
  return (
    <div className="flex flex-wrap gap-2">
      <select
        aria-label={`Type de ${nom}`}
        className={classe}
        disabled={element.occupe}
        value={element.code ?? ""}
        onChange={(e) => onChoix({ code: e.target.value || null, utilisateurId: null, assureurId: null })}
      >
        <option value="">Choisir le type</option>
        {liste(options.pieces).map(([code, libelle]) => <option key={code} value={code}>{libelle}</option>)}
      </select>
      {element.code && PAR_PERSONNE.has(element.code) && (
        <select
          aria-label={`Personne de ${nom}`}
          className={classe}
          disabled={element.occupe}
          value={element.utilisateurId ?? ""}
          onChange={(e) => onChoix({ ...choix, utilisateurId: e.target.value || null })}
        >
          <option value="">Choisir la personne</option>
          {liste(options.personnes).map(([id, libelle]) => <option key={id} value={id}>{libelle}</option>)}
        </select>
      )}
      {element.code && PAR_PARTENAIRE.has(element.code) && (
        <select
          aria-label={`Partenaire de ${nom}`}
          className={classe}
          disabled={element.occupe}
          value={element.assureurId ?? ""}
          onChange={(e) => onChoix({ ...choix, assureurId: e.target.value || null })}
        >
          <option value="">Choisir le partenaire</option>
          {liste(options.partenaires).map(([id, libelle]) => <option key={id} value={id}>{libelle}</option>)}
        </select>
      )}
    </div>
  );
}

export default function DepotGroupe({ cabinetId, evaluation }: {
  cabinetId: string;
  evaluation: EvaluationCabinet;
}) {
  const client = useQueryClient();
  const options = optionsDe(evaluation);
  const champ = useRef<HTMLInputElement>(null);
  const [analyse, setAnalyse] = useState<{ fait: number; total: number } | null>(null);
  const [elements, setElements] = useState<Element[]>([]);
  const [ouvert, setOuvert] = useState(false);
  const [rangement, setRangement] = useState(false);
  const [bilan, setBilan] = useState<string | null>(null);
  const [confirmer, setConfirmer] = useState(false);
  const [completer, setCompleter] = useState<Element | null>(null);
  const [refusDepot, setRefusDepot] = useState<string | null>(null);

  // Aucun brouillon orphelin : chaque
  // résultat rejoint la liste dès son retour ; `generation` change à la fermeture et
  // au démontage, et tout brouillon qui revient d'une génération abandonnée (analyse
  // ou reclassement en vol) est retiré à son arrivée.
  const enCours = useRef<Element[]>([]);
  enCours.current = elements;
  const vivant = useRef(true);
  const generation = useRef(0);
  const abandonne = (maGeneration: number) => !vivant.current || generation.current !== maGeneration;
  useEffect(() => {
    vivant.current = true;
    return () => {
      vivant.current = false;
      generation.current += 1;
      for (const e of enCours.current) if (e.lecture) void retirer(cabinetId, e.lecture.piece_id);
    };
  }, [cabinetId]);

  const libellePiece = (code: string | null) => (code ? options.pieces.get(code) ?? code : "");
  const maj = (cle: string, sur: Partial<Element>) =>
    setElements((liste) => liste.map((e) => (e.cle === cle ? { ...e, ...sur } : e)));

  async function analyserUn(fichier: File, i: number): Promise<Element> {
    const base = { cle: `${Date.now()}-${i}-${fichier.name}`, fichier };
    try {
      const r = await rangerPiece(cabinetId, fichier);
      const range = r.statut === "range" && r.piece_id !== null;
      return {
        ...base,
        etat: range ? "range" : "a_ranger",
        code: r.code,
        utilisateurId: r.utilisateur_id,
        assureurId: r.assureur_id,
        certitude: r.certitude,
        motif: r.motif,
        lecture: range && r.code && r.mode
          ? { piece_id: r.piece_id as string, code: r.code, mode: r.mode, valeurs_lues: r.valeurs_lues, controles: r.controles }
          : null,
      };
    } catch (e) {
      return {
        ...base, etat: "a_ranger", code: null, utilisateurId: null, assureurId: null,
        certitude: "a_confirmer", motif: messageErreur(e, "Analyse impossible."), lecture: null,
      };
    }
  }

  async function analyser(liste: FileList | null) {
    const fichiers = Array.from(liste ?? []);
    // Un second dépôt pendant l'analyse ne se perd pas en silence.
    if (analyse) {
      setRefusDepot("Analyse en cours : déposez les fichiers suivants à la fin.");
      return;
    }
    setRefusDepot(null);
    if (!fichiers.length) return;
    const maGeneration = generation.current;
    setBilan(null);
    setAnalyse({ fait: 0, total: fichiers.length });
    setOuvert(true);
    let suivant = 0;
    const ouvrier = async () => {
      while (suivant < fichiers.length && !abandonne(maGeneration)) {
        const i = suivant++;
        const element = await analyserUn(fichiers[i], i);
        if (abandonne(maGeneration)) {
          if (element.lecture) void retirer(cabinetId, element.lecture.piece_id);
          return;
        }
        setElements((avant) => [...avant, element]);
        setAnalyse((a) => (a ? { ...a, fait: a.fait + 1 } : a));
      }
    };
    await Promise.all(Array.from({ length: Math.min(PARALLELE, fichiers.length) }, ouvrier));
    if (!abandonne(maGeneration)) setAnalyse(null);
  }

  /** Nouveau type ou nouvelle cible : le brouillon est retiré, puis relu
   *  avec le même fichier dès que le choix est complet. */
  async function reclasser(element: Element, choix: Choix) {
    const maGeneration = generation.current;
    maj(element.cle, { ...choix, occupe: true });
    if (element.lecture) await retirer(cabinetId, element.lecture.piece_id);
    if (!complet(choix)) {
      maj(element.cle, { etat: "a_ranger", lecture: null, motif: null, occupe: false });
      return;
    }
    try {
      const lecture = await lirePiece(cabinetId, choix.code, element.fichier, {
        utilisateurId: choix.utilisateurId ?? undefined,
        assureurId: choix.assureurId ?? undefined,
      });
      // Récap fermé, composant démonté ou fichier écarté pendant la lecture :
      // le brouillon reçu n'a plus de ligne, il est retiré.
      if (abandonne(maGeneration) || !enCours.current.some((e) => e.cle === element.cle)) {
        void retirer(cabinetId, lecture.piece_id);
        return;
      }
      maj(element.cle, { etat: "range", lecture, certitude: "sure", motif: null, occupe: false });
    } catch (e) {
      maj(element.cle, {
        etat: "a_ranger", lecture: null, occupe: false,
        motif: messageErreur(e, "La lecture de la pièce a échoué."),
      });
    }
  }

  async function ecarter(element: Element) {
    maj(element.cle, { occupe: true });
    if (element.lecture) await retirer(cabinetId, element.lecture.piece_id);
    setElements((liste) => liste.filter((e) => e.cle !== element.cle));
  }

  async function toutRanger() {
    setRangement(true);
    let ranges = 0;
    let refus = 0;
    // Une à une : deux pièces de même clé s'archivent dans l'ordre du dépôt.
    for (const element of elements.filter((e) => e.etat === "range" && e.lecture && e.code)) {
      const lecture = element.lecture as LecturePiece;
      try {
        await validerPiece(cabinetId, lecture.piece_id, corpsDepuisLues(lecture.code, lecture.valeurs_lues));
        ranges += 1;
        setElements((liste) => liste.filter((e) => e.cle !== element.cle));
      } catch (e) {
        refus += 1;
        maj(element.cle, { etat: "a_completer", motif: messageErreur(e, "La validation de la pièce a échoué.") });
      }
    }
    await client.invalidateQueries({ queryKey: cleConformiteCabinet(cabinetId) });
    const aCompleter = elements.filter((e) => e.etat === "a_completer").length + refus;
    setBilan(`${pluriel(ranges, "pièce rangée", "pièces rangées")}, ${aCompleter} à compléter`);
    setRangement(false);
  }

  function fermer() {
    generation.current += 1;
    setAnalyse(null);
    setOuvert(false);
    setConfirmer(false);
    setElements([]);
    setBilan(null);
  }

  function demanderFermeture() {
    if (analyse || elements.some((e) => e.lecture || e.occupe)) setConfirmer(true);
    else fermer();
  }

  async function retirerEtFermer() {
    // La génération est abandonnée d'abord : ce qui revient pendant les retraits se
    // retire de lui-même.
    generation.current += 1;
    setRangement(true);
    const brouillons = enCours.current.filter((e) => e.lecture);
    await Promise.all(brouillons.map((e) => retirer(cabinetId, (e.lecture as LecturePiece).piece_id)));
    setRangement(false);
    fermer();
  }

  function deposer(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    void analyser(e.dataTransfer.files);
  }

  const ranges = elements.filter((e) => e.etat === "range");
  const aRanger = elements.filter((e) => e.etat === "a_ranger");
  const aCompleter = elements.filter((e) => e.etat === "a_completer");

  return (
    <>
      <div
        role="region"
        aria-label="Tout déposer d'un coup"
        className="space-y-2 rounded-lg border border-dashed p-4"
        onDragOver={(e) => e.preventDefault()}
        onDrop={deposer}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <FolderUp className="h-4 w-4 text-accent" aria-hidden="true" />
            <p className="text-sm font-medium text-foreground">Tout déposer d'un coup</p>
          </div>
          <Button size="sm" variant="outline" disabled={!!analyse} onClick={() => champ.current?.click()}>
            Choisir des fichiers
          </Button>
          <input
            ref={champ}
            type="file"
            multiple
            hidden
            aria-label="Fichiers à déposer"
            accept={ACCEPTE}
            onChange={(e) => { void analyser(e.target.files); e.target.value = ""; }}
          />
        </div>
        {refusDepot && <p role="status" className="text-xs text-muted-foreground">{refusDepot}</p>}
      </div>

      <Dialog open={ouvert} onOpenChange={(o) => { if (!o) demanderFermeture(); }}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Récapitulatif du dépôt</DialogTitle>
            {/* Visible et non plus `sr-only` : la promesse vaut pour tous les lecteurs. */}
            <DialogDescription className="text-xs text-muted-foreground">
              Vérifiez le rangement proposé : rien n'est enregistré avant « Tout ranger ».
            </DialogDescription>
          </DialogHeader>

          {confirmer ? (
            <div role="alert" className="space-y-3 rounded-md border p-3">
              <p className="text-sm">
                Fermer sans ranger ? {pluriel(elements.filter((e) => e.lecture).length, "pièce lue sera retirée", "pièces lues seront retirées")}
                {analyse ? ", l'analyse en cours est abandonnée" : ""}.
              </p>
              <div className="flex gap-2">
                <Button size="sm" variant="destructive" disabled={rangement} onClick={() => void retirerEtFermer()}>
                  Retirer et fermer
                </Button>
                <Button size="sm" variant="outline" disabled={rangement} onClick={() => setConfirmer(false)}>
                  Revenir
                </Button>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              {/* L'orbe « working » porte l'attente, la barre porte la
                  progression : le compteur
                  « Analyse 3 / 7 » devient le détail de l'orbe. */}
              {analyse && (
                <div className="space-y-2">
                  <OrbeAttente
                    etat="working"
                    className="py-2"
                    libelle="Analyse des pièces…"
                    detail={`Analyse ${analyse.fait} / ${analyse.total}`}
                  />
                  <div
                    role="progressbar"
                    aria-label="Analyse des pièces"
                    aria-valuemin={0}
                    aria-valuemax={analyse.total}
                    aria-valuenow={analyse.fait}
                    className="h-1 w-full overflow-hidden rounded-full bg-muted"
                  >
                    <div className="h-full rounded-full bg-accent" style={{ width: `${(analyse.fait / analyse.total) * 100}%` }} />
                  </div>
                </div>
              )}
              {bilan && <p role="status" className="text-sm font-medium">{bilan}</p>}

              {ranges.length > 0 && (
                <section aria-label="Rangées" className="space-y-2">
                  <h3 className="typo-section-title">
                    Rangées ({ranges.length})
                  </h3>
                  {ranges.map((e) => {
                    const cible = (e.utilisateurId && options.personnes.get(e.utilisateurId))
                      || (e.assureurId && options.partenaires.get(e.assureurId)) || null;
                    return (
                      <div key={e.cle} data-fichier={e.fichier.name} className="space-y-1.5 rounded-md border p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm">
                            <span className="font-medium">{e.fichier.name}</span>
                            {" → "}
                            {libellePiece(e.code)}{cible ? ` (${cible})` : ""}
                          </p>
                          {e.certitude === "a_confirmer" && (
                            <span className="marque-badge marque-badge-warning">À confirmer</span>
                          )}
                        </div>
                        {e.lecture && valeursCles(e.lecture.code, e.lecture.valeurs_lues).map((v) => (
                          <p key={v} className="text-xs text-muted-foreground">{v}</p>
                        ))}
                        {e.lecture?.controles.map((c, i) => (
                          <p key={`${i}-${c}`} className="typo-erreur-champ">{c}</p>
                        ))}
                        <div className="flex flex-wrap items-center gap-2">
                          <Selecteurs element={e} options={options} onChoix={(c) => void reclasser(e, c)} />
                          <Button size="sm" variant="ghost" disabled={e.occupe} onClick={() => void ecarter(e)}>
                            Écarter
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </section>
              )}

              {aRanger.length > 0 && (
                <section aria-label="À ranger à la main" className="space-y-2">
                  <h3 className="typo-section-title">
                    À ranger à la main ({aRanger.length})
                  </h3>
                  {aRanger.map((e) => (
                    <div key={e.cle} data-fichier={e.fichier.name} className="space-y-1.5 rounded-md border p-3">
                      <p className="text-sm font-medium">{e.fichier.name}</p>
                      {e.motif && <p className="text-xs text-muted-foreground">{e.motif}</p>}
                      <div className="flex flex-wrap items-center gap-2">
                        <Selecteurs element={e} options={options} onChoix={(c) => void reclasser(e, c)} />
                        {e.occupe && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                        <Button size="sm" variant="ghost" disabled={e.occupe} onClick={() => void ecarter(e)}>
                          Écarter
                        </Button>
                      </div>
                    </div>
                  ))}
                </section>
              )}

              {aCompleter.length > 0 && (
                <section aria-label="À compléter" className="space-y-2">
                  <h3 className="typo-section-title">
                    À compléter ({aCompleter.length})
                  </h3>
                  {aCompleter.map((e) => (
                    <div key={e.cle} data-fichier={e.fichier.name} className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3">
                      <div className="min-w-0">
                        <p className="text-sm font-medium">{e.fichier.name} → {libellePiece(e.code)}</p>
                        {e.motif && <p className="typo-erreur-champ">{e.motif}</p>}
                      </div>
                      <Button size="sm" variant="outline" onClick={() => setCompleter(e)}>Compléter</Button>
                    </div>
                  ))}
                </section>
              )}

              {completer?.lecture && completer.code && (
                <DialogueDepotPiece
                  cabinetId={cabinetId}
                  code={completer.code}
                  libelle={libellePiece(completer.code)}
                  utilisateurId={completer.utilisateurId ?? undefined}
                  assureurId={completer.assureurId ?? undefined}
                  lecture={completer.lecture}
                  ouvert
                  onFermer={() => {
                    // Validé ou retiré par le dialogue : le brouillon n'est plus à gérer ici.
                    const cle = completer.cle;
                    setCompleter(null);
                    setElements((liste) => liste.filter((x) => x.cle !== cle));
                  }}
                />
              )}
            </div>
          )}

          {!confirmer && (
            <DialogFooter>
              <Button variant="outline" disabled={rangement} onClick={demanderFermeture}>Fermer</Button>
              <Button disabled={rangement || !!analyse || ranges.length === 0 || ranges.some((e) => e.occupe)} onClick={() => void toutRanger()}>
                {rangement && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" aria-hidden="true" />}
                Tout ranger
              </Button>
            </DialogFooter>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
