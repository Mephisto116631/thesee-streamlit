"""Essai stop-loss (docs/METHODE.md § 4.58) : stops dans backtest_reel, mélange de même perte, seuil appris, décision."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt


def _cas_chute():
    """A chute de 40 % en février 2020 puis remonte ; B reste à 100. Cible 50/50, révisée en janvier et juillet."""
    dates = pd.bdate_range("2020-01-01", "2020-12-31")
    a = np.full(len(dates), 100.0)
    i0 = int((dates < pd.Timestamp("2020-02-03")).sum())
    a[i0:i0 + 20] = np.linspace(100, 60, 20)
    a[i0 + 20:] = np.linspace(60, 110, len(dates) - i0 - 20)
    px = pd.DataFrame({"A": a, "B": 100.0}, index=dates)
    res = pd.DataFrame([
        {"date": d, "variante": "hybride", "base": "sp500", "portefeuille": "sharpe_max", "poids": {"A": 0.5, "B": 0.5}}
        for d in pd.bdate_range("2020-01-01", "2020-12-01", freq="BMS")
    ])
    return px, res


def test_sans_stop_identique():
    px, res = _cas_chute()
    a = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6)
    b = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop=None, rf_jour=pd.Series(0.0001, index=px.index))
    assert a == b                                            # pas de stop : aucune liquidité, rf sans effet
    assert "ventes_stop_par_an" not in a


def test_stop_titre_vend_le_lendemain_et_garde_les_liquidites():
    px, res = _cas_chute()
    r = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "titre", "seuil": 0.2},
                         garder_serie=True)
    v = r["_valeurs"]
    assert r["ventes_stop_par_an"] * r["annees"] == pytest.approx(1.0)      # A vendu une seule fois
    # A franchit −20 % (80) au milieu de la chute : vendu à la clôture suivante, la perte s'arrête vers −10 % du portefeuille
    ref = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, garder_serie=True)
    assert r["perte_max"] > ref["perte_max"] + 0.05
    assert -0.13 < r["perte_max"] < -0.09
    # Entre la vente et juillet, plus rien ne bouge (B à 100, liquidités à 0 %)
    entre = v[(v.index > pd.Timestamp("2020-03-10")) & (v.index < pd.Timestamp("2020-06-30"))]
    assert entre.max() - entre.min() < 1e-6
    # À la révision de juillet, A est racheté : la remontée de A est de nouveau gagnée
    assert v.iloc[-1] > v.asof(pd.Timestamp("2020-07-15")) + 1
    assert 0.1 < r["part_liquidites"] < 0.4


def test_liquidites_remunerees():
    px, res = _cas_chute()
    rf = pd.Series(0.0002, index=px.index)
    r0 = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "titre", "seuil": 0.2})
    r1 = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "titre", "seuil": 0.2}, rf_jour=rf)
    assert r1["rendement_net"] > r0["rendement_net"]


def test_stop_portefeuille_vend_tout():
    px, res = _cas_chute()
    r = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "portefeuille", "seuil": 0.15},
                         garder_serie=True)
    assert r["ventes_stop_par_an"] * r["annees"] == pytest.approx(2.0)      # A et B vendus ensemble
    # Le portefeuille ne perd que 20 % au pire (moitié A à −40 %) : il franchit −15 % en fin de chute
    assert -0.20 <= r["perte_max"] < -0.14
    r2 = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "portefeuille", "seuil": 0.25})
    assert r2.get("ventes_stop_par_an", 0) == 0                            # jamais à −25 % : aucune vente


def test_stop_titre_vol_seuil_borne():
    px, res = _cas_chute()
    # Sans 120 jours d'historique à la révision : seuil de 60 %, jamais atteint
    r = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=6, stop={"type": "titre_vol", "k": 1.0})
    assert r["ventes_stop_par_an"] == 0
    # Un an de cours immobiles avant : volatilité nulle, seuil borné à 10 % -> A vendu tôt dans la chute
    avant = pd.DataFrame(100.0, index=pd.bdate_range("2019-01-01", "2019-12-31"), columns=["A", "B"])
    r = bt.backtest_reel(res, pd.concat([avant, px]), "sharpe_max", "hybride", revision_mois=6,
                         stop={"type": "titre_vol", "k": 1.0}, garder_serie=True)
    assert r["ventes_stop_par_an"] * r["annees"] == pytest.approx(1.0)
    assert -0.08 < r["perte_max"] < -0.05                                   # vendu vers −11 % sur la moitié du portefeuille


def test_stop_ignore_en_revision_mensuelle():
    px, res = _cas_chute()
    a = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=1)
    b = bt.backtest_reel(res, px, "sharpe_max", "hybride", revision_mois=1, stop={"type": "titre", "seuil": 0.2})
    assert a == b


def test_melange_meme_perte():
    dates = pd.bdate_range("2020-01-01", periods=300)
    rng = np.random.default_rng(1)
    v = pd.Series(100 * np.cumprod(1 + rng.normal(0.0003, 0.015, 300)), index=dates)
    ref = bt.mesures_valeurs(v)
    m = bt.melange_meme_perte(v, None, ref["perte_max"] / 2)
    assert m["perte_max"] == pytest.approx(ref["perte_max"] / 2, abs=1e-6)
    assert 0.3 < m["part_actions"] < 0.7
    assert bt.melange_meme_perte(v, None, ref["perte_max"] * 1.5)["part_actions"] == 1.0   # le stop perd plus : référence
    # Liquidités rémunérées : à part égale, le mélange rapporte plus
    rf = pd.Series(0.0002, index=dates)
    assert bt.mesures_valeurs(bt.melange(v, rf, 0.5))["rendement_net"] > bt.mesures_valeurs(bt.melange(v, None, 0.5))["rendement_net"]


def test_decision_stop():
    def bloc(perte_stop, rend_stop, rend_mel, perte_ref=-0.40):
        return {"stop": {"perte_max": perte_stop, "rendement_net": rend_stop}, "reference": {"perte_max": perte_ref},
                "melange": {"rendement_net": rend_mel}}

    bon = {"complet": bloc(-0.30, 0.09, 0.08), "moities": [bloc(-0.30, 0.09, 0.08), bloc(-0.25, 0.10, 0.09)]}
    d = bt.decision_stop({"r": {"sharpe_max": bon, "risque_15": bon}})
    assert d["retenues"] == ["r"]
    # S1 : 3 points de moins seulement
    faible = {**bon, "complet": bloc(-0.37, 0.09, 0.08)}
    assert not bt.decision_stop({"r": {"sharpe_max": faible, "risque_15": bon}})["retenues"]
    # S2 : fait moins bien que le mélange de même perte
    battu = {**bon, "complet": bloc(-0.30, 0.07, 0.08)}
    assert not bt.decision_stop({"r": {"sharpe_max": bon, "risque_15": battu}})["retenues"]
    # S3 : une moitié en défaut
    moitie = {**bon, "moities": [bloc(-0.30, 0.09, 0.08), bloc(-0.38, 0.10, 0.09)]}
    assert not bt.decision_stop({"r": {"sharpe_max": moitie, "risque_15": bon}})["retenues"]
    # Un portefeuille manquant : non retenue
    d = bt.decision_stop({"r": {"sharpe_max": bon}})
    assert not d["retenues"] and "aucune" in d["texte"]


def test_gain_fenetres():
    P = np.array([[1.0, 1.0, 1.0], [0.85, 0.95, 1.1], [0.70, 0.90, 0.6], [0.95, 1.2, 0.5]])
    cum = np.ones(4)
    g = bt._gain_fenetres(P, np.array([0.10, 0.20, np.inf]), cum)
    # titre 0 : −15 % le jour 1 -> vendu jour 2 à 0,70 ; titre 1 : jamais −20 % -> fin à 1,2 ; titre 2 : sans stop -> 0,5
    assert g == pytest.approx([-0.30, 0.20, -0.50])
    # touché le dernier jour : pas de lendemain, sortie au dernier cours
    assert bt._gain_fenetres(P[:3], np.array([0.35, 0.5, 0.35]), cum[:3]) == pytest.approx([-0.30, -0.10, -0.40])


def _fenetres_synthetiques():
    """Titres « chuteurs » (une chute brutale qui continue) et « rebondisseurs » (une chute qui revient), par fenêtre."""
    dates = pd.bdate_range("2006-01-02", "2021-12-31")
    rng = np.random.default_rng(3)
    cols = {}
    for i in range(30):
        r = rng.normal(0.0003, 0.012, len(dates))
        cols[f"T{i}"] = 100 * np.cumprod(1 + r)
    px = pd.DataFrame(cols, index=dates)
    px["SPY"] = px.mean(axis=1)
    compo = pd.DataFrame({"symbol": list(cols), "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    return px, compo


def test_fenetres_et_seuils_appris():
    px, compo = _fenetres_synthetiques()
    fen = bt.fenetres_stop(px, compo)
    assert not fen.empty and "SPY" not in set(fen["symbol"])
    assert {"aucun", "s10", "s50", "k0.5", "k3"} <= set(fen.columns)
    assert fen["date"].nunique() == 31                       # janv. 2006 -> janv. 2021 : 31 fenêtres complètes
    a = bt.seuils_par_titre(fen)
    assert a["n_fenetres"] == {"apprentissage": 20, "verification": 11}
    assert set(a["verification"]) == {"aucun", "commun", "k_volatilite", "par_titre"}
    assert a["n_titres_par_titre"] == 30
    # Marche au hasard : apprendre un seuil par titre ne fait pas mieux hors échantillon que le seuil commun (pas de signal)
    e = a["ecarts_verification"]["par_titre_moins_commun"]
    assert abs(e["t"]) < 3
    # En échantillon, le seuil par titre paraît toujours meilleur (c'est le sur-apprentissage à démasquer)
    assert a["apprentissage"]["par_titre"]["gain_moyen"] >= a["apprentissage"]["commun"]["gain_moyen"]


def test_examen_stop_loss_bout_en_bout(monkeypatch):
    """L'examen complet sur des données synthétiques : toutes les règles, les deux portefeuilles, résultat enregistrable."""
    import json
    from labo import experiences as ex
    from thesee import modele_horizon as mh
    from thesee.publish import _clean

    px, compo = _fenetres_synthetiques()
    rows = []
    for d in pd.bdate_range("2006-02-01", "2021-11-01", freq="BMS"):
        for nom_pf in ("sharpe_max", "risque_15"):
            rows.append({"date": d, "variante": "hybride", "base": "sp500", "portefeuille": nom_pf,
                         "poids": {f"T{i}": 0.1 for i in range(10)} if nom_pf == "sharpe_max" else {"T1": 0.5, "T2": 0.5}})
    res = pd.DataFrame(rows)
    monkeypatch.setattr(ex.bt, "backtest", lambda *a, **k: res)
    monkeypatch.setattr(mh, "cours_ajustes", lambda raw: px)
    monkeypatch.setattr(ex, "_rf_quotidien_us", lambda: (pd.Series(0.0001, index=px.index), "test"))
    ecrit = {}
    monkeypatch.setattr(ex, "_inserer", lambda cli, lot, nom, verdict, diag, **k: ecrit.update(verdict=verdict, diag=diag, **k))
    ctx = ex.Contexte(cli=None, lot="l", snap=pd.DataFrame(), secteurs={}, raw=pd.DataFrame(), compo=compo,
                      data=pd.DataFrame(), ret=pd.DataFrame())
    ex._examen_stop_loss(ctx, "examen_stop_loss")
    d = ecrit["diag"]
    assert set(d["cas"]) == set(bt.REGLES_STOP) and ecrit["n_essais"] == 6
    assert set(d["decision"]["regles"]["titre_20"]["portefeuilles"]) == {"sharpe_max", "risque_15"}
    c = d["constats"]["portefeuille_15"]["sharpe_max"]
    assert {"ventes_stop_par_an", "part_liquidites", "compte_titres", "crises", "ecart_mensuel"} <= set(c)
    assert "2008 (crise financière)" in d["references"]["sharpe_max"]["crises"]
    assert set(d["holm"]["sharpe_max"]) == set(bt.REGLES_STOP)
    assert d["seuils_appris"]["n_fenetres"]["verification"] == 11
    json.dumps(_clean(d))                                           # enregistrable tel quel
