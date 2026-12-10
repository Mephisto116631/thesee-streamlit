import { describe, expect, it } from "vitest";
import { alertePoche, calculerPoche, candidatsExclus, clePoche, partActionsConstante } from "./poche";
import type { Univers } from "./optim";

// 3 titres : A, B dans la base (vol 15 %), R risqué (vol 40 %), corrélation 0,5 avec A et B, A-B 0,6
const v = [0.15, 0.15, 0.4];
const rho = [[1, 0.6, 0.5], [0.6, 1, 0.5], [0.5, 0.5, 1]];
const u: Univers = { symbols: ["A", "B", "R"], mu_hist: [0, 0, 0], beta: [1, 1, 1.5], jours: 756,
  cov: rho.map((r, i) => r.map((c, j) => c * v[i] * v[j])) };
const mu = [0.07, 0.07, 0.10];

describe("poche risquée (§ 4.65)", () => {
  it("résout le risque constant", () => {
    expect(partActionsConstante(0.15, 0.4, 0, 0.1, 0.15)).toBe(1);
    const cov = 0.5 * 0.15 * 0.4;
    const x = partActionsConstante(0.15, 0.4, cov, 0.1, 0.15);
    expect(Math.sqrt((0.9 * x * 0.15) ** 2 + 0.04 ** 2 + 2 * 0.9 * x * 0.1 * cov)).toBeCloseTo(0.15, 10);
    expect(partActionsConstante(0.15, 2, 0, 0.1, 0.15)).toBe(0);
  });
  it("covariance, corrélation, risque total et part du risque", () => {
    const r = calculerPoche(u, [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }], ["R", "ZZZ"], mu, 1, 0.1, false, 0.02)!;
    expect(r.absents).toEqual(["ZZZ"]);
    const sb = 0.15 * Math.sqrt(0.5 * 0.5 * 2 + 2 * 0.25 * 0.6);   // √(wᵀΣw) de la base
    expect(r.volBase).toBeCloseTo(sb, 10);
    expect(r.covariance).toBeCloseTo(0.5 * 0.15 * 0.4, 10);
    expect(r.correlation).toBeCloseTo(0.5 * 0.15 * 0.4 / (sb * 0.4), 10);
    expect(r.volTotal).toBeGreaterThan(r.volBase * 0.9);
    expect(r.partRisque).toBeGreaterThan(0.1);                   // 10 % de l'argent, plus de 10 % du risque
    expect(r.stress50).toBeCloseTo(0.05, 10);
    expect(r.rendementTotal).toBeCloseTo(0.9 * 0.07 + 0.1 * 0.10, 10);
    expect(r.parTitre[0].correlation).toBeCloseTo(r.correlation, 10);
  });
  it("risque constant : le risque du marché reste celui de la base seule", () => {
    const base = [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }];
    const r = calculerPoche(u, base, ["R"], mu, 0.8, 0.1, true, 0.02)!;
    expect(r.volTotal).toBeCloseTo(0.8 * r.volBase, 8);
    expect(r.xApres).toBeLessThan(0.8);
    expect(r.cibleIntenable).toBe(false);
    expect(calculerPoche(u, base, ["ZZZ"], mu, 1, 0.1, true, 0.02)).toBeNull();
  });
  it("alerte au-delà de 25 % du risque", () => {
    expect(alertePoche(0.23)).toBe(false);
    expect(alertePoche(0.26)).toBe(true);
    expect(alertePoche(null)).toBe(false);
  });
  it("poids de la poche automatique", () => {
    const base = [{ symbol: "A", poids: 1 }];
    const r = calculerPoche(u, base, [], mu, 1, 0.1, false, 0.02, [{ symbol: "R", poids: 0.75 }, { symbol: "B", poids: 0.25 }])!;
    expect(r.parTitre.map((t) => t.poids)).toEqual([0.75, 0.25]);
    expect(r.rendementPoche).toBeCloseTo(0.75 * 0.10 + 0.25 * 0.07, 10);
  });
});

describe("poche Tech ouverte au Nasdaq-100 (§ 4.68)", () => {
  const uN: Univers = { symbols: ["AAPL", "ASML", "JPM", "GOOGL", "GOOG", "MSTR"], mu_hist: [0, 0, 0, 0, 0, 0], beta: [1, 1, 1, 1, 1, 1],
    jours: 756, cov: [[1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0], [0, 0, 1, 0, 0, 0], [0, 0, 0, 1, 0, 0], [0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1]],
    sp500: [true, false, true, true, true, false] };
  const secteurDe = new Map<string, string>([["AAPL", "Information Technology"], ["ASML", "Information Technology"], ["JPM", "Financials"],
    ["GOOGL", "Communication Services"], ["GOOG", "Communication Services"], ["MSTR", "Information Technology"]]);
  it("garde les titres Tech hors S&P 500 (ASML, Strategy) et retire les autres secteurs", () => {
    const exclus = candidatsExclus(uN, secteurDe, "Information Technology", []);
    expect(exclus).toEqual(expect.arrayContaining(["JPM", "GOOGL", "GOOG"]));
    expect(exclus).not.toContain("ASML");
    expect(exclus).not.toContain("MSTR");
    expect(exclus).not.toContain("AAPL");
  });
  it("un titre ajouté à la main reste candidat ; GOOG est retirée quand GOOGL est là", () => {
    const exclus = candidatsExclus(uN, secteurDe, "Information Technology", ["GOOGL"]);
    expect(exclus).not.toContain("GOOGL");
    expect(exclus).toContain("GOOG");
  });
  it("la clé change avec la révision, le secteur, les ajouts et les hypothèses, pas avec l'ordre des ajouts", () => {
    const h = { tauxSansRisque: 0.04, primeRisque: 0.05, poidsHistorique: 0.3, sourceVol: "ia", poidsMin: 0.03 };
    const k = clePoche("2026-11-19", "Information Technology", ["ARM", "ASML"], h);
    expect(clePoche("2026-11-19", "Information Technology", ["ASML", "ARM"], h)).toBe(k);
    expect(clePoche("2027-05-19", "Information Technology", ["ARM", "ASML"], h)).not.toBe(k);
    expect(clePoche("2026-11-19", "Information Technology", ["ARM"], h)).not.toBe(k);
    expect(clePoche("2026-11-19", "Information Technology", ["ARM", "ASML"], { ...h, primeRisque: 0.06 })).not.toBe(k);
  });
});
