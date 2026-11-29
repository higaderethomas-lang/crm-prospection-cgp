/**
 * Pays déduit de l'indicatif téléphonique international.
 * Numéro sans indicatif ("06 10 20 30 40") : France par défaut (numéros
 * locaux non préfixés).
 */

interface EntreePays {
  indicatif: string;
  iso2: string;
  nom: string;
}

export interface Pays {
  iso2: string;
  nom: string;
  drapeau: string;
}

/** Déclarés sans ordre particulier : la recherche se fait sur
 * PAYS_PAR_LONGUEUR (plus bas), triée du plus long indicatif au plus court,
 * pour que "212" gagne sur un éventuel indicatif à 2 chiffres partageant le
 * même préfixe plutôt que le premier trouvé dans la liste. */
const PAYS: EntreePays[] = [
  { indicatif: "1", iso2: "US", nom: "États-Unis / Canada" },
  { indicatif: "7", iso2: "RU", nom: "Russie" },
  { indicatif: "20", iso2: "EG", nom: "Égypte" },
  { indicatif: "27", iso2: "ZA", nom: "Afrique du Sud" },
  { indicatif: "30", iso2: "GR", nom: "Grèce" },
  { indicatif: "31", iso2: "NL", nom: "Pays-Bas" },
  { indicatif: "32", iso2: "BE", nom: "Belgique" },
  { indicatif: "33", iso2: "FR", nom: "France" },
  { indicatif: "34", iso2: "ES", nom: "Espagne" },
  { indicatif: "36", iso2: "HU", nom: "Hongrie" },
  { indicatif: "39", iso2: "IT", nom: "Italie" },
  { indicatif: "40", iso2: "RO", nom: "Roumanie" },
  { indicatif: "41", iso2: "CH", nom: "Suisse" },
  { indicatif: "44", iso2: "GB", nom: "Royaume-Uni" },
  { indicatif: "45", iso2: "DK", nom: "Danemark" },
  { indicatif: "46", iso2: "SE", nom: "Suède" },
  { indicatif: "47", iso2: "NO", nom: "Norvège" },
  { indicatif: "48", iso2: "PL", nom: "Pologne" },
  { indicatif: "49", iso2: "DE", nom: "Allemagne" },
  { indicatif: "51", iso2: "PE", nom: "Pérou" },
  { indicatif: "52", iso2: "MX", nom: "Mexique" },
  { indicatif: "54", iso2: "AR", nom: "Argentine" },
  { indicatif: "55", iso2: "BR", nom: "Brésil" },
  { indicatif: "56", iso2: "CL", nom: "Chili" },
  { indicatif: "57", iso2: "CO", nom: "Colombie" },
  { indicatif: "58", iso2: "VE", nom: "Venezuela" },
  { indicatif: "60", iso2: "MY", nom: "Malaisie" },
  { indicatif: "61", iso2: "AU", nom: "Australie" },
  { indicatif: "62", iso2: "ID", nom: "Indonésie" },
  { indicatif: "63", iso2: "PH", nom: "Philippines" },
  { indicatif: "64", iso2: "NZ", nom: "Nouvelle-Zélande" },
  { indicatif: "65", iso2: "SG", nom: "Singapour" },
  { indicatif: "66", iso2: "TH", nom: "Thaïlande" },
  { indicatif: "81", iso2: "JP", nom: "Japon" },
  { indicatif: "82", iso2: "KR", nom: "Corée du Sud" },
  { indicatif: "84", iso2: "VN", nom: "Vietnam" },
  { indicatif: "86", iso2: "CN", nom: "Chine" },
  { indicatif: "90", iso2: "TR", nom: "Turquie" },
  { indicatif: "91", iso2: "IN", nom: "Inde" },
  { indicatif: "92", iso2: "PK", nom: "Pakistan" },
  { indicatif: "93", iso2: "AF", nom: "Afghanistan" },
  { indicatif: "94", iso2: "LK", nom: "Sri Lanka" },
  { indicatif: "95", iso2: "MM", nom: "Birmanie" },
  { indicatif: "98", iso2: "IR", nom: "Iran" },
  { indicatif: "211", iso2: "SS", nom: "Soudan du Sud" },
  { indicatif: "212", iso2: "MA", nom: "Maroc" },
  { indicatif: "213", iso2: "DZ", nom: "Algérie" },
  { indicatif: "216", iso2: "TN", nom: "Tunisie" },
  { indicatif: "218", iso2: "LY", nom: "Libye" },
  { indicatif: "220", iso2: "GM", nom: "Gambie" },
  { indicatif: "221", iso2: "SN", nom: "Sénégal" },
  { indicatif: "222", iso2: "MR", nom: "Mauritanie" },
  { indicatif: "223", iso2: "ML", nom: "Mali" },
  { indicatif: "224", iso2: "GN", nom: "Guinée" },
  { indicatif: "225", iso2: "CI", nom: "Côte d'Ivoire" },
  { indicatif: "226", iso2: "BF", nom: "Burkina Faso" },
  { indicatif: "227", iso2: "NE", nom: "Niger" },
  { indicatif: "228", iso2: "TG", nom: "Togo" },
  { indicatif: "229", iso2: "BJ", nom: "Bénin" },
  { indicatif: "230", iso2: "MU", nom: "Maurice" },
  { indicatif: "231", iso2: "LR", nom: "Libéria" },
  { indicatif: "233", iso2: "GH", nom: "Ghana" },
  { indicatif: "234", iso2: "NG", nom: "Nigéria" },
  { indicatif: "235", iso2: "TD", nom: "Tchad" },
  { indicatif: "236", iso2: "CF", nom: "République centrafricaine" },
  { indicatif: "237", iso2: "CM", nom: "Cameroun" },
  { indicatif: "238", iso2: "CV", nom: "Cap-Vert" },
  { indicatif: "241", iso2: "GA", nom: "Gabon" },
  { indicatif: "242", iso2: "CG", nom: "Congo" },
  { indicatif: "243", iso2: "CD", nom: "République démocratique du Congo" },
  { indicatif: "244", iso2: "AO", nom: "Angola" },
  { indicatif: "249", iso2: "SD", nom: "Soudan" },
  { indicatif: "250", iso2: "RW", nom: "Rwanda" },
  { indicatif: "251", iso2: "ET", nom: "Éthiopie" },
  { indicatif: "252", iso2: "SO", nom: "Somalie" },
  { indicatif: "253", iso2: "DJ", nom: "Djibouti" },
  { indicatif: "254", iso2: "KE", nom: "Kenya" },
  { indicatif: "255", iso2: "TZ", nom: "Tanzanie" },
  { indicatif: "256", iso2: "UG", nom: "Ouganda" },
  { indicatif: "257", iso2: "BI", nom: "Burundi" },
  { indicatif: "260", iso2: "ZM", nom: "Zambie" },
  { indicatif: "261", iso2: "MG", nom: "Madagascar" },
  { indicatif: "262", iso2: "RE", nom: "La Réunion / Mayotte" },
  { indicatif: "263", iso2: "ZW", nom: "Zimbabwe" },
  { indicatif: "264", iso2: "NA", nom: "Namibie" },
  { indicatif: "265", iso2: "MW", nom: "Malawi" },
  { indicatif: "267", iso2: "BW", nom: "Botswana" },
  { indicatif: "269", iso2: "KM", nom: "Comores" },
  { indicatif: "290", iso2: "SH", nom: "Sainte-Hélène" },
  { indicatif: "291", iso2: "ER", nom: "Érythrée" },
  { indicatif: "297", iso2: "AW", nom: "Aruba" },
  { indicatif: "298", iso2: "FO", nom: "Îles Féroé" },
  { indicatif: "299", iso2: "GL", nom: "Groenland" },
  { indicatif: "350", iso2: "GI", nom: "Gibraltar" },
  { indicatif: "351", iso2: "PT", nom: "Portugal" },
  { indicatif: "352", iso2: "LU", nom: "Luxembourg" },
  { indicatif: "353", iso2: "IE", nom: "Irlande" },
  { indicatif: "354", iso2: "IS", nom: "Islande" },
  { indicatif: "355", iso2: "AL", nom: "Albanie" },
  { indicatif: "356", iso2: "MT", nom: "Malte" },
  { indicatif: "357", iso2: "CY", nom: "Chypre" },
  { indicatif: "358", iso2: "FI", nom: "Finlande" },
  { indicatif: "359", iso2: "BG", nom: "Bulgarie" },
  { indicatif: "370", iso2: "LT", nom: "Lituanie" },
  { indicatif: "371", iso2: "LV", nom: "Lettonie" },
  { indicatif: "372", iso2: "EE", nom: "Estonie" },
  { indicatif: "373", iso2: "MD", nom: "Moldavie" },
  { indicatif: "374", iso2: "AM", nom: "Arménie" },
  { indicatif: "375", iso2: "BY", nom: "Biélorussie" },
  { indicatif: "376", iso2: "AD", nom: "Andorre" },
  { indicatif: "377", iso2: "MC", nom: "Monaco" },
  { indicatif: "378", iso2: "SM", nom: "Saint-Marin" },
  { indicatif: "380", iso2: "UA", nom: "Ukraine" },
  { indicatif: "381", iso2: "RS", nom: "Serbie" },
  { indicatif: "382", iso2: "ME", nom: "Monténégro" },
  { indicatif: "385", iso2: "HR", nom: "Croatie" },
  { indicatif: "386", iso2: "SI", nom: "Slovénie" },
  { indicatif: "387", iso2: "BA", nom: "Bosnie-Herzégovine" },
  { indicatif: "389", iso2: "MK", nom: "Macédoine du Nord" },
  { indicatif: "420", iso2: "CZ", nom: "République tchèque" },
  { indicatif: "421", iso2: "SK", nom: "Slovaquie" },
  { indicatif: "423", iso2: "LI", nom: "Liechtenstein" },
  { indicatif: "500", iso2: "FK", nom: "Îles Malouines" },
  { indicatif: "501", iso2: "BZ", nom: "Belize" },
  { indicatif: "502", iso2: "GT", nom: "Guatemala" },
  { indicatif: "503", iso2: "SV", nom: "Salvador" },
  { indicatif: "504", iso2: "HN", nom: "Honduras" },
  { indicatif: "505", iso2: "NI", nom: "Nicaragua" },
  { indicatif: "506", iso2: "CR", nom: "Costa Rica" },
  { indicatif: "507", iso2: "PA", nom: "Panama" },
  { indicatif: "509", iso2: "HT", nom: "Haïti" },
  { indicatif: "590", iso2: "GP", nom: "Guadeloupe" },
  { indicatif: "591", iso2: "BO", nom: "Bolivie" },
  { indicatif: "593", iso2: "EC", nom: "Équateur" },
  { indicatif: "594", iso2: "GF", nom: "Guyane" },
  { indicatif: "595", iso2: "PY", nom: "Paraguay" },
  { indicatif: "596", iso2: "MQ", nom: "Martinique" },
  { indicatif: "598", iso2: "UY", nom: "Uruguay" },
  { indicatif: "670", iso2: "TL", nom: "Timor oriental" },
  { indicatif: "672", iso2: "NF", nom: "Île Norfolk" },
  { indicatif: "673", iso2: "BN", nom: "Brunei" },
  { indicatif: "674", iso2: "NR", nom: "Nauru" },
  { indicatif: "675", iso2: "PG", nom: "Papouasie-Nouvelle-Guinée" },
  { indicatif: "676", iso2: "TO", nom: "Tonga" },
  { indicatif: "677", iso2: "SB", nom: "Îles Salomon" },
  { indicatif: "678", iso2: "VU", nom: "Vanuatu" },
  { indicatif: "679", iso2: "FJ", nom: "Fidji" },
  { indicatif: "680", iso2: "PW", nom: "Palaos" },
  { indicatif: "685", iso2: "WS", nom: "Samoa" },
  { indicatif: "686", iso2: "KI", nom: "Kiribati" },
  { indicatif: "687", iso2: "NC", nom: "Nouvelle-Calédonie" },
  { indicatif: "689", iso2: "PF", nom: "Polynésie française" },
  { indicatif: "850", iso2: "KP", nom: "Corée du Nord" },
  { indicatif: "852", iso2: "HK", nom: "Hong Kong" },
  { indicatif: "853", iso2: "MO", nom: "Macao" },
  { indicatif: "855", iso2: "KH", nom: "Cambodge" },
  { indicatif: "856", iso2: "LA", nom: "Laos" },
  { indicatif: "880", iso2: "BD", nom: "Bangladesh" },
  { indicatif: "886", iso2: "TW", nom: "Taïwan" },
  { indicatif: "960", iso2: "MV", nom: "Maldives" },
  { indicatif: "961", iso2: "LB", nom: "Liban" },
  { indicatif: "962", iso2: "JO", nom: "Jordanie" },
  { indicatif: "963", iso2: "SY", nom: "Syrie" },
  { indicatif: "964", iso2: "IQ", nom: "Irak" },
  { indicatif: "965", iso2: "KW", nom: "Koweït" },
  { indicatif: "966", iso2: "SA", nom: "Arabie saoudite" },
  { indicatif: "967", iso2: "YE", nom: "Yémen" },
  { indicatif: "968", iso2: "OM", nom: "Oman" },
  { indicatif: "970", iso2: "PS", nom: "Palestine" },
  { indicatif: "971", iso2: "AE", nom: "Émirats arabes unis" },
  { indicatif: "972", iso2: "IL", nom: "Israël" },
  { indicatif: "973", iso2: "BH", nom: "Bahreïn" },
  { indicatif: "974", iso2: "QA", nom: "Qatar" },
  { indicatif: "975", iso2: "BT", nom: "Bhoutan" },
  { indicatif: "976", iso2: "MN", nom: "Mongolie" },
  { indicatif: "977", iso2: "NP", nom: "Népal" },
  { indicatif: "992", iso2: "TJ", nom: "Tadjikistan" },
  { indicatif: "993", iso2: "TM", nom: "Turkménistan" },
  { indicatif: "994", iso2: "AZ", nom: "Azerbaïdjan" },
  { indicatif: "995", iso2: "GE", nom: "Géorgie" },
  { indicatif: "996", iso2: "KG", nom: "Kirghizistan" },
  { indicatif: "998", iso2: "UZ", nom: "Ouzbékistan" },
];

// Plus long indicatif d'abord : "212" doit gagner sur un éventuel "21" à 2
// chiffres avant qu'on ne teste les indicatifs plus courts.
const PAYS_PAR_LONGUEUR = [...PAYS].sort((a, b) => b.indicatif.length - a.indicatif.length);

/** Indicatif -> drapeau, calculé (pas de glyphe à maintenir à la main) :
 * chaque lettre ISO devient l'indicateur régional Unicode correspondant. */
function drapeauDepuisIso2(iso2: string): string {
  return String.fromCodePoint(
    ...iso2.toUpperCase().split("").map(c => 127397 + c.charCodeAt(0)),
  );
}

export function paysDepuisTelephone(telephone: string | null | undefined): Pays | null {
  if (!telephone) return null;
  const brut = telephone.trim();
  const international = brut.startsWith("00") ? `+${brut.slice(2)}` : brut;
  const chiffres = international.replace(/[^0-9]/g, "");
  if (!chiffres) return null;

  // Pas de "+" ni "00" : numéro local (France).
  const aIndicatif = international.trim().startsWith("+");
  const cible = aIndicatif ? chiffres : null;

  const entree = cible
    ? PAYS_PAR_LONGUEUR.find(p => cible.startsWith(p.indicatif))
    : PAYS.find(p => p.iso2 === "FR");
  if (!entree) return null;
  return { iso2: entree.iso2, nom: entree.nom, drapeau: drapeauDepuisIso2(entree.iso2) };
}

/**
 * Le numéro tel qu'on le lit, en paires : « 0611223302 » ne doit pas
 * voisiner avec « 06 11 22 33 01 » dans la même colonne,
 * selon la saisie ou l'import. Affichage seul, le stockage reste verbatim.
 *
 * Seuls les numéros français se regroupent, la seule règle de groupement
 * qu'on connaisse sans ambiguïté : dix chiffres commençant par 0
 * (« 06 11 22 33 02 »), ou l'indicatif 33 suivi de neuf chiffres
 * (« +33 6 11 22 33 02 »). Tout autre numéro reste tel quel : un
 * groupement étranger inventé serait plus faux que la saisie.
 */
export function telephoneAffiche(telephone: string | null | undefined): string {
  if (!telephone) return "";
  const brut = telephone.trim();
  const international = brut.startsWith("00") ? `+${brut.slice(2)}` : brut;
  // Rien d'autre que des chiffres et des séparateurs usuels : sinon la
  // saisie porte un texte (« poste 12 ») qu'on ne touche pas.
  if (!/^\+?[0-9\s.\-()]+$/.test(international)) return brut;
  const chiffres = international.replace(/[^0-9]/g, "");
  const paires = (neuf: string) => neuf.slice(1).match(/../g)!.join(" ");
  if (!international.startsWith("+") && /^0[1-9][0-9]{8}$/.test(chiffres)) {
    return `${chiffres.slice(0, 2)} ${paires(chiffres.slice(1))}`;
  }
  if (international.startsWith("+") && /^33[1-9][0-9]{8}$/.test(chiffres)) {
    return `+33 ${chiffres[2]} ${paires(chiffres.slice(2))}`;
  }
  return brut;
}
