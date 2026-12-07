// Révision du portefeuille 1 à 2 fois par an (docs/METHODE.md § 4.9) : le serveur fige l'univers
// (titres, covariance, volatilité prévue) en janvier et en juillet ; l'appli construit le portefeuille
// conseillé à partir de la dernière révision de son rythme, et ne le change donc qu'à ces dates.
// Raison : suivre chaque mois la recommandation du jour coûtait ~180 ordres par an (3 à 5 points de frais).
// § 4.51 : une liste figée dans les 3 mois avant un changement de semestre vaut aussi pour le semestre suivant.

export interface Revision { date: string; univers_facteurs: any; titres?: any; methode?: string }

/** Numéro de semestre : année × 2 + 0 (janvier-juin) ou 1 (juillet-décembre). */
const numero = (annee: number, mois0: number) => annee * 2 + (mois0 >= 6 ? 1 : 0);

/** Semestre couvert par une liste datée `date` (AAAA-MM-JJ) : celui de date + 3 mois (§ 4.51, comme publish.semestre_couvert). */
export function semestreCouvert(date: string): number {
  const a = Number(date.slice(0, 4)), m = Number(date.slice(5, 7)) - 1 + 3;
  return numero(a + Math.floor(m / 12), m % 12);
}

/** La liste datée `date` couvre-t-elle aussi le semestre qui suit le sien (faite moins de 3 mois avant) ? */
export const couvreSemestreSuivant = (date: string) =>
  semestreCouvert(date) > numero(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1);

/** Dernière révision du rythme choisi : 6 mois -> la plus récente ; 12 mois -> la plus récente qui couvre un semestre de janvier. */
export function choisirRevision(revs: Revision[] | undefined | null, rythme: 6 | 12): Revision | null {
  const tri = [...(revs ?? [])].sort((a, b) => b.date.localeCompare(a.date));
  if (rythme === 6) return tri[0] ?? null;
  return tri.find((r) => semestreCouvert(r.date) % 2 === 0) ?? tri[tri.length - 1] ?? null;
}

/** Prochaine révision : 1er janvier ou 1er juillet (6 mois), 1er janvier (12 mois), en sautant le semestre que la
 *  dernière liste couvre encore (§ 4.51). */
export function prochaineRevision(rythme: 6 | 12, maintenant = new Date(), derniere?: string | null): Date {
  const couvert = derniere ? semestreCouvert(derniere) : -Infinity;
  let s = numero(maintenant.getUTCFullYear(), maintenant.getUTCMonth()) + 1;
  while (s <= couvert || (rythme === 12 && s % 2 === 1)) s++;
  return new Date(Date.UTC(Math.floor(s / 2), (s % 2) * 6, 1));
}

/** Révision sautée (§ 4.51) : début du semestre que la liste couvre en plus du sien, sinon null. */
export function revisionSautee(date: string | null | undefined): Date | null {
  if (!date || !couvreSemestreSuivant(date)) return null;
  const s = semestreCouvert(date);
  return new Date(Date.UTC(Math.floor(s / 2), (s % 2) * 6, 1));
}
