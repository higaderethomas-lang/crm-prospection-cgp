/**
 * UNE DATE DE NAISSANCE IMPOSSIBLE SE DIT SOUS LE CHAMP.
 *
 * Trois saisies : « 3000-12-31 » (naissance a venir), « 2025-02-29 » (jour
 * qui n'existe pas), « pas-une-date ». Sans signe, les trois passeraient en
 * 200, seraient stockees telles quelles, et ne descendraient jamais sur
 * `personne.date_naissance` - la colonne des anniversaires, du criblage
 * des gels et sanctions, et du rapport LCB-FT. Le conseiller croirait avoir
 * saisi une date.
 *
 * CE QUI N'EST PAS LE DEFAUT, et serait une regression s'il etait « corrige » :
 * l'enregistrement passe quand meme : « une naissance future est une
 * faute de saisie, traitee comme illisible et jamais un 422 qui bloquerait
 * toute la fiche ». La garde de ce cote-la est dans
 * `backend/tests/test_date_naissance_illisible.py`.
 *
 * CE QUI SE GARDE ICI : le SIGNE, et le fait qu'il dise le MEME critere que le
 * serveur. `dateNaissanceIso` seule ne connait pas le futur : « 3000-12-31 »
 * est un vrai jour du calendrier, l'ecran se tairait, le serveur la
 * jetterait. Un ecran qui ment sur ce que le serveur retient est pire qu'un
 * ecran muet.
 *
 * ET C'EST LE VRAI CHAMP QUI EST MONTE (`PersonneForm`), pas une copie de son
 * calcul : un test qui recopierait la formule de la note resterait vert
 * si la fiche cessait de l'afficher.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import {
  dateNaissanceIso, dateNaissanceRetenue, isoDepuisDate, noteDateNaissance,
} from "@/lib/date-locale";
import { PersonneForm, defaultPersonne, type PersonneData } from "@/pages/FicheClient";

const NON_LISIBLE = "Date non retenue : attendu JJ/MM/AAAA.";
const A_VENIR = "Date non retenue : naissance à venir.";

/** Le champ tel qu'il vit dans la fiche, avec son etat. */
function ChampMonte({ depart = "" }: { depart?: string }) {
  const [person, setPerson] = useState<PersonneData>({
    ...defaultPersonne, dateNaissance: depart,
  });
  return (
    <PersonneForm
      person={person}
      setPerson={(champ, valeur) => setPerson((p) => ({ ...p, [champ]: valeur }))}
    />
  );
}

const champ = () => screen.getByPlaceholderText("JJ/MM/AAAA");

const DEMAIN = isoDepuisDate(new Date(Date.now() + 86_400_000));

describe("la date de naissance impossible se dit sous le champ", () => {
  it("« 31/02/2000 » : l'ecran le dit A LA FRAPPE, sans attendre l'enregistrement", () => {
    render(<ChampMonte />);
    fireEvent.change(champ(), { target: { value: "31/02/2000" } });
    expect(screen.getByText(NON_LISIBLE)).toBeInTheDocument();
  });

  it("les lettres ne se saisissent plus : le champ reste vide, sans reproche", () => {
    render(<ChampMonte />);
    fireEvent.change(champ(), { target: { value: "pas-une-date" } });
    expect(champ()).toHaveValue("");
    expect(document.querySelector('[role="status"]')).toBeNull();
  });

  it("« 29/02/2025 » : la forme est bonne, le jour n'existe pas", () => {
    render(<ChampMonte />);
    fireEvent.change(champ(), { target: { value: "29/02/2025" } });
    expect(screen.getByText(NON_LISIBLE)).toBeInTheDocument();
  });

  it("« 31/12/3000 » : un vrai jour du calendrier, mais a venir", () => {
    /* LE CAS QUE `dateNaissanceIso` SEULE LAISSERAIT PASSER. Message distinct :
       « attendu JJ/MM/AAAA » n'aurait rien dit a corriger, le format est bon. */
    render(<ChampMonte />);
    fireEvent.change(champ(), { target: { value: "31/12/3000" } });
    expect(screen.getByText(A_VENIR)).toBeInTheDocument();
    expect(screen.queryByText(NON_LISIBLE)).not.toBeInTheDocument();
  });

  it("une date normale ne reproche rien, et le champ reste libre", () => {
    /* La moitie qui manque toujours aux gardes de ce genre : sans elle, une
       note affichee en permanence passerait pour un succes. */
    render(<ChampMonte />);
    fireEvent.change(champ(), { target: { value: "12/05/1986" } });
    expect(champ()).toHaveValue("12/05/1986");
    expect(document.querySelector('[role="status"]')).toBeNull();
  });

  it("un champ vide ne reproche rien", () => {
    render(<ChampMonte />);
    expect(document.querySelector('[role="status"]')).toBeNull();
  });

  it("la mention part des que la saisie est corrigee", () => {
    render(<ChampMonte depart="3000-12-31" />);
    expect(screen.getByText(A_VENIR)).toBeInTheDocument();
    fireEvent.change(champ(), { target: { value: "12/05/1986" } });
    expect(screen.queryByText(A_VENIR)).not.toBeInTheDocument();
  });
});

describe("le critere de l'ecran est celui du serveur", () => {
  it.each([
    "3000-12-31", DEMAIN, "2025-02-29", "pas-une-date", "99/99/9999",
    "31/02/2000", "29/02/2023", "12/1986", "12/05/86", "0/0/0000",
  ])("« %s » n'est pas retenue", (saisie) => {
    expect(dateNaissanceRetenue(saisie)).toBeUndefined();
    expect(noteDateNaissance(saisie)).toBeDefined();
  });

  it.each([
    ["12/05/1986", "1986-05-12"],
    ["1986-05-12", "1986-05-12"],
    ["12/5/1986", "1986-05-12"],
    /* Non complete des DEUX cotes : `datetime.strptime` l'accepte cote
       serveur, et l'ecran mentirait en le disant non retenu. */
    ["1986-5-12", "1986-05-12"],
    ["01/01/1930", "1930-01-01"],
    ["29/02/2024", "2024-02-29"],
    [isoDepuisDate(new Date()), isoDepuisDate(new Date())],
  ])("« %s » est retenue en %s", (saisie, attendue) => {
    expect(dateNaissanceRetenue(saisie)).toBe(attendue);
    expect(noteDateNaissance(saisie)).toBeUndefined();
  });

  /* Plus de 120 ans, c'est une faute de
     frappe (1880 pour 1980), meme borne qu'au serveur. « 0999-01-01 » y
     tombe aussi, et c'est la que l'annee completee compte : sans elle,
     « 999-01-01 » se comparait a la borne caractere a caractere et « 9 »
     passe apres « 1 ». */
  it.each(["01/01/1880", "0999-01-01"])("« %s » a plus de 120 ans", (saisie) => {
    expect(dateNaissanceRetenue(saisie)).toBeUndefined();
    expect(noteDateNaissance(saisie)).toBe("Date non retenue : plus de 120 ans.");
  });

  it("l'import garde sa propre regle : le futur y est NOMME, pas ignore", () => {
    /* `dateNaissanceIso` reconnait « 3000-12-31 » : la ligne part au serveur,
       qui la refuse en 422 en la nommant. Confondre les deux fonctions
       ferait disparaitre une ligne d'un fichier de 200 contacts sans un mot. */
    expect(dateNaissanceIso("3000-12-31")).toBe("3000-12-31");
    expect(dateNaissanceRetenue("3000-12-31")).toBeUndefined();
  });
});
