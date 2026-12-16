// Surveillance des calculs (docs/UX_2026-12.md § 56) : l'appli lit elle-même l'API publique de GitHub (dépôt public, sans clé),
// comme la mise à jour de l'APK, pour voir une panne des workflows ou un abandon annoncé (« Node.js 20 is deprecated »…).
// Elle ne dépend ni du cron ni de Supabase : elle voit aussi une panne du cron. Lecture au plus toutes les 6 heures.
import { useEffect, useState } from "preact/hooks";
import { DEPOT } from "./update";

export interface Surveille {
  fichier: string;            // .github/workflows/<fichier>
  nom: string;                // nom affiché
  bloque: string;             // ce qui s'arrête s'il casse
  delaiJours: number | null;  // au-delà, plus de passage réussi = panne (null : pas de rythme fixe)
  lanceParSupabase?: boolean; // passages du jour lancés par Supabase (workflow_dispatch, jeton GH_DISPATCH_TOKEN) : UX § 59
}

/** Au-delà, aucun passage lancé par Supabase alors que le secours tourne = jeton expiré (vendredi 16 h 30 → lundi 10 h : < 3 jours). */
export const DELAI_LANCEMENT_JOURS = 4;

export const SURVEILLES: Surveille[] = [
  { fichier: "sync.yml", nom: "Calcul quotidien", bloque: "les cours, le portefeuille et le risque ne sont plus mis à jour", delaiJours: 4,
    lanceParSupabase: true },
  { fichier: "experiences.yml", nom: "Laboratoire", bloque: "les re-tests mensuels (la volatilité prévue n'est publiée que si son dernier test est probant)", delaiJours: 35 },
  { fichier: "mobile.yml", nom: "Appli (APK et version web)", bloque: "les nouvelles versions de l'appli ne sont plus publiées", delaiJours: null },
  { fichier: "presentations.yml", nom: "Présentations des entreprises", bloque: "les présentations des titres ne sont plus rafraîchies", delaiJours: 35 },
  { fichier: "europe_donnees.yml", nom: "Univers européen", bloque: "la liste des titres de la zone euro n'est plus revue chaque trimestre", delaiJours: 100 },
];

export type Etat = "ok" | "entretien" | "panne" | "inconnu";

export interface Passage { id: number; event: string; status: string; conclusion: string | null; created_at: string; html_url: string }
export interface Annotation { annotation_level: string; message: string; title?: string | null }

export interface Constat {
  fichier: string; nom: string; etat: Etat;
  dernier: string | null;      // date du dernier passage terminé
  lien: string | null;         // passage concerné sur GitHub
  raison: string;              // en mots simples
  phrase: string | null;       // à donner à qui fait l'entretien, pour réparer
}

const ECHECS = new Set(["failure", "timed_out", "startup_failure", "action_required"]);
// Avertissement d'abandon venu de GitHub (et non un avertissement propre au projet, comme « APK non publié… »)
export const estAbandon = (a: Annotation) =>
  a.annotation_level === "warning" && /deprecat|no longer supported|will be removed|node\.js \d+/i.test(`${a.title ?? ""} ${a.message}`);

/** Actions citées dans un avertissement d'abandon (« … : actions/upload-artifact@v4, softprops/action-gh-release@v2. ») */
export function actionsCitees(annotations: Annotation[]): string[] {
  const out = new Set<string>();
  for (const a of annotations.filter(estAbandon)) for (const m of a.message.matchAll(/([\w.-]+\/[\w.-]+)@[\w.-]*\w/g)) out.add(m[0]);
  return [...out].sort();
}

/** État d'un workflow d'après ses derniers passages sur main (du plus récent au plus ancien) et les annotations du dernier. */
export function analyser(w: Surveille, passages: Passage[], annotations: Annotation[], maintenant = new Date()): Constat {
  const base = { fichier: w.fichier, nom: w.nom };
  const termines = passages.filter((p) => p.status === "completed" && p.event !== "pull_request" && p.conclusion !== "cancelled"
    && p.conclusion !== "skipped");
  const dernier = termines[0];
  if (!dernier) {
    return { ...base, etat: w.delaiJours == null ? "inconnu" : "panne", dernier: null, lien: null,
      raison: w.delaiJours == null ? "aucun passage récent" : "aucun passage terminé trouvé",
      phrase: w.delaiJours == null ? null : `Le workflow « ${w.nom} » ne tourne plus : regarde pourquoi et relance-le (docs/ENTRETIEN.md).` };
  }
  if (ECHECS.has(dernier.conclusion ?? "")) {
    return { ...base, etat: "panne", dernier: dernier.created_at, lien: dernier.html_url,
      raison: `le dernier passage a échoué : ${w.bloque}`,
      phrase: `Le workflow « ${w.nom} » a échoué (${dernier.html_url}) : trouve la cause et répare-le (docs/ENTRETIEN.md).` };
  }
  const reussi = termines.find((p) => p.conclusion === "success");
  const age = reussi ? (maintenant.getTime() - new Date(reussi.created_at).getTime()) / 864e5 : Infinity;
  if (w.delaiJours != null && age > w.delaiJours) {
    return { ...base, etat: "panne", dernier: dernier.created_at, lien: dernier.html_url,
      raison: `aucun passage réussi depuis plus de ${w.delaiJours} jours : ${w.bloque}`,
      phrase: `Le workflow « ${w.nom} » ne tourne plus depuis plus de ${w.delaiJours} jours : vérifie qu'il n'est pas suspendu par GitHub et relance-le (docs/ENTRETIEN.md).` };
  }
  if (w.lanceParSupabase) {
    // Un lancement manuel ou par Supabase, même annulé ou en cours, prouve que le jeton marche
    const lance = passages.find((p) => p.event === "workflow_dispatch");
    const ageLance = lance ? (maintenant.getTime() - new Date(lance.created_at).getTime()) / 864e5 : Infinity;
    if (ageLance > DELAI_LANCEMENT_JOURS) {
      return { ...base, etat: "entretien", dernier: dernier.created_at, lien: dernier.html_url,
        raison: `seul le passage de secours du soir tourne depuis plus de ${DELAI_LANCEMENT_JOURS} jours : les 3 passages du jour et le `
          + "bouton « Relancer le calcul » sont arrêtés (jeton GH_DISPATCH_TOKEN sans doute expiré)",
        phrase: "Les passages lancés par Supabase n'arrivent plus : le jeton GH_DISPATCH_TOKEN a sans doute expiré. Crée un nouveau "
          + "jeton GitHub (accès au seul dépôt thesee-streamlit, permission Actions : Read and write) et remplace le secret "
          + "GH_DISPATCH_TOKEN dans Supabase › Edge Functions › Secrets (README, « Relancer le calcul depuis l'appli »)." };
    }
  }
  const abandon = annotations.filter(estAbandon);
  if (abandon.length) {
    const cites = actionsCitees(annotations);
    return { ...base, etat: "entretien", dernier: dernier.created_at, lien: dernier.html_url,
      raison: `ça marche encore, mais GitHub annonce un abandon${cites.length ? ` (${cites.join(", ")})` : ""} : sans mise à jour, ${w.bloque} un jour`,
      phrase: `Le workflow « ${w.nom} » avertit d'un abandon à venir${cites.length ? ` (${cites.join(", ")})` : ""} : mets à jour les actions concernées (docs/ENTRETIEN.md § 1).` };
  }
  return { ...base, etat: "ok", dernier: dernier.created_at, lien: dernier.html_url, raison: "en ordre", phrase: null };
}

// ---------------------------------------------------------------------------
// Lecture de GitHub, mémoire sur le téléphone, signal « nouveau problème »
// ---------------------------------------------------------------------------
const API = `https://api.github.com/repos/${DEPOT}`;
const CLE = "thesee:surveillance:v1";
const CLE_VU = "thesee:surveillance:vu";
const EVENEMENT = "thesee:surveillance";
export const INTERVALLE_MS = 6 * 3600e3;

export interface Bilan { verifie_le: string; constats: Constat[]; erreur?: string }

const json = async (url: string) => {
  const r = await fetch(url, { headers: { Accept: "application/vnd.github+json" } });
  if (!r.ok) throw new Error(`GitHub a répondu ${r.status}`);
  return r.json();
};

async function constater(w: Surveille): Promise<Constat> {
  const d = await json(`${API}/actions/workflows/${w.fichier}/runs?branch=main&per_page=10&exclude_pull_requests=true`);
  const passages: Passage[] = d?.workflow_runs ?? [];
  const dernier = passages.find((p) => p.status === "completed" && p.event !== "pull_request" && p.conclusion === "success");
  let annotations: Annotation[] = [];
  if (dernier) {
    const jobs = (await json(`${API}/actions/runs/${dernier.id}/jobs?per_page=20`))?.jobs ?? [];
    for (const j of jobs) annotations = annotations.concat(await json(`${API}/check-runs/${j.id}/annotations`).catch(() => []));
  }
  return analyser(w, passages, annotations);
}

export function lireBilan(): Bilan | null {
  try { return JSON.parse(localStorage.getItem(CLE) ?? "null"); } catch { return null; }
}

/** Vérifie tous les workflows (ou relit la mémoire si la dernière vérification a moins de 6 heures, sauf `forcer`). */
export async function verifierWorkflows(forcer = false, maintenant = new Date()): Promise<Bilan> {
  const ancien = lireBilan();
  if (!forcer && ancien && !ancien.erreur && maintenant.getTime() - new Date(ancien.verifie_le).getTime() < INTERVALLE_MS) return ancien;
  let bilan: Bilan;
  try {
    bilan = { verifie_le: maintenant.toISOString(), constats: await Promise.all(SURVEILLES.map(constater)) };
  } catch (e) {
    // Réseau ou limite de GitHub : on garde les derniers constats connus, avec la raison
    bilan = { verifie_le: maintenant.toISOString(), constats: ancien?.constats ?? [], erreur: (e as Error).message };
  }
  try { localStorage.setItem(CLE, JSON.stringify(bilan)); } catch { /* stockage plein : rien de grave */ }
  try { dispatchEvent(new Event(EVENEMENT)); } catch { /* hors navigateur */ }
  return bilan;
}

/** Problèmes à signaler (panne, puis entretien) */
export const problemes = (b: Bilan | null): Constat[] =>
  (b?.constats ?? []).filter((c) => c.etat === "panne" || c.etat === "entretien")
    .sort((a, c) => (a.etat === c.etat ? 0 : a.etat === "panne" ? -1 : 1));

/** Empreinte d'un problème : un même problème vu une fois ne compte plus comme nouveau */
export const cleProbleme = (c: Constat) => `${c.fichier}|${c.etat}|${c.lien ?? ""}`;

export function problemesNonVus(b: Bilan | null = lireBilan()): number {
  let vus: string[] = [];
  try { vus = JSON.parse(localStorage.getItem(CLE_VU) ?? "[]"); } catch { /* rien vu */ }
  return problemes(b).filter((c) => !vus.includes(cleProbleme(c))).length;
}

export function marquerProblemesVus(b: Bilan | null = lireBilan()): void {
  try { localStorage.setItem(CLE_VU, JSON.stringify(problemes(b).map(cleProbleme))); } catch { /* ignore */ }
  try { dispatchEvent(new Event(EVENEMENT)); } catch { /* ignore */ }
}

/** Dernier bilan, redessiné à chaque vérification ou lecture */
export function useSurveillance(): { bilan: Bilan | null; nonVus: number } {
  const [, maj] = useState(0);
  useEffect(() => {
    const f = () => maj((x) => x + 1);
    addEventListener(EVENEMENT, f);
    return () => removeEventListener(EVENEMENT, f);
  }, []);
  const bilan = lireBilan();
  return { bilan, nonVus: problemesNonVus(bilan) };
}

/** Au lancement de l'appli : vérification silencieuse (au plus toutes les 6 heures) */
export function surveillerAuLancement() {
  verifierWorkflows().catch(() => null);
}
