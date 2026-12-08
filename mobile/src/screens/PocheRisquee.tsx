// Carte « USA · risqué » / « Europe · risqué » du Portefeuille (docs/METHODE.md § 4.65, docs/UX_2026-12.md § 30).
import { useMemo, useState } from "preact/hooks";
import { Card, Info, Stat, toneOf } from "../components";
import { num, pct } from "../format";
import { alertePoche, type EtatPoche, type ResultatPoche } from "../poche";
import { chercherTitres, type TitreListe } from "../titres";

export function CartePoche({ etat, maj, res, capitalTotal, liste, nomMarche }: {
  etat: EtatPoche; maj: (p: Partial<EtatPoche>) => void; res: ResultatPoche | null; capitalTotal: number;
  liste: TitreListe[]; nomMarche: string;
}) {
  const [q, setQ] = useState("");
  const trouves = useMemo(() => chercherTitres(q, liste, 8).filter((t) => !etat.symbols.includes(t.symbol)), [q, liste, etat.symbols]);
  const montant = capitalTotal * etat.part;
  const parTitre = new Map((res?.parTitre ?? []).map((t) => [t.symbol, t]));
  const nom = new Map(liste.map((t) => [t.symbol, t.nom]));
  const ajouter = (s: string) => { maj({ symbols: [...etat.symbols, s] }); setQ(""); };
  const retirer = (s: string) => maj({ symbols: etat.symbols.filter((x) => x !== s) });
  return (
    <Card title={`${nomMarche} · risqué`} id="poche-risquee" rail="Risqué" class={etat.actif ? "edge-neutral" : ""}>
      <label class="toggle" style={{ marginTop: 0 }}>
        <input type="checkbox" checked={etat.actif} onChange={(ev) => maj({ actif: (ev.target as HTMLInputElement).checked })} />
        {" "}Ajouter une poche risquée : {pct(etat.part, 0, false)} du montant ({num(montant, 0)} €), le reste dans la base
      </label>
      {etat.actif && (
        <>
          <p class="hint">Tes titres, à parts égales. L'appli ne te propose pas de titres « dynamiques » : ses tests n'ont trouvé aucun
            signal fiable pour prévoir les rendements. Elle mesure leur risque et leur lien avec ta base.</p>
          {etat.symbols.length > 0 && (
            <ul class="achats">
              {etat.symbols.map((s) => {
                const t = parTitre.get(s);
                return (
                  <li>
                    <b>{s}</b>
                    <span class="muted ellipsis">{t ? `risque ${pct(t.vol, 0, false)} · corr. ${num(t.correlation, 2)}` : "hors calcul"}</span>
                    <span class="nowrap"><b>{num(montant / etat.symbols.length, 0)} €</b>{" "}
                      <button class="link" onClick={() => retirer(s)} aria-label={`Retirer ${s}`}>✕</button></span>
                  </li>
                );
              })}
            </ul>
          )}
          <div class="recherche-ligne">
            <input type="search" value={q} aria-label="Ajouter un titre risqué" placeholder="Ajouter un titre risqué (ex. NVDA, TSLA)"
              onInput={(ev) => setQ((ev.target as HTMLInputElement).value)} />
          </div>
          {!etat.symbols.length && nomMarche === "USA" && (
            <div class="chips wrap" role="group" aria-label="Pour démarrer">
              {[["XLK", "Tech"], ["QQQ", "Nasdaq-100"]].filter(([sy]) => liste.some((t) => t.symbol === sy)).map(([sy, l]) => (
                <button class="chip" onClick={() => ajouter(sy)}>+ {sy} ({l})</button>))}
            </div>
          )}
          {trouves.length > 0 && (
            <ul class="achats">
              {trouves.map((t) => (
                <li><button class="link" onClick={() => ajouter(t.symbol)}>+ <b>{t.symbol}</b></button>
                  <span class="muted ellipsis">{t.nom}</span>
                  <span class="nowrap muted">{t.risque != null ? `risque ${pct(t.risque, 0, false)}` : "hors calcul"}</span></li>
              ))}
            </ul>
          )}
          {res ? (
            <>
              <div class="stats">
                <Stat label="Risque de la poche" value={pct(res.volPoche, 0, false)} tone={toneOf("volatility", res.volPoche)} sub="par an" />
                <Stat label="Corrélation avec la base" value={num(res.correlation, 2)} sub={`covariance ${num(res.covariance, 4)}`} />
                <Stat label={`Risque ${nomMarche} (base + risqué)`} value={pct(res.volTotal, 1, false)} tone={toneOf("volatility", res.volTotal)}
                  sub={etat.risqueConstant && !res.cibleIntenable ? "par an, comme sans la poche" : "par an"} />
              </div>
              <p class="verdict"><b>{pct(etat.part, 0, false)}</b> de ton argent, <b>{pct(res.partRisque, 0, false)}</b> de ton risque.
                <Info>Part du risque = p (p σ²_risqué + (1 − p) x cov) / σ²_total (décomposition d'Euler) ; p = part de la poche, x = part
                  en actions de la base. Corrélation : cov / (σ_risqué σ_base), avec la même covariance sur 3 ans que la base.</Info></p>
              {alertePoche(res.partRisque) && <p class="alerte">Ta poche risquée prend <b>{pct(res.partRisque, 0, false)}</b> de ton risque,
                au-dessus de ta limite de 25 % : retire un titre ou ajoute un indice plus large.</p>}
              <p class="hint">Si la poche risquée perd 50 % : <b>−{pct(res.stress50, 0, false)}</b> sur ce marché ({num(montant * 0.5, 0)} €).</p>
              <label class="toggle">
                <input type="checkbox" checked={etat.risqueConstant} onChange={(ev) => maj({ risqueConstant: (ev.target as HTMLInputElement).checked })} />
                {" "}Garder mon risque total constant
              </label>
              {etat.risqueConstant && (res.cibleIntenable
                ? <p class="hint"><b>La poche seule dépasse déjà ton risque visé</b> : choisis des titres moins risqués.</p>
                : <p class="hint">Pour garder ton risque, la base passe de <b>{pct(res.xAvant, 0, false)}</b> à <b>{pct(res.xApres, 0, false)}</b> d'actions ;
                  le reste va dans sa poche sans risque (montants dans « Ce que je te conseille »).</p>)}
              {res.absents.length > 0 && <p class="hint">Hors calcul (moins de 3 ans de cours) : {res.absents.join(", ")}.</p>}
            </>
          ) : etat.symbols.length > 0 ? <p class="hint">Aucun de ces titres n'a assez d'historique pour entrer dans le calcul.</p>
            : <p class="hint">Ajoute un ou plusieurs titres pour voir leur risque et leur lien avec ta base.</p>}
        </>
      )}
    </Card>
  );
}
