// Aide au passage d'ordres chez le courtier (Trade Republic n'a pas d'API publique :
// on prépare les ordres, on les copie et on ouvre l'appli du courtier).
import { Capacitor } from "@capacitor/core";
import { AppLauncher } from "@capacitor/app-launcher";
import { num } from "./format";
import type { Ordre } from "./strategy";

export const PAQUET_TRADE_REPUBLIC = "de.traderepublic.app";

/** Prix limite dans la devise choisie (Trade Republic cote les actions US en euros). */
export function limiteDevise(o: Ordre, devise: "EUR" | "USD", eurusd: number): number {
  return devise === "EUR" ? Math.round((o.limite / eurusd) * 100) / 100 : o.limite;
}

export function texteOrdre(o: Ordre, nom: string | undefined, devise: "EUR" | "USD", eurusd: number, fractions: boolean): string {
  const lim = limiteDevise(o, devise, eurusd);
  return `Acheter ${num(o.quantite, fractions ? 4 : 0)} ${o.symbol}${nom ? ` (${nom})` : ""} — limite ${num(lim, 2)} ${devise === "EUR" ? "€" : "$"}`
    + ` — ≈ ${num(o.montantEur, 2)} €`;
}

export async function copier(texte: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(texte); return true; } catch { return false; }
}

/** Ouvre l'appli Trade Republic si elle est installée (Android), sinon le site web. */
export async function ouvrirTradeRepublic() {
  if (Capacitor.isNativePlatform()) {
    try {
      const { value } = await AppLauncher.canOpenUrl({ url: PAQUET_TRADE_REPUBLIC });
      if (value) { await AppLauncher.openUrl({ url: PAQUET_TRADE_REPUBLIC }); return; }
    } catch { /* repli web */ }
  }
  window.open("https://app.traderepublic.com", "_blank");
}

// ---------------------------------------------------------------------------
// Un ordre à la fois (docs/UX_2026-12.md § 60)
// ---------------------------------------------------------------------------

/** Quantité et prix limite, chacun seul, à la française et sans séparateur de milliers (à coller dans un champ du courtier). */
export function champsOrdre(o: Ordre, devise: "EUR" | "USD", eurusd: number, fractions: boolean): { quantite: string; limite: string } {
  const quantite = fractions ? o.quantite.toFixed(4).replace(/\.?0+$/, "") : String(Math.round(o.quantite));
  return { quantite: quantite.replace(".", ","), limite: limiteDevise(o, devise, eurusd).toFixed(2).replace(".", ",") };
}

export const CLE_AVANCEMENT = "thesee:ordre-par-ordre:v1";
export interface Avancement { cle: string; jour: string; index: number }

/** Les ordres d'un plan, résumés : l'avancement est oublié dès qu'un titre, une quantité ou une limite change. */
export const signatureOrdres = (ordres: Pick<Ordre, "symbol" | "quantite" | "limite">[]): string =>
  ordres.map((o) => `${o.symbol}:${o.quantite}:${o.limite}`).join("|");

const jourLocal = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Avancement gardé sur le téléphone pour ces ordres et ce jour ; sinon, on repart du premier ordre. */
export function lireAvancement(cle: string, maintenant = new Date()): Avancement {
  const jour = jourLocal(maintenant);
  try {
    const a = JSON.parse(localStorage.getItem(CLE_AVANCEMENT) ?? "null") as Avancement | null;
    if (a && a.cle === cle && a.jour === jour && Number.isInteger(a.index) && a.index >= 0) return a;
  } catch { /* avancement illisible : on repart du début */ }
  return { cle, jour, index: 0 };
}

export function ecrireAvancement(a: Avancement): void {
  try { localStorage.setItem(CLE_AVANCEMENT, JSON.stringify(a)); } catch { /* stockage plein ou interdit */ }
}
