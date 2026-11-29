/**
 * Le DRIVE du client, sur son portail : ses documents, notamment les
 * résumés des questionnaires une fois qu'ils ont été faits.
 *
 * IL N'AFFICHE QUE CE QUE LE SERVEUR LUI DONNE, et ne filtre rien lui-même :
 * la liste blanche vit au serveur, parce qu'un filtre d'écran se
 * contourne en lisant l'API. Le composant range et nomme, il n'autorise pas.
 *
 * MUET QUAND IL EST VIDE : un client qui n'a encore ni document ni
 * questionnaire validé n'a pas besoin d'une carte qui lui dit qu'il n'a rien.
 */
import { useEffect, useState } from "react";
import { Download, FolderOpen } from "lucide-react";
import { SqueletteLignes } from "@/components/commun/Squelettes";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  lireDriveDepot, messageDepot, telechargerDuDriveDepot,
  type LigneDriveDepot,
} from "@/lib/api-depot-public";
import { dateCourte } from "@/lib/formats";

/** Le titre de chaque famille, dans l'ordre du serveur. */
const TITRES: Record<string, string> = {
  /* « De votre conseiller » et non « Vos documents » : ces documents (entrée
     en relation, lettre de mission, bilan signé) lui sont REMIS, il
     ne les a pas déposés. Le titre dit d'où vient le document, ce qui est la
     question qu'on se pose devant une liste mêlée. */
  document: "Documents de votre conseiller",
  piece: "Vos pièces déposées",
};

export default function DriveDepot({
  jeton,
  tourDeDepot = 0,
}: {
  jeton: string;
  /** Change à chaque lot déposé sur la page : la liste se relit (sinon la
   *  pièce déposée n'apparaîtrait qu'après un F5). */
  tourDeDepot?: number;
}) {
  const [lignes, setLignes] = useState<LigneDriveDepot[] | null>(null);
  const [echec, setEchec] = useState(false);
  /* Le refus du DERNIER téléchargement, avec la ligne qu'il concerne : deux
     messages à la fois ne se lisent pas, et un message sans sa ligne ne dit
     pas quel document a échoué. */
  const [refus, setRefus] = useState<{ id: string; message: string } | null>(null);

  useEffect(() => {
    let vivant = true;
    lireDriveDepot(jeton)
      .then((reponse) => vivant && setLignes(reponse.elements))
      /* Un drive qui ne charge pas n'empêche PAS de déposer ses pièces : la
         page garde son geste principal, et l'échec se dit sans bloquer. */
      .catch(() => vivant && setEchec(true));
    return () => {
      vivant = false;
    };
  }, [jeton, tourDeDepot]);

  if (echec) {
    return (
      <p className="text-sm text-muted-foreground">
        Vos documents n'ont pas pu être chargés.
      </p>
    );
  }
  if (lignes === null) {
    return (
      <SqueletteLignes lignes={3} libelle="Chargement de vos documents…" />
    );
  }
  if (lignes.length === 0) return null;

  const familles = [...new Set(lignes.map((l) => l.categorie))];

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <FolderOpen className="h-4 w-4 text-accent" />Vos documents
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {familles.map((famille) => (
          <div key={famille} className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">
              {TITRES[famille] ?? famille}
            </p>
            <ul>
              {lignes
                .filter((ligne) => ligne.categorie === famille)
                .map((ligne) => (
                  <li
                    key={`${ligne.categorie}-${ligne.id}`}
                    className="border-b border-border py-2 last:border-0"
                  >
                    <div className="flex items-center gap-3">
                    {/* LE LIBELLÉ S'ENROULE, il ne se tronque pas. La
                        colonne du libellé fait 283 px en 1280 et 113 px en
                        390 : tronquées, les lignes du drive finiraient en
                        points de suspension sur un téléphone, alors que le
                        portail se lit d'abord sur un téléphone. Et comme
                        le serveur départage deux lignes jumelles par un
                        qualificatif mis en fin de libellé, c'est
                        exactement le mot qui distingue les deux qui
                        disparaîtrait. */}
                    <span className="min-w-0 flex-1 break-words text-sm">
                      {ligne.libelle}
                    </span>
                    {ligne.date && (
                      <span className="shrink-0 text-xs text-muted-foreground">
                        {dateCourte(ligne.date)}
                      </span>
                    )}
                    {/* UN BOUTON, PAS UN LIEN VERS L'API. Un
                        `<a href target="_blank">` serait une entorse à
                        « rien ne s'ouvre, rien ne navigue », et toute réponse
                        non-PDF s'afficherait telle quelle (du JSON en texte
                        nu pour un client final). L'icône annonce d'ailleurs
                        un téléchargement, pas un onglet.

                        Cible tactile de 44 px comme tout le portail : il se
                        lit d'abord sur un téléphone. */}
                    <button
                      type="button"
                      onClick={() => {
                        setRefus(null);
                        void telechargerDuDriveDepot(jeton, ligne).catch((e) =>
                          setRefus({
                            id: `${ligne.categorie}-${ligne.id}`,
                            message: messageDepot(
                              e,
                              "Ce document n'a pas pu être téléchargé.",
                            ),
                          }),
                        );
                      }}
                      className="inline-flex min-h-11 shrink-0 items-center gap-1 text-sm font-medium text-accent hover:underline"
                    >
                      <Download className="h-4 w-4" />Télécharger
                    </button>
                    </div>
                    {/* LE REFUS SOUS SA PROPRE LIGNE, jamais ailleurs : le
                        portail n'a aucun hôte de notification, et le client
                        doit voir QUEL document a échoué quand il en a dix. */}
                    {refus?.id === `${ligne.categorie}-${ligne.id}` && (
                      <p role="status" aria-live="polite" className="pt-1 typo-erreur-champ">
                        {refus.message}
                      </p>
                    )}
                  </li>
                ))}
            </ul>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
