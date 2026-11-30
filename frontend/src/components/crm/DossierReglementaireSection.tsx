/**
 * L'onglet « Conformité client » de la fiche : ce qui décrit LA PERSONNE et
 * se signe une fois pour toutes, quel que soit ce qu'on lui vend.
 *
 * Un seul endroit pour la conformité du client : c'est ailleurs dans la fiche
 * qu'on nourrit les données, c'est ici qu'elles se regroupent et que les envois
 * en signature partent. Ordre : les documents de conformité du client, puis le
 * contrôle LCB-FT, puis, pour un cabinet CIF seulement, les conditions de la
 * mission, la lettre de mission et la convention RTO (facultative) : la carte
 * Documents les rend (`DocumentsCifClient`), la liste des étapes n'en compte
 * aucun.
 *
 * Les questionnaires du client ont leur carte après celle des Documents : la
 * fiche la rend sous cette section (`RubriqueQuestionnaires`). Cette section ne
 * les rend pas : ils ne sont pas des documents générés.
 */
import type { ComponentProps } from "react";

import { EnTeteConformite } from "@/components/crm/EnTeteConformite";
import {
  DocumentsConformiteClient, PastilleDossierClient, type BilanChez,
} from "@/components/crm/DocumentsConformiteClient";
import { TYPE_REGLEMENTAIRE_PAR_TEMPLATE } from "@/lib/api-reglementaire";
import { DOCUMENTS_CLIENT } from "@/lib/api-types";
import type { ChampManquant, Completude } from "@/lib/completude-bilan";

/* La liste CLIENT, jamais recopiée :
   membres et ordre suivent `DOCUMENTS_CLIENT`. Ce qui a été
   retiré de la liste attendue (lettre de mission, QCT, ESG) ne se réclame
   plus, ses documents existants restant lisibles dans le Drive. */
const DOCUMENTS_PERSONNE = DOCUMENTS_CLIENT.map(
  (template) => TYPE_REGLEMENTAIRE_PAR_TEMPLATE[template],
  /* Le rapport LCB-FT en texte libre SORT de l'enveloppe (il faisait
     doublon). Sa place est prise par le CONTRÔLE LCB-FT, qui n'est pas un document
     signé par le client
     mais un engagement interne du conseiller : il ne compte donc pas parmi
     les documents attendus de l'enveloppe. */
).filter((type) => type !== "rapport_lcb_ft");

/** Les documents de l'onglet : sans le bilan pour une morale, et pour le
 *  membre d'un foyer qui ne le porte pas. */
function typesDuClient(sansBilan: boolean) {
  return sansBilan ? DOCUMENTS_PERSONNE.filter((type) => type !== "bilan_patrimonial") : DOCUMENTS_PERSONNE;
}

/** LA PASTILLE DE L'ONGLET D'UN MEMBRE (écran du foyer) : la
 *  couleur de l'état de SA conformité client, lue des mêmes props que sa
 *  section, donc du même calcul que son bandeau. */
export function PastilleConformiteClient({
  personneId, morale = false, bilanAilleurs = false, envoiBloque, completude, bilanChez, duFoyer = false,
}: Pick<
  ComponentProps<typeof DossierReglementaireSection>,
  "personneId" | "morale" | "bilanAilleurs" | "envoiBloque" | "completude" | "bilanChez" | "duFoyer"
>) {
  return (
    <PastilleDossierClient
      personneId={personneId}
      types={typesDuClient(morale || bilanAilleurs)}
      envoiBloque={morale ? undefined : envoiBloque}
      completude={morale ? undefined : completude}
      bilanChez={morale ? undefined : bilanChez}
      duFoyer={duFoyer}
      morale={morale}
    />
  );
}

export function DossierReglementaireSection({
  personneId, nomPersonne, allerAuBilan, allerAuDER, morale = false, bilanAilleurs = false, envoiBloque,
  completude, surChoisirManquant, bilanChez, duFoyer = false, signatairesFoyer, sansEnTete = false,
}: {
  personneId: string;
  /** Le nom de qui signe : le bandeau de la carte Documents le nomme
   *  (« Bastien Garnier reçoit un seul mail de signature ») et le bouton
   *  d'envoi le porte dans son nom accessible (deux membres d'un foyer, deux
   *  boutons). La fiche le connaît ; le relire ici ferait une requête pour
   *  rien. */
  nomPersonne?: string;
  /** Ouvrir l'atelier du bilan. Le bilan est le seul document de
   *  l'enveloppe qui ne se rédige pas : il se COMPOSE depuis la fiche, et ce qu'on
   *  fait avant de le générer, c'est compléter ce qui manque. D'où un renvoi et
   *  pas un éditeur. */
  allerAuBilan?: () => void;
  /** Ouvrir l'atelier du DER, comme celui du bilan patrimonial. Branché
   *  aussi sur la fiche société : sa matière vient de la fiche du CABINET, jamais
   *  de la personne - rien n'y distingue une morale. */
  allerAuDER?: () => void;
  /** UNE SOCIÉTÉ N'A PAS DE BILAN PATRIMONIAL. Le document parle de
   *  retraite, de foyer et d'objectifs de vie ; sur une morale il rendrait un
   *  formulaire vide avec le nom de la société sur la couverture. Le serveur le
   *  refuse désormais (409 `personne_morale`) - l'écran ne doit pas proposer un
   *  geste qui échoue, ni compter ce document dans les étapes. */
  morale?: boolean;
  /** UN BILAN PAR FOYER (écran du foyer) : le
   *  bilan du foyer se génère et part en signature depuis l'onglet de celui
   *  qui le porte, jamais une seconde fois depuis l'onglet de l'autre
   *  membre. Cet onglet-là n'a pas la ligne du bilan à fabriquer ; il a, avec
   *  `bilanChez`, une ligne qui le dit et y mène. La garde d'envoi reste : un
   *  bilan du foyer incomplet ne part pas d'ici non plus. */
  bilanAilleurs?: boolean;
  /** Le porteur du bilan du foyer et la bascule vers son onglet (« Voir chez
   *  <prénom> »), sur l'onglet de l'autre membre. */
  bilanChez?: BilanChez;
  /** Le bilan sous 100 % de complétude ne part pas en signature. */
  envoiBloque?: string;
  /** La complétude du bilan : son pourcentage et ses champs manquants se
   *  lisent dans la phrase d'état de la ligne du bilan. */
  completude?: Completude;
  /** Mène au champ manquant (bonne étiquette, champ à l'écran). */
  surChoisirManquant?: (manquant: ChampManquant) => void;
  /** Le bilan est celui d'un foyer : sa ligne s'appelle « Bilan patrimonial
   *  du foyer » et dit qui le signe (`signatairesFoyer`). */
  duFoyer?: boolean;
  signatairesFoyer?: string;
  /** L'écran du foyer pose l'en-tête une fois, au-dessus des onglets. */
  sansEnTete?: boolean;
}) {
  /* Pas de ligne de bilan à fabriquer : une morale n'en a pas, et le membre
     d'un foyer qui ne le porte pas le voit chez l'autre. */
  const sansBilan = morale || bilanAilleurs;
  /* Sur l'écran du foyer, la section est déjà nommée au-dessus des onglets :
     pas une seconde région du même nom. */
  const Conteneur = sansEnTete ? "div" : "section";
  return (
    <Conteneur aria-label={sansEnTete ? undefined : "Conformité client"} className="space-y-3">
      {/* LA MARQUE SUR LE TITRE : la date ne
          se saisit pas, le serveur retient le plus récent des actes qui
          prouvent un point de conformité client et la marque la porte en
          infobulle. Le titre est hors des cartes, comme celui du produit
          (`EnTeteConformite`). */}
      {!sansEnTete && (
        <EnTeteConformite titre="Conformité client" />
      )}
      {/* PLUS DE SÉLECTEUR DE SUPPORT DE REMISE. La colonne
          (`personne.support_communication`, migration 0153), son API et le rendu
          du DER restent en place : si le point revient, il suffit de remonter un
          contrôle. */}
      <DocumentsConformiteClient
        personneId={personneId}
        nomPersonne={nomPersonne}
        types={typesDuClient(sansBilan)}
        /* LE BILAN ET LE DER NE SE RÉDIGENT PAS DANS LEUR LIGNE : ils se
           composent depuis la fiche et se fabriquent dans leur
           atelier. La ligne entière y mène. */
        ouvertures={{
          ...(allerAuBilan && !sansBilan ? { bilan_patrimonial: allerAuBilan } : {}),
          ...(allerAuDER ? { der: allerAuDER } : {}),
        }}
        envoiBloque={morale ? undefined : envoiBloque}
        completude={morale ? undefined : completude}
        surChoisirManquant={surChoisirManquant}
        bilanChez={morale ? undefined : bilanChez}
        duFoyer={duFoyer}
        signatairesFoyer={signatairesFoyer}
        morale={morale}
      />
    </Conteneur>
  );
}

