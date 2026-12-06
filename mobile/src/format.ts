import { infoMarche } from "./marche";
export const pct = (v: number | null | undefined, d = 1, signed = true) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  // Arrondi d'abord : évite « -0 % » / « +0 % » pour une variation quasi nulle
  const r = Math.round(v * 100 * 10 ** d) / 10 ** d || 0;
  return `${signed && r > 0 ? "+" : ""}${r.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })} %`;
};

export const num = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v)
    ? "—"
    : v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });

/** Cours d'un titre, dans la devise du marché choisi ($ aux États-Unis, € en Europe). */
export const prix = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${num(v, 2)} ${infoMarche().devise}`);

export function dateFr(iso: string | null | undefined, avecHeure = false): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("fr-FR", avecHeure
    ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
    : { day: "numeric", month: "short", year: "numeric" });
}

/** « juil. 2023 » : mois et année d'une date ISO (« — » si absente). */
export function moisAn(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("fr-FR", { month: "short", year: "numeric" });
}

export function ilYA(iso: string | null | undefined): string {
  if (!iso) return "jamais";
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 60) return `il y a ${min} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `il y a ${h} h`;
  return `il y a ${Math.round(h / 24)} jours`;
}

export const signClass = (v: number | null | undefined) =>
  v === null || v === undefined ? "" : v > 0 ? "up" : v < 0 ? "down" : "";

/** Corrélation ou IC affiché en % (0,077 -> « 7,7 % »). */
export const corr = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d })} %`;
/** Spread en points de base affiché en % (305 pb -> « 3,05 % »). */
export const pb = (v: number | null | undefined) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${(v / 100).toLocaleString("fr-FR", { maximumFractionDigits: 2, minimumFractionDigits: 2 })} %`;
/** Rentabilité obtenue pour 1 % de risque (volatilité) : 12 % de rendement pour 15 % de risque -> « 0,80 % ». Plus haut = mieux. */
export const ratioPct = (rendement: number, vol: number) => `${num(rendement / Math.max(vol, 1e-9), 2)} %`;
/** Ratio de Sharpe : (rentabilité − taux sans risque) ÷ volatilité. Ce que le risque rapporte en plus d'un placement sans risque. */
export const sharpe = (rendement: number, vol: number, rf: number) => (rendement - rf) / Math.max(vol, 1e-9);
