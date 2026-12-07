# backtest_risque.py
# ==============================================================================
# BACKTEST : la volatilité prédite par l'IA améliore-t-elle le portefeuille ?
#
# Chaque mois de 2013 à aujourd'hui, on reconstruit le portefeuille comme l'appli
# (membres du S&P 500 ce jour-là, 3 ans d'historique, au plus 12 lignes, 20 % max
# par ligne, covariance factorielle et optimiseur FISTA de portefeuille.py), avec
# deux bases de candidats possibles :
#   sp500      : tous les membres (méthode de l'appli depuis la PR #25) ;
#   momentum40 : les 40 meilleurs au momentum 12-1 / volatilité (ancienne méthode) ;
# et trois estimations des volatilités :
#   hist_3a : covariance sur 3 ans (ce que fait l'appli aujourd'hui) ;
#   naif_3m : corrélations sur 3 ans, volatilités des 3 derniers mois ;
#   ia      : corrélations sur 3 ans, volatilités prédites par l'IA de risque,
#             réentraînée chaque année sur le passé SEULEMENT.
# Puis on mesure la volatilité RÉELLE du portefeuille le mois suivant.
# Deux portefeuilles : variance minimale (test pur du risque) et Sharpe maximal
# (le portefeuille « Hold » de l'appli).
# ==============================================================================
import bisect

import numpy as np
import pandas as pd

import modele_horizon as mh
import modele_risque as mr
import portefeuille as pf

VARIANTES = ["hist_3a", "naif_3m", "ia"]   # + "hybride" (rang IA, niveaux HAR) sur demande
PORTEFEUILLES = {"variance_min": np.nan, "sharpe_max": None}   # cible passée à pf.optimiser
# Mode « Je limite le risque » de l'appli : le plus rentable sous une volatilité maximale
PORTEFEUILLES_RISQUE = {"risque_12": 0.12, "risque_15": 0.15}
BASES = ["sp500", "momentum40"]
TENUE = 21              # jours de bourse entre deux rééquilibrages
HORIZON_IA = "6m"


def _predictions_ia(data: pd.DataFrame, dates_rebal: list, h: int) -> pd.DataFrame:
    """Rang de volatilité future prédit pour chaque date de rééquilibrage, avec un modèle
    réentraîné chaque 1er janvier sur les seules données connues à ce moment-là."""
    embargo = pd.Timedelta(days=int(h * 7 / 5) + 1)
    sorties = []
    for annee in sorted({pd.Timestamp(d).year for d in dates_rebal}):
        debut = pd.Timestamp(f"{annee}-01-01")
        train = data[data["date"] < debut - embargo]
        cible = data[data["date"].isin([d for d in dates_rebal if pd.Timestamp(d).year == annee])].copy()
        if len(train) < 2000 or cible.empty:
            continue
        config, _ = mh.choisir_config(train, h)
        cible["pred"] = mh._modele(config).fit(train[mh.FEATURES], train["y"]).predict(cible[mh.FEATURES])
        cible["rang_ia"] = cible.groupby("date")["pred"].rank(pct=True)
        sorties.append(cible[["date", "symbol", "rang_ia"]])
    return pd.concat(sorties, ignore_index=True) if sorties else pd.DataFrame(columns=["date", "symbol", "rang_ia"])


def _niveaux_har(data: pd.DataFrame, ret: pd.DataFrame, dates_rebal: list, h: int) -> pd.DataFrame:
    """Niveau de volatilité prévu par HAR à chaque date de rééquilibrage, régression réajustée chaque
    1er janvier sur le passé seulement (cible connue : volatilité réalisée `brut`)."""
    import examen_risque as ex
    entrees = ex.har_entrees(ret)
    dates = pd.DatetimeIndex(sorted(set(pd.to_datetime(data["date"].unique())) | set(pd.to_datetime(dates_rebal))))
    tab = None
    for nom, t in entrees.items():
        s = t.reindex(dates).stack(future_stack=True).rename(nom)
        s.index.names = ["date", "symbol"]
        tab = s.to_frame() if tab is None else tab.join(s)
    tab = tab.reset_index()
    base = data[["date", "symbol", "brut"]].merge(tab, on=["date", "symbol"], how="left")
    embargo = pd.Timedelta(days=int(h * 7 / 5) + 1)
    sorties = []
    for annee in sorted({pd.Timestamp(d).year for d in dates_rebal}):
        train = base[base["date"] < pd.Timestamp(f"{annee}-01-01") - embargo].dropna()
        cible = tab[tab["date"].isin([d for d in dates_rebal if pd.Timestamp(d).year == annee])].copy()
        if len(train) < 2000 or cible.empty:
            continue
        cible["lvl_har"] = ex.har_prevoir(cible, ex.har_ajuster(train))
        sorties.append(cible[["date", "symbol", "lvl_har"]])
    return pd.concat(sorties, ignore_index=True) if sorties else pd.DataFrame(columns=["date", "symbol", "lvl_har"])


def _vol_ia(rangs: pd.Series, vol_3m_membres: pd.Series) -> pd.Series:
    """Rang prédit -> niveau : quantile correspondant de la distribution actuelle des volatilités
    3 mois de tous les membres (garde le niveau de marché du moment, l'IA ne change que l'ordre)."""
    v = np.sort(vol_3m_membres.dropna().values)
    return pd.Series(np.quantile(v, rangs.clip(0, 1).values), index=rangs.index)


def backtest(market_raw: pd.DataFrame, symboles: list[str], composition: pd.DataFrame | None,
             debut: str = "2013-01-01", pas_semaines: int = 4, base: str | list[str] = "momentum40",
             variantes: list[str] | None = None, secteurs: dict | None = None,
             portefeuilles: dict | None = None, garder_poids: bool = False,
             garder_frontieres: bool = False, rf: float | None = None, exclus: dict | None = None) -> pd.DataFrame:
    """`rf` : taux sans risque du CAPM et du ratio de Sharpe (défaut : celui des États-Unis ; Europe : 2 %, METHODE § 4.47).
    `exclus` : {date: titres écartés} pour la base « sp500_sans_detresse » (METHODE § 4.52) ; à chaque date de
    rééquilibrage, on prend la dernière date de `exclus` qui ne la dépasse pas (aucune information future).
    Base « sp500_plafond_secteur » : mêmes titres que « sp500 », au plus pf.PLAFOND_SECTEUR par secteur (`secteurs`, § 4.53)."""
    rf = pf.RF if rf is None else rf
    variantes = variantes or VARIANTES
    portefeuilles = portefeuilles or PORTEFEUILLES
    bases = [base] if isinstance(base, str) else list(base)   # plusieurs bases : IA entraînée une seule fois
    h = mh.HORIZONS[HORIZON_IA]
    px_tout, X = mh.caracteristiques(market_raw, symboles)
    Y = mr.cible_risque(px_tout, pd.DatetimeIndex(X["date"].unique()), h, "volatilite")
    data = X.merge(Y, on=["date", "symbol"]).dropna(subset=mh.FEATURES + ["y"])
    if composition is not None:
        data = mh.membres_a_date(data, composition)
    # Dates de rééquilibrage : toutes les 4 semaines (les caractéristiques existent à ces dates)
    toutes = sorted(d for d in X["date"].unique() if d >= pd.Timestamp(debut))
    dates_rebal = toutes[::pas_semaines]
    besoin_ia = bool({"ia", "hybride"} & set(variantes))
    preds = _predictions_ia(data, dates_rebal, h) if besoin_ia else pd.DataFrame(columns=["date", "symbol", "rang_ia"])
    har = (_niveaux_har(data, px_tout.pct_change(), dates_rebal, h) if {"hybride", "har"} & set(variantes)
           else pd.DataFrame(columns=["date", "symbol", "lvl_har"]))
    frontieres = {}

    # Rentabilités réalisées dividendes compris (METHODE § 4.28) ; le risque (HAR, IA) reste sur le cours de clôture
    tr = mh.cours_ajustes(market_raw, set(symboles) | {mh.INDICE}).reindex(px_tout.index).ffill(limit=5)
    ret = tr.reindex(columns=px_tout.columns).pct_change()
    marche = tr[mh.INDICE].pct_change() if mh.INDICE in tr else pd.Series(dtype=float)
    lignes = []
    cles_exclus = sorted(exclus) if exclus else []
    for d in dates_rebal:
        membres = data.loc[data["date"] == d, "symbol"].tolist() if composition is not None else list(px_tout.columns)
        membres = pf.une_ligne_par_societe(membres)          # § 4.56 : une société, une seule ligne
        i = px_tout.index.get_loc(d)
        if i < pf.JOURS_ESTIMATION or i + TENUE >= len(px_tout) or len(membres) < 50:
            continue
        passe = ret.iloc[i - pf.JOURS_ESTIMATION + 1:i + 1][membres]
        passe = passe.dropna(axis=1, thresh=int(len(passe) * 0.95)).fillna(0.0)
        vol_3m = ret.iloc[i - 62:i + 1][membres].std() * np.sqrt(pf.JOURS)
        p = preds[preds["date"] == d].set_index("symbol")["rang_ia"]
        if besoin_ia and p.empty:
            continue
        lh = har[har["date"] == d].set_index("symbol")["lvl_har"]
        for base in bases:
            if base == "momentum40":
                # Ancienne présélection : momentum 12-1 / volatilité 1 an
                cand = pf.score_momentum(px_tout.iloc[i - pf.JOURS:i + 1][passe.columns]).index[:pf.N_CANDIDATS].tolist()
            elif base == "sp500_sans_detresse":
                ecartes = exclus_a_date(exclus, cles_exclus, d)
                cand = [s for s in passe.columns if s not in ecartes]
            else:
                cand = list(passe.columns)
            if len(cand) < 10:
                continue
            R = passe[cand]
            mu, cov_hist = pf.estimations(R, marche.reindex(R.index), rf=rf)
            sd_hist = np.sqrt(np.diag(cov_hist))
            corr = cov_hist / np.outer(sd_hist, sd_hist)
            vols = {
                "hist_3a": lambda: sd_hist,
                "naif_3m": lambda: vol_3m.reindex(cand).fillna(pd.Series(sd_hist, index=cand)).values,
                "ia": lambda: _vol_ia(p.reindex(cand).fillna(0.5), vol_3m).values,
                # Hybride : ordre de l'IA, niveaux de HAR (docs/METHODE.md § 4.9)
                "hybride": lambda: _vol_ia(p.reindex(cand).fillna(0.5), lh.reindex(membres).dropna()
                                            if lh.notna().sum() > 20 else vol_3m).values,
                # HAR seul : niveau ET ordre donnés par HAR (repli : volatilité historique si HAR manque)
                "har": lambda: lh.reindex(cand).fillna(pd.Series(sd_hist, index=cand)).values,
            }
            futur = ret.iloc[i + 1:i + TENUE + 1][cand].fillna(0.0)
            plafond = ({"groupes": pf.codes_secteurs(cand, secteurs), "plafond_groupe": pf.PLAFOND_SECTEUR}
                       if base == "sp500_plafond_secteur" else {})
            for variante in variantes:
                sd = vols[variante]()
                B, D = pf.facteurs(corr * np.outer(sd, sd))
                pts = pf.frontiere_lambdas(B, D, mu, rf=rf, **plafond)
                if not pts:
                    continue
                if garder_frontieres:
                    frontieres[(pd.Timestamp(d), base, variante)] = (
                        list(cand), [{"volatilite": q["volatilite"], "rendement": q["rendement"], "sharpe": q["sharpe"],
                                      "poids": {cand[k]: float(w) for k, w in zip(q["idx"], q["w"] / q["w"].sum())}}
                                     for q in pts])
                for nom_pf, cible in portefeuilles.items():
                    pt = _choisir(pts, cible)
                    wv = np.zeros(len(cand))
                    wv[pt["idx"]] = pt["w"] / pt["w"].sum()
                    r = futur.values @ wv
                    poids_sect = (pd.Series(wv, index=cand).groupby(lambda s: (secteurs or {}).get(s, "?")).sum()
                                  if secteurs else pd.Series(dtype=float))
                    lignes.append({"date": d, "variante": variante, "portefeuille": nom_pf, "base": base,
                                   "n_candidats": len(cand), "vol_reelle": float(r.std() * np.sqrt(pf.JOURS)),
                                   "vol_prevue": float(np.sqrt(pf.variance(B, D, wv))),
                                   "rendement": float(np.prod(1 + r) - 1), "n_lignes": int((wv > 1e-6).sum()),
                                   "poids_secteur_max": float(poids_sect.max()) if len(poids_sect) else None,
                                   "rendement_attendu": float(wv @ mu),
                                   **({"poids": {cand[k]: float(wv[k]) for k in np.flatnonzero(wv > 1e-6)}}
                                      if garder_poids else {})})
        # Référence : l'indice lui-même (SPY) sur le même mois
        rm = marche.iloc[marche.index.get_indexer([px_tout.index[i]])[0] + 1:][:TENUE].fillna(0.0).values
        if len(rm):
            lignes.append({"date": d, "variante": "indice", "portefeuille": "indice", "base": "sp500",
                           "vol_reelle": float(rm.std() * np.sqrt(pf.JOURS)), "vol_prevue": None,
                           "rendement": float(np.prod(1 + rm) - 1), "n_lignes": 1, "poids_secteur_max": None})
    out = pd.DataFrame(lignes)
    if garder_frontieres:
        out.attrs["frontieres"] = frontieres
    return out


def exclus_a_date(exclus: dict | None, cles: list, d) -> set:
    """Titres écartés à la date d : ceux de la dernière date de `exclus` qui ne dépasse pas d."""
    if not exclus or not cles:
        return set()
    i = bisect.bisect_right(cles, pd.Timestamp(d)) - 1
    return exclus[cles[i]] if i >= 0 else set()


def _choisir(pts: list[dict], cible) -> dict:
    """None : meilleur Sharpe ; nan : variance minimale ; nombre : le plus rentable sous ce risque
    (comme choisirPointRisque dans l'appli), sinon le moins risqué."""
    if cible is None:
        return max(pts, key=lambda q: q["sharpe"])
    if not np.isfinite(cible):
        return min(pts, key=lambda q: q["volatilite"])
    sous = [q for q in pts if q["volatilite"] <= cible]
    return max(sous, key=lambda q: q["rendement"]) if sous else min(pts, key=lambda q: q["volatilite"])


# ------------------------------------------------------------------------------
# Backtest « réel » : frais, rééquilibrage par seuil, promesse de risque, fourchette
# ------------------------------------------------------------------------------
FRAIS_ORDRE = 1.0       # € par ordre (préréglage Trade Republic)
ECART_PRIX = 0.001      # 0,1 % payé sur chaque montant échangé (écart achat / vente)
CAPITAL = 5000.0        # € investis
DERIVE_MAX = 0.05       # on rééquilibre si une ligne s'écarte de plus de 5 pts de sa cible


def frais_et_ordres(poids_avant: dict, poids_cible: dict, capital: float, frais_ordre: float = FRAIS_ORDRE,
                    ecart: float = ECART_PRIX) -> tuple[float, int, float]:
    """(coût en €, nombre d'ordres, rotation) pour passer de poids_avant à poids_cible."""
    titres = set(poids_avant) | set(poids_cible)
    echanges = {s: abs(poids_cible.get(s, 0.0) - poids_avant.get(s, 0.0)) for s in titres}
    ordres = sum(1 for v in echanges.values() if v * capital >= 1.0)
    rotation = sum(echanges.values())
    return ordres * frais_ordre + rotation * capital * ecart, ordres, rotation


SEUIL_LIGNE = 0.25      # entre deux révisions : on ne rééquilibre que si une ligne dépasse 25 % (seuil de l'appli)


def dates_revision(dates, revision_mois: int) -> list:
    """Premières dates de chaque période de révision (1 : chaque mois ; 6 : janvier et juillet ; 12 : janvier)."""
    out, vues = [], set()
    for d in sorted(pd.to_datetime(list(dates))):
        cle = (d.year, (d.month - 1) // revision_mois)
        if cle not in vues:
            vues.add(cle)
            out.append(d)
    return out


class Fisc:
    """Compte-titres français (METHODE § 4.45) : prix de revient de chaque ligne (PMP, en valeur), plus-values nettes de
    l'année imposées au 31 décembre au taux `taux`, moins-values reportées sur les années suivantes."""

    def __init__(self, taux: float):
        self.taux, self.base, self.annee, self.realise, self.report, self.paye = taux, {}, None, 0.0, 0.0, 0.0

    def reequilibrer(self, w: dict, cible: dict, valeur: float, valeur_apres: float) -> None:
        """Ventes et achats pour passer des poids w (valeur `valeur`) aux poids cible (valeur `valeur_apres`, frais déduits)."""
        for s in set(w) | set(cible):
            v, t = w.get(s, 0.0) * valeur, cible.get(s, 0.0) * valeur_apres
            b = self.base.get(s, 0.0)
            if v > t and v > 0:                                  # vente : plus-value au prorata du prix de revient
                self.realise += (v - t) * (1 - b / v)
                b *= t / v
            elif t > v:
                b += t - v
            if t <= 1e-12:
                self.base.pop(s, None)
            else:
                self.base[s] = b

    def _payer(self, valeur: float) -> float:
        net = self.realise - self.report
        self.realise = 0.0
        if net <= 0:
            self.report = -net
            return 0.0
        self.report = 0.0
        du = min(self.taux * net, valeur)
        k = 1 - du / valeur if valeur > 0 else 0.0               # impôt prélevé sur toutes les lignes, sans nouvelle plus-value
        self.base = {s: b * k for s, b in self.base.items()}
        self.paye += du
        return du

    def fin_d_annee(self, jour, valeur: float, w: dict) -> tuple[float, dict]:
        """Au premier jour d'une nouvelle année : impôt sur les plus-values nettes de l'année écoulée."""
        a = pd.Timestamp(jour).year
        if self.annee is None:
            self.annee = a
        if a != self.annee:
            self.annee = a
            valeur -= self._payer(valeur)
        return valeur, w

    def liquider(self, valeur: float, w: dict) -> float:
        """Impôt si tout est vendu au dernier jour (plus-values latentes + celles de l'année en cours, report déduit)."""
        self.realise += sum(w.get(s, 0.0) * valeur - b for s, b in self.base.items())
        net = self.realise - self.report
        return max(0.0, self.taux * net)


LIQUIDITES = "_liquidites"   # argent vendu par un stop (§ 4.58), rémunéré au taux sans risque du jour


def backtest_reel(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str, variante: str = "ia", base: str = "sp500",
                  capital: float = CAPITAL, derive_max: float = DERIVE_MAX, revision_mois: int = 1,
                  seuil_ligne: float = SEUIL_LIGNE, impot: float = 0.0, stop: dict | None = None,
                  rf_jour: pd.Series | None = None, garder_serie: bool = False) -> dict:
    """Rejoue jour par jour un portefeuille du backtest (lignes avec `poids`), frais déduits.
    revision_mois = 1 : on suit chaque nouvelle recommandation (si la composition change ou si une ligne dérive
    de plus de `derive_max`). revision_mois = 6 ou 12 : la cible n'est révisée qu'à ces dates ; entre deux,
    on ne rééquilibre que si une ligne dépasse `seuil_ligne` du portefeuille (comme l'appli).
    impot > 0 : compte-titres (METHODE § 4.45) : prix de revient par ligne (PMP), ventes nettes de l'année imposées au
    31 décembre, moins-values reportées, tout vendu à la fin ; l'impôt est prélevé sur le portefeuille (rendement_net
    compte alors l'impôt payé en route ; rendement_apres_impot, aussi celui de la vente finale).
    stop (METHODE § 4.58, seulement avec revision_mois > 1) : {"type": "titre", "seuil": 0.2} (cours 20 % sous celui de la
    révision), {"type": "titre_vol", "k": 1.0} (k fois la volatilité 1 an du titre à la révision, bornée à [10 %, 60 %]) ou
    {"type": "portefeuille", "seuil": 0.15} (valeur 15 % sous celle de la révision). Seuil constaté à la clôture, vente à la clôture
    du jour suivant, argent en liquidités (rf_jour : taux quotidien) jusqu'à la révision suivante, jamais racheté avant.
    garder_serie : ajoute `_valeurs` (valeur nette chaque jour, pd.Series) pour les comparaisons ; à retirer avant d'enregistrer."""
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]).sort_values("date") if "poids" in g else g.iloc[0:0]
    if g.empty:
        return {}
    ret = px.pct_change().fillna(0.0)
    cibles = {pd.Timestamp(d): p for d, p in zip(g["date"], g["poids"])}
    if revision_mois > 1:
        garder = set(dates_revision(cibles, revision_mois))
        controles = sorted(cibles)                       # dates de contrôle du seuil par ligne
        revisees = {}
        courante = None
        for d in controles:
            if d in garder:
                courante = cibles[d]
            revisees[d] = courante
        cibles = {d: c for d, c in revisees.items() if c is not None}
    jours = ret.index[(ret.index > g["date"].min()) & (ret.index <= g["date"].max() + pd.Timedelta(days=31))]
    valeur, w, cible = capital, {}, {}
    serie, cout_total, n_ordres, n_reeq = [], 0.0, 0, 0
    fisc = Fisc(impot)                             # compte-titres : rien si impot = 0
    valeurs = []                                   # valeur nette (frais déduits) chaque jour : courbe publiée (METHODE § 4.36)
    dates_cibles = sorted(cibles)
    j = 0
    actif_stop = stop is not None and revision_mois > 1
    rf_j = rf_jour.reindex(ret.index).ffill().fillna(0.0) if rf_jour is not None else None
    arrete, a_vendre = set(), set()      # lignes vendues par le stop (« * » : tout) ; ventes décidées pour la clôture du jour
    croissance, seuils = {}, {}          # cours / cours à la révision ; seuil de chaque ligne
    ref_valeur, n_ventes_stop, part_liq = None, 0, 0.0

    def sans_liq(p: dict) -> dict:
        return {k: v for k, v in p.items() if k != LIQUIDITES}

    def cible_effective(c: dict) -> dict:
        """Cible sans les lignes vendues par le stop : leur part reste en liquidités jusqu'à la révision suivante."""
        if not actif_stop or not arrete:
            return dict(c)
        if "*" in arrete:
            return {LIQUIDITES: 1.0}
        e = {k: v for k, v in c.items() if k not in arrete}
        liq = sum(v for k, v in c.items() if k in arrete)
        if liq > 0:
            e[LIQUIDITES] = e.get(LIQUIDITES, 0.0) + liq
        return e

    for jour in jours:
        if impot > 0:
            valeur, w = fisc.fin_d_annee(jour, valeur, w)
        while j < len(dates_cibles) and dates_cibles[j] < jour:
            nouvelle = cibles[dates_cibles[j]]
            change = nouvelle is not cible
            cible = nouvelle
            j += 1
            derive = max([abs(w.get(s, 0) - cible.get(s, 0)) for s in set(w) | set(cible)] or [1])
            if actif_stop and change:            # révision : les lignes vendues par le stop peuvent revenir
                arrete, a_vendre = set(), set()
            if revision_mois > 1:
                lignes = sans_liq(w)
                agir = change or (max(lignes.values()) if lignes else (0.0 if w else 1.0)) > seuil_ligne
            else:
                agir = set(k for k, v in w.items() if v > 1e-4) != set(cible) or derive > derive_max
            if agir:
                nouvelle_w = cible_effective(cible)
                cout, ordres, _ = frais_et_ordres(sans_liq(w), sans_liq(nouvelle_w), valeur)
                if impot > 0:
                    fisc.reequilibrer(w, nouvelle_w, valeur, valeur - cout)
                valeur -= cout
                cout_total += cout
                n_ordres += ordres
                n_reeq += 1
                w = nouvelle_w
                if actif_stop and change:
                    ref_valeur = valeur
                    croissance = {k: 1.0 for k in w if k != LIQUIDITES}
                    if stop["type"] == "titre_vol":
                        passe = ret.loc[:jour].iloc[-253:-1]
                        seuils = {k: float(np.clip(stop["k"] * passe[k].std() * np.sqrt(252), 0.10, 0.60))
                                  if k in passe and passe[k].notna().sum() > 120 else 0.60 for k in croissance}
                    elif stop["type"] == "titre":
                        seuils = {k: float(stop["seuil"]) for k in croissance}
        rc = float(rf_j.at[jour]) if rf_j is not None else 0.0
        r = sum(wi * ret.at[jour, s] for s, wi in w.items() if s in ret.columns) + w.get(LIQUIDITES, 0.0) * rc
        valeur *= 1 + r
        if w:
            def facteur(s):
                return 1 + (rc if s == LIQUIDITES else ret.at[jour, s])
            tot = sum(wi * facteur(s) for s, wi in w.items() if s in ret.columns or s == LIQUIDITES) or 1
            w = {s: wi * facteur(s) / tot for s, wi in w.items() if s in ret.columns or s == LIQUIDITES}
        if actif_stop:
            if a_vendre:                                   # ventes décidées hier, faites à la clôture d'aujourd'hui
                vend = (set(w) - {LIQUIDITES}) if "*" in a_vendre else (a_vendre & set(w))
                nouvelle_w = {k: v for k, v in w.items() if k not in vend}
                nouvelle_w[LIQUIDITES] = nouvelle_w.get(LIQUIDITES, 0.0) + sum(w[k] for k in vend)
                cout, ordres, _ = frais_et_ordres(sans_liq(w), sans_liq(nouvelle_w), valeur)
                if impot > 0:
                    fisc.reequilibrer(w, nouvelle_w, valeur, valeur - cout)
                valeur -= cout
                cout_total += cout
                n_ordres += ordres
                n_ventes_stop += len(vend)
                w = nouvelle_w
                arrete |= {"*"} if "*" in a_vendre else vend
                a_vendre = set()
            for k in croissance:
                if k in ret.columns:
                    croissance[k] *= 1 + ret.at[jour, k]
            if stop["type"] == "portefeuille":
                if ref_valeur and "*" not in arrete and valeur <= (1 - stop["seuil"]) * ref_valeur:
                    a_vendre = {"*"}
            else:
                a_vendre = {k for k, g_ in croissance.items()
                            if k not in arrete and w.get(k, 0.0) > 1e-9 and g_ <= 1 - seuils.get(k, 1.0)}
            part_liq += w.get(LIQUIDITES, 0.0)
        serie.append((jour, r))
        valeurs.append((jour, valeur))
    r = pd.Series(dict(serie))
    annees = len(r) / 252
    courbe = (1 + r).cumprod()
    # Rendement brut (sans frais) des mêmes positions, pour mesurer ce que coûtent les frais
    brut = float(courbe.iloc[-1] ** (1 / annees) - 1) if annees > 0 else None
    net = float((valeur / capital) ** (1 / annees) - 1) if annees > 0 else None
    out = {"rendement_brut": brut, "rendement_net": net, "volatilite": float(r.std() * np.sqrt(252)),
           "ordres_par_an": n_ordres / annees if annees else None, "reequilibrages_par_an": n_reeq / annees if annees else None,
           "frais_par_an": cout_total / annees if annees else None, "annees": annees}
    if impot > 0 and annees > 0:
        final = valeur - fisc.liquider(valeur, w)
        out.update({"impot": impot, "rendement_apres_impot": float((max(final, 0.0) / capital) ** (1 / annees) - 1),
                    "impot_en_route_par_an": fisc.paye / capital / annees, "impot_final": (valeur - final) / capital})
    if actif_stop and annees:
        out.update({"ventes_stop_par_an": n_ventes_stop / annees, "part_liquidites": part_liq / max(len(jours), 1)})
    v = pd.Series(dict(valeurs))
    if len(v):
        out.update(courbe_mensuelle(v / capital * 100.0))
    if garder_serie:
        out["_valeurs"] = v
    # Promesse de risque : volatilité réelle par semestre, comparée à la limite
    limite = PORTEFEUILLES_RISQUE.get(nom_pf)
    if limite:
        sem = r.groupby([r.index.year, (r.index.month - 1) // 6]).std() * np.sqrt(252)
        out["limite"] = limite
        out["part_semestres_au_dessus"] = float((sem > limite).mean())
        out["rapport_reel_limite_median"] = float((sem / limite).median())
        out["n_semestres"] = int(len(sem))
    return out


def courbe_mensuelle(v: pd.Series) -> dict:
    """Courbe d'une valeur (base 100 au départ) : un point par fin de mois, et la perte maximale du sommet au creux (METHODE § 4.36)."""
    v = v.dropna()
    if v.empty:
        return {}
    v = v / v.iloc[0] * 100.0
    m = v.resample("ME").last()
    dates = [pd.Timestamp(v.index[0]).strftime("%Y-%m-%d")] + [d.strftime("%Y-%m-%d") for d in m.index]
    valeurs = [100.0] + [round(float(x), 1) for x in m.values]
    return {"courbe": {"dates": dates, "valeur": valeurs}, "perte_max": float((v / v.cummax() - 1).min()),
            "debut": dates[0], "fin": pd.Timestamp(v.index[-1]).strftime("%Y-%m-%d")}


def courbe_indice(px: pd.DataFrame, debut: str, fin: str, indice: str = "SPY") -> dict:
    """Même courbe pour l'indice (S&P 500, dividendes compris) sur la même période, avec son rendement annuel et sa volatilité."""
    if indice not in px:
        return {}
    s = px[indice].dropna()
    s = s[(s.index >= pd.Timestamp(debut)) & (s.index <= pd.Timestamp(fin))]
    if len(s) < 2:
        return {}
    annees = len(s) / 252
    out = courbe_mensuelle(s)
    out["rendement_net"] = float((s.iloc[-1] / s.iloc[0]) ** (1 / annees) - 1)
    out["volatilite"] = float(s.pct_change().std() * np.sqrt(252))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Stop-loss (METHODE § 4.58) : règles fixées à l'avance, mélange de même perte, seuil appris par action
# ---------------------------------------------------------------------------------------------------------------------
REGLES_STOP = {                      # les 6 règles du protocole ; aucune autre ne sera ajoutée après coup
    "titre_20": {"type": "titre", "seuil": 0.20},
    "titre_30": {"type": "titre", "seuil": 0.30},
    "titre_1sigma": {"type": "titre_vol", "k": 1.0},
    "titre_1_5sigma": {"type": "titre_vol", "k": 1.5},
    "portefeuille_15": {"type": "portefeuille", "seuil": 0.15},
    "portefeuille_20": {"type": "portefeuille", "seuil": 0.20},
}
MOITIES_STOP = (("2006-01-01", "2015-12-31"), ("2016-01-01", "2099-12-31"))
REDUCTION_PERTE_MIN = 0.05           # S1 : au moins 5 points de perte maximale en moins
GRILLE_SEUILS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)   # + « aucun stop »
GRILLE_K = (0.5, 1.0, 1.5, 2.0, 3.0)
DEBUT_VERIF_SEUILS = "2016-01-01"
MIN_FENETRES_TITRE = 6


def taux_quotidien(taux_pct: pd.Series) -> pd.Series:
    """Taux annuel en % (FRED DGS3MO) -> rendement d'un jour de bourse."""
    return (1 + taux_pct.astype(float) / 100.0) ** (1 / 252) - 1


def _periode(v: pd.Series, debut=None, fin=None) -> pd.Series:
    v = v.dropna()
    if debut is not None:
        v = v[v.index >= pd.Timestamp(debut)]
    if fin is not None:
        v = v[v.index <= pd.Timestamp(fin)]
    return v


def mesures_valeurs(v: pd.Series, debut=None, fin=None) -> dict:
    """Rendement annuel et perte maximale (du sommet au creux, chaque jour) d'une valeur quotidienne sur [debut, fin]."""
    v = _periode(v, debut, fin)
    if len(v) < 22:
        return {}
    annees = (len(v) - 1) / 252
    return {"rendement_net": float((v.iloc[-1] / v.iloc[0]) ** (1 / annees) - 1),
            "perte_max": float((v / v.cummax() - 1).min()),
            "debut": pd.Timestamp(v.index[0]).strftime("%Y-%m-%d"), "fin": pd.Timestamp(v.index[-1]).strftime("%Y-%m-%d")}


def melange(v: pd.Series, rf_jour: pd.Series | None, a: float) -> pd.Series:
    """Référence (part a) + liquidités (1 − a), rééquilibré chaque jour, base = première valeur de v."""
    r = v.pct_change().fillna(0.0)
    c = rf_jour.reindex(r.index).ffill().fillna(0.0) if rf_jour is not None else 0.0
    m = (1 + a * r + (1 - a) * c).cumprod()
    return m * float(v.iloc[0])


def melange_meme_perte(v: pd.Series, rf_jour: pd.Series | None, perte_cible: float, debut=None, fin=None) -> dict:
    """§ 4.58 : part en actions a ∈ [0, 1] telle que le mélange référence + liquidités ait la perte maximale `perte_cible`
    (négative) sur [debut, fin]. Si la règle perd plus que la référence, a = 1 (la référence elle-même)."""
    v = _periode(v, debut, fin)
    if len(v) < 22 or perte_cible is None:
        return {}

    def perte(a):
        m = melange(v, rf_jour, a)
        return float((m / m.cummax() - 1).min())

    if perte(1.0) >= perte_cible:
        a = 1.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if perte(mid) < perte_cible:
                hi = mid
            else:
                lo = mid
        a = lo
    return {"part_actions": a, **mesures_valeurs(melange(v, rf_jour, a))}


def comparer_stop(v_stop: pd.Series, v_ref: pd.Series, rf_jour: pd.Series | None, moities=MOITIES_STOP) -> dict:
    """Mesures du stop, de la référence et du mélange de même perte, sur toute la période puis sur chaque moitié."""
    def bloc(debut=None, fin=None):
        s = mesures_valeurs(v_stop, debut, fin)
        return {"stop": s, "reference": mesures_valeurs(v_ref, debut, fin),
                "melange": melange_meme_perte(v_ref, rf_jour, s.get("perte_max"), debut, fin) if s else {}}
    return {"complet": bloc(), "moities": [bloc(a, b) for a, b in moities]}


def decision_stop(cas: dict, reduction_min: float = REDUCTION_PERTE_MIN, portefeuilles=("sharpe_max", "risque_15")) -> dict:
    """Règles S1, S2, S3 du § 4.58. cas = {règle: {portefeuille: comparer_stop(...)}}, sans impôt (PEA).
    Une règle est retenue (comme option, jamais par défaut) si S1, S2 et S3 tiennent pour les deux portefeuilles."""
    def s12(b):
        s, r, m = b.get("stop") or {}, b.get("reference") or {}, b.get("melange") or {}
        if None in (s.get("perte_max"), r.get("perte_max"), s.get("rendement_net"), m.get("rendement_net")):
            return None, None
        return bool(s["perte_max"] - r["perte_max"] >= reduction_min), bool(s["rendement_net"] > m["rendement_net"])

    regles = {}
    for regle, par_pf in cas.items():
        detail = {}
        for nom_pf in portefeuilles:
            c = par_pf.get(nom_pf) or {}
            s1, s2 = s12(c.get("complet") or {})
            moities = [s12(b) for b in c.get("moities") or []]
            s3 = len(moities) == 2 and all(a is True and b is True for a, b in moities)
            detail[nom_pf] = {"S1": s1, "S2": s2, "S3": s3, "ok": s1 is True and s2 is True and s3}
        regles[regle] = {"retenue": all(d["ok"] for d in detail.values()), "portefeuilles": detail}
    retenues = [k for k, v in regles.items() if v["retenue"]]
    texte = ("retenue comme option : " + ", ".join(retenues) if retenues
             else "aucune règle de stop retenue : la protection reste la part en actions")
    return {"retenues": retenues, "regles": regles, "texte": texte}


def crises_valeur(v: pd.Series, indice: pd.Series) -> dict:
    """Pour chaque crise : perte de v pendant la chute de l'indice (de son sommet à son creux dans la plage) et
    rentabilité de v dans les 12 mois après le creux."""
    out = {}
    indice = indice.dropna()
    for nom, (a, b) in pf.PLAGES_CRISES.items():
        seg = indice[(indice.index >= pd.Timestamp(a)) & (indice.index <= pd.Timestamp(b))]
        if len(seg) < 5 or v.index.min() > seg.index[0] or v.index.max() < seg.index[-1]:
            continue
        creux = seg.idxmin()
        sommet = seg[:creux].idxmax()
        if sommet >= creux:
            continue
        v_s, v_c = float(v.asof(sommet)), float(v.asof(creux))
        apres = v[v.index > creux].iloc[:252]
        out[nom] = {"sommet": sommet.strftime("%Y-%m-%d"), "creux": creux.strftime("%Y-%m-%d"),
                    "chute": v_c / v_s - 1, "rebond_12m": float(apres.iloc[-1]) / v_c - 1 if len(apres) >= 200 else None}
    return out


def _gain_fenetres(P: np.ndarray, theta: np.ndarray, cum_rf: np.ndarray) -> np.ndarray:
    """P (jours × titres), cours / cours d'entrée ; theta (titres,) : seuil de chaque titre (inf : aucun stop).
    Seuil constaté à la clôture, sortie à la clôture du jour suivant, liquidités rémunérées jusqu'à la fin."""
    n = P.shape[0]
    touche = P <= (1 - theta)[None, :]
    a_touche = touche.any(axis=0)
    sortie = np.minimum(touche.argmax(axis=0) + 1, n - 1)
    cols = np.arange(P.shape[1])
    g_stop = P[sortie, cols] * (cum_rf[-1] / cum_rf[sortie]) - 1
    return np.where(a_touche, g_stop, P[-1] - 1)


def fenetres_stop(px: pd.DataFrame, composition: pd.DataFrame | None, debut: str = "2006-01-01",
                  rf_jour: pd.Series | None = None, grille=GRILLE_SEUILS, grille_k=GRILLE_K) -> pd.DataFrame:
    """§ 4.58, seuil appris par action : une ligne par (fenêtre de 6 mois, membre du S&P 500 à son début), avec le gain
    de la fenêtre pour chaque seuil de la grille (« s10 »…), sans stop (« aucun ») et pour k × volatilité 1 an (« k0.5 »…)."""
    px = px.sort_index()
    ret = px.pct_change(fill_method=None)
    debuts = dates_revision(px.index[px.index >= pd.Timestamp(debut)], 6)
    rc = rf_jour.reindex(px.index).ffill().fillna(0.0) if rf_jour is not None else pd.Series(0.0, index=px.index)
    lignes = []
    for d0, d1 in zip(debuts[:-1], debuts[1:]):
        membres = mh.membres_du_jour(composition, d0, px.columns)
        membres = [s for s in pf.une_ligne_par_societe(list(membres)) if s != mh.INDICE]
        fen = px.loc[d0:d1, membres]
        depart = fen.iloc[0]
        membres = [s for s in membres if np.isfinite(depart[s]) and depart[s] > 0]
        if len(membres) < 20:
            continue
        P = (fen[membres].ffill() / depart[membres]).to_numpy(float)
        cum = np.cumprod(1 + rc.loc[d0:d1].to_numpy(float))
        cum = cum / cum[0]
        passe = ret.loc[:d0, membres].iloc[-253:-1]
        sigma = passe.std() * np.sqrt(252)
        sigma[passe.notna().sum() < 120] = np.nan
        out = pd.DataFrame({"date": d0, "symbol": membres, "sigma": sigma.to_numpy(float)})
        out["aucun"] = P[-1] - 1
        for s in grille:
            out[f"s{round(s * 100)}"] = _gain_fenetres(P, np.full(len(membres), s), cum)
        for k in grille_k:
            th = np.where(np.isfinite(out["sigma"]), k * out["sigma"], np.inf)
            out[f"k{k:g}"] = _gain_fenetres(P, th, cum)
        lignes.append(out)
    return pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame()


def _resume_gains(g: pd.Series) -> dict:
    g = g.dropna()
    if g.empty:
        return {}
    q = g.quantile(0.05)
    return {"gain_moyen": float(g.mean()), "pire_5pc": float(g[g <= q].mean()), "n": int(len(g))}


def _ecart_par_date(fen: pd.DataFrame, a: pd.Series, b: pd.Series) -> dict:
    """Écart moyen a − b, t regroupé par date de fenêtre (les titres d'une même fenêtre bougent ensemble)."""
    d = (a - b).groupby(fen.loc[a.index, "date"]).mean().dropna()
    if len(d) < 3:
        return {"ecart": float(d.mean()) if len(d) else None, "n_dates": int(len(d))}
    se = float(d.std(ddof=1) / np.sqrt(len(d)))
    t = float(d.mean() / se) if se > 1e-12 else (0.0 if abs(d.mean()) < 1e-12 else None)
    return {"ecart": float(d.mean()), "t": t, "n_dates": int(len(d))}


def seuils_par_titre(fen: pd.DataFrame, debut_verif: str = DEBUT_VERIF_SEUILS, min_fenetres: int = MIN_FENETRES_TITRE) -> dict:
    """§ 4.58 : apprend sur les fenêtres avant `debut_verif` (1) un seuil par action, (2) un seuil commun, (3) un multiple k
    de la volatilité ; puis compare sur les fenêtres suivantes, jamais vues. « Meilleur » = gain moyen par fenêtre le plus haut."""
    if fen.empty:
        return {}
    cols_s = [c for c in fen.columns if c.startswith("s") and c[1:].isdigit()] + ["aucun"]
    cols_k = [c for c in fen.columns if c.startswith("k")]
    app = fen[fen["date"] < pd.Timestamp(debut_verif)]
    ver = fen[fen["date"] >= pd.Timestamp(debut_verif)]
    if app.empty or ver.empty:
        return {}
    commun = str(app[cols_s].mean().idxmax())
    k_meilleur = str(app[cols_k].mean().idxmax())
    par_titre = {}
    for s, g in app.groupby("symbol"):
        if len(g) >= min_fenetres:
            par_titre[s] = str(g[cols_s].mean().idxmax())

    def choix(df, mode):
        if mode == "aucun":
            col = pd.Series("aucun", index=df.index)
        elif mode == "commun":
            col = pd.Series(commun, index=df.index)
        elif mode == "k_volatilite":
            col = pd.Series(k_meilleur, index=df.index)
        else:
            col = df["symbol"].map(par_titre).fillna(commun)
        v = df[cols_s + cols_k].to_numpy(float)
        idx = pd.Index(cols_s + cols_k).get_indexer(col)
        return pd.Series(v[np.arange(len(df)), idx], index=df.index)

    modes = ("aucun", "commun", "k_volatilite", "par_titre")
    gains_app = {m: choix(app, m) for m in modes}
    gains_ver = {m: choix(ver, m) for m in modes}
    rangs = pd.Series(par_titre).value_counts()
    seuil_num = pd.Series({s: (1.0 if c == "aucun" else int(c[1:]) / 100) for s, c in par_titre.items()})
    sig = app.groupby("symbol")["sigma"].mean().reindex(seuil_num.index)
    lien = float(seuil_num.corr(sig, method="spearman")) if len(seuil_num) > 10 else None
    return {
        "seuil_commun": commun, "k_meilleur": k_meilleur, "n_titres_par_titre": len(par_titre),
        "repartition_par_titre": {k: int(v) for k, v in rangs.items()},
        "lien_seuil_volatilite_spearman": lien,
        "apprentissage": {m: _resume_gains(g) for m, g in gains_app.items()},
        "verification": {m: _resume_gains(g) for m, g in gains_ver.items()},
        "ecarts_verification": {
            "par_titre_moins_commun": _ecart_par_date(ver, gains_ver["par_titre"], gains_ver["commun"]),
            "par_titre_moins_aucun": _ecart_par_date(ver, gains_ver["par_titre"], gains_ver["aucun"]),
            "k_moins_aucun": _ecart_par_date(ver, gains_ver["k_volatilite"], gains_ver["aucun"]),
            "commun_moins_aucun": _ecart_par_date(ver, gains_ver["commun"], gains_ver["aucun"]),
        },
        "grille_verification": {c: _resume_gains(ver[c]) for c in cols_s + cols_k},
        "n_fenetres": {"apprentissage": int(app["date"].nunique()), "verification": int(ver["date"].nunique())},
    }


LIMITES_MARGE = [0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.22, 0.25, 0.28, 0.30, 0.35]   # grille affichée par l'appli (METHODE § 7.4)


def marge_walk_forward(res: pd.DataFrame, px: pd.DataFrame, limite: float, variante: str = "hybride",
                       base: str = "sp500", revision_mois: int = 6, q: float = 0.70, min_hist: int = 4) -> dict:
    """Marge de sécurité apprise sur le passé (docs/METHODE.md § 4.9, règle 3) : à chaque révision, on vise
    limite x m avec m = 1 / quantile q du rapport (risque réel / risque prévu) des semestres PASSÉS.
    Retourne la part des semestres où la limite a été respectée, avec et sans marge, et la marge actuelle."""
    fr = res.attrs.get("frontieres", {})
    dates = sorted(d for (d, b, v) in fr if b == base and v == variante)
    revs = dates_revision(dates, revision_mois)
    ret = px.pct_change()
    rapports, avec, sans, ms = [], [], [], []
    for k, d in enumerate(revs):
        fin = revs[k + 1] if k + 1 < len(revs) else None
        cand, pts = fr[(d, base, variante)]
        m = 1.0 / float(np.quantile(rapports, q)) if len(rapports) >= min_hist else 1.0
        m = float(np.clip(m, 0.5, 1.5))
        periode = ret[(ret.index > d) & ((ret.index <= fin) if fin is not None else True)]
        if len(periode) < 60:
            continue

        def reel(pt):
            w = pd.Series(pt["poids"])
            cols = w.index.intersection(periode.columns)
            r = periode[cols].fillna(0.0) @ w[cols]
            return float(r.std() * np.sqrt(252))
        pt_m = _choisir(pts, limite * m)
        pt_0 = _choisir(pts, limite)
        v_m, v_0 = reel(pt_m), reel(pt_0)
        if len(rapports) >= min_hist:                     # mesure seulement quand la marge est apprise
            avec.append(v_m <= limite)
            sans.append(v_0 <= limite)
            ms.append(m)
        rapports.append(v_0 / pt_0["volatilite"] if pt_0["volatilite"] > 0 else 1.0)
    m_actuelle = float(np.clip(1.0 / np.quantile(rapports, q), 0.5, 1.5)) if len(rapports) >= min_hist else 1.0
    return {"limite": limite, "part_respectee_avec_marge": float(np.mean(avec)) if avec else None,
            "part_respectee_sans_marge": float(np.mean(sans)) if sans else None, "n_semestres": len(avec),
            "marge_actuelle": m_actuelle, "marge_moyenne": float(np.mean(ms)) if ms else None,
            "rapport_reel_prevu_median": float(np.median(rapports)) if rapports else None}


# ------------------------------------------------------------------------------
# Suivi réel depuis la révision : la zone habituelle tient-elle ? (docs/METHODE.md § 4.44)
# ------------------------------------------------------------------------------
Z_SUIVI = 1.645                      # zone à 90 % si le risque propre suit une loi normale
HORIZONS_SUIVI = (21, 63, 126)       # 1, 3 et 6 mois de bourse
PORTEFEUILLES_SUIVI = ("sharpe_max", "risque_12", "risque_15")


def ecart_suivi(px: pd.DataFrame, poids: dict, d, h: int, indice: str = mh.INDICE,
                jours: int = pf.JOURS_ESTIMATION) -> dict | None:
    """Portefeuille acheté à la clôture de d et gardé tel quel h séances : rentabilité réelle contre l'attendu vu l'indice.
    attendu = β_p r_indice (taux sans risque pris à 0 au laboratoire) ; zone ± Z σ_propre √t ; β_p, σ_p et σ_indice sur les
    3 ans précédant d (rentabilités quotidiennes du portefeuille de la date). Comme l'appli (§ 4.44)."""
    d = pd.Timestamp(d)
    if indice not in px or d not in px.index:
        return None
    i = px.index.get_loc(d)
    if i < jours or i + h >= len(px):
        return None
    w = pd.Series(poids, dtype=float)
    w = w[w.index.intersection(px.columns)]
    if w.sum() <= 0:
        return None
    w = w / w.sum()
    cols = list(w.index)
    passe = px.iloc[i - jours:i + 1][cols + [indice]].ffill(limit=5).pct_change().iloc[1:]
    rp = passe[cols].fillna(0.0).values @ w.values
    rm = passe[indice].fillna(0.0).values
    var_m = float(np.var(rm, ddof=1))
    if var_m <= 0:
        return None
    beta = float(np.cov(rp, rm, ddof=1)[0, 1] / var_m)
    propre = float(np.sqrt(max(float(np.var(rp, ddof=1)) - beta ** 2 * var_m, 0.0) * pf.JOURS))
    futur = px.iloc[i:i + h + 1][cols + [indice]].ffill()
    croissance = futur.iloc[-1] / futur.iloc[0]
    r_p = float((croissance[cols].fillna(1.0) * w).sum() - 1)
    r_m = float(croissance[indice] - 1)
    attendu = beta * r_m
    demi = Z_SUIVI * propre * np.sqrt(h / pf.JOURS)
    return {"r_p": r_p, "r_m": r_m, "beta": beta, "attendu": attendu, "demi_zone": float(demi),
            "position": 0 if abs(r_p - attendu) <= demi else (1 if r_p > attendu else -1)}


def couverture_suivi(res: pd.DataFrame, px: pd.DataFrame, variante: str = "hybride", base: str = "sp500",
                     portefeuilles=PORTEFEUILLES_SUIVI, horizons=HORIZONS_SUIVI, indice: str = mh.INDICE) -> dict:
    """Part des dates où l'écart réel tombe dans la zone habituelle (attendu : 90 %), par portefeuille et par horizon,
    au-dessus et en dessous, demi-largeur médiane de la zone ; moyennes des portefeuilles par horizon (§ 4.44)."""
    g = res[(res["variante"] == variante) & (res["base"] == base) & res["portefeuille"].isin(portefeuilles)]
    g = g.dropna(subset=["poids"]) if "poids" in g else g.iloc[0:0]
    parts, dessus, dessous, n, demi = {}, {}, {}, {}, {}
    for nom in portefeuilles:
        lignes = g[g["portefeuille"] == nom]
        parts[nom], dessus[nom], dessous[nom], n[nom], demi[nom] = {}, {}, {}, {}, {}
        for h in horizons:
            e = [x for d, p in zip(lignes["date"], lignes["poids"]) if (x := ecart_suivi(px, p, d, h, indice))]
            k = str(h)
            pos = np.array([x["position"] for x in e])
            n[nom][k] = len(e)
            parts[nom][k] = float(np.mean(pos == 0)) if len(e) else None
            dessus[nom][k] = float(np.mean(pos == 1)) if len(e) else None
            dessous[nom][k] = float(np.mean(pos == -1)) if len(e) else None
            demi[nom][k] = float(np.median([x["demi_zone"] for x in e])) if e else None
    moyennes = {}
    for h in horizons:
        v = [parts[nom][str(h)] for nom in portefeuilles if parts[nom][str(h)] is not None]
        moyennes[str(h)] = float(np.mean(v)) if v else None
    return {"parts": parts, "au_dessus": dessus, "en_dessous": dessous, "n": n, "demi_zone_mediane": demi,
            "moyennes": moyennes, "z": Z_SUIVI, "variante": variante}


def points_en_euros(pts: list[dict], ret_usd: pd.DataFrame, f: pd.Series, d) -> list[dict] | None:
    """Risque prévu vu d'euros de chaque point de la frontière (METHODE § 4.43) : σ²_$ + 2 Σ w_i c_i + σ_f², avec σ_f et
    c_i mesurés sur les 3 ans précédant la révision d. None si le change manque sur plus de 10 % de ces jours."""
    passe = ret_usd[ret_usd.index <= d].iloc[-pf.JOURS_ESTIMATION:]
    ff = f.reindex(passe.index)
    ok = ff.notna()
    if len(passe) < 250 or ok.mean() < 0.9:
        return None
    X, ff = passe[ok].fillna(0.0), ff[ok]
    var_f = float(ff.var() * 252)
    cols = sorted({c for pt in pts for c in pt["poids"]} & set(X.columns))
    c = (X[cols] - X[cols].mean()).mul(ff - ff.mean(), axis=0).sum() / max(len(ff) - 1, 1) * 252
    out = []
    for pt in pts:
        w = pd.Series(pt["poids"]).reindex(cols).fillna(0.0)
        v2 = pt["volatilite"] ** 2 + 2 * float(w @ c) + var_f
        out.append({**pt, "volatilite": float(np.sqrt(max(v2, 1e-12)))})
    return out


def marge_change(res: pd.DataFrame, px: pd.DataFrame, v: pd.Series, limite: float, variante: str = "hybride",
                 base: str = "sp500", revision_mois: int = 6, prevision: str = "usd", apprentissage: str = "usd",
                 evaluation: str = "eur", q: float = 0.70, min_hist: int = 4) -> dict:
    """Marge de « Je limite le risque » quand le risque réel est mesuré en euros (METHODE § 4.43), même règle que
    marge_walk_forward (§ 4.9, règle 3). px : cours ajustés en dollars ; v : valeur d'un dollar en euros aux dates de px.
    prevision : risque prévu en dollars ou vu d'euros ; apprentissage : risque réel qui apprend la marge ;
    evaluation : risque réel comparé à la limite. (usd, usd, usd) redonne marge_walk_forward."""
    fr = res.attrs.get("frontieres", {})
    dates = sorted(d for (d, b, var) in fr if b == base and var == variante)
    revs = dates_revision(dates, revision_mois)
    v = v.reindex(px.index)
    ret = {"usd": px.pct_change(), "eur": px.mul(v, axis=0).pct_change()}
    f = v.pct_change()
    rapports, avec, ms, n_sans_change = [], [], [], 0
    for k, d in enumerate(revs):
        fin = revs[k + 1] if k + 1 < len(revs) else None
        cand, pts = fr[(d, base, variante)]
        if prevision == "eur":
            pts = points_en_euros(pts, ret["usd"], f, d)
            if pts is None:
                n_sans_change += 1
                continue
        m = 1.0 / float(np.quantile(rapports, q)) if len(rapports) >= min_hist else 1.0
        m = float(np.clip(m, 0.5, 1.5))

        def periode(dev):
            r = ret[dev]
            return r[(r.index > d) & ((r.index <= fin) if fin is not None else True)]

        if len(periode("usd")) < 60:
            continue

        def reel(pt, dev):
            p = periode(dev)
            w = pd.Series(pt["poids"])
            cols = w.index.intersection(p.columns)
            return float((p[cols].fillna(0.0) @ w[cols]).std() * np.sqrt(252))
        pt_m, pt_0 = _choisir(pts, limite * m), _choisir(pts, limite)
        if len(rapports) >= min_hist:
            avec.append(reel(pt_m, evaluation) <= limite)
            ms.append(m)
        rapports.append(reel(pt_0, apprentissage) / pt_0["volatilite"] if pt_0["volatilite"] > 0 else 1.0)
    m_actuelle = float(np.clip(1.0 / np.quantile(rapports, q), 0.5, 1.5)) if len(rapports) >= min_hist else 1.0
    return {"limite": limite, "prevision": prevision, "apprentissage": apprentissage, "evaluation": evaluation,
            "part_respectee_avec_marge": float(np.mean(avec)) if avec else None, "n_semestres": len(avec),
            "marge_actuelle": m_actuelle, "marge_moyenne": float(np.mean(ms)) if ms else None,
            "rapport_reel_prevu_median": float(np.median(rapports)) if rapports else None,
            "revisions_sans_change": n_sans_change}


def couverture_fourchette(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str = "sharpe_max", variante: str = "ia",
                          base: str = "sp500", z: float = 1.6449) -> dict:
    """La fourchette à 1 an de l'appli (log-normale, 5 % / 95 %) contient-elle bien 90 % des résultats ?
    Pour chaque date : portefeuille gardé 1 an, comparé aux bornes calculées avec le risque prévu et la
    rentabilité de long terme (hypothèse CAPM)."""
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]) if "poids" in g else g.iloc[0:0]
    bas = haut = n = 0
    for _, l in g.iterrows():
        d = pd.Timestamp(l["date"])
        i = px.index.searchsorted(d, side="right")
        if i + 252 > len(px):
            continue
        fen = px.iloc[i - 1:i + 252]
        syms = [s for s in l["poids"] if s in fen.columns]
        if not syms:
            continue
        w = np.array([l["poids"][s] for s in syms])
        r1 = float(((fen[syms].iloc[-1] / fen[syms].iloc[0]).fillna(1).values @ w) / w.sum() - 1)
        sig, mu = l["vol_prevue"], l.get("rendement_attendu", 0.08)
        m = np.log1p(mu) - sig ** 2 / 2
        q05, q95 = np.expm1(m - z * sig), np.expm1(m + z * sig)
        bas += r1 < q05
        haut += r1 > q95
        n += 1
    return {"n": n, "part_sous_mauvais_cas": bas / n if n else None, "part_au_dessus_bon_cas": haut / n if n else None,
            "attendu": 0.05}


def comparer_bases(res: pd.DataFrame, nom_pf: str = "sharpe_max", variante: str = "hist_3a") -> dict:
    """Base large (sp500) contre ancienne base (momentum40), mêmes mois : rendement, risque,
    rendement / risque, perte maximale, poids du premier secteur, et l'indice en repère.
    t : écart mensuel de rendement ajusté du risque (rendement / volatilité réelle), apparié."""
    def serie(base, pf_, var):
        g = res[(res["base"] == base) & (res["portefeuille"] == pf_) & (res["variante"] == var)]
        return g.drop_duplicates("date").set_index("date")

    def bilan(g):
        r = g["rendement"]
        courbe = (1 + r).cumprod()
        an = float(courbe.iloc[-1] ** (12 / len(r)) - 1)
        vol = float(r.std() * np.sqrt(12))
        return {"rendement_annuel": an, "volatilite": vol, "rendement_risque": an / vol if vol > 0 else None,
                "perte_max": float((courbe / courbe.cummax() - 1).min()),
                "poids_secteur_max": float(g["poids_secteur_max"].mean()) if g["poids_secteur_max"].notna().any() else None,
                "n_mois": int(len(r))}
    large, ancien = serie("sp500", nom_pf, variante), serie("momentum40", nom_pf, variante)
    communs = large.index.intersection(ancien.index)
    out = {"sp500": bilan(large.loc[communs]), "momentum40": bilan(ancien.loc[communs])}
    idx = serie("sp500", "indice", "indice")
    if not idx.empty:
        out["indice"] = bilan(idx.loc[idx.index.intersection(communs)])
    # Écart mensuel de rendement (large − ancien), apparié sur les mêmes mois
    d = (large.loc[communs, "rendement"] - ancien.loc[communs, "rendement"]).dropna()
    out["ecart"] = {"rendement_mensuel": float(d.mean()),
                    "t": float(d.mean() / d.std() * np.sqrt(len(d))) if d.std() > 0 else 0.0,
                    "part_mois_meilleurs": float((d > 0).mean())}
    return out


def resume(res: pd.DataFrame) -> dict:
    """Moyennes par variante et comparaisons appariées (mêmes mois) de l'IA contre les deux autres."""
    out = {}
    for nom_pf, g in res[res["portefeuille"] != "indice"].drop(columns=["poids"], errors="ignore").groupby("portefeuille"):
        tab = g.pivot_table(index="date", columns="variante", values="vol_reelle")
        prev = g.pivot_table(index="date", columns="variante", values="vol_prevue")
        rend = g.pivot_table(index="date", columns="variante", values="rendement")
        bloc = {"n_mois": int(len(tab)), "variantes": {}}
        for v in VARIANTES:
            if v not in tab:
                continue
            erreur = (prev[v] - tab[v]).abs() / tab[v]
            bloc["variantes"][v] = {
                "vol_reelle": float(tab[v].mean()), "vol_prevue": float(prev[v].mean()),
                "erreur_prevision": float(erreur.mean()),
                "rendement_annuel": float((1 + rend[v]).prod() ** (12 / max(1, len(rend))) - 1),
            }
        for ref in ["hist_3a", "naif_3m"]:
            if ref in tab and "ia" in tab:
                d = (tab["ia"] - tab[ref]).dropna()
                bloc[f"ia_vs_{ref}"] = {
                    "ecart_vol": float(d.mean()),
                    "t": float(d.mean() / d.std() * np.sqrt(len(d))) if d.std() > 0 else 0.0,
                    "part_mois_moins_risque": float((d < 0).mean()),
                }
        out[nom_pf] = bloc
    return out
