import { describe, expect, it } from "vitest";
import { covDollar, enEuros, vuDEuros, type Change } from "./change";
import { rejouerCrises } from "./chocs";

// Le portefeuille américain vu d'euros (docs/METHODE.md § 4.43)
const CH: Change = { vol: 0.08, cov: [-0.004, 0.001], cov_hors: [-0.002], taux_eur: 0.02 };
const UF = { symbols: ["AAA", "BBB"], hors_sp500: { symbols: ["NNN"] }, change: CH };

describe("covariances avec le dollar", () => {
  it("par symbole, titres du calcul et hors S&P 500", () => {
    const m = covDollar(UF)!;
    expect(m.get("AAA")).toBe(-0.004);
    expect(m.get("NNN")).toBe(-0.002);
    expect(covDollar({ symbols: ["AAA"] })).toBeNull();               // pas encore publié
  });
});

describe("risque et rentabilité vus d'euros", () => {
  it("σ²_€ = σ²_$ + 2 Σ w c + σ_f² ; μ_€ = μ_$ − écart des taux + Σ w c", () => {
    const v = vuDEuros([{ symbol: "AAA", poids: 0.5 }, { symbol: "BBB", poids: 0.5 }], 0.15, 0.10, CH, covDollar(UF)!, 0.037);
    const wc = 0.5 * -0.004 + 0.5 * 0.001;
    expect(v.effetCov).toBeCloseTo(wc, 12);
    expect(v.volActions).toBeCloseTo(Math.sqrt(0.15 ** 2 + 2 * wc + 0.08 ** 2), 12);
    expect(v.rendementActions).toBeCloseTo(0.10 - 0.017 + wc, 12);
    expect(v.rendementChangeStable).toBeCloseTo(0.10 + wc, 12);
    expect(v.ecartTaux).toBeCloseTo(0.017, 12);
    expect(v.couverture).toBe(1);
  });

  it("dollar qui amortit les baisses (covariance négative) : moins de risque vu d'euros que sans cet effet", () => {
    const amortit = vuDEuros([{ symbol: "AAA", poids: 1 }], 0.15, 0.1, CH, covDollar(UF)!, 0.037);
    expect(amortit.volActions).toBeLessThan(Math.sqrt(0.15 ** 2 + 0.08 ** 2));
  });

  it("poche sans risque : déjà en euros, sans change", () => {
    const v = vuDEuros([{ symbol: "AAA", poids: 1 }], 0.15, 0.1, CH, covDollar(UF)!, 0.037, 0.6, 0.02);
    expect(v.volatilite).toBeCloseTo(0.6 * v.volActions, 12);
    expect(v.rendement).toBeCloseTo(0.6 * v.rendementActions + 0.4 * 0.02, 12);
  });

  it("titre sans covariance connue : compté sans effet de covariance, couverture partielle", () => {
    const v = vuDEuros([{ symbol: "AAA", poids: 0.5 }, { symbol: "ZZZ", poids: 0.5 }], 0.15, 0.1, CH, covDollar(UF)!, 0.037);
    expect(v.couverture).toBe(0.5);
    expect(v.effetCov).toBeCloseTo(-0.002, 12);
  });
});

describe("crises vu d'euros", () => {
  it("(1 + perte en dollars)(1 + variation du dollar) − 1, dans l'ordre des crises publiées", () => {
    expect(enEuros(-0.5, 0.1)).toBeCloseTo(-0.45, 12);
    expect(enEuros(-0.5, null)).toBeNull();
    const chocs = {
      crises: [{ nom: "2020", debut: "2020-02-19", fin: "2020-03-23", marche: -0.34, retour_jours: 100 },
        { nom: "2008", debut: "2007-10-09", fin: "2009-03-09", marche: -0.55, retour_jours: 900 }],
      rendements: [[-0.3, -0.6]], change: [0.03, 0.2],
    };
    const r = rejouerCrises(chocs, ["AAA"], [1], [{ symbol: "AAA", poids: 1 }]);
    expect(r[0].nom).toBe("2008");                                    // ordre chronologique
    expect(r[0].portefeuilleEur).toBeCloseTo(0.4 * 1.2 - 1, 12);       // le dollar a amorti 2008
    expect(r[0].marcheEur).toBeCloseTo(0.45 * 1.2 - 1, 12);
    expect(r[1].portefeuilleEur).toBeCloseTo(0.7 * 1.03 - 1, 12);
  });
});
