/**
 * Dépôt d'une pièce du cabinet, en trois états :
 *   1. choix du fichier (PDF, JPEG, PNG) ;
 *   2. lecture : barre fine qui se déroule en continu tant que `lirePiece` n'a
 *      pas répondu ;
 *   3. relecture : un champ par clé du schéma de la pièce, pré-rempli des
 *      valeurs lues, les contrôles en rouge en tête. Rien n'est opposable
 *      avant « Valider » (règle : aucune valeur lue ne s'écrit sans la
 *      validation du CGP) ; « Annuler » retire le brouillon.
 *
 * Les champs par pièce vivent dans `lib/champs-pieces-cabinet.ts` (clés des schémas de `services/conformite_cabinet/
 * lecture.py`). L'application n'a pas d'hôte de toasts : le refus de l'OCR
 * s'écrit dans le dialogue, pas en pop-up. Sans IA côté serveur, la lecture
 * rend `mode: "manuel"` sans valeur lue : les champs sont à saisir.
 */
import { useEffect, useRef, useState } from "react";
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
  abandonnerLecture, cleConformiteCabinet, lirePiece, validerPiece,
  type LecturePiece,
} from "@/lib/api-conformite-cabinet";
import { ApiError } from "@/lib/api-core";
import { OrbeAttente } from "@/components/commun/OrbeAttente";
import { ChampDateIso } from "@/components/commun/ChampDate";

import {
  champsDe, cleChamp, corpsDe, saisieInitiale, STATUTS,
  type Champ, type Saisie,
} from "@/lib/champs-pieces-cabinet";

function ChampSaisie({ champ, valeur, erreur, onChange }: {
  champ: Champ;
  valeur: string | boolean | string[];
  erreur?: string;
  onChange: (v: string | boolean | string[]) => void;
}) {
  const id = `champ-piece-${champ.cle}`;
  if (champ.genre === "bool") {
    return (
      <div className="flex items-center gap-2">
        <input id={id} className="h-4 w-4 shrink-0 accent-primary" type="checkbox" checked={valeur === true} onChange={(e) => onChange(e.target.checked)} />
        <Label htmlFor={id}>{champ.libelle}</Label>
      </div>
    );
  }
  if (champ.genre === "statuts") {
    const choisis = valeur as string[];
    return (
      <fieldset className="space-y-1.5">
        <legend className="text-sm font-medium">{champ.libelle}</legend>
        <div className="flex flex-wrap gap-4">
          {STATUTS.map(([code, nom]) => (
            <label key={code} className="flex items-center gap-1.5 text-sm">
              <input
                className="h-4 w-4 shrink-0 accent-primary" type="checkbox"
                checked={choisis.includes(code)}
                onChange={(e) =>
                  onChange(e.target.checked ? [...choisis, code] : choisis.filter((s) => s !== code))}
              />
              {nom}
            </label>
          ))}
        </div>
      </fieldset>
    );
  }
  return (
    <div className="space-y-1">
      <Label htmlFor={id}>{champ.libelle}</Label>
      {/* Le champ de date de l'outil, pas le calendrier du navigateur. */}
      {champ.genre === "date" ? (
        <ChampDateIso
          id={id} value={String(valeur)} aria-invalid={erreur ? true : undefined}
          onChange={(v) => onChange(v)}
        />
      ) : (
      <Input
        id={id}
        type="text"
        inputMode={champ.genre === "nombre" ? "decimal" : undefined}
        value={String(valeur)}
        aria-invalid={erreur ? true : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      )}
      {erreur && <p className="typo-erreur-champ">{erreur}</p>}
    </div>
  );
}

/** Retrait sans attendre ni se plaindre : le brouillon `lue` n'a aucun effet
 *  sur l'évaluation, un échec ici ne coûte qu'une ligne orpheline. */
function retirerBrouillon(cabinetId: string, pieceId: string): void {
  void Promise.resolve(abandonnerLecture(cabinetId, pieceId)).catch(() => undefined);
}

type Etat = { phase: "choix" } | { phase: "lecture" } | { phase: "relecture"; lecture: LecturePiece };

/** Ce que le dialogue demande à son contenu avant de se fermer (croix,
 *  Échap, voile) : vrai, il se ferme ; faux, le contenu a pris la main. */
type GardeFermeture = { current: (() => boolean) | null };

function Contenu({ cabinetId, code, libelle, utilisateurId, assureurId, lectureInitiale, onFermer, garde }: {
  cabinetId: string; code: string; libelle: string;
  utilisateurId?: string; assureurId?: string;
  lectureInitiale?: LecturePiece; onFermer: () => void;
  garde: GardeFermeture;
}) {
  const client = useQueryClient();
  const champs = champsDe(code);
  const [etat, setEtat] = useState<Etat>(
    lectureInitiale ? { phase: "relecture", lecture: lectureInitiale } : { phase: "choix" },
  );
  const [saisie, setSaisie] = useState<Saisie>(
    () => (lectureInitiale ? saisieInitiale(champs, lectureInitiale.valeurs_lues) : {}),
  );
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [occupe, setOccupe] = useState(false);
  const { compteRendu, refus, effacer } = useCompteRendu();
  /* FERMER APRÈS AVOIR CORRIGÉ SE CONFIRME. Le dépôt groupé demande avant de jeter ses pièces lues ; ici, Échap
     jetait sans un mot le brouillon ET les valeurs corrigées à la main. Même
     geste, même réponse : la confirmation ne joue que si la saisie diffère de
     la lecture, une relecture intacte se ferme comme avant. */
  const [confirmer, setConfirmer] = useState(false);
  const modifiee = etat.phase === "relecture"
    && JSON.stringify(saisie) !== JSON.stringify(saisieInitiale(champs, etat.lecture.valeurs_lues));
  useEffect(() => {
    garde.current = () => {
      if (modifiee && !occupe) {
        setConfirmer(true);
        return false;
      }
      return true;
    };
    return () => { garde.current = null; };
  }, [garde, modifiee, occupe]);
  // Démonté pendant la lecture : le brouillon qui arrive après est retiré.
  // Fermé (croix, Échap) pendant la relecture : le brouillon est retiré aussi.
  const vivant = useRef(true);
  const brouillon = useRef<string | null>(lectureInitiale?.piece_id ?? null);
  useEffect(() => {
    vivant.current = true;
    return () => {
      vivant.current = false;
      if (brouillon.current) {
        retirerBrouillon(cabinetId, brouillon.current);
      }
    };
  }, [cabinetId]);

  async function choisir(fichier: File | undefined) {
    if (!fichier) return;
    effacer();
    setEtat({ phase: "lecture" });
    try {
      const lecture = await lirePiece(cabinetId, code, fichier, { utilisateurId, assureurId });
      if (!vivant.current) {
        retirerBrouillon(cabinetId, lecture.piece_id);
        return;
      }
      brouillon.current = lecture.piece_id;
      setSaisie(saisieInitiale(champs, lecture.valeurs_lues));
      setEtat({ phase: "relecture", lecture });
    } catch (e) {
      if (!vivant.current) return;
      if (e instanceof ApiError && (e.status === 503 || e.code === "ocr_indisponible")) {
        // La phrase de l'écran est fixée par le brief, pas celle du serveur.
        refus(null, "L'analyse est momentanément indisponible. Réessayez.");
      } else {
        refus(e, "La lecture de la pièce a échoué.");
      }
      setEtat({ phase: "choix" });
    }
  }

  async function valider(lecture: LecturePiece) {
    setOccupe(true);
    effacer();
    setErreurs({});
    // Le brouillon n'est plus à retirer dès l'envoi : fermer (Échap) pendant
    // la validation ne doit pas lancer un DELETE concurrent. Rétabli en cas
    // d'échec ; si le dialogue est déjà fermé, on le retire tout de suite.
    brouillon.current = null;
    try {
      await validerPiece(cabinetId, lecture.piece_id, corpsDe(champs, saisie));
      await client.invalidateQueries({ queryKey: cleConformiteCabinet(cabinetId) });
      onFermer();
    } catch (e) {
      if (vivant.current) brouillon.current = lecture.piece_id;
      else retirerBrouillon(cabinetId, lecture.piece_id);
      const parChamp: Record<string, string> = {};
      let reste = false;
      if (e instanceof ApiError && e.details) {
        for (const [cle, message] of Object.entries(e.details)) {
          const champ = cleChamp(champs, cle);
          if (champ) parChamp[champ] = message; else reste = true;
        }
      }
      setErreurs(parChamp);
      // Rien de rattaché à un champ : la phrase du serveur, jamais le silence.
      if (Object.keys(parChamp).length === 0 || reste) {
        refus(e, "La validation de la pièce a échoué.");
      }
    } finally {
      setOccupe(false);
    }
  }

  async function annuler() {
    if (etat.phase !== "relecture") { onFermer(); return; }
    setOccupe(true);
    try {
      await abandonnerLecture(cabinetId, etat.lecture.piece_id);
      brouillon.current = null;
      onFermer();
    } catch (e) {
      refus(e, "Impossible de retirer le brouillon.");
      setOccupe(false);
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>{libelle}</DialogTitle>
        {/* Visible et non plus `sr-only` : « rien n'est enregistré avant Valider » est ce qui rassure avant
            de corriger une valeur lue. */}
        <DialogDescription className="text-xs text-muted-foreground">
          La pièce est lue, puis vous vérifiez les valeurs : rien n'est enregistré avant « Valider ».
        </DialogDescription>
      </DialogHeader>

      {etat.phase === "choix" && (
        <div className="space-y-2">
          <Label htmlFor="fichier-piece">Fichier (PDF, JPEG ou PNG, 10 Mo maximum)</Label>
          <Input
            id="fichier-piece"
            type="file"
            accept="application/pdf,image/jpeg,image/png"
            onChange={(e) => void choisir(e.target.files?.[0])}
          />
          <CompteRendu valeur={compteRendu} />
        </div>
      )}

      {/* L'orbe « searching » : la lecture d'une pièce dure plusieurs
          secondes et c'est une machine qui lit. */}
      {etat.phase === "lecture" && (
        <OrbeAttente
          etat="searching"
          taille={32}
          className="py-4"
          libelle="Lecture de la pièce en cours…"
          detail="Les valeurs lues préremplissent les champs ; vous les relisez ensuite."
        />
      )}

      {etat.phase === "relecture" && (
        <div className="space-y-3">
          {etat.lecture.mode === "manuel" && (
            <p role="status" className="rounded-md border border-dashed p-3 text-sm text-muted-foreground">
              Lecture automatique indisponible : saisissez les valeurs
            </p>
          )}
          {etat.lecture.controles.map((controle, i) => (
            <p key={`${i}-${controle}`} className="text-sm text-destructive">{controle}</p>
          ))}
          {champs.map((c) => (
            <ChampSaisie
              key={c.cle}
              champ={c}
              valeur={saisie[c.cle] ?? ""}
              erreur={erreurs[c.cle]}
              onChange={(v) => setSaisie((s) => ({ ...s, [c.cle]: v }))}
            />
          ))}
          <CompteRendu valeur={compteRendu} />
        </div>
      )}

      {confirmer ? (
        <div role="alert" className="space-y-3 rounded-md border p-3">
          <p className="text-sm">Fermer sans valider ? Les valeurs saisies seront perdues.</p>
          <div className="flex gap-2">
            <Button size="sm" variant="destructive" disabled={occupe} onClick={() => void annuler()}>
              Retirer et fermer
            </Button>
            <Button size="sm" variant="outline" disabled={occupe} onClick={() => setConfirmer(false)}>
              Revenir
            </Button>
          </div>
        </div>
      ) : (
      <DialogFooter>
        <Button
          variant="outline"
          disabled={occupe || etat.phase === "lecture"}
          onClick={() => (modifiee ? setConfirmer(true) : void annuler())}
        >
          Annuler
        </Button>
        {etat.phase === "relecture" && (
          <Button disabled={occupe} onClick={() => void valider(etat.lecture)}>
            {occupe && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" aria-hidden="true" />}
            Valider
          </Button>
        )}
      </DialogFooter>
      )}
    </>
  );
}

export default function DialogueDepotPiece({
  cabinetId, code, libelle, utilisateurId, assureurId, lecture, ouvert, onFermer,
}: {
  cabinetId: string;
  /** Code de la PIÈCE (`formation`, pas `formation_coa`). */
  code: string;
  libelle: string;
  utilisateurId?: string;
  assureurId?: string;
  /** Brouillon déjà lu (dépôt groupé, « Compléter ») : le dialogue s'ouvre
   *  sur la relecture ; le fermer sans valider retire ce brouillon. */
  lecture?: LecturePiece;
  ouvert: boolean;
  onFermer: () => void;
}) {
  const garde = useRef<(() => boolean) | null>(null);
  return (
    <Dialog open={ouvert} onOpenChange={(o) => { if (!o && (garde.current?.() ?? true)) onFermer(); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        {ouvert && (
          <Contenu
            cabinetId={cabinetId} code={code} libelle={libelle}
            utilisateurId={utilisateurId} assureurId={assureurId}
            lectureInitiale={lecture} onFermer={onFermer} garde={garde}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
