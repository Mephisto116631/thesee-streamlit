import { describe, expect, it } from "vitest";
import { choisirPoint, datesTranches, normCdf, planAchat, projection, REGLAGES_DEFAUT } from "./strategy";

const F = [0.06, 0.08, 0.1, 0.12].map((r, i) => ({ cible: r, rendement: r, volatilite: 0.12 + i * 0.03, sharpe: null,
  lignes: [{ symbol: "A", poids: 0.5 }, { symbol: "B", poids: 0.5 }] }));

describe("objectif", () => {
  it("prend le portefeuille le moins risqué qui atteint la cible", () => {
    const c = choisirPoint(F, 0.07)!;
    expect(c.point.rendement).toBe(0.08);
    expect(c.atteignable).toBe(true);
  });
  it("signale une cible hors d'atteinte", () => {
    const c = choisirPoint(F, 0.2)!;
    expect(c.atteignable).toBe(false);
    expect(c.point.rendement).toBe(0.12);
  });
});

describe("projection", () => {
  it("loi normale", () => {
    expect(normCdf(0)).toBeCloseTo(0.5, 6);
    expect(normCdf(1.645)).toBeCloseTo(0.95, 3);
  });
  it("le temps réduit la probabilité de perte", () => {
    const court = projection(200, 0.08, 0.18, 1 / 12, 0.08);
    const long = projection(200, 0.08, 0.18, 5, 0.08);
    expect(long.probPerte).toBeLessThan(court.probPerte);
    expect(long.bas).toBeLessThan(long.median);
    expect(long.median).toBeLessThan(long.haut);
  });
});

describe("plan d'achat", () => {
  const prix = { A: 100, B: 50 };
  it("fractions : tout le capital est investi (hors frais)", () => {
    const p = planAchat(200, F[0].lignes, prix, 1, REGLAGES_DEFAUT);
    expect(p.tranches).toHaveLength(1);
    expect(p.tranches[0].ordres[0].quantite).toBeCloseTo(0.9975, 3); // 100 € - 0,25 % change, à 100 $
    expect(p.nonInvesti).toBeLessThan(0.01);
  });
  it("actions entières : reliquat non investi et ligne trop chère signalée", () => {
    const p = planAchat(200, F[0].lignes, { A: 150, B: 50 }, 1, { ...REGLAGES_DEFAUT, fractions: false, fraisChange: 0 });
    expect(p.lignesNonAchetees).toEqual(["A"]);
    expect(p.tranches[0].ordres[1].quantite).toBe(2);
    expect(p.nonInvesti).toBeCloseTo(100);
  });
  it("actions entières : le reliquat achète des actions des lignes encore en retard (UX § 42)", () => {
    const L = [{ symbol: "A", poids: 1 / 3 }, { symbol: "B", poids: 1 / 3 }, { symbol: "C", poids: 1 / 3 }];
    const p = planAchat(100, L, { A: 25, B: 25, C: 25 }, 1, { ...REGLAGES_DEFAUT, fractions: false, fraisChange: 0 });
    // 33,33 € par ligne : 1 action chacune (75 €), puis le reste (25 €) en achète une de plus
    expect(p.tranches[0].ordres.map((o) => o.quantite).sort()).toEqual([1, 1, 2]);
    expect(p.nonInvesti).toBeCloseTo(0);
    // Une ligne plus chère que le reste n'est pas achetée en plus ; une ligne déjà à sa cible non plus
    const q = planAchat(200, F[0].lignes, { A: 150, B: 50 }, 1, { ...REGLAGES_DEFAUT, fractions: false, fraisChange: 0 });
    expect(q.tranches[0].ordres.map((o) => o.quantite)).toEqual([0, 2]);
  });
  it("achat progressif : frais multipliés par le nombre d'ordres", () => {
    const p = planAchat(200, F[0].lignes, prix, 1, { ...REGLAGES_DEFAUT, fraisOrdre: 1, tranches: 4 });
    expect(p.nbOrdres).toBe(8);
    expect(p.fraisOrdres).toBe(8);
  });
  it("calendrier : jamais un week-end", () => {
    for (const d of datesTranches(8, "semaine", new Date("2026-11-21"))) expect([0, 6]).not.toContain(d.getDay());
  });
});

import { zConfiance } from "./strategy";
describe("niveau de confiance", () => {
  it("quantiles classiques de la loi normale", () => {
    expect(zConfiance(0.9)).toBeCloseTo(1.6449, 3);
    expect(zConfiance(0.95)).toBeCloseTo(1.96, 3);
    expect(zConfiance(0.8)).toBeCloseTo(1.2816, 3);
  });
});

describe("indices en %", () => {
  it("formate corrélations, spreads et rendement / risque", async () => {
    const { corr, pb, ratioPct } = await import("./format");
    expect(corr(0.077)).toBe("7,7 %");
    expect(corr(-0.45, 0)).toBe("-45 %");
    expect(pb(305)).toBe("3,05 %");
    expect(ratioPct(0.06, 0.105)).toBe("0,57 %");             // rentabilité pour 1 % de risque
    expect(corr(null)).toBe("—");
  });
});

describe("projection à queues épaisses (règle 5)", () => {
  it("Student à 5 degrés : CDF exacte et fourchette plus large que la normale", async () => {
    const { studentCdf5, zStudent5, zConfiance, projection } = await import("./strategy");
    expect(studentCdf5(0)).toBeCloseTo(0.5, 12);
    expect(zStudent5(0.9)).toBeCloseTo(2.015, 3);                 // table de Student : t(0,95 ; 5) = 2,015
    expect(zStudent5(0.95)).toBeCloseTo(2.571, 3);
    expect(zStudent5(0.9)).toBeGreaterThan(zConfiance(0.9));
    const n = projection(1000, 0.08, 0.18, 1, 0.08, 0.9, "normale");
    const t = projection(1000, 0.08, 0.18, 1, 0.08, 0.9, "student5");
    expect(t.bas).toBeLessThan(n.bas);
    expect(t.haut).toBeGreaterThan(n.haut);
    expect(t.median).toBeCloseTo(n.median, 9);
  });
});

describe("infobulles", () => {
  it("restent dans l'écran, sous le bouton ou au-dessus s'il est bas", async () => {
    const { positionBulle } = await import("./components");
    const bord = positionBulle({ left: 340, right: 358, top: 100, bottom: 118 }, 360, 800);
    expect(bord.left + bord.width).toBeLessThanOrEqual(360 - 12);
    expect(bord.left).toBeGreaterThanOrEqual(12);
    expect(bord.top).toBe(124);
    const gauche = positionBulle({ left: 2, right: 20, top: 100, bottom: 118 }, 360, 800);
    expect(gauche.left).toBe(12);
    const bas = positionBulle({ left: 100, right: 118, top: 700, bottom: 718 }, 360, 800);
    expect(bas.bottom).toBe(106);
    expect(bas.top).toBeUndefined();
  });
});

describe("marge de sécurité par source et par limite", () => {
  it("prend la source choisie et la limite la plus proche", async () => {
    const { choisirMarge } = await import("./strategy");
    const diag = { marge: 0.89, marges_par_source: {
      hist_3a: { "25": { marge_actuelle: 0.95, part_respectee_avec_marge: 0.8 }, "28": { marge_actuelle: 0.97, part_respectee_avec_marge: 0.85 } },
      hybride: { "25": { marge_actuelle: 0.9, part_respectee_avec_marge: 0.75 } } } };
    const h = choisirMarge(diag, "hist_3a", 0.26);
    expect([h.m, h.part, h.limiteTestee, h.exacte]).toEqual([0.95, 0.8, 0.25, true]);
    const ia = choisirMarge(diag, "hybride", 0.26);
    expect([ia.m, ia.part]).toEqual([0.9, 0.75]);
  });
  it("ancien format : pas de part annoncée pour une limite lointaine", async () => {
    const { choisirMarge } = await import("./strategy");
    const ancien = { marge: 0.89, marges: { "18": { marge_actuelle: 0.85, part_respectee_avec_marge: 0.62 } } };
    const r = choisirMarge(ancien, "hist_3a", 0.26);
    expect(r.part).toBeUndefined();
    expect(r.m).toBe(0.89);
    expect(choisirMarge(ancien, "hist_3a", 0.18).part).toBe(0.62);
  });
  it("sans données : marge 1", async () => {
    const { choisirMarge } = await import("./strategy");
    expect(choisirMarge(undefined, "hist_3a", 0.15).m).toBe(1);
  });
  it("UX § 47 : dit quand l'autre source a tenu la limite au moins 10 points plus souvent", async () => {
    const { autreSourceTientMieux } = await import("./strategy");
    const diag = { marges_par_source: {
      hist_3a: { "12": { marge_actuelle: 0.86, part_respectee_avec_marge: 0.59 }, "25": { marge_actuelle: 0.97, part_respectee_avec_marge: 0.70 } },
      hybride: { "12": { marge_actuelle: 0.89, part_respectee_avec_marge: 0.22 }, "25": { marge_actuelle: 0.8, part_respectee_avec_marge: 0.73 } } } };
    expect(autreSourceTientMieux(diag, "hybride", 0.12)).toEqual({ source: "hist_3a", part: 0.59, limiteTestee: 0.12 });
    expect(autreSourceTientMieux(diag, "hist_3a", 0.12)).toBeNull();          // la source choisie tient déjà mieux
    expect(autreSourceTientMieux(diag, "hist_3a", 0.25)).toBeNull();          // 3 points d'écart seulement
    expect(autreSourceTientMieux({ marge: 0.9, marges: { "12": { part_respectee_avec_marge: 0.5 } } }, "hybride", 0.12)).toBeNull();
    expect(autreSourceTientMieux(undefined, "hybride", 0.12)).toBeNull();
  });
});

describe("seuil de rentabilité", () => {
  it("couvre l'achat et la revente", async () => {
    const { seuilRentabilite } = await import("./strategy");
    // 1 000 €, 10 ordres à 1 € à l'achat (10 €), pas de change : il faut (1 000 + 10) / 990 − 1 ≈ 2,02 %
    const s = seuilRentabilite(1000, 10, 10, 1, 0, 0.08);
    expect(s.hausse).toBeCloseTo(1010 / 990 - 1, 12);
    expect(s.fraisTotal).toBe(20);
    expect(s.mois!).toBeCloseTo((12 * Math.log(1010 / 990)) / Math.log(1.08), 9);
  });
  it("petit capital : seuil élevé", async () => {
    const { seuilRentabilite } = await import("./strategy");
    expect(seuilRentabilite(200, 12, 12, 1, 0, 0.1).hausse).toBeGreaterThan(0.12);
  });
  it("rentabilité nulle : pas de durée", async () => {
    const { seuilRentabilite } = await import("./strategy");
    expect(seuilRentabilite(1000, 5, 5, 1, 0, 0).mois).toBeNull();
  });
});

import { sharpe } from "./format";
describe("ratio de Sharpe", () => {
  it("retire le taux sans risque avant de diviser par le risque", () => {
    expect(sharpe(0.136, 0.15, 0.037)).toBeCloseTo(0.66, 2);     // exemple de l'appli
    expect(sharpe(0.0435 + 0.05, 0.18, 0.0435)).toBeCloseTo(0.278, 3);   // S&P 500 dans les hypothèses (bêta 1)
    expect(sharpe(0.03, 0.1, 0.04)).toBeLessThan(0);              // moins bien qu'un placement sans risque
  });
});

import { melangePoche } from "./strategy";
describe("poche sans risque (METHODE § 4.34)", () => {
  const actions = { volatilite: 0.11, rendement: 0.08 };
  it("rien ne change si la limite est atteignable en actions", () => {
    expect(melangePoche(actions, 0.12, true, 0.02)).toEqual({ partActions: 1, volatilite: 0.11, rendement: 0.08 });
  });
  it("sous le plus calme : part en actions = risque visé / risque des actions, la poche ne bouge pas", () => {
    const m = melangePoche(actions, 0.066, true, 0.02);
    expect(m.partActions).toBeCloseTo(0.6, 6);
    expect(m.volatilite).toBeCloseTo(0.066, 6);
    expect(m.rendement).toBeCloseTo(0.6 * 0.08 + 0.4 * 0.02, 6);
  });
  it("désactivée : 100 % actions", () => {
    expect(melangePoche(actions, 0.05, false, 0.02).partActions).toBe(1);
  });
});
