import { describe, expect, it } from "vitest";
import { doitChangerMotDePasse, type Session } from "@/lib/auth";
import { validerNouveauMotDePasse } from "@/components/reglages/CarteCompte";

function session(doitChangerMdp: boolean): Session {
  return { jeton: "x.y.z", utilisateurId: "u1", expireLe: null, doitChangerMdp };
}

describe("doitChangerMotDePasse", () => {
  it("session null : false", () => {
    expect(doitChangerMotDePasse(null)).toBe(false);
  });

  it("drapeau à true : true", () => {
    expect(doitChangerMotDePasse(session(true))).toBe(true);
  });

  it("drapeau à false : false", () => {
    expect(doitChangerMotDePasse(session(false))).toBe(false);
  });
});

describe("validerNouveauMotDePasse", () => {
  it("trop court : message dédié", () => {
    expect(validerNouveauMotDePasse("actuel12", "court1", "court1")).toMatch(/8 caractères/);
  });

  it("confirmation différente : message dédié", () => {
    expect(validerNouveauMotDePasse("actuel12", "Nouveau-12", "autrechose")).toMatch(/confirmation/i);
  });

  it("identique à l'actuel : message dédié", () => {
    expect(validerNouveauMotDePasse("Actuel-12", "Actuel-12", "Actuel-12")).toMatch(/différent/i);
  });

  it("valide : null", () => {
    expect(validerNouveauMotDePasse("actuel12", "Nouveau-12", "Nouveau-12")).toBeNull();
  });
});
