import { describe, expect, it } from "vitest";
import { concentration } from "./concentration";

const SECT: Record<string, string> = { A: "Tech", B: "Tech", C: "Santé", D: "Énergie", E: "Tech" };

describe("concentration du portefeuille (§ 4.55)", () => {
  it("3 premières lignes et plus gros secteur, sur la part en actions", () => {
    const c = concentration([{ symbol: "A", poids: 0.3 }, { symbol: "B", poids: 0.2 }, { symbol: "C", poids: 0.25 },
      { symbol: "D", poids: 0.15 }, { symbol: "E", poids: 0.1 }], (s) => SECT[s], { Tech: 0.33, Santé: 0.1 })!;
    expect(c.top3).toBeCloseTo(0.75);
    expect(c.secteur).toBe("Tech");
    expect(c.partSecteur).toBeCloseTo(0.6);
    expect(c.indice).toBeCloseTo(0.33);
  });
  it("poids qui ne somment pas à 1 (poche sans risque) : ramenés à la part en actions", () => {
    const c = concentration([{ symbol: "A", poids: 0.3 }, { symbol: "C", poids: 0.1 }], (s) => SECT[s])!;
    expect(c.top3).toBeCloseTo(1);
    expect(c.partSecteur).toBeCloseTo(0.75);
    expect(c.indice).toBeNull();                 // pas de repère d'indice (Europe)
  });
  it("deux catégories d'actions de la même société comptent comme une société", () => {
    const sect = (s: string) => (s.startsWith("GOOG") ? "Comm" : "Autre");
    const c = concentration([{ symbol: "BNY", poids: 0.2 }, { symbol: "GOOG", poids: 0.13 }, { symbol: "GOOGL", poids: 0.128 },
      { symbol: "KO", poids: 0.153 }, { symbol: "JNJ", poids: 0.138 }, { symbol: "MO", poids: 0.251 }], sect)!;
    expect(c.doubles).toEqual([{ symboles: ["GOOG", "GOOGL"], part: expect.closeTo(0.258, 3) }]);
    expect(c.top3).toBeCloseTo(0.258 + 0.251 + 0.2);       // Alphabet, MO, BNY
  });
  it("secteur inconnu ignoré pour le secteur, compté pour les lignes ; rien si vide", () => {
    const c = concentration([{ symbol: "X", poids: 0.6 }, { symbol: "C", poids: 0.4 }], (s) => SECT[s], { Santé: 0 })!;
    expect(c.secteur).toBe("Santé");
    expect(c.partSecteur).toBeCloseTo(0.4);
    expect(c.indice).toBeNull();                 // poids nul : pas de repère
    expect(concentration([], (s) => SECT[s])).toBeNull();
  });
});
