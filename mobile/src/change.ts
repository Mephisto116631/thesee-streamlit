// Le portefeuille américain vu d'euros (docs/METHODE.md § 4.43 ; docs/UX_2026-12.md § 14).
// Un titre américain rapporte en euros (1 + r)(1 + f) − 1, f = variation de la valeur du dollar en euros.
// Risque vu d'euros : σ²_$ + 2 Σ w_i c_i + σ_f² ; rentabilité : μ_$ − (taux US − taux euro) + Σ w_i c_i
// (le change ne rapporte rien en moyenne au-delà de l'écart des taux : ce qu'obtient un placement couvert).
// Affichage seulement : le choix du portefeuille et la limite de risque restent en dollars (examen_change).
import type { LignePoids } from "./chocs";

export interface Change {
  symbole?: string;
  vol: number;                  // σ_f : volatilité annuelle du dollar en euros (3 ans)
  cov: number[];                // c_i = cov(r_i, f) annualisée, titres du calcul (ordre de univers_facteurs.symbols)
  cov_hors?: number[];          // idem, titres hors S&P 500 (ordre de hors_sp500.symbols)
  jours?: number;
  eurusd?: number;
  date?: string;
  taux_eur: number;             // €STR (ou repli 2 %)
  taux_eur_date?: string | null;
}

interface AvecChange { symbols: string[]; hors_sp500?: { symbols?: string[] } | null; change?: Change | null }

/** c_i de chaque titre publié (titres du calcul et hors S&P 500), par symbole. */
export function covDollar(uf: AvecChange | null | undefined): Map<string, number> | null {
  const ch = uf?.change;
  if (!uf || !ch?.cov?.length) return null;
  const m = new Map<string, number>();
  uf.symbols.forEach((s, i) => { if (ch.cov[i] != null) m.set(s, ch.cov[i]); });
  (uf.hors_sp500?.symbols ?? []).forEach((s, j) => { const c = ch.cov_hors?.[j]; if (c != null) m.set(s, c); });
  return m;
}

export interface VuDEuros {
  volatilite: number;           // portefeuille entier (part en actions et poche sans risque, déjà en euros)
  rendement: number;
  volActions: number;           // part en actions seule
  rendementActions: number;
  rendementChangeStable: number;   // autre hypothèse (citée, non utilisée) : le dollar stable en moyenne
  ecartTaux: number;            // taux américain − taux euro
  effetCov: number;             // Σ w_i c_i
  couverture: number;           // part des poids dont la covariance avec le dollar est connue
}

/** Risque et rentabilité vus d'euros. volUsd, rendUsd : part en actions, en dollars ; partActions : le reste est
 *  dans la poche sans risque (en euros, rPoche, aucun change). */
export function vuDEuros(lignes: LignePoids[], volUsd: number, rendUsd: number, ch: Change, cov: Map<string, number>,
  tauxUsd: number, partActions = 1, rPoche = 0): VuDEuros {
  const total = lignes.reduce((a, l) => a + l.poids, 0) || 1;
  let wc = 0, couverture = 0;
  for (const l of lignes) {
    const c = cov.get(l.symbol);
    if (c != null && Number.isFinite(c)) { wc += (l.poids / total) * c; couverture += l.poids / total; }
  }
  const volActions = Math.sqrt(Math.max(volUsd * volUsd + 2 * wc + ch.vol * ch.vol, 0));
  const ecartTaux = tauxUsd - ch.taux_eur;
  const rendementActions = rendUsd - ecartTaux + wc;
  const x = Math.max(0, Math.min(1, partActions));
  return {
    volatilite: x * volActions, rendement: x * rendementActions + (1 - x) * rPoche, volActions, rendementActions,
    rendementChangeStable: x * (rendUsd + wc) + (1 - x) * rPoche, ecartTaux, effetCov: wc, couverture,
  };
}

/** Perte (ou gain) vu d'euros, connaissant la variation f du dollar en euros sur la même période. */
export function enEuros(r: number, f: number | null | undefined): number | null {
  return f == null || !Number.isFinite(f) ? null : (1 + r) * (1 + f) - 1;
}
