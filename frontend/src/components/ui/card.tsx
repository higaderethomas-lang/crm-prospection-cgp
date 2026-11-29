import * as React from "react";

import { cn } from "@/lib/utils";

const Card = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(({ className, ...props }, ref) => (
  // Carte de verre : blanc translucide sur le fond atmosphérique, liseré blanc
  // (--verre-bord), ombre verte diffuse. Le verre est porté ici, en utilities :
  // la classe composant `.marque-card` perdrait contre les utilities posées par
  // les écrans (pitfall documenté dans index.css). Une carte colorée par l'écran
  // (`bg-primary`) garde sa couleur sous « Réduire la transparence » : sinon
  // `solide:bg-card`, que tailwind-merge ne voit pas en conflit, la repeint en
  // blanc sous un texte clair.
  <div
    ref={ref}
    className={cn(
      "rounded-card border border-[color:var(--verre-bord)] bg-card/[0.85] text-card-foreground shadow-card",
      !/(^|\s)bg-/.test(className ?? "") && "solide:bg-card",
      className,
    )}
    {...props}
  />
));
Card.displayName = "Card";

const CardHeader = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn("flex flex-col space-y-1.5 p-6", className)} {...props} />
  ),
);
CardHeader.displayName = "CardHeader";

const CardTitle = React.forwardRef<HTMLParagraphElement, React.HTMLAttributes<HTMLHeadingElement>>(
  ({ className, ...props }, ref) => (
    // Taille alignée sur l'échelle du produit (`typo-card-title`, index.css).
    // Le défaut shadcn (`text-2xl`, 24 px) rendait tout titre de carte plus
    // gros que le titre de page (20 px) et écrasait les classes `typo-*`, qui
    // vivent dans `@layer components` et perdent contre une utility.
    // Interlignage et tracking : `leading-none` collait les deux lignes d'un
    // titre qui passe à la ligne, et `tracking-tight` (-0,025em) est un serrage
    // de grand titre ; à 16 px, Inter veut -0,011em.
    <h3 ref={ref} className={cn("text-base font-semibold leading-snug tracking-[-0.011em]", className)} {...props} />
  ),
);
CardTitle.displayName = "CardTitle";

const CardDescription = React.forwardRef<HTMLParagraphElement, React.HTMLAttributes<HTMLParagraphElement>>(
  ({ className, ...props }, ref) => (
    <p ref={ref} className={cn("text-sm text-muted-foreground", className)} {...props} />
  ),
);
CardDescription.displayName = "CardDescription";

const CardContent = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => <div ref={ref} className={cn("p-6 pt-0", className)} {...props} />,
);
CardContent.displayName = "CardContent";

const CardFooter = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn("flex items-center p-6 pt-0", className)} {...props} />
  ),
);
CardFooter.displayName = "CardFooter";

export { Card, CardHeader,  CardTitle,  CardContent };
