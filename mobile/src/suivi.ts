// Suivi réel du portefeuille conseillé depuis la révision, contre l'indice (docs/METHODE.md § 4.44 ; docs/UX_2026-12.md § 15).
// Le serveur publie la rentabilité de chaque titre depuis la clôture de la révision (dividendes compris) ; l'appli y applique
// ses poids (acheté le jour de la révision, gardé tel quel). Attendu vu le marché : rf·t + β (r_indice − rf·t) ;
// zone habituelle : ± 1,645 σ_propre √t, σ²_propre = σ²_p − β² σ²_indice. La part mesurée au backtest est affichée telle quelle.
import type { LignePoids } from "./chocs";
import { enEuros } from "./change";
import { VOL_MARCHE } from "./scenarios";

export const Z_SUIVI = 1.645;

export interface SuiviRevision {
  date: string;                       // clôture de la révision
  date_fin: string;                   // dernière séance reçue
  seances: number;
  indice: number;                     // rentabilité de l'indice depuis la révision (dividendes compris)
  vol_indice?: number | null;         // volatilité de l'indice sur les 3 ans précédant la révision
  rendements: Record<string, number>; // rentabilité de chaque titre suivi
  change?: number | null;             // variation du dollar en euros (États-Unis)
}
export interface Suivi {
  indice: string;
  revisions: SuiviRevision[];
  couverture?: { parts: Record<string, number | null>; debut?: string | null; lot?: string | null } | null;
}

/** Entrée du suivi pour la révision utilisée par l'appli : la plus récente qui ne la dépasse pas. */
export function suiviDeRevision(s: Suivi | null | undefined, dateRevision: string | null | undefined): SuiviRevision | null {
  if (!s?.revisions?.length || !dateRevision) return null;
  return [...s.revisions].sort((a, b) => b.date.localeCompare(a.date)).find((r) => r.date <= dateRevision) ?? null;
}

/** Horizon de l'examen le plus proche de la durée écoulée : 1 mois jusqu'à 2 mois, 3 mois jusqu'à 4 mois et demi, puis 6 mois. */
export function horizonExamen(seances: number): "21" | "63" | "126" {
  const mois = seances / 21;
  return mois <= 2 ? "21" : mois <= 4.5 ? "63" : "126";
}

export interface BilanSuivi {
  rendement: number;          // portefeuille entier (part en actions et poche sans risque)
  rendementActions: number;
  indice: number;
  attendu: number;            // vu ce qu'a fait l'indice
  bas: number; haut: number;  // zone habituelle (90 % si le risque propre suit une loi normale)
  position: -1 | 0 | 1;       // en dessous, dans la zone, au-dessus
  beta: number;
  manquant: number;           // part des poids sans cours depuis la révision (comptée à 0)
  couverture: number | null;  // part mesurée au backtest pour l'horizon le plus proche (null : pas encore vérifiée)
  horizon: "21" | "63" | "126";
  eur: { rendement: number; indice: number; change: number } | null;
}

/** Bilan du portefeuille conseillé depuis la révision. beta, variance : part en actions (covariance des 3 ans du calcul). */
export function bilanSuivi(s: SuiviRevision, lignes: LignePoids[], beta: number, variance: number, rf: number,
  partActions = 1, rPoche = 0, couverture?: Suivi["couverture"]): BilanSuivi | null {
  const total = lignes.reduce((a, l) => a + l.poids, 0);
  if (!lignes.length || total <= 0 || s.seances <= 0) return null;
  let rA = 0, manquant = 0;
  for (const l of lignes) {
    const r = s.rendements[l.symbol];
    if (r == null || !Number.isFinite(r)) manquant += l.poids / total;
    else rA += (l.poids / total) * r;
  }
  const t = s.seances / 252;
  const volIndice = s.vol_indice ?? VOL_MARCHE;
  const propre = Math.sqrt(Math.max(0, variance - beta * beta * volIndice * volIndice));
  const attenduA = rf * t + beta * (s.indice - rf * t);
  const demi = Z_SUIVI * propre * Math.sqrt(t);
  const x = Math.max(0, Math.min(1, partActions));
  const poche = rPoche * t;
  const rendement = x * rA + (1 - x) * poche;
  const attendu = x * attenduA + (1 - x) * poche;
  const bas = attendu - x * demi, haut = attendu + x * demi;
  const horizon = horizonExamen(s.seances);
  const f = s.change;
  const rAEur = enEuros(rA, f), indiceEur = enEuros(s.indice, f);
  return {
    rendement, rendementActions: rA, indice: s.indice, attendu, bas, haut,
    position: rendement < bas ? -1 : rendement > haut ? 1 : 0, beta, manquant,
    couverture: couverture?.parts?.[horizon] ?? null, horizon,
    eur: rAEur != null && indiceEur != null && f != null ? { rendement: x * rAEur + (1 - x) * poche, indice: indiceEur, change: f } : null,
  };
}
