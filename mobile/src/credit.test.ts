import { describe, expect, it } from "vitest";
import { calculerHumeur, CRANS, creditChoisi } from "./credit";

const o = {
  hy_pct_10y: 84, hy_spread_bp: 360, credit_depuis: "2023-07-24",
  credit_horizons: {
    "6m": { pct: 95, bp: 360, depuis: "2026-06-10", serie: "hy" as const },
    serie: { pct: 84, bp: 360, depuis: "2023-07-24", serie: "hy" as const },
    "20a": { pct: 18, bp: 172, depuis: "2006-12-11", serie: "baa" as const },
  },
};

describe("crédit : période au choix (§ 4.69)", () => {
  it("prend le cran demandé, sinon l'ancien rang en repli", () => {
    expect(creditChoisi(o, "20a")).toMatchObject({ pct: 18, serie: "baa", repli: false });
    expect(creditChoisi(o, "serie")).toMatchObject({ pct: 84, repli: false });
    expect(creditChoisi({ ...o, credit_horizons: null }, "20a")).toMatchObject({ pct: 84, cran: "serie", repli: true });
    expect(creditChoisi({ hy_pct_10y: null, hy_spread_bp: null }, "serie")).toBeNull();
  });
  it("l'humeur suit le cran : Tendu sur la série High Yield, Normal sur 20 ans (VIX 21,5, tendance 56 %)", () => {
    expect(calculerHumeur(21.5, creditChoisi(o, "serie")!.pct, 56)).toMatchObject({ zc: 2, tension: 4, mot: "Tendu" });
    expect(calculerHumeur(21.5, creditChoisi(o, "20a")!.pct, 56)).toMatchObject({ zc: 0, tension: 2, mot: "Normal" });
    expect(calculerHumeur(null, null, null)).toMatchObject({ tension: 3, mot: "Normal" });
  });
});

describe("sens du curseur (UX § 38)", () => {
  it("du plus ancien au plus récent, jusqu'à aujourd'hui ; « −3 ans » = série High Yield entière", () => {
    expect(CRANS.map((c) => c.k)).toEqual(["20a", "10a", "5a", "serie", "1a", "6m"]);
    expect(CRANS.map((c) => c.label)).toEqual(["−20 ans", "−10 ans", "−5 ans", "−3 ans", "−1 an", "−6 mois"]);
  });
});

describe("nervosité du marché européen (§ 4.71)", () => {
  it("le rang européen remplace le VIX dans l'humeur", () => {
    expect(calculerHumeur(30, 50, 56)).toMatchObject({ zv: 2, mot: "Tendu" });            // VIX 30 : stress
    expect(calculerHumeur(30, 50, 56, 20)).toMatchObject({ zv: 0, tension: 2, mot: "Normal" }); // Europe calme (20 % des jours)
    expect(calculerHumeur(15, 50, 56, 90)).toMatchObject({ zv: 2, mot: "Tendu" });
  });
});
