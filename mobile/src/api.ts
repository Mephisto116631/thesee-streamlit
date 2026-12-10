// Accès aux données — LECTURE SEULE. Clé "anon" publique, protégée par RLS
// (supabase_schema.sql) : impossible d'écrire avec. Toutes les tables sont
// pré-calculées par le cron (publish.py).
import { createClient } from "@supabase/supabase-js";
import { App as CapApp } from "@capacitor/app";
import { Browser } from "@capacitor/browser";
import { Capacitor } from "@capacitor/core";
import { adresseRetourWeb, analyserRetour, RETOUR_GOOGLE } from "./auth";
import type { LaboVol } from "./fiabilite";
import type { Exemple } from "./explorateur";
import { definirTauxMarche } from "./settings";
import { cleMarche, definirRepere, infoMarche, lireMarche, type Marche } from "./marche";

const URL = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const KEY = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;
export const configured = Boolean(URL && KEY);
// Session conservée sur le téléphone : nécessaire pour « Mes positions » (connexion).
// Les autres données restent publiques en lecture seule (RLS).
const sb = configured ? createClient(URL!, KEY!, {
  // PKCE : la connexion Google revient avec un code (?code=…) échangé contre une session (APK et PWA)
  auth: { persistSession: true, autoRefreshToken: true, storageKey: "thesee-auth", flowType: "pkce", detectSessionInUrl: true },
}) : null;

export interface Snapshot {
  symbol: string; nom: string; secteur: string; indice: string; is_etf: boolean; date: string;
  close: number; chg_1d: number | null; chg_5d: number | null; chg_20d: number | null; chg_1y: number | null;
  rsi_14: number | null; volatility: number | null; pct_vs_ma50: number | null; pct_vs_ma200: number | null;
  high_52w: number | null; low_52w: number | null;
  roe: number | null; margin: number | null; ev_ebitda: number | null; debt_eq: number | null;
  z_score: number | null; rating_sp: string | null;
  vol_ia?: number | null;   // volatilité prévue par l'IA de risque (6 mois), publiée seulement si probante
  pays?: string | null;     // Europe : pays du siège (éligibilité au PEA, docs/METHODE.md § 4.40)
  // Comptes officiels déposés à la SEC (mis à jour chaque semaine)
  bpa_sec?: number | null; vc_action_sec?: number | null; roe_sec?: number | null; rentabilite_brute?: number | null;
  endettement?: number | null; part_encaissee?: number | null; comptes_date?: string | null;
}
export interface SectorMedian {
  secteur: string; n: number; chg_20d: number | null; chg_1y: number | null; rsi_14: number | null;
  volatility: number | null; roe: number | null; margin: number | null; ev_ebitda: number | null; debt_eq: number | null;
  per?: number | null; cours_vc?: number | null; roe_sec?: number | null; rentabilite_brute?: number | null;
  endettement?: number | null; part_encaissee?: number | null;
  poids_indice?: number | null;   // poids estimé du secteur dans le S&P 500 (METHODE § 4.55)
}
export interface Experience {
  id: number; lot: string; nom: string; horizon: string; description: string | null;
  ic: number | null; t_stat: number | null; seuil_t_global: number | null; n_essais: number | null;
  verdict: string; regimes: { hausse?: { ic: number | null }; baisse?: { ic: number | null } } | null;
  ic_base: number | null; cree_le: string;
}
export interface ModelRun {
  kind: string; // "horizon_court" | "horizon_6m" | "horizon_1a" | "risque_volatilite_reel" | "marge_risque"…
  trained_at: string; accuracy: number | null; baseline: number | null;
  gain_pts: number | null; verdict: "aucun" | "bruit" | "signal";
  importance: { feature: string; label: string; importance: number }[];
  diagnostics: any;
}
export interface Overview {
  date: string; vix: number | null; vix_regime: number | null;
  hy_spread_bp: number | null; hy_pct_10y: number | null; hy_min_10y: number | null; hy_med_10y: number | null; hy_max_10y: number | null;
  ig_spread_bp: number | null; ig_pct_10y: number | null; ig_min_10y: number | null; ig_med_10y: number | null; ig_max_10y: number | null;
  credit_depuis?: string | null;   // début de la fenêtre du rang et de la fourchette (FRED : ~3 ans), METHODE § 4.50
  // METHODE § 4.69 : rang du crédit pour chaque cran du curseur (6 mois à 20 ans ; au-delà de la série High Yield, écart Baa)
  credit_horizons?: Partial<Record<import("./credit").Cran, import("./credit").CranCredit>> | null;
  // METHODE § 4.71 (Europe) : nervosité du marché européen ; le VSTOXX, sinon la volatilité réelle de l'Euro Stoxx 50 sur 1 mois
  vol_zone?: { valeur: number; pct: number; source: "vstoxx" | "stoxx50_realisee"; depuis: string; date?: string } | null;
  pct_above_ma50: number | null; pct_above_ma200: number | null; n_hausse_1d: number; n_baisse_1d: number;
  eurusd?: number | null;
}
export interface LigneReco { symbol: string; nom: string; secteur: string | null; poids: number; rendement_1y: number; volatilite: number }
export interface PortefeuilleReco {
  date: string; methode: string; updated_at: string;
  lignes: LigneReco[];
  stats: { rendement_1y: number; volatilite: number; sharpe: number | null; perte_max: number; poids_secteur_max: number; secteur_principal: string;
    rendement_attendu?: number; volatilite_attendue?: number };
  frontiere?: { cible: number; rendement: number; volatilite: number; sharpe: number | null; lignes: { symbol: string; poids: number }[] }[];
  titres?: Record<string, { nom: string; secteur: string | null; prix: number | null; rendement_1y: number; volatilite: number; vol_ia?: number }>;
  univers?: { symbols: string[]; mu_hist: number[]; beta: number[]; cov: number[][]; jours: number } | null;   // ancien format (≤ PR #24)
  univers_facteurs?: { symbols: string[]; mu_hist: number[]; beta: number[]; facteurs: number[][]; idio: number[]; jours: number;
    taux_sans_risque?: number | null; taux_sans_risque_date?: string | null;
    hors_sp500?: import("./optim").HorsIndice | null;
    marche?: { code: string; indice: string; indice_crises: string; vol_implicite: string; survivants_seulement: boolean } | null } | null;
}
export interface ScoreHorizon { symbol: string; horizon: "court" | "6m" | "1a"; score: number; date: string }
export interface SyncLog { started_at: string; finished_at: string | null; status: string; message: string | null;
  progression?: number | null; etape?: string | null }
export interface PricePoint { symbol: string; date: string; close: number }
export interface SpreadPoint { serie_id: string; date: string; valeur: number }

// ---------------------------------------------------------------------------
// Cache local : la dernière réponse de chaque requête est gardée sur le
// téléphone -> l'appli s'ouvre instantanément et reste consultable hors ligne.
// ---------------------------------------------------------------------------
export const CACHE_PREFIX = "thesee:v1:";
interface Cached<T> { at: number; data: T }

function readCache<T>(key: string): Cached<T> | null {
  try {
    const s = localStorage.getItem(CACHE_PREFIX + key);
    return s ? (JSON.parse(s) as Cached<T>) : null;
  } catch { return null; }
}
function writeCache<T>(key: string, data: T) {
  try { localStorage.setItem(CACHE_PREFIX + key, JSON.stringify({ at: Date.now(), data })); } catch { /* quota */ }
}

export interface Result<T> { data: T; fromCache: boolean; cachedAt?: number; error?: string }

async function cached<T>(key: string, fetcher: () => Promise<T>, fallback: T): Promise<Result<T>> {
  const c = readCache<T>(key);
  if (!sb) return { data: c?.data ?? fallback, fromCache: true, cachedAt: c?.at, error: "Appli non configurée (URL/clé Supabase absentes du build)." };
  try {
    const data = await fetcher();
    writeCache(key, data);
    return { data, fromCache: false };
  } catch (e: any) {
    return { data: c?.data ?? fallback, fromCache: true, cachedAt: c?.at, error: e?.message ?? String(e) };
  }
}

/** Lit toutes les lignes (PostgREST renvoie 1000 lignes max par requête). */
async function selectAll<T>(build: (from: number, to: number) => PromiseLike<{ data: T[] | null; error: any }>): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; from < 500_000; from += 1000) { // garde-fou : jamais de boucle infinie
    const { data, error } = await build(from, from + 999);
    if (error) throw new Error(error.message);
    out.push(...(data ?? []));
    if (!data || data.length < 1000) return out;
  }
  return out;
}

// Données propres au marché choisi (bouton USA | Europe, marche.ts) : tables suffixées « _eu » et ligne id 2 pour l'Europe,
// clés de cache à part. Les données des États-Unis gardent leurs tables et leurs clés d'avant.
/** Essais du marché affiché : les noms européens finissent par « _eu » (experiences.py, § 4.47). */
export function duMarche<T extends { nom: string }>(lignes: T[], m: Marche = lireMarche()): T[] {
  return lignes.filter((r) => r.nom.endsWith("_eu") === (m === "eu"));
}
export const sansSuffixe = (nom: string) => nom.replace(/_eu$/, "");

/** Clé des présentations « à vérifier » (presentations.py, PREFIXE_AV). */
export const PREFIXE_AV = "a_verifier:";

export const api = {
  // m : marché lu (par défaut celui du bouton) ; l'onglet Analyse (crédit, Z-Score) lit toujours les États-Unis
  snapshot: (m: Marche = lireMarche()) => cached<Snapshot[]>(cleMarche("snapshot", m),
    () => selectAll((a, b) => sb!.from(`titres_snapshot${infoMarche(m).suffixe}`).select("*").order("symbol").range(a, b)), []),

  medians: () => cached<SectorMedian[]>(cleMarche("medians"),
    () => selectAll((a, b) => sb!.from(`sector_medians${infoMarche().suffixe}`).select("*").range(a, b)), []),

  overview: (m: Marche = lireMarche()) => cached<Overview | null>(cleMarche("overview", m), async () => {
    const { data, error } = await sb!.from("market_overview").select("*").eq("id", infoMarche(m).id).maybeSingle();
    if (error) throw new Error(error.message);
    return data as Overview | null;
  }, null),

  models: () => cached<ModelRun[]>("models", async () => {
    const { data, error } = await sb!.from("model_runs").select("*");
    if (error) throw new Error(error.message);
    return (data ?? []) as ModelRun[];
  }, []),

  /** Dernier résultat de chaque essai × horizon du marché affiché (vue derniers_essais, METHODE § 44) : une fenêtre des N
   *  dernières lignes perdait les essais faits une seule fois. Europe : essais « …_eu » ; États-Unis : les autres. */
  experiences: () => cached<Experience[]>(cleMarche("experiences"), async () => {
    const { data, error } = await sb!.from("derniers_essais")
      .select("id,lot,nom,horizon,description,ic,t_stat,seuil_t_global,n_essais,verdict,regimes:diagnostics->regimes,ic_base:diagnostics->ic_base,cree_le")
      .order("id", { ascending: false });
    if (error) throw new Error(error.message);
    return duMarche((data ?? []) as Experience[]);
  }, []),

  /** Révisions figées du portefeuille (1 à 2 fois par an), les plus récentes d'abord. */
  revisions: () => cached<import("./revision").Revision[]>(cleMarche("revisions"), async () => {
    const { data, error } = await sb!.from(`revisions_portefeuille${infoMarche().suffixe}`).select("date,univers_facteurs,titres,methode")
      .order("date", { ascending: false }).limit(3);
    if (error) throw new Error(error.message);
    return (data ?? []) as any;
  }, []),

  /** Examen approfondi de l'IA de volatilité : dernier résultat de chaque essai « examen_* ». */
  /** Dernier résultat de chaque examen du marché affiché (vue derniers_essais, METHODE § 44). Noms sans le suffixe
   *  européen : « examen_hybride » désigne l'examen du marché affiché. */
  examen: () => cached<{ nom: string; verdict: string; diagnostics: any; cree_le: string }[]>(cleMarche("examen"), async () => {
    const { data, error } = await sb!.from("derniers_essais").select("id,nom,verdict,diagnostics,cree_le")
      .like("nom", "examen%").order("id", { ascending: false });
    if (error) throw new Error(error.message);
    const vus = new Set<string>();
    return duMarche((data ?? []) as { nom: string; verdict: string; diagnostics: any; cree_le: string }[])
      .map((r) => ({ ...r, nom: sansSuffixe(r.nom) }))
      .filter((r) => (vus.has(r.nom) ? false : (vus.add(r.nom), true)));
  }, []),

  /** Dernier essai « nombre de lignes » (METHODE §§ 4.72 et 51, UX § 43) : mesuré aux États-Unis, lu aussi depuis l'onglet
   *  Europe ; seulement les mesures avec apports et la décision, pas tout le diagnostic. */
  essaiLignes: () => cached<{ avec_apports: Record<string, any> | null; decision: { choix?: number } | null; cree_le: string } | null>(
    "essai:examen_lignes", async () => {
      const { data, error } = await sb!.from("derniers_essais").select("avec_apports:diagnostics->avec_apports,decision:diagnostics->decision,cree_le")
        .eq("nom", "examen_lignes").order("id", { ascending: false }).limit(1).maybeSingle();
      if (error) throw new Error(error.message);
      return (data ?? null) as { avec_apports: Record<string, any> | null; decision: { choix?: number } | null; cree_le: string } | null;
    }, null),

  /** Présentation d'une entreprise (docs/UX_2026-12.md § 35) : deux phrases de Wikipédia, ou une ligne écrite pour un ETF. */
  // Groupe « À vérifier » (§ 35) : ligne sous la clé « a_verifier:SYMBOLE », lue seulement s'il n'y a pas de présentation vérifiée.
  presentation: (symbol: string) => cached<{ texte: string; langue: string; source: string; titre: string | null; url: string | null } | null>(
    `presentation:${symbol}`, async () => {
      const { data, error } = await sb!.from("presentations").select("symbol,texte,langue,source,titre,url")
        .in("symbol", [symbol, `${PREFIXE_AV}${symbol}`]);
      if (error) throw new Error(error.message);
      const lignes = (data ?? []) as any[];
      return lignes.find((x) => x.symbol === symbol) ?? lignes[0] ?? null;
    }, null),

  /** Mes verdicts sur les pages « à vérifier » (UX § 35, table verdicts_presentations ; vide sans connexion). */
  mesVerdicts: () => cached<import("./verdicts").LigneVerdict[]>("verdicts", async () => {
    if (!(await utilisateurCourant())) return [];
    const { data, error } = await sb!.from("verdicts_presentations").select("symbol,titre,verdict");
    if (error) throw new Error(error.message);
    return (data ?? []) as any;
  }, []),

  /** Titres dont la présentation est « à vérifier » (UX § 35) : le groupe du même nom dans « Quels titres bougent ? ». */
  presentationsAVerifier: () => cached<string[]>("presentations:a_verifier", async () => {
    const { data, error } = await sb!.from("presentations").select("symbol").eq("source", "a_verifier");
    if (error) throw new Error(error.message);
    return ((data ?? []) as any[]).map((x) => String(x.symbol).slice(PREFIXE_AV.length));
  }, []),

  /** Explorateur des mouvements (docs/METHODE.md § 4.64) : mesures d'un réglage. */
  explorateur: (cle: string) => cached<{ n: number; stats: any; calcule_le: string } | null>(`explorateur:${cle}`, async () => {
    const { data, error } = await sb!.from("explorateur_mouvements").select("n,stats,calcule_le").eq("cle", cle).maybeSingle();
    if (error) throw new Error(error.message);
    return (data as any) ?? null;
  }, null),

  /** Exemples vérifiables d'un réglage (§ 4.64), du plus récent au plus ancien. */
  exemples: (famille: string, cle: string) => cached<Exemple[]>(`exemples:${famille}:${cle}`, async () => {
    const { data, error } = await sb!.from("explorateur_exemples").select("date,symbol,mouvement,r5,r21,r63,a63")
      .eq("famille", famille).eq("cle", cle).order("date", { ascending: false });
    if (error) throw new Error(error.message);
    return (data ?? []) as Exemple[];
  }, []),

  /** Dernier examen de l'impôt des révisions sur le compte-titres (docs/METHODE.md § 4.45). */
  examenFiscal: () => cached<{ decision: any; cas: any; debut: string | null; cree_le: string } | null>("examen-fiscal", async () => {
    const { data, error } = await sb!.from("experiences").select("decision:diagnostics->decision,cas:diagnostics->cas,debut:diagnostics->>debut,cree_le")
      .eq("nom", "examen_fiscal").order("id", { ascending: false }).limit(1).maybeSingle();
    if (error) throw new Error(error.message);
    return (data as any) ?? null;
  }, null),

  /** Dernier backtest du portefeuille Hold (volatilité historique / 3 mois / IA). */
  backtestVol: () => cached<any | null>("backtest-vol", async () => {
    const { data, error } = await sb!.from("experiences").select("diagnostics,cree_le")
      .eq("nom", "backtest_volatilite_sharpe_max").order("id", { ascending: false }).limit(1).maybeSingle();
    if (error) throw new Error(error.message);
    return data ?? null;
  }, null),

  /** Dernier test de l'IA de volatilité à 6 mois + bilan en conditions réelles, du marché affiché
   *  (Europe : essais et suivi européens, METHODE § 4.49). */
  fiabiliteVol: () => cached<{ labo: LaboVol | null; run: ModelRun | null }>(cleMarche("fiabilite-vol"), async () => {
    const suffixe = infoMarche().suffixe;
    const [l, r] = await Promise.all([
      sb!.from("experiences").select("verdict,t_stat,seuil_t_global,cree_le,ic:diagnostics->ic_moyen,ic_base:diagnostics->ic_base,"
        + "gain:diagnostics->gain,part:diagnostics->part_dates_gagnantes,debut:diagnostics->debut_test")
        .eq("nom", `risque_volatilite${suffixe}`).eq("horizon", "6m").order("id", { ascending: false }).limit(1).maybeSingle(),
      sb!.from("model_runs").select("*").eq("kind", `risque_volatilite_reel${suffixe}`).maybeSingle(),
    ]);
    if (l.error) throw new Error(l.error.message);
    return { labo: (l.data ?? null) as LaboVol | null, run: (r.data ?? null) as ModelRun | null };
  }, { labo: null, run: null }),

  lastSync: () => cached<SyncLog | null>("sync", async () => {
    const { data, error } = await sb!.from("sync_log").select("*").order("started_at", { ascending: false }).limit(1).maybeSingle();
    if (error) throw new Error(error.message);
    return data as SyncLog | null;
  }, null),

  portefeuilleReco: () => cached<PortefeuilleReco | null>(cleMarche("reco"), async () => {
    const m = infoMarche();
    const { data, error } = await sb!.from("portefeuille_recommande").select("*").eq("id", m.id).maybeSingle();
    if (error) throw new Error(error.message);
    const u = (data as PortefeuilleReco | null)?.univers_facteurs;
    definirTauxMarche(u?.taux_sans_risque, u?.taux_sans_risque_date, m.code);   // taux du jour (§ 2.1 ; €STR en Europe)
    const mu = (u as { marche?: { vol_reference?: number; vol_reference_depuis?: string } } | undefined)?.marche;
    definirRepere(mu?.vol_reference, mu?.vol_reference_depuis, m.code);               // repère de risque européen (§ 4.48)
    return data as PortefeuilleReco | null;
  }, null),

  scores: (horizon: "court" | "6m" | "1a") => cached<ScoreHorizon[]>(`scores:${horizon}`,
    () => selectAll((a, b) => sb!.from("scores_horizon").select("*").eq("horizon", horizon).order("symbol").range(a, b)), []),


  prices: (symbols: string[]) => cached<PricePoint[]>(`prices:${[...symbols].sort().join(",")}`,
    () => selectAll((a, b) => sb!.from("price_history_1y").select("symbol,date,close")
      .in("symbol", symbols).order("symbol").order("date").range(a, b)), []),

  spreads: () => cached<SpreadPoint[]>("spreads",
    () => selectAll((a, b) => sb!.from("credit_spreads").select("serie_id,date,valeur")
      .gte("date", new Date(Date.now() - 3 * 365 * 864e5).toISOString().slice(0, 10))
      .order("serie_id").order("date").range(a, b)), []),
};

// Favoris (sur le téléphone uniquement)
const FAV_KEY = "thesee:favoris";
export function getFavoris(): string[] {
  try { return JSON.parse(localStorage.getItem(FAV_KEY) ?? "[]"); } catch { return []; }
}
export function toggleFavori(s: string): string[] {
  const f = getFavoris();
  const next = f.includes(s) ? f.filter((x) => x !== s) : [...f, s];
  try { localStorage.setItem(FAV_KEY, JSON.stringify(next)); } catch { /* ignore */ }
  return next;
}

/** Demande un nouveau calcul (synchro + ré-entraînement des modèles) via la fonction Supabase. */
export async function relancerCalcul(): Promise<{ ok: boolean; message: string }> {
  if (!sb) return { ok: false, message: "Appli non configurée." };
  const { data, error } = await sb.functions.invoke("relancer-calcul", { method: "POST" });
  if (error) {
    // Les réponses 4xx/5xx de la fonction contiennent un message lisible
    try {
      const corps = await (error as any).context?.json?.();
      if (corps?.message) return { ok: false, message: corps.message };
    } catch { /* ignore */ }
    return { ok: false, message: error.message };
  }
  return data as { ok: boolean; message: string };
}

// ---------------------------------------------------------------------------
// Compte et positions (table « positions », visibles uniquement par leur propriétaire)
// ---------------------------------------------------------------------------
export interface Position {
  id: string; symbol: string; quantite: number; prix_achat_eur: number | null;
  frais_eur: number; date_achat: string; note: string | null;
  compte?: "cto" | "pea";   // compte-titres (États-Unis) ou PEA (Europe) ; les anciennes positions sont sur le compte-titres
}

export async function utilisateurCourant(): Promise<{ email: string } | null> {
  if (!sb) return null;
  const { data } = await sb.auth.getSession();
  return data.session?.user?.email ? { email: data.session.user.email } : null;
}

export function surChangementSession(cb: () => void): () => void {
  if (!sb) return () => {};
  const { data } = sb.auth.onAuthStateChange(() => cb());
  return () => data.subscription.unsubscribe();
}

export async function connexion(email: string, motDePasse: string, creer: boolean): Promise<string | null> {
  if (!sb) return "Appli non configurée.";
  const r = creer
    ? await sb.auth.signUp({ email, password: motDePasse })
    : await sb.auth.signInWithPassword({ email, password: motDePasse });
  if (r.error) return r.error.message;
  if (creer && !r.data.session) return "Compte créé : confirme ton adresse avec le lien reçu par e-mail, puis connecte-toi.";
  return null;
}

export async function deconnexion() { await sb?.auth.signOut(); }

/** Connexion avec un compte Google (comme Sysiphe). APK : page Google dans le navigateur, retour par
 *  com.thesee.app://login-callback (voir ecouterRetourGoogle). PWA : la page part chez Google et revient. */
export async function connexionGoogle(): Promise<string | null> {
  if (!sb) return "Appli non configurée.";
  const natif = Capacitor.isNativePlatform();
  const { data, error } = await sb.auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: natif ? RETOUR_GOOGLE : adresseRetourWeb(location), skipBrowserRedirect: natif },
  });
  if (error) return error.message;
  if (natif && data.url) await Browser.open({ url: data.url });
  return null;
}

/** APK : au retour de Google, échange le code contre une session et ferme le navigateur. À appeler une fois au lancement. */
export function ecouterRetourGoogle(surErreur: (msg: string) => void = () => {}) {
  if (!sb || !Capacitor.isNativePlatform()) return;
  CapApp.addListener("appUrlOpen", async ({ url }) => {
    const r = analyserRetour(url);
    if (!r) return;
    Browser.close().catch(() => {});
    if (r.erreur) { surErreur(r.erreur); return; }
    const { error } = await sb!.auth.exchangeCodeForSession(r.code!);
    if (error) surErreur(error.message);
  }).catch(() => {});
}

/** Positions du compte du marché choisi (compte-titres pour les États-Unis, PEA pour l'Europe). */
export async function lirePositions(): Promise<Position[]> {
  const { data, error } = await sb!.from("positions").select("*").eq("compte", infoMarche().compte).order("date_achat", { ascending: false });
  if (error) throw new Error(error.message);
  return (data ?? []) as Position[];
}

export async function ajouterPositions(lignes: Omit<Position, "id">[]): Promise<string | null> {
  const compte = infoMarche().compte;
  const { error } = await sb!.from("positions").insert(lignes.map((l) => ({ compte, ...l })));
  return error ? error.message : null;
}

export async function modifierPosition(id: string, champs: Partial<Omit<Position, "id">>): Promise<string | null> {
  const { error } = await sb!.from("positions").update(champs).eq("id", id);
  return error ? error.message : null;
}

/** Verdict « juste » ou « faux » sur une page à vérifier (UX § 35) ; null efface le verdict. Renvoie le message d'erreur, sinon null. */
export async function ecrireVerdict(symbol: string, titre: string, verdict: "juste" | "faux" | null): Promise<string | null> {
  const { error } = verdict
    ? await sb!.from("verdicts_presentations").upsert({ symbol, titre, verdict }, { onConflict: "user_id,symbol,titre" })
    : await sb!.from("verdicts_presentations").delete().eq("symbol", symbol).eq("titre", titre);
  return error ? error.message : null;
}

export async function supprimerPosition(id: string): Promise<string | null> {
  const { error } = await sb!.from("positions").delete().eq("id", id);
  return error ? error.message : null;
}
