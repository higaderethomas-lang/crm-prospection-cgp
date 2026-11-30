/**
 * LA CARTE « DOCUMENTS » DE LA CONFORMITÉ CLIENT.
 *
 * Elle remplace, pour la fiche du client, l'enveloppe partagée
 * (`EnveloppeConformite`). Ce qui change est le dessin :
 *
 * - un BANDEAU en tête : l'état à gauche (« 1 étape sur 3 prête », la barre
 *   en segments, ce qui manque en clair), « Envoyer en signature » à droite,
 *   à taille normale, grisé tant que le dossier n'est pas prêt. En attente
 *   de signature, le bandeau se teinte d'or et dit qui a signé ; signé, il se
 *   teinte de vert et dit par qui et quand ;
 * - des LIGNES homogènes (`LigneConformite`) : DER, bilan patrimonial,
 *   contrôle LCB-FT ; pour un cabinet CIF, les conditions de la mission, la
 *   lettre de mission et la convention RTO (`DocumentsCifClient`). Le pourcentage du bilan et ses champs manquants
 *   (cliquables vers le champ) passent dans la phrase d'état de sa ligne :
 *   pas de ligne « Bilan patrimonial complet » à part.
 *
 * CE QUI NE CHANGE PAS : les gestes. La ligne entière d'un document ouvre son
 * atelier, « Générer » y
 * mène aussi, le wizard d'envoi (`EnveloppeSignatureWizard`), la garde
 * (`envoiBloque`), un bilan par foyer, le dépôt de l'exemplaire
 * signé, l'enveloppe en cours et ses quatre gestes (`EnveloppesEnCours`), la
 * consultation sans droit d'écriture (`useEcritureDossier`).
 *
 * UNE GARDE DE PLUS, ASSUMÉE : « Envoyer en signature » attend que toutes
 * les étapes soient prêtes - DER figé, bilan complet et figé, LCB-FT
 * contrôlée quand elle est due. Sinon le wizard s'ouvrirait sur un dossier
 * où manque le DER.
 */
import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, FileDown } from "lucide-react";

import {
  BoutonEnvoyerSignature, BoutonGenerer,
} from "@/components/commun/ActionsCommunes";
import { BoutonPdf } from "@/components/commun/BoutonsPdf";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { ApercuPdfDocument, CLE_APERCU_PDF } from "@/components/crm/ApercuPdfDocument";
import { ControleLcbft } from "@/components/crm/ControleLcbft";
import { DocumentReglementaireCard } from "@/components/crm/DocumentReglementaireCard";
import { BadgeAMettreAJour } from "@/components/crm/BadgeAMettreAJour";
import { DocumentsCifClient } from "@/components/crm/DocumentsCifClient";
import { EnTeteFenetreDocument } from "@/components/crm/EnTeteFenetreDocument";
import { EnveloppesEnCours } from "@/components/crm/EnveloppeEnCours";
import { clesEnveloppes, EnveloppeSignatureWizard } from "@/components/crm/EnveloppeSignatureWizard";
import { GestesDocument } from "@/components/crm/GestesDocument";
import {
  BandeauConformite, CarteConformite, CLASSE_GESTE_LIEN, LigneConformite, RondEtat, SegmentsEtapes,
} from "@/components/crm/LigneConformite";
import { versionsDuBilan } from "@/components/crm/VersionsBilanSignees";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader } from "@/components/ui/dialog";
import { clesCrm } from "@/hooks/useCrm";
import { useEtatLcbft } from "@/hooks/useLcbft";
import { useEcritureDossier } from "@/hooks/useMoi";
import { listerEnveloppes, type Enveloppe } from "@/lib/api-enveloppes";
import {
  listerDocumentsGeneres, ouvrirPdfDocument, telechargerPdfDocument,
  type DocumentGenere, type TypeDocumentReglementaire,
} from "@/lib/api-reglementaire";
import type { ChampManquant, Completude } from "@/lib/completude-bilan";
import {
  couleurPastille, etapeDocument, etapeLcbft, listeFrancaise, phaseDuDossier,
  phraseManques, titreAvancement, type Etape, type Phase,
} from "@/lib/etat-conformite-client";
import { dateMoyenne } from "@/lib/formats";

/** Les titres des lignes, ceux de la maquette. */
const TITRES: Partial<Record<TypeDocumentReglementaire, string>> = {
  der: "Document d'entrée en relation (DER)",
  bilan_patrimonial: "Bilan patrimonial",
};

/** Le bilan du foyer, quand il se prépare dans l'onglet de l'autre membre.
 * */
export interface BilanChez {
  porteurId: string;
  prenom: string;
  voir: () => void;
}

/** Même sélection que `DocumentReglementaireCard` et `EnveloppeConformite`,
 *  au caractère près : la version en cours (liste servie du plus récent au
 *  plus ancien), jamais un document d'acte. */
function documentDe(
  documents: DocumentGenere[] | undefined, type: TypeDocumentReglementaire,
): DocumentGenere | undefined {
  return documents?.find((d) => d.type === type);
}

/** « Régime matrimonial » devient « régime matrimonial » dans la phrase ; un
 *  sigle (« TMI ») garde ses capitales. */
function enMinuscule(libelle: string): string {
  return /^[A-ZÀ-Ý][a-zà-ÿ]/.test(libelle) ? libelle.charAt(0).toLocaleLowerCase("fr") + libelle.slice(1) : libelle;
}

/** Combien de manquants se lisent d'emblée : au-delà, la phrase se replie
 *  derrière « et n autres ». */
const MANQUANTS_VISIBLES = 3;

function ManquantsDuBilan({ completude, surChoisir }: {
  completude: Completude;
  surChoisir?: (m: ChampManquant) => void;
}) {
  const [tous, setTous] = useState(false);
  const { manquants } = completude;
  const montres = tous ? manquants : manquants.slice(0, MANQUANTS_VISIBLES);
  const reste = manquants.length - montres.length;
  return (
    <>
      Complété à {completude.global} %
      {manquants.length > 0 && (
        <>
          {" · "}{manquants.length > 1 ? "manquent" : "manque"} :{" "}
          {montres.map((m, i) => (
            <span key={m.cle}>
              {i > 0 && ", "}
              <span data-testid="manquant-bilan">
              {surChoisir ? (
                <button
                  type="button" onClick={() => surChoisir(m)}
                  className="text-left text-primary underline-offset-2 hover:underline"
                >
                  {enMinuscule(m.libelle)}
                </button>
              ) : enMinuscule(m.libelle)}
              </span>
            </span>
          ))}
          {reste > 0 && (
            <>
              {" "}
              <button
                type="button" onClick={() => setTous(true)}
                className="text-primary underline-offset-2 hover:underline"
              >
                et {reste} autre{reste > 1 ? "s" : ""}
              </button>
            </>
          )}
        </>
      )}
    </>
  );
}

/** L'aperçu d'un document figé, en fenêtre : la consultation sans droit
 *  d'écriture, comme la ligne de lecture de
 *  `DocumentReglementaireCard`. */
function FenetreApercu({ doc, titre, ouvert, fermer, telecharger, compteRendu }: {
  doc: DocumentGenere;
  titre: string;
  ouvert: boolean;
  fermer: () => void;
  telecharger: () => void;
  /** Le refus d'un téléchargement lancé de la fenêtre se dit DANS elle :
   *  sous la ligne, il serait caché derrière. */
  compteRendu: ReturnType<typeof useCompteRendu>["compteRendu"];
}) {
  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-w-4xl sm:max-w-4xl" aria-describedby={undefined}>
        <DialogHeader>
          <EnTeteFenetreDocument
            titre={titre}
            etat={doc.statut}
            date={doc.statut === "signe" ? doc.signe_le : null}
            actions={<BoutonPdf libelle="Télécharger" nomAccessible={`Télécharger ${titre}`} onClick={telecharger} />}
          />
        </DialogHeader>
        <CompteRendu valeur={compteRendu} />
        {ouvert && (
          <ApercuPdfDocument
            documentId={doc.id}
            title={titre}
            className="h-[70vh] w-full rounded-lg border border-border bg-white"
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

/** La ligne d'un document de la personne (DER) ou du foyer (bilan). */
function LigneDocument({
  personneId, type, doc, requete, etape, ouvrirAilleurs, lecture, ecritureDossier,
  completude, surChoisirManquant, titre, remplace, signatairesFoyer,
}: {
  personneId: string;
  type: "der" | "bilan_patrimonial";
  doc: DocumentGenere | undefined;
  requete: { isLoading: boolean; isError: boolean };
  etape: Etape;
  ouvrirAilleurs: () => void;
  lecture: boolean;
  ecritureDossier: boolean;
  completude?: Completude;
  surChoisirManquant?: (m: ChampManquant) => void;
  titre: string;
  /** La version signée que celle-ci remplace (bilan). */
  remplace?: DocumentGenere;
  /** « Mireille et Joris » : qui signe le bilan du foyer. */
  signatairesFoyer?: string;
}) {
  const qc = useQueryClient();
  const { compteRendu, refus } = useCompteRendu();
  const [apercu, setApercu] = useState(false);
  const bilan = type === "bilan_patrimonial";
  const complet = !bilan || !completude || completude.global === 100;
  const fige = !!doc && doc.statut !== "brouillon";
  const telecharger = () => {
    if (!doc) return;
    void telechargerPdfDocument(doc.id).catch((e) => refus(e, "Le PDF n'a pas pu être téléchargé."));
  };
  const exemplaireDepose = () => {
    if (doc) qc.removeQueries({ queryKey: [CLE_APERCU_PDF, doc.id] });
    void qc.invalidateQueries({ queryKey: clesCrm.documentsReglementaires(personneId) });
  };

  const foyer = bilan && signatairesFoyer ? ` · à signer par ${signatairesFoyer}` : "";
  let phrase: ReactNode;
  if (requete.isLoading) phrase = "Chargement…";
  else if (requete.isError) phrase = "État non lu";
  else if (doc?.statut === "signe") {
    phrase = `Signé le ${dateMoyenne(doc.signe_le)}${remplace ? ` · remplace la version du ${dateMoyenne(remplace.signe_le ?? remplace.genere_le)}` : ""}`;
  } else if (!complet && completude) {
    phrase = <><ManquantsDuBilan completude={completude} surChoisir={lecture ? undefined : surChoisirManquant} />{foyer}</>;
  } else if (doc?.statut === "envoye_signature") {
    phrase = `Envoyé en signature${doc.nb_signataires > 0 ? ` · ${doc.nb_signes} signature${doc.nb_signes > 1 ? "s" : ""} sur ${doc.nb_signataires}` : ""}`;
  } else if (doc?.statut === "refuse") {
    phrase = "Refusé par le client · à régénérer";
  } else if (doc?.statut === "finalise") {
    phrase = `${bilan ? "Complet · généré" : "Généré"} le ${dateMoyenne(doc.finalise_le ?? doc.genere_le)} · prêt à signer${foyer}`;
  } else if (doc?.statut === "brouillon") {
    phrase = "Brouillon, pas encore figé";
  } else {
    phrase = `${bilan && completude ? "Complet · pas encore généré" : "Pas encore généré"}${foyer}`;
  }

  /* LE GESTE : un seul, en mot. « Compléter » mène au premier champ qui
     manque (la phrase nomme les autres) ; « Générer » et « Ouvrir » mènent à
     l'atelier, comme la ligne entière ; « Télécharger » descend le signé. Le
     dépôt de l'exemplaire signé reste à côté quand le serveur le
     propose. En lecture, « Voir » ouvre l'aperçu en fenêtre.

     LES DEUX GESTES DU PDF RESTENT SUR LA LIGNE (l'ouvrir ou le
     télécharger, directement depuis la conformité client), en icônes devant
     le mot : l'onglet, et
     le téléchargement quand le mot n'est pas déjà « Télécharger ». */
  const icone = "h-8 w-8 shrink-0 p-0";
  const gestesPdf = !lecture && fige && doc && (
    <>
      <Button
        variant="outline" size="sm" className={icone}
        title={`Ouvrir ${titre} dans un nouvel onglet`} aria-label={`Ouvrir ${titre} dans un nouvel onglet`}
        onClick={() => void ouvrirPdfDocument(doc.id, titre).catch((e) => refus(e, "Le document n'a pas pu être ouvert."))}
      >
        <ExternalLink className="h-3.5 w-3.5" aria-hidden />
      </Button>
      {doc.statut !== "signe" && (
        <Button
          variant="outline" size="sm" className={icone}
          title={`Télécharger ${titre}`} aria-label={`Télécharger ${titre}`} onClick={telecharger}
        >
          <FileDown className="h-3.5 w-3.5" aria-hidden />
        </Button>
      )}
    </>
  );
  let geste: ReactNode = null;
  if (lecture) {
    geste = fige && (
      <Button variant="link" size="sm" className={CLASSE_GESTE_LIEN} aria-label={`Voir ${titre}`} onClick={() => setApercu(true)}>
        Voir
      </Button>
    );
  } else if (doc?.statut === "signe") {
    geste = (
      <Button variant="link" size="sm" className={CLASSE_GESTE_LIEN} aria-label={`Télécharger ${titre}`} onClick={telecharger}>
        Télécharger
      </Button>
    );
  } else if (!complet && doc?.statut !== "envoye_signature") {
    const premier = completude?.manquants[0];
    geste = (
      <Button
        variant="outline" size="sm" className="h-9 text-[13px]" aria-label={`Compléter ${titre}`}
        onClick={() => (premier && surChoisirManquant ? surChoisirManquant(premier) : ouvrirAilleurs())}
      >
        Compléter
      </Button>
    );
  } else if (fige) {
    geste = (
      <Button variant="link" size="sm" className={CLASSE_GESTE_LIEN} aria-label={`Ouvrir ${titre}`} onClick={ouvrirAilleurs}>
        Ouvrir
      </Button>
    );
  } else if (!requete.isLoading && !requete.isError) {
    geste = <BoutonGenerer precision={titre} variant="outline" onClick={ouvrirAilleurs} />;
  }

  return (
    <>
      <LigneConformite
        rond={etape.rond}
        libelleRond={doc?.statut === "signe" ? "Signé" : undefined}
        titre={titre}
        /* Signé avant un changement de statut du cabinet : le badge le
           signale, sans rien bloquer. */
        etat={doc?.a_mettre_a_jour ? <>{phrase} <BadgeAMettreAJour className="ml-1" /></> : phrase}
        onOuvrir={lecture ? (fige ? () => setApercu(true) : undefined) : ouvrirAilleurs}
        libelleOuvrir={titre}
        sous={<CompteRendu valeur={compteRendu} className="pt-1" />}
        geste={(
          <>
            {gestesPdf}
            {doc && !lecture && ecritureDossier && doc.depot_exemplaire_possible && (
              <GestesDocument
                documentId={doc.id} titre={titre} sansTelechargement
                depotExemplaire onExemplaireDepose={exemplaireDepose}
              />
            )}
            {geste}
          </>
        )}
        testId={`ligne-${type}`}
      />
      {doc && fige && (
        <FenetreApercu
          doc={doc} titre={titre} ouvert={apercu} fermer={() => setApercu(false)}
          telecharger={telecharger} compteRendu={compteRendu}
        />
      )}
    </>
  );
}

/** Le dernier instant de signature des documents de la personne. */
function derniereSignature(documents: (DocumentGenere | undefined)[]): string | null {
  const dates = documents.map((d) => d?.signe_le).filter((d): d is string => !!d);
  return dates.length > 0 ? dates.reduce((a, b) => (a > b ? a : b)) : null;
}

/** Qui a signé, qui n'a pas encore signé, sur l'enveloppe en cours. */
function phraseSignataires(enveloppe: Enveloppe | undefined): string | null {
  if (!enveloppe || enveloppe.signataires.length === 0) return null;
  const complet = (s: Enveloppe["signataires"][number]) => s.documents > 0 && s.signes === s.documents;
  const ont = enveloppe.signataires.filter(complet).map((s) => s.nom);
  const pasEncore = enveloppe.signataires.filter((s) => !complet(s)).map((s) => s.nom);
  const morceaux = [
    ont.length > 0 ? `${ont.length > 1 ? "Ont signé" : "A signé"} : ${listeFrancaise(ont)}` : null,
    pasEncore.length > 0 ? `${pasEncore.length > 1 ? "N'ont pas encore signé" : "N'a pas encore signé"} : ${listeFrancaise(pasEncore)}` : null,
  ].filter(Boolean);
  return `${morceaux.join(". ")}.`;
}

/** Ce que le bandeau, les lignes et la pastille d'onglet lisent : les mêmes
 *  documents, la même complétude, le même état LCB-FT, une seule dérivation
 *  (`lib/etat-conformite-client`). */
export interface ParametresDossierClient {
  personneId: string;
  types: TypeDocumentReglementaire[];
  envoiBloque?: string;
  completude?: Completude;
  bilanChez?: BilanChez;
  duFoyer?: boolean;
  morale?: boolean;
}

function useDossierClient({
  personneId, types, envoiBloque, completude, bilanChez, duFoyer = false, morale = false,
}: ParametresDossierClient) {
  const requete = useQuery({
    queryKey: clesCrm.documentsReglementaires(personneId),
    queryFn: () => listerDocumentsGeneres(personneId),
  });
  /* Le bilan du foyer vit sur le porteur : même clé que son onglet, aucune
     requête de plus quand il a déjà été lu. */
  const requetePorteur = useQuery({
    queryKey: clesCrm.documentsReglementaires(bilanChez?.porteurId ?? ""),
    queryFn: () => listerDocumentsGeneres(bilanChez!.porteurId),
    enabled: !!bilanChez,
  });
  const lcbft = useEtatLcbft(personneId);

  const documents = types.map((type) => documentDe(requete.data?.elements, type));
  const complet = completude ? completude.global === 100 : !envoiBloque;
  const pourcentage = completude?.global ?? 0;
  const etapes: Etape[] = [];
  const etapeDe: Partial<Record<TypeDocumentReglementaire, Etape>> = {};
  for (const [i, type] of types.entries()) {
    if (type !== "der" && type !== "bilan_patrimonial") continue;
    const etape = etapeDocument(type, documents[i], { complet, pourcentage, duFoyer });
    etapeDe[type] = etape;
    etapes.push(etape);
  }
  const bilanDuPorteur = documentDe(requetePorteur.data?.elements, "bilan_patrimonial");
  const etapeBilanChez = bilanChez
    ? etapeDocument("bilan_patrimonial", bilanDuPorteur, { complet, pourcentage, duFoyer: true })
    : null;
  if (etapeBilanChez) etapes.push(etapeBilanChez);
  const etapeLcb = etapeLcbft(lcbft.data);
  if (etapeLcb) etapes.push(etapeLcb);
  /* La garde garde son mot : sans complétude fournie, la phrase du blocage dit
     ce qui manque. */
  if (envoiBloque && !morale && !etapes.some((e) => e.cle === "bilan")) {
    etapes.push({ cle: "bilan", rond: "en_cours", pret: false, manque: "compléter le bilan" });
  }

  /* Une lecture LCB-FT refusée ne bloque pas le dossier : l'étape ne se
     compte pas (la ligne ne s'affiche pas non plus), comme avant. */
  /* Le bilan du foyer lu chez son porteur fait partie du compte : tant
     qu'il n'est pas lu, « générer le bilan du foyer » serait faux. */
  const charge = requete.isSuccess && !lcbft.isPending && (!bilanChez || requetePorteur.isSuccess);
  const illisible = requete.isError || (!!bilanChez && requetePorteur.isError);
  const phase: Phase = charge ? phaseDuDossier(documents, etapes) : "a_preparer";
  return {
    requete, documents, etapes, etapeDe, etapeBilanChez, bilanDuPorteur, charge, illisible, phase,
    envoiPossible: charge && phase === "pret" && !(envoiBloque && !morale),
  };
}

/** La pastille d'un onglet du foyer : la couleur de l'état de son membre. */
export function PastilleDossierClient(parametres: ParametresDossierClient) {
  const { etapes, phase, charge } = useDossierClient(parametres);
  const couleur = charge ? couleurPastille(phase, etapes) : null;
  const fond = couleur === "succes"
    ? "bg-[hsl(var(--marque-success))]"
    : couleur === "or"
      ? "bg-[hsl(var(--marque-gold))]"
      : couleur === "alerte" ? "bg-destructive" : "bg-muted";
  return <span aria-hidden data-pastille={couleur ?? "chargement"} className={`h-2 w-2 shrink-0 rounded-full ${fond}`} />;
}

export function DocumentsConformiteClient({
  personneId, nomPersonne, types, ouvertures, envoiBloque, completude, surChoisirManquant,
  bilanChez, duFoyer = false, signatairesFoyer, morale = false,
}: {
  personneId: string;
  /** Qui signe : le bandeau le nomme, le bouton d'envoi aussi (nom
   *  accessible, deux membres d'un foyer, deux boutons). */
  nomPersonne?: string;
  types: TypeDocumentReglementaire[];
  ouvertures: Partial<Record<TypeDocumentReglementaire, () => void>>;
  envoiBloque?: string;
  completude?: Completude;
  surChoisirManquant?: (m: ChampManquant) => void;
  bilanChez?: BilanChez;
  /** Le bilan est celui d'un foyer : sa ligne le dit. */
  duFoyer?: boolean;
  signatairesFoyer?: string;
  morale?: boolean;
}) {
  const ecritureDossier = useEcritureDossier();
  const lecture = !ecritureDossier;
  const [wizardOuvert, setWizardOuvert] = useState(false);

  const {
    requete, documents, etapes, etapeDe, etapeBilanChez, bilanDuPorteur, charge, illisible, phase, envoiPossible,
  } = useDossierClient({ personneId, types, envoiBloque, completude, bilanChez, duFoyer, morale });
  const enveloppes = useQuery({
    queryKey: clesEnveloppes.liste(personneId),
    queryFn: () => listerEnveloppes(personneId),
  });

  const elementsEnveloppes = enveloppes.data?.elements ?? [];
  const enveloppeEnCours = elementsEnveloppes.find((e) => e.statut === "envoyee");
  /* La DERNIÈRE enveloppe signée : la liste n'est pas triée pour nous. */
  const enveloppeSignee = elementsEnveloppes
    .filter((e) => e.statut === "signee")
    .reduce<Enveloppe | undefined>((recente, e) => (!recente || e.envoyee_le > recente.envoyee_le ? e : recente), undefined);

  let bandeau: ReactNode;
  if (phase === "signe") {
    const signataires = enveloppeSignee?.signataires.map((s) => s.nom) ?? [];
    const qui = signataires.length > 0 ? listeFrancaise(signataires) : nomPersonne;
    const quand = derniereSignature(documents);
    bandeau = (
      <BandeauConformite teinte="succes" testId="bandeau-conformite">
        <div className="flex items-center gap-3.5">
          <RondEtat etat="fait" libelle="Signé" taille={36} />
          <div className="min-w-0">
            <p className="text-[15px] font-semibold text-foreground">
              Signé{qui ? ` par ${qui}` : ""}{quand ? ` le ${dateMoyenne(quand)}` : ""}
            </p>
          </div>
        </div>
      </BandeauConformite>
    );
  } else if (phase === "en_signature") {
    const qui = phraseSignataires(enveloppeEnCours);
    bandeau = (
      <BandeauConformite teinte="or" testId="bandeau-conformite">
        <p className="text-[15px] font-semibold text-foreground">
          {enveloppeEnCours ? `Envoyé le ${dateMoyenne(enveloppeEnCours.envoyee_le)} · ` : ""}en attente de signature
        </p>
        {qui && <p className="mt-1 text-[13px] text-muted-foreground" data-testid="signataires-en-attente">{qui}</p>}
      </BandeauConformite>
    );
  } else {
    const manques = phraseManques(etapes);
    const nomsTypes = types.filter((t) => t === "der" || t === "bilan_patrimonial");
    const pret = phase === "pret";
    const phrasePret = nomsTypes.length > 1
      ? `Le DER et le bilan partent ensemble : ${nomPersonne ?? "le client"} reçoit un seul mail de signature.`
      : `${nomPersonne ?? "Le client"} reçoit un seul mail de signature.`;
    bandeau = (
      <BandeauConformite
        testId="bandeau-conformite"
        geste={!lecture && (
          <BoutonEnvoyerSignature
            precision={nomPersonne}
            disabled={!envoiPossible}
            className="disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100 disabled:shadow-none"
            onClick={() => setWizardOuvert(true)}
          />
        )}
      >
        <p className="text-[15px] font-semibold text-foreground" data-testid="titre-bandeau">
          {/* UNE LECTURE RATÉE N'EST PAS UN CHARGEMENT : « État non
              lu », comme la ligne, plutôt qu'un « Chargement… » sans fin. */}
          {charge ? titreAvancement(etapes) : illisible ? "État non lu" : "Chargement…"}
        </p>
        {charge && <SegmentsEtapes pretes={etapes.map((e) => e.pret)} />}
        {charge && (
          <p
            className="mt-2.5 text-[13px] text-muted-foreground"
            data-testid={pret ? "phrase-envoi" : "raison-envoi-bloque"}
          >
            {pret ? phrasePret : manques}
          </p>
        )}
      </BandeauConformite>
    );
  }

  return (
    <>
      <CarteConformite
        libelle={phase === "signe" ? "Documents signés" : "Documents à signer"}
        etiquette="Documents"
        bandeau={bandeau}
        /* Signé, le bandeau dit déjà par qui et quand : la ligne de
           l'enveloppe close le redirait juste dessous. Une enveloppe encore
           partie (documents signés par dépôt d'exemplaire) garde son
           pilotage. */
        apresBandeau={(phase !== "signe" || enveloppeEnCours) && elementsEnveloppes.length > 0 && (
          /* L'ENVELOPPE PARTIE se lit et se pilote ici (relancer, confirmer,
             refuser, annuler), sous le bandeau qui en dit l'état ; les closes
             y gardent leur ligne. */
          <div className="px-4 pt-4 sm:px-6">
            <EnveloppesEnCours personneId={personneId} />
          </div>
        )}
        testId="carte-documents-client"
      >
        {types.map((type, i) => {
          const ouvrir = ouvertures[type];
          if (type !== "der" && type !== "bilan_patrimonial") return null;
          /* Sans atelier où mener (une société sans `allerAuDER`), la carte
             générique d'avant, repliable : rien ne la remplace ici. */
          if (!ouvrir) {
            return (
              <div key={type} className="px-4 py-3 sm:px-6">
                <DocumentReglementaireCard
                  personneId={personneId} type={type} titre={TITRES[type] ?? type} replieParDefaut
                />
              </div>
            );
          }
          return (
            <LigneDocument
              key={type}
              personneId={personneId}
              type={type}
              doc={documents[i]}
              requete={requete}
              etape={etapeDe[type]!}
              ouvrirAilleurs={ouvrir}
              lecture={lecture}
              ecritureDossier={ecritureDossier}
              completude={type === "bilan_patrimonial" ? completude : undefined}
              surChoisirManquant={surChoisirManquant}
              titre={type === "bilan_patrimonial" && duFoyer ? "Bilan patrimonial du foyer" : TITRES[type] ?? type}
              remplace={type === "bilan_patrimonial" && documents[i]?.statut === "signe"
                ? versionsDuBilan(requete.data?.elements ?? []).filter((d) => d.statut === "signe")[1]
                : undefined}
              signatairesFoyer={type === "bilan_patrimonial" ? signatairesFoyer : undefined}
            />
          );
        })}
        {bilanChez && etapeBilanChez && (
          /* UN BILAN PAR FOYER : il se prépare dans l'onglet de
             celui qui le porte ; ici, sa ligne le dit et y mène. */
          <LigneConformite
            rond={etapeBilanChez.rond}
            libelleRond={bilanDuPorteur?.statut === "signe" ? "Signé" : undefined}
            titre="Bilan patrimonial du foyer"
            etat={`Un seul bilan pour le foyer, préparé dans l'onglet de ${bilanChez.prenom}${
              bilanDuPorteur?.statut === "signe"
                ? ` · signé le ${dateMoyenne(bilanDuPorteur.signe_le)}`
                : completude ? ` · complété à ${completude.global} %` : ""
            }`}
            onOuvrir={bilanChez.voir}
            libelleOuvrir={`Ouvrir le bilan du foyer chez ${bilanChez.prenom}`}
            geste={(
              <Button variant="link" size="sm" className={CLASSE_GESTE_LIEN} onClick={bilanChez.voir}>
                Voir chez {bilanChez.prenom}
              </Button>
            )}
            testId="ligne-bilan-chez"
          />
        )}
        {/* Sans `lecture` : le contrôle suit la règle du serveur
            (`peut_controler_lcbft`), le responsable conformité contrôle sans
            écrire le dossier. */}
        <ControleLcbft personneId={personneId} modele="lcbft_client" variante="conformite" />
        {/* Cabinet CIF : conditions de la mission, lettre de mission et
            convention RTO (facultative). Rien pour un cabinet COA seul. */}
        <DocumentsCifClient personneId={personneId} cabinetCif={requete.data?.cabinet_cif === true} />
      </CarteConformite>
      {wizardOuvert && (
        <EnveloppeSignatureWizard personneId={personneId} onOpenChange={setWizardOuvert} />
      )}
    </>
  );
}
