# modele_risque.py
# ==============================================================================
# MODÈLE IA DE RISQUE : prédire quels titres seront les plus AGITÉS (volatilité)
# ou subiront la plus forte PERTE MAXIMALE sur 6 mois / 1 an.
#
# Pourquoi : le rendement est presque imprévisible, le risque beaucoup moins (un
# titre agité le reste souvent). Mais la volatilité passée prédit DÉJÀ très bien
# la volatilité future : le modèle n'a de valeur que s'il fait MIEUX que cette
# référence naïve. C'est ce gain (IC du modèle − IC de la référence) qui est testé.
#
# Même protocole honnête que modele_horizon : walk-forward avec embargo, réglage
# choisi sur le passé seulement, seuls les membres du S&P 500 à chaque date.
# ==============================================================================
from typing import Any

import numpy as np
import pandas as pd

from thesee import fondamentaux_sec as fsec
from thesee import inference as inf
from thesee import modele_horizon as mh

CIBLES_RISQUE = {
    "volatilite": "volatilité réalisée sur l'horizon (écart-type des rendements quotidiens, annualisé)",
    "perte_max": "perte maximale sur l'horizon (plus forte baisse depuis un sommet, en valeur absolue)",
}
REFERENCE = "vol_3m"         # référence naïve : la volatilité des 3 derniers mois
GAIN_MIN = 0.02              # gain d'IC minimal pour parler d'apport utile


def cible_risque(px: pd.DataFrame, dates: pd.Index, h: int, genre: str) -> pd.DataFrame:
    """Risque FUTUR (jours t+1 à t+h) pour chaque date d'échantillon : brut = plus haut = plus risqué."""
    ret = px.pct_change()
    pos = {d: i for i, d in enumerate(px.index)}
    lignes = {}
    for d in dates:
        i = pos.get(d)
        if i is None or i + h >= len(px):
            continue
        if genre == "volatilite":
            fen = ret.iloc[i + 1:i + h + 1]
            v = fen.std() * np.sqrt(252)
            v[fen.notna().sum() < h * 0.8] = np.nan
        else:
            fen = px.iloc[i:i + h + 1]
            v = -(fen / fen.cummax() - 1).min()
            v[fen.notna().sum() < h * 0.8] = np.nan
        lignes[d] = v
    brut = pd.DataFrame(lignes).T
    out = brut.stack(future_stack=True).rename("brut").to_frame()
    out.index.names = ["date", "symbol"]
    return mh._relatif(out.reset_index(), par_secteur=False)


def evaluer_risque(data: pd.DataFrame, h: int, feats: list[str] | None = None) -> dict:
    """Walk-forward : IC du modèle et IC de la référence sur les MÊMES dates, et leur écart."""
    feats = feats or mh.FEATURES
    dates = np.sort(data["date"].unique())
    if len(dates) < 60:
        return {}
    bornes = np.array_split(dates[len(dates) // 3:], mh.N_FENETRES)
    embargo = pd.Timedelta(days=int(h * 7 / 5) + 1)
    tests, fenetres = [], []
    for bloc in bornes:
        debut = pd.Timestamp(bloc[0])
        train = data[data["date"] < debut - embargo]
        test = data[data["date"].isin(bloc)].copy()
        if len(train) < 2000 or test.empty:
            continue
        config, _ = mh.choisir_config(train, h, feats)
        test["pred"] = mh._modele(config).fit(train[feats], train["y"]).predict(test[feats])
        ic_m, ic_b = mh._ic_par_date(test, "pred"), mh._ic_par_date(test, REFERENCE)
        fenetres.append({"debut": str(debut.date()), "fin": str(pd.Timestamp(bloc[-1]).date()),
                         "ic": float(ic_m.mean()), "ic_base": float(ic_b.mean()), "config": config})
        tests.append(test)
    if not tests:
        return {}
    t = pd.concat(tests)
    ic_m = mh._ic_par_date(t, "pred")
    ic_b = mh._ic_par_date(t, REFERENCE)
    gain = (ic_m - ic_b).dropna()
    r = inf.t_moyenne(gain.values, h / mh.PAS_ECHANTILLON)            # chevauchement : variance EWC (§ 4.82)
    n_eff, t_gain = r["n_effectif"], r["t"]
    return {
        "controles": mh.sens_facteurs(t, feats),
        "horizon_jours": h, "ic_moyen": float(ic_m.mean()), "ic_base": float(ic_b.mean()),
        "gain": float(gain.mean()), "t_stat": t_gain, "n_effectif": float(n_eff),
        "part_dates_gagnantes": float((gain > 0).mean()), "fenetres": fenetres,
        "debut_test": str(pd.Timestamp(t["date"].min()).date()),
    }


def entrainer_risque(market_raw: pd.DataFrame, symboles: list[str], nom: str, genre: str,
                     composition: pd.DataFrame | None = None, faits_sec: pd.DataFrame | None = None,
                     splits: pd.DataFrame | None = None, couverture_min: float | None = None) -> dict:
    """Évalue l'IA de risque. Avec `faits_sec` : ajoute les comptes publiés des entreprises
    (endettement, rentabilité, accruals, émissions…) aux facteurs de cours.
    `couverture_min` : garde-fou des symboles réattribués quand les anciens membres sont inclus (METHODE §§ 4.22, 4.29)."""
    h = mh.HORIZONS[nom]
    px, X = mh.caracteristiques(market_raw, symboles)
    if X.empty:
        return {}
    if couverture_min is not None:
        X = mh.filtrer_couverture(X, market_raw, symboles, couverture_min)
    feats = list(mh.FEATURES)
    couverture = None
    if faits_sec is not None:
        fd = fsec.caracteristiques_fondamentales(faits_sec, px, splits, pd.DatetimeIndex(X["date"].unique()))
        couverture = {f: float(fd[f].notna().mean()) for f in fsec.FEATURES_FD}
        for f in fsec.FEATURES_FD:
            fd[f] = fd.groupby("date")[f].rank(pct=True).fillna(0.5)
        fd["date"] = fd["date"].astype(X["date"].dtype)
        X = X.merge(fd, on=["date", "symbol"], how="left")
        X[fsec.FEATURES_FD] = X[fsec.FEATURES_FD].fillna(0.5)
        feats += fsec.FEATURES_FD
    Y = cible_risque(px, pd.DatetimeIndex(X["date"].unique()), h, genre)
    data = X.merge(Y, on=["date", "symbol"]).dropna(subset=mh.FEATURES + ["y"])
    if composition is not None:
        filtre = mh.membres_a_date(data, composition, False, feats)
        if not filtre.empty:
            data = filtre
    ev = evaluer_risque(data, h, feats)
    if not ev:
        return {}
    config, _ = mh.choisir_config(data, h, feats)
    m = mh._modele(config).fit(data[feats], data["y"])
    ev["config"] = config
    ev["cible"] = genre
    ev["facteurs_utilises"] = feats
    if couverture is not None:
        ev["couverture_fondamentaux"] = couverture
    ev["importance"] = sorted([{"feature": f, "label": mh.LABELS[f], "importance": float(v)}
                               for f, v in zip(feats, mh._importances(m, config))],
                              key=lambda d: -d["importance"])
    return ev


# Rangs « comme au laboratoire » (METHODE § 4.20) : définis dans modele_horizon, partagés par les deux modèles
membres_du_jour = mh.membres_du_jour
rangs_parmi_membres = mh.rangs_parmi_membres


def predire_volatilite(market_raw: pd.DataFrame, symboles: list[str], composition: pd.DataFrame | None = None,
                       nom: str = "6m", niveaux: str = "vol_3m", exclus=()) -> pd.Series:
    """Volatilité annuelle PRÉVUE pour chaque titre, au dernier jour de cours.
    Le modèle classe les titres ; le rang prédit est converti en niveau avec la distribution des niveaux du jour des
    membres du S&P 500 (volatilités 3 mois, ou HAR pour l'hybride). Mêmes entrées qu'au laboratoire (METHODE § 4.20) :
    rangs parmi les membres du jour. `exclus` (ETF) : pas de classement par l'IA, niveau de référence seul."""
    h = mh.HORIZONS[nom]
    px, X = mh.caracteristiques(market_raw, symboles, derniere_date=True)
    if X.empty:
        return pd.Series(dtype=float)
    Y = cible_risque(px, pd.DatetimeIndex(X["date"].unique()), h, "volatilite")
    data = X.merge(Y, on=["date", "symbol"]).dropna(subset=mh.FEATURES + ["y"])
    if composition is not None:
        filtre = mh.membres_a_date(data, composition)
        if not filtre.empty:
            data = filtre
    config, _ = mh.choisir_config(data, h)
    m = mh._modele(config).fit(data[mh.FEATURES], data["y"])
    derniere = X["date"].max()
    auj = X[X["date"] == derniere].set_index("symbol")
    actions = auj.index.difference(pd.Index(list(exclus)))
    membres = membres_du_jour(composition, derniere, actions)
    if len(membres) < mh.MIN_MEMBRES:           # composition absente ou trop vieille : tous les titres font foi
        membres = actions
    auj = rangs_parmi_membres(auj.loc[actions], membres, mh.FEATURES).dropna(subset=mh.FEATURES)
    pred = pd.Series(m.predict(auj[mh.FEATURES]), index=auj.index)
    # Rang de chaque titre dans la distribution des prévisions des membres (les autres titres s'y insèrent)
    ref = np.sort(pred.reindex(membres).dropna().values)
    rang = pd.Series(np.searchsorted(ref, pred.values, side="right") / max(1, len(ref)), index=pred.index).clip(0, 1)
    tous = auj.index.union(pd.Index(list(exclus)).intersection(px.columns))
    if niveaux in ("har", "har_seul"):
        lvl = niveaux_har_du_jour(px, data, tous)
        if niveaux == "har_seul":
            return lvl.dropna()
    else:
        lvl = px.pct_change().iloc[-63:].std() * np.sqrt(252)
    base = np.sort(lvl.reindex(membres).dropna().values)
    out = pd.Series(np.quantile(base, rang.values), index=rang.index) if len(base) else pd.Series(dtype=float)
    etf = lvl.reindex(pd.Index(list(exclus)).intersection(px.columns)).dropna()   # ETF : niveau de référence seul
    return pd.concat([out, etf])


def niveaux_har_du_jour(px: pd.DataFrame, data: pd.DataFrame, symboles) -> pd.Series:
    """Volatilité prévue par HAR (Corsi) à la dernière date, régression ajustée sur toutes les dates
    dont la volatilité future est déjà connue (`data` contient la cible réalisée `brut`)."""
    from thesee import har
    entrees = har.har_entrees(px.pct_change())
    lignes = []
    for nom_e, t in entrees.items():
        st = t.reindex(pd.DatetimeIndex(data["date"].unique())).stack(future_stack=True).rename(nom_e)
        st.index.names = ["date", "symbol"]
        lignes.append(st)
    hist = data[["date", "symbol", "brut"]].merge(pd.concat(lignes, axis=1).reset_index(), on=["date", "symbol"]).dropna()
    coef = har.har_ajuster(hist)
    auj = pd.DataFrame({k: t.iloc[-1] for k, t in entrees.items()}).reindex(list(symboles))
    return pd.Series(har.har_prevoir(auj, coef), index=auj.index)


# ------------------------------------------------------------------------------
# PREUVE CONTINUE : verdict du laboratoire et bilan en conditions réelles
# ------------------------------------------------------------------------------
JOURS_SUIVI = 126            # 6 mois de bourse : délai avant de pouvoir juger une prévision
# § 4.54 : verdict qui retire la prévision publiée, et nombre de semaines jugées pour atteindre MIN_PERIODES_SIGNAL
# « périodes indépendantes ». Depuis le § 4.82, n effectif = ν + 1 avec ν ≤ T/(2h) : il faut T ≥ 2 × 7 × 126/5, soit 353 semaines
VERDICT_MOINS_BON = "moins bon en conditions réelles"
SEMAINES_CONCLUSION = int(np.ceil(2 * (mh.MIN_PERIODES_SIGNAL - 1) * JOURS_SUIVI / 5))
NOM_LABO = "risque_volatilite"


def verdict_labo(lignes: list[dict], nom: str = NOM_LABO) -> dict:
    """Dernier verdict du laboratoire pour l'IA de volatilité à 6 mois (le plus récent fait foi).
    `lignes` : lignes de la table `experiences` ; `nom` : « risque_volatilite » ou « risque_volatilite_eu » (§ 4.49).
    Sans essai : non probant (prudence)."""
    l6 = [r for r in lignes or [] if r.get("nom") == nom and r.get("horizon") == "6m"]
    if not l6:
        return {"probant": False, "verdict": "jamais testé"}
    r = max(l6, key=lambda r: str(r.get("cree_le") or ""))
    d = r.get("diagnostics") or {}
    return {"probant": r.get("verdict") == "probant", "verdict": r.get("verdict"),
            "t_stat": r.get("t_stat"), "seuil": r.get("seuil_t_global"), "date": r.get("cree_le"),
            "ic": d.get("ic_moyen"), "ic_base": d.get("ic_base"), "gain": d.get("gain"),
            "part_dates_gagnantes": d.get("part_dates_gagnantes")}


def bilan_reel(suivi: pd.DataFrame, px: pd.DataFrame, premiere=None, h: int = JOURS_SUIVI) -> dict:
    """Compare les prévisions ENREGISTRÉES (table suivi_volatilite : date, symbol, vol_prevue,
    vol_3m) à la volatilité RÉELLEMENT observée pendant les `h` séances suivantes.
    Aucune donnée de test n'a servi à entraîner : c'est la preuve la plus forte.
    `px` : cours de clôture (dates × symboles)."""
    out: dict[str, Any] = {"n_dates": 0}
    if premiere is None and suivi is not None and not suivi.empty:
        premiere = pd.to_datetime(suivi["date"]).min()
    if premiere is not None:
        out["premiere_prevision"] = str(pd.Timestamp(premiere).date())
        # Premier bilan possible : h séances (~6 mois) après la première prévision
        out["premier_bilan"] = str((pd.Timestamp(premiere) + pd.tseries.offsets.BDay(h)).date())
        # Première conclusion possible (§§ 4.54, 4.82) : il faut ν ≥ MIN_PERIODES_SIGNAL − 1 degrés de liberté EWC, soit
        # T/(2h) ≥ 7 : la 353e semaine jugée (h = 126 séances), h séances après son enregistrement
        sem = SEMAINES_CONCLUSION if h == JOURS_SUIVI else int(np.ceil(2 * (mh.MIN_PERIODES_SIGNAL - 1) * h / 5))
        out["conclusion_possible"] = str((pd.Timestamp(premiere) + pd.Timedelta(weeks=sem - 1)
                                          + pd.tseries.offsets.BDay(h)).date())
    if suivi is None or suivi.empty:
        return out
    s = suivi.copy()
    s["date"] = pd.to_datetime(s["date"])
    dates = np.sort(s["date"].unique())
    if px is None or px.empty:
        return out
    px = px.sort_index()
    reel = cible_risque(px, pd.DatetimeIndex([d for d in dates if d in px.index]), h, "volatilite")
    if reel.empty:
        return out
    t = s.merge(reel[["date", "symbol", "rel"]], on=["date", "symbol"]).dropna(subset=["vol_prevue", "vol_3m", "rel"])
    if t.empty:
        return out
    ic_ia = mh._ic_par_date(t, "vol_prevue")
    ic_ref = mh._ic_par_date(t, "vol_3m")
    gain = (ic_ia - ic_ref).dropna()
    if gain.empty:
        return out
    # Prévisions hebdomadaires, horizon de 6 mois : elles se chevauchent -> périodes indépendantes
    r = inf.t_moyenne(gain.values, h / 5)                              # suivi hebdomadaire ; variance EWC (§ 4.82)
    n_eff, t_gain = r["n_effectif"], r["t"]
    seuil = mh.seuil_t(n_eff, n_candidats=1)
    if n_eff < mh.MIN_PERIODES_SIGNAL:
        verdict = "pas encore assez de recul"
    elif t_gain < -seuil:
        verdict = VERDICT_MOINS_BON          # § 4.54 : retire la prévision publiée (garde_fou_reel)
    elif gain.mean() > GAIN_MIN and t_gain > seuil:
        verdict = "probant"
    else:
        verdict = "non probant"
    out.update({"n_dates": int(len(gain)), "n_effectif": n_eff, "ic_ia": float(ic_ia.mean()),
                "ic_reference": float(ic_ref.mean()), "gain": float(gain.mean()), "t_stat": t_gain,
                "seuil": seuil, "part_dates_gagnantes": float((gain > 0).mean()), "verdict": verdict,
                "derniere_date_jugee": str(pd.Timestamp(gain.index.max()).date())})
    return out


def garde_fou_reel(fiabilite: dict, bilan: dict | None) -> dict:
    """§ 4.54 : une prévision nettement moins bonne en conditions réelles n'est plus publiée, même si le laboratoire la
    confirme (le réel prime sur le passé, comme au § 4.18). Retourne la fiabilité à appliquer, sans modifier l'originale."""
    if (bilan or {}).get("verdict") != VERDICT_MOINS_BON:
        return fiabilite
    return {**fiabilite, "probant": False, "retire_par_reel": True,
            "raison": "moins bonne en conditions réelles que la volatilité des 3 derniers mois (§ 4.54)"}


# ------------------------------------------------------------------------------
# RISQUE DU MOIS À VENIR : HAR-X (HAR + VIX) à 22 séances (docs/METHODE.md §§ 4.16, 4.17)
# Publié seulement si le dernier essai « examen_harx_1m_v2 » du laboratoire est « confirmé ».
# ------------------------------------------------------------------------------
NOM_LABO_1M = "examen_harx_1m_v2"


def niveaux_harx_1m_du_jour(market_raw: pd.DataFrame, symboles: list[str], vix: pd.Series,
                            composition: pd.DataFrame | None = None) -> tuple[pd.Series, pd.Series, dict]:
    """Volatilité annuelle prévue pour les 22 prochaines séances, à la dernière date. HAR-X ajusté (moindres carrés) sur
    toutes les dates dont la volatilité future est connue, données nettoyées comme au laboratoire (§ 4.17)."""
    from thesee import har
    d = har.preparer(market_raw, symboles, composition, None, h=har.H_MOIS)[0]
    d, _ = har.nettoyer(d, market_raw)
    beta = har.beta_depuis_cours(market_raw, symboles)
    d = har.ajouter_x_vix(d, beta, vix)
    cols = har.COLS_HAR + ["x_vix"]
    d = d[np.isfinite(d[cols + ["brut"]]).all(axis=1) & (d["brut"] > 0)]
    coef = har._mco(d, cols)
    coef_har = har._mco(d, har.COLS_HAR)              # HAR seul, mêmes lignes : référence du suivi réel (§ 4.18)
    m = market_raw[market_raw["symbol"].isin(set(symboles) | {mh.indice()})]
    px = m.pivot_table(index="date", columns="symbol", values="close").sort_index().ffill(limit=5)
    entrees = har.har_entrees(px.pct_change())
    v = vix.dropna()
    v = v[v.index <= px.index[-1]]                      # VIX du jour de la dernière clôture, jamais d'un jour plus tard
    auj = pd.DataFrame({k: t.iloc[-1] for k, t in entrees.items()}).reindex(list(symboles))
    auj["x_vix"] = beta.iloc[-1].reindex(list(symboles)) ** 2 * (float(v.iloc[-1]) / 100) ** 2 / 252
    auj = auj.dropna()
    info = {"vix": float(v.iloc[-1]), "date": pd.Timestamp(px.index[-1]).date().isoformat(), "coef_vix": float(coef[-1])}
    return (pd.Series(har._prevoir(auj, cols, coef), index=auj.index),
            pd.Series(har._prevoir(auj, har.COLS_HAR, coef_har), index=auj.index), info)


# Suivi en conditions réelles du risque du mois (docs/METHODE.md § 4.18, écrit avant le code)
JOURS_MOIS = 22
MIN_DATES_REEL_MOIS = 26


def bilan_reel_mois(suivi: pd.DataFrame, px: pd.DataFrame, premiere=None) -> dict:
    """Prévisions ENREGISTRÉES (date, symbol, vol_harx, vol_har) jugées sur la volatilité réalisée des 22 séances suivantes.
    d_t = QLIKE(HAR-X) − QLIKE(HAR) par date ; règles du § 4.18."""
    from thesee import har
    from scipy import stats
    out = {"verdict": "en attente", "n_dates": 0, "min_dates": MIN_DATES_REEL_MOIS}
    if premiere is not None:
        out["premier_bilan"] = str((pd.Timestamp(premiere) + pd.tseries.offsets.BDay(JOURS_MOIS + 5 * MIN_DATES_REEL_MOIS)).date())
    if suivi is None or suivi.empty:
        return out
    s = suivi.assign(date=pd.to_datetime(suivi["date"]))
    dates = [d for d in s["date"].unique() if d in px.index]
    if not dates:
        return out
    reel = cible_risque(px, pd.DatetimeIndex(dates), JOURS_MOIS, "volatilite")[["date", "symbol", "brut"]]
    t = s.merge(reel, on=["date", "symbol"]).dropna(subset=["vol_harx", "vol_har", "brut"])
    t = t[(t["brut"] > 0) & (t["vol_harx"] > 0) & (t["vol_har"] > 0)]
    if t.empty:
        return out
    t = t.assign(q_x=har.qlike(t["vol_harx"], t["brut"]), q_h=har.qlike(t["vol_har"], t["brut"]))
    d = t.groupby("date").apply(lambda g: (g["q_x"] - g["q_h"]).mean(), include_groups=False).sort_index()
    out.update({"n_dates": int(len(d)), "n_titres": int(t["symbol"].nunique()),
                "qlike": {"harx": float(t["q_x"].mean()), "har": float(t["q_h"].mean())},
                "biais_median_harx": float((t["vol_harx"] / t["brut"]).median() - 1)})
    # Couverture du mauvais cas 5 % par titre (constat)
    pos = {dd: i for i, dd in enumerate(px.index)}
    fut = []
    for _, r in t.iterrows():
        i = pos.get(r["date"])
        if i is not None and i + JOURS_MOIS < len(px) and r["symbol"] in px.columns:
            a, b = px[r["symbol"]].iloc[i], px[r["symbol"]].iloc[i + JOURS_MOIS]
            if pd.notna(a) and pd.notna(b) and a > 0:
                fut.append((b / a - 1) < stats.t.ppf(0.05, 5) * r["vol_harx"] * np.sqrt(JOURS_MOIS / 252))
    out["couverture_mauvais_cas"] = float(np.mean(fut)) if fut else None
    if len(d) < MIN_DATES_REEL_MOIS:
        return out
    r = inf.rapport_dm(d.values, JOURS_MOIS / 5)
    out["dm"] = r
    tv = r.get("t", 0.0)
    out["verdict"] = ("HAR-X meilleur" if tv <= -2 else "HAR-X moins bon" if tv >= 2 else "pas de différence détectable")
    out["garde_fou"] = bool(tv >= 2)
    # § 4.54 : dès le premier verdict, avertissement si le mauvais cas est dépassé plus souvent que le seuil du laboratoire
    cov = out["couverture_mauvais_cas"]
    out["avertissement_couverture"] = bool(cov is not None and cov > har.SEUIL_COUVERTURE)
    return out
