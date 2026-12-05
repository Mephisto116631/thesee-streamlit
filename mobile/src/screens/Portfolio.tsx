import { useCallback, useMemo, useState } from "preact/hooks";
import { api } from "../api";
import { BarreSeuil, Card, ChartBox, cssVar, HelpButton, Info, Loading, OfflineNote, ReglagesButton, Stat, toneOf, useData, Verifier, ChoixMarche } from "../components";
import { avecHorsIndice, frontiere as calculerFrontiere, horsIndiceNonImposes, rendementsAttendus, sousUnivers, variance, type Univers } from "../optim";
import { ecrireParametres, nbModifies, useParametres } from "../settings";
import { dateFr, ilYA, num, pct, ratioPct } from "../format";
import { choisirMarge, seuilRentabilite, choisirPoint, choisirPointRisque, HORIZON_DEFAUT, HORIZONS, melangePoche, planAchat, projection } from "../strategy";
import { libelleSource, univers as universFiable, useFiabiliteVol, type FiabiliteVol } from "../fiabilite";
import { choisirRevision, prochaineRevision } from "../revision";
import { MonteCarlo } from "./MonteCarlo";
import { PlanAchat } from "./PlanAchat";
import { FaceAuxChocs, type UniversJour } from "./FaceAuxChocs";
import { EntrainerButton } from "./Relance";
import { InfoHypotheseRendement, RatiosRisque } from "../ratios";
import { allerA } from "../rail";
import { betaEtVariance, betaEtVarianceTitre, courbesScenarios, scenariosDe } from "../scenarios";
import { CourbesScenarios } from "./Scenarios";
import { CourbePassee, type CourbesPassees } from "./CourbePassee";
import { EncartFaisceau, ProbaGainBarres, ResumeFaisceauLigne } from "./Presomptions";
import { cleMarche, infoMarche, lireMarche, tauxConversion } from "../marche";

// Objectif propre à chaque marché (montant, horizon, limite, exclus, imposés) : « thesee:objectif:v1 » (États-Unis, clé
// d'avant) et « thesee:objectif:v1:eu » (Europe). Les autres réglages sont communs : c'est la même méthode.
const cleObjectif = () => cleMarche("thesee:objectif:v1");
// Hold : horizons de 6 mois et plus (en dessous, c'est le mode court terme)
const HORIZONS_HOLD = HORIZONS.filter((x) => x.annees >= 0.5);
export interface Etat {
  capital: number; cible: number; horizon: string; mode: "rendement" | "risque"; volMax: number;
  exclus: string[]; imposes: string[];   // ajustements de l'utilisateur parmi les candidats
}
const DEFAUT: Etat = { capital: 200, cible: 0.08, horizon: HORIZON_DEFAUT, mode: "rendement", volMax: 0.15, exclus: [], imposes: [] };
const charger = (): Etat => {
  try { return { ...DEFAUT, ...JSON.parse(localStorage.getItem(cleObjectif()) ?? "{}") }; } catch { return DEFAUT; }
};

/** Objectif de l'utilisateur et portefeuille conseillé qui en découle : partagé par l'accueil,
 *  le portefeuille et les positions (l'objectif est gardé sur le téléphone). */
export function usePortefeuilleCible() {
  const [e, setE] = useState<Etat>(charger());
  const maj = (p: Partial<Etat>) => {
    const n = { ...e, ...p };
    setE(n);
    try { localStorage.setItem(cleObjectif(), JSON.stringify(n)); } catch { /* ignore */ }
  };
  const reco = useData(api.portefeuilleReco);
  const ov = useData(api.overview);
  const snap = useData(api.snapshot);

  const h = HORIZONS_HOLD.find((x) => x.k === e.horizon) ?? HORIZONS_HOLD.find((x) => x.k === "1a")!;
  const params = useParametres();
  // La prévision IA n'entre dans le calcul que si son dernier test est probant
  const fiab = useFiabiliteVol();
  // Univers figé à la dernière révision de mon rythme (6 ou 12 mois) ; sinon celui du jour
  const revs = useData(api.revisions);
  const revision = choisirRevision(revs.data, params.rythmeRevision ?? 6);
  // Univers figé à la dernière révision ; si l'utilisateur impose un titre absent de cet univers (ex. hors S&P 500, ajouté depuis),
  // on prend celui du jour, qui contient tous les titres suivis (docs/UX_2026-12.md § 11)
  const uRevision = avecHorsIndice(revision?.univers_facteurs as Univers | undefined);
  const uJour = (avecHorsIndice(reco.data?.univers_facteurs as UniversJour | undefined) ?? reco.data?.univers ?? undefined) as UniversJour | undefined;
  const uBase = uRevision && e.imposes.every((s) => uRevision.symbols.includes(s)) ? uRevision : uJour ?? uRevision;
  const u = universFiable(uBase, fiab);
  // Marge de sécurité du mode « Je limite le risque », apprise sur le passé par le laboratoire
  const runs = useData(api.models);
  const margeUS = runs.data?.find((r) => r.kind === "marge_risque");
  // Europe (§ 4.40) : marge du laboratoire européen s'il en a publié une, mais jamais moins prudente que celle des États-Unis
  // (biais du survivant) ; sans laboratoire européen, celle des États-Unis
  const margeEU = lireMarche() === "eu" ? runs.data?.find((r) => r.kind === "marge_risque_eu") : undefined;
  // Marge et part tenue de la source choisie et de la limite la plus proche (METHODE § 7.4, correction du 23/11/2026)
  const sourceMarge = params.sourceVol === "ia" && Boolean(u?.vol_ia?.length) ? "hybride" : "hist_3a";
  const infoUS = choisirMarge(margeUS?.diagnostics, sourceMarge, e.volMax);
  const infoEU = margeEU ? choisirMarge(margeEU.diagnostics, sourceMarge, e.volMax) : null;
  const margeRun = infoEU && infoEU.m < infoUS.m ? margeEU : margeUS;
  const infoMarge = infoEU && infoEU.m < infoUS.m ? infoEU : infoUS;
  const marge = infoMarge.m;
  // Frontière recalculée sur le téléphone avec les hypothèses de la page Paramètres
  // (repli : celle du serveur si l'univers n'est pas encore publié).
  // Titres exclus / imposés par l'utilisateur : même optimiseur, sur le sous-univers
  const frontiere = useMemo(() => (u ? calculerFrontiere(sousUnivers(u, [...e.exclus, ...horsIndiceNonImposes(u, e.imposes)]), { ...params, imposes: e.imposes })
    : reco.data?.frontiere ?? []),
    [u, revision?.date, reco.data?.frontiere, params.tauxSansRisque, params.primeRisque, params.poidsHistorique, params.poidsMax, params.nMaxLignes,
      params.poidsMin, params.sourceVol, fiab.probant, e.exclus.join(","), e.imposes.join(",")]);
  const modifies = nbModifies(params);
  const choix = e.mode === "risque" ? choisirPointRisque(frontiere, e.volMax * marge) : choisirPoint(frontiere, e.cible);
  // Poche sans risque (METHODE § 4.34) : en « Je limite le risque », si le risque visé est sous le portefeuille d'actions le plus calme
  const melange = choix ? (e.mode === "risque"
    ? melangePoche(choix.point, e.volMax * marge, params.pocheSansRisque !== false, params.rendementPoche ?? 0.02)
    : { partActions: 1, volatilite: choix.point.volatilite, rendement: choix.point.rendement }) : null;
  const capitalActions = e.capital * (melange?.partActions ?? 1);
  const volIA = params.sourceVol === "ia" && Boolean(u?.vol_ia?.length);
  const volHistDe = new Map((u?.symbols ?? []).map((sy, i) => [sy, Math.sqrt(Math.max(variance(u!, i), 0))]));
  const volIADe = new Map((u?.symbols ?? []).map((sy, i) => [sy, u?.vol_ia?.[i] ?? null]));
  const lignes = choix?.point.lignes ?? [];
  // Meilleure rentabilité de long terme possible pour le risque du portefeuille choisi (frontière)
  const maxAuRisque = choix ? Math.max(...frontiere.filter((f) => f.volatilite <= choix.point.volatilite + 0.0025).map((f) => f.rendement)) : null;
  const revisionInfo = { date: revision?.date ?? null, prochaine: prochaineRevision(params.rythmeRevision ?? 6) };
  const margeInfo = { ...infoMarge, source: sourceMarge, depuis: margeRun?.diagnostics?.depuis as string | undefined, connue: Boolean(margeRun) };
  return { e, maj, reco, ov, snap, h, params, u, frontiere, modifies, choix, volIA, volHistDe, volIADe, lignes, fiab, maxAuRisque,
    revisionInfo, margeInfo, melange, capitalActions, uJour,
    // Courbe passée : celle du marché affiché seulement (l'Europe n'en a pas tant que son laboratoire n'a rien publié)
    courbesPassees: (lireMarche() === "eu" ? margeEU : margeUS)?.diagnostics?.courbes as CourbesPassees | undefined };
}

export function Portfolio() {
  const { e, maj, reco, ov, snap, h, params, u, frontiere, modifies, choix, volIA, volHistDe, volIADe, lignes, fiab, maxAuRisque,
    revisionInfo, margeInfo, melange, capitalActions, courbesPassees, uJour } = usePortefeuilleCible();
  const poche = melange && melange.partActions < 1 ? melange : null;
  // Scénarios de marché bull / flat / bear par le bêta (METHODE § 4.35)
  const sc = scenariosDe(params);
  const [ligneOuverte, setLigneOuverte] = useState<string | null>(null);
  const bvPf = u && lignes.length ? betaEtVariance(u, lignes) : null;
  const courbesPf = bvPf && melange ? courbesScenarios(e.capital, bvPf.beta, bvPf.variance, params.tauxSansRisque, h.annees, sc,
    melange.partActions, params.rendementPoche ?? 0.02) : null;
  const nomPrev = `prévu (${libelleSource(fiab.source)})`;
  const prix: Record<string, number | null | undefined> = {
    ...Object.fromEntries(Object.entries(reco.data?.titres ?? {}).map(([k, v]) => [k, v.prix])),
    ...Object.fromEntries((snap.data ?? []).map((x) => [x.symbol, x.close])),
  };
  const proj = melange ? projection(e.capital, melange.rendement, melange.volatilite, h.annees, e.cible, params.confiance) : null;
  const fx = tauxConversion(ov.data?.eurusd);   // Europe : cours en euros (taux 1)
  const frais = choix ? planAchat(capitalActions, lignes, prix, fx, { fraisOrdre: params.fraisOrdre, fraisChange: params.fraisChange,
    fractions: params.fractions, margeLimite: params.margeLimite, tranches: 1, frequence: "mois" }) : null;
  const queue = pct((1 - params.confiance) / 2, 0, false);
  // Portefeuille le plus calme qu'on puisse composer (début de la frontière)
  const volMin = frontiere.length ? Math.min(...frontiere.map((f) => f.volatilite)) : null;
  const ajuste = e.exclus.length + e.imposes.length;

  return (
    <div class="screen">
      <header class="screen-head">
        <div><h1>Portefeuille</h1><p class="sub">{num(e.capital, 0)} € · horizon {h.label}{ajuste ? ` · ${ajuste} ajustement(s)` : ""}</p></div>
        <HelpButton keys={["source_risque", "projection", "monte_carlo", "sharpe", "volatility", "max_drawdown", "markowitz", "capm", "beta", "revision", "marge_securite", "student"]} intro={<>
          <p><b>Objectif</b> : tu fixes soit la rentabilité visée, soit le risque maximal. L'appli choisit, parmi les {infoMarche().candidats},
            le meilleur compromis (frontière efficiente de Markowitz, 20 % max par titre).</p>
          <p><b>Risque</b> : la volatilité de chaque titre, mesurée sur 3 ans ou prévue par l'IA. La prévision de l'IA n'est proposée
            que si son dernier test est probant (re-test chaque mois).</p>
          <p><b>Rentabilité de long terme (hypothèse)</b> : ce n'est pas une prévision (aucun modèle testé ne prévoit les rendements),
            mais la récompense moyenne du risque sur longue période, selon le modèle CAPM (Capital Asset Pricing Model : taux sans
            risque + bêta × prime de risque). Réglable dans les Paramètres.</p>
          <p><b>Ajuster les titres</b> : exclus ou impose des titres ; le calcul reste exactement le même.</p>
        </>} />
        <EntrainerButton />
        <ReglagesButton />
      </header>
      <ChoixMarche />
      {modifies > 0 && <div class="note">Calculé avec {modifies} hypothèse(s) personnalisée(s) — <a href="#/parametres">voir les Paramètres</a>.</div>}
      <OfflineNote res={reco.res} />

      {/* Niveau 1 — l'objectif, compact (docs/UX_2026-12.md) */}
      <Card title="Mon objectif" class="tint-accent" repliable rail="Objectif">
        <div class="stats">
          <label class="field" style={{ flex: 1 }}>Montant (€)
            <input type="number" inputMode="numeric" min={50} step={50} value={e.capital}
              onChange={(ev) => maj({ capital: Math.max(50, Number((ev.target as HTMLInputElement).value) || 200) })} />
          </label>
        </div>
        <div class="field" style={{ marginTop: 8 }}>Durée de placement
          <div class="chips wrap" role="group" aria-label="Horizon">
            {HORIZONS_HOLD.map((x) => <button class={`chip ${e.horizon === x.k ? "on" : ""}`} onClick={() => maj({ horizon: x.k })}>{x.label}</button>)}
          </div>
        </div>
        <div class="seg full" role="group" aria-label="Ce que je fixe" style={{ marginTop: 10 }}>
          <button class={e.mode === "rendement" ? "on" : ""} onClick={() => maj({ mode: "rendement" })}>Je vise une rentabilité</button>
          <button class={e.mode === "risque" ? "on" : ""} onClick={() => maj({ mode: "risque" })}>Je limite le risque</button>
        </div>
        {e.mode === "rendement" ? (
          <div class="field">
            <span>Rentabilité visée : <b class="accent">{pct(e.cible, 0, false)} par an</b></span>
            <input type="range" min={0.02} max={0.3} step={0.01} value={e.cible} aria-label="Rentabilité visée par an"
              onInput={(ev) => maj({ cible: Number((ev.target as HTMLInputElement).value) })} />
            <Reperes min={0.02} max={0.3} repere={0.08} texte="actions sur longue période ≈ 8 %" />
          </div>
        ) : (
          <div class="field">
            <span>Risque maximal : <b class="accent">{pct(e.volMax, 0, false)} de volatilité par an</b></span>
            <input type="range" min={0.08} max={0.35} step={0.01} value={e.volMax} aria-label="Volatilité maximale par an"
              onInput={(ev) => maj({ volMax: Number((ev.target as HTMLInputElement).value) })} />
            <Reperes min={0.08} max={0.35} repere={0.18} texte="S&P 500 ≈ 18 %" gauche="calme" droite="agité"
              zoneMin={volMin != null ? volMin / margeInfo.m : undefined} />
            {volMin != null && volMin / margeInfo.m > 0.08 && (
              <p class="hint legende-hors"><span class="echantillon-hors" aria-hidden="true" />
                Sous {pct(volMin / margeInfo.m, 0, false)}, les actions seules ne suffisent plus{params.pocheSansRisque !== false
                  ? " : une poche sans risque les complète." : " : baisser le curseur ne change plus rien."}
                <Info>Le portefeuille d'actions le plus calme possible (12 titres au plus) a un risque de {pct(volMin, 0, false)}. L'appli vise un peu
                  sous ta limite (marge de prudence), ce qui correspond à une limite de {pct(volMin / margeInfo.m, 0, false)}.
                  {params.pocheSansRisque !== false ? " En dessous, elle garde ces actions et en achète moins : le reste va dans une poche sans risque."
                    : " La poche sans risque est désactivée dans les Paramètres."}</Info></p>
            )}
            {margeInfo.connue && <p class="hint">L'appli vise <b>{pct(e.volMax * margeInfo.m, 1, false)}</b> pour tenir ta limite (marge de prudence).
              {" "}<button class="link petit" onClick={() => allerA({ nom: "", haut: posSection("fiabilite"), cle: "fiabilite" })}>Fiabilité ›</button></p>}
          </div>
        )}
      </Card>

      {reco.loading && !reco.data ? <Loading /> : !choix || !melange ? (
        <div class="note">Le portefeuille sera disponible après la prochaine synchronisation du serveur.</div>
      ) : (
        <>
          {/* Niveau 1 — la réponse en un écran */}
          <Card title="Ce que je te conseille" class={`edge-${choix.atteignable || poche ? "good" : "neutral"}`} id="synthese" rail="Réponse">
            {!choix.atteignable && !poche && (
              <p class="hint" style={{ marginTop: 0 }}>{e.mode === "risque"
                ? <>Ta limite est plus basse que le portefeuille le plus calme possible : voici <b>le plus calme</b>.</>
                : <>{pct(e.cible, 0, false)} par an n'est pas atteignable : voici <b>le plus rentable possible</b> ({pct(choix.max, 1, false)}/an, hypothèse).</>}</p>
            )}
            <div class="stats">
              <Stat label="Risque" value={pct(melange.volatilite, 0, false)} tone={toneOf("volatility", melange.volatilite)}
                sub={volIA ? <>prévu <BadgeTeste texte="testé" /></> : "historique 3 ans"} />
              <Stat label={<>Rentabilité<InfoHypotheseRendement /></>} value={`${pct(melange.rendement, 1, false)}/an`.replace(" ", "\u00a0")} sub="hypothèse" />
              {proj && <Stat label={`Mauvais cas, ${h.label}`} value={`${num(proj.bas, 0)} €`} tone={proj.bas < e.capital ? "bad" : "good"}
                sub={<>sur {num(e.capital, 0)} € (1 fois sur {Math.round(2 / (1 - params.confiance))})</>} />}
            </div>
            <JaugeRisque vol={melange.volatilite} source={volIA ? nomPrev : "historique 3 ans"} teste={volIA} />
            {courbesPf && (
              <>
                <h3 class="h3">Si le marché monte, stagne ou baisse ({h.label})</h3>
                <CourbesScenarios c={courbesPf} sc={sc} montant={e.capital} objet={poche ? "la part en actions" : "ce portefeuille"}
                  label={`Portefeuille : scénarios bull, flat et bear sur ${h.label}`} />
              </>
            )}
            <h3 class="h3">Ce que j'achète <small class="muted">· touche une ligne pour ses scénarios</small></h3>
            <ul class="achats">
              {lignes.map((l) => {
                const ouverte = ligneOuverte === l.symbol;
                const bv = ouverte && u ? betaEtVarianceTitre(u, l.symbol) : null;
                const montant = l.poids * capitalActions;
                return (
                  <>
                    <li class={`cliquable ${ouverte ? "ouverte" : ""}`} role="button" tabIndex={0} aria-expanded={ouverte}
                      onClick={() => setLigneOuverte(ouverte ? null : l.symbol)}
                      onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); setLigneOuverte(ouverte ? null : l.symbol); } }}>
                      <b class="accent">{l.symbol}</b><span class="muted ellipsis">{reco.data?.titres?.[l.symbol]?.nom ?? ""}</span>
                      <b class="nowrap">{num(montant, 0)} €<span class="chevron-ligne" aria-hidden="true">›</span></b></li>
                    {ouverte && (
                      <li class="achat-detail">
                        {bv ? <CourbesScenarios c={courbesScenarios(montant, bv.beta, bv.variance, params.tauxSansRisque, h.annees, sc)} sc={sc}
                          montant={montant} hauteur={160} label={`${l.symbol} : scénarios bull, flat et bear sur ${h.label}`} />
                          : <p class="hint">Bêta indisponible pour ce titre.</p>}
                        {u && (() => {
                          const i = u.symbols.indexOf(l.symbol);
                          if (i < 0) return null;
                          const mu = rendementsAttendus(u, params)[i];
                          const vol = (volIA ? u.vol_ia?.[i] : null) ?? Math.sqrt(Math.max(variance(u, i), 0));
                          return <ProbaGainBarres rendement={mu} volatilite={vol} compact />;
                        })()}
                        <ResumeFaisceauLigne symbol={l.symbol} />
                        <a class="link" href={`#/titre/${l.symbol}`}>Fiche de {l.symbol} ›</a>
                      </li>
                    )}
                  </>
                );
              })}
              {poche && (
                <li class="achat-poche"><b>Poche sans risque</b>
                  <span class="muted ellipsis">livret, fonds euros, ETF monétaire<InfoPoche rendementPoche={params.rendementPoche ?? 0.02} /></span>
                  <b class="nowrap">{num(e.capital * (1 - poche.partActions), 0)} €</b></li>
              )}
            </ul>
            <button class="more primaire" onClick={() => allerA({ nom: "", haut: posSection("ordres"), cle: "ordres" })}>Passer les ordres ›</button>
            <p class="hint">{revisionInfo.date ? <>Révisé le <b>{dateFr(revisionInfo.date)}</b> · </> : null}prochaine révision le
              {" "}<b>{dateFr(revisionInfo.prochaine.toISOString())}</b>. Entre deux révisions, on garde les titres.</p>
          </Card>

          {/* Juste sous la réponse : les probabilités (Monte Carlo), complément des scénarios */}
          <Card title={`Probabilités sur ${h.label} (Monte Carlo)`} repliable ouvert={false} rail="Probabilités" id="probabilites">
            <h3 class="h3" style={{ marginTop: 0 }}>Probabilité d'être en gain selon la durée</h3>
            <ProbaGainBarres rendement={melange.rendement} volatilite={melange.volatilite} choisi={h.annees} />
            {proj && (
              <>
                <h3 class="h3">Dans {h.label}, tes {num(e.capital, 0)} € deviendraient</h3>
                <div class="stats">
                  <Stat label={`Mauvais cas (${queue})`} value={`${num(proj.bas, 0)} €`} tone={proj.bas < e.capital ? "bad" : "good"} />
                  <Stat label="Cas médian" value={`${num(proj.median, 0)} €`} tone={proj.median >= e.capital ? "good" : "bad"} />
                  <Stat label={`Bon cas (${queue})`} value={`${num(proj.haut, 0)} €`} tone="good" />
                </div>
                <div class="barre-proba"><span>Risque de finir en perte</span><b class={proj.probPerte > 0.3 ? "down" : ""}>{pct(proj.probPerte, 0, false)}</b></div>
                <div class="jauge-simple"><div style={{ width: `${Math.min(100, proj.probPerte * 100)}%` }} /></div>
              </>
            )}
            <MonteCarlo lignes={lignes} capital={e.capital} annees={h.annees} volCible={melange.volatilite} rendement={melange.rendement}
              source={volIA ? "prévue par l'IA" : "historique 3 ans"} />
            <Verifier href="#/parametres/calculs/projection" />
          </Card>

          {/* Niveau 2 — le pourquoi, replié */}
          <Card title="Pourquoi ce portefeuille" repliable ouvert={false} id="pourquoi">
            <div class="stats stats-2"><RatiosRisque rendement={melange.rendement} vol={melange.volatilite} /></div>
            <MontantsObjectif capital={e.capital} point={melange} />
            {maxAuRisque != null && !poche && (
              <p class="hint">Avec ce risque, la rentabilité de long terme maximale est <b>{pct(maxAuRisque, 1, false)}/an</b> (hypothèse).
                {e.mode === "rendement" && <> Pour fixer d'abord le risque, choisis « Je limite le risque ».</>}</p>
            )}
            <h3 class="h3">Tous les compromis possibles</h3>
            <Frontiere frontiere={frontiere} choisi={choix.point.rendement} cible={e.cible} />
            <p class="hint">Chaque point est le meilleur portefeuille d'actions pour un niveau de risque (frontière efficiente). Le point orange est le tien.</p>
            <Verifier href="#/parametres/calculs/rendement" />
          </Card>

          <Card title="Fiabilité du risque" repliable ouvert={false} id="fiabilite">
            {e.mode === "risque" && (margeInfo.connue ? (
              <p class="hint" style={{ marginTop: 0 }}>Pour tenir ta limite de {pct(e.volMax, 0, false)}, l'appli vise <b>{pct(e.volMax * margeInfo.m, 1, false)}</b>
                {" "}(risque mesuré avec : {margeInfo.source === "hybride" ? "prévision IA + HAR" : "historique 3 ans"}).
                {margeInfo.part != null
                  ? <> Au backtest depuis {String(margeInfo.depuis ?? "").slice(0, 4)}, {margeInfo.exacte ? "cette limite" : <>une limite de {pct(margeInfo.limiteTestee, 0, false)}</>} a été
                    tenue <b class={margeInfo.part < 0.7 ? "down" : "up"}>{pct(margeInfo.part, 0, false)}</b> des semestres.
                    {margeInfo.part < 0.7 && <> Une limite basse est souvent dépassée : garde une poche sans risque ou choisis une limite un peu plus haute.</>}</>
                  : <> Cette limite n'a pas encore été testée au backtest pour cette source.</>}
                <Info>Le risque réel varie plus que prévu. L'appli vise donc un peu en dessous de ta limite (marge apprise sur le passé
                  seulement). Même ainsi, une limite basse est souvent dépassée : avec 12 titres au plus, le portefeuille ne peut pas être
                  aussi calme qu'un indice, et les crises font grimper le risque de tous les titres en même temps.</Info></p>
            ) : <p class="hint" style={{ marginTop: 0 }}>Par le passé, une limite de risque a souvent été dépassée : le risque réel varie plus que prévu.</p>)}
            <CourbePassee c={courbesPassees} />
            <ChoixSourceVol volIA={volIA} dispo={Boolean(u?.vol_ia?.length)} fiab={fiab} />
            {fiab.probant && <BacktestVol />}
          </Card>

          <Card title={`Détail des ${lignes.length} titres`} repliable ouvert={false} id="titres" rail="Titres">
            <table class="table">
              <thead><tr><th>Titre</th><th>Part</th><th>Risque<br /><small>{u?.vol_ia ? "3 ans · IA" : "3 ans"}</small></th><th>Montant</th></tr></thead>
              <tbody>{lignes.map((l) => {
                const t = reco.data?.titres?.[l.symbol];
                const maxP = Math.max(...lignes.map((x) => x.poids));
                const vi = volIADe.get(l.symbol), vh = volHistDe.get(l.symbol);
                return (
                  <tr>
                    <td><a href={`#/titre/${l.symbol}`}><b>{l.symbol}</b></a>{e.imposes.includes(l.symbol) && <small class="accent"> imposé</small>}
                      <br /><small class="muted">{t?.nom ?? ""}</small></td>
                    <td><div class="wbar"><div style={{ width: `${(l.poids / maxP) * 100}%` }} /></div>{pct(l.poids, 1, false)}</td>
                    <td class="nowrap">{pct(vh, 0, false)}{vi != null && <> · <b class={(vi ?? 0) > (vh ?? 0) ? "down" : "up"}>{pct(vi, 0, false)}</b></>}</td>
                    <td><b>{num(l.poids * capitalActions, 2)} €</b></td>
                  </tr>
                );
              })}</tbody>
            </table>
            <p class="hint">Risque = volatilité annuelle.{u?.vol_ia ? <> La seconde valeur est la prévision de l'IA pour les 6 prochains mois
              (verte si plus calme que l'historique), <BadgeTeste />.</> : ""} Touche un titre pour sa fiche.</p>
          </Card>

          <FaceAuxChocs u={uJour} lignes={lignes} capital={capitalActions} />

          <EncartFaisceau symbols={lignes.map((l) => l.symbol)} />

          {u && <AjusterTitres u={u} tous={uJour} e={e} maj={maj} retenus={lignes.map((l) => l.symbol)} volHistDe={volHistDe} />}


          {/* Passer à l'action (le bouton de la réponse y mène) */}
          <PlanAchat capital={capitalActions} lignes={lignes} prix={prix} eurusd={ov.data?.eurusd ?? null} annees={h.annees}
            seuil={frais ? seuilRentabilite(capitalActions, frais.totalFrais, frais.nbOrdres, params.fraisOrdre, params.fraisChange, choix.point.rendement) : null} />

          <Card title="Réglages du calcul" repliable ouvert={false}>
            <p class="hint" style={{ marginTop: 0 }}>Les réglages qui changent ce portefeuille. Tous les autres sont dans les <a href="#/parametres">Paramètres</a>.</p>
            <ReglageNombre label="Plafond par titre" valeur={params.poidsMax} min={0.05} max={1} pas={0.01} pctAff onChange={(v) => ecrireParametres({ poidsMax: v })} />
            <ReglageNombre label="Nombre maximal de titres" valeur={params.nMaxLignes} min={1} max={40} pas={1} onChange={(v) => ecrireParametres({ nMaxLignes: v })} />
            <ReglageNombre label="Frais par ordre (€)" valeur={params.fraisOrdre} min={0} max={10} pas={0.5} onChange={(v) => ecrireParametres({ fraisOrdre: v })} />
            <p class="hint">Mis à jour {ilYA(reco.data?.updated_at)} · {reco.data?.methode}</p>
          </Card>
        </>
      )}
    </div>
  );
}

/** Position d'une carte dans la page (pour les boutons qui y sautent). */
function posSection(id: string): number {
  const el = document.getElementById(id);
  return el ? el.getBoundingClientRect().top + window.scrollY : 0;
}

/** Badge « testée ✓ » : renvoie à la preuve (Analyse › Modèles IA). */
export function BadgeTeste({ texte = "testée" }: { texte?: string }) {
  return <a class="badge-teste" href="#/risque/ia" title="Voir la preuve">{texte} ✓</a>;
}

/** Choix de la volatilité : la prévision de l'IA n'est proposée que si elle est prouvée. */
export function ChoixSourceVol({ volIA, dispo, fiab, libelleIA }: {
  volIA: boolean; dispo: boolean; fiab: FiabiliteVol; libelleIA?: string;
}) {
  if (!fiab.probant) {
    return fiab.connu ? (
      <p class="hint">Risque mesuré sur <b>3 ans d'historique</b>. La prévision de l'IA est retirée : son dernier test
        (<a href="#/risque/ia">voir</a>) n'est pas probant.</p>
    ) : <p class="hint">Risque mesuré sur <b>3 ans d'historique</b>.</p>;
  }
  return (
    <div class="field" style={{ marginTop: 6 }}>Risque mesuré avec
      <div class="seg full" role="group" aria-label="Source de volatilité">
        <button class={!volIA ? "on" : ""} onClick={() => ecrireParametres({ sourceVol: "historique" })}>Historique 3 ans</button>
        <button class={volIA ? "on" : ""} disabled={!dispo} onClick={() => ecrireParametres({ sourceVol: "ia" })}>{libelleIA ?? `Prévision ${libelleSource(fiab.source)}`}</button>
      </div>
      <small class="muted">{fiab.source === "hybride" ? "Prévision sur 6 mois : ordre des titres par l'IA, niveau par HAR" : fiab.source === "har" ? "Prévision HAR sur 6 mois" : "Prévision de l'IA sur 6 mois"} <BadgeTeste />{!dispo && " · disponible après la prochaine synchronisation"}</small>
    </div>
  );
}

/** Jauge visuelle du risque : calme ↔ agité, avec le repère du S&P 500 (~18 %). */
function JaugeRisque({ vol, source, teste }: { vol: number; source: string; teste?: boolean }) {
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - 0.05) / 0.35) * 100))}%`;
  // Comparaison au marché (S&P 500 ≈ 18 % de volatilité par an sur longue période)
  const mot = vol < 0.144 ? "plus calme que le marché" : vol <= 0.216 ? "proche du marché" : vol < 0.28 ? "plus agité que le marché" : "beaucoup plus agité que le marché";
  return (
    <div style={{ marginTop: 10 }}>
      <p style={{ margin: 0 }}>Risque : <b>{pct(vol, 0, false)}</b> de volatilité par an, <b>{mot}</b> (S&P 500 ≈ 18 %).</p>
      <p class="hint" style={{ margin: "2px 0 0" }}>Mesuré avec : {source}{teste && <> <BadgeTeste texte="testé" /></>}</p>
      <div class="jauge"><span class="curseur" style={{ left: pos(vol) }} /><span class="spx" style={{ left: pos(0.18) }}>S&P 500</span></div>
      <div class="jauge-labels"><span>calme</span><span>agité</span></div>
    </div>
  );
}

/** Ajuster les titres : exclure ou imposer parmi les candidats ; même calcul derrière. */
/** Mot sur le risque d'un titre, comparé au S&P 500 (≈ 18 % par an). */
function motRisque(vol: number): string {
  return vol < 0.144 ? "calme" : vol <= 0.225 ? "comme le marché" : vol < 0.35 ? "agité" : vol < 0.6 ? "très agité" : "extrêmement agité";
}

function AjusterTitres({ u, tous, e, maj, retenus, volHistDe }: {
  u: Univers; tous?: Univers; e: Etat; maj: (p: Partial<Etat>) => void; retenus: string[]; volHistDe: Map<string, number>;
}) {
  const reco = useData(api.portefeuilleReco);
  const etat = (s: string) => (e.exclus.includes(s) ? "exclu" : e.imposes.includes(s) ? "impose" : "auto");
  const regler = (s: string, v: "exclu" | "auto" | "impose") => maj({
    exclus: v === "exclu" ? [...e.exclus.filter((x) => x !== s), s] : e.exclus.filter((x) => x !== s),
    imposes: v === "impose" ? [...e.imposes.filter((x) => x !== s), s] : e.imposes.filter((x) => x !== s),
  });
  const [q, setQ] = useState("");
  // ~500 titres : on montre ceux ajustés et retenus, puis le résultat de la recherche
  const ajustes = [...e.exclus, ...e.imposes];
  const qq = q.trim().toUpperCase();
  // Recherche dans tous les titres suivis (S&P 500, Nasdaq-100, ETF), pas seulement dans l'univers figé de la révision
  const base = tous ?? u;
  const horsSp = (s: string) => base.sp500?.[base.symbols.indexOf(s)] === false;
  const trouves = qq ? base.symbols.filter((s) => s.includes(qq) || (reco.data?.titres?.[s]?.nom ?? "").toUpperCase().includes(qq)).slice(0, 30) : [];
  // Pendant une recherche : les résultats seulement (sinon ils arrivent sous les titres retenus)
  const liste = [...new Set(qq ? trouves : [...ajustes, ...retenus])].filter((s) => base.symbols.includes(s) || u.symbols.includes(s) || e.exclus.includes(s));
  const risque = (s: string) => volHistDe.get(s) ?? reco.data?.titres?.[s]?.volatilite;
  return (
    <Card title="Ajuster les titres" repliable ouvert={false} class="ajuster">
      <p class="hint" style={{ marginTop: 0 }}>Exclus un titre que tu ne veux pas, ou impose un titre que tu veux, parmi les
        {" "}{base.symbols.length} titres {base.sp500?.includes(false)
          ? <>suivis (S&P 500, Nasdaq-100 et ETF). Les titres hors S&P 500 n'entrent dans le calcul que si tu les imposes.</>
          : lireMarche() === "eu" ? <>de la zone euro (éligibles au PEA : à vérifier chez le courtier).</> : <>du S&P 500.</>}
        {" "}Le portefeuille est recalculé avec exactement la même méthode et tes réglages.
        <Info>« Risque » = volatilité annuelle : de combien le cours s'écarte en général sur un an (2 années sur 3). Le S&P 500 est à
          environ 18 %. À 80 %, le cours peut facilement doubler ou perdre la moitié en un an ; au-delà de 100 %, encore plus.
          Un titre très agité peut quand même être retenu : mélangé à d'autres qui ne bougent pas en même temps, il pèse moins sur le risque
          du portefeuille qu'on ne le croit.</Info></p>
      <input type="search" placeholder={lireMarche() === "eu" ? "Chercher un titre (ex. MC.PA, LVMH)" : "Chercher un titre (ex. KO, Coca-Cola)"} value={q} aria-label="Chercher un titre"
        onInput={(ev) => setQ((ev.target as HTMLInputElement).value)} />
      {(e.exclus.length > 0 || e.imposes.length > 0) && <button class="link" onClick={() => maj({ exclus: [], imposes: [] })}>↺ Revenir au conseil</button>}
      <ul>{liste.map((s) => {
        const t = reco.data?.titres?.[s];
        const v = etat(s);
        return (
          <li><span class="nom"><b>{s}</b>{retenus.includes(s) && <small class="accent"> · retenu</small>}
            {horsSp(s) && <small class="muted"> · hors S&P 500</small>}
            <small>{t?.nom ?? ""}{risque(s) != null && <> · <span class="nowrap">risque {pct(risque(s), 0, false).replace(" ", "\u00a0")}/an</span>
              {" "}<span class="nowrap">({motRisque(risque(s)!)})</span></>}</small></span>
            <span class="tri" role="group" aria-label={`Réglage ${s}`}>
              <button class={v === "exclu" ? "on" : ""} onClick={() => regler(s, "exclu")}>Exclure</button>
              <button class={v === "auto" ? "on" : ""} onClick={() => regler(s, "auto")}>Auto</button>
              <button class={v === "impose" ? "on" : ""} onClick={() => regler(s, "impose")}>Imposer</button>
            </span></li>
        );
      })}</ul>
      {qq && !trouves.length && <p class="hint">Aucun titre suivi ne correspond.</p>}
    </Card>
  );
}

/** Backtest de la volatilité IA, à côté du choix (replié). */
function BacktestVol() {
  const bt = useData(api.backtestVol);
  const v = bt.data?.diagnostics?.variantes;
  if (!v) return null;
  return (
    <details class="details">
      <summary>Qu'aurait donné chaque choix depuis 2013 ?</summary>
      <div class="details-body">
        <table class="table small">
          <thead><tr><th>Risque mesuré</th><th>Risque réel</th><th>Rentab. / an</th><th>Pour 1 % de risque</th></tr></thead>
          <tbody>{([["hist_3a", "Historique 3 ans"], ["ia", "Prévision IA"]] as const).map(([k, nom]) => v[k] && (
            <tr><td>{nom}</td><td>{pct(v[k].vol_reelle, 1, false)}</td><td>{pct(v[k].rendement_annuel, 1, false)}</td>
              <td><b>{ratioPct(v[k].rendement_annuel, v[k].vol_reelle)}</b></td></tr>
          ))}</tbody>
        </table>
        <p class="hint">Portefeuille reconstruit chaque mois sur {bt.data.diagnostics.n_mois} mois. L'IA donne un portefeuille plus calme
          ({pct(bt.data.diagnostics.ia_vs_hist_3a?.part_mois_moins_risque, 0, false)} des mois), pour un rendement un peu plus faible.</p>
        <BarreSeuil t={-(bt.data.diagnostics.ia_vs_hist_3a?.t ?? 0)} seuil={2.5} />
      </div>
    </details>
  );
}

function ReglageNombre({ label, valeur, min, max, pas, pctAff, onChange }: {
  label: string; valeur: number; min: number; max: number; pas: number; pctAff?: boolean; onChange: (v: number) => void;
}) {
  return (
    <label class="field" style={{ marginTop: 8 }}>
      <span>{label} : <b>{pctAff ? pct(valeur, 0, false) : num(valeur, pas < 1 ? 1 : 0)}</b></span>
      <input type="range" min={min} max={max} step={pas} value={valeur} onInput={(ev) => onChange(Number((ev.target as HTMLInputElement).value))} />
    </label>
  );
}

/** Frontière efficiente : risque (x) / rentabilité attendue (y), point choisi en évidence. */
function Frontiere({ frontiere, choisi, cible }: { frontiere: { rendement: number; volatilite: number }[]; choisi: number; cible: number }) {
  const cfg = useCallback(() => {
    const pts = [...frontiere].sort((a, b) => a.volatilite - b.volatilite);
    const accent = cssVar("--accent");
    return {
      type: "line",
      data: {
        datasets: [
          { label: "Frontière efficiente", data: pts.map((p) => ({ x: p.volatilite * 100, y: p.rendement * 100 })),
            borderColor: cssVar("--info"), borderWidth: 2, pointRadius: 2, tension: 0.3 },
          { label: "Ton portefeuille", data: pts.filter((p) => Math.abs(p.rendement - choisi) < 1e-9).map((p) => ({ x: p.volatilite * 100, y: p.rendement * 100 })),
            borderColor: accent, backgroundColor: accent, pointRadius: 7, showLine: false },
          { label: "Objectif", data: [{ x: pts[0].volatilite * 100, y: cible * 100 }, { x: pts[pts.length - 1].volatilite * 100, y: cible * 100 }],
            borderColor: cssVar("--muted"), borderDash: [4, 3], borderWidth: 1, pointRadius: 0 },
        ],
      },
      options: {
        plugins: { legend: { position: "bottom" } },
        scales: {
          x: { type: "linear", title: { display: true, text: "Risque (volatilité %/an)", color: cssVar("--muted") } },
          y: { title: { display: true, text: "Rentabilité de long terme %/an (hypothèse)", color: cssVar("--muted") } },
        },
      },
    };
  }, [frontiere, choisi, cible]);
  if (frontiere.length < 2) return null;
  return <ChartBox config={cfg} height={220} label="Frontière efficiente : rentabilité attendue selon le risque" />;
}

/** Échelle d'un curseur : bornes aux extrémités, repère placé à sa vraie position. */
function Reperes({ min, max, repere, texte, gauche, droite, zoneMin }: {
  min: number; max: number; repere: number; texte: string; gauche?: string; droite?: string; zoneMin?: number;
}) {
  const x = ((repere - min) / (max - min)) * 100;
  const z = zoneMin != null ? Math.max(0, Math.min(100, ((zoneMin - min) / (max - min)) * 100)) : 0;
  return (
    <div class="reperes" aria-hidden="true">
      {z > 0 && <span class="hors" style={{ width: `${z}%` }} />}
      <span class="tic" style={{ left: `${x}%` }} />
      {/* Texte centré sur le repère, mais jamais hors de l'écran près des bords */}
      <span class="lib" style={{ left: `${x}%`, transform: `translateX(${x < 30 ? -x / 0.6 : x > 70 ? -100 + (100 - x) / 0.6 : -50}%)` }}>{texte}</span>
      <div class="bornes"><span>{pct(min, 0, false)}{gauche ? ` ${gauche}` : ""}</span><span>{pct(max, 0, false)}{droite ? ` ${droite}` : ""}</span></div>
    </div>
  );
}

/** Bulle « i » de la poche sans risque (METHODE § 4.34). */
function InfoPoche({ rendementPoche }: { rendementPoche: number }) {
  return (
    <Info>Avec 12 titres au plus, un portefeuille d'actions ne descend pas sous un certain risque. Pour tenir une limite plus basse, on garde
      le portefeuille d'actions le plus calme et on n'en achète qu'une partie : le risque baisse d'autant, la poche ne bouge pas. Ce portefeuille
      ne dépend que du risque, qui se prévoit, pas de la rentabilité supposée. Rendement supposé de la poche : {pct(rendementPoche, 1, false)}/an.
      Désactivable et réglable dans les Paramètres.</Info>
  );
}

/** Ce que l'objectif veut dire en euros, pour le portefeuille réellement choisi. */
function MontantsObjectif({ capital, point }: { capital: number; point: { rendement: number; volatilite: number } }) {
  const p1 = projection(capital, point.rendement, point.volatilite, 1, point.rendement);
  return (
    <p class="hint montants">Avec {num(capital, 0)} € dans ce portefeuille (risque {pct(point.volatilite, 0, false)}, rentabilité de long terme {pct(point.rendement, 1, false)}/an) :
      {" "}en moyenne <b class="up">+{num(capital * point.rendement, 0)} €/an</b> (hypothèse) ;
      {" "}une année ordinaire s'écarte de cette moyenne d'environ <b>±{num(capital * point.volatilite, 0)} €</b> ;
      {" "}une mauvaise année (1 sur 20) : <b class="down">{num(p1.bas - capital, 0)} €</b>.
      <Info>« Année ordinaire » : environ 2 années sur 3 restent dans cet écart (une volatilité). « Mauvaise année » : le mauvais cas 5 % de la
        projection à 1 an (loi de Student, queues épaisses). La moyenne vient de l'hypothèse de rentabilité de long terme : ce n'est pas une prévision.</Info></p>
  );
}
