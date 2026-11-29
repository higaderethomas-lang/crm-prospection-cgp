/**
 * L'envoi en signature est parti SANS Yousign : aucun compte pour le cabinet, ou un compte à reconnecter. Le
 * serveur ne refuse pas, il envoie en signature constatée et le dit par le
 * champ `signature_electronique` de sa réponse. Écrit là où l'envoi a été
 * cliqué (pas de toast), sur le bandeau commun
 * d'avertissement.
 *
 * `<Link to>` (navigation interne, sans recharger la page), et ICI, dans `commun/` : le verrou
 * `liens-reglages-nomment-leur-onglet` exige que les liens de
 * `components/crm/` visent l'onglet Mails, et celui-ci vise Compte.
 */
import { Link } from "react-router-dom";

import Avertissement from "@/components/commun/Avertissement";

export function SignalSignatureElectronique({ message }: { message: string }) {
  return (
    <Avertissement>
      {message}{" "}
      <Link to="/reglages?section=compte&rubrique=signature-electronique" className="underline">
        Ouvrir les réglages de signature électronique
      </Link>
    </Avertissement>
  );
}
