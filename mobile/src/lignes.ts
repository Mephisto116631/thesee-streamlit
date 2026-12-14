// Curseur du nombre de lignes (docs/UX_2026-12.md § 43, METHODE §§ 4.72 et 51) : 6, 8, 10 ou 12 lignes au plus, avec ce que
// l'essai du labo a mesuré pour chaque cran (lu dans son dernier résultat, jamais écrit en dur).

export const CRANS_LIGNES = [6, 8, 10, 12];

/** Cran le plus proche d'un réglage libre (Paramètres) ; à égalité, le plus grand. */
export function cranProche(n: number): number {
  let i = 0;
  CRANS_LIGNES.forEach((c, k) => { if (Math.abs(c - n) <= Math.abs(CRANS_LIGNES[i] - n)) i = k; });
  return i;
}

export interface MesureLignes {
  rendement: number;     // rendement pondéré par le temps, par an (2006-2026)
  pireBaisse: number;    // perte maximale (négative)
  valeurFinale: number;  // € à la fin, apports compris
  verse: number;         // € versés en tout
  fraisAn: number;       // € de frais par an (ordres et écart de prix)
  ordresAn: number;
}

/** Mesures par nombre de lignes, depuis `diagnostics.avec_apports` de l'essai `examen_lignes` ; les entrées incomplètes sont
 *  ignorées. */
export function mesuresLignes(avec: Record<string, any> | null | undefined): Map<number, MesureLignes> {
  const out = new Map<number, MesureLignes>();
  for (const [k, v] of Object.entries(avec ?? {})) {
    const t = v?.total;
    const n = Number(k);
    if (!Number.isFinite(n) || typeof t?.rendement_net !== "number" || typeof t?.perte_max !== "number"
      || typeof v?.valeur_finale !== "number") continue;
    out.set(n, { rendement: t.rendement_net, pireBaisse: t.perte_max, valeurFinale: v.valeur_finale, verse: v.verse ?? 0,
      fraisAn: v.frais_par_an ?? 0, ordresAn: v.ordres_par_an ?? 0 });
  }
  return out;
}

/** Ce que sont devenus 100 € versés pendant l'essai (UX § 57) : rapport valeur finale / versements, indépendant du montant
 *  (aux frais fixes près). null si l'essai n'a rien versé. */
export function pour100Verses(m: MesureLignes): number | null {
  return m.verse > 0 ? (100 * m.valeurFinale) / m.verse : null;
}

/** Seuil au-delà duquel les frais d'ordre de l'achat pèsent (UX § 57) : 1 % du montant en actions. */
export const FRAIS_ACHAT_LOURDS = 0.01;

/** Frais d'ordre pour acheter `nLignes` lignes avec `montant` € (UX § 57) ; null sans frais par ordre ou sans montant. */
export function fraisAchatLignes(nLignes: number, montant: number, fraisOrdre: number):
  { ordres: number; frais: number; part: number; lourds: boolean } | null {
  if (!(nLignes > 0) || !(montant > 0) || !(fraisOrdre > 0)) return null;
  const frais = nLignes * fraisOrdre;
  return { ordres: nLignes, frais, part: frais / montant, lourds: frais / montant > FRAIS_ACHAT_LOURDS };
}
