import { describe, expect, it } from "vitest";
import { rejouerCrises, risqueMois, volPortefeuille, JOURS_MOIS, bilanPasseMois } from "./chocs";
import { zStudent5 } from "./strategy";
import type { Univers } from "./optim";

const chocs = {
  crises: [
    { nom: "2020 (Covid)", debut: "2020-02-19", fin: "2020-03-23", marche: -0.34, retour_jours: 103 },
    { nom: "2008 (crise financière)", debut: "2007-10-09", fin: "2009-03-09", marche: -0.55, retour_jours: 1000 },
  ],
  rendements: [[-0.2, -0.6], [-0.4, null], [-0.1, -0.3]],
};

describe("stress test", () => {
  it("somme pondérée des chutes réelles, la pire crise du marché d'abord", () => {
    const r = rejouerCrises(chocs, ["A", "B", "C"], [1, 1.2, 0.8], [{ symbol: "A", poids: 0.5 }, { symbol: "C", poids: 0.5 }]);
    expect(r[0].nom).toContain("2008");
    expect(r[0].portefeuille).toBeCloseTo(0.5 * -0.6 + 0.5 * -0.3, 12);
    expect(r[1].portefeuille).toBeCloseTo(0.5 * -0.2 + 0.5 * -0.1, 12);
    expect(r[0].partEstimee).toBe(0);
  });
  it("titre absent à l'époque : bêta × chute du marché, part estimée affichée", () => {
    const r = rejouerCrises(chocs, ["A", "B", "C"], [1, 1.2, 0.8], [{ symbol: "A", poids: 0.75 }, { symbol: "B", poids: 0.25 }]);
    const c2008 = r.find((c) => c.nom.startsWith("2008"))!;
    expect(c2008.portefeuille).toBeCloseTo(0.75 * -0.6 + 0.25 * 1.2 * -0.55, 12);
    expect(c2008.partEstimee).toBeCloseTo(0.25, 12);
  });
  it("sans données : rien", () => {
    expect(rejouerCrises(null, [], [], [{ symbol: "A", poids: 1 }])).toEqual([]);
  });
});

const u: Univers & { vol_1m?: (number | null)[] } = {
  symbols: ["A", "B"], mu_hist: [0, 0], beta: [1, 1], jours: 756,
  cov: [[0.04, 0.01], [0.01, 0.09]],
};

describe("risque du mois", () => {
  it("volatilité du portefeuille = √(wᵀΣw)", () => {
    const v = volPortefeuille(u, [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }])!;
    expect(v.vol).toBeCloseTo(Math.sqrt(0.25 * 0.04 + 0.25 * 0.09 + 2 * 0.25 * 0.01), 12);
  });
  it("vol prévue doublée → risque doublé, corrélations gardées ; mauvais cas Student-5 sur 22 séances", () => {
    const r = risqueMois({ ...u, vol_1m: [0.4, 0.6] }, [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }])!;
    expect(r.rapport).toBeCloseTo(2, 12);
    const z = zStudent5(0.9);
    expect(z).toBeCloseTo(2.015, 3);
    expect(r.mauvaisCas).toBeCloseTo(1 - Math.exp(-z * r.volAn * Math.sqrt(JOURS_MOIS / 252)), 12);
  });
  it("non publié : rien", () => {
    expect(risqueMois(u, [{ symbol: "A", poids: 1 }])).toBeNull();
  });
});

import { asymetrie, rendementsQuotidiens } from "./chocs";

describe("hausse ou baisse", () => {
  it("risque symétrique : part baissière 50 %", () => {
    const a = asymetrie(Array.from({ length: 100 }, (_, i) => (i % 2 ? 0.01 : -0.01)))!;
    expect(a.partBaisse).toBeCloseTo(0.5, 12);
    expect(a.volBaisse).toBeCloseTo(a.volHausse, 12);
    expect(a.pireJour).toBeCloseTo(-0.01, 12);
  });
  it("baisses plus fortes : part baissière > 50 %, et σ_baisse² + σ_hausse² = σ² (moyenne nulle)", () => {
    const r = Array.from({ length: 120 }, (_, i) => (i % 3 === 0 ? -0.02 : 0.01));
    const a = asymetrie(r)!;
    expect(a.partBaisse).toBeCloseTo((40 * 0.0004) / (40 * 0.0004 + 80 * 0.0001), 12);
    const s2 = (252 * r.reduce((x, y) => x + y * y, 0)) / r.length;
    expect(a.volBaisse ** 2 + a.volHausse ** 2).toBeCloseTo(s2, 12);
  });
  it("trop peu de jours : rien", () => {
    expect(asymetrie([0.01, -0.01])).toBeNull();
  });
  it("rendements du portefeuille à poids fixes", () => {
    const prix = [["2026-01-01", 100, 50], ["2026-01-02", 110, 50], ["2026-01-05", 99, 55]].flatMap(([d, a, b]) => [
      { symbol: "A", date: d as string, close: a as number }, { symbol: "B", date: d as string, close: b as number }]);
    const r = rendementsQuotidiens(prix, [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }]);
    expect(r.portefeuille[0]).toBeCloseTo(0.05, 12);
    expect(r.portefeuille[1]).toBeCloseTo(0.5 * (99 / 110 - 1) + 0.5 * 0.1, 12);
  });
});

describe("bilanPasseMois (UX § 22)", () => {
  const base = { part_depassements: 0.0155, couverture_n: 301197, debut_test: "2016-03-01", avertissement: false,
                 reel: { verdict: "en attente" } };
  it("donne le résultat du passé pendant l'attente du bilan réel", () => {
    expect(bilanPasseMois(base)).toEqual({ part: 0.0155, n: 301197, debut: "2016-03-01", prudent: true });
  });
  it("pas prudent au-dessus de 5 %", () => {
    expect(bilanPasseMois({ ...base, part_depassements: 0.06 })?.prudent).toBe(false);
  });
  it("rien si l'avertissement le montre déjà, si la part manque ou si le bilan réel est rendu", () => {
    expect(bilanPasseMois({ ...base, avertissement: true })).toBeNull();
    expect(bilanPasseMois({ ...base, part_depassements: null })).toBeNull();
    expect(bilanPasseMois({ ...base, reel: { verdict: "HAR-X meilleur" } })).toBeNull();
    expect(bilanPasseMois(null)).toBeNull();
  });
  it("anciennes données sans nombre de cas ni début : la part suffit", () => {
    expect(bilanPasseMois({ part_depassements: 0.02 })).toEqual({ part: 0.02, n: null, debut: null, prudent: true });
  });
});
