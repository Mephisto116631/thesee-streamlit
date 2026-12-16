// Nouveautés : ce qui change dans l'appli, en mots simples, du plus récent au plus ancien (docs/UX_2026-12.md § 25).
// Règle : chaque PR qui change ce que l'on voit, ou la méthode, ajoute son entrée en tête de liste, dans la même PR.
import { useEffect, useState } from "preact/hooks";
import type { Marche } from "./marche";
import { problemesNonVus } from "./surveillance";

export interface Nouveaute {
  n: number;           // numéro croissant : ce qui a été vu se repère par le plus grand numéro lu
  date: string;        // AAAA-MM-JJ, jour de la mise en ligne
  titre: string;
  texte: string;       // une ou deux phrases : ce qui change pour toi
  marche?: Marche;     // si un seul marché est concerné
  lien?: string;       // écran où le voir
}

export const NOUVEAUTES: Nouveaute[] = [
  { n: 54, date: "2026-12-16", titre: "Passer les ordres un par un", lien: "#/portefeuille",
    texte: "Dans « Passer les ordres », « Un ordre à la fois » montre un seul ordre en grand : la quantité et le prix limite se copient séparément, et l'appli retient où tu en es pendant que tu es dans Trade Republic." },
  { n: 53, date: "2026-12-16", titre: "L'appli voit aussi un jeton expiré", lien: "#/parametres",
    texte: "Si les 3 calculs du jour lancés par Supabase s'arrêtent (jeton GitHub expiré) alors que celui du soir tourne encore, la surveillance le signale ici, avec la marche à suivre pour remplacer le jeton." },
  { n: 52, date: "2026-12-14", titre: "Les titres de la poche risquée ouvrent leur fiche", lien: "#/portefeuille",
    texte: "Dans la poche risquée, touche le nom d'un titre (IDR.MC, ASML.AS…) pour ouvrir sa fiche, comme dans le tableau des achats." },
  { n: 51, date: "2026-12-14", titre: "Le nombre de lignes parle de ton argent", lien: "#/portefeuille",
    texte: "Sous le curseur du nombre de lignes, l'essai du labo est ramené à 100 € versés, au lieu de ses 93 000 € pour 20 ans de versements. Si tu paies des frais par ordre, une ligne dit ce que coûte l'achat avec ton montant." },
  { n: 50, date: "2026-12-12", titre: "L'appli surveille ses calculs", lien: "#/parametres",
    texte: "Si un calcul tombe en panne sur GitHub ou annonce un abandon à venir, l'appli le signale ici, avec la phrase à donner pour réparer. Détail dans Paramètres › Surveillance des calculs." },
  { n: 49, date: "2026-12-11", titre: "Et si les actions rapportaient moins ?", lien: "#/portefeuille",
    texte: "Sous la probabilité d'être en gain, la même avec une prime de risque de 3 % au lieu de 5 % : le bas de la fourchette des études." },
  { n: 48, date: "2026-12-11", titre: "Des chiffres du passé flattés : l'appli le dit partout", lien: "#/parametres",
    texte: "Il manque aux essais environ 39 % des sociétés de 2008 (faillies, rachetées). Chaque rendement passé affiché le rappelle désormais." },
  { n: 47, date: "2026-12-11", titre: "Le suivi réel demandera plus de recul", lien: "#/risque",
    texte: "Les tests tiennent désormais compte du risque qui évolue par vagues. Le suivi réel de la prévision de risque ne pourra conclure que vers 2034, et non plus 2031." },
  { n: 46, date: "2026-12-11", titre: "Gagner du pouvoir d'achat", lien: "#/portefeuille",
    texte: "Sous les probabilités d'être en gain, une ligne dit aussi la probabilité de faire mieux que l'inflation (2 % par an)." },
  { n: 45, date: "2026-12-11", titre: "Et un simple ETF ?", marche: "us", lien: "#/portefeuille",
    texte: "Dans Portefeuille, groupe « Le risque » : le portefeuille conseillé tenu sur un compte-titres, comparé au backtest à un "
      + "ETF S&P 500 dans un PEA, impôts et frais comptés. La carte s'affiche dès que le labo a fait l'essai." },
  { n: 44, date: "2026-12-11", titre: "Quelle source tient le mieux ta limite", lien: "#/portefeuille",
    texte: "Dans « Fiabilité du risque », en mode « Je limite le risque » : si l'autre façon de mesurer le risque a tenu ta limite "
      + "nettement plus souvent par le passé, l'appli le dit et propose de l'utiliser." },
  { n: 43, date: "2026-12-11", titre: "PEA : verser 2 fois par an", marche: "eu", lien: "#/portefeuille",
    texte: "Dans « J'ajoute de l'argent », sur l'onglet Europe : le labo conseille de verser dans le PEA 2 fois par an, au moment "
      + "des révisions (janvier et juillet), plutôt que tous les 2 mois. Pas moins bien, et moins d'ordres." },
  { n: 42, date: "2026-12-11", titre: "Trade Republic, pas à pas", lien: "#/portefeuille",
    texte: "Dans le plan d'achat, « Passer les ordres sur Trade Republic, pas à pas » : le compte, la recherche du titre, l'ordre à "
      + "cours limité, l'heure, la confirmation, puis « J'ai passé ces ordres »." },
  { n: 41, date: "2026-12-10", titre: "J'ajoute de l'argent : 2 lignes par apport", lien: "#/portefeuille",
    texte: "Quand tu ajoutes de l'argent, l'appli ne propose plus que les 2 lignes les plus en retard sur leur part prévue : 2 ordres "
      + "au lieu d'une dizaine. Le labo a vérifié que cela ne fait pas moins bien, aux États-Unis comme dans le PEA." },
  { n: 40, date: "2026-12-10", titre: "Nombre de lignes : un curseur", lien: "#/portefeuille",
    texte: "Dans Portefeuille, sous le choix du risque : au plus 6, 8, 10 ou 12 lignes. Dessous, ce que l'essai du labo a mesuré "
      + "pour ce nombre : rendement, pire baisse, valeur finale et frais. 12 reste le réglage par défaut." },
  { n: 39, date: "2026-12-10", titre: "PEA : actions entières seulement", marche: "eu", lien: "#/portefeuille",
    texte: "Sur l'onglet Europe, le plan d'achat et « J'ajoute de l'argent » comptent en actions entières, comme le PEA l'impose. "
      + "L'argent qui reste achète une action de plus pour la ligne la plus en retard, si son prix tient dedans." },
  { n: 38, date: "2026-12-10", titre: "Le choix du risque est revenu en haut", lien: "#/portefeuille",
    texte: "Dans Portefeuille, sous la jauge du risque : « Historique 3 ans » ou « Prévision 6 mois », pour voir tout de suite ce que "
      + "ça change sur les actions et les montants. Le ⓘ explique les deux en clair." },
  { n: 37, date: "2026-12-10", titre: "Europe : la nervosité du marché européen", marche: "eu", lien: "#/",
    texte: "Sur l'onglet Europe, l'humeur du marché juge la nervosité avec une mesure européenne (le VSTOXX, sinon la volatilité "
      + "réelle de l'Euro Stoxx 50 sur le dernier mois), comparée aux jours depuis 2007. Le VIX américain reste dans le détail." },
  { n: 36, date: "2026-12-10", titre: "Curseur du crédit : du passé à aujourd'hui", lien: "#/",
    texte: "Le curseur du crédit se lit maintenant de gauche à droite, du plus ancien au plus récent : −20 ans, −10 ans, −5 ans, "
      + "−3 ans, −1 an, −6 mois, jusqu'à aujourd'hui." },
  { n: 35, date: "2026-12-10", titre: "J'ajoute de l'argent", lien: "#/portefeuille",
    texte: "Dans Portefeuille, sous le plan d'achat : tape un montant, l'appli lit tes positions et dit quoi acheter sans rien vendre. "
      + "La cible est recalculée avec les données du jour si l'essai du labo l'a adoptée, sinon c'est celle de la révision." },
  { n: 34, date: "2026-12-10", titre: "Ton avis sur les pages « À vérifier »",
    texte: "Sous une présentation « À vérifier », dis si c'est la bonne entreprise ou non (connecté). L'effet est immédiat, et la mise à "
      + "jour mensuelle s'en sert : une page juste devient la présentation, une page fausse n'est plus proposée." },
  { n: 33, date: "2026-12-10", titre: "Crédit : choisis la période", lien: "#/",
    texte: "Sous la ligne du crédit (Accueil et onglet Risque), un curseur de 6 mois à 20 ans : le crédit d'aujourd'hui est-il cher "
      + "par rapport à cette période ? Le mot de l'humeur du marché suit ton choix. Par défaut, rien ne change." },
  { n: 32, date: "2026-12-10", titre: "Poche Tech : aussi le Nasdaq-100", lien: "#/portefeuille",
    texte: "La poche risquée automatique choisit maintenant parmi les actions Tech du S&P 500 et du Nasdaq-100 (ASML, ARM, Shopify…). "
      + "Ses lignes restent les mêmes jusqu'à la prochaine révision." },
  { n: 31, date: "2026-12-10", titre: "Présentations « À vérifier »",
    texte: "Quand l'appli n'a pas pu prouver qu'une page Wikipédia est bien la bonne entreprise, elle la montre quand même avec la "
      + "pastille « À vérifier » (ou un lien pour chercher). Dans « Quels titres bougent ? », le bouton « À vérifier » les regroupe." },
  { n: 30, date: "2026-12-10", titre: "Humeur du marché : la cause à côté du mot", lien: "#/",
    texte: "Sur l'Accueil, à côté de « Tendu » ou « Normal », ce qui fait pencher l'humeur : le VIX, le crédit ou la tendance. "
      + "Le VIX garde sa jauge, et le crédit et la tendance ont maintenant leur ligne, avec leur chiffre." },
  { n: 29, date: "2026-12-10", titre: "Ce que fait chaque entreprise", lien: "#/portefeuille",
    texte: "Sur la fiche d'un titre et dans la carte d'une ligne : deux phrases pour savoir ce que fait l'entreprise, tirées de "
      + "Wikipédia (en anglais quand il n'y a pas de page en français, c'est indiqué). Les ETF ont une ligne écrite par Thésée." },
  { n: 28, date: "2026-12-10", titre: "Accueil et Portefeuille simplifiés", lien: "#/portefeuille",
    texte: "Accueil : le marché, ton argent, tes portefeuilles, puis le conseil. Portefeuille : l'essentiel en vue, le reste dans "
      + "« En savoir plus » (les actions, le risque, la simulation). L'humeur du marché dit ce qui pèse." },
  { n: 27, date: "2026-12-08", titre: "Une poche risquée à côté de la base", lien: "#/portefeuille",
    texte: "Dans Portefeuille, carte « USA · risqué » ou « Europe · risqué » : 10 % du montant dans des titres de ton choix. L'appli "
      + "montre leur corrélation avec la base, la part du risque qu'ils prennent, et peut garder ton risque total constant." },
  { n: 26, date: "2026-12-08", titre: "Explorer les hausses et les chutes", marche: "us", lien: "#/explorer",
    texte: "Choisis un mouvement (par exemple +20 % en une semaine) et vois ce qui a suivi depuis 2006 : moyenne, médiane, pires "
      + "et meilleurs cas, avec des exemples réels à vérifier sur un graphique. Des exemples aussi sous chaque résultat du labo." },
  { n: 25, date: "2026-12-08", titre: "Hausses, résultats, graphiques : rien de fiable", marche: "us", lien: "#/risque/ia",
    texte: "78 nouveaux patterns testés depuis 2006 : après une forte hausse, après l'annonce des résultats, après une cassure ou "
      + "un croisement de moyennes. Aucun ne se répète de façon fiable, frais compris. Ce qui se prévoit, c'est le risque, pas la "
      + "direction des cours." },
  { n: 24, date: "2026-12-07", titre: "Après une chute : pas de pattern fiable", marche: "us", lien: "#/risque/ia",
    texte: "54 patterns testés depuis 2006 : chute de 5 à 15 % en 1 à 10 jours, puis les jours suivants. Aucun ne se répète de façon "
      + "fiable après 2016. Le tableau donne la reprise moyenne et la part des actions revenues à leur cours d'avant en un mois." },
  { n: 23, date: "2026-12-07", titre: "Seuils par horizon : des repères", marche: "us", lien: "#/risque/ia",
    texte: "Sur 100 000 achats au hasard depuis 2006 : combien de temps une action reste sous son prix d'achat, de 1 mois à 1 an, "
      + "selon son risque. Vendre quand ce seuil est tenu 10 jours n'a pas aidé : les actions vendues sont surtout remontées "
      + "ensuite. Les seuils servent de repères." },
  { n: 22, date: "2026-12-07", titre: "Stop-loss testé : non retenu", marche: "us", lien: "#/risque/ia",
    texte: "Vendre une action, ou tout le portefeuille, sous un seuil a été testé depuis 2006 (6 règles). Utile en 2008, coûteux "
      + "ensuite : mettre un peu moins en actions protège autant et rapporte plus. Un seuil appris pour chaque action ne s'est pas "
      + "répété après 2016. Détail dans « Examen approfondi »." },
  { n: 21, date: "2026-12-07", titre: "Une société, une seule ligne", marche: "us", lien: "#/portefeuille",
    texte: "Dans les portefeuilles prudents (« Je limite le risque »), Alphabet pouvait être conseillée deux fois (GOOGL et GOOG), "
      + "jusqu'à 28 %, au-dessus de la limite de 20 %. Le conseil ne garde plus qu'une catégorie d'actions par société, dès "
      + "maintenant. Tu peux toujours inclure GOOG toi-même." },
  { n: 20, date: "2026-12-07", titre: "Toutes les méthodes jugées ensemble", lien: "#/risque/ia",
    texte: "Chaque mois, la prévision publiée est comparée à toutes les autres méthodes en même temps, et plus seulement deux par "
      + "deux. Résultat dans « Examen approfondi » ; aucune décision ne change sans un examen écrit d'avance." },
  { n: 19, date: "2026-12-07", titre: "Concentration du portefeuille", lien: "#/portefeuille",
    texte: "Dans « Détail des titres » : la part des 3 premières sociétés et du plus gros secteur, comparée à son poids estimé dans "
      + "le S&P 500. Deux catégories d'actions d'une même société (GOOG et GOOGL) sont signalées." },
  { n: 18, date: "2026-12-07", titre: "Vrais bilans : règles fixées d'avance", lien: "#/risque/ia",
    texte: "Les règles qui jugeront les prévisions en conditions réelles sont écrites avant le premier bilan (13 mai 2027). Une "
      + "prévision nettement moins bonne en réel est retirée, même si le test sur le passé reste bon. L'onglet Risque donne la date "
      + "de la première conclusion possible." },
  { n: 17, date: "2026-12-07", titre: "Monte-Carlo : le temps au point touché", lien: "#/portefeuille",
    texte: "Quand tu glisses le doigt sur le graphique des probabilités, le temps visé («\u00a06 mois · juin 2027\u00a0») s'affiche en bas et la "
      + "valeur à gauche. Les graphiques de l'appli retrouvent aussi la hauteur prévue : ils étaient trop petits." },
  { n: 16, date: "2026-12-07", titre: "Couleur des ratios comparée à l'indice", lien: "#/",
    texte: "Sur l'Accueil, les cases « Rentabilité pour 1 % de risque » et « Ratio de Sharpe » sont vertes si ton portefeuille fait "
      + "mieux que l'indice de son marché, dont la valeur est écrite dessous. Elles ne changent plus de couleur d'un marché à l'autre." },
  { n: 15, date: "2026-12-07", titre: "Au plus 30 % par secteur en Europe", marche: "eu", lien: "#/portefeuille",
    texte: "Testé sur le passé, ce plafond évite qu'un secteur pèse trop, sans coûter de rendement. Il s'appliquera à partir de la "
      + "révision du 1er juillet 2027. Aux États-Unis, il n'a pas été retenu." },
  { n: 14, date: "2026-12-07", titre: "Fragilité des entreprises : pour information", marche: "us", lien: "#/risque",
    texte: "Le Z-Score est calculé pour tout le S&P 500 à partir des comptes officiels (SEC). Un filtre qui écartait les entreprises "
      + "fragiles a été testé puis retiré : il n'améliorait pas le risque." },
  { n: 13, date: "2026-12-07", titre: "Bilans : le passé en attendant le réel", lien: "#/risque/ia",
    texte: "Tant que le premier bilan en conditions réelles n'est pas arrivé, l'appli rappelle le résultat du test sur le passé." },
  { n: 12, date: "2026-12-07", titre: "Révision : une liste récente est gardée", lien: "#/portefeuille",
    texte: "Au changement de semestre, une liste conseillée figée depuis moins de 3 mois est gardée au lieu d'être refaite : moins "
      + "d'ordres, moins de frais." },
  { n: 11, date: "2026-12-07", titre: "Carte du crédit plus juste", lien: "#/risque",
    texte: "Elle compare au niveau habituel (la vraie médiane) sur la bonne période. En Europe, elle suit le High Yield de la zone euro." },
  { n: 10, date: "2026-12-06", titre: "Onglet Risque selon le marché", lien: "#/risque/ia",
    texte: "L'onglet Risque suit le marché choisi, et tous les examens du laboratoire sont de nouveau visibles, chacun avec sa date." },
  { n: 9, date: "2026-12-06", titre: "Risque prévu par l'IA en Europe", marche: "eu", lien: "#/portefeuille",
    texte: "Le choix « Risque mesuré avec : Historique 3 ans | Prévision IA + HAR » existe aussi en Europe, quand les tests européens "
      + "le permettent." },
  { n: 8, date: "2026-12-06", titre: "Mes deux portefeuilles", lien: "#/",
    texte: "Sur l'Accueil : le total placé, la part de chaque marché et le risque de l'ensemble, en euros." },
  { n: 7, date: "2026-12-06", titre: "Impôt des révisions et argent neuf", lien: "#/positions",
    texte: "Dans Positions, sur le compte-titres, l'impôt estimé des ventes d'une révision est affiché. Le choix « Sans rien vendre » "
      + "dit combien ajouter pour revenir au conseil sans vendre." },
  { n: 6, date: "2026-12-06", titre: "Suivi depuis la révision", lien: "#/portefeuille",
    texte: "Le Portefeuille montre ce qu'a fait le portefeuille conseillé depuis la dernière révision, à côté de l'indice." },
  { n: 5, date: "2026-12-06", titre: "Le portefeuille américain vu d'euros", marche: "us", lien: "#/portefeuille",
    texte: "Sous la jauge du risque : le risque et la rentabilité vus d'un compte en euros. Les pertes des crises comptent aussi le dollar." },
  { n: 4, date: "2026-12-06", titre: "Chercher et inclure n'importe quel titre", lien: "#/portefeuille",
    texte: "Dans « Ce que j'achète » : une recherche, la liste de tous les titres suivis, et un bouton ⋯ sur chaque ligne pour "
      + "l'inclure ou l'exclure." },
  { n: 3, date: "2026-12-05", titre: "Bouton USA | Europe", lien: "#/",
    texte: "Deux portefeuilles séparés : actions américaines sur compte-titres, actions de la zone euro sur PEA. Le bouton en haut "
      + "des écrans passe de l'un à l'autre." },
  { n: 2, date: "2026-12-04", titre: "Scénarios et probabilité de gain", lien: "#/portefeuille",
    texte: "Courbes de hausse, de stabilité et de baisse pour le portefeuille et chaque titre, et probabilité d'être en gain selon "
      + "la durée de placement." },
  { n: 1, date: "2026-12-04", titre: "Poche sans risque", lien: "#/portefeuille",
    texte: "En mode « Je limite le risque », sous une certaine limite, l'appli garde les mêmes actions et place le reste sans risque." },
];

const CLE = "thesee:nouveautes:vu";
const EVENEMENT = "thesee:nouveautes";

/** Plus grand numéro déjà vu (null : écran jamais ouvert) */
export function lireVu(): number | null {
  try { const v = localStorage.getItem(CLE); return v == null ? null : Number(v); } catch { return null; }
}

/** Marque toute la liste comme vue (à l'ouverture de l'écran) */
export function marquerVu(liste: Nouveaute[] = NOUVEAUTES): void {
  const max = Math.max(0, ...liste.map((x) => x.n));
  try { localStorage.setItem(CLE, String(max)); } catch { /* stockage indisponible : rien de grave */ }
  try { dispatchEvent(new Event(EVENEMENT)); } catch { /* hors navigateur */ }
}

export const estNouvelle = (x: Nouveaute, vu: number | null): boolean => vu == null || x.n > vu;

export const nombreNonVues = (vu: number | null, liste: Nouveaute[] = NOUVEAUTES): number =>
  liste.filter((x) => estNouvelle(x, vu)).length;

/** Regroupe par jour, dans l'ordre de la liste */
export function parJour(liste: Nouveaute[] = NOUVEAUTES): { date: string; items: Nouveaute[] }[] {
  const out: { date: string; items: Nouveaute[] }[] = [];
  for (const x of liste) {
    const g = out[out.length - 1];
    if (g && g.date === x.date) g.items.push(x); else out.push({ date: x.date, items: [x] });
  }
  return out;
}

/** Nombre de nouveautés pas encore vues, mis à jour quand l'écran est ouvert */
export function useNonVues(): number {
  const [, maj] = useState(0);
  useEffect(() => {
    const f = () => maj((x) => x + 1);
    addEventListener(EVENEMENT, f);
    addEventListener("thesee:surveillance", f);
    return () => { removeEventListener(EVENEMENT, f); removeEventListener("thesee:surveillance", f); };
  }, []);
  // Un problème de calcul pas encore vu compte comme une nouveauté (UX § 56)
  return nombreNonVues(lireVu()) + problemesNonVus();
}
