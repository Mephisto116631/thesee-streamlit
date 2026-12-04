// Graphique des scénarios de marché bull / flat / bear (docs/METHODE.md § 4.35).
import { useCallback } from "preact/hooks";
import { ChartBox, cssVar, Info } from "../components";
import { num, pct } from "../format";
import type { Courbes, Scenarios } from "../scenarios";

/** Libellé de l'axe : « 0 », « 3 m », « 1 an », « 2 ans »… sans surcharger les longs horizons. */
function etiquette(m: number, total: number): string {
  if (m === 0) return "0";
  if (m % 12 === 0) return `${m / 12} an${m > 12 ? "s" : ""}`;
  return total <= 12 && m % 3 === 0 ? `${m} m` : "";
}

export function CourbesScenarios({ c, sc, montant, hauteur = 200, label, objet = "cette action" }: {
  c: Courbes; sc: Scenarios; montant: number; hauteur?: number; label: string;
  objet?: string;   // « ce portefeuille » ou « cette action »
}) {
  const fin = c.mois.length - 1;
  const cfg = useCallback(() => ({
    type: "line",
    data: {
      labels: c.mois.map((m) => etiquette(m, fin)),
      datasets: [
        { label: "écart propre bas", data: c.bandeBasse, borderWidth: 0, pointRadius: 0, backgroundColor: cssVar("--band") },
        { label: "Écart propre (±1 σ)", data: c.bandeHaute, borderWidth: 0, pointRadius: 0, fill: "-1", backgroundColor: cssVar("--band") },
        { label: "Bull", data: c.hausse, borderColor: cssVar("--up"), borderWidth: 2, pointRadius: 0 },
        { label: "Flat", data: c.flat, borderColor: cssVar("--muted"), borderWidth: 2, pointRadius: 0, borderDash: [5, 4] },
        { label: "Bear", data: c.baisse, borderColor: cssVar("--down"), borderWidth: 2, pointRadius: 0 },
      ],
    },
    options: {
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: true, filter: (it: any) => it.datasetIndex >= 2,
          callbacks: {
            title: (its: any[]) => (its.length ? (its[0].dataIndex === 0 ? "Aujourd'hui" : `Dans ${its[0].dataIndex} mois`) : ""),
            label: (it: any) => `${it.dataset.label} : ${num(it.parsed.y, 0)} €`,
          },
        },
      },
    },
  }), [c]);
  const ligne = (nom: string, cls: string, v: number[], rMarche: number, r: number) => (
    <div class={`scen ${cls}`}>
      <span class="scen-nom">{nom}</span>
      <small class="muted">marché {pct(rMarche, 0)}</small>
      <b>{num(v[fin], 0)} €</b>
      <small class={v[fin] >= montant ? "up" : "down"}>{v[fin] >= montant ? "+" : ""}{num(v[fin] - montant, 0)} €</small>
      <small class="muted">{pct(r, 1)} par an</small>
    </div>
  );
  return (
    <>
      <ChartBox config={cfg} height={hauteur} label={label} />
      <div class="scens">
        {ligne("Bull", "bull", c.hausse, sc.hausse, c.rendements.hausse)}
        {ligne("Flat", "flat", c.flat, sc.flat, c.rendements.flat)}
        {ligne("Bear", "bear", c.baisse, sc.baisse, c.rendements.baisse)}
      </div>
      <p class="hint">Bêta {num(c.beta, 2)} : quand le marché bouge de 10 %, {objet} bouge d'environ {num(10 * c.beta, 0)} %.
        Zone grise : son écart propre (±{pct(c.volPropre, 0, false)}/an), ce qui ne vient pas du marché.
        <Info>Scénarios « et si… », pas des prévisions : on fixe la rentabilité du S&P 500 (réglable dans les Paramètres) et chaque action suit le marché
          selon son bêta mesuré sur 3 ans (CAPM : taux sans risque + bêta × (marché − taux sans risque)). La zone grise autour du scénario flat
          montre l'écart propre au titre (±1 écart-type, environ 2 chances sur 3 si seul cet écart jouait). Les probabilités sont dans
          « Probabilités (Monte Carlo) ».</Info></p>
    </>
  );
}
