/**
 * Ce qu'un écran de réglage de cabinet envoie au serveur : les valeurs
 * RÉELLEMENT changées, et rien d'autre.
 *
 * Les écrans de réglages suivent cette règle, par exemple les hypothèses de
 * calcul du bilan. Un défaut recalibré dans le code doit continuer de rattraper
 * les cabinets qui ne l'ont jamais touché ; envoyer le jeu complet les figerait
 * tous au premier enregistrement.
 *
 * Une seule fonction pour tous : deux copies auraient divergé au premier
 * ajustement, et l'écart se serait lu en base sous forme de surcharges fantômes.
 */

/**
 * `ecarts.concentration_support_pct` -> `{ecarts: {concentration_support_pct: v}}`.
 * Les deux serveurs fusionnent en profondeur sur deux niveaux, et n'acceptent
 * que cette forme.
 *
 * **UN CHAMP VIDÉ REND LA VALEUR À SON DÉFAUT** : il part en `null`, que le
 * serveur lit comme un effacement de la surcharge. Ignorer le champ vide
 * enfermait le cabinet dans le premier chiffre qu'il avait tapé.
 *
 * Une saisie illisible NE PART PAS : le champ garde ce que l'utilisateur a
 * tapé, le serveur n'a pas à arbitrer une faute de frappe.
 */
export function enSurcharges(
  saisies: Record<string, string>,
  initiales: Record<string, string>,
): Record<string, Record<string, number | null>> {
  const surcharges: Record<string, Record<string, number | null>> = {};
  for (const [chemin, valeur] of Object.entries(saisies)) {
    if (valeur === initiales[chemin]) continue;
    const [chapitre, cle] = chemin.split(".");
    if (!chapitre || !cle) continue;
    const vide = valeur.trim() === "";
    const nombre = Number(valeur);
    if (!vide && Number.isNaN(nombre)) continue;
    surcharges[chapitre] = {
      ...(surcharges[chapitre] ?? {}),
      [cle]: vide ? null : nombre,
    };
  }
  return surcharges;
}

/**
 * La même règle pour des réglages À CLÉS PLATES (les seuils LCB-FT) : seules les
 * valeurs changées partent, un champ vidé part en `null` (retour au défaut),
 * une saisie illisible ne part pas.
 */
export function enSurchargesPlates(
  saisies: Record<string, string>,
  initiales: Record<string, string>,
): Record<string, number | null> {
  const surcharges: Record<string, number | null> = {};
  for (const [cle, valeur] of Object.entries(saisies)) {
    if (valeur === initiales[cle]) continue;
    const vide = valeur.trim() === "";
    const nombre = Number(valeur.replace(",", ".").replace(/\s/g, ""));
    if (!vide && Number.isNaN(nombre)) continue;
    surcharges[cle] = vide ? null : nombre;
  }
  return surcharges;
}
