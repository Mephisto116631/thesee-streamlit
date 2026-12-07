// Chercher, parcourir, inclure ou exclure un titre depuis « Ce que j'achète » (docs/UX_2026-12.md § 13).
// La méthode ne change pas : « Inclure » impose le titre dans le calcul (au moins le poids minimal, METHODE § 4.39),
// « Exclure » le retire. Les réglages restent gardés sous leurs clés d'avant (imposes, exclus).

export type EtatTitre = "auto" | "inclus" | "exclu";
export interface Reglages { exclus: string[]; imposes: string[] }

export function etatTitre(s: string, e: Reglages): EtatTitre {
  return e.exclus.includes(s) ? "exclu" : e.imposes.includes(s) ? "inclus" : "auto";
}

/** Nouveaux réglages après un choix : un titre est soit auto, soit inclus, soit exclu (jamais deux à la fois). */
export function reglerTitre(e: Reglages, s: string, v: EtatTitre): Reglages {
  const sans = (l: string[]) => l.filter((x) => x !== s);
  return {
    exclus: v === "exclu" ? [...sans(e.exclus), s] : sans(e.exclus),
    imposes: v === "inclus" ? [...sans(e.imposes), s] : sans(e.imposes),
  };
}

export interface TitreListe {
  symbol: string;
  nom: string;
  secteur: string | null;
  risque: number | null;      // volatilité annuelle sur 3 ans (celle du calcul) ; null hors du calcul
  chg1a: number | null;       // variation sur un an
  dansCalcul: boolean;        // présent dans l'univers du calcul (3 ans d'historique)
  raison?: string | null;     // pourquoi un titre suivi est hors du calcul
}

export const RAISON_HISTORIQUE = "Pas assez d'historique (3 ans de cours) pour entrer dans le calcul.";
export const RAISON_DETRESSE = "Écarté du calcul : Z-Score sous 1,81, signe de difficulté financière.";

/** Filtre de détresse du serveur (portefeuille.FILTRE_DETRESSE) : suspendu jusqu'au verdict de l'essai (METHODE § 4.52). */
export const FILTRE_DETRESSE = false;

/** Raison affichée pour un titre suivi mais hors du calcul (mêmes règles que le serveur, METHODE §§ 4.39, 4.42 et 4.52). */
export function raisonHorsCalcul(zScore: number | null | undefined, secteur: string | null | undefined,
  filtre: boolean = FILTRE_DETRESSE): string {
  return filtre && zScore != null && zScore < 1.81 && secteur !== "Financials" ? RAISON_DETRESSE : RAISON_HISTORIQUE;
}

/** Zones du Z-Score d'Altman parmi les titres qui en ont un (fragiles d'abord). */
export function zonesZScore<T extends { z_score: number | null }>(titres: T[]): { detresse: number; grise: number; sain: number; tries: T[] } {
  const tries = titres.filter((s) => s.z_score != null).sort((a, b) => a.z_score! - b.z_score!);
  return { detresse: tries.filter((s) => s.z_score! < 1.81).length,
    grise: tries.filter((s) => s.z_score! >= 1.81 && s.z_score! <= 2.99).length,
    sain: tries.filter((s) => s.z_score! > 2.99).length, tries };
}

/** Majuscules sans accents, pour comparer « Société » et « SOCIETE ». */
export function normaliser(t: string): string {
  return t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase().trim();
}

/** Recherche par symbole ou par nom. Ordre : symbole exact, symbole qui commence par la saisie, nom qui commence par la
 *  saisie, puis le reste ; à rang égal, l'ordre alphabétique du symbole. */
export function chercherTitres(q: string, liste: TitreListe[], max = 30): TitreListe[] {
  const qq = normaliser(q);
  if (!qq) return [];
  const rang = (t: TitreListe): number => {
    const s = t.symbol.toUpperCase(), n = normaliser(t.nom);
    if (s === qq || s.split(".")[0] === qq) return 0;
    if (s.startsWith(qq)) return 1;
    if (n.startsWith(qq) || n.split(/[\s-]+/).some((m) => m.startsWith(qq))) return 2;
    if (s.includes(qq) || n.includes(qq)) return 3;
    return -1;
  };
  return liste.map((t) => [t, rang(t)] as const).filter(([, r]) => r >= 0)
    .sort((a, b) => a[1] - b[1] || a[0].symbol.localeCompare(b[0].symbol)).slice(0, max).map(([t]) => t);
}

export type Tri = "nom" | "risque" | "an";

/** Parcourir : un secteur (ou tous) et un tri. Risque du plus calme au plus agité ; variation sur un an de la plus forte à la
 *  plus faible ; les valeurs inconnues à la fin. */
export function filtrerTrier(liste: TitreListe[], secteur: string | null, tri: Tri): TitreListe[] {
  const l = secteur ? liste.filter((t) => t.secteur === secteur) : [...liste];
  const finNull = (a: number | null, b: number | null, sens: 1 | -1) =>
    a == null ? (b == null ? 0 : 1) : b == null ? -1 : sens * (a - b);
  if (tri === "risque") return l.sort((a, b) => finNull(a.risque, b.risque, 1) || a.nom.localeCompare(b.nom));
  if (tri === "an") return l.sort((a, b) => finNull(a.chg1a, b.chg1a, -1) || a.nom.localeCompare(b.nom));
  return l.sort((a, b) => (a.nom || a.symbol).localeCompare(b.nom || b.symbol, "fr"));
}

export function secteursDe(liste: TitreListe[]): string[] {
  return Array.from(new Set(liste.map((t) => t.secteur).filter((s): s is string => Boolean(s)))).sort();
}

/** Mot sur le risque d'un titre, comparé au repère du marché (S&P 500 ≈ 18 % ; en Europe, METHODE § 4.48) :
 *  « calme » sous 0,8 fois le repère, « comme le marché » jusqu'à 1,25 fois ; au-delà, des niveaux fixes. */
export function motRisque(vol: number, repere = 0.18): string {
  const e = 1e-12;   // 1,25 × 0,18 vaut 0,22499… en virgule flottante : les seuils américains restent exactement 14,4 % et 22,5 %
  return vol < 0.8 * repere - e ? "calme" : vol <= 1.25 * repere + e ? "comme le marché" : vol < 0.35 ? "agité" : vol < 0.6 ? "très agité" : "extrêmement agité";
}
