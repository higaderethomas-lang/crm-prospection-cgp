/**
 * La mention sous une
 * valeur proposée en grisé, à la forme du « Rendement calculé : X % · indicatif »
 * de la fenêtre d'assurance vie.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MentionAValider } from "@/components/commun/MentionAValider";
import { ModePresentationContext } from "@/components/commun/ModePresentation";

describe("MentionAValider", () => {
  it("l'origine, puis « · à valider » en italique, petit texte gris", () => {
    render(<MentionAValider testId="m">D'après la situation familiale</MentionAValider>);
    const mention = screen.getByTestId("m");
    expect(mention.textContent).toBe("D'après la situation familiale · à valider");
    expect(mention.className).toBe("text-xs text-muted-foreground");
    expect(screen.getByText("à valider").className).toBe("italic");
  });

  it("aValider faux : l'origine seule", () => {
    render(<MentionAValider testId="m" aValider={false}>Barème estimé : 30 %</MentionAValider>);
    expect(screen.getByTestId("m").textContent).toBe("Barème estimé : 30 %");
  });

  it("en « Présentation client », « à valider » (geste du CGP) se tait, l'origine reste", () => {
    render(
      <ModePresentationContext.Provider value>
        <MentionAValider testId="m">Estimé - projection non contractuelle</MentionAValider>
      </ModePresentationContext.Provider>,
    );
    expect(screen.getByTestId("m").textContent).toBe("Estimé - projection non contractuelle");
  });
});
