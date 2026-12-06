// L'impôt des révisions sur le compte-titres, et rééquilibrer avec de l'argent neuf (docs/METHODE.md § 4.45 ; UX § 16).
// Plus-value d'une vente = montant vendu × (1 − prix de revient / valeur) ; prix de revient = prix moyen pondéré d'achat,
// frais compris (PMP). Impôt estimé = taux × (plus-values − moins-values de ces ventes), 0 si négatif.

export const FLAT_TAX_DEFAUT = 0.314;   // 2026 : 12,8 % d'impôt sur le revenu + 18,6 % de prélèvements sociaux

export interface LigneDetenue { symbol: string; valeur: number; investi: number }

/** Plus-value (ou moins-value, négative) réalisée en vendant `montant` d'une ligne. */
export function plusValueVente(montant: number, l: LigneDetenue): number {
  if (!(l.valeur > 0) || !(montant > 0)) return 0;
  return Math.min(montant, l.valeur) * (1 - l.investi / l.valeur);
}

export interface ImpotVentes { plusValues: number; moinsValues: number; net: number; impot: number }

/** Impôt estimé sur un ensemble de ventes (montants vendus par symbole). */
export function impotVentes(ventes: { symbol: string; montant: number }[], lignes: LigneDetenue[], taux: number): ImpotVentes {
  let plus = 0, moins = 0;
  for (const v of ventes) {
    const l = lignes.find((x) => x.symbol === v.symbol);
    if (!l) continue;
    const pv = plusValueVente(v.montant, l);
    if (pv >= 0) plus += pv; else moins -= pv;
  }
  const net = plus - moins;
  return { plusValues: plus, moinsValues: moins, net, impot: taux * Math.max(0, net) };
}

export interface LigneCible { symbol: string; valeur: number; poidsCible: number }

/** Argent neuf pour revenir exactement à la cible sans rien vendre : max_i (V_i / w_i) − V_cible (titres de la cible ;
 *  ceux hors de la cible sont gardés tels quels). */
export function argentNeufNecessaire(lignes: LigneCible[]): number {
  const cible = lignes.filter((l) => l.poidsCible > 0);
  if (!cible.length) return 0;
  const vCible = cible.reduce((a, l) => a + Math.max(0, l.valeur), 0);
  return Math.max(0, Math.max(...cible.map((l) => Math.max(0, l.valeur) / l.poidsCible)) - vCible);
}

export interface AchatsArgentNeuf { achats: { symbol: string; montant: number }[]; ecartMax: number }

/** Achats avec un apport A : manques D_i = max(0, w_i (V_cible + A) − V_i) ; réduits dans la même proportion si A ne suffit
 *  pas ; le reste réparti selon les poids cibles. ecartMax : plus grand écart de poids restant, sur la partie cible. */
export function achatsArgentNeuf(lignes: LigneCible[], apport: number): AchatsArgentNeuf {
  const cible = lignes.filter((l) => l.poidsCible > 0);
  const totW = cible.reduce((a, l) => a + l.poidsCible, 0);
  const A = Math.max(0, apport);
  if (!cible.length || totW <= 0) return { achats: [], ecartMax: 0 };
  const w = (l: LigneCible) => l.poidsCible / totW;
  const vCible = cible.reduce((a, l) => a + Math.max(0, l.valeur), 0);
  const T = vCible + A;
  const manques = cible.map((l) => Math.max(0, w(l) * T - Math.max(0, l.valeur)));
  const S = manques.reduce((a, d) => a + d, 0);
  const montants = cible.map((l, i) => (S >= A ? (S > 0 ? manques[i] * A / S : 0) : manques[i] + (A - S) * w(l)));
  const ecartMax = T > 0 ? Math.max(...cible.map((l, i) => Math.abs((Math.max(0, l.valeur) + montants[i]) / T - w(l)))) : 0;
  return { achats: cible.map((l, i) => ({ symbol: l.symbol, montant: montants[i] })).filter((a) => a.montant > 0.005), ecartMax };
}
