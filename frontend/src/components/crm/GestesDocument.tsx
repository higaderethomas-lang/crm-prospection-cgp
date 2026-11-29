/**
 * Les deux gestes d'un document FIGÉ : l'ouvrir, le télécharger.
 *
 * En haut à droite, une icône pour ouvrir dans un autre onglet et une icône
 * avec un petit mot pour télécharger : depuis la conformité client, on peut
 * soit l'ouvrir, soit le télécharger.
 *
 * ÉCRITS UNE FOIS, RENDUS À DEUX ENDROITS : la ligne du document dans
 * l'enveloppe de conformité, et l'en-tête de son atelier. Deux copies
 * auraient fini par ne plus se comporter pareil - c'est exactement ce qui
 * est arrivé aux boutons PDF avant leur mise en commun (`BoutonsPdf`).
 *
 * ILS N'APPARAISSENT QUE SUR UN DOCUMENT QUI A UN PDF. Un brouillon n'en a
 * pas : le PDF naît à la finalisation. Proposer d'ouvrir ce qui
 * n'existe pas rendrait un 404 là où l'écran promettait un document.
 */
import { useRef, useState } from "react";
import { ExternalLink, Loader2, Upload } from "lucide-react";

import { Button } from "@/components/ui/button";
import { BoutonPdf } from "@/components/commun/BoutonsPdf";
import {
  deposerExemplaireSigne, ouvrirPdfDocument, telechargerPdfDocument,
} from "@/lib/api-reglementaire";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function GestesDocument({
  documentId, titre, sansOnglet = false, sansTelechargement = false, depotExemplaire = false, onExemplaireDepose,
}: {
  documentId: string;
  /** Le nom du document, pour les infobulles et les lecteurs d'écran : deux
   *  paires d'icônes voisines ne se distinguent que par là. */
  titre: string;
  /** N'offrir QUE le téléchargement (on télécharge, ou on clique et une
   *  modale permet de lire : pas besoin d'ouvrir ailleurs). Là où la
   *  RUBRIQUE ouvre déjà le
   *  document en fenêtre, l'onglet fait un troisième chemin vers la même
   *  page. */
  sansOnglet?: boolean;
  /** NI ONGLET NI TÉLÉCHARGEMENT, le dépôt seul (ligne de la conformité
   *  client) : la ligne porte déjà son geste, « Ouvrir » ou
   *  « Télécharger » ; le dépôt de l'exemplaire signé n'a pas d'autre place. */
  sansTelechargement?: boolean;
  /** Proposer le dépôt de l'exemplaire signé :
   *  sans Yousign, le document se signe sur papier, et « Télécharger »
   *  servait le PDF non signé. Le serveur dit quand le dépôt se propose
   *  (`depot_exemplaire_possible`). */
  depotExemplaire?: boolean;
  /** Après un dépôt réussi : la ligne relit son document, le geste
   *  disparaît (pas de phrase de succès, c'est la preuve). */
  onExemplaireDepose?: () => void;
}) {
  const [enCours, setEnCours] = useState<"ouvrir" | "telecharger" | "deposer" | null>(null);
  const champFichier = useRef<HTMLInputElement>(null);
  /* LE REFUS S'ÉCRIT SOUS LES DEUX BOUTONS. Il partait en
     `toastErreur` et aucun Toaster n'est monté : un PDF
     absent du bucket (404) ou un jeton expiré rendait un bouton qui tourne
     puis s'arrête, sans un mot. Ces deux gestes-là sont les plus exposés au
     silence : ils n'ont AUCUN effet visible à l'écran quand ils réussissent
     (un onglet s'ouvre, un fichier se pose), donc rien ne distingue le succès
     de l'échec.
     Aucun compte rendu de succès en revanche : l'onglet qui s'ouvre et le
     fichier qui descend sont la preuve, une phrase de plus les redirait. */
  const { compteRendu, refus, effacer } = useCompteRendu();

  const lancer = async (
    quoi: "ouvrir" | "telecharger" | "deposer",
    action: () => Promise<void>,
    echec: string,
  ) => {
    setEnCours(quoi);
    effacer();
    try {
      await action();
    } catch (e) {
      refus(e, echec);
    } finally {
      setEnCours(null);
    }
  };

  return (
    /* `items-end` et non `items-center` : les deux boutons gardent leur ligne,
       la phrase de refus se pose dessous alignée à droite. Les six emplacements
       de rendu la posent dans une ligne de titre où la place manque à côté. */
    <span className="flex shrink-0 flex-col items-end gap-1"><span className="flex items-center gap-1.5">
      {!sansOnglet && !sansTelechargement && (
      <Button
        variant="outline"
        size="sm"
        className="h-8 w-8 shrink-0 p-0"
        disabled={enCours !== null}
        title={`Ouvrir ${titre} dans un nouvel onglet`}
        aria-label={`Ouvrir ${titre} dans un nouvel onglet`}
        onClick={() =>
          void lancer("ouvrir", () => ouvrirPdfDocument(documentId, titre),
            "Le document n'a pas pu être ouvert.")}
      >
        {enCours === "ouvrir"
          ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
          : <ExternalLink className="h-3.5 w-3.5" />}
      </Button>
      )}
      {/* LE MOT EST TOUJOURS LÀ : le même bouton télécharger partout, avec
          l'icône et le mot, jamais plusieurs boutons pour la même action.
          Une variante en icône nue existait pour les lignes serrées : elle
          faisait deux boutons différents pour un même geste, selon l'écran.
          Elle est retirée - c'est le geste qui pose un fichier quelque part,
          et une icône seule ne dit pas où il atterrit. */}
      {/* LE BOUTON PARTAGÉ, PAS UNE COPIE : le bouton télécharger est le
          même pour tout le monde.

          Celui-ci était écrit à la main, en `h-8 px-2.5 text-xs` : plus petit
          que le `BoutonPdf` de ses trois voisines, sur la même carte et pour
          le même geste. C'est exactement ce que `BoutonPdf` existe pour
          éviter (une seule forme de bouton par action) ; il s'utilise donc
          ici aussi. */}
      {!sansTelechargement && <BoutonPdf
        libelle="Télécharger"
        nomAccessible={`Télécharger ${titre}`}
        enCours={enCours === "telecharger"}
        disabled={enCours !== null}
        onClick={() =>
          void lancer("telecharger", () => telechargerPdfDocument(documentId),
            "Le PDF n'a pas pu être téléchargé.")}
      />}
      {depotExemplaire && (
        <>
          <input
            ref={champFichier}
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            aria-label={`Exemplaire signé de ${titre}`}
            onChange={(e) => {
              const fichier = e.target.files?.[0];
              e.target.value = "";
              if (!fichier) return;
              void lancer("deposer", async () => {
                await deposerExemplaireSigne(documentId, fichier);
                onExemplaireDepose?.();
              }, "L'exemplaire signé n'a pas pu être déposé.");
            }}
          />
          <Button
            variant="outline"
            size="sm"
            className="h-8 gap-1.5 text-xs"
            disabled={enCours !== null}
            title={`Déposer l'exemplaire signé de ${titre}`}
            aria-label={`Déposer l'exemplaire signé de ${titre}`}
            onClick={() => champFichier.current?.click()}
          >
            {enCours === "deposer"
              ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
              : <Upload className="h-3.5 w-3.5" />}
            Déposer
          </Button>
        </>
      )}
      </span>
      <CompteRendu valeur={compteRendu} className="text-right" />
    </span>
  );
}
