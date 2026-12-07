import { describe, expect, it } from "vitest";
import { choisirRevision, couvreSemestreSuivant, prochaineRevision, revisionSautee, semestreCouvert } from "./revision";
import { choisirPointRisque } from "./strategy";

const revs = [{ date: "2026-07-01", univers_facteurs: { v: 2 } }, { date: "2026-01-02", univers_facteurs: { v: 1 } }];

describe("révision du portefeuille", () => {
  it("6 mois : la plus récente ; 12 mois : celle de janvier", () => {
    expect(choisirRevision(revs, 6)!.date).toBe("2026-07-01");
    expect(choisirRevision(revs, 12)!.date).toBe("2026-01-02");
    expect(choisirRevision([], 6)).toBeNull();
  });
  it("prochaine révision : 1er juillet ou 1er janvier", () => {
    expect(prochaineRevision(6, new Date("2026-03-10T00:00:00Z")).toISOString().slice(0, 10)).toBe("2026-07-01");
    expect(prochaineRevision(6, new Date("2026-11-19T00:00:00Z")).toISOString().slice(0, 10)).toBe("2027-01-01");
    expect(prochaineRevision(12, new Date("2026-03-10T00:00:00Z")).toISOString().slice(0, 10)).toBe("2027-01-01");
  });
  it("§ 4.51 : semestre couvert = celui de la date + 3 mois (comme publish.semestre_couvert)", () => {
    expect(semestreCouvert("2026-09-30")).toBe(2026 * 2 + 1);
    expect(semestreCouvert("2026-10-01")).toBe(2027 * 2);
    expect(semestreCouvert("2026-12-03")).toBe(2027 * 2);
    expect(semestreCouvert("2027-03-31")).toBe(2027 * 2);
    expect(semestreCouvert("2027-04-01")).toBe(2027 * 2 + 1);
    expect(couvreSemestreSuivant("2026-11-19")).toBe(true);
    expect(couvreSemestreSuivant("2027-01-04")).toBe(false);
  });
  it("§ 4.51 : la liste de novembre ou décembre saute la révision de janvier", () => {
    const dec = new Date("2026-12-07T00:00:00Z");
    expect(prochaineRevision(6, dec, "2026-12-03").toISOString().slice(0, 10)).toBe("2027-07-01");
    expect(prochaineRevision(6, dec, "2026-11-19").toISOString().slice(0, 10)).toBe("2027-07-01");
    expect(prochaineRevision(12, dec, "2026-11-19").toISOString().slice(0, 10)).toBe("2028-01-01");
    expect(prochaineRevision(6, new Date("2027-02-10T00:00:00Z"), "2026-11-19").toISOString().slice(0, 10)).toBe("2027-07-01");
    // Cas ordinaire : une liste de juillet est revue en janvier
    expect(prochaineRevision(6, new Date("2026-08-10T00:00:00Z"), "2026-07-06").toISOString().slice(0, 10)).toBe("2027-01-01");
    expect(revisionSautee("2026-12-03")!.toISOString().slice(0, 10)).toBe("2027-01-01");
    expect(revisionSautee("2027-01-04")).toBeNull();
    expect(revisionSautee(null)).toBeNull();
  });
  it("§ 4.51 : rythme annuel, la liste de novembre couvre le semestre de janvier", () => {
    const r = [{ date: "2027-07-05", univers_facteurs: {} }, { date: "2026-11-19", univers_facteurs: {} }];
    expect(choisirRevision(r, 12)!.date).toBe("2026-11-19");
    expect(choisirRevision([{ date: "2028-01-04", univers_facteurs: {} }, ...r], 12)!.date).toBe("2028-01-04");
  });
  it("marge de sécurité : on vise sous la limite", () => {
    const f = [0.10, 0.13, 0.15].map((v, i) => ({ rendement: 0.05 + 0.01 * i, volatilite: v, sharpe: null, lignes: [] }));
    expect(choisirPointRisque(f, 0.15)!.point.volatilite).toBe(0.15);
    expect(choisirPointRisque(f, 0.15 * 0.87)!.point.volatilite).toBe(0.13);   // marge 0,87
  });
});
