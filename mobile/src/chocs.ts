// Face aux chocs (docs/METHODE.md §§ 13 à 15).
// 1. Stress test : les crises passées rejouées sur le portefeuille d'aujourd'hui. Ce n'est PAS une prévision :
//    c'est ce qui s'est passé, avec des poids fixes pendant la chute. Titre absent à l'époque : bêta × chute du marché.
// 2. Risque du mois à venir : volatilité prévue à 22 jours de bourse par HAR-X (HAR + VIX), publiée par le serveur
//    seulement si sa confirmation sur des titres jamais utilisés (S&P MidCap 400) est réussie.
import { enEuros } from "./change";
import { covariance, type Univers } from "./optim";
import { zStudent5 } from "./strategy";

export interface Crise { nom: string; debut: string; fin: string; marche: number; retour_jours: number | null }
// change : variation du dollar en euros pendant chaque crise (portefeuille américain, METHODE § 4.43)
export interface Chocs { crises: Crise[]; rendements: (number | null)[][]; change?: (number | null)[] | null }
export interface CriseRejouee extends Crise {
  portefeuille: number; partEstimee: number;
  portefeuilleEur: number | null; marcheEur: number | null;   // vu d'euros (null : change inconnu ou marché en euros)
}
export interface LignePoids { symbol: string; poids: number }

/** Perte de chaque crise pour le portefeuille (poids fixes), la plus forte chute du marché d'abord. */
export function rejouerCrises(chocs: Chocs | null | undefined, symbols: string[], beta: number[], lignes: LignePoids[]): CriseRejouee[] {
  if (!chocs?.crises?.length || !lignes.length) return [];
  const idx = new Map(symbols.map((s, i) => [s, i]));
  const total = lignes.reduce((a, l) => a + l.poids, 0) || 1;
  return chocs.crises.map((c, k) => {
    let r = 0, estime = 0;
    for (const l of lignes) {
      const i = idx.get(l.symbol);
      const reel = i != null ? chocs.rendements[i]?.[k] : null;
      if (reel != null && Number.isFinite(reel)) r += l.poids * reel;
      else { r += l.poids * (i != null ? beta[i] : 1) * c.marche; estime += l.poids; }
    }
    const p = r / total, f = chocs.change?.[k];
    return { ...c, portefeuille: p, partEstimee: estime / total, portefeuilleEur: enEuros(p, f), marcheEur: enEuros(c.marche, f) };
  }).sort((a, b) => (a.debut < b.debut ? -1 : a.debut > b.debut ? 1 : 0));   // ordre chronologique (demande de l'utilisateur)
}

/** Volatilité annuelle du portefeuille √(wᵀΣw), corrélations de l'univers ; `vols` (facultatif) remplace la
 *  volatilité de chaque titre (Σ' = S·Σ·S, comme `avecVolIA`). Lignes absentes de l'univers : ignorées (part couverte). */
export function volPortefeuille(u: Univers, lignes: LignePoids[], vols?: (number | null)[]): { vol: number; couverture: number } | null {
  const idx = new Map(u.symbols.map((s, i) => [s, i]));
  const ls = lignes.map((l) => ({ ...l, i: idx.get(l.symbol) })).filter((l): l is LignePoids & { i: number } => l.i != null);
  if (!ls.length) return null;
  const ech = (i: number) => {
    const v = vols?.[i], sdH = Math.sqrt(Math.max(covariance(u, i, i), 0));
    return v != null && v > 0 && sdH > 0 ? v / sdH : 1;
  };
  let s = 0;
  for (const a of ls) for (const b of ls) s += a.poids * b.poids * covariance(u, a.i, b.i) * ech(a.i) * ech(b.i);
  const couverture = ls.reduce((x, l) => x + l.poids, 0);
  return { vol: Math.sqrt(Math.max(s, 0)) / (couverture || 1), couverture };
}

export const JOURS_MOIS = 22;

/** Risque du mois à venir : volatilité sur 22 jours de bourse et « mauvais cas 5 % » (loi de Student à 5 degrés, échelle σ,
 *  rendement moyen supposé nul, comme le protocole § 4.16), comparés au risque habituel (3 ans). */
export function risqueMois(u: Univers & { vol_1m?: (number | null)[] }, lignes: LignePoids[]) {
  if (!u.vol_1m?.length) return null;
  const prevu = volPortefeuille(u, lignes, u.vol_1m), habituel = volPortefeuille(u, lignes);
  if (!prevu || !habituel) return null;
  const f = Math.sqrt(JOURS_MOIS / 252);
  const z = zStudent5(0.9);                       // 5 % de chances de faire pire (une seule queue)
  const perte = (v: number) => 1 - Math.exp(-z * v * f);
  return { volAn: prevu.vol, volHabituelle: habituel.vol, mauvaisCas: perte(prevu.vol), mauvaisCasHabituel: perte(habituel.vol),
    rapport: prevu.vol / habituel.vol, couverture: prevu.couverture };
}

// ---------------------------------------------------------------------------
// Hausse ou baisse ? Répartition du risque passé (1 an de cours) entre jours de hausse et jours de baisse.
// Mesure du passé, pas une prévision du sens (docs/METHODE.md § 4.19).
// ---------------------------------------------------------------------------
export interface Asymetrie {
  partBaisse: number;      // Σ r² des jours de baisse / Σ r² : 0,5 = symétrique
  volBaisse: number;       // semi-volatilité baissière annualisée : √(252 × moyenne(min(r, 0)²))
  volHausse: number;       // semi-volatilité haussière annualisée
  pireJour: number;        // plus forte baisse en un jour de bourse
  jours: number;
}

export function asymetrie(rendements: number[]): Asymetrie | null {
  const r = rendements.filter((x) => Number.isFinite(x));
  if (r.length < 60) return null;
  let neg = 0, pos = 0;
  for (const x of r) { if (x < 0) neg += x * x; else pos += x * x; }
  const tot = neg + pos;
  if (tot <= 0) return null;
  return { partBaisse: neg / tot, volBaisse: Math.sqrt((252 * neg) / r.length), volHausse: Math.sqrt((252 * pos) / r.length),
    pireJour: Math.min(...r), jours: r.length };
}

/** Rendements quotidiens du portefeuille (poids fixes) et de chaque ligne, à partir des cours sur 1 an. */
export function rendementsQuotidiens(prix: { symbol: string; date: string; close: number }[], lignes: LignePoids[]) {
  const parTitre = new Map<string, Map<string, number>>();
  for (const p of prix) {
    if (!parTitre.has(p.symbol)) parTitre.set(p.symbol, new Map());
    parTitre.get(p.symbol)!.set(p.date, p.close);
  }
  const dates = [...new Set(prix.map((p) => p.date))].sort();
  const ls = lignes.filter((l) => parTitre.has(l.symbol));
  const total = ls.reduce((a, l) => a + l.poids, 0);
  const parLigne: Record<string, number[]> = Object.fromEntries(ls.map((l) => [l.symbol, []]));
  const portefeuille: number[] = [];
  for (let k = 1; k < dates.length; k++) {
    let rp = 0, w = 0;
    for (const l of ls) {
      const a = parTitre.get(l.symbol)!.get(dates[k - 1]), b = parTitre.get(l.symbol)!.get(dates[k]);
      if (a && b) { const x = b / a - 1; parLigne[l.symbol].push(x); rp += l.poids * x; w += l.poids; }
    }
    if (w > 0.8 * total) portefeuille.push(rp / w);
  }
  return { portefeuille, parLigne, couverture: total };
}

/** Bilan sur le passé du « mauvais cas » du mois (laboratoire, titres jamais vus par le modèle), affiché tant que le bilan
 *  en conditions réelles est en attente (UX § 22). null si la part n'est pas publiée, ou si l'avertissement la montre déjà. */
export function bilanPasseMois(info: { part_depassements?: number | null; couverture_n?: number | null;
  debut_test?: string | null; avertissement?: boolean; reel?: { verdict?: string } | null } | null | undefined):
  { part: number; n: number | null; debut: string | null; prudent: boolean } | null {
  if (!info || info.part_depassements == null || !Number.isFinite(info.part_depassements) || info.avertissement) return null;
  if (info.reel && info.reel.verdict && info.reel.verdict !== "en attente") return null;
  return { part: info.part_depassements, n: info.couverture_n ?? null, debut: info.debut_test ?? null,
           prudent: info.part_depassements < 0.05 };
}
