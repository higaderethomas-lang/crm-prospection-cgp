/**
 * LES RÈGLES TRANSVERSES de l'interface, gardées sur les sources : une règle
 * revenue par un merge ou une copie se voit ici, pas à l'usage.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const RACINE = join(__dirname, "..");

function sources(dossier: string = RACINE): string[] {
  return readdirSync(dossier).flatMap((nom) => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) return nom === "test" ? [] : sources(chemin);
    return /\.(ts|tsx)$/.test(nom) && !/\.test\.tsx?$/.test(nom) ? [chemin] : [];
  });
}

/** Les commentaires effacés, lignes gardées : une règle citée en commentaire n'est pas du code. */
const sansCommentaires = (texte: string) =>
  texte.replace(/\/\*[\s\S]*?\*\/|(^|[^:"'`])\/\/[^\n]*/g, (m) => m.replace(/[^\n]/g, " "));

const relatif = (chemin: string) => chemin.slice(RACINE.length + 1);
const ligneDe = (texte: string, indice: number) => texte.slice(0, indice).split("\n").length;

describe("la corbeille est grise partout", () => {
  it("aucune icône corbeille ne porte, ni son bouton, une couleur rouge", () => {
    const fautes = sources().flatMap((chemin) => {
      const texte = readFileSync(chemin, "utf8");
      return [...texte.matchAll(/<Trash2\b[^>]*>/g)].flatMap((m) => {
        const debut = Math.max(
          texte.lastIndexOf("<Button", m.index), texte.lastIndexOf("<button", m.index),
          texte.lastIndexOf("<DropdownMenuItem", m.index),
        );
        const morceau = texte.slice(debut >= 0 && m.index! - debut < 900 ? debut : m.index, m.index! + m[0].length);
        return /destructive|text-red-|bg-red-/.test(morceau) ? [`${relatif(chemin)}:${ligneDe(texte, m.index!)}`] : [];
      });
    });
    expect(fautes).toEqual([]);
  });

  it("la corbeille de la fiche ne supprime plus par la boîte du navigateur", () => {
    /* La confirmation est la fenêtre des actifs, `CorbeilleConfirmee`. */
    const fiche = sources().filter((c) => /components[\\/](crm|societe|commun)[\\/]|pages[\\/]FicheClient/.test(c));
    const fautes = fiche.filter((chemin) => {
      const texte = readFileSync(chemin, "utf8");
      return /window\.confirm\(/.test(texte);
    });
    expect(fautes.map(relatif)).toEqual([]);
  });
});

/* Le mot « Foyer » qui désigne le ménage reste : titre du bloc de l'état
   civil, en-tête qui nomme le foyer, colonnes de tableau (un foyer suivi). */
const FOYER_MENAGE = new Set([
  "components/crm/FoyerSituationFamiliale.tsx",
  "components/crm/BasculeFoyerEntete.tsx",
  "components/kpis/v3/SectionAnalyseV3.tsx",
  "components/kpis/v3/BlocsCohorteV3.tsx",
]);

describe("« Commun » comme détenteur, jamais « Foyer »", () => {
  it("aucune source hors du ménage n'écrit « Foyer » comme libellé seul", () => {
    const fautes = sources().flatMap((chemin) => {
      if (FOYER_MENAGE.has(relatif(chemin).replace(/\\/g, "/"))) return [];
      const texte = readFileSync(chemin, "utf8");
      return [...texte.matchAll(/["'`]Foyer["'`]|>\s*Foyer\s*</g)]
        .map((m) => `${relatif(chemin)}:${ligneDe(texte, m.index!)}`);
    });
    expect(fautes).toEqual([]);
  });
});

/* Un menu vide reste vide. Seuls restent les textes qui ne sont ni un
   titre de champ ni « Sélectionner » : un filtre de liste qui n'a pas d'autre
   nom, un menu d'action, un état qui a un sens (« Non assigné »), une consigne
   (« À poser pendant le rendez-vous »), un menu éteint qui dit pourquoi. Tout
   autre placeholder de menu échoue ici. */
const PLACEHOLDERS_PERMIS: Record<string, string[]> = {
  // Filtres de liste, sans autre libellé.
  "components/crm/BarreFiltresEquipe.tsx": ["Responsable Réseau", "Cabinet", "Conseiller"],
  "components/gamme/FondsSearchTool.tsx": ["Assureur", "Société de gestion", "Catégorie Quantalys"],
  "components/allocations/FondsSelector.tsx": ["Assureur", "Société de gestion", "Catégorie Quantalys"],
  "pages/AdminFondsStars.tsx": ["Société de gestion", "Catégorie Quantalys", "Disponibilité"],
  "pages/Administration.tsx": [
    "Filtrer par périmètre", "Filtrer par rôle", "Assigner un périmètre", "Rattacher un cabinet d'un autre périmètre",
  ],
  "components/admin-gamme/EspaceDocumentsAssureur.tsx": ["Contrat", "Type de document"],
  // Menus d'action.
  "components/cabinet/GestionLeads.tsx": ["Attribuer à…"],
  "components/operations/DetailOperation.tsx": ["Ajouter une pièce"],
  // États qui ont un sens, consignes, menu éteint.
  "components/crm/SelecteurConseillerFiche.tsx": ["Non assigné"],
  "components/crm/PiecesDossierSection.tsx": ["Sans type"],
  "components/crm/SelecteurHeureRdv.tsx": ["--"],
  "components/crm/DetailBien.tsx": ["{dynamique}"],
  "components/societe/AjouterBeneficiaireModal.tsx": ["{dynamique}"],
  "components/operations/DialogueNouvelleOperation.tsx": ["À poser pendant le rendez-vous"],
  "components/produits-structures/ModaleProduitStructure.tsx": ["À préciser"],
  "components/admin-gamme/ChoixUniversFonds.tsx": ["Aucune"],
  "components/suivi/AffaireSuiviDialog.tsx": ["Non renseigné", "Non renseignée", "Non rattaché"],
};

describe("un menu déroulant vide n'affiche aucun texte de remplacement", () => {
  it("aucun placeholder de menu hors de la liste permise", () => {
    const fautes = sources().flatMap((chemin) => {
      const nom = relatif(chemin).replace(/\\/g, "/");
      const texte = readFileSync(chemin, "utf8");
      return [...texte.matchAll(/<SelectValue\b([^>]*?)\/?>/gs)].flatMap((m) => {
        const attribut = /placeholder=(?:"([^"]*)"|\{)/.exec(m[1]);
        if (!attribut) return [];
        const valeur = attribut[1] ?? "{dynamique}";
        return (PLACEHOLDERS_PERMIS[nom] ?? []).includes(valeur) ? [] : [`${nom}:${ligneDe(texte, m.index!)} « ${valeur} »`];
      });
    });
    expect(fautes).toEqual([]);
  });

  it("un menu natif ne nomme pas son option vide (sauf tri des dépôts et états qui ont un sens)", () => {
    /* Permis : le tri des dépôts du cabinet (menus en ligne, sans autre nom),
       le niveau LCB-FT « du calcul », un agrément « Non renseignée ». */
    const permis = new Set([
      "components/conformite-cabinet/DepotGroupe.tsx", "components/crm/ControleLcbft.tsx",
      "components/conformite-cabinet/DeclarationAgrements.tsx",
    ]);
    const fautes = sources().flatMap((chemin) => {
      const nom = relatif(chemin).replace(/\\/g, "/");
      if (permis.has(nom)) return [];
      const texte = readFileSync(chemin, "utf8");
      return [...texte.matchAll(/<option value=""[^>]*>\s*[^<\s]/g)].map((m) => `${nom}:${ligneDe(texte, m.index!)}`);
    });
    expect(fautes).toEqual([]);
  });

  it("le menu partagé ne pose aucun placeholder par défaut", () => {
    const select = readFileSync(join(RACINE, "components/ui/select.tsx"), "utf8");
    expect(select).not.toMatch(/placeholder\s*=/);
  });
});

describe("un seul champ de date, JJ/MM/AAAA, sans calendrier du navigateur", () => {
  it("aucun champ de date, d'heure ou de date et heure natif", () => {
    const fautes = sources().flatMap((chemin) => {
      const texte = sansCommentaires(readFileSync(chemin, "utf8"));
      return [...texte.matchAll(/type=["'{](date|datetime-local|time|month|week)["'}]|type=\{[^}]*["'](date|datetime-local)["']/g)]
        .map((m) => `${relatif(chemin)}:${ligneDe(texte, m.index!)}`);
    });
    expect(fautes).toEqual([]);
  });
});
