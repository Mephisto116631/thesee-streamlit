import { describe, expect, it } from "vitest";
import { libelleReferences } from "./Risk";

describe("libellé de l'examen des références (UX § 55)", () => {
  it("traduit l'ancien « bascule sur … » sans laisser croire que l'appli a basculé", () => {
    expect(libelleReferences("bascule sur GARCH")).toBe("l'IA ne bat pas GARCH (meilleure référence en moyenne)");
    expect(libelleReferences("l'IA reste")).toBe("l'IA reste");
  });
});
