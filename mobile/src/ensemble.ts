// Vue d'ensemble des deux portefeuilles (docs/METHODE.md § 4.46 ; docs/UX_2026-12.md § 17).
// Chaque portefeuille reste calculé seul, sur son compte. Le téléphone garde un résumé de chacun quand il est calculé ;
// l'ensemble se lit en euros : σ² = a² σ²_US€ + b² σ²_EU + 2 a b ρ σ_US€ σ_EU ; μ = a μ_US€ + b μ_EU.
import { useEffect, useState } from "preact/hooks";
import type { Marche } from "./marche";

export interface LienMarches { correlation: number; semaines: number; date: string; correlation_quotidienne?: number | null }
export interface ResumePortefeuille {
  capital: number;
  volatilite: number;       // en euros (vu d'euros pour les États-Unis), poche sans risque comprise
  rendement: number;        // idem (hypothèse)
  partActions: number;
  enDollars?: boolean;      // États-Unis sans mesure du change : chiffres en dollars
  date: string;             // jour du calcul
  lien?: LienMarches | null; // Europe : corrélation avec les États-Unis publiée par le serveur
  // Poche risquée de ce marché (METHODE § 4.65) : le reste (capital, volatilité, rendement) porte sur le marché entier
  poche?: { capital: number; volatilite: number; partRisque: number; volBase: number } | null;
}

const cle = (m: Marche) => `thesee:resume:v1:${m}`;
const EVT = "thesee:resume";

export function lireResume(m: Marche): ResumePortefeuille | null {
  try {
    const t = localStorage.getItem(cle(m));
    return t ? (JSON.parse(t) as ResumePortefeuille) : null;
  } catch { return null; }
}

export function ecrireResume(m: Marche, r: ResumePortefeuille): void {
  try {
    const avant = localStorage.getItem(cle(m));
    const t = JSON.stringify(r);
    if (avant === t) return;
    localStorage.setItem(cle(m), t);
    window.dispatchEvent(new Event(EVT));
  } catch { /* stockage indisponible : pas de vue d'ensemble */ }
}

/** Les deux résumés, relus quand l'un change. */
export function useResumes(): { us: ResumePortefeuille | null; eu: ResumePortefeuille | null } {
  const lire = () => ({ us: lireResume("us"), eu: lireResume("eu") });
  const [r, setR] = useState(lire);
  useEffect(() => {
    const maj = () => setR(lire());
    window.addEventListener(EVT, maj);
    return () => window.removeEventListener(EVT, maj);
  }, []);
  return r;
}

export interface Ensemble {
  total: number; a: number; b: number;
  volatilite: number | null;              // null si la corrélation n'est pas connue
  volSansDiversification: number;         // a σ_US + b σ_EU (les deux marchés toujours ensemble)
  rendement: number;
  partDollar: number;                     // part de l'argent exposée au dollar
  rho: number | null;
}

export function combiner(us: ResumePortefeuille, eu: ResumePortefeuille, rho: number | null | undefined): Ensemble | null {
  const total = us.capital + eu.capital;
  if (!(total > 0)) return null;
  const a = us.capital / total, b = eu.capital / total;
  const r = rho == null || !Number.isFinite(rho) ? null : Math.max(-1, Math.min(1, rho));
  const v2 = r == null ? null : a * a * us.volatilite ** 2 + b * b * eu.volatilite ** 2 + 2 * a * b * r * us.volatilite * eu.volatilite;
  return {
    total, a, b, volatilite: v2 == null ? null : Math.sqrt(Math.max(0, v2)),
    volSansDiversification: a * us.volatilite + b * eu.volatilite,
    rendement: a * us.rendement + b * eu.rendement,
    partDollar: a * Math.max(0, Math.min(1, us.partActions)), rho: r,
  };
}
