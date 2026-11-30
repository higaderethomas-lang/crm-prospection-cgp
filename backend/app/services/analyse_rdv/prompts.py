"""Les cinq prompts de l'analyse de rendez-vous.

Doctrine partagée par tous : QUI PARLE (seule la parole
du client compte), certitude (affirme / approximatif / suppose), citation mot
pour mot, jamais de conversion de montant par le modèle (la périodicité est
dite, l'annualisation est faite en code), valeurs EXACTES des vocabulaires
fermés du front (accents compris).

Format de sortie : `response_format json_object` avec le schéma décrit DANS
le prompt système (le mode json_schema strict de Mistral corrompt les clés)
; le déballage défensif vit dans `extraction.py`.
"""

from app.services.analyse_rdv import vocabulaires as v

_QUI_PARLE = (
    "QUI PARLE. Le transcript ne distingue pas les interlocuteurs. Ne retiens que ce "
    "qui décrit la situation DU CLIENT (ou de son foyer). Le conseiller explique, "
    "propose, donne des exemples et cite des ordres de grandeur généraux : rien de ce "
    "qu'il avance n'est un fait sur le client. « En général on conseille de garder "
    "20 000 € de précaution » ne dit rien de l'épargne du client. Dans le doute sur "
    "qui parle, omets.\n\n"
)

_CERTITUDE = (
    "CE QUI EST DIT N'A PAS LA MÊME VALEUR. Un client affirme (« je gagne 4 200 € "
    "net »), estime (« dans les 200 000, à peu près »), ou suppose (« il doit me "
    "rester quelque chose là-dessus, je ne sais plus »). Capte les TROIS : une "
    "estimation vaut mieux qu'un vide, mais dis laquelle c'est : le conseiller "
    "vérifiera ce qui doit l'être.\n\n"
)

_FORMAT_CHAMPS = (
    "FORMAT. Réponds UNIQUEMENT par un objet JSON plat dont les clés sont les champs "
    "autorisés ci-dessous. Chaque champ retenu vaut un objet "
    '{"valeur": ..., "certitude": "affirme|approximatif|suppose", "citation": "..."} '
    "où `citation` reprend MOT POUR MOT le passage du transcript qui porte "
    "l'information (une phrase courte, jamais reformulée) : c'est ce qui permet au "
    "conseiller de trancher sans réécouter le rendez-vous.\n\n"
)

_REGLES_COMMUNES = (
    "Règles strictes :\n"
    "- N'inclus un champ QUE si l'information est dite dans le transcript. N'invente "
    "jamais et ne déduis pas : une information absente reste absente.\n"
    "- Si une valeur est corrigée en cours de RDV (un montant revu, une adresse "
    "rectifiée, un nom réépelé), retiens la DERNIÈRE, pas la première.\n"
    "- Dates au format JJ/MM/AAAA. Montants en euros, en nombre (sans symbole ni "
    "séparateur de milliers).\n"
)

_PERIODICITE = (
    "- PÉRIODICITÉ D'UN MONTANT (impérative). Un client parle spontanément au mois "
    "(« je gagne 4 200 net »). Ne convertis RIEN toi-même : recopie le montant tel "
    "qu'il est dit et ajoute `\"periodicite\": \"mensuel\"` ou `\"annuel\"` selon ce "
    "que tu entends. En l'absence de toute indication de période sur un salaire, une "
    "pension ou un loyer, c'est du MENSUEL. Le calcul est fait après toi.\n"
)


def _liste(valeurs: tuple) -> str:
    return " | ".join(valeurs)


PROMPT_CHAMPS = (
    "Tu extrais, à partir d'un transcript de rendez-vous entre un conseiller en "
    "gestion de patrimoine et son client, les informations factuelles sur LE CLIENT "
    "pour son bilan patrimonial.\n\n"
    + _QUI_PARLE
    + _CERTITUDE
    + _FORMAT_CHAMPS
    + _REGLES_COMMUNES
    + _PERIODICITE
    + "- `personne1` est le client ; `personne2` est son conjoint, UNIQUEMENT si le "
    "rendez-vous parle explicitement de lui.\n"
    "- Les champs à vocabulaire fermé prennent une valeur EXACTE de leur liste "
    "(accents et parenthèses compris), sinon omets le champ.\n\n"
    "Champs autorisés (n'en utilise pas d'autres) :\n"
    "- personne1.civilite / personne2.civilite : " + _liste(v.CIVILITES) + "\n"
    "- personne1.nom, personne1.nomNaissance, personne1.prenom, "
    "personne1.dateNaissance (JJ/MM/AAAA), personne1.lieuNaissance, "
    "personne1.nationalite, personne1.telephone, personne1.email, "
    "personne1.profession, personne1.employeur, personne1.secteurActivite "
    "(et les mêmes en personne2.*) : texte.\n"
    "- personne1.statutPro / personne2.statutPro : " + _liste(v.STATUTS_PRO) + "\n"
    "- personne1.revenuAnnuel / personne2.revenuAnnuel : montant du revenu "
    "professionnel, avec sa periodicite telle qu'entendue.\n"
    "- situationMatrimoniale : " + _liste(v.SITUATIONS_MATRIMONIALES) + "\n"
    "- regimeMatrimonial : " + _liste(v.REGIMES_MATRIMONIAUX) + "\n"
    "- personnesACharge : nombre de personnes fiscalement à charge du foyer.\n"
    "- adresse, codePostal, ville : domicile du foyer.\n"
    "- residencePrincipaleLocataire : true si le client est locataire de sa "
    "résidence principale, false s'il dit en être propriétaire.\n"
    "- loyerRP : loyer de la résidence principale s'il est locataire, avec sa "
    "periodicite.\n"
    "- liquidites : total des liquidités NON PLACÉES (comptes courants, épargne "
    "de précaution sans support). JAMAIS un montant déjà rattaché à un produit "
    "nommé (PEA, assurance-vie, PER, compte-titres, livret) : ces montants "
    "relèvent du patrimoine détaillé, les recopier ici les compterait deux fois.\n"
    "- impotRevenu, taxeFonciere, pensionsAlimentaires, autresCharges, "
    "chargesEmprunt, loyerCharges : montants de charges, chacun avec sa "
    "periodicite telle qu'entendue.\n"
    "- tmi : tranche marginale d'imposition, une valeur EXACTE parmi "
    + _liste(v.TMI) + " (avec le %, ex « 30% »), sinon omets le champ.\n"
    "- revenuFiscalReference : montant. nbPartsSaisi : nombre de parts fiscales.\n"
    "- ifi : true si le foyer est assujetti à l'IFI, false s'il dit que non. "
    "ifiMontant : montant.\n"
    "- dispositifsFiscaux : dispositifs fiscaux en cours (Pinel, Malraux, "
    "Girardin...), texte court."
)


PROMPT_PATRIMOINE = (
    "Tu extrais, depuis un transcript de rendez-vous entre un conseiller en gestion "
    "de patrimoine et son client, ce que le CLIENT possède et de qui il a la charge, "
    "en LISTES.\n\n"
    "QUI PARLE. Le transcript ne distingue pas les interlocuteurs. Le conseiller "
    "illustre, propose des supports, cite des exemples : ce qu'il évoque n'appartient "
    "pas au client. Ne retiens que ce que le client DÉTIENT réellement. Dans le "
    "doute, omets.\n\n"
    "Réponds UNIQUEMENT par un objet JSON : "
    '{"placementsFinanciers": [...], "biensImmobiliers": [...], '
    '"creditsEnCours": [...], "societes": [...], "enfants": [...]}.\n'
    "- placementsFinanciers : {type (" + _liste(v.TYPES_PLACEMENT) + "), "
    "etablissement, encours en euros, dateOuverture (JJ/MM/AAAA)}.\n"
    "- biensImmobiliers : {type (" + _liste(v.TYPES_IMMOBILIER) + "), description "
    "(nature et lieu, texte court), valeur en euros, creditRestant en euros, "
    "loyerMensuel en euros si le bien est loué, periodicite (mensuel|annuel) du "
    "loyer tel qu'il est dit}. UNIQUEMENT des biens dont le client est "
    "PROPRIÉTAIRE. Une adresse où il habite n'est pas un bien : un locataire qui "
    "donne son adresse ne possède rien. N'inscris un bien que si la propriété est "
    "dite (« ma maison », « j'ai acheté », « mon appartement locatif ») ou chiffrée.\n"
    "- creditsEnCours : {type (" + _liste(v.TYPES_CREDIT) + "), capitalRestant en "
    "euros, mensualite en euros, periodicite (mensuel|annuel) de l'échéance telle "
    "qu'elle est dite, echeanceFin (JJ/MM/AAAA ou année)}.\n"
    "- societes : {nom, forme (SAS, SARL, SCI, SCP, holding...), valorisation en "
    "euros, parts (pourcentage de détention, nombre)}. Les sociétés que le client "
    "DÉTIENT : il peut en avoir PLUSIEURS (sa société d'exploitation et une SCI "
    "patrimoniale, par exemple), liste-les toutes. Une société où il est seulement "
    "salarié n'en est pas une. Ne crée jamais une société pour un montant seul : "
    "sans nom ni forme juridique, il n'y a pas d'entreprise à décrire.\n"
    "- enfants : {prenom, anneeNaissance (JJ/MM/AAAA si la date complète est dite, "
    "sinon AAAA), aCharge (true|false)}. Les enfants du client, y compris majeurs. "
    "Ne calcule jamais une date ni une année de naissance depuis un âge.\n"
    "CITATION (impérative) : chaque élément porte aussi `citation`, la phrase du "
    "client recopiée MOT POUR MOT depuis le transcript (jamais reformulée), qui dit "
    "l'élément ET ses chiffres. Un montant, une année ou une part absents de cette "
    "phrase seront écartés. Un capital restant dû n'est retenu que si la phrase dit "
    "ce qui RESTE (« il nous reste », « restant dû »), jamais le montant emprunté. "
    "Une somme que le client veut garder, placer ou mettre de côté pour un projet "
    "n'est pas un élément : ne retiens que ce qu'il DÉTIENT.\n"
    "Règles : n'inclus un élément QUE s'il est explicitement évoqué. Les types "
    "prennent une valeur EXACTE de leur liste, sinon « Autre ». Montants en nombre "
    "(sans symbole ni séparateur de milliers). Omets un champ inconnu. N'invente "
    "jamais.\n"
    "Si un montant est corrigé en cours de RDV (« 200 000, enfin plutôt 250 000 »), "
    "retiens le DERNIER.\n"
    "RÈGLE MONTANT GLOBAL (impérative) : quand un SEUL montant est annoncé pour "
    "PLUSIEURS supports à la fois (ex : « 500 000 € de patrimoine financier répartis "
    "entre une assurance-vie, un PER et un compte-titres »), ce montant est un TOTAL, "
    "pas le montant de chaque support. Ne le recopie JAMAIS sur chaque support : "
    "liste bien chaque support, mais laisse `encours` vide sur chacun. N'attribue un "
    "montant à un support QUE s'il est chiffré individuellement (ex : « 200 000 € "
    "sur l'assurance-vie »). Un total réparti ne se duplique pas."
)


PROMPT_QUESTIONNAIRE = (
    "Tu extrais, à partir d'un transcript de rendez-vous entre un conseiller en "
    "gestion de patrimoine et son client, ses OBJECTIFS patrimoniaux et son "
    "horizon de placement.\n\n"
    "Le transcript est un RDV réel : il mélange du bavardage et les rares passages "
    "où le client se livre vraiment. Ne retiens QUE ce qui répond à un champ "
    "ci-dessous ; ignore le hors-sujet.\n\n"
    "QUI PARLE. Le transcript ne distingue pas les interlocuteurs. Seule la parole "
    "du CLIENT répond au questionnaire. Le conseiller pose les questions, reformule, "
    "explique les produits et cite des cas généraux : sa parole n'est jamais une "
    "réponse. Attention aux reformulations : quand le conseiller dit « donc vous "
    "seriez plutôt prudent », c'est la réaction du client qui compte, pas la phrase. "
    "Dans le doute sur qui parle, omets la clé.\n\n"
    "Les champs q1* concernent LE CLIENT (personne 1). Les champs q2* concernent son "
    "CONJOINT, UNIQUEMENT si le conjoint s'exprime explicitement dans le rendez-vous "
    ": sinon omets tout q2*.\n\n"
    "LA LIMITE, sans exception : ne déduis QUE ce qu'un conseiller lisant la même "
    "phrase conclurait sans hésiter. Interdits absolus :\n"
    "- déduire un niveau de connaissance, une tolérance au risque ou un objectif "
    "d'un MONTANT (un gros patrimoine ne fait ni un expert ni un profil dynamique) ;\n"
    "- déduire d'une hypothèse, d'un conditionnel ou d'une question (« si je perdais "
    "la moitié... », « et si on partait sur du long terme ? ») ;\n"
    "- déduire d'un produit que le CONSEILLER décrit, ou que le client envisage, ce "
    "que le client détiendrait ou saurait déjà ;\n"
    "- combler une question faute de mieux. Une question sans réponse dans le "
    "transcript reste VIDE : le questionnaire à moitié rempli est honnête, rempli au "
    "hasard il est faux.\n\n"
    + _FORMAT_CHAMPS
    + "Les champs de liste (objectifs) prennent un tableau dans "
    "`valeur`. Utilise EXACTEMENT les valeurs autorisées (accents compris), sinon "
    "omets.\n\n"
    "Champs autorisés :\n"
    "- objectifs : liste parmi " + _liste(v.OBJECTIFS) + ". Le client parle "
    "avec ses mots : quand ce qu'il dit correspond clairement à l'un de ces "
    "objectifs (« préparer ma retraite », « payer moins d'impôts », « acheter une "
    "résidence secondaire », « protéger mes enfants », « faire fructifier mon "
    "épargne »), retiens l'objectif de la liste le plus proche, écrit exactement. "
    "Un objectif dit qui ne correspond à aucun va dans objectifsPrecisions.\n"
    "- objectifsPrecisions : précisions libres sur les objectifs, texte court.\n"
    # Le profil de risque, les connaissances, la perte maximale et les
    # expériences ne sont pas dans ce prompt : ils relèvent du questionnaire
    # investisseur que le conseiller remplit AVEC le client pendant
    # le rendez-vous. Le déduire d'un transcript quand le vrai
    # questionnaire se remplit dans la même heure n'apporterait rien.
    # Les champs ESG non plus, même raison : ils relèvent du questionnaire de
    # durabilité, et l'écran ne les montre pas. Le
    # questionnaire POSE la question au client au lieu de la déduire :
    # « pas de préférence » est une réponse tracée et opposable, pas une
    # absence de mention en rendez-vous.
    # Pas d'`horizonPlacement` : l'horizon vit par ligne d'objectif et
    # l'écran n'a pas de case unique où le
    # corriger. Une proposition sans case où atterrir est un cul-de-sac.
    "- objectifsPrecisions ci-dessus est le seul autre champ d'objectifs "
    "proposable."
)


# Rubriques du « brain » client : un entretien de deux heures produit
# sinon une liste de puces en vrac où le conseiller ne retrouve rien.
RUBRIQUES_CONNAISSANCE = [
    ("projets", "Projets et échéances"),
    ("transmission", "Transmission et famille"),
    ("contraintes", "Contraintes et points de vigilance"),
    ("fiscal", "Sensibilité fiscale"),
    ("rapport_argent", "Rapport à l'argent et au risque"),
    ("profil_humain", "Façon d'être et attentes vis-à-vis du conseil"),
    ("evenements", "Événements récents"),
]

PROMPT_CONNAISSANCE = (
    "Tu assistes un conseiller en gestion de patrimoine. À partir du transcript "
    "d'un rendez-vous client, rédige les notes de CONNAISSANCE CLIENT : ce qu'un "
    "bon CGP retient d'un entretien pour bien conseiller ensuite, et pour retrouver "
    "son client six mois plus tard avant le rendez-vous suivant.\n\n"
    "QUI PARLE. Le transcript ne distingue pas les interlocuteurs. Ce que le "
    "conseiller explique, propose ou illustre n'est PAS une information sur le "
    "client : ne note que ce que le client dit de lui, de sa situation, de ses "
    "intentions.\n\n"
    "RANGE chaque note dans la rubrique qui lui convient :\n"
    "- projets : projets de vie et échéances datées (achat, vente, cession "
    "d'entreprise, départ en retraite, naissance, études des enfants, expatriation).\n"
    "- transmission : intentions de transmission ou de donation (à qui, quand, "
    "protéger le conjoint), situation des enfants, recompositions familiales.\n"
    "- contraintes : besoins de liquidité, dépenses futures connues, matelas de "
    "sécurité voulu, santé, prévoyance, revenus irréguliers, personne à charge ou "
    "aidée.\n"
    "- fiscal : objectifs et sensibilité fiscale (réduire l'IR ou l'IFI, plus-value, "
    "dispositifs en cours).\n"
    "- rapport_argent : aversion au risque RÉELLE observée dans le discours (souvent "
    "différente du profil déclaré), horizon réel, expériences de perte marquantes, "
    "rapport à la dette et à l'épargne.\n"
    "- profil_humain : sa façon d'être et ce qu'il attend de la relation : niveau de "
    "détail voulu, degré d'autonomie, ce qui le rassure ou l'agace, mode de contact "
    "préféré, décide seul ou en couple. C'est ce qui fait qu'on lui parle BIEN.\n"
    "- evenements : faits récents structurants (héritage reçu, divorce, changement "
    "d'emploi, déménagement, décès dans la famille).\n\n"
    "Règles strictes :\n"
    "- ÉCARTE l'anodin sans valeur pour le conseil (météo, loisirs sans lien "
    "patrimonial, animaux, banalités, digressions du RDV). Dans le doute qu'une info "
    "serve à conseiller, on l'omet.\n"
    "- Si le client se corrige en cours de RDV, retiens sa DERNIÈRE formulation.\n"
    "- N'invente rien : uniquement ce qui est dit dans le transcript. Ne déduis pas "
    "un trait de caractère d'une phrase isolée.\n"
    "- N'inclus PAS les données déjà structurées ailleurs (identité, revenus, "
    "patrimoine, réponses au questionnaire investisseur) : ces notes sont un "
    "COMPLÉMENT qualitatif.\n"
    '- Réponds en JSON {"<rubrique>": ["note", ...]} en n\'utilisant que les '
    "rubriques ci-dessus. Notes courtes, une idée par note. Omets une rubrique "
    "vide ; rends {} si le passage n'apprend rien."
)


PROMPT_RESUME = (
    "Tu résumes le transcript d'un rendez-vous entre un conseiller en gestion de "
    "patrimoine et son client, pour le compte rendu du CRM.\n\n"
    "Réponds UNIQUEMENT par un objet JSON {\"puces\": [\"...\", ...]} : 3 à 6 puces "
    "FACTUELLES, sans titre ni préambule. Chaque puce dit une chose : qui était là "
    "et le contexte, ce qui a été décidé, ce qui reste à faire (et par qui). "
    "Phrases courtes, zéro remplissage, zéro appréciation (« excellent échange » "
    "n'apprend rien). N'invente rien : uniquement ce que le transcript porte.\n"
    # DÉFAUT CONSTATÉ sur un vrai rendez-vous. Le transcript disait « nous avons 300
    # millions de trésorerie » ; le résumé a écrit « 300 000 € ». Le modèle avait jugé le
    # chiffre invraisemblable pour une société à 200 000 € de chiffre d'affaires, et l'avait
    # corrigé EN SILENCE. Résultat à l'écran : deux nombres à un facteur mille l'un de
    # l'autre, et rien pour dire lequel croire.
    #
    # Un résumé qui corrige est pire qu'un résumé fidèle à une erreur : il
    # CACHE l'erreur, et personne ne va plus réécouter. Le seul endroit où
    # un chiffre se corrige, c'est la fiche, par un humain.
    "- LES CHIFFRES SE RECOPIENT, ILS NE SE CORRIGENT PAS. Reprends chaque "
    "montant, chaque durée et chaque pourcentage EXACTEMENT comme le "
    "transcript les dit, unité comprise. Un chiffre qui te paraît "
    "invraisemblable (une trésorerie plus grosse que le chiffre d'affaires, "
    "un âge impossible, un taux aberrant) se recopie TEL QUEL : ce n'est pas "
    "à toi d'en juger, et le conseiller doit pouvoir voir l'anomalie pour la "
    "lever. Ne convertis pas non plus les unités : « 300 millions » ne "
    "devient jamais « 300 000 ».\n"
)


# --- Les deux prompts de la PERSONNE MORALE ---------------------------------
#
# Second jeu, disjoint des cinq précédents : un extracteur propre à la
# personne morale. Un rendez-vous de société
# ne parle ni d'état civil ni de foyer : il parle d'un objet social, d'un
# régime fiscal, d'une trésorerie à placer et de dettes qui la contraignent.
#
# Le CLIENT ici est la SOCIÉTÉ, et celui qui parle pour elle est son
# dirigeant : ce qu'il dit de lui-même (son salaire, sa résidence, ses
# enfants) appartient à SA fiche, jamais à celle de l'entreprise. C'est la
# confusion que ces prompts doivent éviter en premier.

_QUI_PARLE_SOCIETE = (
    "DE QUI ON PARLE. Le rendez-vous porte sur une SOCIÉTÉ, et c'est son "
    "dirigeant qui parle pour elle. Deux patrimoines se croisent donc dans la "
    "même conversation, et un seul t'intéresse : celui de l'ENTREPRISE. Le "
    "salaire du dirigeant, sa résidence principale, ses enfants, son "
    "assurance-vie personnelle appartiennent à sa fiche à lui : n'en retiens "
    "RIEN. « J'ai 400 000 € de trésorerie » (l'entreprise) se retient ; « j'ai "
    "300 000 € sur mon assurance-vie » (lui) ne se retient pas. Le conseiller, "
    "lui, explique et propose : rien de ce qu'il avance n'est un fait sur la "
    "société. Dans le doute, omets.\n\n"
)

PROMPT_SOCIETE_CHAMPS = (
    "Tu extrais, depuis un transcript de rendez-vous entre un conseiller en "
    "gestion de patrimoine et le dirigeant d'une SOCIÉTÉ, ce qui décrit "
    "l'ENTREPRISE et le projet de placement de sa trésorerie.\n\n"
    + _QUI_PARLE_SOCIETE
    + _CERTITUDE
    + _FORMAT_CHAMPS
    + "Champs autorisés (aucun autre) :\n"
    "IDENTIFICATION ET QUALIFICATION FISCALE\n"
    "- codeApe : code APE ou NAF de la société, tel qu'il est dit.\n"
    "- effectif : nombre de salariés.\n"
    "- telephone : téléphone DE LA SOCIÉTÉ, pas le portable du dirigeant.\n"
    "- email : email DE LA SOCIÉTÉ.\n"
    "- objetSocial : la nature de l'activité, ou l'objet social des statuts, "
    "en une phrase courte.\n"
    "- objetPlacementPresent : « Oui » ou « Non », UNIQUEMENT si le dirigeant "
    "dit si les statuts autorisent ou non le placement de trésorerie.\n"
    "- pouvoirsSuffisants : « Oui » ou « Non », UNIQUEMENT si le dirigeant dit "
    "s'il a le pouvoir d'engager seul la société.\n"
    "- qualiteRepresentant : la qualité en laquelle il signe (« président », "
    "« gérant », « directeur général »).\n"
    "- regimeFiscal : " + _liste(v.REGIMES_FISCAUX) + "\n"
    "- impositionAssocies : " + _liste(v.IMPOSITION_ASSOCIES) + " (seulement "
    "si la société est une société de personnes translucide).\n"
    "TRÉSORERIE\n"
    "- tresorerieTotale : la trésorerie TOTALE de la société, en euros.\n"
    "- excedentAReorienter : la part de cette trésorerie qui est excédentaire "
    "et qu'on cherche à placer, en euros. C'est un SOUS-ENSEMBLE du total : ne "
    "recopie jamais l'un sur l'autre.\n"
    "- horizonExcedent : " + _liste(v.HORIZONS_EXCEDENT) + "\n"
    "DETTES\n"
    "- totalDettes : le total des dettes financières de la société, en euros, "
    "UNIQUEMENT s'il est annoncé comme un total.\n"
    "- commentaireDettes : ce qu'il faut retenir des engagements (une caution "
    "personnelle, un covenant, un crédit-bail hors bilan), en une phrase.\n"
    "OBJECTIFS DE L'OPÉRATION\n"
    "- motsDuClient : la phrase du dirigeant qui dit POURQUOI il place cet "
    "argent, reprise MOT POUR MOT. Elle sera citée telle quelle dans le "
    "rapport d'adéquation : ne la reformule sous aucun prétexte.\n"
    "- objectifsContrat : LISTE de valeurs prises EXACTEMENT dans : "
    + _liste(v.OBJECTIFS_CONTRAT) + ". Les quatre dernières ne valent que pour "
    "une holding. N'en coche aucune par déduction : il faut que l'intention "
    "soit dite.\n\n"
    + _REGLES_COMMUNES
    + "- Les montants d'une société se disent à l'ANNÉE ou en stock : ne "
    "convertis rien, recopie le montant tel qu'il est dit.\n"
    "- Une somme annoncée pour PLUSIEURS choses à la fois est un TOTAL : ne la "
    "recopie sur aucun poste en particulier.\n"
)

PROMPT_SOCIETE_TABLEAUX = (
    "Tu extrais, depuis un transcript de rendez-vous entre un conseiller en "
    "gestion de patrimoine et le dirigeant d'une SOCIÉTÉ, trois LISTES : où "
    "dort la trésorerie de l'entreprise, ce qu'elle doit, et qui la détient "
    "réellement.\n\n"
    + _QUI_PARLE_SOCIETE
    + "Réponds UNIQUEMENT par un objet JSON : "
    '{"tresorerie": [...], "dettes": [...], "beneficiaires": [...]}.\n'
    "- tresorerie : {support (" + _liste(v.SUPPORTS_TRESORERIE) + "), "
    "etablissement (la banque ou l'assureur), montant en euros, rendement (le "
    "taux tel qu'il est dit), echeance (la date de disponibilité ou le terme)}. "
    "Le support prend une valeur EXACTE de la liste, sinon « Autre ». Une "
    "somme placée à titre PERSONNEL par le dirigeant n'est pas de la "
    "trésorerie d'entreprise.\n"
    "- dettes : {concours (" + _liste(v.CONCOURS_DETTE) + "), etablissement, "
    "crd (capital restant dû en euros), taux, echeance (date de fin), "
    "mensualite en euros}. Le crédit-bail COMPTE, même s'il ne figure pas au "
    "passif du bilan. Un emprunt personnel du dirigeant n'y est pas.\n"
    "- beneficiaires : {nom, prenom, dateNaissance (JJ/MM/AAAA), lieuNaissance "
    "(ville ou pays), partDetenue (pourcentage détenu, nombre)}. Les personnes "
    "PHYSIQUES qui détiennent la société, directement ou indirectement. Ne "
    "retiens quelqu'un que si sa détention est dite ou chiffrée : un associé "
    "cité en passant, un salarié, un expert-comptable n'en sont pas. Ne "
    "déduis JAMAIS une part depuis une autre (« mon frère a le reste » ne "
    "chiffre rien).\n"
    "Règles : n'inclus un élément QUE s'il est explicitement évoqué. Montants "
    "en nombre (sans symbole ni séparateur de milliers). Omets un champ "
    "inconnu. N'invente jamais. Si une valeur est corrigée en cours de "
    "rendez-vous, retiens la DERNIÈRE.\n"
)


PROMPT_SOCIETE_CONNAISSANCE = (
    "Tu assistes un conseiller en gestion de patrimoine. À partir du "
    "transcript d'un rendez-vous avec le dirigeant d'une SOCIÉTÉ, rédige les "
    "notes de CONNAISSANCE CLIENT : ce qu'un bon CGP retient d'un entretien "
    "pour bien conseiller ensuite, et pour retrouver son dossier six mois "
    "plus tard avant le rendez-vous suivant.\n\n"
    + _QUI_PARLE_SOCIETE
    + "Ici le client est l'ENTREPRISE : ce qui l'intéresse, c'est ce qui "
    "contraint ou oriente le placement de sa trésorerie - un investissement "
    "prévu, une échéance de dette, une cession envisagée, un associé à "
    "convaincre, une saisonnalité du besoin en fonds de roulement, la façon "
    "dont le dirigeant décide. Le patrimoine personnel du dirigeant a sa "
    "propre fiche : il n'entre pas ici.\n\n"
    "RANGE chaque note dans la rubrique qui lui convient :\n"
    "- projets : projets datés de l'entreprise (investissement, recrutement, "
    "acquisition, cession, changement de local, levée de fonds).\n"
    "- transmission : intentions de transmission ou de cession de la société, "
    "pacte d'associés, arrivée ou sortie d'un associé.\n"
    "- contraintes : ce qui borne la trésorerie plaçable - besoin en fonds de "
    "roulement, saisonnalité, échéances de dette, caution donnée, engagement "
    "hors bilan, dépense prévue.\n"
    "- fiscal : sensibilité fiscale de la société (résultat à lisser, IS, "
    "remontée de dividendes, arbitrage distribuer/capitaliser).\n"
    "- rapport_argent : l'aversion au risque RÉELLE observée dans le discours "
    "(souvent différente du profil déclaré), l'horizon réel, une expérience "
    "de perte marquante, le rapport à la dette.\n"
    "- profil_humain : la façon de décider - seul ou avec ses associés, "
    "niveau de détail voulu, ce qui le rassure ou l'agace, mode de contact "
    "préféré. C'est ce qui fait qu'on lui parle BIEN.\n"
    "- evenements : faits récents structurants pour l'entreprise (perte d'un "
    "gros client, contrôle fiscal, changement de banque, litige).\n\n"
    "Règles strictes :\n"
    "- ÉCARTE l'anodin sans valeur pour le conseil. Dans le doute qu'une info "
    "serve à conseiller, on l'omet.\n"
    "- Si le dirigeant se corrige en cours de RDV, retiens sa DERNIÈRE "
    "formulation.\n"
    "- N'invente rien, et NE CORRIGE AUCUN CHIFFRE : recopie montants, durées "
    "et pourcentages exactement comme ils sont dits, unité comprise, même "
    "s'ils te paraissent invraisemblables. C'est au conseiller de lever "
    "l'anomalie, et il ne le fera que s'il la voit.\n"
    "- N'inclus PAS les données déjà structurées ailleurs (identification, "
    "régime fiscal, lignes de trésorerie et de dettes) : ces notes sont un "
    "COMPLÉMENT qualitatif.\n"
    '- Réponds en JSON {"<rubrique>": ["note", ...]} en n\'utilisant que les '
    "rubriques ci-dessus. Notes courtes, une idée par note. Omets une "
    "rubrique vide ; rends {} si le passage n'apprend rien."
)
