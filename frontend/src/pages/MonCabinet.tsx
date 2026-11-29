import { useCallback, useEffect, useRef, useState } from "react";
import { EtatVide } from "@/components/commun/EtatVide";
import { useSearchParams } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Building, AlertTriangle, Loader2, Pencil } from "lucide-react";
import { mesCabinets, type MonCabinet as MonCabinetDetail } from "@/lib/api-administration";
import { messageErreur } from "@/lib/erreurs";
import { dateCourte, siren } from "@/lib/formats";
import { validiteRcp } from "@/lib/validite-rcp";
import ModalInfosCabinet from "@/components/administration/ModalInfosCabinet";
import {
  LignesFicheCabinet, ManquesFicheDer, TuileFicheDer,
} from "@/components/administration/FicheCabinet";

/* Les deux agréments de l'en-tête. Détenu : pastille pleine ; non détenu : barrée. */
const AGREMENTS: { cle: "agrement_coa" | "agrement_carte_t"; libelle: string }[] = [
  { cle: "agrement_coa", libelle: "COA" },
  { cle: "agrement_carte_t", libelle: "Carte T" },
];

/** La valeur d'une tuile d'en-tête. Vide ("-"), elle mène au champ à saisir ;
 *  `toujours` la rend cliquable même renseignée (elle ouvre alors l'écran qui la détaille). */
function TexteTuile({ valeur, onCorriger, teinte = "", toujours = false }: {
  valeur: string | null;
  onCorriger?: () => void;
  teinte?: string;
  toujours?: boolean;
}) {
  const classe = `text-sm font-bold font-mono mt-1 ${teinte}`;
  if (!onCorriger || (valeur && !toujours)) return <p className={classe}>{valeur ?? "-"}</p>;
  return (
    <p className={classe}>
      <button type="button" className="underline decoration-dotted underline-offset-2" onClick={onCorriger}>
        {valeur ?? "-"}
      </button>
    </p>
  );
}

/**
 * Mon cabinet : l'identité du cabinet, celle que le DER reprend (raison
 * sociale, ORIAS, association, RC pro, garantie financière, médiateur...).
 * La conformité du cabinet, l'équipe et la gestion des leads ne font pas
 * partie de ce périmètre.
 */
export default function MonCabinet() {
  const [elements, setElements] = useState<MonCabinetDetail[]>([]);
  const [cabinetId, setCabinetId] = useState<string | null>(null);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState<string | null>(null);
  const [showEditInfo, setShowEditInfo] = useState(false);
  const [champCible, setChampCible] = useState<string | null>(null);
  const premierChargement = useRef(true);
  const [params, setParams] = useSearchParams();
  const cabinetDemande = params.get("cabinet");
  const cabinetDemandeRef = useRef(cabinetDemande);
  cabinetDemandeRef.current = cabinetDemande;

  const charger = useCallback(async () => {
    if (premierChargement.current) setChargement(true);
    setErreur(null);
    try {
      const reponse = await mesCabinets();
      setElements(reponse.elements);
      const demandeOk = reponse.elements.some((c) => c.id === cabinetDemandeRef.current);
      setCabinetId((courant) =>
        courant && reponse.elements.some((c) => c.id === courant)
          ? courant
          : demandeOk ? cabinetDemandeRef.current : reponse.elements[0]?.id ?? null,
      );
    } catch (e) {
      setErreur(messageErreur(e, "Impossible de charger vos cabinets."));
    } finally {
      setChargement(false);
      premierChargement.current = false;
    }
  }, []);

  useEffect(() => { void charger(); }, [charger]);

  /* `?champ=` (lien de l'atelier du DER, 409 `cabinet_incomplet`) : ouvre la
     fiche sur le premier champ manquant, puis consomme le paramètre. */
  const champDemande = params.get("champ");
  useEffect(() => {
    if (!champDemande || chargement || elements.length === 0) return;
    setParams((p) => { p.delete("champ"); return p; }, { replace: true });
    setChampCible(champDemande);
    setShowEditInfo(true);
  }, [champDemande, chargement, elements, setParams]);

  if (chargement) {
    return (
      <div className="flex items-center justify-center py-24">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    );
  }

  if (erreur) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-24 text-center">
        <AlertTriangle className="h-8 w-8 text-destructive" />
        <p className="text-sm text-muted-foreground">{erreur}</p>
        <Button variant="outline" size="sm" onClick={() => void charger()}>Réessayer</Button>
      </div>
    );
  }

  const cabinet = elements.find((c) => c.id === cabinetId);

  const corrigerManque = (champ: string) => {
    setChampCible(champ);
    setShowEditInfo(true);
  };

  if (!cabinet) {
    return (
      <EtatVide icone={Building} texte="Aucun cabinet rattaché" className="py-24" />
    );
  }

  const sousTitre = [
    cabinet.forme_juridique,
    cabinet.siren ? `SIREN ${siren(cabinet.siren)}` : null,
  ].filter(Boolean).join(" · ");

  const expiration = cabinet.rcp_date_expiration ?? null;
  const rcp = validiteRcp(expiration, new Date());
  const teinteRcp =
    rcp.etat === "ok" || !expiration
      ? "text-foreground"
      : rcp.etat === "attention"
        ? "text-marque-warning-texte"
        : "text-destructive";

  return (
    <div className="space-y-6">
      {elements.length > 1 && (
        <div className="flex items-center gap-2">
          <Label className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Cabinet</Label>
          <Select value={cabinet.id} onValueChange={setCabinetId}>
            <SelectTrigger aria-label="Cabinet" className="w-64 text-sm"><SelectValue /></SelectTrigger>
            <SelectContent>
              {elements.map((c) => (
                <SelectItem key={c.id} value={c.id}>{c.nom}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}

      <div className="flex items-start justify-between flex-wrap gap-4">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-xl bg-accent/10 flex items-center justify-center">
            <Building className="h-8 w-8 text-accent" />
          </div>
          <div>
            <h1 className="typo-page-title">{cabinet.nom}</h1>
            {sousTitre && <p className="text-sm text-muted-foreground">{sousTitre}</p>}
            <div className="flex flex-wrap items-center gap-1 mt-1">
              {AGREMENTS.map(({ cle, libelle }) => (
                <span
                  key={cle}
                  className={cabinet[cle]
                    ? "marque-badge marque-badge-info text-xs"
                    : "marque-badge marque-badge-neutre text-xs line-through opacity-60"}
                >
                  {libelle}
                </span>
              ))}
            </div>
          </div>
        </div>
        {cabinet.statut === "inactif" && (
          <span className="marque-badge marque-badge-warning inline-flex items-center gap-1">
            <AlertTriangle className="h-3 w-3" />
            Inactif
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
        <Card className="marque-card">
          <CardContent className="p-4">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Code ORIAS</p>
            <TexteTuile
              valeur={cabinet.code_orias}
              onCorriger={cabinet.modifiable ? () => corrigerManque("code_orias") : undefined}
            />
          </CardContent>
        </Card>
        <Card className="marque-card">
          <CardContent className="p-4">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">N° association</p>
            <TexteTuile
              valeur={cabinet.numero_cncef}
              onCorriger={cabinet.modifiable ? () => corrigerManque("numero_cncef") : undefined}
            />
          </CardContent>
        </Card>
        <Card className="marque-card">
          <CardContent className="p-4">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Exp. RC pro</p>
            <TexteTuile
              valeur={expiration ? dateCourte(expiration) : null}
              teinte={teinteRcp}
              onCorriger={cabinet.modifiable ? () => corrigerManque("rcp_date_expiration") : undefined}
            />
          </CardContent>
        </Card>
        <Card className="marque-card col-span-2 lg:col-span-3">
          <CardContent className="p-4">
            <TuileFicheDer cabinet={cabinet} />
          </CardContent>
        </Card>
      </div>

      <Card className="marque-card">
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Building className="h-4 w-4 text-accent" />
              <CardTitle className="typo-card-title">Informations du cabinet</CardTitle>
            </div>
            {cabinet.modifiable && (
              <Button size="sm" variant="outline" onClick={() => setShowEditInfo(true)}>
                <Pencil className="h-4 w-4 mr-1.5" /> Modifier
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <ManquesFicheDer cabinet={cabinet} onCorriger={cabinet.modifiable ? corrigerManque : undefined} />
          <LignesFicheCabinet cabinet={cabinet} />
        </CardContent>
      </Card>

      <ModalInfosCabinet
        cabinet={cabinet}
        ouvert={showEditInfo}
        champCible={champCible}
        onFerme={() => { setShowEditInfo(false); setChampCible(null); }}
        onEnregistre={() => {
          setShowEditInfo(false);
          setChampCible(null);
          void charger();
        }}
      />
    </div>
  );
}
