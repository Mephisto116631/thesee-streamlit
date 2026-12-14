// Présomptions de sens (docs/METHODE.md §§ 4.37-4.38) :
//  - par la durée : probabilité d'être en gain à 6 mois, 1, 3, 5 et 10 ans (prime de risque positive + horizon) ;
//  - par les signaux : le « faisceau », comme les avis d'analystes, avec le taux de réussite historique de chaque signal.
import { api } from "../api";
import { Card, Info, useData } from "../components";
import { num, pct } from "../format";
import { HORIZONS_GAIN, INFLATION_SUPPOSEE, PRIME_PRUDENTE, probaGain, probaGainReel, rendementAutrePrime } from "../scenarios";
import { infoMarche } from "../marche";

const libelleDuree = (t: number) => (t < 1 ? "6 mois" : t === 1 ? "1 an" : `${t} ans`);

/** Barres : probabilité d'être en gain selon la durée. `choisi` : horizon de l'objectif (mis en évidence).
 *  `prudente` : bêta, prime réglée et part historique, pour la ligne « si la prime n'était que de 3 % » (UX § 54). */
export function ProbaGainBarres({ rendement, volatilite, choisi, compact = false, prudente }: {
  rendement: number; volatilite: number; choisi?: number; compact?: boolean;
  prudente?: { beta: number; prime: number; poidsHistorique: number };
}) {
  const r3 = prudente && prudente.prime > PRIME_PRUDENTE + 1e-9 && Number.isFinite(prudente.beta)
    ? rendementAutrePrime(rendement, prudente.beta, prudente.prime, prudente.poidsHistorique) : null;
  const p = HORIZONS_GAIN.map((t) => ({ t, p: probaGain(rendement, volatilite, t) }));
  if (compact) {
    return (
      <p class="hint">Probabilité d'être en gain : {p.map((x, k) => <>{k ? " · " : ""}{libelleDuree(x.t)} <b>{pct(x.p, 0, false)}</b></>)}
        <InfoDuree /></p>
    );
  }
  return (
    <div class="proba-gain">
      <div class="proba-barres" role="img" aria-label={`Probabilité d'être en gain : ${p.map((x) => `${libelleDuree(x.t)} ${pct(x.p, 0, false)}`).join(", ")}`}>
        {p.map((x) => (
          <div class={`proba-col ${choisi != null && Math.abs(choisi - x.t) < 0.01 ? "on" : ""}`}>
            <span class="proba-val">{pct(x.p, 0, false)}</span>
            {/* La barre part de 50 % (pile ou face) : on voit l'écart au hasard */}
            <div class="proba-piste"><div style={{ height: `${Math.round(Math.max(0, Math.min(1, (x.p - 0.5) / 0.5)) * 100)}%` }} /></div>
            <span class="proba-duree">{libelleDuree(x.t)}</span>
          </div>
        ))}
      </div>
      <p class="hint">Barres : écart au pile ou face (50 % en bas, 100 % en haut). Plus on garde longtemps, plus le sens devient probable :
        la tendance s'accumule avec le temps, le hasard moins vite.
        <InfoDuree /></p>
      <p class="hint">Après inflation ({pct(INFLATION_SUPPOSEE, 0, false)}/an) : {HORIZONS_GAIN.map((t, k) => <>{k ? " · " : ""}{libelleDuree(t)}
        {" "}<b>{pct(probaGainReel(rendement, volatilite, t), 0, false)}</b></>)}
        <Info>Probabilité de finir au-dessus de la mise augmentée de {pct(INFLATION_SUPPOSEE, 0, false)} par an, c'est-à-dire d'avoir gagné
          du pouvoir d'achat. {pct(INFLATION_SUPPOSEE, 0, false)} est la cible d'inflation de la BCE et de la Fed, pas une prévision.</Info></p>
      {r3 != null && prudente && <p class="hint">Si la prime de risque n'était que de {pct(PRIME_PRUDENTE, 0, false)} : {HORIZONS_GAIN.map((t, k) => <>
        {k ? " · " : ""}{libelleDuree(t)} <b>{pct(probaGain(r3, volatilite, t), 0, false)}</b></>)}
        <Info>La prime de risque (ce que les actions rapportent en plus d'un placement sans risque) est réglée à {pct(prudente.prime, 0, false)} ;
          les études la placent entre 3 et 7 % par an, sans pouvoir trancher. Ici, mêmes poids et même risque, mais une prime de
          {" "}{pct(PRIME_PRUDENTE, 0, false)} : la rentabilité attendue passe de {pct(rendement, 1, false)} à {pct(r3, 1, false)} par an
          (bêta {num(prudente.beta, 2)}). Les probabilités à long terme y sont les plus sensibles.</Info></p>}
    </div>
  );
}

function InfoDuree() {
  return (
    <Info>Calcul stochastique : la tendance s'accumule comme la durée T, le hasard seulement comme √T. Avec une rentabilité de long terme positive
      (prime de risque des actions, observée sur plus d'un siècle et dans de nombreux pays), la probabilité d'être en gain monte avec la durée.
      Même loi que la projection (Student à 5 degrés, queues épaisses). Limite : c'est une présomption, pas une garantie. Elle repose sur
      l'hypothèse d'une prime positive. Le Japon est resté 34 ans sous son sommet de 1989.</Info>
  );
}

// ---------------------------------------------------------------------------
// Faisceau de signaux (comme les avis d'analystes) — mesuré par le laboratoire, jamais utilisé pour choisir le portefeuille
// ---------------------------------------------------------------------------
interface StatSignal { taux: number; ic_bas: number; ic_haut: number; n_eff: number; ecart_median: number; different_du_hasard: boolean }
interface Signal { libelle: string; favorable?: StatSignal; defavorable?: StatSignal }
const NOMS_ETAT: Record<string, [string, string]> = { F: ["Favorable", "up"], D: ["Défavorable", "down"], N: ["Neutre", "muted"] };

/** Faisceau du marché affiché : « faisceau_signaux », « faisceau_signaux_eu » en Europe (METHODE § 4.47, signaux de cours). */
const kindFaisceau = () => `faisceau_signaux${infoMarche().suffixe}`;

/** Résumé « 3 favorables, 1 défavorable » d'un titre, ou null si le faisceau n'est pas publié. */
export function useFaisceau(symbol: string) {
  const runs = useData(api.models);
  const run = runs.data?.find((r) => r.kind === kindFaisceau());
  const d = run?.diagnostics as { signaux: Record<string, Signal>; ordre: string[]; etats: Record<string, string>; depuis?: string; date?: string } | undefined;
  const code = d?.etats?.[symbol];
  return d && code ? { d, code } : null;
}

/** Vrai si aucun signal (favorable ou défavorable) ne s'est distingué du hasard. */
export function aucunSignalUtile(signaux: Record<string, Signal>): boolean {
  return Object.values(signaux).every((s) => !s.favorable?.different_du_hasard && !s.defavorable?.different_du_hasard);
}

export function resumeFaisceau(code: string): string {
  const f = [...code].filter((c) => c === "F").length, df = [...code].filter((c) => c === "D").length;
  return `${f} favorable${f > 1 ? "s" : ""}, ${df} défavorable${df > 1 ? "s" : ""} sur ${code.length}`;
}

/** Une ligne dans « Ce que j'achète » : le résumé du faisceau du titre. */
export function ResumeFaisceauLigne({ symbol }: { symbol: string }) {
  const r = useFaisceau(symbol);
  return r ? <p class="hint">Indicateurs : <b>{resumeFaisceau(r.code)}</b>
    {aucunSignalUtile(r.d.signaux) ? ` ; aucun n'a battu le hasard depuis ${r.d.depuis?.slice(0, 4) ?? "2006"}` : ""}, détail dans la fiche.</p> : null;
}

export function CarteFaisceau({ symbol }: { symbol: string }) {
  const r = useFaisceau(symbol);
  if (!r) return null;
  const { d, code } = r;
  return (
    <Card title="Ce que disent les indicateurs" repliable rail="Indicateurs">
      <p class="verdict" style={{ marginTop: 0 }}>{resumeFaisceau(code)}</p>
      {aucunSignalUtile(d.signaux) && (
        <div class="note warn">Mesuré depuis {d.depuis?.slice(0, 4) ?? "2006"} : <b>aucun de ces signaux n'a battu le hasard</b>
          {(() => {
            const t = Object.values(d.signaux).flatMap((x) => [x.favorable?.taux, x.defavorable?.taux]).filter((v): v is number => v != null);
            return t.length ? <> (tous entre {pct(Math.min(...t), 0, false)} et {pct(Math.max(...t), 0, false)})</> : null;
          })()}.
          À lire comme un avis d'analyste, pas comme une prévision.</div>
      )}
      <ul class="faisceau">
        {d.ordre.map((nom, k) => {
          const s = d.signaux[nom];
          const [mot, cls] = NOMS_ETAT[code[k]] ?? NOMS_ETAT.N;
          const st = code[k] === "F" ? s?.favorable : code[k] === "D" ? s?.defavorable : undefined;
          return (
            <li>
              <span><b>{s?.libelle ?? nom}</b><br />
                <small class="muted">{st
                  ? <>{code[k] === "F" ? "Quand favorable" : "Quand défavorable"}, a battu la médiane <b>{pct(st.taux, 0, false)}</b> du temps
                    {" "}({pct(st.ic_bas, 0, false)} à {pct(st.ic_haut, 0, false)}){st.different_du_hasard ? "" : " : pas différent du hasard"}</>
                  : code[k] === "N" ? "ni favorable ni défavorable aujourd'hui" : "pas encore mesuré"}</small></span>
              <span class={`etat-signal ${cls}`}>{mot}</span>
            </li>
          );
        })}
      </ul>
      <p class="hint"><b>Signal faible : ne pas s'y fier seul.</b> Le hasard ferait 50 %. Ces signaux n'entrent pas dans le choix du portefeuille.
        <Info>Chaque semaine depuis {d.depuis?.slice(0, 4) ?? "2006"}, {infoMarche().suffixe
          ? "les grandes valeurs de la zone euro d'aujourd'hui (survivants seulement, signaux de cours seulement : pas de comptes publiés)"
          : "les titres du S&P 500 de la date (anciens membres compris)"} sont classés sur
          chaque signal ; « favorable » = tiers le plus favorable. On compte la part des cas où le titre a fait mieux que la médiane de ces titres sur
          les 6 mois suivants (dividendes compris). L'intervalle (95 %) tient compte des périodes qui se chevauchent. Comme les avis d'analystes :
          un signal qui existe, pas une prévision fiable. Mesure refaite chaque mois par le laboratoire.</Info></p>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Encart du Portefeuille : le faisceau de chaque titre retenu, d'un coup d'œil (docs/UX_2026-12.md § 10)
// ---------------------------------------------------------------------------
const COURTS: Record<string, string> = { momentum: "Mom.", tendance: "Tend.", valorisation: "Valo.", rentabilite: "Rent.", calme: "Calme" };
const PASTILLES: Record<string, [string, string, string]> = {
  F: ["▲", "up", "favorable"], D: ["▼", "down", "défavorable"], N: ["·", "muted", "neutre"],
};

export function EncartFaisceau({ symbols }: { symbols: string[] }) {
  const runs = useData(api.models);
  const run = runs.data?.find((r) => r.kind === kindFaisceau());
  const d = run?.diagnostics as { signaux: Record<string, Signal>; ordre: string[]; etats: Record<string, string>; depuis?: string } | undefined;
  if (!d) return null;
  const lignes = symbols.filter((sy) => d.etats[sy]);
  if (!lignes.length) return null;
  return (
    <Card title="Ce que disent les indicateurs" repliable ouvert={false} id="faisceau" rail="Indicateurs">
      {aucunSignalUtile(d.signaux) && (
        <div class="note warn" style={{ marginTop: 0 }}>Mesuré depuis {d.depuis?.slice(0, 4) ?? "2006"} : aucun de ces signaux n'a battu le hasard,
          ni quand il est favorable, ni quand il est défavorable (environ 50 % dans les deux cas). Un avis, pas une prévision.</div>
      )}
      <table class="table small faisceau-table">
        <thead><tr><th>Titre</th>{d.ordre.map((n) => <th>{COURTS[n] ?? n}</th>)}<th>Bilan</th></tr></thead>
        <tbody>{lignes.map((sy) => {
          const code = d.etats[sy];
          const f = [...code].filter((c) => c === "F").length, df = [...code].filter((c) => c === "D").length;
          return (
            <tr><td><a href={`#/titre/${sy}`}><b>{sy}</b></a></td>
              {[...code].map((c, k) => {
                const [sym, cls, mot] = PASTILLES[c] ?? PASTILLES.N;
                return <td class={`faisceau-case ${cls}`} title={`${d.signaux[d.ordre[k]]?.libelle ?? d.ordre[k]} : ${mot}`}>{sym}</td>;
              })}
              <td class="nowrap"><span class={f ? "up" : "muted"}>{f}▲</span> <span class={df ? "down" : "muted"}>{df}▼</span></td></tr>
          );
        })}</tbody>
      </table>
      <p class="hint">▲ favorable · ▼ défavorable · · neutre. Mom. : momentum 12 mois ; Tend. : au-dessus de la moyenne 200 jours ; Valo. : bon marché
        (bénéfice ÷ cours) ; Rent. : rentable ; Calme : volatilité 3 mois basse. Le détail et les taux mesurés sont dans la fiche de chaque titre.
        Ces signaux n'entrent pas dans le choix du portefeuille.</p>
    </Card>
  );
}
