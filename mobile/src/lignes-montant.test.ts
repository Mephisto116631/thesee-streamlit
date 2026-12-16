// Nombre de lignes ramené au montant de l'utilisateur (docs/UX_2026-12.md § 57).
import { describe, expect, it } from "vitest";
import { fraisAchatLignes, mesuresLignes, pour100Verses } from "./lignes";

describe("essai du nombre de lignes, ramené à 100 € versés", () => {
  const m = mesuresLignes({ "10": { total: { rendement_net: 0.113, perte_max: -0.47 }, valeur_finale: 93026, verse: 24800,
    frais_par_an: 143, ordres_par_an: 62 } }).get(10)!;
  it("100 € versés en sont devenus 375 €, sans montant de l'essai", () => {
    expect(pour100Verses(m)).toBeCloseTo(375.1, 1);
    expect(m.ordresAn).toBe(62);
  });
  it("rien versé : pas de rapport", () => expect(pour100Verses({ ...m, verse: 0 })).toBeNull());
});

describe("frais d'ordre de l'achat avec le montant de l'utilisateur", () => {
  it("2 000 € en 10 lignes à 1 € : 10 € (0,5 %), pas lourd", () => {
    expect(fraisAchatLignes(10, 2000, 1)).toEqual({ ordres: 10, frais: 10, part: 0.005, lourds: false });
  });
  it("500 € en 12 lignes à 1 € : 2,4 %, signalé", () => {
    const r = fraisAchatLignes(12, 500, 1)!;
    expect(r.part).toBeCloseTo(0.024, 6);
    expect(r.lourds).toBe(true);
  });
  it("sans frais par ordre ou sans montant : pas de ligne", () => {
    expect(fraisAchatLignes(10, 2000, 0)).toBeNull();
    expect(fraisAchatLignes(10, 0, 1)).toBeNull();
  });
});
