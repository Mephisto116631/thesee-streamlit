# monte_carlo_verif.py
# ==============================================================================
# LE MONTE CARLO DE L'APPLI DIT-IL VRAI ? (docs/METHODE.md § 4.33)
# À chaque date du backtest, on simule le portefeuille comme l'appli (1 000 trajectoires) et on note où tombe le
# résultat réel parmi les trajectoires (rang entre 0 et 1). Un Monte Carlo juste met 90 % des résultats réels dans
# sa bande 5 %-95 %. Trois versions : A (actuelle), B (long historique par blocs), C (volatilité variable).
# ==============================================================================
import numpy as np
import pandas as pd

JOURS = 252
N_TRAJ = 1000
HORIZONS = {"6m": 126, "1a": 252, "3a": 756}
VERSIONS = ["A_actuelle", "B_long_blocs", "C_vol_variable"]
BLOC = 21                                   # B : blocs d'un mois de bourse
ALPHA, GAMMA, BETA = 0.03, 0.09, 0.90       # C : GJR-GARCH à paramètres fixés (persistance 0,975)
ECART_MIN_ADOPTION = 0.05                   # règle du § 4.33
BANDE_OK = (0.85, 0.95)


def _tendance(mu: float) -> float:
    """Rentabilité quotidienne équivalente à `mu` par an (comme MonteCarlo.tsx)."""
    return (1 + mu) ** (1 / JOURS) - 1


def _rendements_A(an: np.ndarray, vol: float, mu: float, jours: int, rng) -> np.ndarray:
    """A : tirage indépendant dans la dernière année, recentré et ramené au risque visé (copie de l'appli)."""
    moy, et = an.mean(), an.std()
    k = vol / np.sqrt(JOURS) / et if et > 0 else 1.0
    jours_ = _tendance(mu) + (an - moy) * k
    return jours_[rng.integers(0, len(jours_), size=(N_TRAJ, jours))]


def _rendements_B(long: np.ndarray, vol: float, mu: float, jours: int, rng) -> np.ndarray:
    """B : blocs de 21 jours consécutifs tirés dans tout l'historique, ramenés en moyenne au risque visé."""
    moy, et = long.mean(), long.std()
    k = vol / np.sqrt(JOURS) / et if et > 0 else 1.0
    jours_ = _tendance(mu) + (long - moy) * k
    n_blocs = int(np.ceil(jours / BLOC))
    debuts = rng.integers(0, max(1, len(jours_) - BLOC + 1), size=(N_TRAJ, n_blocs))
    idx = (debuts[:, :, None] + np.arange(BLOC)[None, None, :]).reshape(N_TRAJ, -1)[:, :jours]
    return jours_[np.minimum(idx, len(jours_) - 1)]


def _rendements_C(an: np.ndarray, vol: float, mu: float, jours: int, rng) -> np.ndarray:
    """C : volatilité variable (GJR-GARCH, simulation historique filtrée). Variance de long terme = risque visé² ;
    chocs standardisés tirés dans la dernière année ; une baisse fait monter la volatilité (effet de levier)."""
    z = (an - an.mean()) / (an.std() or 1.0)
    v_lt = (vol / np.sqrt(JOURS)) ** 2
    omega = v_lt * (1 - ALPHA - GAMMA / 2 - BETA)
    v = np.full(N_TRAJ, v_lt)
    tirages = z[rng.integers(0, len(z), size=(N_TRAJ, jours))]
    out = np.empty((N_TRAJ, jours))
    t = _tendance(mu)
    for j in range(jours):
        choc = np.sqrt(v) * tirages[:, j]
        out[:, j] = t + choc
        v = omega + (ALPHA + GAMMA * (choc < 0)) * choc ** 2 + BETA * v
    return out


def simuler(version: str, an: np.ndarray, long: np.ndarray, vol: float, mu: float, jours: int, graine: int = 42) -> np.ndarray:
    """Valeur relative (départ = 1) de N_TRAJ trajectoires, jour par jour : tableau (N_TRAJ, jours)."""
    rng = np.random.default_rng(graine)
    f = {"A_actuelle": lambda: _rendements_A(an, vol, mu, jours, rng),
         "B_long_blocs": lambda: _rendements_B(long, vol, mu, jours, rng),
         "C_vol_variable": lambda: _rendements_C(an, vol, mu, jours, rng)}[version]
    return np.cumprod(1 + f(), axis=1)


def rang(finals: np.ndarray, realise: float) -> float:
    """Part des trajectoires simulées sous le résultat réel (0 = pire que toutes, 1 = meilleur que toutes)."""
    return float(np.mean(finals < realise))


def couverture(rangs) -> dict:
    r = np.asarray(rangs, dtype=float)
    if not len(r):
        return {"n": 0}
    return {"n": int(len(r)), "couverture_90": float(np.mean((r >= 0.05) & (r <= 0.95))),
            "couverture_50": float(np.mean((r >= 0.25) & (r <= 0.75))),
            "sous_bande": float(np.mean(r < 0.05)), "au_dessus_bande": float(np.mean(r > 0.95)),
            "rang_moyen": float(r.mean())}


def decision(cov: dict) -> dict:
    """Règle du § 4.33 sur la couverture 90 % à 1 an (moyenne des portefeuilles). `cov` : {version: couverture_90}."""
    err = {v: abs(c - 0.90) for v, c in cov.items() if c is not None}
    a = cov.get("A_actuelle")
    if a is None:
        return {"adoptee": None, "raison": "A non mesurée"}
    if BANDE_OK[0] <= a <= BANDE_OK[1]:
        return {"adoptee": "A_actuelle", "raison": "A déjà entre 85 et 95 %"}
    cand = [v for v in ("B_long_blocs", "C_vol_variable") if v in err and err["A_actuelle"] - err[v] >= ECART_MIN_ADOPTION]
    if not cand:
        return {"adoptee": "A_actuelle", "raison": "aucune correction ne gagne 5 points",
                "signal": "trop étroite" if a < 0.90 else "trop large", "ecart_points": round((a - 0.90) * 100, 1)}
    meilleur = min(cand, key=lambda v: (round(err[v], 6), v != "B_long_blocs"))   # à écart égal, B (plus simple)
    return {"adoptee": meilleur, "raison": f"gain de {round((err['A_actuelle'] - err[meilleur]) * 100, 1)} points"}


def verifier(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str, variante: str = "hybride", base: str = "sp500",
             horizons: dict | None = None, versions: list[str] | None = None) -> dict:
    """Rangs du résultat réel dans les trajectoires simulées, pour chaque date du backtest (lignes avec `poids`)."""
    horizons = horizons or HORIZONS
    versions = versions or VERSIONS
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]).sort_values("date") if "poids" in g else g.iloc[0:0]
    ret = px.pct_change()
    hmax = max(horizons.values())
    rangs = {v: {h: [] for h in horizons} for v in versions}
    for k, l in enumerate(g.itertuples()):
        d = pd.Timestamp(l.date)
        i = ret.index.searchsorted(d, side="right")       # premier jour après la date
        w = pd.Series(l.poids)
        cols = w.index.intersection(ret.columns)
        if len(cols) == 0 or i < JOURS:
            continue
        w = w[cols] / w[cols].sum()
        passe = ret.iloc[:i][cols]
        # Portefeuille à poids fixes : les titres sans cours un jour donné sont neutres (0 %)
        r_passe = (passe.fillna(0.0) @ w)
        an = r_passe.iloc[-JOURS:].values
        couvert = passe.notna().mul(w).sum(axis=1)
        long = r_passe[couvert >= 0.9].values               # B : jours où 90 % des poids ont un cours
        futur = ret.iloc[i:i + hmax][cols].fillna(0.0) @ w
        if len(an) < JOURS or len(long) < JOURS:
            continue
        mu, vol = float(l.rendement_attendu), float(l.vol_prevue)
        valeur = np.cumprod(1 + futur.values)
        for v in versions:
            jours_sim = min(hmax, len(valeur))
            sim = simuler(v, an, long, vol, mu, jours_sim, graine=42 + k)
            for nom_h, h in horizons.items():
                if len(valeur) >= h:
                    rangs[v][nom_h].append(rang(sim[:, h - 1], valeur[h - 1]))
    out = {"portefeuille": nom_pf, "variante": variante, "versions": {}}
    for v in versions:
        out["versions"][v] = {h: {**couverture(rangs[v][h]),
                                  "periodes_independantes": round(len(rangs[v][h]) * 20 / horizons[h], 1)}
                              for h in horizons}
    out["debut"] = str(pd.Timestamp(g["date"].min()).date()) if len(g) else None
    return out
