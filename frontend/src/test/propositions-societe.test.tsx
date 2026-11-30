/**
 * Les propositions d'un rendez-vous de SOCIÉTÉ s'arbitrent dans SES onglets.
 *
 * L'analyse d'un rendez-vous a un second extracteur, propre à la personne
 * morale. Ce qu'elle n'a pas
 * pu écrire arrive en proposition, et une proposition s'arbitre là où le
 * champ se corrige - jamais dans un centre de tri global.
 *
 * DEUX TABLES, ET C'EST TOUT L'OBJET DU DRAPEAU `morale`. `horizonPlacement`
 * existe des deux côtés : sur une physique il se corrige dans les objectifs
 * du bilan, sur une société dans les objectifs de l'opération. Une seule
 * table aurait fait gagner l'une au détriment de l'autre, en silence.
 *
 * ET UN BÉNÉFICIAIRE EFFECTIF NE SE « CONFIRME » PAS : rien n'a été écrit
 * dans le bilan, le geste CRÉE une personne physique et sa liaison. Le
 * bouton doit le dire.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import {
  CHAMP_BENEFICIAIRE, libelleChampBilan, sectionDuChampBilan, valeurLisible,
} from "@/lib/champs-bilan";

const propositions = vi.fn();
vi.mock("@/hooks/useCrm", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/hooks/useCrm")>()),
  usePropositionsTranscript: () => propositions(),
  useActionPropositionTranscript: () => ({ mutate: vi.fn() }),
}));

import { BandeauPropositions } from "@/components/crm/BandeauPropositions";

function ligne(surcharges: Record<string, unknown> = {}) {
  return {
    id: "p1", champ: "codeApe", valeur: "6420Z", valeur_actuelle: null,
    citation: "on est en 6420Z", certitude: "affirme", statut: "a_confirmer",
    date_rdv: "2026-08-26", ...surcharges,
  };
}

function afficher(section: string, elements: unknown[], morale = true) {
  propositions.mockReturnValue({ data: { elements }, isFetching: false });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <BandeauPropositions
        personneId="soc-1"
        section={section as never}
        morale={morale}
      />
    </QueryClientProvider>,
  );
}

beforeEach(() => propositions.mockReset());

describe("La table des champs de la fiche société", () => {
  it("range chaque champ dans SON onglet", () => {
    expect(sectionDuChampBilan("codeApe", true)).toBe("societe-identite");
    expect(sectionDuChampBilan("tresorerieTotale", true)).toBe("societe-actifs");
    expect(sectionDuChampBilan("totalDettes", true)).toBe("societe-passifs");
    expect(sectionDuChampBilan("motsDuClient", true)).toBe("societe-objectifs");
    expect(sectionDuChampBilan(CHAMP_BENEFICIAIRE, true)).toBe(
      "societe-beneficiaires",
    );
  });

  it("la table société passe en premier, sans effacer celle de la physique", () => {
    /** La raison d'être du drapeau : une clé peut exister des deux côtés
     *  sans désigner le même onglet. `horizonPlacement` en était l'exemple
     *  avant de quitter la fiche société avec la ligne d'objectif unique ;
     *  la règle reste, et se vérifie sur
     *  `objectifsContrat`, que seule la société connaît. */
    expect(sectionDuChampBilan("objectifsContrat", true)).toBe("societe-objectifs");
    expect(sectionDuChampBilan("objectifsContrat", false)).toBeNull();
    expect(sectionDuChampBilan("horizonPlacement", false)).toBe("objectifs");
  });

  it("les champs d'une PHYSIQUE ne bougent pas", () => {
    // Le drapeau ajoute une table, il n'en retire aucune : un champ que la
    // société ne connaît pas retombe sur la table d'origine.
    expect(sectionDuChampBilan("personne1.nom", true)).toBe("etat-civil");
    expect(sectionDuChampBilan("liquidites", false)).toBe("patrimoine");
  });

  it("nomme les champs en français, et groupe les montants", () => {
    expect(libelleChampBilan("motsDuClient", true)).toBe("Dans les mots du client");
    expect(valeurLisible("tresorerieTotale", "600000", true)).toContain("600");
    // Sans le drapeau, le champ société n'a ni libellé ni format : c'est la
    // clé brute qui sort, jamais une valeur d'un autre écran.
    expect(libelleChampBilan("motsDuClient")).toBe("motsDuClient");
  });
});

describe("Le bandeau sur une fiche société", () => {
  it("ne montre que les propositions de l'onglet regardé", () => {
    afficher("societe-identite", [
      ligne(),
      ligne({ id: "p2", champ: "motsDuClient", valeur: "sécuriser la boîte" }),
    ]);

    expect(screen.getByText("Code APE")).toBeInTheDocument();
    expect(screen.queryByText("Dans les mots du client")).toBeNull();
  });

  it("un bénéficiaire effectif se CRÉE, il ne se confirme pas", () => {
    /** Rien n'a été écrit dans le bilan : « Confirmer » ferait croire qu'on
     *  valide une case déjà remplie, alors que le geste fait naître une
     *  fiche et sa liaison. */
    afficher("societe-beneficiaires", [
      ligne({
        id: "p3", champ: CHAMP_BENEFICIAIRE, valeur: "Seth KLARMAN · 60 %",
        certitude: "suppose",
      }),
    ]);

    expect(screen.getByText("Bénéficiaire effectif entendu")).toBeInTheDocument();
    expect(screen.getByText("Seth KLARMAN · 60 %")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Créer la fiche" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirmer" })).toBeNull();
  });

  it("un champ ordinaire garde « Confirmer »", () => {
    afficher("societe-identite", [ligne()]);

    expect(screen.getByRole("button", { name: "Confirmer" })).toBeInTheDocument();
  });
});
