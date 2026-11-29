/**
 * La portée d'un réglage du cabinet, à côté du titre de sa carte (seuils,
 * hypothèses, compte Youtrust).
 *
 * LE CABINET EST NOMMÉ. Un utilisateur
 * rattaché à plusieurs cabinets règle celui que le serveur retient pour lui
 * (`mentions_legales.cabinet_de`), et rien ne disait lequel : on lisait
 * « seul le titulaire peut modifier » sur un compte qu'on croyait être celui
 * de son propre cabinet. Le nom vient de la réponse du serveur, jamais d'une
 * déduction de l'écran ; sans nom servi, la marque reste celle d'avant.
 */
import { Badge } from "@/components/ui/badge";

export function MarqueToutLeCabinet({ cabinetNom }: { cabinetNom?: string | null }) {
  return (
    <Badge variant="secondary">
      {cabinetNom ? `Tout le cabinet : ${cabinetNom}` : "Tout le cabinet"}
    </Badge>
  );
}
