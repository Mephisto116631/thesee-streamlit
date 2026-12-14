"""Examen du § 4.43 : la limite de risque prévue en dollars tient-elle en euros ? (fonctions du laboratoire)"""
import numpy as np
import pandas as pd

from labo import backtest_risque as bt
from labo import experiences as xp
from thesee import portefeuille as pf


def _frontieres(n_titres=6, annees=10, seed=3):
    """Cours en dollars et frontières mensuelles simples : points de risque croissant, poids sur des titres de volatilité connue."""
    rng = np.random.default_rng(seed)
    jours = pd.bdate_range("2010-01-04", periods=252 * annees)
    vols = np.linspace(0.08, 0.40, n_titres)
    syms = [f"T{i}" for i in range(n_titres)]
    r = rng.normal(0.0003, 1, (len(jours), n_titres)) * vols / np.sqrt(252)
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=jours, columns=syms)
    res = pd.DataFrame({"date": jours[::21]})
    fr = {}
    for d in jours[pf.JOURS_ESTIMATION::21]:
        pts = [{"poids": {s: 1.0}, "volatilite": float(v), "rendement": float(v), "sharpe": 1.0} for s, v in zip(syms, vols)]
        fr[(d, "sp500", "hybride")] = (syms, pts)
    res.attrs["frontieres"] = fr
    return px, res


def test_sans_variation_du_change_les_quatre_variantes_sont_identiques():
    px, res = _frontieres()
    v = pd.Series(0.9, index=px.index)                     # dollar figé à 0,90 € : le change n'ajoute rien
    ref = bt.marge_walk_forward(res, px, 0.15, "hybride", min_hist=2)
    for p, a, e in xp.VARIANTES_CHANGE.values():
        m = bt.marge_change(res, px, v, 0.15, "hybride", prevision=p, apprentissage=a, evaluation=e, min_hist=2)
        assert m["part_respectee_avec_marge"] == ref["part_respectee_avec_marge"]
        assert abs(m["marge_actuelle"] - ref["marge_actuelle"]) < 1e-12 and m["n_semestres"] == ref["n_semestres"]


def test_change_agite_le_risque_en_euros_monte():
    px, res = _frontieres()
    rng = np.random.default_rng(9)
    v = pd.Series(0.9 * np.cumprod(1 + rng.normal(0, 0.012, len(px))), index=px.index)   # change très agité (≈ 19 %/an)
    a = bt.marge_change(res, px, v, 0.15, "hybride", prevision="usd", apprentissage="usd", evaluation="eur", min_hist=2)
    c = bt.marge_change(res, px, v, 0.15, "hybride", prevision="eur", apprentissage="eur", evaluation="eur", min_hist=2)
    ref = bt.marge_walk_forward(res, px, 0.15, "hybride", min_hist=2)
    assert a["part_respectee_avec_marge"] <= ref["part_respectee_avec_marge"]   # la limite en dollars tient moins en euros
    assert c["part_respectee_avec_marge"] >= a["part_respectee_avec_marge"]     # prévoir en euros corrige


def test_points_en_euros_ajoute_le_change():
    px, res = _frontieres()
    (d, _, _), (cand, pts) = next(iter(res.attrs["frontieres"].items()))
    f = pd.Series(np.random.default_rng(1).normal(0, 0.006, len(px)), index=px.index)
    eur = bt.points_en_euros(pts, px.pct_change(), f, d)
    assert all(e["volatilite"] > 0 for e in eur) and len(eur) == len(pts)
    assert bt.points_en_euros(pts, px.pct_change(), f.where(f.index > d), d) is None       # pas de change avant d


def test_regles_de_decision():
    def parts(a, b, c):
        return {src: {lim: {"A": a, "B": b, "C": c} for lim in ("10", "15", "20")} for src in ("hist_3a", "hybride")}
    assert xp.decision_change(parts(0.8, 0.6, 0.6))["regle"] == "R1"
    assert xp.decision_change(parts(0.6, 0.75, 0.8))["regle"] == "R2"
    assert xp.decision_change(parts(0.6, 0.85, 0.75))["regle"] == "R3"      # C tient mais fait moins bien que B
    assert xp.decision_change(parts(0.6, 0.6, 0.6))["regle"] == "R4"
    p = parts(0.8, 0.6, 0.6)
    p["hybride"]["20"]["A"] = 0.69                                           # un seul cas sous 70 % : R1 n'est plus vraie
    assert xp.decision_change(p)["regle"] == "R4"


def test_constats_sp500_en_euros():
    jours = pd.bdate_range("2019-06-03", "2021-06-30")
    spy = pd.Series(np.linspace(100, 130, len(jours)), index=jours)
    i_s, i_c = jours.get_loc(pd.Timestamp("2020-02-19")), jours.get_loc(pd.Timestamp("2020-03-23"))
    spy.iloc[i_s:i_c + 1] = np.linspace(spy.iloc[i_s], spy.iloc[i_s] * 0.66, i_c - i_s + 1)
    raw = pd.DataFrame({"symbol": "SPY", "date": jours, "close": spy.values})
    eurusd = pd.Series(1.10, index=jours)
    eurusd[(jours >= "2020-02-20")] = 1.10 / 1.05                           # le dollar prend 5 % pendant la crise
    c = xp.constats_change(raw, pf.dollar_en_euros(eurusd), debut="2019-06-03")
    covid = [x for x in c["crises"] if x["nom"].startswith("2020")][0]
    assert abs(covid["dollar_en_euros"] - 0.05) < 1e-9
    assert abs(covid["eur"] - ((1 + covid["usd"]) * 1.05 - 1)) < 1e-9 and covid["eur"] > covid["usd"]
    assert c["vol_eur"] > 0 and -1 <= c["correlation_quotidienne"] <= 1
