import { describe, expect, it } from "vitest";
import { achatsArgentNeuf, argentNeufNecessaire, impotVentes, plusValueVente } from "./fiscal";

// L'impôt des révisions sur le compte-titres, et l'argent neuf (docs/METHODE.md § 4.45)
const L = [{ symbol: "A", valeur: 2000, investi: 1000 }, { symbol: "B", valeur: 800, investi: 1000 }];

describe("impôt des ventes (PMP)", () => {
  it("plus-value au prorata du prix de revient", () => {
    expect(plusValueVente(500, L[0])).toBeCloseTo(250, 12);
    expect(plusValueVente(400, L[1])).toBeCloseTo(-100, 12);
    expect(plusValueVente(5000, L[0])).toBeCloseTo(1000, 12);       // au plus la ligne entière
    expect(plusValueVente(100, { symbol: "Z", valeur: 0, investi: 10 })).toBe(0);
  });

  it("moins-values déduites des plus-values de ces ventes ; jamais d'impôt négatif", () => {
    const r = impotVentes([{ symbol: "A", montant: 500 }, { symbol: "B", montant: 400 }], L, 0.314);
    expect(r.plusValues).toBeCloseTo(250, 12);
    expect(r.moinsValues).toBeCloseTo(100, 12);
    expect(r.impot).toBeCloseTo(0.314 * 150, 12);
    expect(impotVentes([{ symbol: "B", montant: 800 }], L, 0.314).impot).toBe(0);
  });
});

describe("rééquilibrer avec de l'argent neuf", () => {
  const C = [{ symbol: "A", valeur: 600, poidsCible: 0.5 }, { symbol: "B", valeur: 200, poidsCible: 0.5 },
    { symbol: "X", valeur: 100, poidsCible: 0 }];

  it("montant pour revenir exactement à la cible sans vendre (titres hors cible gardés)", () => {
    expect(argentNeufNecessaire(C)).toBeCloseTo(600 / 0.5 - 800, 12);   // 400 €
    const r = achatsArgentNeuf(C, 400);
    expect(r.achats).toEqual([{ symbol: "B", montant: 400 }]);
    expect(r.ecartMax).toBeCloseTo(0, 12);
  });

  it("apport insuffisant : manques réduits ensemble ; apport en trop : réparti selon la cible", () => {
    const peu = achatsArgentNeuf(C, 200);
    expect(peu.achats).toEqual([{ symbol: "B", montant: 200 }]);
    expect(peu.ecartMax).toBeCloseTo(0.6 - 0.5, 12);                    // A pèse encore 60 % de la partie cible
    const trop = achatsArgentNeuf(C, 600);
    expect(trop.achats.find((a) => a.symbol === "A")!.montant).toBeCloseTo(100, 12);
    expect(trop.achats.find((a) => a.symbol === "B")!.montant).toBeCloseTo(500, 12);
    expect(trop.ecartMax).toBeCloseTo(0, 12);
    expect(achatsArgentNeuf([], 100)).toEqual({ achats: [], ecartMax: 0 });
  });
});
