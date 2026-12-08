import { describe, expect, it } from "vitest";
import { cleExemples, cleReglage, lienExplorateur, reglageDepuis, REGLAGE_DEFAUT, tableau, texteExemple, titreReglage } from "./explorateur";

const sansNb = (t: string) => t.replace(/[  ]/g, " ");

describe("explorateur (§ 4.64)", () => {
  it("construit les clés comme le laboratoire", () => {
    expect(cleReglage(REGLAGE_DEFAUT)).toBe("hausse_20_5_propre_2006-2026_toutes");
    expect(cleExemples({ ...REGLAGE_DEFAUT, sens: "chute", seuil: 0.05, duree: 1, nature: "toutes" })).toBe("chute_5_1_toutes");
  });
  it("lit un réglage depuis l'adresse", () => {
    const r = reglageDepuis("chute/10/1/propre");
    expect([r.sens, r.seuil, r.duree, r.nature, r.periode]).toEqual(["chute", 0.1, 1, "propre", "2006-2026"]);
    expect(reglageDepuis("n'importe/quoi")).toEqual(REGLAGE_DEFAUT);
    expect(lienExplorateur("hausse", 10, 1, "propre")).toBe("#/explorer/hausse/10/1/propre");
    expect(sansNb(titreReglage(REGLAGE_DEFAUT))).toBe("une hausse d'au moins 20 % en 1 semaine, propre à l'action");
  });
  it("met les mesures en tableau", () => {
    const t = tableau({ "5": { moyenne: -0.008, mediane: -0.004, p10: -0.09, p90: 0.07, part_hausse: 0.47, marche: 0.002, propre: -0.01, retour: 0.1, chance_normale: 0.05 } });
    expect(t.map((l) => l.label)[0]).toBe("Moyenne");
    expect(sansNb(t[0].valeurs[0])).toBe("−0,8 %");
    expect(t[0].valeurs[2]).toBe("—");
    expect(sansNb(t[2].valeurs[0])).toBe("−9 % / +7 %");
    expect(sansNb(t[5].valeurs[0])).toBe("10 % (5 %)");
  });
  it("écrit un exemple", () => {
    expect(sansNb(texteExemple({ date: "2023-05-25", symbol: "NVDA", mouvement: 0.243, r5: 0.031, r21: 0.05, r63: 0.12, a63: 0.08 })))
      .toBe("+24 % → +3,1 % · +5,0 % · +12,0 %");
    expect(sansNb(texteExemple({ date: "2023-05-25", symbol: "X", mouvement: null, r5: null, r21: 0, r63: -0.02, a63: null }))).toBe("— · 0,0 % · −2,0 %");
  });
});
