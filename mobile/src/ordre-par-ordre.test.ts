import { beforeEach, describe, expect, it, vi } from "vitest";

// Environnement de test sans navigateur : localStorage simulé
const stock = new Map<string, string>();
vi.stubGlobal("localStorage", { getItem: (k: string) => stock.get(k) ?? null, setItem: (k: string, v: string) => { stock.set(k, v); },
  removeItem: (k: string) => { stock.delete(k); }, clear: () => stock.clear() });
const { CLE_AVANCEMENT, champsOrdre, ecrireAvancement, lireAvancement, signatureOrdres } = await import("./courtier");

const ordre = (symbol: string, quantite: number, limite: number) =>
  ({ symbol, montantEur: 100, montantUsd: 108, prix: limite, quantite, limite, investiEur: 100 });

describe("un ordre à la fois (UX § 60)", () => {
  beforeEach(() => stock.clear());

  it("quantité et limite seules, à la française, sans séparateur de milliers", () => {
    expect(champsOrdre(ordre("ASML.AS", 3, 1234.5), "EUR", 1, false)).toEqual({ quantite: "3", limite: "1234,50" });
    // Actions US en euros, fractions : zéros inutiles retirés
    expect(champsOrdre(ordre("AMZN", 0.254, 170.51), "EUR", 1.1, true)).toEqual({ quantite: "0,254", limite: "155,01" });
    expect(champsOrdre(ordre("AMZN", 2, 170.51), "USD", 1.1, true)).toEqual({ quantite: "2", limite: "170,51" });
  });

  it("l'avancement est repris pour les mêmes ordres le même jour, oublié sinon", () => {
    const lundi = new Date(2026, 11, 14, 16, 0);
    const cle = signatureOrdres([ordre("SAP.DE", 1, 210.5), ordre("ASML.AS", 1, 612.4)]);
    expect(lireAvancement(cle, lundi)).toEqual({ cle, jour: "2026-12-14", index: 0 });
    ecrireAvancement({ cle, jour: "2026-12-14", index: 1 });
    expect(lireAvancement(cle, new Date(2026, 11, 14, 21, 0)).index).toBe(1);        // même jour : on reprend
    expect(lireAvancement(cle, new Date(2026, 11, 15, 10, 0)).index).toBe(0);        // lendemain : on repart du début
    const autre = signatureOrdres([ordre("SAP.DE", 2, 210.5), ordre("ASML.AS", 1, 612.4)]);
    expect(lireAvancement(autre, lundi).index).toBe(0);                              // autre quantité : oublié
    stock.set(CLE_AVANCEMENT, "pas du json");
    expect(lireAvancement(cle, lundi).index).toBe(0);                                // illisible : début
  });
});
