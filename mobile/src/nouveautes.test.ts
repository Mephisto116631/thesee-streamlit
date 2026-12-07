import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { estNouvelle, lireVu, marquerVu, nombreNonVues, NOUVEAUTES, parJour } from "./nouveautes";

describe("liste des nouveautés (UX § 25)", () => {
  it("numéros uniques et décroissants, dates valides et décroissantes", () => {
    for (let i = 1; i < NOUVEAUTES.length; i++) {
      expect(NOUVEAUTES[i].n).toBeLessThan(NOUVEAUTES[i - 1].n);
      expect(NOUVEAUTES[i].date <= NOUVEAUTES[i - 1].date).toBe(true);
    }
    for (const x of NOUVEAUTES) expect(x.date).toMatch(/^20\d\d-\d\d-\d\d$/);
  });
  it("textes courts et non vides", () => {
    for (const x of NOUVEAUTES) {
      expect(x.titre.trim().length).toBeGreaterThan(0);
      expect(x.texte.trim().length).toBeGreaterThan(0);
      expect(x.texte.length).toBeLessThanOrEqual(320);
    }
  });
  it("chaque lien mène à un écran de l'appli", () => {
    const app = readFileSync(new URL("./app.tsx", import.meta.url), "utf8");
    const routes = new Set([...app.matchAll(/case "([a-z]+)":/g)].map((m) => m[1]).concat(""));
    for (const x of NOUVEAUTES.filter((y) => y.lien)) {
      const r = x.lien!.match(/^#\/([^/]*)/)?.[1];
      expect(routes.has(r ?? "?"), `${x.titre} : ${x.lien}`).toBe(true);
    }
  });
  it("non vues : tout si l'écran n'a jamais été ouvert, sinon celles après le dernier numéro lu", () => {
    expect(nombreNonVues(null)).toBe(NOUVEAUTES.length);
    expect(nombreNonVues(NOUVEAUTES[0].n)).toBe(0);
    expect(nombreNonVues(NOUVEAUTES[0].n - 2)).toBe(2);
    expect(estNouvelle(NOUVEAUTES[0], NOUVEAUTES[1].n)).toBe(true);
  });
  it("regroupement par jour, dans l'ordre", () => {
    const g = parJour([
      { n: 3, date: "2026-12-07", titre: "a", texte: "a" },
      { n: 2, date: "2026-12-07", titre: "b", texte: "b" },
      { n: 1, date: "2026-12-05", titre: "c", texte: "c" },
    ]);
    expect(g.map((x) => [x.date, x.items.length])).toEqual([["2026-12-07", 2], ["2026-12-05", 1]]);
  });
});

describe("mémoire de ce qui a été vu", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("ouvrir l'écran marque tout comme vu", () => {
    const m = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => m.set(k, v) });
    vi.stubGlobal("dispatchEvent", () => true);
    expect(lireVu()).toBeNull();
    marquerVu();
    expect(lireVu()).toBe(NOUVEAUTES[0].n);
    expect(nombreNonVues(lireVu())).toBe(0);
  });
  it("sans stockage, rien ne casse", () => {
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("bloqué"); }, setItem: () => { throw new Error("bloqué"); } });
    expect(lireVu()).toBeNull();
    expect(() => marquerVu()).not.toThrow();
  });
});
