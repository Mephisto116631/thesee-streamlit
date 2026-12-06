import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ResumePortefeuille } from "./ensemble";

// Environnement de test sans navigateur : localStorage et événements simulés
const stock = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => stock.get(k) ?? null,
  setItem: (k: string, v: string) => { stock.set(k, v); },
  removeItem: (k: string) => { stock.delete(k); },
});
vi.stubGlobal("window", { dispatchEvent: () => true, addEventListener: () => {}, removeEventListener: () => {} });
const { combiner, ecrireResume, lireResume } = await import("./ensemble");

// Vue d'ensemble des deux portefeuilles (docs/METHODE.md § 4.46)
const US: ResumePortefeuille = { capital: 2000, volatilite: 0.14, rendement: 0.075, partActions: 1, date: "2026-12-06" };
const EU: ResumePortefeuille = { capital: 1000, volatilite: 0.12, rendement: 0.07, partActions: 0.8, date: "2026-12-06" };

describe("risque et rentabilité de l'ensemble", () => {
  it("σ² = a²σ²_US + b²σ²_EU + 2abρσσ ; μ pondéré ; part exposée au dollar", () => {
    const e = combiner(US, EU, 0.6)!;
    const a = 2 / 3, b = 1 / 3;
    expect(e.volatilite).toBeCloseTo(Math.sqrt(a * a * 0.0196 + b * b * 0.0144 + 2 * a * b * 0.6 * 0.14 * 0.12), 12);
    expect(e.volSansDiversification).toBeCloseTo(a * 0.14 + b * 0.12, 12);
    expect(e.volatilite!).toBeLessThan(e.volSansDiversification);
    expect(e.rendement).toBeCloseTo(a * 0.075 + b * 0.07, 12);
    expect(e.partDollar).toBeCloseTo(a, 12);
    expect(combiner(US, EU, 1)!.volatilite).toBeCloseTo(e.volSansDiversification, 12);   // toujours ensemble : pas de gain
  });

  it("corrélation inconnue : pas de risque d'ensemble ; montants nuls : rien", () => {
    expect(combiner(US, EU, null)!.volatilite).toBeNull();
    expect(combiner({ ...US, capital: 0 }, { ...EU, capital: 0 }, 0.5)).toBeNull();
    expect(combiner(US, { ...EU, partActions: 0.5 }, 0.5)!.partDollar).toBeCloseTo(2 / 3, 12);   // poche US seulement compte
  });
});

describe("résumés gardés sur le téléphone", () => {
  beforeEach(() => stock.clear());
  it("un résumé par marché", () => {
    expect(lireResume("us")).toBeNull();
    ecrireResume("us", US);
    ecrireResume("eu", EU);
    expect(lireResume("us")!.capital).toBe(2000);
    expect(lireResume("eu")!.volatilite).toBe(0.12);
  });
});
