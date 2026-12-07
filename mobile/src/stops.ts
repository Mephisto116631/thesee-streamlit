// Essai stop-loss (docs/METHODE.md § 4.58, résultat § 45) et seuils par horizon (§ 4.59) : textes des deux lignes de
// l'examen approfondi (docs/UX_2026-12.md § 26). Fonctions pures, testées.

export interface ResumeStop {
  retenu: boolean;
  regles: number;
  /** 2016-2026 : rentabilité du stop moins celle du mélange de même perte, par an : le meilleur et le pire des cas. */
  meilleur: number | null;
  pire: number | null;
  /** Seuil appris pour chaque action, vérifié après 2016 : gain moyen par semestre, et sans stop. */
  parTitre: number | null;
  sansStop: number | null;
}

export function resumeStopLoss(d: any): ResumeStop {
  const ecarts: number[] = [];
  for (const parPf of Object.values(d?.cas ?? {}) as any[]) {
    for (const c of Object.values(parPf ?? {}) as any[]) {
      const m = c?.moities?.[1];
      const s = m?.stop?.rendement_net, x = m?.melange?.rendement_net;
      if (typeof s === "number" && typeof x === "number") ecarts.push(s - x);
    }
  }
  const v = d?.seuils_appris?.verification;
  return {
    retenu: (d?.decision?.retenues ?? []).length > 0,
    regles: Object.keys(d?.cas ?? {}).length,
    meilleur: ecarts.length ? Math.max(...ecarts) : null,
    pire: ecarts.length ? Math.min(...ecarts) : null,
    parTitre: v?.par_titre?.gain_moyen ?? null,
    sansStop: v?.aucun?.gain_moyen ?? null,
  };
}

/** « de 0,8 à 10,2 points par an de moins » quand toutes les règles perdent ; sinon l'écart signé. */
export function texteEcarts(r: Pick<ResumeStop, "meilleur" | "pire">): string {
  const pts = (x: number) => (Math.abs(x) * 100).toLocaleString("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (r.meilleur == null || r.pire == null) return "écart non calculé";
  if (r.meilleur < 0) return `de ${pts(r.meilleur)} à ${pts(r.pire)}${NB}points par an de moins`;
  const signe = (x: number) => `${x < 0 ? "−" : "+"}${pts(x)}`;
  return `de ${signe(r.pire)} à ${signe(r.meilleur)}${NB}points par an`;
}

const NB = "\u00a0";   // espace insécable : « 6,1 % », « 2006 : » ne se coupent pas en fin de ligne
const pc = (x: number | null, d = 1) =>
  x == null ? "—" : `${(x * 100).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })}${NB}%`;

/** Texte de la ligne « Vendre sous un seuil (stop-loss) ». */
export function texteStopLoss(r: ResumeStop): string {
  return `${r.regles} règles testées depuis 2006${NB}: une ligne vendue à −20${NB}% ou −30${NB}%, ou à 1 ou 1,5 fois sa `
    + `volatilité${NB}; tout le portefeuille vendu à −15${NB}% ou −20${NB}%. Utiles en 2008, coûteuses ensuite${NB}: sur `
    + `2016-2026, ${texteEcarts(r)} que la même protection obtenue en mettant moins en actions. Seuil appris pour chaque `
    + `action${NB}: ${pc(r.parTitre)} par semestre après 2016, contre ${pc(r.sansStop)} sans stop (appris sur le passé, il ne `
    + `s'est pas répété).`;
}

export const HORIZONS_SEUILS: [string, string][] = [["1m", "1 mois"], ["3m", "3 mois"], ["6m", "6 mois"], ["1a", "1 an"]];
export const CLASSES_RISQUE: [string, string][] = [["calme", "calme"], ["moyenne", "moyenne"], ["agitee", "agitée"]];

export interface ResumeSeuils {
  option: boolean;
  retenus: string[];
  /** Seuil tenu sur 2006-2026, en fraction sous le prix d'achat (0,18 = −18 %), par horizon puis par classe. */
  horizons: { k: string; label: string; seuils: (number | null)[] }[];
  seancesSousAchat6m: number | null;
}

export function resumeSeuilsHorizon(d: any): ResumeSeuils {
  const h = d?.decision?.horizons ?? {};
  return {
    option: !!d?.decision?.option,
    retenus: HORIZONS_SEUILS.filter(([k]) => h[k]?.retenue).map(([, l]) => l),
    horizons: HORIZONS_SEUILS.map(([k, label]) => ({
      k, label, seuils: CLASSES_RISQUE.map(([c]) => {
        const x = d?.seuils_tenus?.[k]?.complet?.[c];
        return typeof x === "number" ? x : null;
      }),
    })),
    seancesSousAchat6m: d?.carte?.["6m"]?.complete?.toutes?.seuils?.["0"]?.seances_sous_mediane ?? null,
  };
}

/** « −7 % » : un seuil tenu ; « — » s'il manque. */
export const texteSeuil = (x: number | null): string => (x == null ? "—" : `−${Math.round(x * 100)}${NB}%`);

/** « −7 / −10 / −15 % » : seuils d'un horizon, du plus calme au plus agité. */
export function texteSeuils(s: (number | null)[]): string {
  const un = (x: number | null) => (x == null ? "—" : `−${Math.round(x * 100)}`);
  return `${s.map(un).join(`${NB}/ `)}${NB}%`;
}

/** Texte de la ligne « Seuils par horizon ». */
export function texteSeuilsHorizon(r: ResumeSeuils): string {
  const regle = r.option ? "option retenue (6 mois)"
    : r.retenus.length ? `meilleur à ${r.retenus.join(", ")} sur les achats au hasard, mais pas sur le vrai portefeuille${NB}: non retenu`
      : `non retenu, ces seuils sont des repères`;
  const temps = r.seancesSousAchat6m == null ? ""
    : ` En 6${NB}mois, une action achetée au hasard passe en médiane ${Math.round(r.seancesSousAchat6m)}${NB}séances sous son prix d'achat.`;
  return `Seuil tenu${NB}: niveau sous le prix d'achat qu'un achat au hasard sur 10 tient 10${NB}séances d'affilée, selon le `
    + `risque de l'action (2006-2026, tableau ci-dessous).${temps} Vendre quand le seuil est tenu${NB}: ${regle}.`;
}
