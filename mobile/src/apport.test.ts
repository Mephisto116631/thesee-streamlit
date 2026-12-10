import { describe, expect, it } from "vitest";
import { planApport } from "./apport";

const base = [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }];

describe("j'ajoute de l'argent (UX § 39)", () => {
  it("sans positions : l'apport suit les poids de la cible", () => {
    const r = planApport({ montant: 200, base, partActions: 1, detenu: new Map(), fraisOrdre: 0 });
    expect(r.achats).toEqual([{ symbol: "A", montant: 100 }, { symbol: "B", montant: 100 }]);
    expect(r.sansRisque).toBe(0);
  });
  it("tient compte de ce qui est détenu : la ligne en retard reçoit l'argent, rien n'est vendu", () => {
    const r = planApport({ montant: 200, base, partActions: 1, detenu: new Map([["A", 300], ["B", 100], ["Z", 50]]), fraisOrdre: 1 });
    expect(r.achats).toEqual([{ symbol: "B", montant: 200 }]);   // B en retard de 200 sur 600 € à parts égales
    expect(r.frais).toBe(1);
  });
  it("poche sans risque et poche risquée : la part de chacune", () => {
    const r = planApport({ montant: 200, base, partActions: 0.8, poche: { part: 0.1, lignes: [{ symbol: "R", poids: 1 }] },
      detenu: new Map(), fraisOrdre: 0 });
    expect(r.partActions).toBeCloseTo(0.82);                     // 0,9 × 0,8 + 0,1
    expect(r.sansRisque).toBeCloseTo(36);
    expect(r.achats.find((a) => a.symbol === "R")!.montant).toBeCloseTo(20);
    expect(r.achats.find((a) => a.symbol === "A")!.montant).toBeCloseTo(72);
  });
  it("2 lignes par apport (UX § 44) : les plus en retard seulement ; sans positions, toute la cible", () => {
    const cible = [{ symbol: "A", poids: 0.25 }, { symbol: "B", poids: 0.25 }, { symbol: "C", poids: 0.25 }, { symbol: "D", poids: 0.25 }];
    const detenu = new Map([["A", 100], ["B", 40], ["C", 60], ["D", 0]]);   // retards pour 200 € : D 100, B 60, C 40, A 0
    const r = planApport({ montant: 200, base: cible, partActions: 1, detenu, fraisOrdre: 1, nLignes: 2 });
    expect(r.achats.map((a) => a.symbol)).toEqual(["D", "B"]);
    expect(r.achats.reduce((a, x) => a + x.montant, 0)).toBeCloseTo(200, 9);
    expect(r.frais).toBe(2);
    const premier = planApport({ montant: 200, base: cible, partActions: 1, detenu: new Map(), fraisOrdre: 1, nLignes: 2 });
    expect(premier.achats).toHaveLength(4);
  });
  it("signale les petites lignes où les frais d'ordre pèsent plus de 5 %", () => {
    const r = planApport({ montant: 30, base, partActions: 1, detenu: new Map(), fraisOrdre: 1 });
    expect(r.petites.sort()).toEqual(["A", "B"]);
  });
});
