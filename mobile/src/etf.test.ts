import { describe, expect, it } from "vitest";
import { vueEtf } from "./etf";

const diag = (verdict: string) => ({
  decision: { verdict, ecart: -0.004 },
  cas: { sharpe_max: {
    A: { rendement_apres_impot: 0.081, volatilite: 0.21, perte_max: -0.42, ordres_par_an: 34, debut: "2006-02-01", fin: "2026-11-30" },
    B: { rendement_apres_impot: 0.085, volatilite: 0.19, perte_max: -0.51, ordres_par_an: 0.05 },
    C: { rendement_apres_impot: 0.079, volatilite: 0.19, perte_max: -0.51, ordres_par_an: 0.05 } } },
  hypotheses: { flat_tax: 0.314, frais_etf: 0.0015, source: "hist_3a" },
});

describe("carte « Et un simple ETF ? » (UX § 49)", () => {
  it("lit le verdict, les trois placements et les hypothèses chiffrées", () => {
    const v = vueEtf(diag("etf_au_moins_aussi_bien"))!;
    expect(v.etfAussiBien).toBe(true);
    expect(v.lignes.map((l) => l.rendement)).toEqual([0.081, 0.085, 0.079]);
    expect([v.debut, v.fin]).toEqual(["2006-02-01", "2026-11-30"]);
    expect(v.hypotheses).toEqual({ flat_tax: 0.314, frais_etf: 0.0015 });
  });
  it("avantage non prouvé : la carte reste, sans le verdict ETF", () => {
    expect(vueEtf(diag("avantage_non_prouve"))!.etfAussiBien).toBe(false);
  });
  it("sans résultat exploitable : pas de carte", () => {
    expect(vueEtf(undefined)).toBeNull();
    expect(vueEtf(diag("non calculé"))).toBeNull();
  });
});
