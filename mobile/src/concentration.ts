// Concentration du portefeuille (docs/METHODE.md § 4.55) : information seulement, le calcul du portefeuille ne change pas.
// Part des 3 premières lignes et du plus gros secteur, sur la part en actions ; poids estimé du secteur dans l'indice si connu.

/** Sociétés cotées sous deux symboles dans le S&P 500 (catégories d'actions) : symbole secondaire → symbole principal.
 *  Sert aussi au calcul : une seule catégorie par société dans le conseil (§ 4.56, `optim.secondairesNonImposees`). */
export const MEME_SOCIETE: Record<string, string> = { GOOG: "GOOGL", FOX: "FOXA", NWS: "NWSA" };
export const societe = (s: string): string => MEME_SOCIETE[s] ?? s;

export interface Concentration {
  top3: number;                 // part des 3 plus grosses sociétés (deux catégories d'actions = une société)
  doubles: { symboles: string[]; part: number }[];   // sociétés présentes sous deux symboles, et leur part totale
  secteur: string | null;       // plus gros secteur du portefeuille
  partSecteur: number;          // sa part dans le portefeuille
  indice: number | null;        // son poids estimé dans l'indice (≈), null si inconnu
}

export function concentration(lignes: { symbol: string; poids: number }[], secteurDe: (s: string) => string | null | undefined,
  poidsIndice?: Record<string, number | null | undefined>): Concentration | null {
  const ls = lignes.filter((l) => l.poids > 0);
  const tot = ls.reduce((a, l) => a + l.poids, 0);
  if (!ls.length || !(tot > 0)) return null;
  const parts = ls.map((l) => ({ ...l, p: l.poids / tot }));
  const parSociete = new Map<string, { symboles: string[]; part: number }>();
  for (const l of parts) {
    const g = parSociete.get(societe(l.symbol)) ?? { symboles: [], part: 0 };
    g.symboles.push(l.symbol); g.part += l.p;
    parSociete.set(societe(l.symbol), g);
  }
  const societes = [...parSociete.values()].sort((a, b) => b.part - a.part);
  const top3 = societes.slice(0, 3).reduce((a, g) => a + g.part, 0);
  const doubles = societes.filter((g) => g.symboles.length > 1);
  const parSecteur = new Map<string, number>();
  for (const l of parts) {
    const s = secteurDe(l.symbol);
    if (s) parSecteur.set(s, (parSecteur.get(s) ?? 0) + l.p);
  }
  let secteur: string | null = null, partSecteur = 0;
  for (const [s, p] of parSecteur) if (p > partSecteur) { secteur = s; partSecteur = p; }
  const i = secteur != null ? poidsIndice?.[secteur] : null;
  return { top3, doubles, secteur, partSecteur, indice: i != null && i > 0 ? i : null };
}
