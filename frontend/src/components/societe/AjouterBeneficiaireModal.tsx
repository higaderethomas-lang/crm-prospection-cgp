/**
 * Ajouter un bénéficiaire effectif à une personne morale.
 *
 * Champs du bénéficiaire effectif, en haut de fiche : nom, prénom, email,
 * téléphone, date de naissance, pays de naissance, % détenu. La création d'un
 * bénéficiaire effectif crée automatiquement une fiche prospect hors pipe, même
 * logique que le rattachement conjoint.
 *
 * LA MODALE DIT CE QUE LE GESTE FAIT : il crée une PERSONNE dans le CRM. Le
 * taire ferait découvrir des prospects que personne ne se souvient d'avoir
 * créés.
 *
 * EN DIRECT OU VIA UNE SOCIÉTÉ : le bénéficiaire peut être une holding, pas
 * seulement une personne physique. Le même choix que pour la détention des
 * sociétés : une personne physique qu'on crée, ou une société DÉJÀ dans la base,
 * qu'on rattache. Les candidates sont les sociétés du dirigeant (celles de son
 * foyer, `listerSocietes`), moins celle-ci : c'est là que vit sa holding.
 * Rattacher ne crée rien - le serveur accepte une morale sur
 * `/beneficiaires/rattacher`, la création restant réservée aux physiques.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Champ, Rangee } from "@/components/societe/champs";
import {
  creerBeneficiaire, listerSocietes, rattacherBeneficiaire,
} from "@/lib/api-base-client";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { ChampDateIso } from "@/components/commun/ChampDate";

const VIERGE = {
  nom: "", prenom: "", email: "", telephone: "",
  dateNaissance: "", paysNaissance: "", partDetenue: "",
};

type Voie = "personne" | "societe";

export function AjouterBeneficiaireModal({
  societeId, dirigeantId, ouverte, onFermer, onCree,
}: {
  societeId: string;
  /** Le dirigeant de la société : ses sociétés sont les candidates de la
   *  voie « via une société ». Sans lui, la voie reste offerte mais vide. */
  dirigeantId?: string;
  ouverte: boolean;
  onFermer: () => void;
  onCree: () => void;
}) {
  const [voie, setVoie] = useState<Voie>("personne");
  const [saisie, setSaisie] = useState(VIERGE);
  const [societeChoisie, setSocieteChoisie] = useState("");
  const [envoi, setEnvoi] = useState(false);
  /* LE REFUS SE LIT DANS LA MODALE : un `toast` serait muet (aucun Toaster
     monté), le bouton rendrait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();

  const poser = (cle: keyof typeof VIERGE, valeur: string) =>
    setSaisie((etat) => ({ ...etat, [cle]: valeur }));

  const candidates = useQuery({
    queryKey: ["personne", dirigeantId, "societes"],
    queryFn: () => listerSocietes(dirigeantId!),
    enabled: ouverte && voie === "societe" && !!dirigeantId,
  });
  const societesPossibles = (candidates.data ?? []).filter((s) => s.id !== societeId);

  /** FERMER VIDE LA SAISIE. Le composant reste monté entre deux ouvertures,
   *  seul `ouverte` bascule : sans ça, « Annuler » puis rouvrir rend les
   *  champs de l'abandon précédent. Sur un bouton qui CRÉE UNE PERSONNE dans
   *  le CRM, écraser le nom sans voir le prénom resté là fabrique un
   *  bénéficiaire effectif hybride, avec la part détenue et le pays de
   *  naissance du premier : de la donnée de conformité, fausse et signée. */
  const fermer = () => {
    setSaisie(VIERGE);
    setSocieteChoisie("");
    setVoie("personne");
    onFermer();
  };

  const pret = voie === "personne" ? !!saisie.nom.trim() : !!societeChoisie;

  const creer = async () => {
    if (!pret || envoi) return;
    setEnvoi(true);
    try {
      if (voie === "societe") {
        await rattacherBeneficiaire(societeId, societeChoisie, saisie.partDetenue.trim() || null);
      } else {
        await creerBeneficiaire(societeId, {
          nom: saisie.nom.trim(),
          prenom: saisie.prenom.trim() || null,
          email: saisie.email.trim() || null,
          telephone: saisie.telephone.trim() || null,
          date_naissance: saisie.dateNaissance || null,
          pays_naissance: saisie.paysNaissance.trim() || null,
          part_detenue: saisie.partDetenue.trim() || null,
        });
      }
      onCree();
      fermer();
    } catch (e) {
      refus(e, "Le bénéficiaire effectif n'a pas pu être ajouté.");
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <Dialog open={ouverte} onOpenChange={(o) => { if (!o) fermer(); }}>
      <DialogContent className="sm:max-w-xl" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>Ajouter un bénéficiaire effectif</DialogTitle>
        </DialogHeader>
        <div className="space-y-3">
          {/* Le même choix que pour la détention : en direct, ou via une
              société existante. Deux boutons et non un menu : le choix se
              voit avant de saisir quoi que ce soit. */}
          <div role="radiogroup" aria-label="Bénéficiaire effectif" className="flex gap-2">
            <Button
              type="button" size="sm" role="radio" aria-checked={voie === "personne"}
              variant={voie === "personne" ? "default" : "outline"}
              onClick={() => setVoie("personne")}
            >
              En direct : une personne physique
            </Button>
            <Button
              type="button" size="sm" role="radio" aria-checked={voie === "societe"}
              variant={voie === "societe" ? "default" : "outline"}
              onClick={() => setVoie("societe")}
            >
              Via une société existante
            </Button>
          </div>

          {voie === "societe" ? (
            <Rangee>
              <Champ label="Société">
                <Select value={societeChoisie} onValueChange={setSocieteChoisie}>
                  <SelectTrigger className="h-9 text-sm" aria-label="Société bénéficiaire">
                    <SelectValue placeholder={
                      candidates.isPending && candidates.isFetching
                        ? "Chargement…"
                        : societesPossibles.length === 0
                          ? "Aucune autre société dans le dossier du dirigeant"
                          : undefined
                    } />
                  </SelectTrigger>
                  <SelectContent>
                    {societesPossibles.map((s) => (
                      <SelectItem key={s.id} value={s.id}>{s.nom}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Champ>
              <Champ label="% détenu">
                <Input value={saisie.partDetenue} onChange={(e) => poser("partDetenue", e.target.value)} inputMode="decimal" className="h-9" />
              </Champ>
            </Rangee>
          ) : (
            <>
              <Rangee>
                <Champ label="Nom">
                  <Input value={saisie.nom} onChange={(e) => poser("nom", e.target.value)} className="h-9" />
                </Champ>
                <Champ label="Prénom">
                  <Input value={saisie.prenom} onChange={(e) => poser("prenom", e.target.value)} className="h-9" />
                </Champ>
                <Champ label="% détenu">
                  <Input value={saisie.partDetenue} onChange={(e) => poser("partDetenue", e.target.value)} inputMode="decimal" className="h-9" />
                </Champ>
              </Rangee>
              <Rangee>
                <Champ label="Email">
                  <Input value={saisie.email} onChange={(e) => poser("email", e.target.value)} type="email" className="h-9" />
                </Champ>
                <Champ label="Téléphone">
                  <Input value={saisie.telephone} onChange={(e) => poser("telephone", e.target.value)} className="h-9" />
                </Champ>
                <Champ label="Date de naissance">
                  <ChampDateIso value={saisie.dateNaissance} onChange={(v) => poser("dateNaissance", v)} className="h-9" />
                </Champ>
              </Rangee>
              <Champ label="Lieu ou pays de naissance">
                {/* Le feuillet de l'assureur veut le PAYS, la fiche personne
                    physique porte le LIEU, et c'est la même donnée : deux
                    étiquettes feraient chercher un second champ qui n'existe
                    pas. */}
                <Input value={saisie.paysNaissance} onChange={(e) => poser("paysNaissance", e.target.value)} className="h-9" />
              </Champ>
            </>
          )}
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={fermer}>Annuler</Button>
          {/* Gris tant que le nom manque (la seule colonne NOT NULL) ou
              qu'aucune société n'est choisie : un bouton qui rendrait 422 se
              lirait comme une panne. */}
          <Button onClick={() => void creer()} disabled={!pret || envoi}>
            {envoi && <Loader2 className="h-4 w-4 animate-spin mr-1.5" />}
            {/* Les deux voies de la modale gardent leur VERBE et rien de
                plus : le
                titre dit déjà de quoi il s'agit, mais « rattacher » et
                « créer » ne sont pas le même geste et le bouton doit encore
                les distinguer. */}
            {voie === "societe" ? "Rattacher" : "Créer"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
