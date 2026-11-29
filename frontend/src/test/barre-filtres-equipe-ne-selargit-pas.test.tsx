/**
 * RESTREINDRE UN FILTRE NE DOIT JAMAIS ELARGIR LE RESULTAT.
 *
 * Constaté au navigateur, sur `/crm` : conseiller = Paul LEFORT,
 * 5 leads affiches ; puis cabinet = Cabinet Lefort, c'est-a-dire LE CABINET
 * DE CE MEME CONSEILLER ; la liste passe a 11. Le CGP croit resserrer son
 * perimetre et le voit s'ouvrir, sans qu'un mot le lui dise.
 *
 * CAUSE : les deux selecteurs amont remettaient leurs cadets a « Tous » de
 * facon inconditionnelle (`onCabinetChange("all")`, `onConseillerChange("all")`
 * dans leur `onValueChange`), alors que le seul cas legitime - le choix devenu
 * IMPOSSIBLE dans le nouveau perimetre - etait deja couvert par un effet, dix
 * lignes plus haut dans le meme fichier.
 *
 * CE QUI SE GARDE ICI, et les deux moities comptent :
 * 1. un choix qui reste POSSIBLE survit au resserrement (le defaut mesure) ;
 * 2. un choix devenu IMPOSSIBLE sort bien de lui-meme (sans quoi la
 *    correction laisserait un filtre qui ne correspond plus a rien, ce qui
 *    serait pire).
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BarreFiltresEquipe } from "@/components/crm/BarreFiltresEquipe";

const RESEAUX = [
  { id: "r1", nom: "Réseau Sud-Ouest" },
  { id: "r2", nom: "Réseau Nord" },
];
const CABINETS = [
  { id: "c1", nom: "Cabinet Lefort", reseau_id: "r1" },
  { id: "c2", nom: "Cabinet Estrade", reseau_id: "r1" },
  { id: "c3", nom: "Cabinet du Nord", reseau_id: "r2" },
];
const CONSEILLERS = [
  { id: "u1", nom: "LEFORT", prenom: "Paul", cabinet_ids: ["c1"] },
  { id: "u2", nom: "BOLTON", prenom: "Anthony", cabinet_ids: ["c1"] },
  { id: "u3", nom: "ESTRADE", prenom: "David", cabinet_ids: ["c2"] },
];

/** Monte la barre avec un état donné, et rend les trois rappels espionnés. */
function monter(etat: { reseauId: string; cabinetId: string; conseillerId: string }) {
  const onReseauChange = vi.fn();
  const onCabinetChange = vi.fn();
  const onConseillerChange = vi.fn();
  render(
    <BarreFiltresEquipe
      reseaux={RESEAUX as never}
      cabinets={CABINETS as never}
      conseillers={CONSEILLERS as never}
      reseauId={etat.reseauId}
      cabinetId={etat.cabinetId}
      conseillerId={etat.conseillerId}
      onReseauChange={onReseauChange}
      onCabinetChange={onCabinetChange}
      onConseillerChange={onConseillerChange}
    />,
  );
  return { onReseauChange, onCabinetChange, onConseillerChange };
}

/**
 * Ouvre un sélecteur Radix et choisit une option, AU CLAVIER.
 *
 * Radix ouvre son contenu au `pointerdown`, que jsdom ne simule pas ; la
 * flèche du bas, elle, l'ouvre aussi et fonctionne ici. Sans ce geste réel, le
 * test ne mesure QUE les effets et laisse passer intact un `onValueChange`
 * fautif - c'est exactement ce qui est arrivé à la première écriture de ce
 * fichier : les quatre cas restaient verts avec le défaut réintroduit.
 */
/* Les trois sélecteurs se désignent par leur RANG et non par un nom
   accessible : le déclencheur Radix n'en porte pas, il ne contient que la
   valeur choisie ou son texte de remplacement. L'ordre est celui de la
   cascade, qui est le sujet même du composant. */
const RANG = { reseau: 0, cabinet: 1, conseiller: 2 } as const;

async function choisir(rang: number, option: string) {
  const declencheur = screen.getAllByRole("combobox")[rang];
  fireEvent.keyDown(declencheur, { key: "ArrowDown" });
  const item = await screen.findByRole("option", { name: option });
  fireEvent.click(item);
}

describe("la barre de filtres d'équipe ne s'élargit jamais toute seule", () => {
  it("choisir le cabinet DU conseiller sélectionné ne le désélectionne pas", async () => {
    /* Le cas exact constaté : Paul LEFORT appartient à Cabinet Lefort,
       le cabinet qu'on vient de choisir. Il reste donc sélectionné, et la
       liste ne s'ouvre pas. */
    const { onConseillerChange, onCabinetChange } = monter({
      reseauId: "all", cabinetId: "all", conseillerId: "u1",
    });

    await choisir(RANG.cabinet, "Cabinet Lefort");

    expect(onCabinetChange).toHaveBeenCalledWith("c1");
    expect(onConseillerChange).not.toHaveBeenCalled();
  });

  it("choisir le réseau du cabinet et du conseiller sélectionnés ne les efface pas", async () => {
    /* Le même défaut un cran plus haut : le sélecteur de réseau effaçait le
       cabinet ET le conseiller, y compris quand le réseau choisi les contient
       tous les deux. */
    const { onReseauChange, onCabinetChange, onConseillerChange } = monter({
      reseauId: "all", cabinetId: "c1", conseillerId: "u1",
    });

    await choisir(RANG.reseau, "Réseau Sud-Ouest");

    expect(onReseauChange).toHaveBeenCalledWith("r1");
    expect(onCabinetChange).not.toHaveBeenCalled();
    expect(onConseillerChange).not.toHaveBeenCalled();
  });

  it("un conseiller devenu impossible sort de lui-même", async () => {
    /* L'autre moitié : David ESTRADE est chez Cabinet Estrade, on
       sélectionne Cabinet Lefort. Elle n'a plus sa place et doit partir,
       sinon le filtre affiché ne correspond plus à ce qui est demandé. */
    const { onConseillerChange } = monter({
      reseauId: "all", cabinetId: "c1", conseillerId: "u3",
    });
    await waitFor(() => expect(onConseillerChange).toHaveBeenCalledWith("all"));
  });

  it("un referentiel PAS ENCORE CHARGE n'efface rien", async () => {
    /* Le défaut trouvé en mesurant, après avoir mis le périmètre
       dans l'adresse : un rechargement pose le cabinet AVANT que sa liste ne
       soit arrivee. L'effet le trouvait alors absent - de la liste vide - et
       effacait un filtre parfaitement legitime, sous les yeux du conseiller.

       Une liste qui n'est pas encore la ne dit pas qu'un choix est impossible,
       elle ne dit rien du tout. */
    const onCabinetChange = vi.fn();
    const onConseillerChange = vi.fn();
    render(
      <BarreFiltresEquipe
        reseaux={[] as never}
        cabinets={[] as never}
        conseillers={[] as never}
        reseauId="r1"
        cabinetId="c1"
        conseillerId="u1"
        onReseauChange={vi.fn()}
        onCabinetChange={onCabinetChange}
        onConseillerChange={onConseillerChange}
      />,
    );
    await waitFor(() => expect(screen.getAllByRole("combobox")).toHaveLength(3));
    expect(onCabinetChange).not.toHaveBeenCalled();
    expect(onConseillerChange).not.toHaveBeenCalled();
  });

  it("un cabinet devenu impossible sort de lui-même", async () => {
    /* Cabinet du Nord n'appartient pas au réseau Sud-Ouest. */
    const { onCabinetChange } = monter({
      reseauId: "r1", cabinetId: "c3", conseillerId: "all",
    });
    await waitFor(() => expect(onCabinetChange).toHaveBeenCalledWith("all"));
  });

  it("un réseau absent du référentiel sort de l'adresse, sans emporter le cabinet", async () => {
    /* Le lien `?reseau=` d'un autre réseau, ouvert par un responsable qui ne
       voit que les siens. Le cabinet posé reste : il est de son périmètre. */
    const { onReseauChange, onCabinetChange } = monter({
      reseauId: "r-etranger", cabinetId: "c1", conseillerId: "all",
    });
    await waitFor(() => expect(onReseauChange).toHaveBeenCalledWith("all"));
    expect(onCabinetChange).not.toHaveBeenCalled();
  });
});
