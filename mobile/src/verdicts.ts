// Verdict de l'utilisateur sur une page « à vérifier » (docs/UX_2026-12.md § 35) : ce que la fiche affiche selon le verdict.
export type Verdict = "juste" | "faux";
export interface LigneVerdict { symbol: string; titre: string; verdict: Verdict }
interface Pres { source: string; titre: string | null }

/** Mode d'affichage d'une présentation :
 *  - « verifiee » : présentation vérifiée (Wikipédia ou écrite par Thésée) ;
 *  - « validee » : page à vérifier que l'utilisateur a jugée juste ;
 *  - « refusee » : page à vérifier jugée fausse (texte masqué, lien de recherche) ;
 *  - « a_verifier » : page à vérifier sans verdict ; « aucune » : aucune page trouvée. */
export function etatPresentation(p: Pres, verdict: Verdict | null | undefined): "verifiee" | "validee" | "refusee" | "a_verifier" | "aucune" {
  if (p.source !== "a_verifier") return "verifiee";
  if (!p.titre) return "aucune";
  return verdict === "juste" ? "validee" : verdict === "faux" ? "refusee" : "a_verifier";
}

/** Verdict de l'utilisateur pour la page affichée d'un titre. */
export function verdictDe(liste: LigneVerdict[] | null | undefined, symbol: string, titre: string | null): Verdict | null {
  if (!titre) return null;
  return liste?.find((v) => v.symbol === symbol && v.titre === titre)?.verdict ?? null;
}
