// Poche risquée à côté de la base (docs/METHODE.md § 4.65, docs/UX_2026-12.md § 30).
// Sur chaque marché : base (1 − p) et poche risquée p, à poids égaux, avec la même covariance que la base.
// Risque total constant : la part en actions de la base est abaissée pour que le risque du marché reste celui de la base seule.
import { useEffect, useState } from "preact/hooks";
import { covariance, secondairesNonImposees, type Univers } from "./optim";
import { cleMarche } from "./marche";

export interface EtatPoche {
  actif: boolean; part: number; risqueConstant: boolean;
  mode: "auto" | "manuel";   // auto : lignes choisies par l'appli dans le secteur (METHODE § 4.65, amendement) ; manuel : poids égaux
  secteur: string;           // secteur de la poche automatique
  symbols: string[];         // titres ajoutés à la main (imposés en automatique)
  // § 4.68 : lignes automatiques figées jusqu'à la prochaine révision (recalculées seulement si la clé change)
  figee?: { cle: string; lignes: { symbol: string; poids: number }[] } | null;
}
/** Au-delà, la poche risquée prend trop de risque (choix de l'utilisateur, UX § 30). */
export const ALERTE_PART_RISQUE = 0.25;
export const alertePoche = (partRisque: number | null | undefined) => partRisque != null && partRisque > ALERTE_PART_RISQUE;
export const POCHE_DEFAUT: EtatPoche = { actif: false, part: 0.1, symbols: [], risqueConstant: true, mode: "auto", secteur: "Information Technology" };
export const NOM_SECTEUR_POCHE: Record<string, string> = { "Information Technology": "Tech" };

/** § 4.68 : clé des lignes automatiques figées. Elle change avec la révision, le secteur, les titres ajoutés ou une hypothèse du
 *  calcul ; sinon les lignes restent celles déjà calculées (l'univers du jour bouge chaque jour, la poche non). */
export function clePoche(revision: string | null | undefined, secteur: string, ajoutes: string[],
                         h: { tauxSansRisque?: number; primeRisque?: number; poidsHistorique?: number; sourceVol?: string; poidsMin?: number }): string {
  return JSON.stringify([revision ?? "", secteur, [...ajoutes].sort(), h.tauxSansRisque ?? null, h.primeRisque ?? null,
    h.poidsHistorique ?? null, h.sourceVol ?? null, h.poidsMin ?? null]);
}

/** § 4.68 : titres retirés du calcul de la poche automatique. Ceux hors du secteur (sauf ajoutés à la main) et la catégorie
 *  secondaire d'une même société (§ 4.56). Les titres hors S&P 500 du secteur (Nasdaq-100) restent candidats. */
export function candidatsExclus(u: Univers, secteurDe: Map<string, string | null | undefined>, secteur: string, ajoutes: string[]): string[] {
  const horsSecteur = u.symbols.filter((s) => secteurDe.get(s) !== secteur && !ajoutes.includes(s));
  return [...horsSecteur, ...secondairesNonImposees(u, ajoutes, [])];
}

/** Lignes effectives de la poche (auto ou manuelle), gardées pour l'onglet Positions (étiquette « risqué »). */
const cleLignes = () => cleMarche("thesee:poche:lignes:v1");
export function ecrireLignesPoche(symbols: string[]) {
  try { localStorage.setItem(cleLignes(), JSON.stringify(symbols)); } catch { /* ignore */ }
}
export function lireLignesPoche(): string[] {
  try { return JSON.parse(localStorage.getItem(cleLignes()) ?? "[]"); } catch { return []; }
}

const cle = () => cleMarche("thesee:poche:v1");
export function lirePoche(): EtatPoche {
  try { return { ...POCHE_DEFAUT, ...JSON.parse(localStorage.getItem(cle()) ?? "{}") }; } catch { return { ...POCHE_DEFAUT }; }
}
const EVT = "thesee:poche";
export function ecrirePoche(e: EtatPoche) {
  try { localStorage.setItem(cle(), JSON.stringify(e)); } catch { /* ignore */ }
  window.dispatchEvent(new Event(EVT));
}
/** État de la poche risquée du marché affiché, relu quand il change (autres écrans). */
export function usePoche(): [EtatPoche, (p: Partial<EtatPoche>) => void] {
  const [e, setE] = useState<EtatPoche>(lirePoche);
  useEffect(() => {
    const maj = () => setE(lirePoche());
    window.addEventListener(EVT, maj);
    window.addEventListener("thesee:marche", maj);
    return () => { window.removeEventListener(EVT, maj); window.removeEventListener("thesee:marche", maj); };
  }, []);
  return [e, (p) => { const n = { ...lirePoche(), ...p }; setE(n); ecrirePoche(n); }];
}

/** § 4.65 : racine positive de ((1−p)σ_b)² x² + 2(1−p)p cov x + (p σ_s)² − cible² = 0, bornée à [0, xMax]. */
export function partActionsConstante(sb: number, ss: number, cov: number, p: number, cible: number, xMax = 1): number {
  const a = ((1 - p) * sb) ** 2, b = 2 * (1 - p) * p * cov, c = (p * ss) ** 2 - cible ** 2;
  if (!(a > 0)) return xMax;
  const d = b * b - 4 * a * c;
  if (d < 0) return 0;
  return Math.min(Math.max((-b + Math.sqrt(d)) / (2 * a), 0), xMax);
}

export interface ParTitre { symbol: string; vol: number; correlation: number; poids: number }
export interface ResultatPoche {
  retenus: string[]; absents: string[];
  volPoche: number; rendementPoche: number;
  volBase: number;               // actions de la base
  covariance: number; correlation: number;
  xAvant: number; xApres: number;
  volTotal: number; rendementTotal: number;
  partRisque: number;            // part du risque du marché venant de la poche (Euler)
  stress50: number;              // perte du marché si la poche perd 50 %
  cibleIntenable: boolean;       // la poche seule dépasse déjà le risque visé
  parTitre: ParTitre[];
}

/**
 * u : univers (covariance) ; base : lignes d'actions de la base (poids sommant à 1) ; mu : rendements attendus de l'univers ;
 * xBase : part en actions de la base avant la poche ; rendementSansRisque : rendement de la poche sans risque de la base.
 */
export function calculerPoche(u: Univers, base: { symbol: string; poids: number }[], symbols: string[], mu: ArrayLike<number>,
                              xBase: number, part: number, risqueConstant: boolean, rendementSansRisque: number,
                              poidsPoche?: { symbol: string; poids: number }[] | null): ResultatPoche | null {
  const pos = new Map(u.symbols.map((s, i) => [s, i]));
  const lignesP = poidsPoche?.length ? poidsPoche : symbols.map((s) => ({ symbol: s, poids: 1 }));
  const retenus = lignesP.map((l) => l.symbol).filter((s) => pos.has(s));
  const absents = lignesP.map((l) => l.symbol).filter((s) => !pos.has(s));
  const ib = base.map((l) => pos.get(l.symbol)).filter((i): i is number => i != null);
  const wb = base.filter((l) => pos.has(l.symbol)).map((l) => l.poids);
  if (!retenus.length || !ib.length) return null;
  const is = retenus.map((s) => pos.get(s)!);
  const brut = lignesP.filter((l) => pos.has(l.symbol)).map((l) => l.poids);
  const tot = brut.reduce((a, b) => a + b, 0) || 1;
  const ws = brut.map((w) => w / tot);
  const quad = (ia: number[], wa: number[], ic: number[], wc: number[]) =>
    ia.reduce((t, i, k) => t + wa[k] * ic.reduce((t2, j, l) => t2 + wc[l] * covariance(u, i, j), 0), 0);
  const varB = quad(ib, wb, ib, wb), varS = quad(is, ws, is, ws), cov = quad(is, ws, ib, wb);
  const sb = Math.sqrt(Math.max(varB, 0)), ss = Math.sqrt(Math.max(varS, 0));
  const muB = ib.reduce((t, i, k) => t + wb[k] * mu[i], 0), muS = is.reduce((t, i, k) => t + ws[k] * mu[i], 0);
  const p = part;
  const cible = xBase * sb;
  const x = risqueConstant ? partActionsConstante(sb, ss, cov, p, cible, xBase) : xBase;
  const v2 = ((1 - p) * x * sb) ** 2 + (p * ss) ** 2 + 2 * (1 - p) * x * p * cov;
  const volTotal = Math.sqrt(Math.max(v2, 0));
  return {
    retenus, absents, volPoche: ss, rendementPoche: muS, volBase: sb, covariance: cov,
    correlation: sb > 0 && ss > 0 ? cov / (sb * ss) : 0, xAvant: xBase, xApres: x, volTotal,
    rendementTotal: (1 - p) * (x * muB + (1 - x) * rendementSansRisque) + p * muS,
    partRisque: v2 > 0 ? (p * (p * varS + (1 - p) * x * cov)) / v2 : 0,
    stress50: p * 0.5, cibleIntenable: risqueConstant && x === 0 && p * ss > cible,
    parTitre: is.map((i, k) => {
      const vi = Math.sqrt(Math.max(covariance(u, i, i), 0));
      const ci = ib.reduce((t, j, l) => t + wb[l] * covariance(u, i, j), 0);
      return { symbol: retenus[k], vol: vi, correlation: vi > 0 && sb > 0 ? ci / (vi * sb) : 0, poids: ws[k] };
    }),
  };
}
