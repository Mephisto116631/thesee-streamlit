// Hausses (§ 4.61), résultats trimestriels (§ 4.62) et figures de graphique (§ 4.63) : textes des trois lignes de l'examen
// approfondi (docs/UX_2026-12.md § 28). Fonctions pures, testées.

const NB = " ";
const signe = (x: number | null | undefined, d = 1): string =>
  x == null || Number.isNaN(x) ? "—"
    : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })}${NB}%`;
const part = (x: number | null | undefined): string => (x == null || Number.isNaN(x) ? "—" : `${Math.round(x * 100)}${NB}%`);
const seances = (n: number) => `${n}${NB}séance${n > 1 ? "s" : ""}`;

export const NOMS_TYPES: Record<string, string> = {
  reaction_plus5: `une réaction d'au moins +5${NB}%`, reaction_plus10: `une réaction d'au moins +10${NB}%`,
  reaction_moins5: `une réaction d'au plus −5${NB}%`, reaction_moins10: `une réaction d'au plus −10${NB}%`,
  cassure_resistance: "une cassure de résistance (plus haut sur 52 semaines)",
  cassure_support: "une cassure de support (plus bas sur 52 semaines)",
  croisement_haussier: "un croisement haussier des moyennes 50 et 200 séances",
  croisement_baissier: "un croisement baissier des moyennes 50 et 200 séances",
};

/** Phrase d'un pattern confirmé, quelle que soit la famille. */
export function phraseConfirme(k: string, libelle: string, ecart: number | null | undefined): string {
  const m = /^hausse(\d+)_(\d+)j_(propre|marche)_(\d+)j$/.exec(k);
  if (m) {
    const nature = m[3] === "propre" ? "propre à l'action" : "de tout le marché";
    return `après une hausse de ${m[1]}${NB}% en ${seances(Number(m[2]))} ${nature}${NB}: ${libelle} de ${signe(ecart)} sur `
      + `${seances(Number(m[4]))}, au-delà du marché`;
  }
  const t = /^(.+)_(\d+)j$/.exec(k);
  if (t && NOMS_TYPES[t[1]]) {
    return `après ${NOMS_TYPES[t[1]]}${NB}: ${signe(ecart)} sur ${seances(Number(t[2]))} par rapport au marché (${libelle})`;
  }
  return k;
}

function resultat(d: any): { confirmes: string[]; texte: string } {
  const dec = d?.decision ?? {};
  const confirmes: string[] = (dec.confirmes ?? []).map((k: string) =>
    phraseConfirme(k, dec.candidats?.[k] ?? "", d?.confirmation?.[k]?.ecart_mensuel));
  const n = Object.keys(dec.candidats ?? {}).length;
  const texte = confirmes.length ? confirmes.join(" ; ")
    : n ? `aucun pattern confirmé (${n} repéré${n > 1 ? "s" : ""} avant 2016, pas reproduit${n > 1 ? "s" : ""} ensuite ou plus `
      + `petit${n > 1 ? "s" : ""} que les frais)`
      : "aucun pattern exploitable";
  return { confirmes, texte };
}

export const etiquetteFamille = (d: any): string => {
  const n = (d?.decision?.confirmes ?? []).length;
  return n ? `${n} confirmé${n > 1 ? "s" : ""}` : "aucun";
};
export const tonFamille = (d: any): "good" | "neutral" => ((d?.decision?.confirmes ?? []).length ? "good" : "neutral");

const conf63 = (d: any, typ: string) => d?.confirmation?.[`${typ}_63j`]?.ecart_mensuel;

export function texteHausses(d: any): string {
  const t = d?.reprises?.hausse10_1j_propre?.toutes?.["21"];
  const repere = t ? ` Après une hausse d'au moins 10${NB}% en 1${NB}séance propre à l'action${NB}: ${signe(t.brut_moyen)} en moyenne `
    + `sur les 21${NB}séances suivantes (médiane ${signe(t.brut_median)})${NB}; hausse rendue dans ${part(t.retour)} des cas `
    + `(normal${NB}: ${part(t.chance_normale)}).` : "";
  return `54 patterns testés${NB}: hausse de 5, 10 ou 15${NB}% en 1, 5 ou 10${NB}séances, propre à l'action ou de tout le marché, `
    + `puis les 5, 10 et 21${NB}séances suivantes, comparées à ce que donnent le marché et le bêta de l'action. Découverte avant 2016, `
    + `confirmation après, frais compris${NB}: ${resultat(d).texte}.${repere}`;
}

export function texteResultats(d: any): string {
  const n = d?.annonces?.retenues;
  return `12 patterns testés${NB}: réaction d'au moins ±5 ou ±10${NB}% à l'annonce des résultats (formulaires 8\u2011K de la SEC), `
    + `puis les 5, 21 et 63${NB}séances suivantes. Découverte avant 2016, confirmation après, frais compris${NB}: ${resultat(d).texte}. `
    + `Sur 2016-2026, dans les 3${NB}mois suivants, par rapport au marché${NB}: ${signe(conf63(d, "reaction_plus5"))} après une réaction `
    + `d'au moins +5${NB}%, ${signe(conf63(d, "reaction_moins5"))} après une réaction d'au plus −5${NB}%`
    + `${n ? ` (${Number(n).toLocaleString("fr-FR")}${NB}annonces depuis 2006)` : ""}.`;
}

export function texteFigures(d: any): string {
  return `12 patterns testés${NB}: cassure du plus haut ou du plus bas sur 52${NB}semaines, croisement des moyennes 50 et 200${NB}séances, `
    + `puis les 5, 21 et 63${NB}séances suivantes. Découverte avant 2016, confirmation après, frais compris${NB}: ${resultat(d).texte}. `
    + `Sur 2016-2026, dans les 3${NB}mois suivants, par rapport au marché${NB}: cassure de résistance ${signe(conf63(d, "cassure_resistance"))}, `
    + `cassure de support ${signe(conf63(d, "cassure_support"))}, croisement haussier ${signe(conf63(d, "croisement_haussier"))}, `
    + `croisement baissier ${signe(conf63(d, "croisement_baissier"))}.`;
}
