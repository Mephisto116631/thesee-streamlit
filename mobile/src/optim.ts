// Optimisation de portefeuille sur le téléphone, avec les hypothèses de l'utilisateur.
// Le serveur publie les « ingrédients » des ~500 titres du S&P 500 (rendements
// historiques, bêtas, covariance) ; ici on recalcule rendements attendus et frontière.
// Même algorithme que le serveur (portefeuille.py) : journal des choix dans docs/METHODE.md.
//
// Covariance sous forme factorielle : Σ = B·Bᵀ + diag(D) (20 composantes principales +
// risque propre de chaque titre). Une matrice 500 x 500 pèserait ~3 Mo ; ainsi ~150 Ko,
// et Σw ne coûte que 500 x 20 opérations. Ancien format (`cov` dense) toujours lu.
//
// Méthode : pour une grille de compromis risque/rendement λ, on minimise
//   f(w) = wᵀΣw − λ·wᵀμ   sous   0 ≤ w ≤ plafond, Σw = 1
// par gradient projeté accéléré (FISTA). Chaque λ donne un point de la frontière.
// Puis épuration : au plus N lignes d'au moins p %, en ré-optimisant sur les lignes gardées.
import { MEME_SOCIETE } from "./concentration";

export interface Univers {
  symbols: string[]; mu_hist: number[]; beta: number[]; jours: number;
  facteurs?: number[][];   // B : n x k
  idio?: number[];         // D : risque propre (variance) de chaque titre
  cov?: number[][];        // ancien format : covariance dense (n x n)
  vol_ia?: (number | null)[];   // volatilité annuelle prévue par l'IA de risque (6 mois)
  sp500?: boolean[];       // membre du S&P 500 ; les autres titres (Nasdaq-100, ETF) ne servent que s'ils sont imposés
  secteurs?: (string | null)[];   // secteur de chaque titre (publié avec le plafond par secteur, METHODE § 4.53)
  plafond_secteur?: number | null; // poids maximal d'un secteur pour les listes qui le portent (Europe, § 4.53)
}

export interface HypothesesModele {
  tauxSansRisque: number;   // 0.0435
  primeRisque: number;      // 0.05
  poidsHistorique: number;  // 0.10
  poidsMax: number;         // 0.20
  nMaxLignes: number;       // 12
  poidsMin: number;         // 0.03
  sourceVol?: "historique" | "ia"; // volatilités utilisées : 3 ans d'historique, ou prévues par l'IA
  imposes?: string[];        // titres que l'utilisateur veut garder (au moins le poids minimal)
  plafondSecteur?: number | null; // plafond par secteur (§ 4.53) : seulement si la révision en vigueur le porte
}

/** Bloc publié à part par le serveur : titres suivis hors S&P 500 (Nasdaq-100, ETF), sur les facteurs du S&P 500 (METHODE § 4.39). */
export interface HorsIndice {
  symbols: string[]; mu_hist: number[]; beta: number[]; facteurs: number[][]; idio: number[];
  vol_ia?: (number | null)[]; chocs_rendements?: (number | null)[][];
}

const fusions = new WeakMap<object, Univers>();
/** Univers du S&P 500 + titres hors S&P 500 (marqués `sp500: false`). Même objet renvoyé pour la même entrée (calculs mémorisés).
 *  Les anciennes réponses du serveur, sans bloc `hors_sp500`, sont renvoyées telles quelles. */
export function avecHorsIndice<U extends Univers>(u: (U & { hors_sp500?: HorsIndice | null }) | null | undefined): U | undefined {
  if (!u) return undefined;
  const h = u.hors_sp500;
  if (!h?.symbols?.length || !u.facteurs || !u.idio) return u;
  const deja = fusions.get(u);
  if (deja) return deja as U;
  const n = u.symbols.length, m = h.symbols.length;
  const vides = <T,>(k: number): (T | null)[] => Array.from({ length: k }, () => null);
  const x = u as U & { vol_1m?: (number | null)[]; chocs?: { crises: unknown[]; rendements: (number | null)[][] } | null };
  const r: any = {
    ...u,
    symbols: [...u.symbols, ...h.symbols], mu_hist: [...u.mu_hist, ...h.mu_hist], beta: [...u.beta, ...h.beta],
    facteurs: [...u.facteurs, ...h.facteurs], idio: [...u.idio, ...h.idio],
    sp500: [...Array(n).fill(true), ...Array(m).fill(false)],
  };
  delete r.hors_sp500;
  if (u.vol_ia) r.vol_ia = [...u.vol_ia, ...(h.vol_ia ?? vides(m))];
  if (u.secteurs) r.secteurs = [...u.secteurs, ...vides<string>(m)];
  if (x.vol_1m) r.vol_1m = [...x.vol_1m, ...vides(m)];   // risque du mois : pas testé hors S&P 500, on garde le risque habituel
  if (x.chocs?.rendements) r.chocs = { ...x.chocs, rendements: [...x.chocs.rendements, ...(h.chocs_rendements ?? [])] };
  fusions.set(u, r);
  return r as U;
}

/** Titres hors S&P 500 que l'utilisateur n'a pas imposés : retirés du calcul (le conseil par défaut reste sur le S&P 500). */
export function horsIndiceNonImposes(u: Univers, imposes: string[]): string[] {
  return u.sp500 ? u.symbols.filter((s, i) => u.sp500![i] === false && !imposes.includes(s)) : [];
}

/** § 4.56 : une société, une seule ligne. Catégorie d'actions secondaire (GOOG, FOX, NWS) retirée du calcul quand sa catégorie
 *  principale est dans l'univers et n'est pas exclue, sauf si l'utilisateur l'a incluse. S'applique aussi à une liste figée. */
export function secondairesNonImposees(u: Univers, imposes: string[], exclus: string[] = []): string[] {
  const ici = new Set(u.symbols.filter((s) => !exclus.includes(s)));
  return u.symbols.filter((s) => MEME_SOCIETE[s] !== undefined && ici.has(MEME_SOCIETE[s]) && !imposes.includes(s));
}

/** Univers sans les titres exclus par l'utilisateur (même ingrédients, mêmes calculs). */
export function sousUnivers(u: Univers, exclus: string[]): Univers {
  if (!exclus.length) return u;
  const garde = u.symbols.map((s, i) => [s, i] as const).filter(([s]) => !exclus.includes(s)).map(([, i]) => i);
  return {
    ...u,
    symbols: garde.map((i) => u.symbols[i]), mu_hist: garde.map((i) => u.mu_hist[i]), beta: garde.map((i) => u.beta[i]),
    ...(u.facteurs ? { facteurs: garde.map((i) => u.facteurs![i]), idio: garde.map((i) => u.idio![i]) }
      : { cov: garde.map((i) => garde.map((j) => u.cov![i][j])) }),
    vol_ia: u.vol_ia ? garde.map((i) => u.vol_ia![i]) : undefined,
    sp500: u.sp500 ? garde.map((i) => u.sp500![i]) : undefined,
    secteurs: u.secteurs ? garde.map((i) => u.secteurs![i]) : undefined,
  };
}

/** Covariance entre deux titres (forme factorielle ou dense). */
export function covariance(u: Univers, i: number, j: number): number {
  if (u.facteurs) {
    const a = u.facteurs[i], b = u.facteurs[j];
    let s = i === j ? u.idio![i] : 0;
    for (let k = 0; k < a.length; k++) s += a[k] * b[k];
    return s;
  }
  return u.cov![i][j];
}
export const variance = (u: Univers, i: number) => covariance(u, i, i);

/** Volatilité historique (3 ans) de chaque titre : racine de la diagonale de la covariance. */
export const volHistorique = (u: Univers) => u.symbols.map((_, i) => Math.sqrt(Math.max(variance(u, i), 0)));

/** Covariance avec les volatilités prévues par l'IA et les corrélations historiques (3 ans).
 *  Titre sans prévision : volatilité historique conservée. */
export function avecVolIA(u: Univers): Univers {
  if (!u.vol_ia?.length) return u;
  const sdH = volHistorique(u);
  const sd = sdH.map((v, i) => (u.vol_ia![i] != null && u.vol_ia![i]! > 0 ? u.vol_ia![i]! : v));
  const s = sd.map((v, i) => (sdH[i] > 0 ? v / sdH[i] : 1));
  // Σ' = S·Σ·S (S = diag(vol prévue / vol historique)) : corrélations inchangées
  if (u.facteurs) return { ...u, facteurs: u.facteurs.map((r, i) => r.map((x) => x * s[i])), idio: u.idio!.map((d, i) => d * s[i] * s[i]) };
  const cov = u.cov!.map((r, i) => r.map((c, j) => c * s[i] * s[j]));
  return { ...u, cov };
}

export interface Point { rendement: number; volatilite: number; sharpe: number; lignes: { symbol: string; poids: number }[] }

export function rendementsAttendus(u: Univers, h: HypothesesModele): number[] {
  return u.beta.map((b, i) => (1 - h.poidsHistorique) * (h.tauxSansRisque + b * h.primeRisque) + h.poidsHistorique * u.mu_hist[i]);
}

/** Projection euclidienne sur {min_i ≤ w_i ≤ cap, Σw = 1} et, si `groupes` est donné, poids de chaque groupe (secteur)
 *  ≤ plafond (METHODE § 4.53, même calcul que portefeuille.projeter). Les secteurs ne se recouvrent pas : la solution exacte
 *  est w_i = clip(v_i − max(τ, s_k)), où s_k ramène le secteur k à son plafond et τ ramène la somme à 1.
 *  Un secteur dont les minimums imposés dépassent le plafond garde leur total pour plafond ; des plafonds impossibles
 *  (trop peu de secteurs) sont ignorés. `min` : poids minimal par titre (> 0 pour un titre imposé par l'utilisateur). */
export function projeterSimplexePlafonne(v: Float64Array, cap: number, min?: Float64Array, groupes?: ArrayLike<number>,
  plafond?: number | null): Float64Array {
  const w = projeterSimplexe(v, cap, min);
  if (!groupes || plafond == null) return w;
  const n = v.length;
  const bas = (i: number) => (min ? min[i] : 0);
  let ng = 0; for (let i = 0; i < n; i++) ng = Math.max(ng, groupes[i] + 1);
  const nG = new Array<number>(ng).fill(0), basG = new Array<number>(ng).fill(0), sommeW = new Array<number>(ng).fill(0);
  const membres: number[][] = Array.from({ length: ng }, () => []);
  for (let i = 0; i < n; i++) { const g = groupes[i]; nG[g]++; basG[g] += bas(i); sommeW[g] += w[i]; membres[g].push(i); }
  const plafonds = basG.map((b) => Math.max(plafond, b));
  if (sommeW.every((s, k) => s <= plafonds[k] + 1e-12)) return w;          // le plafond ne mord pas : même solution
  let capacite = 0; for (let k = 0; k < ng; k++) capacite += Math.min(plafonds[k], nG[k] * cap);
  if (capacite < 1 - 1e-9) return w;                                        // plafonds impossibles à tenir : ignorés
  let vmin = Infinity, vmax = -Infinity; for (let i = 0; i < n; i++) { vmin = Math.min(vmin, v[i]); vmax = Math.max(vmax, v[i]); }
  const lo = vmin - cap - 1, hi = vmax + 1;
  const sK = new Float64Array(ng).fill(-Infinity);
  for (let k = 0; k < ng; k++) {
    if (nG[k] * cap <= plafonds[k] + 1e-12) continue;                       // ce secteur ne peut pas dépasser son plafond
    const m = membres[k];
    sK[k] = racineDecroissante((s) => {
      let val = 0, pente = 0;
      for (const i of m) { const x = v[i] - s; val += Math.min(cap, Math.max(bas(i), x)); if (x > bas(i) && x < cap) pente++; }
      return [val, pente];
    }, lo, hi, plafonds[k]);
  }
  const tau = racineDecroissante((t) => {
    let val = 0, pente = 0;
    for (let i = 0; i < n; i++) {
      const s = sK[groupes[i]], x = v[i] - Math.max(t, s);
      val += Math.min(cap, Math.max(bas(i), x));
      if (t > s && x > bas(i) && x < cap) pente++;
    }
    return [val, pente];
  }, lo, hi, 1);
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) out[i] = Math.min(cap, Math.max(bas(i), v[i] - Math.max(tau, sK[groupes[i]])));
  return out;
}

/** s dans [lo, hi] tel que f(s) = cible, f décroissante et affine par morceaux : Newton gardé dans l'intervalle (exact dès
 *  qu'on est sur le bon morceau), sinon milieu de l'intervalle. f renvoie [valeur, −pente]. */
function racineDecroissante(f: (s: number) => [number, number], lo: number, hi: number, cible: number, iters = 100): number {
  let s = (lo + hi) / 2;
  for (let k = 0; k < iters; k++) {
    const [val, pente] = f(s);
    const ecart = val - cible;
    if (Math.abs(ecart) < 1e-13) break;
    if (ecart > 0) lo = s; else hi = s;
    const newton = pente > 0 ? s + ecart / pente : NaN;
    s = newton > lo && newton < hi ? newton : (lo + hi) / 2;
  }
  return s;
}

/** Codes de secteur pour le plafond (§ 4.53) : un secteur inconnu forme un groupe à lui seul. */
export function codesSecteurs(secteurs: (string | null | undefined)[]): number[] {
  const codes = new Map<string, number>();
  return secteurs.map((s, i) => {
    const cle = s ? s : `?${i}`;
    if (!codes.has(cle)) codes.set(cle, codes.size);
    return codes.get(cle)!;
  });
}

/** Somme maximale atteignable sous le plafond par secteur : Σ_k min(plafond, n_k × cap). */
export function capaciteSecteurs(codes: ArrayLike<number>, cap: number, plafond: number): number {
  const n = new Map<number, number>();
  for (let i = 0; i < codes.length; i++) n.set(codes[i], (n.get(codes[i]) ?? 0) + 1);
  let s = 0; for (const k of n.values()) s += Math.min(plafond, k * cap);
  return s;
}

/** Projection sur {min_i ≤ w_i ≤ cap, Σw = 1}, sans plafond par secteur. */
function projeterSimplexe(v: Float64Array, cap: number, min?: Float64Array): Float64Array {
  const n = v.length;
  const bas = (i: number) => (min ? min[i] : 0);
  const somme = (t: number) => { let s = 0; for (let i = 0; i < n; i++) s += Math.min(cap, Math.max(bas(i), v[i] - t)); return s; };
  const remplir = (t: number) => { const w = new Float64Array(n); for (let i = 0; i < n; i++) w[i] = Math.min(cap, Math.max(bas(i), v[i] - t)); return w; };
  // Σ clip(v − τ) est affine par morceaux en τ : Newton tombe sur la valeur exacte en quelques pas
  let t = 0; for (let i = 0; i < n; i++) t += v[i]; t = t / n - 1 / n;
  for (let k = 0; k < 30; k++) {
    let s = 0, actifs = 0;
    for (let i = 0; i < n; i++) { const x = v[i] - t; s += Math.min(cap, Math.max(bas(i), x)); if (x > bas(i) && x < cap) actifs++; }
    if (Math.abs(s - 1) < 1e-13) return remplir(t);
    if (actifs === 0) break;
    t += (s - 1) / actifs;
  }
  // Repli : dichotomie
  let lo = Math.min(...v) - cap - 1, hi = Math.max(...v) + 1;
  for (let k = 0; k < 80; k++) { const mid = (lo + hi) / 2; if (somme(mid) > 1) lo = mid; else hi = mid; }
  return remplir((lo + hi) / 2);
}

/** Opérateur de covariance : matrice dense, ou forme factorielle B·Bᵀ + diag(D). */
export type Risque = Float64Array[] | { B: Float64Array[]; D: Float64Array };

function mulRisque(S: Risque, w: Float64Array): Float64Array {
  if (Array.isArray(S)) return matVec(S, w);
  const n = w.length, k = n ? S.B[0].length : 0, z = new Float64Array(k), out = new Float64Array(n);
  for (let i = 0; i < n; i++) { const r = S.B[i]; for (let j = 0; j < k; j++) z[j] += r[j] * w[i]; }
  for (let i = 0; i < n; i++) { const r = S.B[i]; let s = S.D[i] * w[i]; for (let j = 0; j < k; j++) s += r[j] * z[j]; out[i] = s; }
  return out;
}

/** Majorant de la plus grande valeur propre de Σ (pas de FISTA). */
function normeRisque(S: Risque): number {
  if (Array.isArray(S)) { let fro = 0; for (const r of S) for (const x of r) fro += x * x; return Math.sqrt(fro); }
  // ‖B·Bᵀ‖ = plus grande valeur propre de Bᵀ·B (k x k) : itération de la puissance, majorée de 1 %
  const n = S.B.length, k = n ? S.B[0].length : 0;
  const G = Array.from({ length: k }, () => new Float64Array(k));
  for (const r of S.B) for (let a = 0; a < k; a++) for (let b = 0; b < k; b++) G[a][b] += r[a] * r[b];
  let x: Float64Array = new Float64Array(k).fill(1), lam = 0;
  for (let it = 0; it < 100; it++) {
    const y = new Float64Array(k);
    for (let a = 0; a < k; a++) { let s = 0; for (let b = 0; b < k; b++) s += G[a][b] * x[b]; y[a] = s; }
    const nrm = Math.hypot(...y) || 1; lam = nrm / (Math.hypot(...x) || 1); x = y.map((v) => v / nrm);
  }
  let maxD = 0; for (const d of S.D) maxD = Math.max(maxD, d);
  return lam * 1.01 + maxD;
}

function matVec(S: Float64Array[], w: Float64Array): Float64Array {
  const n = w.length, out = new Float64Array(n);
  for (let i = 0; i < n; i++) { let s = 0; const r = S[i]; for (let j = 0; j < n; j++) s += r[j] * w[j]; out[i] = s; }
  return out;
}

/** min wᵀΣw − λ wᵀμ sur le simplexe plafonné (FISTA). */
export function resoudre(S: Risque, mu: Float64Array, lambda: number, cap: number, iters = 400, min?: Float64Array,
  groupes?: ArrayLike<number>, plafond?: number | null): Float64Array {
  const n = mu.length;
  // Constante de Lipschitz du gradient 2Σw : 2 × (majorant de la plus grande valeur propre)
  const pas = 1 / (2 * normeRisque(S) + 1e-12);
  let w = projeterSimplexePlafonne(new Float64Array(n).fill(1 / n), cap, min, groupes, plafond);
  let y = w, t = 1;
  for (let k = 0; k < iters; k++) {
    const g = mulRisque(S, y);
    const v = new Float64Array(n);
    for (let i = 0; i < n; i++) v[i] = y[i] - pas * (2 * g[i] - lambda * mu[i]);
    const wNext = projeterSimplexePlafonne(v, cap, min, groupes, plafond);
    const tNext = (1 + Math.sqrt(1 + 4 * t * t)) / 2;
    const yNext = new Float64Array(n);
    for (let i = 0; i < n; i++) yNext[i] = wNext[i] + ((t - 1) / tNext) * (wNext[i] - w[i]);
    w = wNext; y = yNext; t = tNext;
  }
  return w;
}

function sousRisque(u: Univers, idx: number[]): Risque {
  if (u.facteurs) return { B: idx.map((i) => Float64Array.from(u.facteurs![i])), D: Float64Array.from(idx.map((i) => u.idio![i])) };
  return idx.map((i) => Float64Array.from(idx.map((j) => u.cov![i][j])));
}

/** Résout puis épure (≤ nMax lignes ≥ poidsMin) en ré-optimisant sur les lignes gardées. */
function resoudreEpure(u: Univers, mu: number[], lambda: number, h: HypothesesModele, codes?: number[]): { idx: number[]; w: Float64Array } {
  let idx = u.symbols.map((_, i) => i);
  const nMin = Math.ceil(1 / h.poidsMax - 1e-9);
  // Titres imposés : poids minimal garanti (poidsMin, au moins 1 %), jamais retirés à l'épuration
  const imposes = new Set((h.imposes ?? []).map((s) => u.symbols.indexOf(s)).filter((i) => i >= 0));
  const plancher = Math.max(h.poidsMin, 0.01);
  const mins = (ids: number[]) => (imposes.size ? Float64Array.from(ids.map((i) => (imposes.has(i) ? plancher : 0))) : undefined);
  const plafond = codes ? h.plafondSecteur ?? null : null;
  const res = (ids: number[]) => resoudre(sousRisque(u, ids), Float64Array.from(ids.map((i) => mu[i])), lambda, h.poidsMax, 400, mins(ids),
    codes ? ids.map((i) => codes[i]) : undefined, plafond);
  let w = res(idx);
  for (let tour = 0; tour < 4; tour++) {
    const ordre = [...w.keys()].sort((a, b) => w[b] - w[a]);
    const forces = ordre.filter((k) => imposes.has(idx[k]));
    let garder = [...forces, ...ordre.filter((k) => !imposes.has(idx[k]) && w[k] >= h.poidsMin)].slice(0, Math.max(h.nMaxLignes, forces.length));
    if (garder.length < nMin) garder = [...new Set([...forces, ...ordre])].slice(0, Math.max(nMin, Math.min(h.nMaxLignes, ordre.length)));
    if (codes && plafond != null) {
      garder = completerSecteurs(garder, ordre, w, idx.map((i) => codes[i]), h.poidsMax, plafond, Math.max(h.nMaxLignes, forces.length),
        new Set(forces));
    }
    if (garder.length === idx.length) break;
    idx = garder.sort((a, b) => a - b).map((k) => idx[k]);
    w = res(idx);
  }
  return { idx, w };
}

/** Les lignes gardées doivent pouvoir faire 100 % sous le plafond par secteur (§ 4.53, comme portefeuille._completer_groupes) :
 *  tant que ce n'est pas le cas, on ajoute la meilleure ligne suivante d'un secteur qui donne de la place, en retirant si
 *  besoin la plus petite ligne non imposée d'un secteur déjà plein (si toutes sont imposées, une ligne de plus).
 *  Positions dans la liste courante. */
function completerSecteurs(garder: number[], ordre: number[], w: Float64Array, codes: number[], cap: number, plafond: number,
  nMax: number, proteges: Set<number>): number[] {
  let sel = [...garder];
  const place = (s: number[]) => capaciteSecteurs(s.map((k) => codes[k]), cap, plafond);
  for (const k of ordre) {
    if (place(sel) >= 1 - 1e-9) break;
    if (sel.includes(k) || place([...sel, k]) <= place(sel) + 1e-12) continue;
    if (sel.length >= nMax) {
      const avant = place(sel);
      const retirables = sel.filter((j) => !proteges.has(j) && place(sel.filter((i) => i !== j)) >= avant - 1e-12);
      // Sinon, ce sont les titres que tu as inclus qui remplissent la liste : une ligne de plus, comme pour eux
      if (retirables.length) {
        const j = retirables.reduce((a, b) => (w[b] < w[a] ? b : a));
        sel = sel.filter((i) => i !== j);
      }
    }
    sel.push(k);
  }
  return sel;
}

export function frontiere(u0: Univers, h: HypothesesModele, nPoints = 18): Point[] {
  const u = h.sourceVol === "ia" ? avecVolIA(u0) : u0;
  const n = u.symbols.length;
  if (n === 0 || h.poidsMax * Math.min(n, h.nMaxLignes) < 1 - 1e-9) return [];
  const mu = rendementsAttendus(u, h);
  // Plafond par secteur (§ 4.53) : seulement s'il est demandé, si les secteurs sont connus et s'il peut être tenu
  let codes = h.plafondSecteur != null && u.secteurs?.length === n ? codesSecteurs(u.secteurs) : undefined;
  if (codes && capaciteSecteurs(codes, h.poidsMax, h.plafondSecteur!) < 1 - 1e-9) codes = undefined;
  // Échelle de λ : rapport entre variance typique et rendement typique
  const diag = u.symbols.map((_, i) => variance(u, i));
  const echelle = (diag.reduce((a, b) => a + b, 0) / n) / (Math.max(...mu.map(Math.abs)) || 1);
  const lambdas = [0, ...Array.from({ length: nPoints - 1 }, (_, k) => echelle * Math.pow(10, -2 + (3.5 * k) / (nPoints - 2)))];

  const pts: Point[] = [];
  for (const lambda of lambdas) {
    const { idx, w } = resoudreEpure(u, mu, lambda, h, codes);
    let r = 0, v = 0;
    for (let a = 0; a < idx.length; a++) {
      r += w[a] * mu[idx[a]];
      for (let b = 0; b < idx.length; b++) v += w[a] * w[b] * covariance(u, idx[a], idx[b]);
    }
    const vol = Math.sqrt(Math.max(v, 0));
    const lignes = idx.map((i, a) => ({ symbol: u.symbols[i], poids: w[a] }))
      .filter((l) => l.poids > 1e-6).sort((x, y) => y.poids - x.poids);
    const tot = lignes.reduce((s, l) => s + l.poids, 0);
    lignes.forEach((l) => (l.poids /= tot));
    pts.push({ rendement: r, volatilite: vol, sharpe: vol > 0 ? (r - h.tauxSansRisque) / vol : 0, lignes });
  }
  // Frontière au sens strict : ni doublons, ni points dominés (2 % de tolérance sur le risque)
  pts.sort((a, b) => a.rendement - b.rendement);
  const garde = pts.filter((a) => !pts.some((b) => b !== a && b.rendement > a.rendement + 1e-6 && b.volatilite <= a.volatilite * 1.02));
  return garde.filter((p, i) => i === 0 || p.rendement - garde[i - 1].rendement > 1e-5);
}

/** Portefeuille au meilleur ratio de Sharpe sur la frontière. */
export function tangent(points: Point[]): Point | null {
  return points.reduce<Point | null>((best, p) => (!best || p.sharpe > best.sharpe ? p : best), null);
}
