// Explorateur des mouvements et exemples vérifiables (docs/METHODE.md § 4.64, docs/UX_2026-12.md § 29). Fonctions pures, testées.

export type Sens = "chute" | "hausse";
export interface Reglage {
  sens: Sens; seuil: number; duree: 1 | 5 | 10;
  nature: "propre" | "marche" | "toutes"; periode: "2006-2026" | "avant_2016" | "depuis_2016";
  classe: "toutes" | "calme" | "moyenne" | "agitee";
}
export interface Exemple { date: string; symbol: string; mouvement: number | null; r5: number | null; r21: number | null; r63: number | null; a63: number | null }

export const REGLAGE_DEFAUT: Reglage = { sens: "hausse", seuil: 0.2, duree: 5, nature: "propre", periode: "2006-2026", classe: "toutes" };
export const SEUILS = [0.05, 0.1, 0.15, 0.2, 0.3];
export const DUREES: [1 | 5 | 10, string][] = [[1, "1 jour"], [5, "1 semaine"], [10, "2 semaines"]];
export const NATURES: [Reglage["nature"], string][] = [["propre", "Propre à l'action"], ["marche", "Tout le marché"], ["toutes", "Les deux"]];
export const PERIODES: [Reglage["periode"], string][] = [["2006-2026", "2006-2026"], ["avant_2016", "Avant 2016"], ["depuis_2016", "Depuis 2016"]];
export const CLASSES: [Reglage["classe"], string][] = [["toutes", "Toutes"], ["calme", "Calme"], ["moyenne", "Moyenne"], ["agitee", "Agitée"]];
export const HORIZONS: [string, string][] = [["5", "1 semaine"], ["21", "1 mois"], ["63", "3 mois"]];
export const MIN_CAS = 30;

const NB = " ";
export const signe = (x: number | null | undefined, d = 1): string =>
  x == null || Number.isNaN(x) ? "—"
    : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })}${NB}%`;
export const part = (x: number | null | undefined): string => (x == null || Number.isNaN(x) ? "—" : `${Math.round(x * 100)}${NB}%`);

/** Clé d'une ligne de `explorateur_mouvements`. */
export const cleReglage = (r: Reglage) => `${r.sens}_${Math.round(r.seuil * 100)}_${r.duree}_${r.nature}_${r.periode}_${r.classe}`;
/** Clé des exemples du réglage (sans période ni classe). */
export const cleExemples = (r: Reglage) => `${r.sens}_${Math.round(r.seuil * 100)}_${r.duree}_${r.nature}`;

/** « #/explorer/hausse/10/1/propre » → réglage (le reste par défaut). */
export function reglageDepuis(arg: string): Reglage {
  const [s, x, n, nat] = (arg ?? "").split("/");
  const r = { ...REGLAGE_DEFAUT };
  if (s === "chute" || s === "hausse") r.sens = s;
  if (x && SEUILS.includes(Number(x) / 100)) r.seuil = Number(x) / 100;
  if (n && ["1", "5", "10"].includes(n)) r.duree = Number(n) as 1 | 5 | 10;
  if (nat && NATURES.some(([k]) => k === nat)) r.nature = nat as Reglage["nature"];
  return r;
}
export const lienExplorateur = (sens: Sens, seuilPct: number, duree: number, nature: string) => `#/explorer/${sens}/${seuilPct}/${duree}/${nature}`;

/** « une hausse d'au moins 20 % en 1 semaine, propre à l'action » */
export function titreReglage(r: Reglage): string {
  const duree = DUREES.find(([d]) => d === r.duree)?.[1] ?? `${r.duree} séances`;
  const origine = r.nature === "propre" ? ", propre à l'action" : r.nature === "marche" ? ", avec tout le marché" : "";
  return `${r.sens === "chute" ? "une chute" : "une hausse"} d'au moins ${Math.round(r.seuil * 100)}${NB}% en ${duree.replace(" ", NB)}${origine}`;
}

export interface LigneTableau { label: string; valeurs: string[] }
/** Lignes du tableau « après 1 semaine / 1 mois / 3 mois ». */
export function tableau(stats: any): LigneTableau[] {
  const col = (f: (s: any) => string) => HORIZONS.map(([h]) => (stats?.[h] ? f(stats[h]) : "—"));
  return [
    { label: "Moyenne", valeurs: col((s) => signe(s.moyenne)) },
    { label: "Médiane", valeurs: col((s) => signe(s.mediane)) },
    { label: "Pire 10 % / meilleur 10 %", valeurs: col((s) => `${signe(s.p10, 0)} / ${signe(s.p90, 0)}`) },
    { label: "En hausse", valeurs: col((s) => part(s.part_hausse)) },
    { label: "Dont marché / propre", valeurs: col((s) => `${signe(s.marche)} / ${signe(s.propre)}`) },
    { label: "Revenue au cours d'avant (normal)", valeurs: col((s) => `${part(s.retour)} (${part(s.chance_normale)})`) },
  ];
}

/** « +24 % → +3,1 % · +5,0 % · +12 % » : mouvement puis rendement après 1 semaine, 1 mois, 3 mois. */
export function texteExemple(e: Exemple): string {
  const apres = `${signe(e.r5)} · ${signe(e.r21)} · ${signe(e.r63)}`;
  return e.mouvement == null ? apres : `${signe(e.mouvement, 0)} → ${apres}`;
}
export const dateCourte = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
