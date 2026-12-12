// « Et un simple ETF ? » (docs/UX_2026-12.md § 49, docs/METHODE.md § 4.80) : le portefeuille conseillé tenu sur un compte-titres,
// comparé à un ETF S&P 500 dans un PEA et sur un compte-titres, impôts et frais comptés. Lu dans le dernier essai « examen_etf ».

export interface LigneEtf { nom: string; rendement: number | null; volatilite: number | null; perteMax: number | null; ordres: number | null }
export interface VueEtf { etfAussiBien: boolean; ecart: number | null; debut: string | null; fin: string | null; lignes: LigneEtf[];
  hypotheses: Record<string, number> }

const nombre = (x: unknown): number | null => (typeof x === "number" && Number.isFinite(x) ? x : null);

/** Vue de la carte à partir des diagnostics de l'essai ; null si l'essai n'a pas de verdict exploitable (carte cachée). */
export function vueEtf(diag: any): VueEtf | null {
  const d = diag?.decision;
  if (!d || (d.verdict !== "etf_au_moins_aussi_bien" && d.verdict !== "avantage_non_prouve")) return null;
  const c = diag?.cas?.sharpe_max ?? {};
  const ligne = (nom: string, x: any): LigneEtf => ({ nom, rendement: nombre(x?.rendement_apres_impot), volatilite: nombre(x?.volatilite),
    perteMax: nombre(x?.perte_max), ordres: nombre(x?.ordres_par_an) });
  return {
    etfAussiBien: d.verdict === "etf_au_moins_aussi_bien",
    ecart: nombre(d.ecart),
    debut: typeof c?.A?.debut === "string" ? c.A.debut : null,
    fin: typeof c?.A?.fin === "string" ? c.A.fin : null,
    lignes: [ligne("Portefeuille conseillé (compte-titres)", c.A), ligne("ETF S&P 500 dans un PEA", c.B),
      ligne("ETF S&P 500 sur un compte-titres", c.C)],
    hypotheses: Object.fromEntries(Object.entries(diag?.hypotheses ?? {}).filter(([, v]) => typeof v === "number")) as Record<string, number>,
  };
}
