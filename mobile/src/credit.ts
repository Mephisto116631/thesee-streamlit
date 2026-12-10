// Crédit : période de comparaison au choix (docs/METHODE.md § 4.69, docs/UX_2026-12.md § 38) et humeur du marché qui la suit.
import { useEffect, useState } from "preact/hooks";
import { zoneIndex } from "./ranges";

export type Cran = "6m" | "1a" | "serie" | "5a" | "10a" | "20a";
// Du plus ancien au plus récent (UX § 38) : le curseur se lit de gauche à droite jusqu'à « aujourd'hui ». « −3 ans » est la série
// High Yield entière (depuis juil. 2023 aux États-Unis, déc. 2023 pour la zone euro) ; la phrase sous le curseur donne la date exacte.
export const CRANS: { k: Cran; label: string }[] = [
  { k: "20a", label: "−20 ans" }, { k: "10a", label: "−10 ans" }, { k: "5a", label: "−5 ans" },
  { k: "serie", label: "−3 ans" }, { k: "1a", label: "−1 an" }, { k: "6m", label: "−6 mois" },
];
export interface CranCredit { pct: number; bp: number; depuis: string; serie: "hy" | "baa" }
export interface MesureCredit extends CranCredit { cran: Cran; repli: boolean }
type Vue = { credit_horizons?: Partial<Record<Cran, CranCredit>> | null; hy_pct_10y?: number | null; hy_spread_bp?: number | null;
  credit_depuis?: string | null } | null | undefined;

/** Mesure du crédit au cran choisi. Repli sur l'ancien rang (toute la série High Yield) tant que le serveur n'a pas publié les
 *  crans : `repli` le signale si un autre cran était demandé. */
export function creditChoisi(o: Vue, cran: Cran): MesureCredit | null {
  const c = o?.credit_horizons?.[cran];
  if (c && c.pct != null) return { ...c, cran, repli: false };
  if (o?.hy_pct_10y == null || o.hy_spread_bp == null) return null;
  return { pct: o.hy_pct_10y, bp: o.hy_spread_bp, depuis: o.credit_depuis ?? "", serie: "hy", cran: "serie", repli: cran !== "serie" };
}

/** Humeur du marché (UX §§ 34 et 36) : chaque indicateur vaut 0 (calme), 1 (normal) ou 2 (au plus haut) ; indicateur absent = 1.
 *  pctVolZone (Europe, METHODE § 4.71) : rang de la nervosité du marché européen depuis 2007 ; s'il est donné, il remplace le VIX. */
export function calculerHumeur(vix: number | null | undefined, pctCredit: number | null | undefined, ma200: number | null | undefined,
                               pctVolZone?: number | null) {
  const zv = pctVolZone != null ? zoneIndex("vol_zone_pct", pctVolZone) : zoneIndex("vix", vix);
  const zc = zoneIndex("spread_pct", pctCredit);
  const zt: 0 | 1 | 2 | null = ma200 == null ? null : ma200 < 40 ? 2 : ma200 > 60 ? 0 : 1;
  const tension = (zv ?? 1) + (zc ?? 1) + (zt ?? 1);
  const mot: "Calme" | "Normal" | "Tendu" = tension <= 1 ? "Calme" : tension <= 3 ? "Normal" : "Tendu";
  return { zv, zc, zt, tension, mot };
}

// Le cran choisi vaut pour l'Accueil et l'onglet Risque, sur les deux marchés (réglage d'affichage, pas une hypothèse du calcul)
const KEY = "thesee:credit:cran:v1";
const EVT = "thesee:credit";
export function lireCran(): Cran {
  try {
    const v = localStorage.getItem(KEY);
    return CRANS.some((c) => c.k === v) ? (v as Cran) : "serie";
  } catch { return "serie"; }
}
export function ecrireCran(c: Cran) {
  try { localStorage.setItem(KEY, c); } catch { /* ignore */ }
  window.dispatchEvent(new Event(EVT));
}
export function useCran(): [Cran, (c: Cran) => void] {
  const [c, setC] = useState<Cran>(lireCran);
  useEffect(() => {
    const maj = () => setC(lireCran());
    window.addEventListener(EVT, maj);
    return () => window.removeEventListener(EVT, maj);
  }, []);
  return [c, (n) => { setC(n); ecrireCran(n); }];
}

/** Nervosité du marché européen (§ 4.71) en une phrase, pour l'Accueil et l'onglet Risque. */
export function texteVolZone(vz: { valeur: number; pct: number; source: string; depuis: string }, moisAn: (d: string) => string,
                             num: (x: number, d: number) => string): string {
  const rang = `plus haut que ${num(vz.pct, 0)} % des jours depuis ${moisAn(vz.depuis)}`;
  return vz.source === "vstoxx"
    ? `VSTOXX ${num(vz.valeur, 1)} : la volatilité que le marché des options anticipe pour l'Euro Stoxx 50 sur le prochain mois, ${rang}.`
    : `Euro Stoxx 50 : volatilité réelle du dernier mois ${num(vz.valeur, 0)} % par an, ${rang}. C'est un substitut : le VSTOXX, `
      + "qui anticipe le mois à venir, n'est pas disponible gratuitement.";
}
