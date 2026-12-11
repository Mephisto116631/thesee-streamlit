// Scénarios de marché bull / flat / bear, par le bêta (docs/METHODE.md § 4.35).
// Chaque action suit le marché selon son bêta (CAPM conditionnel) : r = rf + β (r_marché − rf).
// Une bande autour du scénario flat montre l'écart propre au titre (ce qui ne vient pas du marché).
import { covariance, type Univers, variance } from "./optim";
import { projection } from "./strategy";

export const VOL_MARCHE = 0.18;   // repère de l'appli (S&P 500 sur longue période)
export interface Scenarios { hausse: number; flat: number; baisse: number }
export const SCENARIOS_DEFAUT: Scenarios = { hausse: 0.2, flat: 0, baisse: -0.2 };
export type NomScenario = keyof Scenarios;
/** Scénarios lus dans les Paramètres (le bear y est une perte positive). */
export const scenariosDe = (p: { scenarioHausse?: number; scenarioBaisse?: number }): Scenarios =>
  ({ hausse: p.scenarioHausse ?? 0.2, flat: 0, baisse: -(p.scenarioBaisse ?? 0.2) });

export interface Courbes {
  mois: number[];                                  // 0, 1, … horizon en mois
  hausse: number[]; flat: number[]; baisse: number[];
  bandeHaute: number[]; bandeBasse: number[];      // autour du flat : écart propre (±1 σ)
  rendements: Scenarios;                           // rentabilité annuelle de l'objet dans chaque scénario
  beta: number; volPropre: number;                 // bêta et écart propre annuel (σ résiduel)
}

/** Rentabilité annuelle d'un actif de bêta β quand le marché fait rMarche (CAPM conditionnel). */
export const rendementSachantMarche = (beta: number, rMarche: number, rf: number) => rf + beta * (rMarche - rf);

/** Écart propre annuel : la part du risque qui ne vient pas du marché. */
export const volPropre = (varTotale: number, beta: number, volMarche = VOL_MARCHE) =>
  Math.sqrt(Math.max(0, varTotale - beta * beta * volMarche * volMarche));

/** Courbes d'un actif (titre ou part en actions du portefeuille), plus une éventuelle poche sans risque.
 *  partActions = x : la part du montant placée dans l'actif ; le reste croît à rPoche. */
export function courbesScenarios(montant: number, beta: number, varTotale: number, rf: number, annees: number,
  sc: Scenarios = SCENARIOS_DEFAUT, partActions = 1, rPoche = 0, volMarche = VOL_MARCHE): Courbes {
  const nMois = Math.max(1, Math.round(annees * 12));
  const mois = Array.from({ length: nMois + 1 }, (_, k) => k);
  const r = {
    hausse: rendementSachantMarche(beta, sc.hausse, rf),
    flat: rendementSachantMarche(beta, sc.flat, rf),
    baisse: rendementSachantMarche(beta, sc.baisse, rf),
  };
  const sigma = volPropre(varTotale, beta, volMarche);
  const x = Math.max(0, Math.min(1, partActions));
  const valeur = (ra: number, t: number) => montant * (x * Math.pow(1 + ra, t) + (1 - x) * Math.pow(1 + rPoche, t));
  const courbe = (ra: number) => mois.map((m) => valeur(ra, m / 12));
  const flat = courbe(r.flat);
  // Bande : seule la part en actions porte l'écart propre
  const bande = (signe: number) => mois.map((m, k) => {
    const t = m / 12;
    const actions = montant * x * Math.pow(1 + r.flat, t);
    return flat[k] - actions + actions * Math.exp(signe * sigma * Math.sqrt(t));
  });
  const rendements: Scenarios = {
    hausse: x * r.hausse + (1 - x) * rPoche, flat: x * r.flat + (1 - x) * rPoche, baisse: x * r.baisse + (1 - x) * rPoche,
  };
  return { mois, hausse: courbe(r.hausse), flat, baisse: courbe(r.baisse), bandeHaute: bande(1), bandeBasse: bande(-1),
    rendements, beta, volPropre: sigma * x };
}

/** Bêta et variance totale d'un portefeuille (lignes : symbole et poids, sommés à 1 sur la part en actions). */
export function betaEtVariance(u: Univers, lignes: { symbol: string; poids: number }[]): { beta: number; variance: number } | null {
  const ls = lignes.map((l) => ({ i: u.symbols.indexOf(l.symbol), w: l.poids })).filter((l) => l.i >= 0);
  const tot = ls.reduce((a, l) => a + l.w, 0);
  if (!ls.length || tot <= 0) return null;
  let beta = 0, v = 0;
  for (const a of ls) beta += (a.w / tot) * u.beta[a.i];
  for (const a of ls) for (const b of ls) v += (a.w / tot) * (b.w / tot) * covariance(u, a.i, b.i);
  return { beta, variance: v };
}

/** Bêta et variance totale d'un titre de l'univers (null s'il n'y est pas). */
export function betaEtVarianceTitre(u: Univers, symbol: string): { beta: number; variance: number } | null {
  const i = u.symbols.indexOf(symbol);
  return i < 0 ? null : { beta: u.beta[i], variance: variance(u, i) };
}

// ---------------------------------------------------------------------------
// Présomption de sens par la durée (docs/METHODE.md § 4.37) : probabilité d'être en gain, même loi que la projection.
// ---------------------------------------------------------------------------
export const HORIZONS_GAIN = [0.5, 1, 3, 5, 10];

/** Probabilité de finir au-dessus de la mise après `annees` (loi de Student à 5 degrés, comme la projection de l'appli). */
export const probaGain = (rendement: number, volatilite: number, annees: number) =>
  1 - projection(1, rendement, volatilite, annees, rendement).probPerte;

/** Inflation supposée pour la probabilité « après inflation » (UX § 51) : cible de la BCE et de la Fed, pas une prévision. */
export const INFLATION_SUPPOSEE = 0.02;

/** Probabilité de finir au-dessus de la mise augmentée de l'inflation (même loi que `probaGain`). */
export const probaGainReel = (rendement: number, volatilite: number, annees: number, inflation = INFLATION_SUPPOSEE) =>
  projection(1, rendement, volatilite, annees, inflation).probObjectif;

/** Prime de risque prudente (UX § 54) : bas de la fourchette académique (3 à 7 %). */
export const PRIME_PRUDENTE = 0.03;

/** Rendement attendu, poids inchangés, si la prime de risque valait `autre` au lieu de `prime` (UX § 54). Exact : le rendement
 *  est linéaire en la prime, et seule la part CAPM (1 − part historique) en dépend, à travers le bêta. */
export const rendementAutrePrime = (rendement: number, beta: number, prime: number, poidsHistorique: number, autre = PRIME_PRUDENTE) =>
  rendement - (1 - poidsHistorique) * beta * (prime - autre);
