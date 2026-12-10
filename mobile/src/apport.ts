// « J'ajoute de l'argent » (docs/UX_2026-12.md § 39, docs/METHODE.md § 4.70) : répartir un apport sans rien vendre, en tenant
// compte de ce qui est déjà détenu. Même règle que « Sans rien vendre » (fiscal.ts, achatsArgentNeuf).
import { achatsArgentNeuf } from "./fiscal";

export interface EntreeApport {
  montant: number;
  base: { symbol: string; poids: number }[];                                   // lignes d'actions de la base (somme 1)
  partActions: number;                                                          // part en actions de la base (le reste : poche sans risque)
  poche?: { part: number; lignes: { symbol: string; poids: number }[] } | null; // poche risquée active
  detenu: Map<string, number>;                                                  // valeur du jour en € de chaque titre détenu
  fraisOrdre: number;
  nLignes?: number | null;                                                      // lignes les plus en retard seulement (UX § 44)
}
export interface PlanApport {
  achats: { symbol: string; montant: number }[];
  sansRisque: number;          // part de l'apport pour la poche sans risque
  partActions: number;         // part de l'apport en actions (base et poche risquée)
  frais: number;               // frais d'ordres estimés
  petites: string[];           // lignes où les frais d'ordre dépassent 5 % du montant
}

/** Part en actions = base (1 − p) × partActions + poche risquée p ; elle va aux lignes en retard sur leur poids (aux `nLignes`
 *  plus en retard si le labo l'a retenu, UX § 44) ; le reste va à la poche sans risque. Les titres détenus hors de la cible sont
 *  gardés, sans argent neuf. */
export function planApport(e: EntreeApport): PlanApport {
  const p = e.poche?.lignes.length ? e.poche.part : 0;
  const eBase = (1 - p) * Math.max(0, Math.min(1, e.partActions));
  const eTot = eBase + p;
  const poids = new Map<string, number>();
  const ajouter = (s: string, w: number) => poids.set(s, (poids.get(s) ?? 0) + w);
  if (eTot > 0) {
    for (const l of e.base) ajouter(l.symbol, (l.poids * eBase) / eTot);
    for (const l of e.poche?.lignes ?? []) ajouter(l.symbol, (l.poids * p) / eTot);
  }
  const lignes = [...poids].map(([symbol, poidsCible]) => ({ symbol, valeur: e.detenu.get(symbol) ?? 0, poidsCible }));
  const montant = Math.max(0, e.montant);
  // Sans positions : premier achat, sur toute la cible (au labo, le premier achat suit la cible entière, METHODE § 4.73)
  const { achats } = achatsArgentNeuf(lignes, montant * eTot, e.detenu.size ? e.nLignes : null);
  const ordres = achats.filter((a) => a.montant >= 1).length;
  return {
    achats: achats.sort((a, b) => b.montant - a.montant),
    sansRisque: montant * (1 - eTot), partActions: eTot, frais: ordres * e.fraisOrdre,
    petites: e.fraisOrdre > 0 ? achats.filter((a) => a.montant < 20 * e.fraisOrdre).map((a) => a.symbol) : [],
  };
}
