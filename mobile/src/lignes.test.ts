import { describe, expect, it } from "vitest";
import { CRANS_LIGNES, cranProche, mesuresLignes } from "./lignes";

describe("curseur du nombre de lignes (UX § 43)", () => {
  it("4 crans de gauche à droite, 12 au bout", () => {
    expect(CRANS_LIGNES).toEqual([6, 8, 10, 12]);
    expect(cranProche(12)).toBe(3);
    expect(cranProche(6)).toBe(0);
  });

  it("un réglage libre se place sur le cran le plus proche", () => {
    expect(cranProche(15)).toBe(3);
    expect(cranProche(1)).toBe(0);
    expect(cranProche(9)).toBe(2);     // à égalité entre 8 et 10 : le plus grand
    expect(cranProche(7)).toBe(1);
  });

  it("lit les mesures de l'essai et ignore les entrées incomplètes", () => {
    const m = mesuresLignes({
      "6": { total: { rendement_net: 0.121, perte_max: -0.408 }, valeur_finale: 83581, verse: 24800, frais_par_an: 135, ordres_par_an: 41 },
      "12": { total: { rendement_net: 0.128, perte_max: -0.446 }, valeur_finale: 114548, verse: 24800, frais_par_an: 159, ordres_par_an: 71 },
      "8": { total: {} },
    });
    expect([...m.keys()].sort((a, b) => a - b)).toEqual([6, 12]);
    expect(m.get(6)).toEqual({ rendement: 0.121, pireBaisse: -0.408, valeurFinale: 83581, verse: 24800, fraisAn: 135, ordresAn: 41 });
    expect(mesuresLignes(null).size).toBe(0);
  });
});
