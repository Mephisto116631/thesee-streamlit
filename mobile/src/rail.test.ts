import { describe, expect, it } from "vitest";
import { defilementPour, placeRepere, sectionA } from "./rail";

describe("rail de défilement", () => {
  it("le doigt en haut, au milieu, en bas du trait", () => {
    expect(defilementPour(0, 6000, 900)).toBe(0);
    expect(defilementPour(0.5, 6000, 900)).toBe(2550);
    expect(defilementPour(1, 6000, 900)).toBe(5100);
    expect(defilementPour(1.3, 6000, 900)).toBe(5100);      // doigt sous le trait : bas de page
    expect(defilementPour(-0.2, 6000, 900)).toBe(0);
  });
  it("un repère est là où le doigt amène sa section en haut de l'écran", () => {
    const f = placeRepere(2550, 6000, 900);
    expect(f).toBeCloseTo(0.5, 6);
    expect(defilementPour(f, 6000, 900)).toBe(2550);
    expect(placeRepere(5900, 6000, 900)).toBe(1);              // dernière section : en bas du trait
  });
  it("section lue en haut de l'écran", () => {
    const r = [{ nom: "Objectif", haut: 0 }, { nom: "Réponse", haut: 900 }, { nom: "Chocs", haut: 2400 }];
    expect(sectionA(r, 0)?.nom).toBe("Objectif");
    expect(sectionA(r, 850)?.nom).toBe("Réponse");             // marge : la section qui arrive est déjà nommée
    expect(sectionA(r, 3000)?.nom).toBe("Chocs");
    expect(sectionA([], 10)).toBeNull();
  });
});

import { quintilesExtremes, tonRelatif } from "./screens/Market";
describe("badges du Marché : couleur aux extrêmes seulement", () => {
  const v = Array.from({ length: 101 }, (_, i) => i / 100);   // 0,00 … 1,00
  const b = quintilesExtremes(v)!;
  it("20 % les plus calmes et 20 % les plus agités", () => {
    expect(b[0]).toBeCloseTo(0.2, 6);
    expect(b[1]).toBeCloseTo(0.8, 6);
    expect(tonRelatif(0.1, b)).toBe("good");
    expect(tonRelatif(0.5, b)).toBe("neutral");
    expect(tonRelatif(0.95, b)).toBe("bad");
  });
  it("trop peu de titres ou valeur absente : gris", () => {
    expect(quintilesExtremes([0.1, 0.2])).toBeNull();
    expect(tonRelatif(null, b)).toBe("none");
    expect(tonRelatif(0.1, null)).toBe("none");
  });
});
