import { describe, expect, it } from "vitest";
import type { Univers } from "./optim";
import { betaEtVariance, courbesScenarios, rendementSachantMarche, volPropre } from "./scenarios";

describe("scénarios bull / flat / bear (METHODE § 4.35)", () => {
  const rf = 0.04;
  it("CAPM conditionnel : β = 1 suit le marché, β = 0 rapporte le taux sans risque", () => {
    expect(rendementSachantMarche(1, 0.2, rf)).toBeCloseTo(0.2, 9);
    expect(rendementSachantMarche(1, 0, rf)).toBeCloseTo(0, 9);
    expect(rendementSachantMarche(0, -0.2, rf)).toBeCloseTo(rf, 9);
    expect(rendementSachantMarche(1.5, -0.2, rf)).toBeCloseTo(0.04 + 1.5 * -0.24, 9);
  });
  it("courbes : départ au montant, fin selon la rentabilité, un point par mois", () => {
    const c = courbesScenarios(1000, 1, 0.18 ** 2, rf, 1);
    expect(c.mois.length).toBe(13);
    expect(c.hausse[0]).toBeCloseTo(1000, 9);
    expect(c.hausse[12]).toBeCloseTo(1200, 6);
    expect(c.flat[12]).toBeCloseTo(1000, 6);
    expect(c.baisse[12]).toBeCloseTo(800, 6);
  });
  it("un bêta élevé gagne plus en bull et perd plus en bear", () => {
    const fort = courbesScenarios(100, 1.5, 0.1, rf, 1), faible = courbesScenarios(100, 0.5, 0.1, rf, 1);
    expect(fort.hausse[12]).toBeGreaterThan(faible.hausse[12]);
    expect(fort.baisse[12]).toBeLessThan(faible.baisse[12]);
  });
  it("l'écart propre s'annule quand tout le risque vient du marché", () => {
    expect(volPropre(0.18 ** 2, 1)).toBeCloseTo(0, 9);
    const c = courbesScenarios(1000, 1, 0.18 ** 2, rf, 1);
    expect(c.bandeHaute[12]).toBeCloseTo(c.flat[12], 6);
    expect(volPropre(0.3 ** 2, 1)).toBeCloseTo(Math.sqrt(0.09 - 0.0324), 9);
  });
  it("la poche sans risque réduit l'écart entre bull et bear d'un facteur x", () => {
    const plein = courbesScenarios(1000, 1, 0.05, rf, 1), mi = courbesScenarios(1000, 1, 0.05, rf, 1, undefined, 0.5, 0.02);
    expect(mi.hausse[12] - mi.baisse[12]).toBeCloseTo(0.5 * (plein.hausse[12] - plein.baisse[12]), 6);
    expect(mi.rendements.flat).toBeCloseTo(0.5 * 0 + 0.5 * 0.02, 9);
  });
  it("bêta et variance d'un portefeuille (modèle factoriel)", () => {
    const u: Univers = { symbols: ["A", "B"], mu_hist: [0, 0], beta: [0.5, 1.5], jours: 750, facteurs: [[0.1], [0.2]], idio: [0.01, 0.02] };
    const r = betaEtVariance(u, [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }, { symbol: "ZZZ", poids: 0.1 }])!;
    expect(r.beta).toBeCloseTo(1, 9);
    // wᵀΣw = 0,25·(0,01+0,01) + 0,25·(0,04+0,02) + 2·0,25·0,02
    expect(r.variance).toBeCloseTo(0.25 * 0.02 + 0.25 * 0.06 + 0.5 * 0.02, 9);
  });
});

import { HORIZONS_GAIN, probaGain } from "./scenarios";
describe("probabilité d'être en gain selon la durée (METHODE § 4.37)", () => {
  it("monte avec la durée quand la tendance est positive", () => {
    const p = HORIZONS_GAIN.map((t) => probaGain(0.08, 0.18, t));
    for (let k = 1; k < p.length; k++) expect(p[k]).toBeGreaterThan(p[k - 1]);
    expect(p[1]).toBeGreaterThan(0.55); expect(p[1]).toBeLessThan(0.7);      // ≈ 64 % à 1 an
    expect(p[4]).toBeGreaterThan(0.8);                                        // ≈ 87 % à 10 ans
  });
  it("descend avec la durée quand la tendance (après σ²/2) est négative", () => {
    expect(probaGain(0.01, 0.4, 10)).toBeLessThan(probaGain(0.01, 0.4, 1));
  });
  it("vaut la probabilité de perte complémentaire de la projection", () => {
    expect(probaGain(0.066, 0.08, 1)).toBeCloseTo(0.78, 1);
  });
});
