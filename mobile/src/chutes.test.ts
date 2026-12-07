import { describe, expect, it } from "vitest";
import { celluleRetour, celluleReprise, celluleReprise21, etiquettePatterns, lireCle, phrasePattern, resumePatterns, textePatterns } from "./chutes";

const sansNb = (t: string) => t.replace(/ /g, " ");
const bloc = (r5: number, r21: number, retour: number, normal: number, n = 500) =>
  ({ toutes: { n, "5": { brut_moyen: r5 }, "21": { brut_moyen: r21, brut_median: r21 / 2, retour, chance_normale: normal } } });

describe("patterns après une chute (§ 4.60)", () => {
  it("lit une clé de pattern", () => {
    expect(lireCle("chute10_1j_propre_5j")).toEqual({ x: 10, n: 1, nature: "propre", h: 5 });
    expect(lireCle("autre")).toBeNull();
  });
  it("écrit un pattern confirmé en clair", () => {
    expect(sansNb(phrasePattern("chute10_1j_propre_5j", "rebond", 0.012)))
      .toBe("après une chute de 10 % en 1 séance propre à l'action : rebond de +1,2 % sur 5 séances, au-delà du marché");
    expect(sansNb(phrasePattern("chute5_10j_marche_21j", "poursuite", -0.008)))
      .toBe("après une chute de 5 % en 10 séances de tout le marché : baisse qui continue de −0,8 % sur 21 séances, au-delà du marché");
  });
  it("résume sans pattern confirmé, avec le tableau et la phrase sur le marché", () => {
    const d = {
      decision: { confirmes: [], candidats: { chute5_1j_propre_5j: "rebond" } },
      reprises: { chute10_1j_propre: bloc(0.008, 0.015, 0.38, 0.30), chute5_5j_propre: bloc(0.004, 0.011, 0.45, 0.41) },
      indice: { chute10_5j: { n_episodes: 7, "21": { moyen: 0.031 } } },
    };
    const r = resumePatterns(d);
    expect(etiquettePatterns(r)).toBe("aucun");
    expect(r.lignes).toHaveLength(6);
    expect(sansNb(r.lignes[1].label)).toBe("≥ 10 % en 1 séance");
    expect(sansNb(celluleReprise(r.lignes[1].r5))).toBe("+0,8 %");
    expect(sansNb(celluleRetour(r.lignes[1]))).toBe("38 % (30 %)");
    expect(sansNb(celluleReprise21(r.lignes[1]))).toBe("+1,5 % (+0,8 %)");
    expect(sansNb(celluleRetour(r.lignes[0]))).toBe("— (—)");
    const t = sansNb(textePatterns(r));
    expect(t).toContain("aucun pattern confirmé (1 repéré avant 2016, pas reproduit ensuite ou plus petit que les frais)");
    expect(t).toContain("le S&P 500 a fait en moyenne +3,1 % dans les 21 séances suivantes (7 épisodes depuis 2006)");
  });
  it("compte les patterns confirmés", () => {
    const d = { decision: { confirmes: ["chute10_1j_propre_5j", "chute15_1j_propre_5j"], candidats: { chute10_1j_propre_5j: "rebond", chute15_1j_propre_5j: "rebond" } },
      confirmation: { chute10_1j_propre_5j: { ecart_mensuel: 0.01 }, chute15_1j_propre_5j: { ecart_mensuel: 0.02 } } };
    const r = resumePatterns(d);
    expect(etiquettePatterns(r)).toBe("2 confirmés");
    expect(sansNb(textePatterns(r))).toContain("rebond de +1,0 % sur 5 séances");
    expect(r.indice).toBeNull();
    expect(etiquettePatterns(resumePatterns(undefined))).toBe("aucun");
  });
});
