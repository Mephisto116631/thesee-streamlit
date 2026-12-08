// Explorateur des mouvements et exemples vérifiables (docs/METHODE.md § 4.64, docs/UX_2026-12.md § 29).
import { useState } from "preact/hooks";
import { api } from "../api";
import { Card, Loading, useData } from "../components";
import {
  CLASSES, cleExemples, cleReglage, dateCourte, DUREES, HORIZONS, MIN_CAS, NATURES, PERIODES, reglageDepuis, SEUILS,
  tableau, texteExemple, titreReglage, type Reglage,
} from "../explorateur";

/** Liste d'exemples réels (date, action, mouvement, puis rendement après 1 semaine, 1 mois, 3 mois). */
export function Exemples({ famille, cle, max = 12 }: { famille: string; cle: string; max?: number }) {
  const r = useData(() => api.exemples(famille, cle), [famille, cle]);
  if (r.loading && !r.data) return <Loading />;
  const ex = (r.data ?? []).slice(0, max);
  if (!ex.length) return <p class="hint">Pas encore d'exemples : ils arrivent au prochain passage du laboratoire.</p>;
  return (
    <>
      <ul class="exemples">
        {ex.map((e) => (
          <li>
            <a href={`#/titre/${encodeURIComponent(e.symbol)}`}><b>{e.symbol}</b></a> · {dateCourte(e.date)}
            <span class="ex-chiffres">{texteExemple(e)}</span>
          </li>
        ))}
      </ul>
      <p class="hint">Mouvement, puis rendement après 1 semaine, 1 mois et 3 mois (5, 21 et 63 séances), depuis la clôture du jour
        indiqué. Vérifiable sur n'importe quel graphique de cours.</p>
    </>
  );
}

function Pastilles<T extends string | number>({ label, choix, val, set }: { label: string; choix: [T, string][]; val: T; set: (v: T) => void }) {
  return (
    <div class="field">
      <small class="muted">{label}</small>
      <div class="chips wrap" role="group" aria-label={label}>
        {choix.map(([k, l]) => <button class={`chip ${val === k ? "on" : ""}`} onClick={() => set(k)}>{l}</button>)}
      </div>
    </div>
  );
}

export function Explorateur({ arg }: { arg: string }) {
  const [r, setR] = useState<Reglage>(() => reglageDepuis(arg));
  const maj = (p: Partial<Reglage>) => setR((x) => ({ ...x, ...p }));
  const cle = cleReglage(r);
  const d = useData(() => api.explorateur(cle), [cle]);
  const res = d.data;
  return (
    <div class="screen">
      <header class="screen-head">
        <a class="back" href="#/analyse" aria-label="Retour">‹</a>
        <div class="grow"><h1>Explorer les hausses et les chutes</h1>
          <p class="sub">Ce qui a suivi, sur les actions du S&P 500 depuis 2006</p></div>
      </header>
      <Card title="Le mouvement">
        <Pastilles label="Mouvement" choix={[["chute", "Chute"], ["hausse", "Hausse"]]} val={r.sens} set={(v) => maj({ sens: v })} />
        <Pastilles label="Ampleur, au moins" choix={SEUILS.map((x) => [x, `${Math.round(x * 100)} %`] as [number, string])} val={r.seuil} set={(v) => maj({ seuil: v })} />
        <Pastilles label="En" choix={DUREES} val={r.duree} set={(v) => maj({ duree: v })} />
        <Pastilles label="Origine" choix={NATURES} val={r.nature} set={(v) => maj({ nature: v })} />
        <Pastilles label="Période" choix={PERIODES} val={r.periode} set={(v) => maj({ periode: v })} />
        <Pastilles label="Risque de l'action" choix={CLASSES} val={r.classe} set={(v) => maj({ classe: v })} />
      </Card>
      <Card title="Ce qui a suivi">
        {d.loading && !res ? <Loading /> : !res ? (
          <p class="hint">Aucun cas pour ce réglage, ou l'explorateur n'a pas encore été calculé.</p>
        ) : (
          <>
            <p style={{ marginTop: 0 }}><b>{res.n.toLocaleString("fr-FR")} cas</b> après {titreReglage(r)}.
              {res.n < MIN_CAS && <> <b>Trop peu de cas pour en tirer quoi que ce soit.</b></>}</p>
            <table class="table small">
              <thead><tr><th>Après</th>{HORIZONS.map(([, l]) => <th>{l}</th>)}</tr></thead>
              <tbody>{tableau(res.stats).map((l) => <tr><td>{l.label}</td>{l.valeurs.map((v) => <td>{v}</td>)}</tr>)}</tbody>
            </table>
            <p class="hint">Constat sur le passé, pas une prévision. Les tests du laboratoire n'ont trouvé aucun pattern fiable après
              une chute ou une hausse (Risque › Modèles IA › Examen approfondi). Mesuré depuis la clôture du jour du mouvement ;
              « normal » : la même remontée (ou rechute) atteinte par la même action à des dates tirées au hasard.</p>
          </>
        )}
      </Card>
      <Card title="Exemples vérifiables">
        <Exemples famille={r.sens} cle={cleExemples(r)} />
      </Card>
    </div>
  );
}
