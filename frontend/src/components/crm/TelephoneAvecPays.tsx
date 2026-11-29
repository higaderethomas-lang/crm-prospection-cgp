/**
 * Numéro de téléphone avec le drapeau du pays déduit de l'indicatif.
 * Drapeau seul (nom du pays en infobulle) :
 * compact dans les tableaux, pas de redesign de la colonne existante.
 * Le drapeau est le SEUL pictogramme du numéro : un combiné devant lui
 * redirait « téléphone » dans une
 * colonne déjà intitulée Téléphone. Numéro regroupé par paires
 * (`telephoneAffiche`).
 */
import { paysDepuisTelephone, telephoneAffiche } from "@/lib/telephone";

export function TelephoneAvecPays({ telephone }: { telephone?: string | null }) {
  const pays = paysDepuisTelephone(telephone);
  return (
    // whitespace-nowrap : un numéro coupé sur
    // deux lignes se lit mal et se compose faux ; la colonne s'élargit
    // plutôt que le numéro ne se plie.
    <span className="whitespace-nowrap">
      {pays && <span title={pays.nom} className="mr-1">{pays.drapeau}</span>}
      {telephoneAffiche(telephone) || "-"}
    </span>
  );
}
