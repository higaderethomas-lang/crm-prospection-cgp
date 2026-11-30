/**
 * Suivi des signatures : un écran du menu, un tableau des documents de
 * conformité client partis en signature (DER, lettre de mission, bilan
 * patrimonial, contrôle LCB-FT).
 *
 * « En cours » : envoyée le, client, document, conseiller, signataires, et
 * « Relancer » dès 5 jours sans réponse (le serveur le décide,
 * `a_relancer`). « Signées récemment » : les 30 derniers jours. « À mettre à
 * jour » : les DER et lettres de mission signés avant le dernier changement
 * de statut du cabinet (`a_mettre_a_jour`), à refaire signer quand le CGP
 * revoit le client. Un signal, jamais un blocage : le badge se lit aussi sur
 * les lignes des deux autres vues.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, CheckCircle2, Loader2, RefreshCw, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { EtatVide } from "@/components/commun/EtatVide";
import { BadgeAMettreAJour } from "@/components/crm/BadgeAMettreAJour";
import { LigneChargement } from "@/components/crm/LigneChargement";
import { LigneErreur } from "@/components/crm/LigneErreur";
import {
  lireSuiviSignatures, relancerSignature,
  type LigneSuiviSignature, type VueSuiviSignatures,
} from "@/lib/api-suivi-signatures";
import { cheminFicheDepuis } from "@/lib/chemins";
import { dateCourte } from "@/lib/formats";
import { nomComplet } from "@/lib/noms";
import { cn } from "@/lib/utils";

const CLE = ["suivi-signatures"] as const;

const VIDE: Record<VueSuiviSignatures, string> = {
  en_cours: "Aucun document en attente de signature.",
  signees: "Aucune signature ces 30 derniers jours.",
  a_mettre_a_jour: "Aucun document à mettre à jour.",
};

function depuis(jours: number | null): string {
  if (jours === null) return "";
  if (jours <= 0) return "aujourd'hui";
  if (jours === 1) return "il y a 1 jour";
  return `il y a ${jours} jours`;
}

function Client({ ligne }: { ligne: LigneSuiviSignature }) {
  // La fiche s'ouvre sur sa conformité client, et son retour ramène ici.
  const fiche = cheminFicheDepuis(ligne.personne.statut, ligne.personne.id, "signatures", ligne.personne.nature);
  return (
    <Link to={`${fiche}#conformite-client`} className="font-medium text-foreground hover:underline">
      {nomComplet(ligne.personne.prenom, ligne.personne.nom)}
    </Link>
  );
}

function Signataires({ ligne }: { ligne: LigneSuiviSignature }) {
  if (ligne.nb_signataires === 0) return <span className="text-muted-foreground">-</span>;
  const complet = ligne.nb_signes === ligne.nb_signataires;
  return (
    <span className={cn("marque-badge text-xs tabular-nums", complet ? "marque-badge-success" : "marque-badge-warning")}>
      {ligne.nb_signes}/{ligne.nb_signataires}
    </span>
  );
}

function TableauSignatures({ vue }: { vue: VueSuiviSignatures }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [...CLE, vue], queryFn: () => lireSuiviSignatures(vue) });
  const { compteRendu, fait, refus } = useCompteRendu();
  const [enCours, setEnCours] = useState<string | null>(null);
  const relancer = useMutation({
    mutationFn: (ligne: LigneSuiviSignature) => relancerSignature(ligne.enveloppe_id as string),
    onMutate: (ligne) => setEnCours(ligne.document_id),
    onSuccess: (mail, ligne) => {
      fait(`Relance envoyée à ${mail.destinataire} pour ${nomComplet(ligne.personne.prenom, ligne.personne.nom)}.`);
      void qc.invalidateQueries({ queryKey: CLE });
    },
    onError: (e) => refus(e, "La relance n'est pas partie."),
    onSettled: () => setEnCours(null),
  });
  // « À mettre à jour » se lit comme les signées : des documents déjà signés.
  const signees = vue !== "en_cours";
  const colonnes = 6;
  const lignes = q.data?.elements ?? [];

  return (
    <Card className="marque-card">
      <CardContent className="p-0 [container-type:inline-size]">
        <CompteRendu valeur={compteRendu} className="px-4 pt-3" />
        <Table aria-busy={q.isFetching}>
          <TableHeader>
            <TableRow>
              <TableHead>{signees ? "Signé le" : "Envoyée le"}</TableHead>
              <TableHead>Client</TableHead>
              <TableHead>Document</TableHead>
              <TableHead>Conseiller</TableHead>
              <TableHead>Signataires</TableHead>
              <TableHead className="text-right">{signees ? "Envoyée le" : "Action"}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {lignes.map((l) => (
              <TableRow key={l.document_id} data-testid="ligne-signature">
                <TableCell className="whitespace-nowrap">
                  {signees ? (
                    <span className="text-sm">{dateCourte(l.signe_le)}</span>
                  ) : (
                    <>
                      <span className="block text-sm">{dateCourte(l.envoyee_le)}</span>
                      <span className={cn("block text-xs", l.a_relancer ? "text-[hsl(var(--marque-destructive-texte))]" : "text-muted-foreground")}>
                        {depuis(l.jours_sans_reponse)}
                        {l.derniere_relance_le ? " (depuis la relance)" : ""}
                      </span>
                    </>
                  )}
                </TableCell>
                <TableCell className="whitespace-nowrap"><Client ligne={l} /></TableCell>
                <TableCell>
                  <span className="block text-sm">{l.libelle}</span>
                  {l.a_mettre_a_jour && <BadgeAMettreAJour className="mt-1 inline-block" />}
                  {l.en_retard && l.date_limite && (
                    <span className="block text-xs text-[hsl(var(--marque-destructive-texte))]">
                      Échéance dépassée le {dateCourte(l.date_limite)}
                    </span>
                  )}
                </TableCell>
                <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{l.conseiller_nom || "-"}</TableCell>
                <TableCell className="whitespace-nowrap"><Signataires ligne={l} /></TableCell>
                <TableCell className="whitespace-nowrap text-right">
                  {signees ? (
                    <span className="text-sm text-muted-foreground">{dateCourte(l.envoyee_le)}</span>
                  ) : l.a_relancer && l.enveloppe_id ? (
                    <Button
                      size="sm" variant="outline" className="gap-1.5"
                      disabled={enCours !== null}
                      aria-label={`Relancer ${nomComplet(l.personne.prenom, l.personne.nom)} pour ${l.libelle}`}
                      onClick={() => relancer.mutate(l)}
                    >
                      {enCours === l.document_id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BellRing className="h-3.5 w-3.5" />}
                      Relancer
                    </Button>
                  ) : (
                    <span className="text-xs text-muted-foreground">En attente</span>
                  )}
                </TableCell>
              </TableRow>
            ))}
            {q.isPending && <LigneChargement colonnes={colonnes} />}
            {q.isError && <LigneErreur colonnes={colonnes} erreur={q.error} onReessayer={() => void q.refetch()} />}
          </TableBody>
        </Table>
        {q.isSuccess && lignes.length === 0 && (
          <EtatVide
            icone={vue === "a_mettre_a_jour" ? RefreshCw : signees ? CheckCircle2 : Send}
            texte={VIDE[vue]}
            className="py-10"
          />
        )}
      </CardContent>
    </Card>
  );
}

export default function SuiviSignatures() {
  const [vue, setVue] = useState<VueSuiviSignatures>("en_cours");
  const enCoursQ = useQuery({ queryKey: [...CLE, "en_cours"], queryFn: () => lireSuiviSignatures("en_cours") });
  const nb = enCoursQ.data?.total;
  const aRelancer = enCoursQ.data?.nb_a_relancer ?? 0;
  return (
    <div className="space-y-6">
      <header>
        <h1 className="typo-page-title">Suivi des signatures</h1>
        <p className="typo-page-subtitle">
          Les documents de conformité client envoyés en signature.
          {aRelancer > 0 && ` ${aRelancer} à relancer.`}
        </p>
      </header>
      <Tabs value={vue} onValueChange={(v) => setVue(v as VueSuiviSignatures)}>
        <TabsList>
          <TabsTrigger value="en_cours">En cours de signature{nb !== undefined ? ` (${nb})` : ""}</TabsTrigger>
          <TabsTrigger value="signees">Signées récemment</TabsTrigger>
          <TabsTrigger value="a_mettre_a_jour">À mettre à jour</TabsTrigger>
        </TabsList>
        <TabsContent value="en_cours" className="mt-4"><TableauSignatures vue="en_cours" /></TabsContent>
        <TabsContent value="signees" className="mt-4"><TableauSignatures vue="signees" /></TabsContent>
        <TabsContent value="a_mettre_a_jour" className="mt-4"><TableauSignatures vue="a_mettre_a_jour" /></TabsContent>
      </Tabs>
    </div>
  );
}
