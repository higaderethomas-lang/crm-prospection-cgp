/**
 * Guide de connexion de la boîte Gmail : les quatre écrans que Google
 * impose au CGP, en carousel, à côté du bouton de connexion. Tant que
 * l'application n'est pas vérifiée par Google (plafond de 100
 * utilisateurs), le parcours passe par un avertissement rouge qui fait
 * reculer : le guide existe pour qu'il ne fasse pas reculer.
 *
 * Texte seul : les captures d'écran de l'installation d'origine portaient
 * l'adresse de son éditeur et ont été retirées. Pour en remettre, ajouter un
 * champ `image` aux étapes et l'afficher sous la phrase.
 */
import { useEffect, useState } from "react";
import {
  Carousel, CarouselContent, CarouselItem, CarouselNext, CarouselPrevious,
} from "@/components/ui/carousel";
import type { CarouselApi } from "@/components/ui/carousel";
import { cn } from "@/lib/utils";

const ETAPES = [
  {
    titre: "Google affiche un avertissement",
    phrase: "Cliquez sur « Paramètres avancés ».",
  },
  {
    titre: "Poursuivez",
    phrase: "Cliquez sur le lien « Accéder à … (non sécurisé) » qui vient d'apparaître.",
  },
  {
    titre: "Choisissez votre boîte email",
    phrase: "Sélectionnez l'adresse email depuis laquelle vos emails partiront, puis « Continuer ».",
  },
  {
    titre: "Autorisez l'envoi et Google Drive",
    phrase: "Cochez « Envoyer des e-mails en votre nom » et la case Google Drive (le dossier "
      + "des documents du prospect), puis « Continuer ».",
  },
];

/** Numéro d'étape en deux chiffres : 1 se lit « 01 », comme le compteur. */
const deuxChiffres = (n: number) => String(n).padStart(2, "0");

export function GuideConnexionGoogle() {
  const [api, setApi] = useState<CarouselApi>();
  const [courante, setCourante] = useState(0);

  useEffect(() => {
    if (!api) return;
    const suivre = () => setCourante(api.selectedScrollSnap());
    suivre();
    api.on("select", suivre);
    return () => {
      api.off("select", suivre);
    };
  }, [api]);

  return (
    <div className="rounded-lg border bg-muted/30 p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Ce que Google va vous demander
      </p>
      <Carousel setApi={setApi} className="mt-3">
        <CarouselContent>
          {ETAPES.map((etape, i) => (
            <CarouselItem key={etape.titre}>
              <p className="font-mono text-xs text-muted-foreground">
                {deuxChiffres(i + 1)}
                <span className="opacity-40"> / {deuxChiffres(ETAPES.length)}</span>
              </p>
              <h3 className="mt-1 text-sm font-semibold">{etape.titre}</h3>
              <p className="mt-1 text-sm text-muted-foreground">{etape.phrase}</p>
            </CarouselItem>
          ))}
        </CarouselContent>
        <div className="mt-4 flex items-center justify-between">
          <div className="flex gap-1.5">
            {ETAPES.map((etape, i) => (
              <button
                key={etape.titre}
                type="button"
                onClick={() => api?.scrollTo(i)}
                aria-label={`Étape ${i + 1} : ${etape.titre}`}
                aria-current={i === courante}
                className={cn(
                  "h-1.5 w-1.5 rounded-full transition-colors",
                  i === courante ? "bg-accent" : "bg-muted-foreground/30",
                )}
              />
            ))}
          </div>
          <div className="flex gap-1">
            <CarouselPrevious
              className="static translate-y-0"
              aria-label="Étape précédente"
            />
            <CarouselNext className="static translate-y-0" aria-label="Étape suivante" />
          </div>
        </div>
      </Carousel>
    </div>
  );
}
