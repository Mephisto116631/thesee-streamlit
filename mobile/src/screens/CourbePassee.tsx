// « Ce qu'aurait donné la méthode depuis 2006 » (docs/METHODE.md § 4.36) : la valeur du portefeuille de l'appli, frais compris,
// comparée au S&P 500. Courbes publiées par le laboratoire (model_runs « marge_risque », diagnostics.courbes).
import { useCallback } from "preact/hooks";
import { ChartBox, cssVar, Info } from "../components";
import { num, pct } from "../format";
import { lireMarche } from "../marche";

interface Courbe { courbe: { dates: string[]; valeur: number[] }; perte_max?: number; rendement_net?: number; volatilite?: number }
export interface CourbesPassees { risque_15?: Courbe; sharpe_max?: Courbe; indice?: Courbe }

const nomIndice = () => (lireMarche() === "eu" ? "Indice zone euro" : "S&P 500");
const series = (): { k: keyof CourbesPassees; nom: string; couleur: string; pointille?: boolean }[] => [
  { k: "risque_15", nom: "Je limite le risque (15 %)", couleur: "--accent" },
  { k: "sharpe_max", nom: "Meilleur ratio rendement / risque", couleur: "--info" },
  { k: "indice", nom: nomIndice(), couleur: "--muted", pointille: true },
];

export function CourbePassee({ c }: { c: CourbesPassees | null | undefined }) {
  // Europe : pas de courbe (METHODE § 4.47, écart décidé après le résultat ; § 42.3) : rejouée sur les seuls survivants, elle
  // surestimerait fortement la méthode
  if (lireMarche() === "eu") return <CourbeEurope />;
  return <CourbeEtats c={c} />;
}

function CourbeEurope() {
  return (
    <p class="hint">Pas de courbe « ce qu'aurait donné la méthode » pour l'Europe. Le laboratoire européen ne connaît que les sociétés
      présentes aujourd'hui dans les indices, souvent parce qu'elles ont monté : rejouée sur elles, la méthode paraîtrait bien meilleure
      qu'elle ne l'aurait été. Les marges de prudence, elles, sont mesurées, et l'appli garde la plus prudente des deux continents.</p>
  );
}

function CourbeEtats({ c }: { c: CourbesPassees | null | undefined }) {
  const ref = c?.sharpe_max ?? c?.risque_15;
  const cfg = useCallback(() => {
    const dates = ref!.courbe.dates;
    return {
      type: "line",
      data: {
        // Une année sur cinq, en janvier : l'axe reste lisible sur un téléphone
        labels: dates.map((d, i) => {
          const an = Number(d.slice(0, 4)), an0 = Number(dates[0].slice(0, 4)), anFin = Number(dates[dates.length - 1].slice(0, 4));
          return i === 0 || (d.slice(5, 7) === "01" && an > an0 && (an - an0) % 5 === 0 && an < anFin) ? d.slice(0, 4) : "";
        }),
        datasets: series().filter((s) => c?.[s.k]).map((s) => ({
          label: s.nom, data: c![s.k]!.courbe.valeur, borderColor: cssVar(s.couleur) || cssVar("--accent"), borderWidth: 2, pointRadius: 0,
          borderDash: s.pointille ? [5, 4] : undefined,
        })),
      },
      options: {
        scales: {
          x: { ticks: { autoSkip: false, maxRotation: 0, color: cssVar("--muted") }, grid: { display: false } },
          y: { type: "logarithmic", ticks: { color: cssVar("--muted"), callback: (v: number) => ([100, 300, 1000, 3000].includes(v) ? num(v, 0) : "") } },
        },
        plugins: {
          legend: { display: false },   // les couleurs sont dans le tableau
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
      <ChartBox config={cfg} height={230} label={`Valeur du portefeuille de l'appli et de l'indice (${nomIndice()}), base 100, échelle logarithmique`} />
      <table class="table small">
        <thead><tr><th></th><th>Par an</th><th>Risque</th><th>Pire chute</th></tr></thead>
        <tbody>{series().filter((s) => c?.[s.k]).map((s) => {
          const x = c![s.k]!;
          return (
            <tr><td><span class="pastille-ligne" style={{ background: cssVar(s.couleur), opacity: s.pointille ? 0.6 : 1 }} />{s.nom}</td><td><b>{pct(x.rendement_net, 1)}</b></td><td>{pct(x.volatilite, 0, false)}</td>
              <td class="down">{pct(x.perte_max, 0)}</td></tr>
          );
        })}</tbody>
      </table>
      {c?.risque_15?.volatilite != null && c.risque_15.volatilite > 0.17 && (
        <p class="hint">À noter : le portefeuille « Je limite le risque » (15 %) a eu un risque réel de <b>{pct(c.risque_15.volatilite, 0, false)}</b>, bien au-dessus de sa
          limite. C'est pour cela que l'appli vise désormais sous ta limite (marge de prudence).</p>
      )}
      <p class="hint">« Je vise une rentabilité » se place sur la même frontière que ces deux portefeuilles, selon la rentabilité que tu vises.</p>
      <p class="hint">Base 100 au départ, frais compris, dividendes compris, portefeuille révisé tous les 6 mois avec les règles de l'appli.
        <Info>{lireMarche() === "eu"
          ? <>Rejoué avec les grandes valeurs de la zone euro d'aujourd'hui : les sociétés disparues ou sorties des indices manquent
            (survivants seulement), ce qui flatte la courbe. L'indice est l'iShares EURO STOXX, dividendes compris. </>
          : <>Rejoué avec les titres qui étaient membres du S&P 500 à chaque date, anciens membres compris quand leurs cours existent encore :
            il manque environ 39 % des membres de 2008 (faillis, rachetés), ce qui flatte la courbe. </>}Chaque révision n'utilise que
          les données disponibles à sa date. Échelle logarithmique : une même pente veut dire un même rendement en %. Le passé ne garantit pas
          l'avenir : c'est une vérification de la méthode, pas une promesse.</Info></p>
    </>
  );
}
