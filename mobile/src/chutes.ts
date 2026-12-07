// Patterns à court terme après une chute (docs/METHODE.md § 4.60) : textes et tableau de la ligne de l'examen approfondi
// (docs/UX_2026-12.md § 27). Fonctions pures, testées.

const NB = " ";
const signe = (x: number | null | undefined, d = 1): string =>
  x == null || Number.isNaN(x) ? "—"
    : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })}${NB}%`;
const part = (x: number | null | undefined): string =>
  x == null || Number.isNaN(x) ? "—" : `${Math.round(x * 100)}${NB}%`;

/** « chute10_1j_propre_5j » → ses quatre éléments. */
export function lireCle(k: string): { x: number; n: number; nature: string; h: number } | null {
  const m = /^chute(\d+)_(\d+)j_(propre|marche)_(\d+)j$/.exec(k);
  return m ? { x: Number(m[1]), n: Number(m[2]), nature: m[3], h: Number(m[4]) } : null;
}

/** Une phrase par pattern confirmé : « après une chute de 10 % en 1 séance propre à l'action : rebond de +1,2 % sur 5 séances,
 *  au-delà du marché ». */
export function phrasePattern(k: string, sens: string, ecart: number | null | undefined): string {
  const c = lireCle(k);
  if (!c) return k;
  const seance = (n: number) => `${n}${NB}séance${n > 1 ? "s" : ""}`;
  const nature = c.nature === "propre" ? "propre à l'action" : "de tout le marché";
  const quoi = sens === "rebond" ? "rebond" : "baisse qui continue";
  return `après une chute de ${c.x}${NB}% en ${seance(c.n)} ${nature}${NB}: ${quoi} de ${signe(ecart)} sur ${seance(c.h)}, au-delà du marché`;
}

export interface LigneReprise {
  label: string; n: number; r5: number | null; r21: number | null; med21: number | null; retour21: number | null; normal21: number | null;
}
export interface ResumePatterns {
  confirmes: string[];
  candidats: number;
  lignes: LigneReprise[];
  indice: { n: number; moyen: number | null } | null;
}

export function resumePatterns(d: any): ResumePatterns {
  const dec = d?.decision ?? {};
  const confirmes: string[] = (dec.confirmes ?? []).map((k: string) =>
    phrasePattern(k, dec.candidats?.[k] ?? "rebond", d?.confirmation?.[k]?.ecart_mensuel));
  const lignes: LigneReprise[] = [];
  for (const n of [1, 5]) {
    for (const x of [5, 10, 15]) {
      const t = d?.reprises?.[`chute${x}_${n}j_propre`]?.toutes;
      lignes.push({
        label: `≥${NB}${x}${NB}% en ${n}${NB}séance${n > 1 ? "s" : ""}`, n: t?.n ?? 0,
        r5: t?.["5"]?.brut_moyen ?? null, r21: t?.["21"]?.brut_moyen ?? null, med21: t?.["21"]?.brut_median ?? null,
        retour21: t?.["21"]?.retour ?? null, normal21: t?.["21"]?.chance_normale ?? null,
      });
    }
  }
  const ind = d?.indice?.chute10_5j;
  return {
    confirmes, candidats: Object.keys(dec.candidats ?? {}).length, lignes,
    indice: ind && ind.n_episodes > 0 ? { n: ind.n_episodes, moyen: ind["21"]?.moyen ?? null } : null,
  };
}

export const etiquettePatterns = (r: ResumePatterns): string =>
  r.confirmes.length ? `${r.confirmes.length} confirmé${r.confirmes.length > 1 ? "s" : ""}` : "aucun";

export function textePatterns(r: ResumePatterns): string {
  const resultat = r.confirmes.length ? r.confirmes.join(" ; ")
    : r.candidats ? `aucun pattern confirmé (${r.candidats} repéré${r.candidats > 1 ? "s" : ""} avant 2016, pas reproduit${r.candidats > 1 ? "s" : ""} `
      + `ensuite ou plus petit${r.candidats > 1 ? "s" : ""} que les frais)`
      : "aucun pattern exploitable";
  const marche = r.indice ? ` Quand tout le marché chute de 10${NB}% en 5${NB}séances, le S&P 500 a fait en moyenne ${signe(r.indice.moyen)} `
    + `dans les 21${NB}séances suivantes (${r.indice.n}${NB}épisode${r.indice.n > 1 ? "s" : ""} depuis 2006).` : "";
  return `54 patterns testés${NB}: chute de 5, 10 ou 15${NB}% en 1, 5 ou 10${NB}séances, propre à l'action ou de tout le marché, `
    + `puis les 5, 10 et 21${NB}séances suivantes, comparées à ce que donnent le marché et le bêta de l'action. Découverte avant 2016, `
    + `confirmation après, frais compris${NB}: ${resultat}.${marche}`;
}

export const celluleRetour = (l: LigneReprise): string => `${part(l.retour21)} (${part(l.normal21)})`;
export const celluleReprise = (x: number | null): string => signe(x);
/** « +2,3 % (+1,2 %) » : moyenne, et entre parenthèses la médiane, plus basse quand quelques gros rebonds tirent la moyenne. */
export const celluleReprise21 = (l: LigneReprise): string => `${signe(l.r21)} (${signe(l.med21)})`;
