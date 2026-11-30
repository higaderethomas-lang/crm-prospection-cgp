import { useCallback, useEffect, useRef, useState } from "react";
import { EtatVide } from "@/components/commun/EtatVide";
import { useSearchParams } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Building, AlertTriangle, Loader2, Pencil, CheckCircle2, XCircle } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMoi } from "@/hooks/useMoi";
import { synthese } from "@/lib/api-conformite-cabinet";
import MaConformite from "@/components/conformite-cabinet/MaConformite";
import { useGestesConformite } from "@/components/conformite-cabinet/useGestesConformite";
import ArchivesCabinet from "@/components/conformite-cabinet/ArchivesCabinet";
import MesAssureurs from "@/components/administration/MesAssureurs";
import { mesCabinets, type MonCabinet as MonCabinetDetail } from "@/lib/api-administration";
import { messageErreur } from "@/lib/erreurs";
import { dateCourte, siren } from "@/lib/formats";
import { validiteRcp } from "@/lib/validite-rcp";
import ModalInfosCabinet from "@/components/administration/ModalInfosCabinet";
import {
  LignesFicheCabinet, ManquesFicheDer, TuileFicheDer,
} from "@/components/administration/FicheCabinet";

/* Les statuts de l'en-tête. Détenu : pastille pleine ; non détenu : barrée. */
const AGREMENTS: { cle: "agrement_cif" | "agrement_coa" | "agrement_carte_t"; libelle: string }[] = [
  { cle: "agrement_cif", libelle: "CIF" },
  { cle: "agrement_coa", libelle: "COA" },
  { cle: "agrement_carte_t", libelle: "Carte T" },
];

/** Les onglets adressables par `?onglet=` (la notification d'échéance y mène). */
const ONGLETS = ["infos", "conformite", "assureurs", "archives"] as const;
type Onglet = (typeof ONGLETS)[number];

const VERDICTS = {
  conforme: { libelle: "Conforme", classe: "marque-badge-success", Icone: CheckCircle2 },
  non_conforme: { libelle: "Non conforme", classe: "marque-badge-destructive", Icone: XCircle },
  a_declarer: { libelle: "À déclarer", classe: "marque-badge-warning", Icone: AlertTriangle },
} as const;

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
 * sociale, ORIAS, association, RC pro, garantie financière, médiateur...), et
 * la conformité du cabinet en onglets : la checklist annuelle par agrément
 * (« Ma conformité »), les assureurs partenaires (« Mes assureurs ») et les
 * pièces remplacées (« Archives »). L'équipe et la gestion des leads ne font
 * pas partie de ce périmètre.
 */
export default function MonCabinet() {
  const [elements, setElements] = useState<MonCabinetDetail[]>([]);
  const [cabinetId, setCabinetId] = useState<string | null>(null);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState<string | null>(null);
  const [showEditInfo, setShowEditInfo] = useState(false);
  const [champCible, setChampCible] = useState<string | null>(null);
  const premierChargement = useRef(true);
  /* L'onglet ouvert vit dans l'URL : le lien de la notification d'échéance
     mène droit à « Ma conformité ». `replace` : un changement d'onglet
     n'empile pas l'historique. */
  const [params, setParams] = useSearchParams();
  const demande = params.get("onglet");
  const onglet: Onglet = ONGLETS.includes(demande as Onglet) ? (demande as Onglet) : "infos";
  /* `?cabinet=` (lien de la cloche) : sélectionne ce cabinet s'il est parmi
     les siens, sinon l'URL est ignorée. */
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

  useEffect(() => {
    if (cabinetDemande && elements.some((c) => c.id === cabinetDemande)) {
      setCabinetId(cabinetDemande);
    }
  }, [cabinetDemande, elements]);

  /* `?champ=` (lien de l'atelier du DER, 409 `cabinet_incomplet`) : ouvre la
     fiche sur le premier champ manquant, puis consomme le paramètre. */
  const champDemande = params.get("champ");
  useEffect(() => {
    if (!champDemande || chargement || elements.length === 0) return;
    setParams((p) => { p.delete("champ"); return p; }, { replace: true });
    if (champDemande === "perimetre_assureurs") {
      setParams({ onglet: "assureurs" }, { replace: true });
      return;
    }
    setChampCible(champDemande);
    setShowEditInfo(true);
  }, [champDemande, chargement, elements, setParams]);

  const { data: moi } = useMoi();
  /* Même clé que `MaConformite` : l'en-tête et l'onglet partagent la lecture.
     Un échec ne bloque pas la page, il laisse simplement l'en-tête sans
     verdict. Le dialogue de déclaration s'ouvre de lui-même, une fois par
     cabinet, tant que les agréments n'ont jamais été déclarés et que l'on
     peut écrire. */
  const { conf, ouvrirGeste, ouvrirDeclaration, dialogues } = useGestesConformite(cabinetId);
  /* Une déclaration enregistrée change la fiche que « Mon cabinet » lit
     (`agrement_cif` ouvre les sections Mission CIF et RTO du formulaire) :
     elle se relit, une fois, quand la date de déclaration bouge. */
  const declareLe = conf?.cabinet.agrements_declares_le;
  const declareLeVu = useRef(declareLe);
  useEffect(() => {
    if (declareLeVu.current !== undefined && declareLe !== undefined && declareLe !== declareLeVu.current) {
      void charger();
    }
    declareLeVu.current = declareLe;
  }, [declareLe, charger]);
  const declarationProposee = useRef(new Set<string>());
  /* Les statuts sont une déclaration réglementaire : le titulaire ou l'admin
     groupe la fait (`PUT /cabinets/{id}/agrements`), pas l'assistante, que
     le serveur refuse (403). */
  const courant = elements.find((c) => c.id === cabinetId);
  const peutDeclarer = courant?.mon_role === "titulaire" || moi?.role_global === "admin_groupe";
  useEffect(() => {
    if (!cabinetId || !conf || !peutDeclarer) return;
    if (conf.cabinet.agrements_declares_le !== null) return;
    if (declarationProposee.current.has(cabinetId)) return;
    declarationProposee.current.add(cabinetId);
    ouvrirDeclaration();
  }, [cabinetId, conf, peutDeclarer, ouvrirDeclaration]);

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

  /* Une erreur affichée mène à l'endroit où la corriger : l'assureur du
     périmètre vit dans « Mes assureurs », tout autre manque du DER est un
     champ du formulaire du cabinet, la ligne à renouveler une ligne de « Ma
     conformité » (surlignée par `?ligne=`). */
  const aller = (cible: Onglet, ligne?: string) =>
    setParams({ onglet: cible, ...(ligne ? { ligne } : {}) }, { replace: true });
  const corrigerManque = (champ: string) => {
    if (champ === "perimetre_assureurs") return aller("assureurs");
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

  /* Agréments : la lecture de la conformité, repli sur `mes-cabinets` le
     temps du chargement. */
  const agrements = conf?.cabinet ?? {
    agrement_cif: cabinet.agrement_cif, agrement_coa: cabinet.agrement_coa,
    agrement_carte_t: cabinet.agrement_carte_t,
  };
  const resume = conf ? synthese(conf) : null;

  /* Fiche vide (pièce reprise, police sans date saisie) : l'échéance
     calculée de la ligne RC pro. */
  const expiration = cabinet.rcp_date_expiration
    ?? conf?.blocs.flatMap((b) => b.lignes).find((l) => l.code === "rc_pro")?.date_expiration
    ?? null;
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
                  className={agrements[cle]
                    ? "marque-badge marque-badge-info text-xs"
                    : "marque-badge marque-badge-neutre text-xs line-through opacity-60"}
                >
                  {libelle}
                </span>
              ))}
              {conf?.cabinet.agrement_coa && conf.cabinet.categorie_courtier && conf.cabinet.niveau_conseil && (
                <span className="ml-1 text-xs text-muted-foreground">
                  {`Catégorie ${conf.cabinet.categorie_courtier} · Niveau de conseil ${conf.cabinet.niveau_conseil}`}
                </span>
              )}
              {/* Le titulaire modifie ses statuts à tout moment : la
                  déclaration se rouvre, et rappelle ce que le changement fait
                  aux documents déjà signés. */}
              {peutDeclarer && conf && (
                <Button
                  type="button" size="sm" variant="link"
                  className="ml-1 h-auto p-0 text-xs"
                  onClick={ouvrirDeclaration}
                >
                  Modifier mes statuts
                </Button>
              )}
            </div>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          <div className="flex items-center gap-2">
            {conf && (() => {
              const v = VERDICTS[conf.verdict];
              return (
                <button
                  type="button"
                  className={`marque-badge ${v.classe} inline-flex items-center gap-1`}
                  onClick={() => aller("conformite")}
                >
                  <v.Icone className="h-3 w-3" aria-hidden="true" />
                  {v.libelle}
                </button>
              );
            })()}
            {resume && resume.aTraiter > 0 && (
              <button
                type="button"
                className="text-xs font-semibold text-foreground hover:underline"
                onClick={() => aller("conformite")}
              >
                À traiter : {resume.aTraiter}
              </button>
            )}
            {cabinet.statut === "inactif" && (
              <span className="marque-badge marque-badge-warning inline-flex items-center gap-1">
                <AlertTriangle className="h-3 w-3" />
                Inactif
              </span>
            )}
          </div>
          {resume && resume.aRenouveler.length > 0 && (
            <p className="text-xs text-muted-foreground text-right">
              <span className="font-semibold text-marque-warning-texte">À renouveler</span>
              {" : "}
              {resume.aRenouveler.slice(0, 3).map((l, i) => (
                <span key={l.code}>
                  {i > 0 && ", "}
                  <button
                    type="button"
                    className="underline decoration-dotted underline-offset-2 hover:text-foreground"
                    onClick={() => aller("conformite", l.code)}
                  >
                    {`${l.libelle}${l.date_expiration ? ` (${dateCourte(l.date_expiration)})` : ""}`}
                  </button>
                </span>
              ))}
              {resume.aRenouveler.length > 3 ? "…" : ""}
            </p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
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
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Conformité</p>
            <TexteTuile
              valeur={conf ? `${conf.conformes}/${conf.total}` : null}
              onCorriger={conf ? () => aller("conformite") : undefined}
              toujours
            />
          </CardContent>
        </Card>
        <Card className="marque-card">
          <CardContent className="p-4">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Exp. RC pro</p>
            <TexteTuile
              valeur={expiration ? dateCourte(expiration) : null}
              teinte={teinteRcp}
              onCorriger={
                expiration && conf
                  ? () => aller("conformite", "rc_pro")
                  : cabinet.modifiable ? () => corrigerManque("rcp_date_expiration") : undefined
              }
              toujours={!!expiration && !!conf}
            />
          </CardContent>
        </Card>
        {/* Le DER est bloqué tant que la fiche est incomplète : la tuile le
            dit, la liste est dans l'onglet « Mon cabinet ». */}
        <Card className="marque-card col-span-2 lg:col-span-4">
          <CardContent className="p-4">
            <button type="button" className="block w-full text-left" onClick={() => aller("infos")}>
              <TuileFicheDer cabinet={cabinet} />
            </button>
          </CardContent>
        </Card>
      </div>

      <Tabs
        value={onglet}
        onValueChange={(valeur) => setParams({ onglet: valeur }, { replace: true })}
        className="space-y-4"
      >
        <TabsList>
          <TabsTrigger value="infos">Mon cabinet</TabsTrigger>
          <TabsTrigger value="conformite">Ma conformité</TabsTrigger>
          <TabsTrigger value="assureurs">Mes assureurs</TabsTrigger>
          <TabsTrigger value="archives">Archives</TabsTrigger>
        </TabsList>

        <TabsContent value="infos">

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
        </TabsContent>

        {/* Ma conformité : la checklist par agrément, mesurée sur les pièces
            validées par le CGP. */}
        <TabsContent value="conformite">
          <MaConformite
            cabinetId={cabinet.id}
            peutEcrire={cabinet.modifiable}
            utilisateurId={moi?.id}
            onCharger={ouvrirGeste}
            ligneCible={params.get("ligne")}
            onDeclarer={ouvrirDeclaration}
            onAllerAssureurs={() => aller("assureurs")}
          />
        </TabsContent>

        <TabsContent value="assureurs">
          <MesAssureurs cabinetId={cabinet.id} peutEcrire={cabinet.modifiable} />
        </TabsContent>

        <TabsContent value="archives">
          <ArchivesCabinet cabinetId={cabinet.id} />
        </TabsContent>
      </Tabs>

      {dialogues}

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
