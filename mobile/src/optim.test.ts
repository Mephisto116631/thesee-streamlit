import { describe, expect, it } from "vitest";
import { avecHorsIndice, capaciteSecteurs, codesSecteurs, frontiere, projeterSimplexePlafonne, rendementsAttendus, resoudre, sousUnivers, tangent, type Univers } from "./optim";
import fx from "./fixtures/univers-test.json";

const u = fx.univers as Univers;
const h = fx.hypotheses;

describe("projection", () => {
  it("respecte somme = 1 et plafond", () => {
    const w = projeterSimplexePlafonne(Float64Array.from([0.9, 0.5, -0.2, 0.1, 0.3, 0.05]), 0.25);
    expect(w.reduce((a, b) => a + b, 0)).toBeCloseTo(1, 9);
    expect(Math.max(...w)).toBeLessThanOrEqual(0.25 + 1e-12);
    expect(Math.min(...w)).toBeGreaterThanOrEqual(0);
  });
});

describe("optimisation", () => {
  it("variance minimale de 2 titres non corrélés : poids ∝ 1/variance", () => {
    const S = [Float64Array.from([0.04, 0]), Float64Array.from([0, 0.01])];
    const w = resoudre(S, Float64Array.from([0, 0]), 0, 1, 2000);
    expect(w[0]).toBeCloseTo(0.2, 3);
    expect(w[1]).toBeCloseTo(0.8, 3);
  });

  it("rendements attendus = mêmes formules que le serveur", () => {
    const mu = rendementsAttendus(u, h);
    expect(mu[0]).toBeCloseTo((1 - h.poidsHistorique) * (h.tauxSansRisque + u.beta[0] * h.primeRisque) + h.poidsHistorique * u.mu_hist[0], 12);
  });

  it("frontière identique à celle du serveur (même algorithme FISTA, forme factorielle)", () => {
    const f = frontiere(u, h);
    expect(f.length).toBeGreaterThanOrEqual(4);
    for (let i = 1; i < f.length; i++) expect(f[i].rendement).toBeGreaterThan(f[i - 1].rendement);
    for (const p of f) {
      expect(p.lignes.length).toBeLessThanOrEqual(h.nMaxLignes);
      expect(Math.max(...p.lignes.map((l) => l.poids))).toBeLessThanOrEqual(h.poidsMax + 1e-6);
      expect(p.lignes.reduce((a, l) => a + l.poids, 0)).toBeCloseTo(1, 6);
    }
    const srv = fx.serveur;
    // Extrémités : même risque minimal et même rendement maximal (±0,2 pt)
    expect(Math.abs(f[0].volatilite - srv[0].volatilite)).toBeLessThan(0.002);
    expect(Math.abs(f[f.length - 1].rendement - srv[srv.length - 1].rendement)).toBeLessThan(0.002);
    expect(tangent(f)).not.toBeNull();
  });

  it("change bien quand on change les hypothèses", () => {
    const prudent = frontiere(u, { ...h, primeRisque: 0.03 });
    const optimiste = frontiere(u, { ...h, primeRisque: 0.07 });
    expect(optimiste[optimiste.length - 1].rendement).toBeGreaterThan(prudent[prudent.length - 1].rendement);
    expect(frontiere(u, { ...h, poidsMax: 0.05, nMaxLignes: 12 })).toEqual([]); // 12 x 5 % < 100 % : impossible
  });
});

describe("volatilité prévue par l'IA", () => {
  it("garde les corrélations, remplace les volatilités", async () => {
    const { avecVolIA, volHistorique } = await import("./optim");
    const u = { symbols: ["A", "B"], mu_hist: [0.1, 0.1], beta: [1, 1], jours: 756,
      cov: [[0.04, 0.012], [0.012, 0.09]], vol_ia: [0.1, null] };
    const v = avecVolIA(u);
    expect(volHistorique(v)[0]).toBeCloseTo(0.1, 9);          // 20 % -> 10 % prévu
    expect(volHistorique(v)[1]).toBeCloseTo(0.3, 9);          // pas de prévision : historique
    const corr = (c: number[][]) => c[0][1] / Math.sqrt(c[0][0] * c[1][1]);
    expect(corr(v.cov!)).toBeCloseTo(corr(u.cov), 9);
  });
  it("choisit le plus rentable sous le plafond de volatilité", async () => {
    const { choisirPointRisque } = await import("./strategy");
    const f = [0.08, 0.12, 0.2].map((vol, i) => ({ rendement: 0.05 + i * 0.02, volatilite: vol, sharpe: null, lignes: [] }));
    expect(choisirPointRisque(f, 0.15)!.point.volatilite).toBe(0.12);
    const trop = choisirPointRisque(f, 0.05)!;
    expect(trop.atteignable).toBe(false);
    expect(trop.point.volatilite).toBe(0.08);
  });
});

describe("ajuster les titres", () => {
  it("exclut un titre et en impose un autre, avec le même optimiseur", async () => {
    const { sousUnivers, frontiere: f } = await import("./optim");
    const fs = await import("node:fs");
    const u = JSON.parse(fs.readFileSync(new URL("./fixtures/univers-test.json", import.meta.url), "utf8")).univers;
    const h = { tauxSansRisque: 0.0435, primeRisque: 0.05, poidsHistorique: 0.1, poidsMax: 0.2, nMaxLignes: 12, poidsMin: 0.03 };
    const base = f(u, h);
    const meilleur = base[base.length - 1].lignes[0].symbol;
    const sans = f(sousUnivers(u, [meilleur]), h);
    expect(sans.every((p) => p.lignes.every((l) => l.symbol !== meilleur))).toBe(true);
    const absent = u.symbols.find((s: string) => !base.some((p) => p.lignes.some((l) => l.symbol === s)));
    if (absent) {
      const avec = f(u, { ...h, imposes: [absent] });
      expect(avec.every((p) => p.lignes.some((l) => l.symbol === absent && l.poids >= 0.03 - 1e-6))).toBe(true);
    }
  });
});

describe("covariance factorielle (tout le S&P 500)", () => {
  const dense = (u: Univers): Univers => {
    const n = u.symbols.length;
    const cov = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => {
      let s = i === j ? u.idio![i] : 0;
      for (let k = 0; k < u.facteurs![i].length; k++) s += u.facteurs![i][k] * u.facteurs![j][k];
      return s;
    }));
    return { ...u, facteurs: undefined, idio: undefined, cov };
  };

  it("même frontière qu'avec la covariance dense reconstruite (ancien format)", () => {
    const a = frontiere(u, h), b = frontiere(dense(u), h);
    expect(a.length).toBe(b.length);
    a.forEach((p, i) => {
      expect(p.rendement).toBeCloseTo(b[i].rendement, 3);
      expect(p.volatilite).toBeCloseTo(b[i].volatilite, 3);
    });
  });

  it("volatilité IA : corrélations conservées en forme factorielle", async () => {
    const { avecVolIA, covariance, volHistorique } = await import("./optim");
    const v = avecVolIA({ ...u, vol_ia: u.symbols.map((_, i) => (i === 0 ? 0.5 : null)) });
    expect(volHistorique(v)[0]).toBeCloseTo(0.5, 9);
    expect(volHistorique(v)[1]).toBeCloseTo(volHistorique(u)[1], 9);
    const corr = (x: Univers) => covariance(x, 0, 1) / Math.sqrt(covariance(x, 0, 0) * covariance(x, 1, 1));
    expect(corr(v)).toBeCloseTo(corr(u), 9);
  });

  it("500 titres : frontière calculée en moins de 2 s", () => {
    // Univers synthétique : 3 facteurs de marché + risque propre, 20 colonnes comme le serveur
    let graine = 7;
    const alea = () => { graine = (graine * 16807) % 2147483647; return graine / 2147483647; };
    const n = 500, k = 20;
    const big: Univers = {
      symbols: Array.from({ length: n }, (_, i) => `S${i}`), jours: 756,
      mu_hist: Array.from({ length: n }, () => 0.05 + 0.15 * alea()),
      beta: Array.from({ length: n }, () => 0.5 + alea()),
      facteurs: Array.from({ length: n }, () => Array.from({ length: k }, (_, j) => (j < 3 ? 0.08 + 0.1 * alea() : 0.02 * (alea() - 0.5)))),
      idio: Array.from({ length: n }, () => 0.01 + 0.06 * alea()),
    };
    const t0 = performance.now();
    const f = frontiere(big, h);
    const ms = performance.now() - t0;
    expect(f.length).toBeGreaterThanOrEqual(4);
    for (const p of f) expect(p.lignes.length).toBeLessThanOrEqual(h.nMaxLignes);
    expect(ms).toBeLessThan(2000);
  });
});

describe("plafond par secteur (METHODE § 4.53)", () => {
  // Cas calculés par le serveur (portefeuille.projeter) : l'appli doit tomber sur les mêmes poids
  const cas: [number[], number[], number[] | null, number[]][] = [
    [[0.0802, 0.1248, 0.0389, -0.0536, 0.0118, -0.0687, 0.089, 0.281, 0.0062, -0.0131], [0, 0, 0, 0, 1, 1, 2, 3, 4, 5], null,
      [0.0989, 0.1435, 0.0576, 0.0, 0.10676, 0.02626, 0.18396, 0.2, 0.10116, 0.08186]],
    [[0.4535, 0.4335, 0.3958, 0.2404, 0.0756, 0.1843, -0.1216, 0.0114, -0.2052, -0.1134], [0, 0, 0, 0, 1, 1, 2, 3, 4, 5],
      [0.2, 0.15, 0, 0, 0, 0, 0, 0, 0, 0], [0.2, 0.15, 0.0, 0.0, 0.1, 0.2, 0.0709, 0.2, 0.0, 0.0791]],
    [[-0.1963, 0.0447, -0.1101, 0.1207, 0.1035, 0.052, -0.2975, -0.0008, 0.0727, 0.097], [0, 0, 0, 1, 1, 1, 2, 2, 3, 3], null,
      [0.0, 0.2, 0.04535, 0.1286333333, 0.1114333333, 0.0599333333, 0.0, 0.15465, 0.13785, 0.16215]],
  ];
  it.each(cas)("même projection que le serveur (%#)", (v, g, mn, attendu) => {
    const w = projeterSimplexePlafonne(Float64Array.from(v), 0.2, mn ? Float64Array.from(mn) : undefined, g, 0.3);
    attendu.forEach((x, i) => expect(w[i]).toBeCloseTo(x, 8));
  });

  it("sans groupes, projection inchangée ; plafonds impossibles ignorés", () => {
    const v = Float64Array.from([0.3, 0.2, 0.1, 0.0, 0.0, 0.0]);
    const libre = projeterSimplexePlafonne(v, 0.2);
    expect([...projeterSimplexePlafonne(v, 0.2, undefined, [0, 0, 0, 1, 1, 1], 0.3)]).toEqual([...libre]);   // 2 secteurs : 60 % au plus
  });

  it("codes : un secteur inconnu forme un groupe à lui seul", () => {
    const c = codesSecteurs(["Tech", "Tech", null, null, "Santé"]);
    expect(c[0]).toBe(c[1]);
    expect(new Set([c[0], c[2], c[3], c[4]]).size).toBe(4);
    expect(capaciteSecteurs(c, 0.2, 0.3)).toBeCloseTo(0.3 + 0.2 + 0.2 + 0.2, 12);
  });

  // Univers simulé : les 12 premiers titres (« Tech ») promettent le plus ; sans plafond, ils dominent
  const n = 40;
  const uS: Univers = {
    symbols: Array.from({ length: n }, (_, i) => `T${i}`),
    mu_hist: Array.from({ length: n }, (_, i) => (i < 12 ? 0.25 : 0.06)),
    beta: Array.from({ length: n }, (_, i) => 0.8 + (i % 5) * 0.1),
    jours: 756,
    facteurs: Array.from({ length: n }, (_, i) => [0.12 + (i % 5) * 0.01, ((i * 7) % 11) * 0.004 - 0.02]),
    idio: Array.from({ length: n }, (_, i) => 0.02 + (i % 7) * 0.003),
    secteurs: Array.from({ length: n }, (_, i) => (i < 12 ? "Tech" : `S${i % 7}`)),
  };
  const hS = { ...h, poidsHistorique: 0.6, poidsMax: 0.2, nMaxLignes: 12, poidsMin: 0.03 };
  const parSecteur = (lignes: { symbol: string; poids: number }[]) => {
    const s = new Map<string, number>();
    for (const l of lignes) { const k = uS.secteurs![uS.symbols.indexOf(l.symbol)]!; s.set(k, (s.get(k) ?? 0) + l.poids); }
    return Math.max(...s.values());
  };

  it("sans plafond demandé, rien ne change (la révision en vigueur ne le porte pas)", () => {
    const f = frontiere(uS, hS);
    expect(f.some((p) => parSecteur(p.lignes) > 0.3 + 1e-6)).toBe(true);
    expect(frontiere(uS, { ...hS, plafondSecteur: null })).toEqual(f);
  });

  it("avec plafond : chaque point de la frontière tient 30 % par secteur, 12 lignes et 20 % par ligne", () => {
    const f = frontiere(uS, { ...hS, plafondSecteur: 0.3 });
    expect(f.length).toBeGreaterThan(0);
    for (const p of f) {
      expect(parSecteur(p.lignes)).toBeLessThanOrEqual(0.3 + 1e-6);
      expect(p.lignes.length).toBeLessThanOrEqual(12);
      expect(Math.max(...p.lignes.map((l) => l.poids))).toBeLessThanOrEqual(0.2 + 1e-6);
    }
  });

  it("titres inclus au-delà de 30 % dans un secteur : le plafond de ce secteur monte à leur total (lignes en plus si besoin)", () => {
    const imposes = ["T0", "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10"];   // 11 × 3 % = 33 % au moins
    const f = frontiere(uS, { ...hS, plafondSecteur: 0.3, imposes });
    expect(f.length).toBeGreaterThan(0);
    for (const p of f) {
      for (const s of imposes) expect(p.lignes.find((l) => l.symbol === s)?.poids ?? 0).toBeGreaterThanOrEqual(0.03 - 1e-6);
      expect(parSecteur(p.lignes)).toBeLessThanOrEqual(0.33 + 1e-6);
    }
  });

  it("sousUnivers et avecHorsIndice gardent les secteurs alignés sur les titres", () => {
    const s = sousUnivers(uS, ["T0", "T15"]);
    expect(s.secteurs).toHaveLength(s.symbols.length);
    expect(s.secteurs![s.symbols.indexOf("T1")]).toBe("Tech");
    const avec = avecHorsIndice({ ...uS, hors_sp500: { symbols: ["X"], mu_hist: [0.1], beta: [1], facteurs: [[0.1, 0]], idio: [0.02] } });
    expect(avec!.secteurs).toHaveLength(n + 1);
    expect(avec!.secteurs![n]).toBeNull();
  });
});

describe("une société, une seule ligne (METHODE § 4.56)", () => {
  it("retire GOOG quand GOOGL est là, sauf si elle est incluse ou si GOOGL est exclue", async () => {
    const { secondairesNonImposees, sousUnivers, frontiere: f } = await import("./optim");
    const fs = await import("node:fs");
    const u0 = JSON.parse(fs.readFileSync(new URL("./fixtures/univers-test.json", import.meta.url), "utf8")).univers;
    // deux titres de l'univers de test renommés en GOOGL et GOOG
    const u = { ...u0, symbols: u0.symbols.map((s: string, i: number) => (i === 0 ? "GOOGL" : i === 1 ? "GOOG" : s)) };
    expect(secondairesNonImposees(u, [])).toEqual(["GOOG"]);
    expect(secondairesNonImposees(u, ["GOOG"])).toEqual([]);
    expect(secondairesNonImposees(u, [], ["GOOGL"])).toEqual([]);
    expect(secondairesNonImposees({ ...u, symbols: u.symbols.filter((s: string) => s !== "GOOGL") }, [])).toEqual([]);
    const h = { tauxSansRisque: 0.0435, primeRisque: 0.05, poidsHistorique: 0.1, poidsMax: 0.2, nMaxLignes: 12, poidsMin: 0.03 };
    const pts = f(sousUnivers(u, secondairesNonImposees(u, [])), h);
    expect(pts.length).toBeGreaterThan(0);
    expect(pts.every((p) => p.lignes.every((l) => l.symbol !== "GOOG"))).toBe(true);
  });
});
