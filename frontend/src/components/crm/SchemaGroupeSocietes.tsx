/**
 * Le schéma du groupe : qui détient qui, et ce qui remonte.
 *
 * Un « mapping » graphique des liens de détention et des flux entre
 * sociétés. Une liste de « détenue par » se lit ligne à
 * ligne ; une structure à trois étages ne se comprend qu'en la voyant, et
 * c'est justement le moment où le conseiller doit décider où placer le
 * travail.
 *
 * EN LECTURE SEULE, et dessiné à partir de ce qui est déjà saisi : rien ne se
 * déplace, rien ne se stocke. Une position de boîte enregistrée serait une
 * donnée de plus à tenir, qui ne dirait rien du patrimoine.
 *
 * DEUX TRAITS, DEUX SENS. Le plein porte la détention et son pourcentage ; le
 * pointillé dit qu'un flux remonte (dividendes, management fees, loyers,
 * compte courant), sans le chiffrer : il est saisi en texte libre, et un
 * schéma n'invente pas un montant qu'aucune case ne porte.
 *
 * SVG et non une librairie de graphe : la structure est un arbre de quelques
 * noeuds, et le rendu doit s'imprimer avec la fiche.
 */
import type { SocietePro } from "@/pages/FicheClient";
import {
  detentionsDe, profondeurDe, racinesDe, type RacineDetention,
} from "@/lib/groupe-societes";

const LARGEUR_BOITE = 168;
const HAUTEUR_BOITE = 52;
const ESPACE_H = 28;
/* 52 px de boîte et 76 px d'écart laisseraient 24 px de trait entre deux
   rangées : un pourcentage et une mention de flux n'y tiendraient pas sans
   entrer dans une boîte. L'écart est celui
   qu'il faut pour poser deux étiquettes sur un trait, pas un réglage
   d'esthétique. */
const ESPACE_V = 128;
const MARGE = 12;
/** Le décalage du trait de flux, pour qu'il ne se superpose pas au trait de
 *  détention qui relie les deux mêmes boîtes. */
const DECALAGE_FLUX = 14;
/** À quelle distance du trait se pose son étiquette, mesurée sur la normale
 *  et non sur l'axe des x : c'est ce qui la garde lisible aussi bien sur un
 *  trait vertical que sur une oblique. */
const ECART_ETIQUETTE = 13;
/** Ce qui doit rester libre entre un trait qui saute une rangée et les
 *  boîtes de cette rangée. Assez pour qu'on voie passer le trait à côté du
 *  bord, pas assez pour étaler le dessin. */
const ECART_TRAIT_BOITE = 16;
/** Combien de fois on décale avant d'abandonner : chaque décalage déplace
 *  les traits qui partent de la rangée, donc peut en démasquer un autre. Un
 *  groupe réel a trois ou quatre rangées ; la borne n'est là que pour
 *  qu'une structure tordue ne fasse pas boucler le rendu. */
const PASSES_DE_DECALAGE = 8;

/** Un nom trop long déborde de sa boîte : SVG ne coupe pas le texte tout
 *  seul, et un `<text>` qui dépasse se dessine par-dessus le voisin. */
function tronquer(valeur: string, limite: number): string {
  const propre = valeur.trim();
  if (propre.length <= limite) return propre;
  return `${propre.slice(0, limite - 1)}…`;
}

type Boite = {
  cle: string; nom: string; sousTitre: string; rangee: number;
  x: number; y: number;
};
/** Une boîte AVANT de connaître son abscisse : sa rangée, et son rang dans
 *  la rangée. */
type Pose = Omit<Boite, "x" | "y"> & { indice: number; total: number };

export function SchemaGroupeSocietes({
  societes, racineDe,
}: {
  societes: SocietePro[];
  /** QUI détient chaque société « en direct » : le membre que sa pastille
   *  désigne, ou le foyer (`racineDetention`, `pages/FicheClient`). */
  racineDe: (societe: SocietePro) => RacineDetention;
}) {
  /* LES RACINES occupent la rangée 0, côte à côte : une par membre du foyer
     qui détient quelque chose, et le foyer pour les sociétés communes
     (partir du seul premier membre dessinerait la société du conjoint comme
     la sienne). Une société détenue
     en direct est en rangée 1, sous une holding en rangée 2, et ainsi de
     suite. Les sociétés se désignent par leur RANG dans la liste et non par
     leur identifiant : une ligne ancienne peut ne pas en avoir, et
     le schéma doit la dessiner quand même. */
  const racines = racinesDe(societes, racineDe);
  const parProfondeur = new Map<number, number[]>();
  for (let rang = 0; rang < societes.length; rang += 1) {
    const profondeur = profondeurDe(societes, societes[rang]);
    parProfondeur.set(profondeur, [...(parProfondeur.get(profondeur) ?? []), rang]);
  }
  /* LES RANGÉES SE NUMÉROTENT PAR LEUR RANG parmi les profondeurs occupées,
     jamais par la profondeur elle-même : un cycle déjà écrit dans une fiche
     donne [2, 2] sans rangée 1, et le dessin, haut de deux rangées, poserait
     ses boîtes à la troisième, sous son propre bord. Même compaction que le
     document (`schema_detention.py`). */
  const parRangee = new Map<number, number[]>(
    [...parProfondeur.keys()].sort((a, b) => a - b)
      .map((profondeur, indice) => [indice + 1, parProfondeur.get(profondeur)!]),
  );
  const rangees = [...parRangee.keys()];
  if (societes.length === 0) return null;

  const parLigne = Math.max(1, racines.length, ...rangees.map((r) => parRangee.get(r)!.length));
  const largeurBase = MARGE * 2 + parLigne * LARGEUR_BOITE + (parLigne - 1) * ESPACE_H;
  const hauteur = MARGE * 2 + (rangees.length + 1) * HAUTEUR_BOITE
    + rangees.length * (ESPACE_V - HAUTEUR_BOITE);

  /* Le foyer se nomme « Commun » et dit qui il est en sous-titre ; une
     personne porte son nom. Même rendu que le document
     (`schema_detention.py`). */
  const poses: Pose[] = racines.map((racine, indice) => ({
    cle: `racine:${racine.cle}`,
    nom: racine.foyer ? "Commun" : tronquer(racine.libelle || "Le dirigeant", 22),
    sousTitre: racine.foyer ? tronquer(racine.libelle, 26) : "Personne physique",
    rangee: 0, indice, total: racines.length,
  }));
  for (const rangee of rangees) {
    const rangs = parRangee.get(rangee)!;
    rangs.forEach((rang, indice) => {
      const societe = societes[rang];
      poses.push({
        cle: String(rang),
        nom: tronquer(societe.nom || "Société sans nom", 22),
        sousTitre: tronquer(
          [societe.forme, societe.activite].filter((v) => v?.trim()).join(" · ") || "-",
          26,
        ),
        rangee, indice, total: rangs.length,
      });
    });
  }

  /* Chaque rangée est CENTRÉE sur la largeur totale : une rangée d'une seule
     société collée à gauche se lirait comme un décrochage de structure. Le
     décalage de sa rangée s'ajoute ensuite (voir plus bas). */
  const positionner = (decalages: number[]): Map<string, Boite> => new Map(
    poses.map((pose) => {
      const largeurRangee = pose.total * LARGEUR_BOITE + (pose.total - 1) * ESPACE_H;
      return [pose.cle, {
        ...pose,
        x: (largeurBase - largeurRangee) / 2 + pose.indice * (LARGEUR_BOITE + ESPACE_H)
          + decalages[pose.rangee],
        y: MARGE + pose.rangee * ESPACE_V,
      }];
    }),
  );

  /* UN TRAIT PAR LIEN DE DÉTENTION, et non par société : une SCI tenue
     à 95 % par la holding et à 5 % en direct reçoit deux
     flèches, l'une qui descend de la holding, l'autre de la personne
     physique. Le flux (pointillé), lui, est à la société : il ne se dessine
     que sur son lien principal. */
  const clesPosees = new Set(poses.map((p) => p.cle));
  const liens = societes.flatMap((societe, rang) =>
    detentionsDe(societe).map((lien, indiceLien) => {
      const rangDetenteur = lien.detenuPar
        ? societes.findIndex((s) => s.id === lien.detenuPar)
        : -1;
      return {
        societe,
        rang,
        cleDepuis: String(rang),
        cleVers: rangDetenteur >= 0 ? String(rangDetenteur) : `racine:${racineDe(societe).cle}`,
        parts: lien.parts,
        principal: indiceLien === 0,
      };
    }),
  ).filter((l) => clesPosees.has(l.cleDepuis) && clesPosees.has(l.cleVers));

  /* LES FLÈCHES QUI PARTENT DE LA MÊME BOÎTE SE RÉPARTISSENT sur son arête
     basse. Toutes accrochées au milieu, deux
     filles d'une même holding superposeraient leurs traits : on ne pourrait
     plus dire laquelle des deux porte quel pourcentage. */
  const departsPar = new Map<string, number[]>();
  liens.forEach(({ cleVers }, indice) => {
    departsPar.set(cleVers, [...(departsPar.get(cleVers) ?? []), indice]);
  });
  const abscisseDepart = (cleVers: string, indice: number, boite: Boite): number => {
    const fratrie = departsPar.get(cleVers) ?? [];
    const rangDansLaFratrie = fratrie.indexOf(indice);
    return boite.x + (LARGEUR_BOITE * (rangDansLaFratrie + 1)) / (fratrie.length + 1);
  };

  /** LA FLÈCHE DESCEND : elle part de l'arête
   *  basse du détenteur et pointe le haut de la société détenue. Le trait dit
   *  « X détient Y », dans le sens où on le lit sur un organigramme. */
  const tracer = (boites: Map<string, Boite>) => liens.map((lien, indice) => {
    const vers = boites.get(lien.cleVers)!;
    const depuis = boites.get(lien.cleDepuis)!;
    return {
      ...lien,
      x1: abscisseDepart(lien.cleVers, indice, vers),
      y1: vers.y + HAUTEUR_BOITE,
      x2: depuis.x + LARGEUR_BOITE / 2,
      y2: depuis.y,
      rangeeVers: vers.rangee,
      rangeeDepuis: depuis.rangee,
    };
  });

  /* AUCUNE FLÈCHE NE TRAVERSE UNE BOÎTE : une personne qui possède aussi une
     société sous une holding ne doit pas voir son trait traverser la boîte de
     la holding ; on décale les encadrés.

     Seul un trait qui SAUTE une rangée peut traverser quelque chose : entre
     deux rangées voisines, il n'y a aucune boîte à traverser. On décale donc
     la rangée sautée, entière, du côté le plus proche : la structure reste
     lisible (les rangées gardent leur ordre et leurs écarts internes), et le
     trait passe à côté. Décaler une rangée déplace les traits qui en
     partent, d'où les passes.

     Le couloir pris en compte est l'UNION des traits qui sautent la rangée :
     une rangée qui tiendrait pile entre deux d'entre eux sort quand même,
     plutôt que de compter sur un interstice de quelques pixels. */
  const decalages = new Array(rangees.length + 1).fill(0);
  let boites = positionner(decalages);
  for (let passe = 0; passe < PASSES_DE_DECALAGE; passe += 1) {
    const traits = tracer(boites);
    let decalee = false;
    for (const rangee of rangees) {
      const sauteurs = traits.filter((t) => t.rangeeVers < rangee && rangee < t.rangeeDepuis);
      if (sauteurs.length === 0) continue;
      const haut = MARGE + rangee * ESPACE_V;
      const abscisseA = (t: (typeof traits)[number], y: number) =>
        t.x1 + (t.x2 - t.x1) * ((y - t.y1) / (t.y2 - t.y1));
      const passages = sauteurs.flatMap((t) => [abscisseA(t, haut), abscisseA(t, haut + HAUTEUR_BOITE)]);
      const couloirGauche = Math.min(...passages) - ECART_TRAIT_BOITE;
      const couloirDroit = Math.max(...passages) + ECART_TRAIT_BOITE;
      const surLaRangee = [...boites.values()].filter((b) => b.rangee === rangee);
      const bordGauche = Math.min(...surLaRangee.map((b) => b.x));
      const bordDroit = Math.max(...surLaRangee.map((b) => b.x + LARGEUR_BOITE));
      if (bordDroit <= couloirGauche || bordGauche >= couloirDroit) continue;
      const versLaGauche = couloirGauche - bordDroit;
      const versLaDroite = couloirDroit - bordGauche;
      decalages[rangee] += -versLaGauche <= versLaDroite ? versLaGauche : versLaDroite;
      boites = positionner(decalages);
      decalee = true;
      break;
    }
    if (!decalee) break;
  }
  /* Le dessin se recadre sur ce qu'il contient : une rangée poussée à gauche
     sortirait du `viewBox`, et la place prise à droite doit être comptée. */
  const bordGauche = Math.min(...[...boites.values()].map((b) => b.x));
  if (bordGauche !== MARGE) {
    boites = new Map(
      [...boites].map(([cle, b]) => [cle, { ...b, x: b.x + MARGE - bordGauche }]),
    );
  }
  const largeur = Math.max(
    largeurBase,
    Math.max(...[...boites.values()].map((b) => b.x + LARGEUR_BOITE)) + MARGE,
  );
  const traits = tracer(boites);

  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 ${largeur} ${hauteur}`}
        width={largeur}
        height={hauteur}
        role="img"
        aria-label="Schéma de détention du groupe"
        className="max-w-full"
      >
        <defs>
          <marker id="fleche-detention" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="currentColor" className="text-muted-foreground" />
          </marker>
        </defs>

        {traits.map(({ societe, rang, cleVers, parts, principal, x1, y1, x2, y2 }, indice) => {
          const aUnFlux = principal && !!societe.remontees?.trim();
          /* L'étiquette se pose PERPENDICULAIREMENT au trait, jamais à un
             décalage fixe en x : sur un trait vertical, « 100 % » se poserait
             sur la pointe de la flèche, et sur un trait oblique le trait
             barrerait le texte. La normale suit
             la pente, donc l'étiquette s'écarte toujours du même côté et de
             la même distance, quelle que soit l'inclinaison. */
          const longueur = Math.hypot(x2 - x1, y2 - y1) || 1;
          const normaleX = -(y2 - y1) / longueur;
          const normaleY = (x2 - x1) / longueur;
          /* LE POURCENTAGE SE POSE DANS LE PREMIER ENTRE-RANGÉES, jamais au
             milieu du trait : une flèche qui saute une rangée (la personne
             physique vers une SCI tenue sous la holding) a son milieu
             DERRIÈRE une boîte de la rangée intermédiaire, et « 5 % » y
             disparaîtrait. À mi-hauteur du
             premier écart, l'étiquette reste entre deux rangées quelle que
             soit la longueur du trait ; sur un trait d'une rangée, c'est
             exactement le milieu. */
          const t = Math.min(0.5, ((ESPACE_V - HAUTEUR_BOITE) / 2) / Math.max(1, y2 - y1));
          const etiquette = (ecart: number, fraction = t) => ({
            x: x1 + (x2 - x1) * fraction + normaleX * ecart,
            y: y1 + (y2 - y1) * fraction + normaleY * ecart,
          });
          /* L'ÉTIQUETTE S'ÉLOIGNE DU TRAIT, elle n'est pas centrée sur son
             point d'ancrage : « remontées »
             fait une soixantaine de pixels, et centré à 14 px d'un trait
             vertical il le barrerait et recouvrirait « 100 % ». Sur la normale,
             côté `cote` (+1 le flux, -1 le pourcentage), le texte part du
             point vers l'extérieur ; presque horizontal, il reste centré. */
          const ancrage = (cote: 1 | -1): { textAnchor: "start" | "end" | "middle"; dx: number } => {
            const horizontal = normaleX * cote;
            if (horizontal > 0.35) return { textAnchor: "start", dx: 4 };
            if (horizontal < -0.35) return { textAnchor: "end", dx: -4 };
            return { textAnchor: "middle", dx: 0 };
          };
          return (
            <g key={`lien-${rang}-${cleVers}-${indice}`} className="text-muted-foreground">
              <line
                x1={x1} y1={y1} x2={x2} y2={y2}
                stroke="currentColor" strokeWidth="1.5"
                markerEnd="url(#fleche-detention)"
              />
              {parts.trim() && (
                <text
                  x={etiquette(-ECART_ETIQUETTE).x + ancrage(-1).dx} y={etiquette(-ECART_ETIQUETTE).y}
                  textAnchor={ancrage(-1).textAnchor} dominantBaseline="middle"
                  className="fill-current stroke-card" fontSize="11"
                  strokeWidth="3" paintOrder="stroke"
                >
                  {parts.trim().endsWith("%") ? parts.trim() : `${parts.trim()} %`}
                </text>
              )}
              {aUnFlux && (
                <>
                  {/* Le flux est une COURBE qui part et arrive aux mêmes
                      points que la détention, et bombe sur le côté. Un second
                      trait droit décalé démarrait, lui, à côté de son point
                      d'ancrage : sur une oblique, ce décalage le faisait
                      commencer À L'INTÉRIEUR de la boîte de départ. Une
                      courbe reste accrochée aux deux boîtes et ne peut donc
                      jamais y entrer. */}
                  <path
                    d={`M ${x1} ${y1} Q ${(x1 + x2) / 2 + normaleX * DECALAGE_FLUX * 2} ${(y1 + y2) / 2 + normaleY * DECALAGE_FLUX * 2} ${x2} ${y2}`}
                    fill="none" stroke="currentColor" strokeWidth="1"
                    strokeDasharray="4 3" opacity="0.7"
                  />
                  {/* Le sommet d'une quadratique est à mi-chemin de son point
                      de contrôle : l'étiquette s'y pose, sur la courbe et non
                      à côté d'elle. */}
                  <text
                    x={etiquette(DECALAGE_FLUX, 0.5).x + ancrage(1).dx} y={etiquette(DECALAGE_FLUX, 0.5).y}
                    textAnchor={ancrage(1).textAnchor} dominantBaseline="middle"
                    className="fill-current stroke-card" fontSize="10" opacity="0.8"
                    strokeWidth="3" paintOrder="stroke"
                  >
                    remontées
                  </text>
                </>
              )}
            </g>
          );
        })}

        {[...boites.values()].map((boite) => (
          <g key={boite.cle}>
            <rect
              x={boite.x} y={boite.y}
              width={LARGEUR_BOITE} height={HAUTEUR_BOITE} rx="8"
              className={boite.cle.startsWith("racine:")
                ? "fill-accent/10 stroke-accent"
                : "fill-card stroke-border"}
              strokeWidth="1"
            />
            <text
              x={boite.x + LARGEUR_BOITE / 2} y={boite.y + 21}
              textAnchor="middle" fontSize="12" fontWeight="500"
              className="fill-foreground"
            >
              {boite.nom}
            </text>
            <text
              x={boite.x + LARGEUR_BOITE / 2} y={boite.y + 37}
              textAnchor="middle" fontSize="10"
              className="fill-muted-foreground"
            >
              {boite.sousTitre}
            </text>
          </g>
        ))}
      </svg>
      <p className="text-xs text-muted-foreground mt-2">
        Plein : détention. Pointillé : flux.
      </p>
    </div>
  );
}
