// Chercher, parcourir, inclure ou exclure un titre depuis « Ce que j'achète » (docs/UX_2026-12.md § 13).
// Chaque ligne (conseillée, trouvée ou parcourue) a la même carte de présentation et le même petit bouton ⋯
// (Auto · Inclure · Exclure). La méthode ne change pas : « Inclure » impose le titre dans le calcul (METHODE § 4.39).
import { Presentation } from "./Presentation";
import type { ComponentChildren } from "preact";
import { useMemo, useState } from "preact/hooks";
import { Info } from "../components";
import { num, pct } from "../format";
import { lireMarche, repereMarche } from "../marche";
import { rendementsAttendus, variance, type Univers } from "../optim";
import { betaEtVarianceTitre, courbesScenarios, type Scenarios } from "../scenarios";
import type { Parametres } from "../settings";
import type { Snapshot } from "../api";
import { chercherTitres, filtrerTrier, motRisque, RAISON_HISTORIQUE, raisonHorsCalcul, reglerTitre, secteursDe, type EtatTitre, type Reglages, type TitreListe, type Tri } from "../titres";
import { CourbesScenarios } from "./Scenarios";
import { ProbaGainBarres, ResumeFaisceauLigne } from "./Presomptions";

const PAR_PAGE = 30;

/** Tous les titres suivis du marché, avec le risque du calcul (3 ans). Les ETF ne figurent que s'ils sont dans le calcul
 *  (on peut les imposer, METHODE § 4.39) ; l'ETF qui sert d'indice européen n'y est pas. */
export function listeTitres(snap: Snapshot[] | undefined, uJour: Univers | undefined,
  noms?: Record<string, { nom: string; secteur: string | null }>): TitreListe[] {
  const idx = new Map((uJour?.symbols ?? []).map((s, i) => [s, i]));
  const vol = (s: string) => {
    const i = idx.get(s);
    return i == null || !uJour ? null : Math.sqrt(Math.max(variance(uJour, i), 0));
  };
  const vus = new Set<string>();
  const l: TitreListe[] = [];
  for (const x of snap ?? []) {
    if (vus.has(x.symbol)) continue;
    vus.add(x.symbol);
    if (x.is_etf && !idx.has(x.symbol)) continue;
    l.push({ symbol: x.symbol, nom: x.nom ?? noms?.[x.symbol]?.nom ?? "", secteur: x.secteur ?? null, risque: vol(x.symbol),
      chg1a: x.chg_1y ?? null, dansCalcul: idx.has(x.symbol),
      raison: idx.has(x.symbol) ? null : raisonHorsCalcul(x.z_score, x.secteur) });
  }
  // Titres du calcul absents de l'instantané (rare) : on les garde, avec le nom publié avec le portefeuille
  for (const s of uJour?.symbols ?? []) {
    if (vus.has(s)) continue;
    l.push({ symbol: s, nom: noms?.[s]?.nom ?? "", secteur: noms?.[s]?.secteur ?? null, risque: vol(s), chg1a: null, dansCalcul: true });
  }
  return l;
}

/** Choix Auto · Inclure · Exclure (« Inclure » grisé si le titre n'a pas assez d'historique pour le calcul). */
export function ChoixTitre({ symbol, etat, regler, dansCalcul = true, raison = RAISON_HISTORIQUE }: {
  symbol: string; etat: EtatTitre; regler: (v: EtatTitre) => void; dansCalcul?: boolean; raison?: string | null;
}) {
  return (
    <div class="choix-titre">
      <span class="tri" role="group" aria-label={`Dans mon portefeuille : ${symbol}`}>
        <button class={etat === "auto" ? "on" : ""} onClick={() => regler("auto")}
          title="Le calcul décide">Auto</button>
        <button class={etat === "inclus" ? "on" : ""} onClick={() => regler("inclus")} disabled={!dansCalcul && etat !== "inclus"}
          title={dansCalcul ? "Toujours dans le portefeuille" : raison ?? RAISON_HISTORIQUE}>Inclure</button>
        <button class={etat === "exclu" ? "on" : ""} onClick={() => regler("exclu")}
          title="Jamais dans le portefeuille">Exclure</button>
      </span>
      <small class="muted">{etat === "auto" ? "le calcul décide" : etat === "inclus" ? "toujours dans le portefeuille" : "jamais dans le portefeuille"}</small>
      {!dansCalcul && <small class="muted">{raison ?? RAISON_HISTORIQUE}</small>}
    </div>
  );
}

/** Une ligne de la liste : symbole, nom, valeur à droite, bouton ⋯ ; touchée, elle ouvre sa carte de présentation. */
export function LigneTitre({ symbol, nom, droite, etiquettes, ouverte, basculer, menu, basculerMenu, trouve, carte, choix }: {
  symbol: string; nom: string; droite: ComponentChildren; etiquettes?: ComponentChildren; ouverte: boolean; basculer: () => void;
  menu: boolean; basculerMenu: () => void; trouve?: boolean; carte: () => ComponentChildren; choix: () => ComponentChildren;
}) {
  return (
    <>
      <li class={`cliquable ligne-titre ${ouverte ? "ouverte" : ""} ${trouve ? "trouve" : ""}`} role="button" tabIndex={0} aria-expanded={ouverte}
        onClick={basculer}
        onKeyDown={(ev) => { if (ev.target === ev.currentTarget && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); basculer(); } }}>
        <b class="accent">{symbol}</b>
        <span class="muted ellipsis">{nom}{etiquettes}</span>
        <b class="nowrap">{droite}<span class="chevron-ligne" aria-hidden="true">›</span></b>
        <button class={`btn-plus ${menu ? "on" : ""}`} aria-label={`Inclure ou exclure ${symbol}`} aria-expanded={menu}
          onClick={(ev) => { ev.stopPropagation(); basculerMenu(); }}>⋯</button>
      </li>
      {menu && <li class="achat-detail menu-titre">{choix()}</li>}
      {ouverte && <li class="achat-detail">{carte()}</li>}
    </>
  );
}

/** Carte de présentation d'un titre : scénarios bull / flat / bear, chances de gain, indicateurs, fiche.
 *  Titre non retenu : montant d'une ligne moyenne du portefeuille, écrit en clair. */
export function CarteTitre({ symbol, montant, ligneMoyenne, u, params, annees, label, sc, volIA, choix, raison }: {
  symbol: string; montant: number; ligneMoyenne: boolean; u: Univers | undefined; params: Parametres; annees: number; label: string;
  sc: Scenarios; volIA: boolean; choix?: ComponentChildren; raison?: string | null;
}) {
  const bv = u ? betaEtVarianceTitre(u, symbol) : null;
  const i = u ? u.symbols.indexOf(symbol) : -1;
  return (
    <>
      <Presentation symbol={symbol} />
      {ligneMoyenne && bv && <p class="hint" style={{ marginTop: 0 }}>Pour <b>{num(montant, 0)} €</b>, le montant d'une ligne moyenne de ton
        portefeuille. Le conseil n'a pas choisi ce titre.</p>}
      {bv ? <CourbesScenarios c={courbesScenarios(montant, bv.beta, bv.variance, params.tauxSansRisque, annees, sc, 1, 0, repereMarche().vol)} sc={sc}
        montant={montant} hauteur={160} label={`${symbol} : scénarios bull, flat et bear sur ${label}`} />
        : <p class="hint">{raison ?? RAISON_HISTORIQUE} Scénarios indisponibles.</p>}
      {u && i >= 0 && (() => {
        const mu = rendementsAttendus(u, params)[i];
        const vol = (volIA ? u.vol_ia?.[i] : null) ?? Math.sqrt(Math.max(variance(u, i), 0));
        return <ProbaGainBarres rendement={mu} volatilite={vol} compact />;
      })()}
      <ResumeFaisceauLigne symbol={symbol} />
      {choix}
      <a class="link" href={`#/titre/${symbol}`}>Fiche de {symbol} ›</a>
    </>
  );
}

/** Risque annuel écrit avec son mot (« 38 %/an, très agité »). */
export function texteRisque(vol: number | null | undefined, court = false) {
  if (vol == null) return null;
  const v = pct(vol, 0, false).replace(" ", " ");
  return court ? <>{v}/an</> : <>risque {v}/an <span class="nowrap">({motRisque(vol, repereMarche().vol)})</span></>;
}

/** Aide sur le risque (ancienne carte « Ajuster les titres »). */
export function InfoRisque() {
  return (
    <Info>« Risque » = volatilité annuelle : de combien le cours s'écarte en général sur un an (2 années sur 3). {lireMarche() === "eu"
      ? `L'indice de la zone euro est à environ ${pct(repereMarche().vol, 0, false)}` : "Le S&P 500 est à environ 18 %"}. À 80 %, le cours peut facilement doubler ou perdre la moitié en un an ; au-delà de 100 %, encore plus.
      Un titre très agité peut quand même être retenu : mélangé à d'autres qui ne bougent pas en même temps, il pèse moins sur le risque
      du portefeuille qu'on ne le croit. « Inclure » garde un titre quel que soit le calcul (au moins 3 % du portefeuille) ; « Exclure »
      l'écarte. Le portefeuille est recalculé avec la même méthode et tes réglages.</Info>
  );
}

/** Recherche et parcours de tous les titres suivis, sous la liste conseillée. */
export function ChercherParcourir({ liste, ligne }: {
  liste: TitreListe[]; ligne: (t: TitreListe, zone: string, droite: ComponentChildren) => ComponentChildren;
}) {
  const [q, setQ] = useState("");
  const [parcours, setParcours] = useState(false);
  const [secteur, setSecteur] = useState<string>("");
  const [tri, setTri] = useState<Tri>("nom");
  const [n, setN] = useState(PAR_PAGE);
  const eu = lireMarche() === "eu";
  const trouves = useMemo(() => chercherTitres(q, liste), [q, liste]);
  const secteurs = useMemo(() => secteursDe(liste), [liste]);
  const parcourus = useMemo(() => (parcours ? filtrerTrier(liste, secteur || null, tri) : []), [parcours, liste, secteur, tri]);
  const droite = (t: TitreListe) => tri === "an" && parcours && !q
    ? (t.chg1a == null ? "—" : `${t.chg1a >= 0 ? "+" : ""}${pct(t.chg1a, 0, false)}`)
    : t.dansCalcul ? texteRisque(t.risque, true) ?? "—" : <small class="muted">hors calcul</small>;
  return (
    <div class="chercher-titres">
      <div class="recherche-ligne">
        <input type="search" value={q} aria-label="Ajouter un titre"
          placeholder={eu ? "Ajouter un titre (ex. MC.PA, LVMH)" : "Ajouter un titre (ex. NVDA, Nvidia)"}
          onInput={(ev) => setQ((ev.target as HTMLInputElement).value)} />
        <InfoRisque />
      </div>
      {q.trim() && (
        trouves.length
          ? <ul class="achats trouves">{trouves.map((t) => ligne(t, "recherche", droite(t)))}</ul>
          : <p class="hint">Aucun titre suivi ne correspond.</p>
      )}
      {!q.trim() && (
        <button class="link parcourir-bouton" aria-expanded={parcours} onClick={() => { setParcours(!parcours); setN(PAR_PAGE); }}>
          {parcours ? "Fermer la liste" : `Parcourir les ${liste.length} titres ${eu ? "de la zone euro" : "suivis (S&P 500, Nasdaq-100)"} ›`}
        </button>
      )}
      {parcours && !q.trim() && (
        <div class="parcourir">
          <div class="parcourir-filtres">
            <select value={secteur} aria-label="Secteur" onChange={(ev) => { setSecteur((ev.target as HTMLSelectElement).value); setN(PAR_PAGE); }}>
              <option value="">Tous secteurs</option>
              {secteurs.map((s) => <option value={s}>{s}</option>)}
            </select>
            <span class="tri" role="group" aria-label="Trier par">
              {([["nom", "Nom"], ["risque", "Risque"], ["an", "Sur 1 an"]] as const).map(([k, l]) => (
                <button class={tri === k ? "on" : ""} onClick={() => { setTri(k); setN(PAR_PAGE); }}>{l}</button>
              ))}
            </span>
          </div>
          <p class="hint">{parcourus.length} titres{secteur ? ` (${secteur})` : ""}
            {tri === "risque" ? ", du plus calme au plus agité" : tri === "an" ? ", de la plus forte hausse sur un an à la plus forte baisse" : ""}.
</p>
          <ul class="achats trouves">{parcourus.slice(0, n).map((t) => ligne(t, "parcours", droite(t)))}</ul>
          {n < parcourus.length && <button class="more" onClick={() => setN(n + PAR_PAGE)}>Voir {Math.min(PAR_PAGE, parcourus.length - n)} de plus</button>}
        </div>
      )}
    </div>
  );
}

/** Réglages en cours : titres inclus, titres exclus (un toucher les remet en Auto), retour au conseil. */
export function ResumeReglages({ reglages, maj, retenus }: {
  reglages: Reglages; maj: (r: Reglages) => void; retenus: string[];
}) {
  const { exclus, imposes } = reglages;
  if (!exclus.length && !imposes.length) return null;
  const inclusAbsents = imposes.filter((s) => !retenus.includes(s));
  return (
    <div class="resume-reglages">
      {imposes.length > 0 && <p class="hint">Inclus par toi : <b>{imposes.join(", ")}</b>. Gardés quel que soit le calcul (au moins 3 %) ;
        le risque et la rentabilité affichés en tiennent compte.{inclusAbsents.length > 0 && <> Pas encore dans la liste : {inclusAbsents.join(", ")} (calcul
          en cours ou titre hors calcul).</>}</p>}
      {exclus.length > 0 && <p class="hint">Exclus : {exclus.map((s, k) => (
        <>{k > 0 && " · "}<button class="link lien-exclu" onClick={() => maj(reglerTitre(reglages, s, "auto"))}
          aria-label={`Remettre ${s} en Auto`}>{s} ↺</button></>
      ))} <small>(touche pour le remettre)</small></p>}
      <button class="link" onClick={() => maj({ exclus: [], imposes: [] })}>↺ Revenir au conseil</button>
    </div>
  );
}
