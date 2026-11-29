/**
 * LE CAPITAL EMPRUNTABLE, seul reste de ce fichier.
 *
 * Aucun champ de crédit ne se propose en grisé : capital, taux, durée et
 * date de début ne se tirent pas des autres champs. Un champ vide reste
 * vide, la mensualité et le capital restant dû ne se calculent qu'avec
 * taux, durée, capital emprunté et date de début saisis
 * (`mensualiteEtCrdCalculables`).
 */

/** Le capital que permet d'emprunter une mensualité disponible, à un
 *  taux de référence et sur N années (annuité constante, hors assurance). */
export function capitalEmpruntable(mensualiteDisponible: number, tauxPct: number, annees: number): number {
  if (mensualiteDisponible <= 0 || annees <= 0) return 0;
  const n = annees * 12;
  const i = tauxPct / 100 / 12;
  return i === 0 ? mensualiteDisponible * n : (mensualiteDisponible * (1 - (1 + i) ** -n)) / i;
}
