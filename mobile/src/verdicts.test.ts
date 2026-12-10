import { describe, expect, it } from "vitest";
import { etatPresentation, verdictDe } from "./verdicts";

describe("verdict sur une page à vérifier (UX § 35)", () => {
  it("mode d'affichage selon la source et le verdict", () => {
    expect(etatPresentation({ source: "wikipedia", titre: "Apple" }, "faux")).toBe("verifiee");
    expect(etatPresentation({ source: "a_verifier", titre: null }, null)).toBe("aucune");
    expect(etatPresentation({ source: "a_verifier", titre: "Kalmar" }, null)).toBe("a_verifier");
    expect(etatPresentation({ source: "a_verifier", titre: "Kalmar" }, "juste")).toBe("validee");
    expect(etatPresentation({ source: "a_verifier", titre: "Kalmar" }, "faux")).toBe("refusee");
  });
  it("le verdict vaut pour la page jugée, pas pour une autre page du même titre", () => {
    const l = [{ symbol: "KALMAR.HE", titre: "Kalmar", verdict: "faux" as const }];
    expect(verdictDe(l, "KALMAR.HE", "Kalmar")).toBe("faux");
    expect(verdictDe(l, "KALMAR.HE", "Kalmar (entreprise)")).toBeNull();
    expect(verdictDe(l, "KALMAR.HE", null)).toBeNull();
  });
});
