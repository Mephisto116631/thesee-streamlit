import { describe, expect, it } from "vitest";
import { desaccords, listeMethodes, tonEnsemble } from "./methodes";

describe("contrôle d'ensemble (§ 4.57)", () => {
  it("nomme les méthodes en clair", () => {
    expect(listeMethodes(["hybride", "har", "vol_3m"])).toBe("hybride, HAR, volatilité 3 mois");
    expect(listeMethodes([], "aucune référence")).toBe("aucune référence");
    expect(listeMethodes(undefined)).toBe("aucune");
  });
  it("donne le ton du verdict", () => {
    expect(tonEnsemble("hybride parmi les meilleures")).toBe("good");
    expect(tonEnsemble("hybride hors de l'ensemble des meilleures (ordre)")).toBe("neutral");
    expect(tonEnsemble("à examiner : hybride hors de l'ensemble des meilleures (niveau), deux mois de suite")).toBe("bad");
  });
  it("liste les désaccords avec les règles en service", () => {
    expect(desaccords({ accord: { har: { accord: true }, vol_3m: { accord: false } } })).toEqual(["volatilité 3 mois"]);
    expect(desaccords({})).toEqual([]);
  });
});
