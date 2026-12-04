// « Ce qu'aurait donné la méthode depuis 2006 » (docs/METHODE.md § 4.36) : la valeur du portefeuille de l'appli, frais compris,
// comparée au S&P 500. Courbes publiées par le laboratoire (model_runs « marge_risque », diagnostics.courbes).
import { useCallback } from "preact/hooks";
import { ChartBox, cssVar, Info } from "../components";
import { num, pct } from "../format";

interface Courbe { courbe: { dates: string[]; valeur: number[] }; perte_max?: number; rendement_net?: number; volatilite?: number }
export interface CourbesPassees { risque_15?: Courbe; sharpe_max?: Courbe; indice?: Courbe }

const SERIES: { k: keyof CourbesPassees; nom: string; couleur: string; pointille?: boolean }[] = [
  { k: "risque_15", nom: "Appli, limite 15 %", couleur: "--accent" },
  { k: "sharpe_max", nom: "Appli, meilleur ratio", couleur: "--info" },
  { k: "indice", nom: "S&P 500", couleur: "--muted", pointille: true },
];

export function CourbePassee({ c }: { c: CourbesPassees | null | undefined }) {
  const ref = c?.sharpe_max ?? c?.risque_15;
  const cfg = useCallback(() => {
    const dates = ref!.courbe.dates;
    return {
      type: "line",
      data: {
        labels: dates.map((d, i) => (i === 0 || d.slice(5, 7) === "01" ? d.slice(0, 4) : "")),
        datasets: SERIES.filter((s) => c?.[s.k]).map((s) => ({
          label: s.nom, data: c![s.k]!.courbe.valeur, borderColor: cssVar(s.couleur) || cssVar("--accent"), borderWidth: 2, pointRadius: 0,
          borderDash: s.pointille ? [5, 4] : undefined,
        })),
      },
      options: {
        scales: { y: { type: "logarithmic", ticks: { callback: (v: number) => num(v, 0) } } },
        plugins: {
          legend: { position: "bottom", labels: { color: cssVar("--muted"), boxWidth: 12 } },
          tooltip: { callbacks: { title: (its: any[]) => (its.length ? dates[its[0].dataIndex] : ""),
            label: (it: any) => `${it.dataset.label} : ${num(it.parsed.y, 0)}` } },
        },
      },
    };
  }, [c]);
  if (!ref) return <p class="hint">La courbe du passé sera publiée au prochain passage du laboratoire.</p>;
  return (
    <>
      <h3 class="h3">Ce qu'aurait donné la méthode depuis {ref.courbe.dates[0].slice(0, 4)}</h3>
      <ChartBox config={cfg} height={220} label="Valeur du portefeuille de l'appli et du S&P 500, base 100, échelle logarithmique" />
      <table class="table small">
        <thead><tr><th></th><th>Par an</th><th>Risque</th><th>Pire chute</th></tr></thead>
        <tbody>{SERIES.filter((s) => c?.[s.k]).map((s) => {
          const x = c![s.k]!;
          return (
            <tr><td>{s.nom}</td><td><b>{pct(x.rendement_net, 1)}</b></td><td>{pct(x.volatilite, 0, false)}</td>
              <td class="down">{pct(x.perte_max, 0)}</td></tr>
          );
        })}</tbody>
      </table>
      <p class="hint">Base 100 au départ, frais compris, dividendes compris, portefeuille révisé tous les 6 mois avec les règles de l'appli.
        <Info>Rejoué avec les titres qui étaient membres du S&P 500 à chaque date (anciens membres compris). Chaque révision n'utilise que
          les données disponibles à sa date. Échelle logarithmique : une même pente veut dire un même rendement en %. Le passé ne garantit pas
          l'avenir : c'est une vérification de la méthode, pas une promesse.</Info></p>
    </>
  );
}
