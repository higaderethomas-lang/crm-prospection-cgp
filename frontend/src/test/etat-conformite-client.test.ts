/**
 * Conformité client : les étapes du
 * bandeau et les ronds des lignes sortent du même calcul.
 */
import { describe, expect, it } from "vitest";

import {
  couleurPastille, etapeDocument, etapeLcbft, phaseDuDossier,
  phraseManques, titreAvancement,
} from "@/lib/etat-conformite-client";
import type { DocumentGenere } from "@/lib/api-reglementaire";
import type { EtatLcbft } from "@/lib/api-lcbft";

const doc = (type: DocumentGenere["type"], statut: DocumentGenere["statut"]): DocumentGenere => ({
  id: `${type}-${statut}`, personne_id: "p1", type, contenu_html: null, statut,
  genere_le: "2026-11-26T09:00:00Z", finalise_le: "2026-11-26T09:00:00Z",
  signe_le: statut === "signe" ? "2026-11-27" : null,
  date_limite_signature: null, signataires: [], nb_signes: 0, nb_signataires: 0, en_retard: false,
});

const lcbft = (patch: Partial<EtatLcbft>): EtatLcbft => ({
  client: null, historique: [], requis: true, motifs: [], prefill: {}, ...patch,
});
const controle = { id: "c1", niveau: "normale", valide_le: "2026-11-27T10:00:00Z" } as never;

describe("les étapes de la conformité client", () => {
  it("le DER : à faire, puis fait dès qu'il est figé", () => {
    expect(etapeDocument("der", undefined)).toMatchObject({ rond: "a_faire", pret: false, manque: "générer le DER" });
    expect(etapeDocument("der", doc("der", "finalise"))).toMatchObject({ rond: "fait", pret: true, manque: null });
    expect(etapeDocument("der", doc("der", "refuse"))).toMatchObject({ rond: "a_faire", manque: "régénérer le DER" });
    // Parti : rien à préparer, le rond reste doré jusqu'à la signature.
    expect(etapeDocument("der", doc("der", "envoye_signature"))).toMatchObject({ rond: "en_cours", pret: true });
  });

  it("le bilan sous 100 % n'est pas prêt, même figé ; signé, il reste fait", () => {
    expect(etapeDocument("bilan_patrimonial", doc("bilan_patrimonial", "finalise"), { complet: false, pourcentage: 95 }))
      .toMatchObject({ rond: "en_cours", pret: false, manque: "compléter le bilan" });
    expect(etapeDocument("bilan_patrimonial", undefined, { complet: false, pourcentage: 95, duFoyer: true }).manque)
      .toBe("compléter le bilan du foyer");
    expect(etapeDocument("bilan_patrimonial", doc("bilan_patrimonial", "signe"), { complet: false }).rond).toBe("fait");
  });

  it("la LCB-FT ne compte que si elle sort ; un gel à lever la laisse en cours", () => {
    expect(etapeLcbft(lcbft({ requis: false }))).toBeNull();
    expect(etapeLcbft(lcbft({}))).toMatchObject({ rond: "a_faire", manque: "contrôler la LCB-FT" });
    expect(etapeLcbft(lcbft({ client: controle }))).toMatchObject({ rond: "fait", pret: true });
    expect(etapeLcbft(lcbft({
      client: controle,
      correspondances: [{ id: "x", statut: "a_lever" } as never],
    }))).toMatchObject({ rond: "en_cours", pret: false });
  });

  it("le bandeau : « 1 étape sur 3 prête » et ce qui manque, en clair", () => {
    const etapes = [
      etapeDocument("der", doc("der", "finalise")),
      etapeDocument("bilan_patrimonial", undefined, { complet: false, pourcentage: 95 }),
      etapeLcbft(lcbft({}))!,
    ];
    expect(titreAvancement(etapes)).toBe("1 étape sur 3 prête");
    expect(phraseManques(etapes)).toBe("Pour envoyer en signature : compléter le bilan et contrôler la LCB-FT.");
    expect(titreAvancement([etapes[1], etapes[2]])).toBe("Aucune étape prête");
    expect(titreAvancement([etapes[0]])).toBe("Prêt pour la signature");
  });

  it("la phase suit les documents, comme l'enveloppe d'avant", () => {
    const der = doc("der", "finalise");
    const pret = [etapeDocument("der", der)];
    expect(phaseDuDossier([der], pret)).toBe("pret");
    expect(phaseDuDossier([doc("der", "envoye_signature")], pret)).toBe("en_signature");
    expect(phaseDuDossier([doc("der", "signe")], pret)).toBe("signe");
    expect(phaseDuDossier([undefined], [etapeDocument("der", undefined)])).toBe("a_preparer");
  });

  it("la pastille d'un onglet : rouge sans rien de prêt, dorée en chemin, verte signée", () => {
    const rien = [etapeDocument("der", undefined)];
    expect(couleurPastille("a_preparer", rien)).toBe("alerte");
    expect(couleurPastille("a_preparer", [...rien, etapeDocument("der", doc("der", "finalise"))])).toBe("or");
    expect(couleurPastille("en_signature", rien)).toBe("or");
    expect(couleurPastille("signe", rien)).toBe("succes");
  });
});
