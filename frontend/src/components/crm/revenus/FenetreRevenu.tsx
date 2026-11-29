/**
 * LA FENÊTRE D'UN REVENU : « Ajouter » l'ouvre sur un revenu neuf, un clic
 * sur sa ligne la rouvre. Pas de ligne vide posée dans le tableau (une ligne
 * « Traitements et salaires » vide resterait enregistrée, « Net » à la place
 * du montant).
 *
 * Champs : détenteur, catégorie, montant net imposable, régime
 * (abattement ou frais réels) et, aux frais réels, leur montant.
 * « Enregistrer » ne s'active qu'une fois la catégorie et le montant
 * renseignés (même règle que les actifs). La saisie se fait sur un brouillon :
 * rien ne s'écrit avant « Enregistrer », fermer ou « Annuler » ne laisse rien.
 *
 * La fenêtre se pose hors du `fieldset` de la fiche (portail) : la lecture
 * seule lui est redonnée ici.
 *
 * Le gabarit des fenêtres d'actif (`GabaritFenetre`) : même largeur, même
 * grille (`RangeeSouple`), pied toujours visible, libellés à 12 px gris,
 * étiquettes du détenteur des actifs ; titre « Ajouter : Revenu » puis
 * « Revenu : catégorie » ; l'aide du pied ne dit que ce qui manque
 * (« Catégorie et montant à saisir »). Le pied est commun (`PiedFenetre`).
 */
import { useState } from "react";

import ChampMontant from "@/components/commun/ChampMontant";
import { Field } from "@/components/commun/ChampsFiche";
import {
  CORPS_FENETRE, ENTETE_FENETRE, FENETRE_SAISIE, PiedFenetre, resteASaisir,
} from "@/components/commun/GabaritFenetre";
import { ChampDetenteur, EtiquettesDetenteur } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { RangeeSouple } from "@/components/societe/champs";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  BIC, estRenseigne, regimeParDefaut,
  type LigneRevenu, type ParametresBilan, type TitulaireRevenu,
} from "@/lib/bilan-revenus";
import { DIVERS, LIBELLE_COMMUN, libelleRegime, revenuEnregistrable } from "@/lib/revenus-saisie";
import { communPermis, detenteurApresChangement, type ContexteDetenteur } from "@/lib/detenteur";
import { euros, montantEnNombre } from "@/lib/formats";
import { PASTILLE_ETEINTE, PASTILLE_FOCUS, PASTILLE_RETENUE } from "@/lib/pastilles";

export function FenetreRevenu({
  ligne, neuf, lectureSeule = false, personnes, ctxDetenteur, categories, parametres, regimeRetenu,
  surEnregistrer, surSupprimer, surFermer,
}: {
  /** Le régime que la liste retient pour ce revenu (un micro-foncier passe au
   *  réel au-delà du seuil du foyer) ; le menu le dit tant que la catégorie et
   *  le montant n'ont pas changé dans la fenêtre. */
  regimeRetenu?: string | null;
  ligne: LigneRevenu;
  neuf: boolean;
  lectureSeule?: boolean;
  /** Dans l'ordre du foyer, le référent en tête. */
  personnes: { cle: TitulaireRevenu; libelle: string }[];
  ctxDetenteur: ContexteDetenteur<TitulaireRevenu>;
  categories: { code: string; libelle: string }[];
  parametres: ParametresBilan | undefined;
  surEnregistrer: (ligne: LigneRevenu) => void;
  surSupprimer: () => void;
  surFermer: () => void;
}) {
  const [brouillon, setBrouillon] = useState<LigneRevenu>(ligne);
  const [confirmer, setConfirmer] = useState(false);
  const maj = (patch: Partial<LigneRevenu>) => setBrouillon((b) => ({ ...b, ...patch }));

  /* « Commun » ne s'offre qu'à un foyer, et pour les revenus fonciers et de
     capitaux ; un revenu d'avant déjà commun garde le sien. */
  const titulaires = [
    ...personnes,
    ...((personnes.length > 1 && communPermis({ famille: "revenu", categorie: brouillon.categorie }))
      || brouillon.titulaire === "foyer"
      ? [{ cle: "foyer" as const, libelle: LIBELLE_COMMUN }]
      : []),
  ];
  const listeCategories = brouillon.categorie === "" || categories.some((c) => c.code === brouillon.categorie)
    ? categories
    : [...categories, { code: brouillon.categorie, libelle: brouillon.categorie }];
  const mode = brouillon.abattement === "frais_reels" ? "frais_reels" : brouillon.abattement === "aucun" ? "aucun" : "auto";
  const brutDAvant = !estRenseigne(brouillon.montant_net) ? montantEnNombre(brouillon.montant_brut) : 0;
  const recettes = (b: LigneRevenu) => montantEnNombre(b.montant_brut) || montantEnNombre(b.montant_net);
  const aSaisir = lectureSeule ? null : resteASaisir("Catégorie", brouillon.categorie.trim() === "", !estRenseigne(brouillon.montant_net));
  const libelleCategorie = listeCategories.find((c) => c.code === brouillon.categorie)?.libelle ?? brouillon.categorie;

  return (
    <Dialog open onOpenChange={(ouvert) => { if (!ouvert) surFermer(); }}>
      <DialogContent className={FENETRE_SAISIE} aria-describedby={undefined}>
        <DialogHeader className={ENTETE_FENETRE}>
          <DialogTitle>{neuf ? "Ajouter : Revenu" : brouillon.categorie ? `Revenu : ${libelleCategorie}` : "Revenu"}</DialogTitle>
        </DialogHeader>
        <div className={CORPS_FENETRE} data-testid="corps-fenetre">
          <fieldset disabled={lectureSeule} className="min-w-0">
            <RangeeSouple>
              <ChampDetenteur>
                <EtiquettesDetenteur
                  options={titulaires} enfants={[]} cible={brouillon.titulaire}
                  surChoix={(cle) => maj({ titulaire: cle })} surEnfant={() => {}}
                />
              </ChampDetenteur>
              <Field label="Catégorie de revenu">
                {/* Vide tant qu'aucune catégorie n'est choisie, sans texte de remplacement. */}
                <Select
                  value={brouillon.categorie || undefined}
                  onValueChange={(v) => maj({
                    categorie: v,
                    // Les seuils micro se lisent sur les recettes.
                    regime: regimeParDefaut(v, recettes(brouillon)),
                    sous_type: null,
                    // Un salaire ou une pension quitte « Commun ».
                    titulaire: detenteurApresChangement(
                      brouillon.titulaire, ctxDetenteur,
                      { famille: "revenu", categorie: brouillon.categorie }, { famille: "revenu", categorie: v },
                    ),
                  })}
                >
                  <SelectTrigger className="h-9 text-sm" aria-label="Catégorie de revenu"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {listeCategories.map((c) => <SelectItem key={c.code} value={c.code}>{c.libelle}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              {brouillon.categorie === DIVERS ? (
                <Field label="Précision">
                  <Input
                    aria-label="Précision" className="h-9"
                    value={brouillon.libelle ?? ""} onChange={(e) => maj({ libelle: e.target.value })}
                  />
                </Field>
              ) : brouillon.categorie === BIC && [undefined, null, "", "service", "vente"].includes(brouillon.sous_type) ? (
                /* La nature du BIC fixe le seuil du micro (188 700 € pour
                   la vente, 77 700 € sinon) et son abattement (71 % ou 50 %). Un autre
                   sous-type d'avant (tourisme classé, LMNP, LMP) garde le sien. */
                <div className="space-y-1.5">
                  <span className="block text-xs font-medium leading-none text-muted-foreground">Nature du BIC</span>
                  <div role="group" aria-label="Nature du BIC" className="flex min-h-9 flex-wrap items-center gap-1">
                    {([["service", "Services"], ["vente", "Vente de marchandises"]] as const).map(([code, libelle]) => {
                      const appuye = code === "vente" ? brouillon.sous_type === "vente" : brouillon.sous_type !== "vente";
                      return (
                        <button
                          key={code} type="button" aria-pressed={appuye}
                          onClick={() => maj({ sous_type: code, regime: regimeParDefaut(BIC, recettes(brouillon), code) })}
                          className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${PASTILLE_FOCUS} ${appuye ? PASTILLE_RETENUE : PASTILLE_ETEINTE}`}
                        >
                          {libelle}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : (
                /* La place de la précision gardée : choisir BIC ou Divers ne décale
                   ni le montant ni le régime d'une colonne. */
                <div aria-hidden data-testid="case-reservee" />
              )}
              <Field label="Montant net imposable">
                <ChampMontant
                  aria-label="Montant net imposable" className="h-9 w-full" unite="€/an"
                  value={brouillon.montant_net ?? ""}
                  /* Le net saisi commande : l'ancien brut s'efface, il ne pèse plus sur
                     la base de l'abattement. */
                  onChange={(m) => maj({
                    montant_net: m, montant_brut: "", montant_imposable: "",
                    regime: regimeParDefaut(brouillon.categorie, montantEnNombre(m), brouillon.sous_type),
                  })}
                />
                {/* Un net estimé depuis un brut seul ne compte pas. */}
                {brutDAvant > 0 && (
                  <p className="text-xs text-muted-foreground" data-testid="brut-d-avant">
                    L'ancien brut ({euros(brutDAvant)}) ne compte pas : saisissez le net imposable.
                  </p>
                )}
              </Field>
              <Field label="Régime">
                <Select
                  value={mode}
                  onValueChange={(v) => maj({ abattement: v, ...(v === "frais_reels" ? {} : { frais_reels: "" }) })}
                >
                  <SelectTrigger className="h-9 text-sm" aria-label="Régime"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">
                      {libelleRegime({
                        ...brouillon, abattement: mode === "auto" ? brouillon.abattement : "auto",
                        ...(regimeRetenu !== undefined && brouillon.categorie === ligne.categorie
                          && brouillon.montant_net === ligne.montant_net ? { regime: regimeRetenu } : {}),
                      }, parametres)}
                    </SelectItem>
                    <SelectItem value="frais_reels">Frais réels</SelectItem>
                    {mode === "aucun" && <SelectItem value="aucun">Aucun</SelectItem>}
                  </SelectContent>
                </Select>
              </Field>
              {mode === "frais_reels" && (
                <Field label="Montant des frais réels">
                  <ChampMontant
                    aria-label="Montant des frais réels" className="h-9 w-full" unite="€/an"
                    value={brouillon.frais_reels ?? ""} onChange={(m) => maj({ frais_reels: m })}
                  />
                </Field>
              )}
            </RangeeSouple>
          </fieldset>
        </div>
        {/* Le pied commun. Le revenu se saisit sur un brouillon :
            « Annuler » le laisse, neuf ou existant. */}
        <PiedFenetre
          lectureSeule={lectureSeule}
          surSupprimer={!neuf ? () => setConfirmer(true) : undefined}
          surAnnuler={surFermer}
          surEnregistrer={lectureSeule ? surFermer : () => surEnregistrer(brouillon)}
          enregistrable={revenuEnregistrable(brouillon)}
          aSaisir={aSaisir}
          idAide={`${brouillon.id}-requis`}
        />
        <ConfirmationSuppressionRevenu
          ouverte={confirmer} surFermer={() => setConfirmer(false)}
          surConfirmer={() => { setConfirmer(false); surSupprimer(); }}
        />
      </DialogContent>
    </Dialog>
  );
}

/** La corbeille demande confirmation, comme celle des actifs. */
function ConfirmationSuppressionRevenu({ ouverte, surFermer, surConfirmer }: {
  ouverte: boolean; surFermer: () => void; surConfirmer: () => void;
}) {
  return (
    <AlertDialog open={ouverte} onOpenChange={(o) => { if (!o) surFermer(); }}>
      <AlertDialogContent className="max-w-sm">
        <AlertDialogHeader>
          <AlertDialogTitle>Supprimer ce revenu ?</AlertDialogTitle>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Annuler</AlertDialogCancel>
          <AlertDialogAction onClick={surConfirmer}>Supprimer</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
