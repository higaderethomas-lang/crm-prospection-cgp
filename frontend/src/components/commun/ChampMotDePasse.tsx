import { useState } from "react";
import { Check, Circle, Eye, EyeOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Champ de mot de passe avec l'œil « voir / masquer » à droite, dans le
 *  champ. Le masquage est l'état de départ ; l'œil ne change que
 *  l'affichage, jamais la valeur. */
export default function ChampMotDePasse({
  id, value, onChange, autoComplete, className, required,
  "aria-invalid": ariaInvalid, "aria-describedby": ariaDescribedby,
}: {
  id: string;
  value: string;
  onChange: (valeur: string) => void;
  autoComplete: "current-password" | "new-password";
  className?: string;
  required?: boolean;
  /** Relayés à la case : un écran qui
   *  refuse le mot de passe doit pouvoir désigner la case fautive et la
   *  relier à son message, comme les autres champs. */
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <Input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        className={`pr-10 ${className ?? ""}`.trim()}
        value={value}
        onChange={(evenement) => onChange(evenement.target.value)}
        required={required}
        aria-invalid={ariaInvalid}
        aria-describedby={ariaDescribedby}
      />
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="absolute right-1 top-1/2 h-7 w-7 -translate-y-1/2 text-muted-foreground"
        aria-label={visible ? "Masquer le mot de passe" : "Afficher le mot de passe"}
        onClick={() => setVisible((v) => !v)}
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </Button>
    </div>
  );
}

/** Sous le champ Confirmation, garde en direct : dit si la confirmation
 *  correspond au nouveau mot de passe, pendant la frappe. Même forme de
 *  ligne que `CriteresMotDePasse` (`text-xs`, icône `h-3.5 w-3.5`,
 *  `data-rempli`). Rien tant que la confirmation est vide. */
export function AccordConfirmation({ nouveau, confirmation }: { nouveau: string; confirmation: string }) {
  if (confirmation === "") return null;
  const identique = confirmation === nouveau;
  return (
    <ul className="text-xs" role="list">
      <li
        data-rempli={identique ? "true" : "false"}
        className={`flex items-center gap-1.5 ${identique ? "text-muted-foreground" : "text-destructive"}`}
      >
        {identique
          ? <Check className="h-3.5 w-3.5 text-[hsl(var(--marque-success))]" aria-hidden />
          : <Circle className="h-3.5 w-3.5" aria-hidden />}
        {identique ? "Identique au nouveau mot de passe" : "Ne correspond pas au nouveau mot de passe"}
      </li>
    </ul>
  );
}
