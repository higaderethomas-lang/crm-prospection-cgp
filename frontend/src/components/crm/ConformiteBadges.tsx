/**
 * Badge LCB-FT du client (statut de liste, gel des avoirs).
 */
/** LCB-FT : le statut de liste du client, servi par lot
 * par `GET /clients`. NUL = TIRET, jamais une croix : ni contrôle figé ni
 * correspondance, et le contrôle ne sort que s'il est dû - « à
 * une correspondance à lever ou retenue s'affiche avant le niveau. */
const BADGES_LCBFT: Record<string, { classe: string; libelle: string; titre?: string }> = {
  // « Normale »/« Renforcée » et non « Vigilance normale/renforcée » :
  // l'entête de colonne dit déjà LCB-FT, le préfixe
  // vivrait deux fois et ferait la colonne la plus large du tableau.
  normale: {
    classe: "marque-badge-success", libelle: "Normale",
    titre: "Vigilance normale",
  },
  renforcee: {
    classe: "marque-badge-warning", libelle: "Renforcée",
    titre: "Vigilance renforcée",
  },
  refus_propose: {
    classe: "marque-badge-destructive",
    libelle: "Refus proposé",
    titre: "Refus d'accompagnement proposé par le dernier contrôle LCB-FT",
  },
  correspondance_a_lever: {
    classe: "marque-badge-destructive",
    libelle: "Gel à lever",
    titre: "Correspondance au registre national des gels à lever",
  },
  correspondance_retenue: {
    classe: "marque-badge-destructive",
    libelle: "Gel retenu",
    titre: "Correspondance au registre national des gels retenue",
  },
};

export function BadgeLcbftClient({ statut }: { statut?: string | null }) {
  const badge = statut ? BADGES_LCBFT[statut] : undefined;
  if (!badge) return <span className="text-muted-foreground">-</span>;
  return (
    <span className={`marque-badge ${badge.classe} text-xs`} title={badge.titre}>
      {badge.libelle}
    </span>
  );
}
