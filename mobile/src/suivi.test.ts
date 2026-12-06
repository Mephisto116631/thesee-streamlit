import { describe, expect, it } from "vitest";
import { bilanSuivi, horizonExamen, suiviDeRevision, type Suivi, type SuiviRevision } from "./suivi";

// Suivi réel depuis la révision (docs/METHODE.md § 4.44)
const S: SuiviRevision = {
  date: "2026-11-19", date_fin: "2026-12-04", seances: 21, indice: 0.03, vol_indice: 0.16,
  rendements: { AAA: 0.05, BBB: -0.01 }, change: 0.02,
};
const L = [{ symbol: "AAA", poids: 0.6 }, { symbol: "BBB", poids: 0.4 }];

describe("révision suivie", () => {
  it("la plus récente qui ne dépasse pas la révision de l'appli", () => {
    const s: Suivi = { indice: "SPY", revisions: [{ ...S, date: "2026-07-01" }, S] };
    expect(suiviDeRevision(s, "2026-11-19")?.date).toBe("2026-11-19");
    expect(suiviDeRevision(s, "2026-11-20")?.date).toBe("2026-11-19");   // révision un jour sans cotation
    expect(suiviDeRevision(s, "2026-08-01")?.date).toBe("2026-07-01");   // rythme annuel : l'ancienne
    expect(suiviDeRevision(s, "2026-01-01")).toBeNull();
    expect(suiviDeRevision(null, "2026-11-19")).toBeNull();
  });

  it("horizon de l'examen le plus proche de la durée écoulée", () => {
    expect(horizonExamen(10)).toBe("21");
    expect(horizonExamen(42)).toBe("21");
    expect(horizonExamen(80)).toBe("63");
    expect(horizonExamen(100)).toBe("126");
  });
});

describe("bilan depuis la révision", () => {
  it("Σ w r, attendu rf·t + β (r_indice − rf·t), zone ± 1,645 σ_propre √t", () => {
    const b = bilanSuivi(S, L, 0.8, 0.04, 0.04)!;
    const t = 21 / 252;
    expect(b.rendement).toBeCloseTo(0.6 * 0.05 + 0.4 * -0.01, 12);
    expect(b.attendu).toBeCloseTo(0.04 * t + 0.8 * (0.03 - 0.04 * t), 12);
    const demi = 1.645 * Math.sqrt(0.04 - 0.64 * 0.0256) * Math.sqrt(t);
    expect(b.haut - b.attendu).toBeCloseTo(demi, 12);
    expect(b.position).toBe(0);
    expect(b.manquant).toBe(0);
    expect(b.eur!.rendement).toBeCloseTo(1.026 * 1.02 - 1, 12);
    expect(b.eur!.indice).toBeCloseTo(1.03 * 1.02 - 1, 12);
  });

  it("poche sans risque : à son taux, sans écart ; position hors de la zone", () => {
    const b = bilanSuivi({ ...S, rendements: { AAA: 0.3, BBB: 0.3 } }, L, 1, 0.03, 0.04, 0.5, 0.02)!;
    const t = 21 / 252;
    expect(b.rendement).toBeCloseTo(0.5 * 0.3 + 0.5 * 0.02 * t, 12);
    expect(b.position).toBe(1);
    expect(b.haut - b.bas).toBeCloseTo(0.5 * 2 * 1.645 * Math.sqrt(0.03 - 0.0256) * Math.sqrt(t), 12);
  });

  it("titre sans cours compté à 0 et signalé ; couverture de l'examen pour l'horizon ; sans change", () => {
    const b = bilanSuivi({ ...S, change: null, rendements: { AAA: 0.05 } }, L, 0.8, 0.04, 0.04, 1, 0,
      { parts: { "21": 0.86, "63": 0.84 } })!;
    expect(b.manquant).toBeCloseTo(0.4, 12);
    expect(b.rendementActions).toBeCloseTo(0.03, 12);
    expect(b.couverture).toBe(0.86);
    expect(b.eur).toBeNull();
    expect(bilanSuivi({ ...S, seances: 0 }, L, 1, 0.04, 0.04)).toBeNull();
    expect(bilanSuivi(S, [], 1, 0.04, 0.04)).toBeNull();
  });
});
