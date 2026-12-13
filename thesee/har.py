# har.py
# ==============================================================================
# MODÈLE HAR DE VOLATILITÉ (Corsi, 2009) ET SA PRÉPARATION — code de PRODUCTION
#
# Sorti de labo/examen_risque.py (revue de décembre 2026, § D1) : la publication (modele_risque) n'importe plus le
# laboratoire. Le laboratoire réimporte ces fonctions telles quelles (`from thesee.har import ...` dans labo/examen_risque),
# si bien que production et laboratoire calculent toujours avec le même code (fidélité, docs/METHODE.md § 4.20).
#   - entrées HAR (variances réalisées 1, 5, 22, 63 jours), ajustement et prévision ;
#   - HAR-X : bêta brut et variance « marché » tirée du VIX (§ 4.13) ;
#   - préparation de l'échantillon (date, titre) et nettoyage des données (§ 4.17) ;
#   - perte QLIKE (Patton, 2011).
# ==============================================================================
import numpy as np
import pandas as pd

from thesee import modele_horizon as mh
from thesee import modele_risque as mr

H = mh.HORIZONS["6m"]          # 126 jours de bourse
LAMBDA_EWMA = 0.94             # RiskMetrics (J.P. Morgan, 1996)
COUVERTURE_MIN = 0.8        # § 4.22 : part minimale de séances cotées sur les 252 précédentes (symboles réattribués)
COLS_HAR = ["v1", "v5", "v22", "v63"]
H_MOIS = 22
SEUIL_COUVERTURE = 0.075                 # 1,5 × 5 % (règle 5 de la PR #27)
COURS_MIN_NETTOYAGE = 5.0            # § 4.17, étape 1
SAUT_MAX_NETTOYAGE = 0.50            # |rendement quotidien| > 50 % entre t − 63 et t + h : donnée retirée


def ewma(ret: pd.DataFrame, lam: float = LAMBDA_EWMA) -> pd.DataFrame:
    """Volatilité EWMA : variance = λ·variance d'hier + (1 − λ)·rendement²."""
    return np.sqrt(ret.pow(2).ewm(alpha=1 - lam, adjust=False, min_periods=63).mean() * 252)


def har_entrees(ret: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Variances réalisées sur 1 jour, 5 jours et 22 jours (modèle HAR de Corsi, 2009)."""
    r2 = ret.pow(2)
    return {"v1": r2, "v5": r2.rolling(5).mean(), "v22": r2.rolling(22).mean(), "v63": r2.rolling(63).mean()}


def har_ajuster(train: pd.DataFrame) -> np.ndarray:
    """Régression (moindres carrés) de la variance future sur v1, v5, v22, v63 : sur le passé seulement."""
    X = np.column_stack([np.ones(len(train))] + [train[c].values for c in ["v1", "v5", "v22", "v63"]])
    y = train["brut"].values ** 2 / 252
    ok = np.isfinite(X).all(axis=1) & np.isfinite(y)
    coef, *_ = np.linalg.lstsq(X[ok], y[ok], rcond=None)
    return coef


def har_prevoir(df: pd.DataFrame, coef: np.ndarray) -> np.ndarray:
    X = np.column_stack([np.ones(len(df))] + [df[c].values for c in ["v1", "v5", "v22", "v63"]])
    v = X @ coef
    plancher = df["v63"].values * 0.25                  # garde-fou : jamais de variance négative
    return np.sqrt(np.maximum(v, plancher) * 252)


def qlike(prevu: np.ndarray, reel: np.ndarray) -> np.ndarray:
    """Perte QLIKE sur les variances : r/p − log(r/p) − 1 (0 si parfait ; robuste aux erreurs
    de mesure de la volatilité réalisée, Patton 2011)."""
    p, r = np.asarray(prevu, float) ** 2, np.asarray(reel, float) ** 2
    q = r / p
    return q - np.log(q) - 1


def couverture_cours(market_raw: pd.DataFrame, symboles) -> pd.DataFrame:
    """Part des 252 séances précédentes où le titre a un cours (sans comblement des trous)."""
    m = market_raw[market_raw["symbol"].isin(set(symboles))]
    present = m.pivot_table(index="date", columns="symbol", values="close").notna()
    return present.rolling(252, min_periods=1).mean()


def preparer(market_raw: pd.DataFrame, symboles: list[str], composition: pd.DataFrame | None,
             secteurs: dict | None = None, h: int = H, couverture_min: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Échantillon (date, titre) : facteurs (rangs), cible (rang `y` et niveau réalisé `brut`),
    entrées HAR et références de niveau. Retourne (data, rendements quotidiens).
    `couverture_min` (§ 4.22) : écarte les (date, titre) cotés moins souvent que cela sur les 252 séances précédentes."""
    px, X = mh.caracteristiques(market_raw, symboles)
    if couverture_min is not None:
        cov = couverture_cours(market_raw, symboles).reindex(pd.DatetimeIndex(X["date"].unique())).stack(future_stack=True)
        cov.index.names = ["date", "symbol"]
        X = X.merge(cov.rename("couverture").reset_index(), on=["date", "symbol"], how="left")
        X = X[X["couverture"].fillna(0) >= couverture_min].drop(columns="couverture")
    Y = mr.cible_risque(px, pd.DatetimeIndex(X["date"].unique()), h, "volatilite")
    data = X.merge(Y, on=["date", "symbol"]).dropna(subset=mh.FEATURES + ["y"])
    if composition is not None:
        filtre = mh.membres_a_date(data, composition)
        if not filtre.empty:
            data = filtre
    ret = px.pct_change()
    dates = pd.DatetimeIndex(data["date"].unique())
    niveaux = {"lvl_vol_3m": ret.rolling(63).std() * np.sqrt(252), "lvl_ewma": ewma(ret)}
    niveaux.update({k: v for k, v in har_entrees(ret).items()})
    for nom, tab in niveaux.items():
        s = tab.reindex(dates).stack(future_stack=True).rename(nom)
        s.index.names = ["date", "symbol"]
        data = data.merge(s.reset_index(), on=["date", "symbol"], how="left")
    if secteurs:
        data["secteur"] = data["symbol"].map(secteurs).fillna("?")
    return data.dropna(subset=["lvl_vol_3m", "brut"]).reset_index(drop=True), ret


def beta_brut(ret: pd.DataFrame, rm: pd.Series | None = None) -> pd.DataFrame:
    """Bêta sur 1 an (252 jours) de chaque titre contre le marché, valeurs brutes (pas des rangs), passé seulement."""
    marche: pd.Series = ret[mh.indice()] if rm is None else rm
    return ret.rolling(252).cov(marche).div(marche.rolling(252).var(), axis=0)


def beta_depuis_cours(market_raw: pd.DataFrame, symboles: list[str]) -> pd.DataFrame:
    """Bêta brut sur 1 an à partir des cours bruts (les rendements de `preparer` n'ont pas l'indice)."""
    m = market_raw[market_raw["symbol"].isin(set(symboles) | {mh.indice()})]
    px = m.pivot_table(index="date", columns="symbol", values="close").sort_index().ffill(limit=5)
    return beta_brut(px.pct_change()).drop(columns=[mh.indice()])


def ajouter_x_vix(data: pd.DataFrame, beta: pd.DataFrame, vix: pd.Series, decalage: int = 0) -> pd.DataFrame:
    """Ajoute `x = β̂² × (VIX/100)² / 252` (variance quotidienne « marché » anticipée par les options).
    `decalage` > 0 : VIX de `decalage` jours de bourse plus tôt (placebo, règle 3). Clôture du jour de la prévision."""
    v = vix.dropna().sort_index()
    v = v.shift(decalage) if decalage else v
    dates = pd.DatetimeIndex(np.sort(data["date"].unique()))
    v = v.reindex(v.index.union(dates)).ffill(limit=5).reindex(dates)
    b = beta.reindex(dates).stack(future_stack=True).rename("beta_brut")
    b.index.names = ["date", "symbol"]
    out = data.drop(columns=["beta_brut", "vix_j", "x_vix"], errors="ignore").merge(b.reset_index(), on=["date", "symbol"], how="left")
    out["vix_j"] = out["date"].map(v)
    out["x_vix"] = out["beta_brut"] ** 2 * (out["vix_j"] / 100) ** 2 / 252
    return out


def _mco(train: pd.DataFrame, cols: list[str]) -> np.ndarray:
    X = np.column_stack([np.ones(len(train))] + [train[c].values for c in cols])
    coef, *_ = np.linalg.lstsq(X, train["brut"].values ** 2 / 252, rcond=None)
    return coef


def _prevoir(df: pd.DataFrame, cols: list[str], coef: np.ndarray) -> np.ndarray:
    X = np.column_stack([np.ones(len(df))] + [df[c].values for c in cols])
    return np.sqrt(np.maximum(X @ coef, df["v63"].values * 0.25) * 252)      # même garde-fou que har_prevoir


def nettoyer(data: pd.DataFrame, market_raw: pd.DataFrame, h: int = H_MOIS) -> tuple[pd.DataFrame, float]:
    """§ 4.17, étape 1 : retire (titre, date) si cours < 5 $ à la date, ou si un rendement quotidien dépasse ±50 %
    entre t − 63 et t + h séances. Règle de qualité des données, fixée avant l'essai. Retourne (données, part retirée)."""
    px = market_raw.pivot_table(index="date", columns="symbol", values="close").sort_index().ffill(limit=5)
    a = px.pct_change().abs()
    passe = a.rolling(64, min_periods=1).max()                                   # t − 63 à t
    futur = a[::-1].rolling(h, min_periods=1).max()[::-1].shift(-1)              # t + 1 à t + h
    mauvais = (px < COURS_MIN_NETTOYAGE) | (passe > SAUT_MAX_NETTOYAGE) | (futur > SAUT_MAX_NETTOYAGE)
    m = mauvais.stack(future_stack=True).rename("_mauvais")
    m.index.names = ["date", "symbol"]
    d = data.merge(m.reset_index(), on=["date", "symbol"], how="left")
    retire = d["_mauvais"].fillna(False).astype(bool)
    return d[~retire].drop(columns="_mauvais").reset_index(drop=True), float(retire.mean()) if len(d) else 0.0
