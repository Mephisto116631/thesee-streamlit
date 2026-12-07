import { beforeEach, describe, expect, it, vi } from "vitest";

// Portefeuille « Europe · PEA » (docs/METHODE.md § 4.40) : le bouton USA | Europe change les données lues, la devise,
// le taux sans risque et l'objectif ; les réglages des États-Unis et leurs clés restent ceux d'avant.
const stock = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => stock.get(k) ?? null,
  setItem: (k: string, v: string) => { stock.set(k, v); },
  removeItem: (k: string) => { stock.delete(k); },
});
vi.stubGlobal("window", { dispatchEvent: () => true, addEventListener: () => {}, removeEventListener: () => {} });
vi.stubGlobal("CustomEvent", class { constructor(public type: string) {} });

const M = await import("./marche");
const S = await import("./settings");
const F = await import("./format");

describe("marché choisi", () => {
  beforeEach(() => stock.clear());

  it("États-Unis par défaut, clés d'avant inchangées", () => {
    expect(M.lireMarche()).toBe("us");
    expect(M.cleMarche("thesee:objectif:v1")).toBe("thesee:objectif:v1");
    expect(M.infoMarche().id).toBe(1);
    expect(M.infoMarche().suffixe).toBe("");
    expect(M.infoMarche().compte).toBe("cto");
  });

  it("Europe : tables _eu, ligne 2, compte PEA, clés à part", () => {
    M.choisirMarche("eu");
    expect(M.lireMarche()).toBe("eu");
    expect(M.infoMarche().suffixe).toBe("_eu");
    expect(M.infoMarche().id).toBe(2);
    expect(M.infoMarche().compte).toBe("pea");
    expect(M.cleMarche("thesee:objectif:v1")).toBe("thesee:objectif:v1:eu");
    M.choisirMarche("us");
    expect(M.lireMarche()).toBe("us");
  });

  it("conversion en euros : EUR/USD aux États-Unis, 1 en Europe (aucun change)", () => {
    expect(M.tauxConversion(1.1, "us")).toBe(1.1);
    expect(M.tauxConversion(null, "us")).toBe(M.EURUSD_SECOURS);
    expect(M.tauxConversion(1.1, "eu")).toBe(1);
    expect(M.tauxConversion(null, "eu")).toBe(1);
  });

  it("prix affichés dans la devise du marché", () => {
    expect(F.prix(12.5)).toMatch(/\$$/);
    M.choisirMarche("eu");
    expect(F.prix(12.5)).toMatch(/€$/);
  });
});

describe("réglages par marché", () => {
  beforeEach(() => stock.clear());

  it("Europe : pas de frais de change, sans toucher au réglage des États-Unis", () => {
    S.ecrireParametres({ fraisChange: 0.005 });
    M.choisirMarche("eu");
    expect(S.lireParametres().fraisChange).toBe(0);
    expect(S.nbModifies(S.lireParametres())).toBe(0);          // pas compté comme une modification
    S.ecrireParametres({ fraisOrdre: 1 });                       // un réglage modifié en Europe…
    M.choisirMarche("us");
    expect(S.lireParametres().fraisChange).toBe(0.005);         // …ne remet pas le change américain à 0
    expect(S.lireParametres().fraisOrdre).toBe(1);              // les autres réglages sont communs
  });

  it("taux sans risque par marché : €STR publié pour l'Europe, repli 2 % ; celui des États-Unis inchangé", () => {
    S.definirTauxMarche(0.0372, "2026-11-21", "us");
    M.choisirMarche("eu");
    expect(S.lireParametres().tauxSansRisque).toBe(0.02);       // pas encore de taux européen publié
    S.definirTauxMarche(0.0245, "2026-12-03", "eu");
    expect(S.lireParametres().tauxSansRisque).toBe(0.0245);
    M.choisirMarche("us");
    expect(S.lireParametres().tauxSansRisque).toBe(0.0372);
    expect(S.lireTauxMarche("eu")?.taux).toBe(0.0245);
  });
});

describe("repère de risque et filtre d'indice (METHODE § 4.48, UX § 18)", () => {
  beforeEach(() => stock.clear());

  it("États-Unis : S&P 500 à 18 %, jamais remplacé", () => {
    M.definirRepere(0.21, "2008-01-02", "us");
    expect(M.repereMarche("us")).toEqual({ vol: 0.18, nom: "S&P 500", depuis: null });
  });

  it("Europe : la valeur publiée, sinon l'ancien repère ; valeur aberrante ignorée", () => {
    expect(M.repereMarche("eu").vol).toBe(0.18);
    M.definirRepere(0.03, null, "eu");
    expect(M.repereMarche("eu").nom).toBe("S&P 500");
    M.definirRepere(0.205, "2008-01-02", "eu");
    expect(M.repereMarche("eu")).toEqual({ vol: 0.205, nom: "indice zone euro", depuis: "2008-01-02" });
    expect(M.repereMarche("us").vol).toBe(0.18);
  });

  it("un titre de deux indices figure dans chacun ; pays en Europe", () => {
    expect(M.indicesDe("CAC 40 · DAX")).toEqual(["CAC 40", "DAX"]);
    expect(M.indicesDe(null)).toEqual([]);
    expect(M.libelleIndice("DAX")).toBe("DAX (Allemagne)");
    expect(M.libelleIndice("S&P 500")).toBe("S&P 500");
  });
});

// Volatilité prévue en Europe (docs/METHODE.md § 4.49) : période de test lue dans l'essai, mention « survivants » en Europe seulement
describe("fiabilité de la prévision selon le marché", async () => {
  const Fi = await import("./fiabilite");
  beforeEach(() => stock.clear());

  it("période de test : de la première date de test à la date de l'essai", () => {
    expect(Fi.periodeTest({ debut: "2015-02-11", date: "2026-12-06T15:02:23Z" })).toBe("2015-2026");
    expect(Fi.periodeTest({ debut: null, date: "2026-12-06" })).toBeNull();
    expect(Fi.lireFiabilite({ verdict: "probant", debut: "2012-10-16", cree_le: "2026-12-02" } as any, null).debut).toBe("2012-10-16");
  });

  it("mention « survivants seulement » en Europe, rien aux États-Unis", () => {
    expect(Fi.mentionSurvivants()).toBeNull();
    M.choisirMarche("eu");
    expect(Fi.mentionSurvivants()).toMatch(/survivants seulement/);
  });

  it("cache de la fiabilité propre à chaque marché", () => {
    expect(M.cleMarche("fiabilite-vol", "us")).toBe("fiabilite-vol");
    expect(M.cleMarche("fiabilite-vol", "eu")).not.toBe("fiabilite-vol");
  });
});

// Résultats du laboratoire par marché (METHODE § 44) : essais « …_eu » en Europe, les autres aux États-Unis
describe("essais du marché affiché", async () => {
  const A = await import("./api");
  const lignes = [{ nom: "examen_hybride" }, { nom: "examen_hybride_eu" }, { nom: "risque_volatilite_eu" }, { nom: "examen_audit_biais" },
    { nom: "examen_europeu" }];   // un nom qui finit par « eu » sans le suffixe reste américain
  beforeEach(() => stock.clear());

  it("États-Unis : jamais un essai européen", () => {
    expect(A.duMarche(lignes, "us").map((l) => l.nom)).toEqual(["examen_hybride", "examen_audit_biais", "examen_europeu"]);
  });

  it("Europe : seulement les essais européens, nommés comme aux États-Unis une fois le suffixe retiré", () => {
    M.choisirMarche("eu");
    expect(A.duMarche(lignes).map((l) => A.sansSuffixe(l.nom))).toEqual(["examen_hybride", "risque_volatilite"]);
    expect(A.sansSuffixe("examen_europeu")).toBe("examen_europeu");
  });

  it("cache des essais propre à chaque marché", () => {
    expect(M.cleMarche("examen", "eu")).not.toBe(M.cleMarche("examen", "us"));
    expect(M.cleMarche("experiences", "eu")).not.toBe(M.cleMarche("experiences", "us"));
  });
});

describe("reperesRatios (UX § 23)", () => {
  it("repères de l'indice dans les mêmes hypothèses", () => {
    const r = M.reperesRatios(0.042, 0.05, 0.18);
    expect(r.sharpe).toBeCloseTo(0.05 / 0.18, 12);
    expect(r.parRisque).toBeCloseTo(0.092 / 0.18, 12);
  });
  it("la couleur ne dépend plus du niveau des taux : les deux portefeuilles du 07/12 battent leur indice", () => {
    // États-Unis : Sharpe 0,39 avec un taux de 4,2 % ; Europe : 0,59 avec 2 % (risque de l'indice européen ≈ 20 %)
    expect(0.39).toBeGreaterThanOrEqual(M.reperesRatios(0.042, 0.05, 0.18).sharpe);
    expect(0.59).toBeGreaterThanOrEqual(M.reperesRatios(0.02, 0.05, 0.2).sharpe);
  });
  it("risque d'indice inconnu : jamais vert", () => {
    expect(M.reperesRatios(0.02, 0.05, 0).sharpe).toBe(Infinity);
  });
});
