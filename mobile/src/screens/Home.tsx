import { calculerHumeur, creditChoisi, texteVolZone, useCran } from "../credit";
import { CurseurCredit } from "./Credit";
import { useEffect, useState } from "preact/hooks";
import { etatDonnees } from "../sync";
import { api, lirePositions, type Position, surChangementSession, utilisateurCourant } from "../api";
import { Card, ChoixMarche, Details, Info, Loading, OfflineNote, RangeBar, ReglagesButton, Stat, toneOf, useData, Verifier } from "../components";
import { dateFr, ilYA, moisAn, num, pct, ratioPct } from "../format";
import { zoneOf } from "../ranges";
import { useParametres } from "../settings";
import { BadgeTeste, usePortefeuilleCible } from "./Portfolio";
import { libelleSource } from "../fiabilite";
import { EntrainerButton } from "./Relance";
import { InfoHypotheseRendement, RatiosRisque } from "../ratios";
import { infoMarche, lireMarche, tauxConversion } from "../marche";
import { combiner, useResumes, type ResumePortefeuille } from "../ensemble";
import { alertePoche } from "../poche";

/** Accueil : trois questions — où en est mon argent, que me conseille l'appli, comment va le marché. */
export function Home({ go }: { go: (h: string) => void }) {
  const ov = useData(api.overview);
  const sync = useData(api.lastSync);
  const o = ov.data;
  const s = sync.data;

  return (
    <div class="screen">
      <header class="screen-head">
        <div>
          <h1>Thésée</h1>
          <p class="sub">
            {s ? <>Données {etatDonnees(s.status)} · {ilYA(s.finished_at ?? s.started_at)}</> : "—"}
            {o?.date && <> · clôture du {dateFr(o.date)}</>}
          </p>
        </div>
        <EntrainerButton />
        <ReglagesButton />
      </header>
      <ChoixMarche />
      <OfflineNote res={ov.res} />

      {/* Ordre choisi par l'utilisateur (UX § 34) : le marché, puis mon argent, mes portefeuilles, le conseil */}
      {ov.loading && !o ? <Loading /> : o && <Humeur o={o} go={go} />}
      <MonArgent go={go} />
      <Ensemble />
      <Conseil go={go} />

      <p class="foot">Les performances passées ne préjugent pas des performances futures. Thésée ne passe aucun ordre à ta place et
        n'est pas un conseil en investissement personnalisé : elle ne connaît ni ta situation, ni tes objectifs.</p>
    </div>
  );
}

/** Où en est mon argent : valeur, plus-value, besoin de rééquilibrer. */
function MonArgent({ go }: { go: (h: string) => void }) {
  const p = useParametres();
  const snap = useData(api.snapshot);
  const ov = useData(api.overview);
  const [connecte, setConnecte] = useState<boolean | undefined>(undefined);
  const [positions, setPositions] = useState<Position[] | null>(null);
  useEffect(() => {
    const lire = () => utilisateurCourant().then((u) => {
      setConnecte(Boolean(u));
      if (u) lirePositions().then(setPositions).catch(() => setPositions([]));
    });
    lire();
    return surChangementSession(lire);
  }, []);

  if (connecte === undefined) return null;
  if (!connecte) {
    return (
      <Card title="Mon argent">
        <p class="hint" style={{ marginTop: 0 }}>Connecte-toi pour suivre ce que tu possèdes : valeur, gain ou perte, et quand rééquilibrer.</p>
        <button class="more" onClick={() => go("#/positions")}>Suivre mes positions ›</button>
      </Card>
    );
  }
  if (!positions || !snap.data) return <Card title="Mon argent"><Loading /></Card>;
  if (!positions.length) {
    return (
      <Card title="Mon argent">
        <p class="hint" style={{ marginTop: 0 }}>Aucune position enregistrée. Passe tes premiers ordres depuis le portefeuille conseillé.</p>
        <button class="more" onClick={() => go("#/portefeuille")}>Voir le portefeuille conseillé ›</button>
      </Card>
    );
  }
  const fx = tauxConversion(ov.data?.eurusd);   // Europe : cours en euros (taux 1)
  const cours = new Map(snap.data.map((x) => [x.symbol, x.close / fx]));
  let investi = 0, valeur = 0;
  const parTitre = new Map<string, number>();
  for (const x of positions) {
    investi += x.quantite * (x.prix_achat_eur ?? 0) + (x.frais_eur ?? 0);
    const v = x.quantite * (cours.get(x.symbol) ?? x.prix_achat_eur ?? 0);
    valeur += v;
    parTitre.set(x.symbol, (parTitre.get(x.symbol) ?? 0) + v);
  }
  const pv = valeur - investi;
  const depasse = [...parTitre.entries()].filter(([, v]) => valeur > 0 && v / valeur > p.seuilReequilibrage).map(([k]) => k);
  return (
    <Card title="Mon argent" right={<button class="link" onClick={() => go("#/positions")}>Détails ›</button>}>
      <div class="stats">
        <Stat label="Valeur" value={`${num(valeur, 2)} €`} />
        <Stat label="Gain / perte" value={`${pv >= 0 ? "+" : ""}${num(pv, 2)} €`} sub={investi > 0 ? pct(pv / investi, 1) : ""} tone={pv >= 0 ? "good" : "bad"} />
      </div>
      {depasse.length
        ? <div class="note warn">À rééquilibrer : {depasse.join(", ")} dépasse {pct(p.seuilReequilibrage, 0, false)} du portefeuille.</div>
        : <p class="hint">Rien à faire : aucune ligne ne dépasse {pct(p.seuilReequilibrage, 0, false)} du portefeuille.</p>}
    </Card>
  );
}

/** Vue d'ensemble des deux portefeuilles, en euros (METHODE § 4.46, UX § 17). */
function Ensemble() {
  const { us, eu } = useResumes();
  if (!us && !eu) return null;
  if (!us || !eu) {
    const autre = us ? "Europe" : "USA";
    return (
      <Card title="Mes portefeuilles">
        <p class="hint" style={{ marginTop: 0 }}>Ouvre une fois le portefeuille {us ? "Europe" : "États-Unis"} (bouton {autre} en haut)
          pour voir l'ensemble de ton argent : total, part de chacun et risque de l'ensemble.</p>
      </Card>
    );
  }
  const x = combiner(us, eu, eu.lien?.correlation);
  if (!x) return null;
  const date = (r: ResumePortefeuille) => dateFr(r.date);
  const autre = lireMarche() === "us" ? eu : us;
  return (
    <Card title="Mes portefeuilles">
      <p class="verdict" style={{ marginTop: 0 }}><b>{num(x.total, 0)} €</b> au total : États-Unis {num(us.capital, 0)} € ({pct(x.a, 0, false)}),
        Europe {num(eu.capital, 0)} € ({pct(x.b, 0, false)}).</p>
      {(us.poche || eu.poche) && (
        <ul class="achats poches">
          {([["USA", us], ["Europe", eu]] as const).flatMap(([nom, r]) => [
            <li><b>{nom} · base</b><span class="muted ellipsis">{pct((r.capital - (r.poche?.capital ?? 0)) / x.total, 0, false)} du total</span>
              <b class="nowrap">{num(r.capital - (r.poche?.capital ?? 0), 0)} €</b></li>,
            ...(r.poche ? [<li><b>{nom} · risqué</b><span class="muted ellipsis">{pct(r.poche.capital / x.total, 0, false)} du total ·
              {" "}<span class={alertePoche(r.poche.partRisque) ? "down" : ""}>{pct(r.poche.partRisque, 0, false)} du risque {nom === "USA" ? "américain" : "européen"}
              {alertePoche(r.poche.partRisque) ? " (au-dessus de 25 %)" : ""}</span></span>
              <b class="nowrap">{num(r.poche.capital, 0)} €</b></li>] : []),
          ])}
        </ul>
      )}
      <div class="stats">
        <Stat label="Risque de l'ensemble" value={x.volatilite != null ? `${pct(x.volatilite, 0, false)}/an` : "—"} sub="en euros"
          tone={x.volatilite != null ? toneOf("volatility", x.volatilite) : undefined} />
        <Stat label="Rentabilité" value={`${pct(x.rendement, 1, false)}/an`} sub="hypothèse, en euros" />
      </div>
      {x.volatilite != null && x.rho != null ? (
        <p class="hint">Les deux marchés ne bougent pas tout à fait ensemble (corrélation {num(x.rho, 2)}) : le risque de l'ensemble est
          de {pct(x.volatilite, 1, false)} au lieu de {pct(x.volSansDiversification, 1, false)}.
          <Info>Risque de l'ensemble = √(a² σ²_US + b² σ²_EU + 2 a b ρ σ_US σ_EU), a et b étant les parts de chaque portefeuille, σ leur
            risque en euros (vu d'euros pour les États-Unis). ρ est la corrélation des rentabilités hebdomadaires du S&P 500 vu d'euros
            et de l'indice européen sur 3 ans ({eu.lien?.semaines ?? "—"} semaines) : ce sont les indices, pas tes deux portefeuilles.
            Chaque portefeuille reste calculé seul, sur son compte (compte-titres, PEA). Une poche risquée compte dans le risque de
            son marché ; aux États-Unis, son risque vu d'euros est approché par le rapport euros / dollars de la base.</Info></p>
      ) : <p class="hint">Le risque de l'ensemble s'affichera après la prochaine mise à jour des données.</p>}
      <p class="hint">Part exposée au dollar : <b>{pct(x.partDollar, 0, false)}</b> de ton argent.
        {us.enDollars ? " Les chiffres américains sont en dollars (change pas encore mesuré)." : ""}</p>
      <p class="hint">Calculé avec tes objectifs des deux marchés ({lireMarche() === "us" ? "Europe" : "États-Unis"} : résumé du {date(autre)}).</p>
    </Card>
  );
}

/** Ce que conseille l'appli pour mon objectif. */
function Conseil({ go }: { go: (h: string) => void }) {
  const { e, h, choix, lignes, volIA, fiab, melange, capitalBase, resPoche } = usePortefeuilleCible();
  if (!choix || !melange) return null;
  const pt = melange;   // poche sans risque comprise (METHODE § 4.34)
  const poche = melange.partActions < 1;
  return (
    <Card title="Portefeuille conseillé" class="tint-accent" right={<button class="link" onClick={() => go("#/portefeuille")}>Ouvrir ›</button>}>
      <p class="verdict" style={{ marginTop: 0 }}>Pour <b>{num(capitalBase, 0)} €</b>{resPoche ? " (base ; la poche risquée est à part)" : ""} sur <b>{h.label}</b> :
        {" "}{lignes.length} titres{poche ? ` (${pct(melange.partActions, 0, false)} en actions, le reste dans une poche sans risque)` : ""}, risque <b>{pct(pt.volatilite, 0, false)}</b> par an{volIA ? ` (prévu, ${libelleSource(fiab.source)}, testé)` : ""},
        rentabilité de long terme <b>{pct(pt.rendement, 1, false)}</b> par an (hypothèse<InfoHypotheseRendement />).</p>
      <div class="stats">
        <Stat label="Volatilité" value={pct(pt.volatilite, 0, false)} sub={volIA ? <>prévue ({libelleSource(fiab.source)}) <BadgeTeste /></> : "historique 3 ans"} tone={toneOf("volatility", pt.volatilite)} />
        <RatiosRisque rendement={pt.rendement} vol={pt.volatilite} />
      </div>
      <Verifier href="#/parametres/calculs/risque" />
    </Card>
  );
}

/** Humeur du marché en une phrase : volatilité attendue, crédit, largeur de la tendance (UX §§ 34 et 36). */
function Humeur({ o, go }: { o: any; go: (h: string) => void }) {
  // Le crédit est jugé sur la période choisie au curseur (METHODE § 4.69) ; par défaut toute la série High Yield
  const [cran] = useCran();
  const mc = creditChoisi(o, cran);
  const eu = infoMarche().code === "eu";
  // Europe (METHODE § 4.71) : la nervosité du marché européen remplace le VIX américain, s'il est publié
  const vz = eu ? o.vol_zone ?? null : null;
  const { zv, zc, zt, tension } = calculerHumeur(o.vix, mc?.pct, o.pct_above_ma200, vz?.pct);
  const [mot, couleur, conseil] = tension <= 1 ? ["Calme", "var(--up)", "Aucune action particulière."]
    : tension <= 3 ? ["Normal", "var(--accent)", "Rien d'inhabituel : aucune action particulière."]
      : ["Tendu", "var(--down)", "Ne vends pas dans la panique : les baisses font partie du parcours."];
  // La cause à côté du mot (UX § 36) : les indicateurs au plus haut ; en « Normal », ils sont « à surveiller ».
  const hauts = [zv === 2 && (vz ? ["de la volatilité", "la volatilité"] : ["du VIX", "le VIX"]), zc === 2 && ["du crédit", "le crédit"],
    zt === 2 && ["de la tendance", "la tendance"]]
    .filter(Boolean) as string[][];
  const joindre = (x: string[]) => x.length < 2 ? x.join("") : `${x.slice(0, -1).join(", ")} et ${x[x.length - 1]}`;
  const cause = hauts.length === 0 ? null
    : tension > 3 ? `à cause ${joindre(hauts.map((h) => h[0]))}` : `à surveiller : ${joindre(hauts.map((h) => h[1]))}`;
  const zVix = zoneOf("vix", o.vix);
  const zVz = vz ? zoneOf("vol_zone_pct", vz.pct) : null;
  // La phrase, avec les mots des pastilles (UX § 36)
  const etats = [
    zv == null ? null : vz ? `volatilité européenne ${["calme", "normale", "en stress"][zv]}` : `${infoMarche().vix} ${["calme", "normal", "en stress"][zv]}`,
    zc == null ? null : `crédit ${["serré", "normal", "tendu"][zc]}`,
    zt == null ? null : `tendance ${["forte", "mitigée", "faible"][zt]}`,
  ].filter(Boolean);
  const phrase = `${etats.join(", ").replace(/^./, (c) => c.toUpperCase())}. ${conseil}`;
  return (
    <Card title="Humeur du marché">
      <div class="humeur"><span class="pastille" style={{ background: couleur }} />
        <span><b>{mot}</b>{cause && <> · {cause}</>}
          {vz ? <span class="muted"> · {vz.source === "vstoxx" ? `VSTOXX ${num(vz.valeur, 1)}` : `Euro Stoxx 50 : ${num(vz.valeur, 0)} % sur 1 mois`}
            {zVz ? ` (${zVz.nom.toLowerCase()})` : ""}</span>
            : o.vix != null && <span class="muted"> · {infoMarche().vix} {num(o.vix, 1)}{zVix ? ` (${zVix.nom.toLowerCase()})` : ""}</span>}</span></div>
      <p class="hint">{phrase}</p>
      {vz ? <>
        <RangeBar k="vol_zone_pct" v={vz.pct} />
        <p class="hint">{texteVolZone(vz, moisAn, num)}</p>
      </> : <RangeBar k="vix" v={o.vix} />}
      <CurseurCredit o={o} eu={eu} />
      {zt != null && (
        <div class="ligne-indic">
          <div class="rb-head"><span class="rb-label">Titres en tendance haussière</span>
            <span class="rb-value">{Math.round(o.pct_above_ma200)} % <span class={`badge ${["good", "neutral", "bad"][zt]}`}>{["Forte", "Mitigée", "Faible"][zt]}</span></span></div>
          <p class="hint">Au-dessus de leur moyenne des 200 derniers jours. Forte au-dessus de 60 %, faible sous 40 %.</p>
        </div>
      )}
      <Details summary="Définitions et détail">
        {eu
          ? <p class="hint">{vz?.source === "vstoxx"
              ? <>VSTOXX : volatilité que le marché des options anticipe pour l'Euro Stoxx 50 sur le prochain mois (source : STOXX).</>
              : vz ? <>Volatilité européenne : volatilité réelle de l'Euro Stoxx 50 sur le dernier mois (substitut du VSTOXX, indisponible
                gratuitement aujourd'hui).</>
                : <>VIX (États-Unis) : volatilité attendue du S&P 500, repère mondial de la peur.</>}{" "}
            MM200 : moyenne des 200 derniers jours, ici sur les titres de la zone euro.
            High Yield : surcoût d'emprunt des entreprises fragiles de la zone euro par rapport aux emprunts d'État, par an.</p>
          : <p class="hint">VIX : volatilité attendue du S&P 500 (indice de la peur). MM200 : moyenne des 200 derniers jours.
            High Yield : surcoût d'emprunt des entreprises les plus fragiles par rapport à l'État américain, par an.</p>}
        {vz && o.vix != null && <p class="hint">VIX (États-Unis) : {num(o.vix, 1)}{zVix ? ` (${zVix.nom.toLowerCase()})` : ""}, repère
          mondial de la peur ; sur l'onglet Europe, l'humeur utilise la nervosité du marché européen.</p>}
        <p class="hint">L'humeur additionne les trois : chaque indicateur compte 0 (calme), 1 (normal) ou 2 (au plus haut). Jusqu'à 1 :
          Calme ; jusqu'à 3 : Normal ; au-delà : Tendu.</p>
        <Verifier href="#/risque" label="Voir le détail" />
      </Details>
    </Card>
  );
}
