import { describe, expect, it } from "vitest";
import { resumeSeuilsHorizon, resumeStopLoss, texteEcarts, texteSeuil, texteSeuils, texteSeuilsHorizon, texteStopLoss } from "./stops";

const sansNb = (t: string) => t.replace(/\u00a0/g, " ");

const bloc = (s: number, m: number) => ({ stop: { rendement_net: s }, melange: { rendement_net: m } });

describe("stop-loss (§ 4.58)", () => {
  const d = {
    decision: { retenues: [] },
    cas: {
      titre_20: { sharpe_max: { moities: [bloc(0.16, 0.10), bloc(0.079, 0.111)] }, risque_15: { moities: [bloc(0.12, 0.13), bloc(0.0591, 0.0954)] } },
      portefeuille_15: { sharpe_max: { moities: [bloc(0.17, 0.11), bloc(0.0291, 0.1315)] }, risque_15: { moities: [bloc(0.18, 0.13), bloc(0.0891, 0.0966)] } },
    },
    seuils_appris: { verification: { par_titre: { gain_moyen: 0.0611 }, aucun: { gain_moyen: 0.0682 } } },
  };
  it("résume la décision et les écarts de 2016-2026", () => {
    const r = resumeStopLoss(d);
    expect(r.retenu).toBe(false);
    expect(r.regles).toBe(2);
    expect(r.meilleur).toBeCloseTo(-0.0075, 6);
    expect(r.pire).toBeCloseTo(-0.1024, 6);
    expect(r.parTitre).toBe(0.0611);
    expect(sansNb(texteEcarts(r))).toBe("de 0,8 à 10,2 points par an de moins");
    const t = texteStopLoss(r);
    expect(t).toContain("−20\u00a0%");                    // jamais « −20 » en fin de ligne et « % » au début de la suivante
    expect(sansNb(t)).toContain("Seuil appris pour chaque action : 6,1 % par semestre après 2016, contre 6,8 % sans stop");
  });
  it("écrit un écart signé quand une règle gagne", () => {
    expect(sansNb(texteEcarts({ meilleur: 0.012, pire: -0.03 }))).toBe("de −3,0 à +1,2 points par an");
    expect(texteEcarts({ meilleur: null, pire: null })).toBe("écart non calculé");
  });
  it("tient sans données", () => {
    const r = resumeStopLoss(undefined);
    expect(r.retenu).toBe(false);
    expect(r.meilleur).toBeNull();
  });
});

describe("seuils par horizon (§ 4.59)", () => {
  it("lit les seuils tenus de 2006-2026 par horizon et par classe", () => {
    const d = {
      decision: { option: false, horizons: { "1m": { retenue: false }, "6m": { retenue: true } } },
      seuils_tenus: { "6m": { complet: { calme: 0.142, moyenne: 0.205, agitee: 0.318, toutes: 0.2 } } },
      carte: { "6m": { complete: { toutes: { seuils: { "0": { seances_sous_mediane: 31 } } } } } },
    };
    const r = resumeSeuilsHorizon(d);
    expect(r.option).toBe(false);
    expect(r.retenus).toEqual(["6 mois"]);
    expect(r.horizons.map((h) => h.label)).toEqual(["1 mois", "3 mois", "6 mois", "1 an"]);
    expect(r.horizons[2].seuils).toEqual([0.142, 0.205, 0.318]);
    expect(r.horizons[0].seuils).toEqual([null, null, null]);
    expect(sansNb(texteSeuils(r.horizons[2].seuils))).toBe("−14 / −21 / −32 %");
    expect(r.seancesSousAchat6m).toBe(31);
    const t = sansNb(texteSeuilsHorizon(r));
    expect(t).toContain("Seuil tenu : niveau sous le prix d'achat");
    expect(sansNb(texteSeuil(0.318))).toBe("−32 %");
    expect(texteSeuil(null)).toBe("—");
    expect(t).toContain("médiane 31 séances");
    expect(t).toContain("meilleur à 6 mois sur les achats au hasard, mais pas sur le vrai portefeuille : non retenu");
    expect(sansNb(texteSeuilsHorizon({ ...r, option: true }))).toContain("option retenue (6 mois)");
  });
});
