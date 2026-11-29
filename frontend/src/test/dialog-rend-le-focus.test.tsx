/**
 * Une fenêtre ouverte au clavier puis fermée à Échap rendait le focus à la barre latérale, pas au bouton qui l'avait
 * ouverte. Les fenêtres de l'app sont en `open` contrôlé, sans
 * `DialogTrigger` : Radix ne connaît pas leur déclencheur et ne rend le focus
 * à personne. `DialogContent` retient l'élément qui avait le focus à
 * l'ouverture et le lui rend.
 */
import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  Dialog, DialogContent, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogTitle,
} from "@/components/ui/alert-dialog";

function FenetreControlee() {
  const [ouvert, setOuvert] = useState(false);
  return (
    <>
      <button type="button">Avant</button>
      <button type="button" onClick={() => setOuvert(true)}>Ajouter un cabinet</button>
      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent aria-describedby={undefined}>
          <DialogTitle>Ajouter un cabinet au réseau</DialogTitle>
          <input aria-label="Nom" />
        </DialogContent>
      </Dialog>
    </>
  );
}

describe("une fenêtre rend le focus à son déclencheur", () => {
  it("fenêtre contrôlée, fermée à Échap", async () => {
    render(<FenetreControlee />);
    const bouton = screen.getByRole("button", { name: "Ajouter un cabinet" });
    bouton.focus();
    fireEvent.click(bouton);
    const fenetre = await screen.findByRole("dialog");
    fireEvent.keyDown(fenetre, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(bouton);
  });

  it("fenêtre à DialogTrigger : le comportement de Radix est conservé", async () => {
    render(
      <Dialog>
        <DialogTrigger>Ouvrir</DialogTrigger>
        <DialogContent aria-describedby={undefined}>
          <DialogTitle>Titre</DialogTitle>
        </DialogContent>
      </Dialog>,
    );
    const declencheur = screen.getByRole("button", { name: "Ouvrir" });
    declencheur.focus();
    fireEvent.click(declencheur);
    const fenetre = await screen.findByRole("dialog");
    fireEvent.keyDown(fenetre, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(declencheur);
  });
});

/* Même défaut sur les confirmations. Les
   AlertDialog de l'app sont aussi en `open` contrôlé, sans
   `AlertDialogTrigger` : Échap rendait le focus au `body`. */
function ConfirmationControlee() {
  const [ouvert, setOuvert] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOuvert(true)}>Supprimer la proposition</button>
      <AlertDialog open={ouvert} onOpenChange={setOuvert}>
        <AlertDialogContent>
          <AlertDialogTitle>Supprimer la proposition</AlertDialogTitle>
          <AlertDialogDescription>Elle sera supprimée.</AlertDialogDescription>
          <AlertDialogCancel>Annuler</AlertDialogCancel>
          <AlertDialogAction>Supprimer</AlertDialogAction>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

describe("une confirmation rend le focus à son déclencheur", () => {
  it("confirmation contrôlée, fermée à Échap, focus initial sur Annuler", async () => {
    render(<ConfirmationControlee />);
    const bouton = screen.getByRole("button", { name: "Supprimer la proposition" });
    bouton.focus();
    fireEvent.click(bouton);
    const fenetre = await screen.findByRole("alertdialog");
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Annuler" })));
    fireEvent.keyDown(fenetre, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(document.activeElement).toBe(bouton);
  });
});
