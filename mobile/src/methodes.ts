// Contrôle « toutes les méthodes jugées ensemble » (docs/METHODE.md § 4.57) : textes de la ligne de l'examen approfondi.
export const NOM_METHODE: Record<string, string> = {
  ia: "IA", hybride: "hybride", har: "HAR", vol_3m: "volatilité 3 mois", ewma: "EWMA", garch: "GARCH",
};

/** « HAR, hybride » ; `vide` si la liste est vide ou absente. */
export const listeMethodes = (l?: string[] | null, vide = "aucune"): string =>
  l?.length ? l.map((k) => NOM_METHODE[k] ?? k).join(", ") : vide;

/** Vert si l'hybride reste parmi les meilleures, rouge si l'alerte de deux mois de suite est levée, neutre sinon. */
export const tonEnsemble = (v: string): "good" | "bad" | "neutral" =>
  v.startsWith("hybride parmi") ? "good" : v.startsWith("à examiner") ? "bad" : "neutral";

/** Références pour lesquelles StepM ne dit pas la même chose que la règle en service. */
export const desaccords = (d: any): string[] =>
  Object.entries((d?.accord ?? {}) as Record<string, { accord?: boolean }>)
    .filter(([, a]) => a && a.accord === false).map(([k]) => NOM_METHODE[k] ?? k);
