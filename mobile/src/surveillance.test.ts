import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Passage } from "./surveillance";

// Environnement de test sans navigateur : localStorage et événements simulés
const stock = new Map<string, string>();
const stockage = { getItem: (k: string) => stock.get(k) ?? null, setItem: (k: string, v: string) => { stock.set(k, v); },
  removeItem: (k: string) => { stock.delete(k); }, clear: () => stock.clear() };
vi.stubGlobal("localStorage", stockage);
vi.stubGlobal("dispatchEvent", () => true);
const { actionsCitees, analyser, estAbandon, lireBilan, marquerProblemesVus, problemes, problemesNonVus, SURVEILLES,
  verifierWorkflows } = await import("./surveillance");

const sync = SURVEILLES.find((w) => w.fichier === "sync.yml")!;
const mobile = SURVEILLES.find((w) => w.fichier === "mobile.yml")!;
const maintenant = new Date("2026-12-12T12:00:00Z");
const p = (jour: string, conclusion: string | null, extra: Partial<Passage> = {}): Passage =>
  ({ id: Number(jour.replace(/\D/g, "")), event: "workflow_dispatch", status: "completed", conclusion, created_at: `${jour}T21:30:00Z`,
    html_url: `https://github.com/x/actions/runs/${jour}`, ...extra });
// Message réel relevé le 12/12/2026 dans le workflow de l'appli
const NODE20 = { annotation_level: "warning", title: "", message: "Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/download-artifact@v5, actions/upload-artifact@v4, softprops/action-gh-release@v2. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/" };
const PROJET = { annotation_level: "warning", message: "APK non publié : l'appli a changé sur main depuis cette construction." };

describe("analyser un workflow (UX § 56)", () => {
  it("en ordre : dernier passage réussi et récent, sans avertissement d'abandon", () => {
    const c = analyser(sync, [p("2026-12-11", "success")], [PROJET], maintenant);
    expect(c.etat).toBe("ok");
    expect(c.phrase).toBeNull();
  });
  it("en panne : le dernier passage terminé a échoué (les annulés ne comptent pas)", () => {
    const c = analyser(sync, [p("2026-12-12", "cancelled"), p("2026-12-11", "failure"), p("2026-12-10", "success")], [], maintenant);
    expect(c.etat).toBe("panne");
    expect(c.phrase).toContain("a échoué");
    expect(c.lien).toContain("2026-12-11");
  });
  it("en panne : plus de passage réussi depuis le délai (tâches planifiées suspendues)", () => {
    expect(analyser(sync, [p("2026-12-07", "success")], [], maintenant).etat).toBe("panne");      // 4,6 jours > 4
    expect(analyser(sync, [p("2026-12-09", "success")], [], maintenant).etat).toBe("ok");
    expect(analyser(mobile, [p("2025-01-01", "success")], [], maintenant).etat).toBe("ok");       // pas de rythme fixe
  });
  it("entretien à prévoir : passage réussi mais abandon annoncé par GitHub, actions citées", () => {
    const c = analyser(mobile, [p("2026-12-11", "success")], [NODE20, PROJET], maintenant);
    expect(c.etat).toBe("entretien");
    expect(c.raison).toContain("softprops/action-gh-release@v2");
    expect(c.phrase).toContain("docs/ENTRETIEN.md § 1");
  });
  it("entretien à prévoir : le secours tourne mais plus aucun lancement par Supabase depuis 4 jours (UX § 59)", () => {
    const secours = (jour: string) => p(jour, "success", { event: "schedule" });
    const c = analyser(sync, [secours("2026-12-11"), secours("2026-12-10"), secours("2026-12-09"), p("2026-12-07", "success")], [],
      maintenant);
    expect(c.etat).toBe("entretien");
    expect(c.raison).toContain("GH_DISPATCH_TOKEN");
    expect(c.phrase).toContain("Supabase › Edge Functions › Secrets");
    // Aucun lancement dans la liste : même constat
    expect(analyser(sync, [secours("2026-12-11"), secours("2026-12-10")], [], maintenant).etat).toBe("entretien");
    // Un lancement récent, même annulé ou en cours, prouve que le jeton marche
    expect(analyser(sync, [secours("2026-12-11"), p("2026-12-10", "cancelled")], [], maintenant).etat).toBe("ok");
    expect(analyser(sync, [p("2026-12-12", null, { status: "in_progress" }), secours("2026-12-11")], [], maintenant).etat).toBe("ok");
    // Du vendredi 16 h 30 au lundi 10 h (New York), il s'écoule moins de 4 jours
    expect(analyser(sync, [secours("2026-12-11"), p("2026-12-08", "success")], [], maintenant).etat).toBe("ok");
    // Les autres workflows planifiés ne sont pas lancés par Supabase ; une panne passe avant
    const labo = SURVEILLES.find((w) => w.fichier === "experiences.yml")!;
    expect(analyser(labo, [secours("2026-12-02")], [], maintenant).etat).toBe("ok");
    expect(analyser(sync, [p("2026-12-11", "failure", { event: "schedule" })], [], maintenant).etat).toBe("panne");
  });
  it("les passages de PR sont ignorés ; sans passage, panne seulement pour un workflow à rythme fixe", () => {
    expect(analyser(sync, [p("2026-12-11", "failure", { event: "pull_request" })], [], maintenant).etat).toBe("panne");
    expect(analyser(mobile, [], [], maintenant).etat).toBe("inconnu");
  });
  it("avertissements : abandons de GitHub seulement, actions extraites", () => {
    expect(estAbandon(NODE20)).toBe(true);
    expect(estAbandon(PROJET)).toBe(false);
    expect(estAbandon({ ...NODE20, annotation_level: "notice" })).toBe(false);
    expect(actionsCitees([NODE20, PROJET])).toEqual(["actions/download-artifact@v5", "actions/upload-artifact@v4", "softprops/action-gh-release@v2"]);
  });
});

describe("vérification et signal dans les Nouveautés", () => {
  beforeEach(() => stock.clear());
  afterEach(() => vi.stubGlobal("fetch", undefined));

  const reponses = (echec = false) => vi.fn(async (url: string) => {
    if (echec) return { ok: false, status: 403, json: async () => ({}) };
    if (url.includes("/workflows/mobile.yml/runs")) return { ok: true, json: async () => ({ workflow_runs: [p("2026-12-11", "success")] }) };
    if (url.includes("/runs?")) return { ok: true, json: async () => ({ workflow_runs: [p("2026-12-11", "success")] }) };
    if (url.includes("/jobs")) return { ok: true, json: async () => ({ jobs: [{ id: url.includes("/runs/20261211/") ? 1 : 2 }] }) };
    if (url.includes("/check-runs/")) return { ok: true, json: async () => [NODE20] };
    return { ok: false, status: 404, json: async () => ({}) };
  });

  it("vérifie au plus toutes les 6 heures, garde les derniers constats si GitHub ne répond pas", async () => {
    const f = reponses();
    vi.stubGlobal("fetch", f);
    const b = await verifierWorkflows(false, maintenant);
    expect(b.constats).toHaveLength(SURVEILLES.length);
    const n = f.mock.calls.length;
    await verifierWorkflows(false, new Date(maintenant.getTime() + 3600e3));
    expect(f.mock.calls.length).toBe(n);                               // relu sur le téléphone
    vi.stubGlobal("fetch", reponses(true));
    const b2 = await verifierWorkflows(true, new Date(maintenant.getTime() + 7 * 3600e3));
    expect(b2.erreur).toContain("403");
    expect(b2.constats).toEqual(b.constats);
  });

  it("un problème compte comme nouveau jusqu'à l'ouverture des Nouveautés", async () => {
    vi.stubGlobal("fetch", reponses());
    await verifierWorkflows(true, maintenant);
    const n = problemes(lireBilan()).length;
    expect(n).toBeGreaterThan(0);
    expect(problemesNonVus()).toBe(n);
    marquerProblemesVus();
    expect(problemesNonVus()).toBe(0);
  });
});
