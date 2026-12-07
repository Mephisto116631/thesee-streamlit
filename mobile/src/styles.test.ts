import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Preact 11 n'ajoute plus « px » à une taille écrite en simple nombre : le navigateur l'ignore.
// Toute taille d'un attribut style doit porter son unité (docs/UX_2026-12.md § 24).
const DIMENSION = /\b(margin|padding|width|height|minWidth|maxWidth|minHeight|maxHeight|fontSize|gap|top|left|right|bottom|borderRadius|inset)[A-Za-z]*\s*:\s*-?[1-9][0-9.]*\s*[,}]/;

describe("tailles des styles", () => {
  it("aucune taille sans unité dans un attribut style", () => {
    const fautes: string[] = [];
    for (const dir of [new URL("./", import.meta.url), new URL("./screens/", import.meta.url)]) {
      for (const f of readdirSync(dir).filter((x) => x.endsWith(".tsx"))) {
        const src = readFileSync(new URL(f, dir), "utf8");
        for (const m of src.matchAll(/style=\{\{([^}]*)\}\}/g)) if (DIMENSION.test(m[1] + "}")) fautes.push(`${f} : ${m[0]}`);
      }
    }
    expect(fautes).toEqual([]);
  });
  it("la hauteur des graphiques porte son unité", () => {
    const src = readFileSync(new URL("./components.tsx", import.meta.url), "utf8");
    expect(src).toContain('<div class="chart" style={{ height: `${height}px` }}>');
  });
});
