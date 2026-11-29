/**
 * Modale d'import de leads en masse : fichier .xlsx/.csv ou collage, parsing
 * front par lib/import-leads.
 */
import { useRef, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { CheckCircle2, FileSpreadsheet, Loader2, Upload, UserPlus } from "lucide-react";
import {
  analyserMatrice, analyserTexte, lireFichierLeads, versCsvNormalise,
  type LigneEcartee,
} from "@/lib/import-leads";
import { nomComplet, nomFamille, prenomAffiche } from "@/lib/noms";
import { verifierDoublons } from "@/lib/api";
import { cabinetRetenu, cabinetsDeCreation, conseillersDeCreation } from "@/lib/cabinets-de-creation";
import { compte, phraseCorrespondance, phraseCriteres } from "@/lib/doublons";
import {
  LIBELLES_ORIGINE,
  type DoublonLigne, type ImporterLeadsLigne, type ImporterLeadsReponse,
  type OriginePersonne, type ReferentielCabinet, type ReferentielConseiller,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

/* LA LIGNE FAUTIVE SE NOMME. Le serveur la nomme (ses détails ont pour clé
   `lignes.7.nom`), mais `nomDuChamp` (lib/erreurs.ts) ôte les segments numériques
   avant de chercher un libellé : sans cette table, « Nom : ... » sortirait à
   l'écran, sans le numéro. Sur un fichier de 200 contacts, le conseiller saurait
   quel CHAMP corriger, jamais quelle LIGNE, et deux lignes fautives sur le même
   champ rendraient deux fois la même phrase.

   Le chemin EXACT a la précédence sur le repli (commentaire « L'ordre compte »
   de `nomDuChamp`) : cette table nomme la position, et rien n'est ajouté à la
   table transverse `CHAMPS_FR`. Numérotation humaine, celle de l'aperçu : la
   ligne d'index 0 est « Ligne 1 ».

   Construite à chaque envoi : les doublons ne partent pas, la position envoyée
   n'est donc pas toujours la ligne de l'aperçu, et c'est celle de l'aperçu que le
   conseiller lit. Une clé absente retombe sur le repli générique, jamais sur une
   erreur. */
const PLAFOND_LIGNES_IMPORT = 500;
const CHAMPS_DE_LIGNE: Record<string, string> = {
  nom: "nom",
  prenom: "prénom",
  telephone: "téléphone",
  email: "email",
  date_naissance: "date de naissance",
  titre_poste: "titre du poste",
  entreprise: "entreprise",
  linkedin_url: "URL LinkedIn",
};
/** `rangs[position]` : le rang dans l'aperçu de la ligne envoyée à cette
 *  position. */
function libellesDeLignes(rangs: number[]): Record<string, string> {
  const table: Record<string, string> = {};
  rangs.forEach((rang, position) => {
    // La ligne refusée EN ENTIER (aucun téléphone ni email) n'a pas de champ dans
    // son chemin : elle se nomme aussi.
    table[`lignes.${position}`] = `Ligne ${rang + 1}`;
    for (const [champ, mot] of Object.entries(CHAMPS_DE_LIGNE)) {
      table[`lignes.${position}.${champ}`] = `Ligne ${rang + 1}, ${mot}`;
    }
  });
  return table;
}

export function ImportLeadsModal({
  open, onClose, onImport, conseillers, cabinets, moiId = "",
}: {
  open: boolean;
  onClose: () => void;
  onImport: (
    origine: OriginePersonne,
    lignes: ImporterLeadsLigne[],
    // Obligatoire : le bouton « Importer » reste éteint sans lui.
    conseillerId: string,
    cabinetId?: string,
  ) => Promise<ImporterLeadsReponse>;
  conseillers: ReferentielConseiller[];
  cabinets: ReferentielCabinet[];
  /** L'utilisateur connecté : un cabinet où il n'écrit que son portefeuille
   *  ne reçoit un lot que pour lui. */
  moiId?: string;
}) {
  const [step, setStep] = useState<"upload" | "preview" | "done">("upload");
  /* L'origine du lot : « Autre » tant que le conseiller ne l'a pas choisie. */
  const [origine, setOrigine] = useState<OriginePersonne>("autre");
  const origineChoisie = useRef(false);
  const [conseillerId, setConseillerId] = useState("");
  /* UNE SEULE OPTION, ELLE EST PRISE : un conseiller borné à son portefeuille ne
     se voit offrir que lui-même, l'aperçu ne doit pas le renvoyer le choisir à
     l'étape d'avant. Dérivé, comme le cabinet ci-dessous : la liste arrive après
     le premier rendu. */
  // Ceux pour qui l'on crée, pas ceux qu'on lit.
  const proposables = conseillersDeCreation(conseillers, cabinets, moiId);
  const conseillerChoisi =
    conseillerId || (proposables.length === 1 ? proposables[0].id : "");
  const [cabinetId, setCabinetId] = useState("");
  /* Le cabinet du lot : celui qu'on a choisi, sinon le PREMIER visible. Un défaut
     « Automatique » n'enverrait aucun `cabinet_id` et prendrait 409
     `cabinet_ambigu` après la prévisualisation de tout le lot, sans rien pour
     trancher. Dérivé plutôt que posé par un effet : la liste arrive après le
     premier rendu, et un effet sur sa référence rejouerait à chaque rendu. */
  /* Le premier visible du CONSEILLER du lot d'abord : un conseiller pris d'office
     hors du premier cabinet de la liste rendrait 409 `conseiller_hors_cabinet` à
     l'import. Et seulement les cabinets où l'on crée pour lui : un seul possible
     est présélectionné. */
  const cabinetsPossibles = cabinetsDeCreation(cabinets, conseillerChoisi, moiId, conseillers);
  const cabinetChoisi = cabinets.length > 1 ? cabinetRetenu(cabinetsPossibles, cabinetId) : "";
  const [rawData, setRawData] = useState("");
  const [saving, setSaving] = useState(false);
  /** Un fichier survole l'encadré : il le dit, sinon on ne sait pas si le
   *  dépôt sera pris. */
  const [survol, setSurvol] = useState(false);
  /** Ce que le serveur a fait du lot : créés, emails vidés, doublons qu'il
   *  a écartés lui-même (la fiche créée entre l'aperçu et l'import). */
  const [rapportImport, setRapportImport] = useState<ImporterLeadsReponse | null>(null);
  /* CE QUE LE FICHIER A PERDU EN ROUTE. Le fichier est réécrit dans la zone de
     texte sans ses lignes écartées ni ses adresses invalides : sans ce rapport
     gardé à part, l'aperçu annoncerait « 3 contacts détectés » sur un fichier de
     7 lignes, sans un mot sur les quatre autres. */
  const [rapportFichier, setRapportFichier] =
    useState<{ ecartees: LigneEcartee[]; nbEmailsVides: number } | null>(null);
  /* LES DOUBLONS, VÉRIFIÉS À L'APERÇU : dans le fichier et contre les fiches du
     périmètre. Ils ne partent pas ; le serveur les écarte de toute façon. */
  const [verification, setVerification] = useState<{
    etat: "en_cours" | "faite" | "echec"; doublons: DoublonLigne[];
  }>({ etat: "faite", doublons: [] });
  const jetonVerification = useRef(0);
  const exampleCSV = `Nom;Prénom;Téléphone;Email\nMartin;Luc;06 10 20 30 40;l.martin@exemple.fr`;
  // Parsing front, assuré par lib/import-leads : en-têtes reconnues (français,
  // anglais), sinon lecture par position.
  const analyse = analyserTexte(rawData);
  const parsedLeads = analyse.lignes
    .map((l, i) => ({ id: `preview-${i}`, ...l }));
  const ecartees = [...(rapportFichier?.ecartees ?? []), ...analyse.ecartees];
  const nbEmailsVides = (rapportFichier?.nbEmailsVides ?? 0) + analyse.nbEmailsVides;
  const doublonParRang = new Map(verification.doublons.map((d) => [d.rang, d]));
  /** Ce qui partira : l'aperçu moins les doublons, avec le rang d'origine
   *  (celui des cases à cocher et des « ligne N » des doublons). */
  const aImporter = parsedLeads
    .map((l, rang) => ({ l, rang }))
    .filter(({ rang }) => !doublonParRang.has(rang));
  // Le plafond du serveur, dit à l'aperçu plutôt qu'en anglais au refus.
  const depassePlafond = aImporter.length > PLAFOND_LIGNES_IMPORT;

  /** Lire UN fichier de contacts, d'où qu'il vienne : le bouton et le
   *  glisser-déposer passent tous les deux par ici. Deux chemins de lecture
   *  auraient fini par ne pas reconnaître les mêmes colonnes. */
  const { compteRendu, refus, effacer } = useCompteRendu();

  const traiterFichier = async (file: File) => {
    let matrice: string[][];
    try {
      matrice = await lireFichierLeads(file);
    } catch {
      // `FichierIllisible` (un texte renommé en .xlsx) ou un classeur que
      // SheetJS ne sait pas ouvrir : même phrase.
      refus(null, "Fichier illisible : format attendu .xlsx, .xls ou .csv.");
      return;
    }
    const analyseFichier = analyserMatrice(matrice);
    if (analyseFichier.lignes.length === 0) {
      /* Le téléphone n'est pas exigé : un email suffit, et le message le dit. */
      refus(
        null,
        analyseFichier.ecartees.length > 0
          ? `Aucun contact importable : ${compte(analyseFichier.ecartees.length, "ligne écartée", "lignes écartées")}, sans nom ou sans téléphone ni email valide.`
          : "Aucun contact reconnu dans ce fichier : il faut au moins une colonne nom et un téléphone ou un email.",
      );
      return;
    }
    effacer();
    setRawData(versCsvNormalise(analyseFichier.lignes));
    setRapportFichier({
      ecartees: analyseFichier.ecartees,
      nbEmailsVides: analyseFichier.nbEmailsVides,
    });
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    // Vidé AVANT la lecture : sans ça, redéposer le même fichier après une
    // correction ne déclencherait aucun événement.
    e.target.value = "";
    if (file) await traiterFichier(file);
  };

  /** Glisser-déposer. `preventDefault` sur le survol autant que sur le
   *  dépôt : sans lui, le navigateur ouvre le fichier dans l'onglet et la
   *  modale disparaît avec la saisie en cours. */
  const auSurvol = (e: React.DragEvent) => {
    e.preventDefault();
    setSurvol(true);
  };
  const auDepot = async (e: React.DragEvent) => {
    e.preventDefault();
    setSurvol(false);
    const fichiers = Array.from(e.dataTransfer.files);
    if (fichiers.length === 0) return;
    if (fichiers.length > 1) {
      // Le dire plutôt que lire le premier en silence : un lot déposé en
      // trois fichiers partirait amputé sans que personne ne le voie.
      refus(
        null,
        "Un fichier à la fois : déposez-les l'un après l'autre, les "
        + "contacts s'ajoutent au texte ci-dessus.",
      );
      return;
    }
    await traiterFichier(fichiers[0]);
  };

  /** Passe à l'aperçu et vérifie les doublons du lot. Un jeton écarte la
   *  réponse d'une vérification devenue périmée (Retour puis Prévisualiser). */
  const allerALApercu = async () => {
    effacer();
    setStep("preview");
    const lignes = analyserTexte(rawData).lignes;
    const jeton = ++jetonVerification.current;
    if (lignes.length === 0 || lignes.length > PLAFOND_LIGNES_IMPORT) {
      setVerification({ etat: "faite", doublons: [] });
      return;
    }
    setVerification({ etat: "en_cours", doublons: [] });
    try {
      /* La date part avec la ligne : sans elle, deux homonymes nés à des dates
         différentes sortiraient doublons ici et la seconde ligne serait retirée,
         alors que l'import les sépare. */
      const { doublons } = await verifierDoublons(
        lignes.map(({ nom, prenom, telephone, email, date_naissance }) => (
          { nom, prenom, telephone, email, date_naissance }
        )),
        cabinetChoisi || undefined,
      );
      if (jeton !== jetonVerification.current) return;
      setVerification({ etat: "faite", doublons });
    } catch {
      if (jeton !== jetonVerification.current) return;
      setVerification({ etat: "echec", doublons: [] });
    }
  };

  const handleImport = async () => {
    setSaving(true);
    try {
      const reponse = await onImport(
        origine,
        aImporter.map(({ l: { id: _id, ...rest } }) => rest),
        conseillerChoisi,
        cabinetChoisi || undefined,
      );
      setRapportImport(reponse);
      setStep("done");
    } catch (e) {
      refus(e, "Erreur lors de l'import des leads.", libellesDeLignes(aImporter.map(({ rang }) => rang)));
    } finally {
      setSaving(false);
    }
  };

  const handleClose = () => {
    setStep("upload"); setRawData(""); setOrigine("autre");
    origineChoisie.current = false;
    setConseillerId(""); setCabinetId("");
    setRapportFichier(null); setRapportImport(null);
    jetonVerification.current++;
    setVerification({ etat: "faite", doublons: [] });
    effacer();
    onClose();
  };

  /** Une ligne de l'aperçu qui ne partira pas, dite en clair. */
  const phraseDoublon = (d: DoublonLigne) => {
    const ligne = parsedLeads[d.rang];
    const qui = ligne ? nomComplet(ligne.prenom, ligne.nom) : `Ligne ${d.rang + 1}`;
    if (d.doublon_de_rang !== null) {
      return `${qui} : répète la ligne ${d.doublon_de_rang + 1} (${phraseCriteres(d.criteres_internes)})`;
    }
    return `${qui} : déjà en base, ${d.correspondances.map(phraseCorrespondance).join(" ; ")}`;
  };

  return (
    /* Échap et le clic sur l'overlay ne ferment pas pendant l'import : le CGP
       perdrait le retour d'une écriture en cours (même garde que
       ReporterRdvModal). */
    <Dialog open={open} onOpenChange={(ouvert) => { if (!ouvert && !saving) handleClose(); }}>
      <DialogContent className="sm:max-w-2xl" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><FileSpreadsheet className="h-5 w-5 text-accent" />Importer des leads</DialogTitle>
        </DialogHeader>
        {step === "upload" && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2">
                <Label htmlFor="import-leads-origine">Origine</Label>
                <Select
                  value={origine}
                  onValueChange={(v) => {
                    origineChoisie.current = true;
                    setOrigine(v as OriginePersonne);
                  }}
                >
                  <SelectTrigger id="import-leads-origine"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {Object.entries(LIBELLES_ORIGINE).map(([valeur, libelle]) => (
                      <SelectItem key={valeur} value={valeur}>{libelle}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="import-leads-conseiller">Conseiller (tout le lot)</Label>
                {/* OBLIGATOIRE : un import sans conseiller rend les personnes
                    invisibles de tous les briefings. Pas d'option « Non assigné
                    », et l'import se bloque tant que rien n'est choisi. */}
                {/* `value` toujours une chaîne : `undefined` puis un id ferait
                    passer le Select de non contrôlé à contrôlé, avec un
                    avertissement React. */}
                <Select value={conseillerChoisi} onValueChange={setConseillerId}>
                  <SelectTrigger id="import-leads-conseiller"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {proposables.map(c => (
                      <SelectItem key={c.id} value={c.id}>{nomComplet(c.prenom, c.nom)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {!conseillerChoisi && (
                  <p className="text-xs text-muted-foreground">
                    Obligatoire
                  </p>
                )}
              </div>
              {/* Même règle que les modales d'ajout : à plusieurs cabinets
                  visibles, le champ porte TOUJOURS un cabinet, le premier par
                  défaut. Pas d'option « Automatique » : elle prendrait 409
                  cabinet_ambigu. */}
              {cabinets.length > 1 && cabinetsPossibles.length > 0 && (
                <div className="space-y-2">
                  <Label htmlFor="import-leads-cabinet">Cabinet de rattachement</Label>
                  <Select value={cabinetChoisi} onValueChange={setCabinetId}>
                    <SelectTrigger id="import-leads-cabinet"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {cabinetsPossibles.map(c => (
                        <SelectItem key={c.id} value={c.id}>{c.nom}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              )}
            </div>
            <div className="space-y-2">
              {/* Libellés reliés à leur champ : sans eux, la zone de collage
                  n'aurait aucun nom pour un lecteur d'écran, les sélecteurs que
                  leur valeur. */}
              <Label htmlFor="import-leads-donnees">Données CSV (Nom;Prénom;Téléphone;Email, puis colonnes facultatives)</Label>
              {/* Retouchée, la zone oublie le rapport du fichier chargé : un
                  collage par-dessus ne doit pas garder les lignes écartées
                  d'un fichier qu'elle ne porte plus. */}
              <Textarea id="import-leads-donnees" placeholder={exampleCSV} value={rawData} onChange={(e) => {
                setRawData(e.target.value);
                setRapportFichier(null);
              }} rows={8} className="font-mono text-xs" />
            </div>
            {/* L'encadré de dépôt PORTE le bouton : deux façons de donner le même
                fichier, au même endroit. Le bouton reste le chemin sûr - un
                glisser-déposer ne se découvre pas et ne s'atteint pas au
                clavier. */}
            <div
              onDragOver={auSurvol}
              onDragEnter={auSurvol}
              onDragLeave={() => setSurvol(false)}
              onDrop={auDepot}
              className={`flex flex-wrap items-center gap-2 rounded-lg border border-dashed p-4 transition-colors ${
                survol ? "border-primary bg-primary/5" : "border-muted-foreground/30"
              }`}
            >
              <input type="file" accept=".csv,.xlsx,.xls" className="hidden" id="lead-file-upload" onChange={handleFileUpload} />
              <Button variant="outline" size="sm" className="gap-1.5" onClick={() => document.getElementById("lead-file-upload")?.click()}><Upload className="h-4 w-4" />Charger un fichier</Button>
              <span className="text-xs text-muted-foreground">
                {survol
                  ? "Relâchez"
                  : "Glissez un CSV ou Excel"}
              </span>
            </div>
          </div>
        )}
        {step === "preview" && (
          <div className="space-y-4">
            {/* Un <div> et non un <p> : le Badge rend un <div>, interdit dans
                un paragraphe. */}
            <div className="text-sm font-medium">
              <span className="text-[hsl(var(--marque-gold-texte))] font-semibold">{aImporter.length}</span>{" "}
              {aImporter.length > 1 ? "contacts à importer" : "contact à importer"} - Origine : <Badge variant="outline">{LIBELLES_ORIGINE[origine]}</Badge>
            </div>
            {verification.etat === "en_cours" && (
              <p className="text-xs text-muted-foreground">
                <Loader2 className="h-3 w-3 animate-spin inline-block mr-1" />Recherche des doublons…
              </p>
            )}
            {verification.etat === "echec" && (
              <p className="text-xs text-muted-foreground">
                Doublons non vérifiés.
              </p>
            )}
            {depassePlafond && (
              <p className="typo-erreur-champ font-medium">
                {PLAFOND_LIGNES_IMPORT} contacts au plus par import : scindez le fichier.
              </p>
            )}
            {(verification.doublons.length > 0 || ecartees.length > 0 || nbEmailsVides > 0) && (
              <div className="max-h-32 overflow-auto rounded-lg border p-2 text-xs space-y-1.5">
                {verification.doublons.length > 0 && (
                  <div>
                    <p className="font-medium">
                      {compte(verification.doublons.length, "doublon non importé", "doublons non importés")} :
                    </p>
                    <ul className="list-disc pl-4 text-muted-foreground">
                      {verification.doublons.map((d) => <li key={d.rang}>{phraseDoublon(d)}</li>)}
                    </ul>
                  </div>
                )}
                {ecartees.length > 0 && (
                  <div>
                    <p className="font-medium">
                      {compte(ecartees.length, "ligne écartée", "lignes écartées")} :
                    </p>
                    <ul className="list-disc pl-4 text-muted-foreground">
                      {ecartees.map((e, i) => <li key={i}>{e.motif} : {e.extrait}</li>)}
                    </ul>
                  </div>
                )}
                {nbEmailsVides > 0 && (
                  <p>
                    <span className="font-medium">
                      {compte(nbEmailsVides, "email invalide", "emails invalides")}
                    </span>{" "}
                    : {nbEmailsVides > 1 ? "ces contacts entrent" : "ce contact entre"} sans email.
                  </p>
                )}
              </div>
            )}
            {/* `table-fixed` et des cellules qui tronquent : sans eux, un
                email long pousse le tableau au-delà de la modale et les
                lignes débordent par la droite. La valeur entière reste lisible au
                survol. */}
            <div className="max-h-64 overflow-auto border rounded-lg">
              <Table className="table-fixed w-full">
                <TableHeader><TableRow>
                  <TableHead className="w-[26%]">Nom</TableHead>
                  <TableHead className="w-[22%]">Prénom</TableHead>
                  <TableHead className="w-[22%]">Téléphone</TableHead>
                  <TableHead className="w-[30%]">Email</TableHead>
                </TableRow></TableHeader>
                <TableBody>{aImporter.map(({ l }) => (
                  <TableRow key={l.id}>
                    <TableCell className="truncate" title={l.nom}>{nomFamille(l.nom)}</TableCell>
                    <TableCell className="truncate" title={prenomAffiche(l.prenom)}>{prenomAffiche(l.prenom)}</TableCell>
                    <TableCell className="truncate text-muted-foreground" title={l.telephone}>
                      {l.telephone || "-"}
                    </TableCell>
                    <TableCell className="truncate" title={l.email}>{l.email || "-"}</TableCell>
                  </TableRow>
                ))}</TableBody>
              </Table>
            </div>
            {/* DIRE POURQUOI LE BOUTON EST GRIS : le conseiller se choisit à
                l'écran précédent, et rien d'autre ne le rappelle ici. Un bouton
                désactivé sans motif se lit comme une panne. */}
            {!conseillerChoisi && (
              <p className="text-xs font-medium text-foreground">
                Conseiller requis (étape précédente).
              </p>
            )}
          </div>
        )}
        {step === "done" && (
          <div className="py-8 text-center">
            <CheckCircle2 className="h-12 w-12 text-[hsl(var(--marque-success))] mx-auto mb-3" />
            <p className="text-lg font-semibold">
              {compte(rapportImport?.nb_importes ?? 0, "lead importé", "leads importés")}
            </p>
            {/* Ce que le serveur a écarté ou vidé, qu'aucun aperçu ne pouvait
                voir : `nb_emails_ignores`. */}
            {!!rapportImport?.nb_emails_ignores && (
              <p className="text-xs text-muted-foreground mt-2">
                {compte(rapportImport.nb_emails_ignores, "email invalide laissé vide", "emails invalides laissés vides")}.
              </p>
            )}
            {!!rapportImport?.doublons?.length && (
              <p className="text-xs text-muted-foreground mt-2">
                {compte(rapportImport.doublons.length, "doublon écarté", "doublons écartés")} à l'import.
              </p>
            )}
          </div>
        )}
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          {step === "upload" && (<><Button variant="outline" onClick={handleClose}>Annuler</Button><Button disabled={!rawData.trim()} onClick={() => void allerALApercu()}>Prévisualiser</Button></>)}
          {/* « Importer », le verbe nu : la modale s'appelle déjà « Importer des
              leads ». */}
          {step === "preview" && (<><Button variant="outline" onClick={() => { jetonVerification.current++; setStep("upload"); }} disabled={saving}>Retour</Button><Button onClick={handleImport} disabled={saving || aImporter.length === 0 || depassePlafond || !conseillerChoisi || verification.etat === "en_cours"} className="gap-1.5">{saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}Importer</Button></>)}
          {step === "done" && <Button onClick={handleClose}>Fermer</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
