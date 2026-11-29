import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

import { EditeurTexteRiche } from "@/components/crm/EditeurTexteRiche";

describe("EditeurTexteRiche", () => {
  it("affiche le contenu initial", () => {
    render(<EditeurTexteRiche contenu="<p>Texte initial.</p>" onChange={vi.fn()} />);
    expect(screen.getByText("Texte initial.")).toBeInTheDocument();
  });

  it("est en lecture seule quand demandé (document finalisé)", () => {
    render(
      <EditeurTexteRiche
        contenu="<p>Figé.</p>"
        onChange={vi.fn()}
        lecture_seule
      />,
    );
    const zone = screen.getByText("Figé.").closest('[contenteditable]');
    expect(zone).toHaveAttribute("contenteditable", "false");
  });

  // C1 : Tiptap 3 ignore l'option `editable` passée aux rendus suivants
  // (EditorInstanceManager.onRender réinjecte la valeur courante). C'est la
  // transition brouillon -> finalisé qui casse, pas le montage initial.
  it("passe en lecture seule quand la prop change (finalisation en cours de session)", () => {
    const { rerender } = render(
      <EditeurTexteRiche contenu="<p>Rédaction.</p>" onChange={vi.fn()} />,
    );
    expect(screen.getByText("Rédaction.").closest("[contenteditable]")).toHaveAttribute(
      "contenteditable",
      "true",
    );

    rerender(
      <EditeurTexteRiche contenu="<p>Rédaction.</p>" onChange={vi.fn()} lecture_seule />,
    );
    expect(screen.getByText("Rédaction.").closest("[contenteditable]")).toHaveAttribute(
      "contenteditable",
      "false",
    );
  });

  // `setEditable` émet un évènement `update` par défaut : sans le second
  // argument à false, la synchronisation ci-dessus déclencherait un onChange
  // au montage et à chaque finalisation, donc un PATCH d'un contenu inchangé
  // (rejeté en 409 sur un document déjà figé, avec toast rouge à la clé).
  it("ne signale aucune modification au montage ni au passage en lecture seule", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <EditeurTexteRiche contenu="<p>Rédaction.</p>" onChange={onChange} />,
    );
    expect(onChange).not.toHaveBeenCalled();

    rerender(
      <EditeurTexteRiche contenu="<p>Rédaction.</p>" onChange={onChange} lecture_seule />,
    );
    expect(onChange).not.toHaveBeenCalled();
  });

  // I4 : la hauteur minimale doit porter sur la zone éditable elle-même,
  // sinon le bas du cadre n'est pas une cible de clic.
  it("porte la hauteur minimale sur la zone éditable, pas sur le cadre", () => {
    render(<EditeurTexteRiche contenu="<p>Texte.</p>" onChange={vi.fn()} />);
    const zone = screen.getByText("Texte.").closest("[contenteditable]");
    expect(zone).toHaveClass("min-h-[200px]");
  });
});
