import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

// `whitespace-nowrap` : un badge coupé en deux lignes ("En cours de /
// souscription", "EUROSTOXX / 50") déforme la ligne du tableau et se lit comme
// un désalignement. Même règle que `.marque-badge` (index.css).
const badgeVariants = cva(
  "inline-flex items-center whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-transparent bg-secondary text-secondary-foreground",
        destructive: "border-transparent bg-destructive text-destructive-foreground",
        outline: "text-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

interface BadgeProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof badgeVariants> {}

// `forwardRef` : sans lui, un Badge posé en `asChild` d'un `TooltipTrigger`
// reçoit une ref qu'il ne peut pas porter. React le signale en boucle
// ("Function components cannot be given refs") et, faute d'ancre mesurable,
// Radix laisse l'infobulle repliée en 1x1 pixel hors écran : elle est dans le
// DOM, avec le bon texte, et invisible.
const Badge = React.forwardRef<HTMLDivElement, BadgeProps>(
  ({ className, variant, ...props }, ref) => (
    <div ref={ref} className={cn(badgeVariants({ variant }), className)} {...props} />
  ),
);
Badge.displayName = "Badge";

export { Badge,  };
