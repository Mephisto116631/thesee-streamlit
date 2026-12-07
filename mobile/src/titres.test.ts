import { describe, expect, it } from "vitest";
import { chercherTitres, etatTitre, filtrerTrier, motRisque, normaliser, RAISON_DETRESSE, RAISON_HISTORIQUE, raisonHorsCalcul, reglerTitre, secteursDe, type TitreListe, zonesZScore } from "./titres";

// Chercher, parcourir, inclure ou exclure un titre depuis « Ce que j'achète » (docs/UX_2026-12.md § 13)
const T = (symbol: string, nom: string, secteur: string | null, risque: number | null, chg1a: number | null, dansCalcul = true): TitreListe =>
  ({ symbol, nom, secteur, risque, chg1a, dansCalcul });
const LISTE = [
  T("NVDA", "NVIDIA Corporation", "Information Technology", 0.52, 0.8),
  T("AAPL", "Apple Inc.", "Information Technology", 0.27, 0.1),
  T("KO", "Coca-Cola Company", "Consumer Staples", 0.15, 0.05),
  T("MC.PA", "LVMH Moët Hennessy", "Consumer Discretionary", 0.3, -0.12),
  T("SGO.PA", "Compagnie de Saint-Gobain", "Industrials", null, null),
  T("NEW", "Nouvelle Société", "Industrials", 0.4, null, false),
];

describe("recherche", () => {
  it("par symbole ou par nom, sans tenir compte des accents ni de la casse", () => {
    expect(chercherTitres("nvidia", LISTE).map((t) => t.symbol)).toEqual(["NVDA"]);
    expect(chercherTitres("kO", LISTE)[0].symbol).toBe("KO");
    expect(chercherTitres("moet", LISTE).map((t) => t.symbol)).toEqual(["MC.PA"]);
    expect(chercherTitres("societe", LISTE).map((t) => t.symbol)).toEqual(["NEW"]);
    expect(normaliser(" Société ")).toBe("SOCIETE");
  });

  it("symbole exact d'abord (avec ou sans suffixe de place), puis début de symbole, puis nom", () => {
    expect(chercherTitres("MC", LISTE)[0].symbol).toBe("MC.PA");
    // « CO » : aucun symbole ne commence par CO ; trois noms ont un mot qui commence par CO (Coca-Cola, NVIDIA Corporation, Compagnie)
    expect(chercherTitres("co", LISTE).map((t) => t.symbol)).toEqual(["KO", "NVDA", "SGO.PA"]);
    expect(chercherTitres("", LISTE)).toEqual([]);
    expect(chercherTitres("A", LISTE, 2)).toHaveLength(2);
  });
});

describe("parcourir", () => {
  it("filtre un secteur, trie par risque (inconnus à la fin) ou par variation sur un an", () => {
    expect(filtrerTrier(LISTE, "Information Technology", "risque").map((t) => t.symbol)).toEqual(["AAPL", "NVDA"]);
    expect(filtrerTrier(LISTE, null, "risque").map((t) => t.symbol).at(-1)).toBe("SGO.PA");
    expect(filtrerTrier(LISTE, null, "an").map((t) => t.symbol).slice(0, 2)).toEqual(["NVDA", "AAPL"]);
    expect(filtrerTrier(LISTE, null, "nom")[0].symbol).toBe("AAPL");
    expect(LISTE[0].symbol).toBe("NVDA");                          // la liste d'origine n'est pas modifiée
  });

  it("secteurs distincts triés", () => {
    expect(secteursDe(LISTE)).toEqual(["Consumer Discretionary", "Consumer Staples", "Industrials", "Information Technology"]);
  });
});

describe("inclure, exclure, auto", () => {
  it("garde les clés d'avant (imposes, exclus) ; un titre n'est jamais inclus et exclu à la fois", () => {
    let e = { exclus: [] as string[], imposes: [] as string[] };
    e = reglerTitre(e, "NVDA", "inclus");
    expect(e).toEqual({ exclus: [], imposes: ["NVDA"] });
    expect(etatTitre("NVDA", e)).toBe("inclus");
    e = reglerTitre(e, "NVDA", "exclu");
    expect(e).toEqual({ exclus: ["NVDA"], imposes: [] });
    e = reglerTitre(e, "KO", "exclu");
    e = reglerTitre(e, "NVDA", "auto");
    expect(e).toEqual({ exclus: ["KO"], imposes: [] });
    expect(etatTitre("NVDA", e)).toBe("auto");
    expect(etatTitre("KO", e)).toBe("exclu");
  });
});

describe("titre hors du calcul", () => {
  it("filtre de détresse suspendu (METHODE § 4.52) : jamais « écarté pour son Z-Score »", () => {
    expect(raisonHorsCalcul(0.6, "Industrials")).toBe(RAISON_HISTORIQUE);
  });
  it("filtre actif : Z-Score bas hors finance (METHODE § 4.42), sinon historique trop court", () => {
    expect(raisonHorsCalcul(0.6, "Industrials", true)).toBe(RAISON_DETRESSE);
    expect(raisonHorsCalcul(0.6, "Financials", true)).toBe(RAISON_HISTORIQUE);   // Z-Score non adapté aux banques
    expect(raisonHorsCalcul(null, "Industrials", true)).toBe(RAISON_HISTORIQUE);
    expect(raisonHorsCalcul(2.5, "Industrials", true)).toBe(RAISON_HISTORIQUE);
  });
  it("zones du Z-Score : fragiles d'abord, titres sans score ignorés", () => {
    const z = zonesZScore([{ z_score: 3.5 }, { z_score: null }, { z_score: 1.2 }, { z_score: 2.0 }, { z_score: 2.99 }]);
    expect([z.detresse, z.grise, z.sain]).toEqual([1, 2, 1]);
    expect(z.tries.map((s) => s.z_score)).toEqual([1.2, 2.0, 2.99, 3.5]);
  });
});

describe("mot sur le risque d'un titre (METHODE § 4.48)", () => {
  it("États-Unis inchangé : seuils 14,4 % et 22,5 %", () => {
    expect(motRisque(0.14)).toBe("calme");
    expect(motRisque(0.145)).toBe("comme le marché");
    expect(motRisque(0.225)).toBe("comme le marché");
    expect(motRisque(0.23)).toBe("agité");
  });
  it("Europe : à l'échelle du repère (0,8 et 1,25 fois)", () => {
    expect(motRisque(0.16, 0.21)).toBe("calme");             // sous 16,8 %
    expect(motRisque(0.26, 0.21)).toBe("comme le marché");   // jusqu'à 26,25 %
    expect(motRisque(0.40, 0.21)).toBe("très agité");        // niveaux fixes au-delà
  });
});
