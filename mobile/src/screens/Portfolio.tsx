import { useCallback, useEffect, useMemo, useState } from "preact/hooks";
import { api } from "../api";
import { BarreSeuil, Card, ChartBox, cssVar, HelpButton, Info, Loading, OfflineNote, ReglagesButton, Stat, toneOf, useData, Verifier, ChoixMarche } from "../components";
import { avecHorsIndice, frontiere as calculerFrontiere, horsIndiceNonImposes, rendementsAttendus, secondairesNonImposees, sousUnivers, tangent, variance, type Univers } from "../optim";
import { calculerPoche, candidatsExclus, clePoche, ecrireLignesPoche, usePoche } from "../poche";
import { CarteApport } from "./Apport";
import { CartePoche } from "./PocheRisquee";
import { CurseurLignes } from "./CurseurLignes";
import { CarteEtf } from "./CarteEtf";
import { ecrireParametres, nbModifies, useParametres } from "../settings";
import { dateFr, ilYA, num, pct, ratioPct } from "../format";
import { autreSourceTientMieux, choisirMarge, seuilRentabilite, choisirPoint, choisirPointRisque, HORIZON_DEFAUT, HORIZONS, melangePoche, planAchat, projection } from "../strategy";
import { libelleSource, mentionSurvivants, univers as universFiable, useFiabiliteVol, type FiabiliteVol } from "../fiabilite";
import { choisirRevision, prochaineRevision, revisionSautee } from "../revision";
import { MonteCarlo } from "./MonteCarlo";
import { PlanAchat } from "./PlanAchat";
import { FaceAuxChocs, type UniversJour } from "./FaceAuxChocs";
import { EntrainerButton } from "./Relance";
import { InfoHypotheseRendement, RatiosRisque } from "../ratios";
import { allerA } from "../rail";
import { betaEtVariance, courbesScenarios, scenariosDe } from "../scenarios";
import { CourbesScenarios } from "./Scenarios";
import { CourbePassee, type CourbesPassees } from "./CourbePassee";
import { EncartFaisceau, ProbaGainBarres } from "./Presomptions";
import { cleMarche, infoMarche, lireMarche, repereMarche, tauxConversion, VOL_REPERE_US } from "../marche";
import { etatTitre, reglerTitre, type EtatTitre } from "../titres";
import { CarteTitre, ChercherParcourir, ChoixTitre, LigneTitre, listeTitres, ResumeReglages } from "./ChoixTitres";
import type { ComponentChildren } from "preact";
import { covDollar, vuDEuros, type Change, type VuDEuros } from "../change";
import { ecrireResume, type LienMarches } from "../ensemble";
import { bilanSuivi, suiviDeRevision, type BilanSuivi, type Suivi, type SuiviRevision } from "../suivi";
import { concentration, MEME_SOCIETE } from "../concentration";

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
  // Plafond par secteur (METHODE § 4.53) : seulement si la révision en vigueur le porte (Europe, à partir de juillet 2027)
  const plafondSecteur = (revision?.univers_facteurs as Univers | undefined)?.plafond_secteur ?? null;
  // Une société, une seule ligne (METHODE § 4.56) : GOOG retirée si GOOGL est là, sauf si tu l'as incluse
  const frontiere = useMemo(() => (u ? calculerFrontiere(sousUnivers(u, [...e.exclus, ...horsIndiceNonImposes(u, e.imposes),
    ...secondairesNonImposees(u, e.imposes, e.exclus)]),
    { ...params, imposes: e.imposes, plafondSecteur })
    : reco.data?.frontiere ?? []),
    [u, revision?.date, plafondSecteur, reco.data?.frontiere, params.tauxSansRisque, params.primeRisque, params.poidsHistorique, params.poidsMax, params.nMaxLignes,
      params.poidsMin, params.sourceVol, fiab.probant, e.exclus.join(","), e.imposes.join(",")]);
  const modifies = nbModifies(params);
  const choix = e.mode === "risque" ? choisirPointRisque(frontiere, e.volMax * marge) : choisirPoint(frontiere, e.cible);
  // Poche sans risque (METHODE § 4.34) : en « Je limite le risque », si le risque visé est sous le portefeuille d'actions le plus calme
  const melangeBase = choix ? (e.mode === "risque"
    ? melangePoche(choix.point, e.volMax * marge, params.pocheSansRisque !== false, params.rendementPoche ?? 0.02)
    : { partActions: 1, volatilite: choix.point.volatilite, rendement: choix.point.rendement }) : null;
  // Poche risquée (METHODE § 4.65) : 10 % du montant ; risque total constant = part en actions de la base abaissée
  const [poche, majPoche] = usePoche();
  // Poche (METHODE § 4.68) : univers du jour quand il contient des titres hors S&P 500 (Nasdaq-100), sinon celui de la base
  // (Europe). Il sert au choix automatique et au risque de la poche, qui contient alors la base et la poche.
  const avecHors = Boolean((uJour as Univers | undefined)?.sp500?.some((x) => x === false));
  const uPoche = useMemo(() => (avecHors ? universFiable(uJour as Univers | undefined, fiab) ?? u : u), [avecHors, uJour, fiab.probant, u]);
  const muPoche = useMemo(() => (uPoche ? rendementsAttendus(uPoche, params) : null),
    [uPoche, params.tauxSansRisque, params.primeRisque, params.poidsHistorique, params.sourceVol]);
  // Poche automatique (§§ 4.65 et 4.68) : même frontière, restreinte au secteur (S&P 500 et Nasdaq-100) ; titres ajoutés imposés ;
  // lignes figées jusqu'à la prochaine révision
  const secteurDe = useMemo(() => new Map((snap.data ?? []).map((t) => [t.symbol, t.secteur])), [snap.data]);
  const cleAuto = clePoche(revision?.date, poche.secteur, poche.symbols, params);
  const figeeValide = poche.figee?.cle === cleAuto ? poche.figee.lignes : null;
  const lignesAuto = useMemo(() => {
    if (!(poche.actif && poche.mode === "auto" && uPoche)) return null;
    if (figeeValide) return figeeValide;
    const sous = sousUnivers(uPoche, candidatsExclus(uPoche, secteurDe, poche.secteur, poche.symbols));
    if (sous.symbols.length < 2) return null;
    // Au plus 5 lignes (frais d'ordres), jusqu'à 40 % chacune ; les titres ajoutés à la main en plus (METHODE § 4.65)
    return tangent(calculerFrontiere(sous, { ...params, imposes: poche.symbols, nMaxLignes: 5 + poche.symbols.length, poidsMax: 0.4 }))?.lignes ?? null;
  }, [poche.actif, poche.mode, cleAuto, figeeValide, uPoche, secteurDe]);
  // Figer les lignes calculées, une fois par clé, quand l'univers du jour et les secteurs sont là
  useEffect(() => {
    if (poche.actif && poche.mode === "auto" && !figeeValide && lignesAuto?.length && snap.data?.length && (uJour || !avecHors))
      majPoche({ figee: { cle: cleAuto, lignes: lignesAuto.map((l) => ({ symbol: l.symbol, poids: l.poids })) } });
  }, [poche.actif, poche.mode, cleAuto, Boolean(figeeValide), (lignesAuto ?? []).map((l) => l.symbol).join(",")]);
  const lignesPoche = poche.mode === "auto" ? lignesAuto : poche.symbols.map((sy) => ({ symbol: sy, poids: 1 / poche.symbols.length }));
  // Apport (METHODE § 4.70, UX § 39) : la base recalculée avec les données du jour, mêmes réglages ; seulement à la demande
  const recalculerCible = useCallback(() => {
    const uj = universFiable(uJour as Univers | undefined, fiab);
    if (!uj) return null;
    const fr = calculerFrontiere(sousUnivers(uj, [...e.exclus, ...horsIndiceNonImposes(uj, e.imposes), ...secondairesNonImposees(uj, e.imposes, e.exclus)]),
      { ...params, imposes: e.imposes, plafondSecteur });
    const c = e.mode === "risque" ? choisirPointRisque(fr, e.volMax * marge) : choisirPoint(fr, e.cible);
    return c?.point.lignes ?? null;
  }, [uJour, fiab.probant, e, params, plafondSecteur, marge]);
  useEffect(() => { ecrireLignesPoche(poche.actif ? (lignesPoche ?? []).map((l) => l.symbol) : []); },
    [poche.actif, (lignesPoche ?? []).map((l) => l.symbol).join(",")]);
  const resPoche = poche.actif && lignesPoche?.length && uPoche && muPoche && choix && melangeBase
    ? calculerPoche(uPoche, choix.point.lignes, [], muPoche, melangeBase.partActions, poche.part, poche.risqueConstant,
      params.rendementPoche ?? 0.02, lignesPoche) : null;
  const melange = resPoche && choix
    ? { partActions: resPoche.xApres, volatilite: resPoche.xApres * choix.point.volatilite,
      rendement: resPoche.xApres * choix.point.rendement + (1 - resPoche.xApres) * (params.rendementPoche ?? 0.02) }
    : melangeBase;
  const capitalBase = resPoche ? e.capital * (1 - poche.part) : e.capital;
  const capitalActions = capitalBase * (melange?.partActions ?? 1);
  const volIA = params.sourceVol === "ia" && Boolean(u?.vol_ia?.length);
  const volHistDe = new Map((u?.symbols ?? []).map((sy, i) => [sy, Math.sqrt(Math.max(variance(u!, i), 0))]));
  const volIADe = new Map((u?.symbols ?? []).map((sy, i) => [sy, u?.vol_ia?.[i] ?? null]));
  const lignes = choix?.point.lignes ?? [];
  // Meilleure rentabilité de long terme possible pour le risque du portefeuille choisi (frontière)
  const maxAuRisque = choix ? Math.max(...frontiere.filter((f) => f.volatilite <= choix.point.volatilite + 0.0025).map((f) => f.rendement)) : null;
  // Portefeuille américain vu d'euros (METHODE § 4.43) : affichage seulement, le calcul reste en dollars
  const change = (reco.data?.univers_facteurs as { change?: Change | null } | undefined)?.change ?? null;
  const covDe = useMemo(() => covDollar(reco.data?.univers_facteurs as Parameters<typeof covDollar>[0]), [reco.data?.univers_facteurs]);
  const vuEur = infoMarche().code === "us" && change && covDe && choix && melange
    ? vuDEuros(lignes, choix.point.volatilite, choix.point.rendement, change, covDe, params.tauxSansRisque, melange.partActions,
      params.rendementPoche ?? 0.02)
    : null;
  // Résumé de ce marché pour la vue d'ensemble des deux portefeuilles (METHODE § 4.46)
  const marche = lireMarche();
  const lien = (uJour as { lien_us?: LienMarches | null } | undefined)?.lien_us ?? null;
  useEffect(() => {
    if (!melange || !choix) return;
    // Avec une poche risquée (§ 4.65) : risque et rentabilité du marché entier (base + poche) ; vu d'euros, on applique à la base
    // le rapport euros / dollars de la base (approximation écrite dans l'appli)
    const rapport = vuEur && melange.volatilite > 0 ? vuEur.volatilite / melange.volatilite : 1;
    const baseVol = vuEur?.volatilite ?? melange.volatilite, baseRend = vuEur?.rendement ?? melange.rendement;
    ecrireResume(marche, {
      capital: e.capital, partActions: resPoche ? (1 - poche.part) * melange.partActions + poche.part : melange.partActions,
      date: new Date().toISOString().slice(0, 10),
      volatilite: resPoche ? resPoche.volTotal * rapport : baseVol,
      rendement: resPoche ? (1 - poche.part) * baseRend + poche.part * resPoche.rendementPoche : baseRend,
      ...(marche === "us" && !vuEur ? { enDollars: true } : {}), ...(marche === "eu" ? { lien } : {}),
      ...(resPoche ? { poche: { capital: e.capital * poche.part, volatilite: resPoche.volPoche, partRisque: resPoche.partRisque,
        volBase: baseVol } } : {}),
    });
  }, [marche, e.capital, melange?.partActions, melange?.volatilite, melange?.rendement, vuEur?.volatilite, vuEur?.rendement, lien?.correlation,
    resPoche?.volTotal, resPoche?.partRisque, poche.part]);
  const revisionInfo = { date: revision?.date ?? null, prochaine: prochaineRevision(params.rythmeRevision ?? 6, new Date(), revision?.date),
    sautee: revisionSautee(revision?.date) };   // § 4.51
  // UX § 47 : l'autre source a-t-elle tenu cette limite nettement plus souvent ? (prévision proposée seulement si elle est publiée)
  const autreMieux = autreSourceTientMieux(margeRun?.diagnostics, sourceMarge, e.volMax);
  const autreSource = autreMieux && (autreMieux.source === "hist_3a" || Boolean(u?.vol_ia?.length)) ? autreMieux : null;
  const margeInfo = { ...infoMarge, source: sourceMarge, autreSource, depuis: margeRun?.diagnostics?.depuis as string | undefined, connue: Boolean(margeRun),
    // Europe (§ 4.47) : quel laboratoire a donné la marge retenue (la plus prudente des deux)
    labo: lireMarche() === "eu" ? (margeEU && margeRun === margeEU ? "eu" : "us") : null };
  return { e, maj, reco, ov, snap, h, params, u, frontiere, modifies, choix, volIA, volHistDe, volIADe, lignes, fiab, maxAuRisque,
    revisionInfo, margeInfo, melange, melangeBase, capitalActions, capitalBase, poche, majPoche, resPoche, lignesPoche, recalculerCible,
    uJour, uRevision, surRevision: Boolean(uRevision) && uBase === uRevision,
    change, vuEur, plafondSecteur,
    // Courbe passée : celle du marché affiché seulement (l'Europe n'en a pas tant que son laboratoire n'a rien publié)
    courbesPassees: (lireMarche() === "eu" ? margeEU : margeUS)?.diagnostics?.courbes as CourbesPassees | undefined };
}

export function Portfolio() {
  const { e, maj, reco, ov, snap, h, params, u, frontiere, modifies, choix, volIA, volHistDe, volIADe, lignes, fiab, maxAuRisque,
    revisionInfo, margeInfo, melange, melangeBase, capitalActions, capitalBase, poche: etatPoche, majPoche, resPoche, courbesPassees,
    lignesPoche, recalculerCible,
    uJour, uRevision, surRevision, change, vuEur, plafondSecteur } = usePortefeuilleCible();
  const poche = melange && melange.partActions < 1 ? melange : null;
  const [plus, setPlus] = useState(false);   // « En savoir plus » (UX § 34)
  // Scénarios de marché bull / flat / bear par le bêta (METHODE § 4.35)
  const sc = scenariosDe(params);
  // Ligne dont la carte de présentation est ouverte, et ligne dont le choix ⋯ est ouvert (« zone:symbole », docs/UX_2026-12.md § 13)
  const [ligneOuverte, setLigneOuverte] = useState<string | null>(null);
  const [menuOuvert, setMenuOuvert] = useState<string | null>(null);
  const bvPf = u && lignes.length ? betaEtVariance(u, lignes) : null;
  const courbesPf = bvPf && melange ? courbesScenarios(capitalBase, bvPf.beta, bvPf.variance, params.tauxSansRisque, h.annees, sc,
    melange.partActions, params.rendementPoche ?? 0.02, repereMarche().vol) : null;
  const nomPrev = `prévu (${libelleSource(fiab.source)})`;
  const prix: Record<string, number | null | undefined> = {
    ...Object.fromEntries(Object.entries(reco.data?.titres ?? {}).map(([k, v]) => [k, v.prix])),
    ...Object.fromEntries((snap.data ?? []).map((x) => [x.symbol, x.close])),
  };
  const proj = melange ? projection(capitalBase, melange.rendement, melange.volatilite, h.annees, e.cible, params.confiance) : null;
  const fx = tauxConversion(ov.data?.eurusd);   // Europe : cours en euros (taux 1)
  const frais = choix ? planAchat(capitalActions, lignes, prix, fx, { fraisOrdre: params.fraisOrdre, fraisChange: params.fraisChange,
    fractions: params.fractions, margeLimite: params.margeLimite, tranches: 1, frequence: "mois" }) : null;
  const queue = pct((1 - params.confiance) / 2, 0, false);
  // Portefeuille le plus calme qu'on puisse composer (début de la frontière)
  const volMin = frontiere.length ? Math.min(...frontiere.map((f) => f.volatilite)) : null;
  const ajuste = e.exclus.length + e.imposes.length;
  // Suivi réel depuis la révision (METHODE § 4.44) : seulement si le portefeuille est calculé sur la révision
  const suivi = (reco.data?.univers_facteurs as { suivi?: Suivi | null } | undefined)?.suivi ?? null;
  const sRev = surRevision ? suiviDeRevision(suivi, revisionInfo.date) : null;
  const bvRev = sRev && uRevision && lignes.length ? betaEtVariance(uRevision, lignes) : null;
  const bilan = sRev && bvRev && melange ? bilanSuivi(sRev, lignes, bvRev.beta, bvRev.variance, params.tauxSansRisque,
    melange.partActions, params.rendementPoche ?? 0.02, suivi?.couverture) : null;

  // Tous les titres suivis du marché, pour la recherche et le parcours (docs/UX_2026-12.md § 13)
  const liste = useMemo(() => listeTitres(snap.data ?? undefined, uJour, reco.data?.titres), [snap.data, uJour, reco.data?.titres]);
  const infoDe = useMemo(() => new Map(liste.map((t) => [t.symbol, t])), [liste]);
  const regler = (s: string, v: EtatTitre) => maj(reglerTitre(e, s, v));
  // Univers des scénarios : celui du calcul si le titre y est, sinon celui du jour (tous les titres suivis)
  const uDe = (s: string) => (u?.symbols.includes(s) ? u : uJour?.symbols.includes(s) ? uJour : undefined);
  const ligneMoyenne = lignes.length ? capitalActions / lignes.length : capitalActions;
  /** Une ligne (conseillée, trouvée ou parcourue) : même rendu, même carte, même bouton ⋯. */
  const ligne = (symbol: string, zone: string, droite: ComponentChildren) => {
    const id = `${zone}:${symbol}`;
    const retenue = lignes.find((l) => l.symbol === symbol);
    const info = infoDe.get(symbol);
    const dansCalcul = info?.dansCalcul ?? Boolean(uDe(symbol));
    const et = etatTitre(symbol, e);
    const iJ = uJour?.symbols.indexOf(symbol) ?? -1;
    const horsSp = iJ >= 0 && uJour?.sp500?.[iJ] === false;
    const choix = () => <ChoixTitre symbol={symbol} etat={et} dansCalcul={dansCalcul} raison={info?.raison}
      regler={(v) => { regler(symbol, v); setMenuOuvert(null); }} />;
    return (
      <LigneTitre key={id} symbol={symbol} nom={reco.data?.titres?.[symbol]?.nom ?? info?.nom ?? ""}
        droite={droite} trouve={zone !== "conseil"}
        etiquettes={<>
          {zone !== "conseil" && retenue && <small class="accent"> · retenu</small>}
          {et === "inclus" && <small class="accent"> · inclus par toi</small>}
          {et === "exclu" && <small class="down"> · exclu</small>}
          {zone !== "conseil" && horsSp && !MEME_SOCIETE[symbol] && <small> · hors S&P 500</small>}
          {zone !== "conseil" && MEME_SOCIETE[symbol] && <small> · même société que {MEME_SOCIETE[symbol]}</small>}
          {zone !== "conseil" && !dansCalcul && <small> · hors calcul</small>}
        </>}
        ouverte={ligneOuverte === id} basculer={() => setLigneOuverte(ligneOuverte === id ? null : id)}
        menu={menuOuvert === id} basculerMenu={() => setMenuOuvert(menuOuvert === id ? null : id)}
        choix={choix}
        carte={() => <CarteTitre symbol={symbol} montant={retenue ? retenue.poids * capitalActions : ligneMoyenne} ligneMoyenne={!retenue}
          u={uDe(symbol)} params={params} annees={h.annees} label={h.label} sc={sc} volIA={volIA}
          choix={retenue ? undefined : choix()} raison={info?.raison} />} />
    );
  };

  return (
    <div class="screen">
      <header class="screen-head">
        <div><h1>Portefeuille</h1><p class="sub">{resPoche
          ? <>{infoMarche().code === "eu" ? "Europe" : "USA"} · base {num(capitalBase, 0)} € + risqué {num(e.capital - capitalBase, 0)} €</>
          : <>{num(e.capital, 0)} €</>} · horizon {h.label}{ajuste ? ` · ${ajuste} ajustement(s)` : ""}</p></div>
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
            <input type="number" inputMode="numeric" min={0} step={50} value={e.capital}
              onChange={(ev) => { const v = Number((ev.target as HTMLInputElement).value); maj({ capital: Number.isFinite(v) && v >= 0 ? v : e.capital }); }} />
          </label>
        </div>
        {e.capital === 0 && <p class="hint">Montant à 0 € : seuls les pourcentages comptent.</p>}
        <div class="field" style={{ marginTop: "8px" }}>Durée de placement
          <div class="chips wrap" role="group" aria-label="Horizon">
            {HORIZONS_HOLD.map((x) => <button class={`chip ${e.horizon === x.k ? "on" : ""}`} onClick={() => maj({ horizon: x.k })}>{x.label}</button>)}
          </div>
        </div>
        <div class="seg full" role="group" aria-label="Ce que je fixe" style={{ marginTop: "10px" }}>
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
            <Reperes min={0.08} max={0.35} repere={repereMarche().vol} texte={`${repereMarche().nom} ≈ ${pct(repereMarche().vol, 0, false)}`}
              gauche="calme" droite="agité"
              zoneMin={volMin != null ? volMin / margeInfo.m : undefined} />
            {volMin != null && volMin / margeInfo.m > 0.08 && (
              <p class="hint legende-hors"><span class="echantillon-hors" aria-hidden="true" />
                Sous {pct(volMin / margeInfo.m, 0, false)}, les actions seules ne suffisent plus{params.pocheSansRisque !== false
                  ? " : une poche sans risque les complète." : " : baisser le curseur ne change plus rien."}
                <Info>Le portefeuille d'actions le plus calme possible ({params.nMaxLignes} titres au plus) a un risque de {pct(volMin, 0, false)}. L'appli vise un peu
                  sous ta limite (marge de prudence), ce qui correspond à une limite de {pct(volMin / margeInfo.m, 0, false)}.
                  {params.pocheSansRisque !== false ? " En dessous, elle garde ces actions et en achète moins : le reste va dans une poche sans risque."
                    : " La poche sans risque est désactivée dans les Paramètres."}</Info></p>
            )}
            {margeInfo.connue && <p class="hint">L'appli vise <b>{pct(e.volMax * margeInfo.m, 1, false)}</b> pour tenir ta limite (marge de prudence).
              {" "}<button class="link petit" onClick={() => { setPlus(true); setTimeout(() => allerA({ nom: "", haut: posSection("fiabilite"), cle: "fiabilite" }), 50); }}>Fiabilité ›</button></p>}
          </div>
        )}
        {/* Nombre de lignes sous le choix du risque, avec la conséquence mesurée au labo (UX § 43) */}
        <CurseurLignes n={params.nMaxLignes} eu={infoMarche().code === "eu"} montant={capitalActions} fraisOrdre={params.fraisOrdre}
          nLignes={lignes.length || null} />
      </Card>

      {reco.loading && !reco.data ? <Loading /> : !choix || !melange ? (
        <div class="note">Le portefeuille sera disponible après la prochaine synchronisation du serveur.</div>
      ) : (
        <>
          {/* Niveau 1 — la réponse en un écran */}
          <Card title={resPoche ? `Ce que je te conseille · ${infoMarche().code === "eu" ? "Europe" : "USA"} · base` : "Ce que je te conseille"}
            class={`edge-${choix.atteignable || poche ? "good" : "neutral"}`} id="synthese" rail="Réponse">
            {!choix.atteignable && !poche && (
              <p class="hint" style={{ marginTop: 0 }}>{e.mode === "risque"
                ? <>Ta limite est plus basse que le portefeuille le plus calme possible : voici <b>le plus calme</b>.</>
                : <>{pct(e.cible, 0, false)} par an n'est pas atteignable : voici <b>le plus rentable possible</b> ({pct(choix.max, 1, false)}/an, hypothèse).</>}</p>
            )}
            <div class="stats">
              <Stat label="Risque" value={pct(melange.volatilite, 0, false)} tone={toneOf("volatility", melange.volatilite)}
                sub={volIA ? <>prévu <BadgeTeste texte="testé" /></> : "historique 3 ans"} />
              <Stat label={<>Rentabilité<InfoHypotheseRendement /></>} value={`${pct(melange.rendement, 1, false)}/an`.replace(" ", "\u00a0")} sub="hypothèse" />
              {proj && <Stat label={`Mauvais cas, ${h.label}`} value={`${num(proj.bas, 0)} €`} tone={proj.bas < capitalBase ? "bad" : "good"}
                sub={<>sur {num(capitalBase, 0)} € (1 fois sur {Math.round(2 / (1 - params.confiance))})</>} />}
            </div>
            <JaugeRisque vol={melange.volatilite} source={volIA ? nomPrev : "historique 3 ans"} teste={volIA} />
            {/* Source du risque sous la main, au moment de décider (UX § 41) */}
            <ChoixSourceVol volIA={volIA} dispo={Boolean(u?.vol_ia?.length)} fiab={fiab} />
            {vuEur && change && <LigneVuDEuros v={vuEur} ch={change} volDollars={melange.volatilite} rendDollars={melange.rendement}
              tauxUsd={params.tauxSansRisque} />}
            {courbesPf && (
              <>
                <h3 class="h3">Si le marché monte, stagne ou baisse ({h.label})</h3>
                <CourbesScenarios c={courbesPf} sc={sc} montant={capitalBase} objet={poche ? "la part en actions" : "ce portefeuille"}
                  label={`Portefeuille : scénarios bull, flat et bear sur ${h.label}`} />
              </>
            )}
            <h3 class="h3">Ce que j'achète <small class="muted">· {plafondSecteur != null && <>au plus {pct(plafondSecteur, 0, false)} par secteur · </>}touche
              une ligne pour ses scénarios, ⋯ pour l'inclure ou l'exclure</small></h3>
            <ul class="achats">
              {lignes.map((l) => ligne(l.symbol, "conseil", <>{num(l.poids * capitalActions, 0)} €</>))}
              {poche && (
                <li class="achat-poche"><b>Poche sans risque</b>
                  <span class="muted ellipsis">livret, fonds euros, ETF monétaire<InfoPoche rendementPoche={params.rendementPoche ?? 0.02} /></span>
                  <b class="nowrap">{num(capitalBase * (1 - poche.partActions), 0)} €</b></li>
              )}
            </ul>
            <ResumeReglages reglages={e} maj={(r) => maj(r)} retenus={lignes.map((l) => l.symbol)} />
            <ChercherParcourir liste={liste} ligne={(t, zone, droite) => ligne(t.symbol, zone, droite)} />
            <button class="more primaire" onClick={() => allerA({ nom: "", haut: posSection("ordres"), cle: "ordres" })}>Passer les ordres ›</button>
            <p class="hint">{revisionInfo.date ? <>Révisé le <b>{dateFr(revisionInfo.date)}</b> · </> : null}prochaine révision le
              {" "}<b>{dateFr(revisionInfo.prochaine.toISOString())}</b>. Entre deux révisions, on garde les titres.
              {revisionInfo.sautee && revisionInfo.date && <> Pas de révision le {dateFr(revisionInfo.sautee.toISOString())}  : la liste
                du {dateFr(revisionInfo.date)}, figée moins de 3 mois avant, vaut aussi pour ce semestre.</>}</p>
          </Card>

          {/* Poche risquée à côté de la base (METHODE § 4.65, UX § 30) */}
          <CartePoche etat={etatPoche} maj={majPoche} res={resPoche} capitalTotal={e.capital} liste={liste}
            horsSp={new Set((uJour?.symbols ?? []).filter((_, i) => (uJour as Univers | undefined)?.sp500?.[i] === false))}
            nomMarche={infoMarche().code === "eu" ? "Europe" : "USA"} />

          {/* Passer à l'action (le bouton de la réponse y mène) */}
          <PlanAchat capital={capitalActions} lignes={lignes} prix={prix} eurusd={ov.data?.eurusd ?? null} annees={h.annees}
            seuil={frais && capitalActions > 0 ? seuilRentabilite(capitalActions, frais.totalFrais, frais.nbOrdres, params.fraisOrdre, params.fraisChange, choix.point.rendement) : null} />

          {/* J'ajoute de l'argent (UX § 39) : apport sans rien vendre, en tenant compte de mes positions */}
          <CarteApport base={lignes} recalculer={recalculerCible} partActions={melange?.partActions ?? 1}
            poche={resPoche && lignesPoche?.length ? { part: etatPoche.part, lignes: lignesPoche } : null}
            dateRevision={revisionInfo.date} prix={prix} eurusd={ov.data?.eurusd ?? null} annees={h.annees} />

          {/* En savoir plus (UX § 34) : les actions, puis le risque, puis la simulation */}
          <button class="more en-savoir-plus" onClick={() => setPlus(!plus)} aria-expanded={plus}>{plus ? "Masquer ▴" : "En savoir plus ▾"}</button>
          {plus && (
            <>
              <h2 class="groupe-plus">Les actions</h2>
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
            <LigneConcentration lignes={lignes} secteurs={snap.data} titres={reco.data?.titres} plafond={plafondSecteur} />
          </Card>
          {/* Niveau 2 — le pourquoi, replié */}
          <Card title="Pourquoi ce portefeuille" repliable ouvert={false} id="pourquoi">
            <div class="stats stats-2"><RatiosRisque rendement={melange.rendement} vol={melange.volatilite} /></div>
            <MontantsObjectif capital={capitalBase} point={melange} />
            {maxAuRisque != null && !poche && (
              <p class="hint">Avec ce risque, la rentabilité de long terme maximale est <b>{pct(maxAuRisque, 1, false)}/an</b> (hypothèse).
                {e.mode === "rendement" && <> Pour fixer d'abord le risque, choisis « Je limite le risque ».</>}</p>
            )}
            <h3 class="h3">Tous les compromis possibles</h3>
            <Frontiere frontiere={frontiere} choisi={choix.point.rendement} cible={e.cible} />
            <p class="hint">Chaque point est le meilleur portefeuille d'actions pour un niveau de risque (frontière efficiente). Le point orange est le tien.</p>
            <Verifier href="#/parametres/calculs/rendement" />
          </Card>
          {bilan && sRev && <SuiviReel b={bilan} s={sRev} capital={capitalBase} debut={suivi?.couverture?.debut ?? null} />}
              <h2 class="groupe-plus">Le risque</h2>
          <Card title="Fiabilité du risque" repliable ouvert={false} id="fiabilite">
            {e.mode === "risque" && (margeInfo.connue ? (
              <p class="hint" style={{ marginTop: 0 }}>Pour tenir ta limite de {pct(e.volMax, 0, false)}, l'appli vise <b>{pct(e.volMax * margeInfo.m, 1, false)}</b>
                {" "}(risque mesuré avec : {margeInfo.source === "hybride" ? "prévision IA + HAR" : "historique 3 ans"}).
                {margeInfo.part != null
                  ? <> Au backtest depuis {String(margeInfo.depuis ?? "").slice(0, 4)}, {margeInfo.exacte ? "cette limite" : <>une limite de {pct(margeInfo.limiteTestee, 0, false)}</>} a été
                    tenue <b class={margeInfo.part < 0.7 ? "down" : "up"}>{pct(margeInfo.part, 0, false)}</b> des semestres.
                    {margeInfo.part < 0.7 && <> Une limite basse est souvent dépassée : garde une poche sans risque ou choisis une limite un peu plus haute.</>}</>
                  : <> Cette limite n'a pas encore été testée au backtest pour cette source.</>}
                {margeInfo.autreSource && <> Avec le risque mesuré sur {margeInfo.autreSource.source === "hybride" ? "la prévision IA + HAR" : "l'historique 3 ans"},
                  {" "}cette limite a été tenue <b class="up">{pct(margeInfo.autreSource.part, 0, false)}</b> des semestres.{" "}
                  <button class="more" onClick={() => ecrireParametres({ sourceVol: margeInfo.autreSource!.source === "hybride" ? "ia" : "historique" })}>
                    Utiliser {margeInfo.autreSource.source === "hybride" ? "la prévision 6 mois" : "l'historique 3 ans"} ›</button></>}
                {margeInfo.labo && <> Europe : l'appli prend la marge la plus prudente des deux laboratoires, ici celle du
                  {margeInfo.labo === "eu" ? " laboratoire européen (titres d'aujourd'hui seulement, ce qui flatte un peu le passé)" : " laboratoire américain"}.</>}
                <Info>Le risque réel varie plus que prévu. L'appli vise donc un peu en dessous de ta limite (marge apprise sur le passé
                  seulement). Même ainsi, une limite basse est souvent dépassée : avec 12 titres au plus, le portefeuille ne peut pas être
                  aussi calme qu'un indice, et les crises font grimper le risque de tous les titres en même temps.</Info></p>
            ) : <p class="hint" style={{ marginTop: 0 }}>Par le passé, une limite de risque a souvent été dépassée : le risque réel varie plus que prévu.</p>)}
            <CourbePassee c={courbesPassees} />
            {fiab.probant && lireMarche() === "us" && <BacktestVol />}
          </Card>
          <CarteEtf />
          <FaceAuxChocs u={uJour} lignes={lignes} capital={capitalActions} />
          <EncartFaisceau symbols={lignes.map((l) => l.symbol)} />
              <h2 class="groupe-plus">Simulation</h2>
          {/* Juste sous la réponse : les probabilités (Monte Carlo), complément des scénarios */}
          <Card title={`Probabilités sur ${h.label} (Monte Carlo)`} repliable ouvert={false} rail="Probabilités" id="probabilites">
            <h3 class="h3" style={{ marginTop: 0 }}>Probabilité d'être en gain selon la durée</h3>
            <ProbaGainBarres rendement={melange.rendement} volatilite={melange.volatilite} choisi={h.annees}
              prudente={bvPf ? { beta: melange.partActions * bvPf.beta, prime: params.primeRisque, poidsHistorique: params.poidsHistorique } : undefined} />
            {proj && (
              <>
                <h3 class="h3">Dans {h.label}, tes {num(capitalBase, 0)} € deviendraient</h3>
                <div class="stats">
                  <Stat label={`Mauvais cas (${queue})`} value={`${num(proj.bas, 0)} €`} tone={proj.bas < capitalBase ? "bad" : "good"} />
                  <Stat label="Cas médian" value={`${num(proj.median, 0)} €`} tone={proj.median >= capitalBase ? "good" : "bad"} />
                  <Stat label={`Bon cas (${queue})`} value={`${num(proj.haut, 0)} €`} tone="good" />
                </div>
                <div class="barre-proba"><span>Risque de finir en perte</span><b class={proj.probPerte > 0.3 ? "down" : ""}>{pct(proj.probPerte, 0, false)}</b></div>
                <div class="jauge-simple"><div style={{ width: `${Math.min(100, proj.probPerte * 100)}%` }} /></div>
              </>
            )}
            <MonteCarlo lignes={lignes} capital={capitalBase} annees={h.annees} volCible={melange.volatilite} rendement={melange.rendement}
              source={volIA ? "prévue par l'IA" : "historique 3 ans"} />
            <Verifier href="#/parametres/calculs/projection" />
          </Card>
          <Card title="Réglages du calcul" repliable ouvert={false}>
            <p class="hint" style={{ marginTop: 0 }}>Les réglages qui changent ce portefeuille. Tous les autres sont dans les <a href="#/parametres">Paramètres</a>.</p>
            <ReglageNombre label="Plafond par titre" valeur={params.poidsMax} min={0.05} max={1} pas={0.01} pctAff onChange={(v) => ecrireParametres({ poidsMax: v })} />
            <ReglageNombre label="Nombre maximal de titres" valeur={params.nMaxLignes} min={1} max={40} pas={1} onChange={(v) => ecrireParametres({ nMaxLignes: v })} />
            <ReglageNombre label="Frais par ordre (€)" valeur={params.fraisOrdre} min={0} max={10} pas={0.5} onChange={(v) => ecrireParametres({ fraisOrdre: v })} />
            <p class="hint">Mis à jour {ilYA(reco.data?.updated_at)} · {reco.data?.methode}</p>
          </Card>
            </>
          )}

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
    <div class="field" style={{ marginTop: "6px" }}>Risque mesuré avec
      <div class="seg full" role="group" aria-label="Source de volatilité">
        <button class={!volIA ? "on" : ""} onClick={() => ecrireParametres({ sourceVol: "historique" })}>Historique 3 ans</button>
        <button class={volIA ? "on" : ""} disabled={!dispo} onClick={() => ecrireParametres({ sourceVol: "ia" })}>{libelleIA ?? "Prévision 6 mois"}</button>
      </div>
      <small class="muted">{volIA ? "Le risque attendu pour les 6 prochains mois" : "Le risque moyen des 3 dernières années"}
        {" "}<BadgeTeste />{!dispo && " · prévision disponible après la prochaine synchronisation"}
        <Info><b>Historique 3 ans</b> : le risque moyen de chaque action sur les 3 dernières années. C'est simple, mais lent à réagir.
          <br /><b>Prévision 6 mois</b> : le risque attendu pour les 6 prochains mois.{fiab.source === "hybride"
            ? <> Le niveau vient du risque récent (méthode HAR : dernier jour, dernière semaine, dernier mois) ; l'ordre des actions, de la
              plus calme à la plus agitée, vient de l'IA.</>
            : fiab.source === "har" ? <> Elle part du risque récent (méthode HAR : dernier jour, dernière semaine, dernier mois).</>
              : <> L'IA la calcule à partir du comportement récent de chaque action.</>}{" "}
          Elle a été testée sur des années jamais vues (✓ mène à la preuve).
          <br />En changeant de source, le risque affiché et les actions choisies changent.</Info></small>
      {mentionSurvivants() && <small class="muted" style={{ display: "block" }}>Europe : prévision {mentionSurvivants()}.</small>}
    </div>
  );
}

const HORIZON_TEXTE = { "21": "1 mois", "63": "3 mois", "126": "6 mois" } as const;

/** Suivi réel du portefeuille conseillé depuis la révision, contre l'indice (METHODE § 4.44, UX § 15). */
function SuiviReel({ b, s, capital, debut }: { b: BilanSuivi; s: SuiviRevision; capital: number; debut: string | null }) {
  const indice = infoMarche().code === "us" ? "S&P 500" : "l'indice zone euro";
  const gain = capital * b.rendement;
  const verdict = b.position === 0 ? "dans la zone habituelle" : b.position > 0 ? "au-dessus de la zone habituelle" : "en dessous de la zone habituelle";
  return (
    <Card title={<>Depuis la révision : {pct(b.rendement, 1)} <small class="muted">({indice} {pct(b.indice, 1)})</small></>}
      repliable ouvert={false} id="suivi" rail="Suivi réel">
      <p style={{ marginTop: 0 }}>Si tu avais acheté le portefeuille conseillé à la révision du <b>{dateFr(s.date)}</b> et l'avais gardé :
        {" "}<b class={b.rendement < 0 ? "down" : "up"}>{pct(b.rendement, 1)}</b> ({gain > 0 ? "+" : ""}{num(gain, 0)} € sur {num(capital, 0)} €),
        contre {pct(b.indice, 1)} pour le {indice}, en {s.seances} jour{s.seances > 1 ? "s" : ""} de bourse.</p>
      <p><b>{b.position === 0 ? "C'est normal" : b.position > 0 ? "C'est mieux que d'habitude" : "C'est moins bien que d'habitude"}</b> :
        vu le marché, on attendait entre {pct(b.bas, 1)} et {pct(b.haut, 1)}.
        <Info>Le bêta ({num(b.beta, 2)}) dit combien le portefeuille suit le marché : quand l'indice fait 10 %, on attend environ
          {" "}{pct(b.beta * 0.1, 0, false)}. Le reste de l'écart vient des titres eux-mêmes ; la zone est celle où cet écart tombe 9 fois
          sur 10. {b.couverture != null
            ? <>Au backtest{debut ? <> depuis {debut.slice(0, 4)}</> : null}, l'écart à {HORIZON_TEXTE[b.horizon]} est resté dans cette zone
              {" "}{pct(b.couverture, 0, false)} des fois. </>
            : <>Zone pas encore vérifiée au backtest. </>}Dividendes compris, jusqu'au {dateFr(s.date_fin)}.</Info></p>
      {b.eur && <p class="hint">En euros : {pct(b.eur.rendement, 1)}, contre {pct(b.eur.indice, 1)} pour le {indice} (le dollar a
        {" "}{b.eur.change >= 0 ? "pris" : "perdu"} {pct(Math.abs(b.eur.change), 1, false)}).</p>}
      {b.manquant > 0.001 && <p class="hint">{pct(b.manquant, 0, false)} du portefeuille sans cours depuis la révision (compté à 0).</p>}
      <p class="hint">Sur quelques semaines, l'écart avec l'indice tient surtout au hasard. Tes vrais gains sont dans Positions.</p>
    </Card>
  );
}

/** « Vu d'euros (ton compte) » : risque et rentabilité avec l'effet du dollar (METHODE § 4.43, UX § 14). */
function LigneVuDEuros({ v, ch, volDollars, rendDollars, tauxUsd }: {
  v: VuDEuros; ch: Change; volDollars: number; rendDollars: number; tauxUsd: number;
}) {
  return (
    <p class="hint vu-euros">Vu d'euros (ton compte) : risque <b>≈ {pct(v.volatilite, 0, false)}</b>/an, rentabilité
      {" "}<b>≈ {pct(v.rendement, 1, false)}/an</b> (hypothèse).
      <Info>
        <p style={{ marginTop: 0 }}>Tu achètes des titres en dollars avec des euros : ce que tu gagnes ou perds dépend aussi du dollar.
          Sur 3 ans, le dollar a varié d'environ <b>{pct(ch.vol, 0, false)} par an</b> face à l'euro
          {v.effetCov < 0 ? <>, et il a eu tendance à monter quand ces titres baissaient : cela amortit les chutes vues d'euros</> : null}.</p>
        <p><b>Risque</b> : {pct(volDollars, 1, false)} en dollars, <b>{pct(v.volatilite, 1, false)} vu d'euros</b>.</p>
        <p><b>Rentabilité</b> : {pct(rendDollars, 1, false)} en dollars, <b>{pct(v.rendement, 1, false)} vu d'euros</b>. On suppose que le
          change ne rapporte rien en moyenne au-delà de l'écart des taux ({pct(tauxUsd, 1, false)} aux États-Unis contre
          {" "}{pct(ch.taux_eur, 1, false)} en euros{ch.taux_eur_date ? "" : ", valeur de repli"}) : c'est ce qu'obtiendrait un placement
          couvert contre le change. Si le dollar restait stable en moyenne, ce serait {pct(v.rendementChangeStable, 1, false)}.</p>
        <p>Le choix du portefeuille et la limite « Je limite le risque » restent mesurés en dollars. Au backtest 2006-2026, mesurée
          en euros, la limite a été tenue moins souvent : <b>34 %</b> des semestres en moyenne, contre 47 % en dollars. Faire tout le
          calcul en euros n'y changeait presque rien (39 %) : la limite reste en dollars (méthode, § 39).</p>
      </Info></p>
  );
}

/** Jauge visuelle du risque : calme ↔ agité, avec le repère du marché (S&P 500 ≈ 18 % ; en Europe, METHODE § 4.48). */
function JaugeRisque({ vol, source, teste }: { vol: number; source: string; teste?: boolean }) {
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - 0.05) / 0.35) * 100))}%`;
  // Comparaison au marché : mêmes seuils qu'avec le S&P 500 à 18 % (14,4 %, 21,6 %, 28 %), à l'échelle du repère
  const r = repereMarche();
  const k = (x: number) => (r.vol === VOL_REPERE_US ? x : (x / VOL_REPERE_US) * r.vol);
  const mot = vol < k(0.144) ? "plus calme que le marché" : vol <= k(0.216) ? "proche du marché" : vol < k(0.28) ? "plus agité que le marché" : "beaucoup plus agité que le marché";
  return (
    <div style={{ marginTop: "10px" }}>
      <p style={{ margin: 0 }}>Risque : <b>{pct(vol, 0, false)}</b> de volatilité par an, <b>{mot}</b> ({r.nom} ≈ {pct(r.vol, 0, false)}).</p>
      <p class="hint" style={{ margin: "2px 0 0" }}>Mesuré avec : {source}{teste && <> <BadgeTeste texte="testé" /></>}</p>
      <div class="jauge"><span class="curseur" style={{ left: pos(vol) }} /><span class="spx" style={{ left: pos(r.vol) }}>{r.nom === "S&P 500" ? "S&P 500" : "Indice"}</span></div>
      <div class="jauge-labels"><span>calme</span><span>agité</span></div>
    </div>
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
    <label class="field" style={{ marginTop: "8px" }}>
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

/** Concentration (METHODE § 4.55) : part des 3 premières lignes et du plus gros secteur, avec son poids estimé dans l'indice.
 *  Information seulement : le calcul du portefeuille ne change pas. */
function LigneConcentration({ lignes, secteurs, titres, plafond }: {
  lignes: { symbol: string; poids: number }[]; secteurs?: { symbol: string; secteur: string }[] | null;
  titres?: Record<string, { secteur: string | null }>; plafond: number | null;
}) {
  const med = useData(api.medians);
  const parSymbole = useMemo(() => new Map((secteurs ?? []).map((x) => [x.symbol, x.secteur])), [secteurs]);
  const poidsIndice = Object.fromEntries((med.data ?? []).filter((m) => m.poids_indice != null).map((m) => [m.secteur, m.poids_indice]));
  const c = concentration(lignes, (s) => parSymbole.get(s) ?? titres?.[s]?.secteur ?? null, poidsIndice);
  if (!c || lignes.length < 2) return null;
  const nomIndice = infoMarche().code === "us" ? "S&P 500" : "l'indice";
  return (
    <p class="hint"><b>Concentration</b> : les 3 premières sociétés font {pct(c.top3, 0, false)} des actions
      {c.secteur && <>, le plus gros secteur ({c.secteur}) {pct(c.partSecteur, 0, false)}
        {c.indice != null && <> (≈ {pct(c.indice, 0, false)} du {nomIndice})</>}</>}.
      {plafond != null && <> Au plus {pct(plafond, 0, false)} par secteur.</>}
      {c.doubles.map((d) => <> {d.symboles.join(" et ")} sont deux catégories d'actions de la même société : <b>{pct(d.part, 0, false)}</b> au total.</>)}
      {c.indice != null && <Info>Poids du secteur dans le {nomIndice} estimé chaque semaine : capitalisation (cours × nombre d'actions
        des comptes publiés à la SEC), une seule fois par société. L'indice compte seulement les actions librement échangées : l'écart
        reste de quelques points. Aux États-Unis, aucun plafond par secteur n'a été retenu : au laboratoire, il jouait rarement et dégradait l'un des critères de risque.</Info>}
    </p>
  );
}
