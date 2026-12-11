// « Et un simple ETF ? » (docs/UX_2026-12.md § 49, docs/METHODE.md § 4.80). États-Unis seulement.
import { api } from "../api";
import { Card, Info, useData } from "../components";
import { num, pct } from "../format";
import { vueEtf } from "../etf";
import { lireMarche } from "../marche";

export function CarteEtf() {
  const ex = useData(api.examen);
  if (lireMarche() === "eu") return null;
  const v = vueEtf((ex.data ?? []).find((r) => r.nom === "examen_etf")?.diagnostics);
  if (!v) return null;
  const periode = v.debut && v.fin ? `${v.debut.slice(0, 4)}-${v.fin.slice(0, 4)}` : "depuis 2006";
  const h = v.hypotheses;
  return (
    <Card title="Et un simple ETF ?" repliable ouvert={v.etfAussiBien} id="etf">
      <p class="hint" style={{ marginTop: 0 }}>
        {v.etfAussiBien
          ? <>Au backtest {periode}, <b>un ETF S&P 500 dans un PEA a fait au moins aussi bien</b> que le portefeuille conseillé, impôts et
            frais comptés, avec un seul ordre.</>
          : <>Au backtest {periode}, le portefeuille conseillé a fait mieux qu'un ETF S&P 500 dans un PEA, mais l'écart n'est pas une
            preuve : il manque au laboratoire les sociétés faillies, ce qui flatte le portefeuille conseillé.</>}
      </p>
      <table class="table small">
        <thead><tr><th></th><th>Par an, après impôts</th><th>Risque</th><th>Perte max</th><th>Ordres / an</th></tr></thead>
        <tbody>{v.lignes.map((l) => (
          <tr><td>{l.nom}</td><td>{pct(l.rendement, 1, false)}</td><td>{pct(l.volatilite, 0, false)}</td>
            <td class="down">{pct(l.perteMax, 0)}</td><td>{l.ordres == null ? "—" : num(Math.max(l.ordres, 0), l.ordres < 1 ? 1 : 0)}</td></tr>
        ))}</tbody>
      </table>
      <Info>Portefeuille conseillé (« Meilleur ratio rendement / risque », risque historique 3 ans, révisé 2 fois par an) sur un
        compte-titres : plus-values imposées à {pct(h.flat_tax ?? 0.314, 1, false)}, dividendes amputés de {pct(h.impot_dividendes_compte_titres ?? 0.336, 1, false)}
        {" "}(retenue américaine et prélèvements sociaux), 1 € par ordre. ETF : frais de {pct(h.frais_etf ?? 0.0015, 2, false)} par an,
        {" "}{pct(h.retenue_dividendes_etf ?? 0.15, 0, false)} des dividendes retenus ; dans le PEA, seuls les prélèvements sociaux
        ({pct(h.prelevements_sociaux_pea ?? 0.186, 1, false)}) à la sortie, après 5 ans. Tout est vendu à la fin. Un seul chemin
        historique : ce n'est pas un test statistique.</Info>
    </Card>
  );
}
