import { describe, expect, it } from "vitest";
import { etiquetteFamille, phraseConfirme, texteFigures, texteHausses, texteResultats, tonFamille } from "./patternsAutres";

const sansNb = (t: string) => t.replace(/[\u00a0\u202f]/g, " ");

describe("hausses, résultats, figures (§§ 4.61 à 4.63)", () => {
  it("écrit les patterns confirmés en clair", () => {
    expect(sansNb(phraseConfirme("hausse10_1j_propre_5j", "poursuite", 0.012)))
      .toBe("après une hausse de 10 % en 1 séance propre à l'action : poursuite de +1,2 % sur 5 séances, au-delà du marché");
    expect(sansNb(phraseConfirme("reaction_moins5_63j", "poursuite", -0.021)))
      .toBe("après une réaction d'au plus −5 % : −2,1 % sur 63 séances par rapport au marché (poursuite)");
    expect(sansNb(phraseConfirme("cassure_resistance_21j", "au-dessus du marché", 0.008)))
      .toBe("après une cassure de résistance (plus haut sur 52 semaines) : +0,8 % sur 21 séances par rapport au marché (au-dessus du marché)");
  });
  it("hausses : résultat et repère fixé d'avance", () => {
    const d = { decision: { confirmes: [], candidats: {} },
      reprises: { hausse10_1j_propre: { toutes: { "21": { brut_moyen: 0.004, brut_median: 0.002, retour: 0.31, chance_normale: 0.22 } } } } };
    const t = sansNb(texteHausses(d));
    expect(t).toContain("frais compris : aucun pattern exploitable.");
    expect(t).toContain("+0,4 % en moyenne sur les 21 séances suivantes (médiane +0,2 %) ; hausse rendue dans 31 % des cas (normal : 22 %)");
    expect(etiquetteFamille(d)).toBe("aucun");
    expect(tonFamille(d)).toBe("neutral");
  });
  it("résultats et figures : écarts de 2016-2026 sur 63 séances", () => {
    const r = { decision: { confirmes: ["reaction_plus5_63j"], candidats: { reaction_plus5_63j: "poursuite" } },
      confirmation: { reaction_plus5_63j: { ecart_mensuel: 0.015 }, reaction_moins5_63j: { ecart_mensuel: -0.004 } },
      annonces: { retenues: 31234 } };
    const t = sansNb(texteResultats(r));
    expect(t).toContain("après une réaction d'au moins +5 % : +1,5 % sur 63 séances par rapport au marché (poursuite)");
    expect(t).toContain("+1,5 % après une réaction d'au moins +5 %, −0,4 % après une réaction d'au plus −5 % (31 234 annonces depuis 2006)");
    expect(etiquetteFamille(r)).toBe("1 confirmé");
    const f = sansNb(texteFigures({ decision: { confirmes: [], candidats: { cassure_support_5j: "en dessous du marché" } },
      confirmation: { cassure_resistance_63j: { ecart_mensuel: 0.002 } } }));
    expect(f).toContain("aucun pattern confirmé (1 repéré avant 2016, pas reproduit ensuite ou plus petit que les frais)");
    expect(f).toContain("cassure de résistance +0,2 %, cassure de support —");
  });
});
