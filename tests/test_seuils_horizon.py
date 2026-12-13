"""Seuils par horizon (docs/METHODE.md § 4.59) : achats au hasard, temps sous le prix d'achat, seuil tenu, règle."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt


def _marche(n_titres=40, graine=5, debut="2005-01-03", fin="2021-12-31"):
    dates = pd.bdate_range(debut, fin)
    rng = np.random.default_rng(graine)
    vols = np.linspace(0.12, 0.50, n_titres) / np.sqrt(252)
    r = rng.normal(0.0003, 1.0, (len(dates), n_titres)) * vols
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=[f"T{i}" for i in range(n_titres)])
    px["SPY"] = px.mean(axis=1)
    compo = pd.DataFrame({"symbol": [f"T{i}" for i in range(n_titres)], "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    return px, compo


def test_classe_risque():
    assert bt.classe_risque(0.15) == "calme" and bt.classe_risque(0.2) == "moyenne"
    assert bt.classe_risque(0.35) == "agitee" and bt.classe_risque(float("nan")) is None


def test_series_sous():
    B = np.array([[True, True, False, True, True, True], [False] * 6])
    assert bt._series_sous(B).tolist() == [[1, 2, 0, 1, 2, 3], [0] * 6]


def test_preparer_membres_et_une_ligne_par_societe():
    dates = pd.bdate_range("2020-01-01", periods=10)
    px = pd.DataFrame(100.0, index=dates, columns=["GOOG", "GOOGL", "A", "SPY"])
    compo = pd.DataFrame({"symbol": ["GOOG", "GOOGL", "A"], "debut": [dates[0], dates[5], dates[2]],
                          "fin": [pd.NaT, pd.NaT, dates[4]]})
    p = bt.preparer_achats(px, compo)
    assert p["cols"] == ["GOOG", "GOOGL", "A"]
    m = p["membre"]
    assert m[:5, 0].all() and not m[5:, 0].any()          # GOOG cède la place quand GOOGL entre
    assert m[2:4, 2].all() and not m[4, 2] and not m[1, 2]  # A membre de dates[2] (inclus) à dates[4] (exclu)


def test_tirages_uniformes_et_reproductibles():
    px, compo = _marche()
    prep = bt.preparer_achats(px, compo)
    t1 = bt.tirages_achats(prep, 63, n=4000)
    t2 = bt.tirages_achats(prep, 63, n=4000)
    pd.testing.assert_frame_equal(t1, t2)
    assert len(t1) == 4000 and t1["date"].min() >= pd.Timestamp("2006-01-01")
    assert t1["jour"].max() + 63 <= len(px) - 1
    assert t1["col"].nunique() == 40                     # tous les titres tirés
    assert set(t1["classe"]) == {"calme", "moyenne", "agitee"}


def test_resume_et_carte():
    px, compo = _marche()
    prep = bt.preparer_achats(px, compo)
    tir = bt.tirages_achats(prep, 126, n=3000)
    r = bt.resumer_achats(prep, tir, 126)
    # cohérence : passer sous −10 % implique passer sous le prix d'achat, et moins longtemps
    assert (r["temps_10"] <= r["temps_0"]).all() and (r["serie_10"] <= r["temps_10"]).all()
    assert (r["temps_0"] <= 126).all()
    carte = bt.carte_temps_sous(r, 126)
    c, a = carte["calme"]["seuils"], carte["agitee"]["seuils"]
    # une action agitée franchit plus souvent −20 % qu'une calme
    assert a["20"]["part_franchit"] > c["20"]["part_franchit"]
    assert 0.3 < carte["toutes"]["seuils"]["0"]["part_franchit"] <= 1.0
    s = bt.seuils_tenus(r)
    assert s["agitee"] > s["moyenne"] > s["calme"]
    # par définition, 10 % des achats tiennent 10 séances sous leur seuil tenu
    g = r[r["classe"] == "moyenne"]
    assert (g["profondeur_tenue"] > s["moyenne"]).mean() == pytest.approx(0.10, abs=0.01)


def test_profondeur_tenue_et_regle_sur_un_chemin_connu():
    dates = pd.bdate_range("2019-01-01", "2021-12-31")
    n = len(dates)
    rng = np.random.default_rng(0)
    base = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))          # une année d'historique pour la volatilité (≈ 16 %)
    i = int(dates.searchsorted(pd.Timestamp("2020-01-02")))
    chemin = np.concatenate([np.full(5, 1.0), np.full(15, 0.85), np.linspace(0.95, 1.2, 106)])   # 126 séances après l'achat
    base[i:i + 127] = base[i] * np.concatenate([[1.0], chemin])
    base[i + 127:] = base[i + 126]
    px = pd.DataFrame({"A": base}, index=dates)
    prep = bt.preparer_achats(px, None)
    tir = pd.DataFrame({"jour": [i], "col": [0], "date": [dates[i]], "sigma": [0.16], "classe": ["calme"]})
    r = bt.resumer_achats(prep, tir, 126)
    assert r["profondeur_tenue"].iloc[0] == pytest.approx(0.15)
    assert r["temps_10"].iloc[0] == 15 and r["serie_10"].iloc[0] == 15 and r["temps_15"].iloc[0] == 0
    g = bt.regle_tenue(prep, tir, 126, {"calme": 0.10})
    # sous −10 % dès la séance 6 ; 10e séance d'affilée = séance 15, vente à la clôture de la séance 16, à 0,85
    assert bool(g["declenche"].iloc[0]) and g["stop"].iloc[0] == pytest.approx(-0.15)
    assert g["garder"].iloc[0] == pytest.approx(0.2)
    assert g["reste_titre"].iloc[0] == pytest.approx(1.2 / 0.85 - 1)
    g = bt.regle_tenue(prep, tir, 126, {"calme": 0.16})              # jamais 10 séances sous −16 %
    assert not bool(g["declenche"].iloc[0]) and g["stop"].iloc[0] == pytest.approx(0.2)


def test_melange_meme_pire():
    rng = np.random.default_rng(2)
    g = rng.normal(0.04, 0.2, 5000)
    rf = np.full(5000, 0.01)
    cible = bt._pire5(g) / 2
    a = bt.melange_meme_pire(g, rf, cible)
    assert bt._pire5(a * g + (1 - a) * rf) == pytest.approx(cible, abs=1e-6)
    assert bt.melange_meme_pire(g, rf, bt._pire5(g) - 0.1) == 1.0


def test_regle_marche_au_hasard_ne_bat_pas_le_melange():
    """Sur une marche au hasard (aucune inertie), la règle ne doit pas battre le mélange de même pire risque
    (Kaminski et Lo 2014) : l'outil ne fabrique pas de faux gain."""
    px, compo = _marche(n_titres=60, graine=11)
    prep = bt.preparer_achats(px, compo)
    tir = bt.tirages_achats(prep, 126, n=20000)
    r = bt.resumer_achats(prep, tir, 126)
    s = bt.seuils_tenus(r[r["date"] < pd.Timestamp("2016-01-01")])
    j = bt.juger_regle_tenue(bt.regle_tenue(prep, tir[tir["date"] >= pd.Timestamp("2016-01-01")], 126, s), 126)
    t = j["toutes"]
    assert 0.03 < t["part_declenche"] < 0.25
    assert t["pire_5pc"]["melange"] == pytest.approx(t["pire_5pc"]["regle"], abs=1e-6)
    assert t["t"] is None or t["t"] < 2.0


def test_decision_seuils_horizon():
    def h(ecart, p, classes=(0.01, 0.01, 0.01)):
        return {"toutes": {"ecart": ecart, "p_bilatere": p},
                **{c[0]: {"ecart": e} for c, e in zip(bt.CLASSES_RISQUE, classes)}}
    b1 = {"1m": h(-0.01, 0.5), "3m": h(0.001, 0.4), "6m": h(0.01, 0.001), "1a": h(0.01, 0.30)}
    ok = {"sharpe_max": {"S1": True, "S2": True}, "risque_15": {"S1": True, "S2": True}}
    d = bt.decision_seuils_horizon(b1, ok)
    assert d["horizons"]["6m"]["retenue"] and not d["horizons"]["1a"]["retenue"] and d["option"]
    assert not bt.decision_seuils_horizon(b1, {**ok, "risque_15": {"S1": True, "S2": False}})["option"]
    assert not bt.decision_seuils_horizon({**b1, "6m": h(0.01, 0.001, (0.01, -0.01, 0.01))}, ok)["option"]
    d = bt.decision_seuils_horizon(b1, {})
    assert not d["option"] and "repères" in d["texte"]


def test_stop_titre_tenu_dans_backtest_reel():
    dates = pd.bdate_range("2019-01-01", "2020-12-31")
    rng = np.random.default_rng(0)
    a = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(dates)))
    i = int(dates.searchsorted(pd.Timestamp("2020-02-03")))
    a[i:] = a[i - 1] * np.concatenate([np.full(30, 0.85), np.full(len(dates) - i - 30, 1.0)])
    px = pd.DataFrame({"A": a, "B": 100.0}, index=dates)
    res = pd.DataFrame([{"date": d, "variante": "hybride", "base": "sp500", "portefeuille": "sharpe_max",
                         "poids": {"A": 0.5, "B": 0.5}} for d in pd.bdate_range("2020-01-01", "2020-12-01", freq="BMS")])
    regle = {"type": "titre_tenu", "jours": 10, "seuils": {"calme": 0.10, "moyenne": 0.10, "agitee": 0.10}}
    r = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop=regle)
    assert r["ventes_stop_par_an"] * r["annees"] == pytest.approx(1.0)       # A vendu après 10 séances sous −10 %
    regle_large = {**regle, "seuils": {"calme": 0.20, "moyenne": 0.20, "agitee": 0.20}}
    r2 = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop=regle_large)
    assert r2["ventes_stop_par_an"] == 0
    court = {**regle, "jours": 40}
    assert bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop=court)["ventes_stop_par_an"] == 0


def test_examen_seuils_horizon_bout_en_bout(monkeypatch):
    import json
    from labo import experiences as ex
    from thesee import modele_horizon as mh
    from thesee.publish import _clean

    px, compo = _marche(n_titres=30)
    rows = [{"date": d, "variante": "hybride", "base": "sp500", "portefeuille": p,
             "poids": {f"T{i}": 0.1 for i in range(10)} if p == "sharpe_max" else {"T1": 0.5, "T2": 0.5}}
            for d in pd.bdate_range("2006-02-01", "2021-11-01", freq="BMS") for p in ("sharpe_max", "risque_15")]
    monkeypatch.setattr(ex.bt, "backtest", lambda *a, **k: pd.DataFrame(rows))
    monkeypatch.setattr(ex.bt.tirages_achats, "__defaults__", (3000, 0, "2006-01-01"))
    monkeypatch.setattr(mh, "cours_ajustes", lambda raw: px)
    monkeypatch.setattr(ex, "_rf_quotidien_us", lambda: (pd.Series(0.0001, index=px.index), "test"))
    ecrit = {}
    monkeypatch.setattr(ex, "_inserer", lambda cli, lot, nom, verdict, diag, **k: ecrit.update(verdict=verdict, diag=diag, **k))
    ctx = ex.Contexte(cli=None, lot="l", snap=pd.DataFrame(), secteurs={}, raw=pd.DataFrame(), compo=compo,
                      data=pd.DataFrame(), ret=pd.DataFrame())
    ex._examen_seuils_horizon(ctx, "examen_seuils_horizon")
    d = ecrit["diag"]
    assert set(d["carte"]) == set(bt.HORIZONS_SEUILS) and ecrit["n_essais"] == 5
    assert set(d["seuils_tenus"]["6m"]["appris_2006_2015"]) == {"calme", "moyenne", "agitee", "toutes"}
    assert set(d["b2"]) == {"sharpe_max", "risque_15"}
    assert set(d["decision"]["horizons"]) == set(bt.HORIZONS_SEUILS)
    json.dumps(_clean(d))
