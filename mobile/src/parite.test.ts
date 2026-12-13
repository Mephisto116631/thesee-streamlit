// Calculs écrits deux fois, dans l'appli et en Python : mêmes cas, mêmes résultats (revue de décembre 2026, § D4).
// Chaque fixture est relue aussi par tests/test_parite_calculs.py : si l'un des deux calculs change, l'un des deux tests casse.
// Règle des apports : fiscal.test.ts (apports-cas.json).
import { describe, expect, it } from "vitest";
import { vuDEuros, type Change } from "./change";
import { impotVentes } from "./fiscal";
import { projection } from "./strategy";
import impot from "./fixtures/impot-pmp-cas.json";
import euros from "./fixtures/risque-euros-cas.json";
import proj from "./fixtures/projection-cas.json";

describe("impôt des ventes (PMP) : parité avec le backtest", () => {
  for (const c of impot.cas) {
    it(c.nom, () => {
      const r = impotVentes(c.ventes, c.lignes, c.taux);
      expect(r.plusValues).toBeCloseTo(c.attendu.plusValues, 6);
      expect(r.moinsValues).toBeCloseTo(c.attendu.moinsValues, 6);
      expect(r.net).toBeCloseTo(c.attendu.net, 6);
      expect(r.impot).toBeCloseTo(c.attendu.impot, 6);
    });
  }
});

describe("risque vu d'euros : parité avec le laboratoire", () => {
  for (const c of euros.cas) {
    it(c.nom, () => {
      const poids = c.poids as Record<string, number>;
      const cov = new Map(Object.entries(c.cov as Record<string, number>));
      const lignes = Object.entries(poids).map(([symbol, p]) => ({ symbol, poids: p }));
      const ch: Change = { vol: c.vol_f, cov: [], taux_eur: 0.02 };
      const r = vuDEuros(lignes, c.vol_usd, 0.08, ch, cov, 0.04);
      expect(r.volActions).toBeCloseTo(c.attendu.vol_euros, 6);
      expect(r.effetCov).toBeCloseTo(c.attendu.effet_cov, 6);
      expect(r.couverture).toBeCloseTo(1, 9);
    });
  }
});

describe("projection (Student à 5 degrés) : valeurs de référence de scipy", () => {
  for (const c of proj.cas) {
    it(c.nom, () => {
      const r = projection(c.capital, c.rendement, c.volatilite, c.annees, c.cible, c.confiance);
      expect(r.loi).toBe("student5");
      expect(r.z).toBeCloseTo(c.attendu.z, 5);
      for (const k of ["bas", "median", "haut"] as const) expect(Math.abs(r[k] - c.attendu[k]) / c.attendu[k]).toBeLessThan(1e-6);
      expect(r.probPerte).toBeCloseTo(c.attendu.probPerte, 6);
      expect(r.probObjectif).toBeCloseTo(c.attendu.probObjectif, 6);
    });
  }
});
