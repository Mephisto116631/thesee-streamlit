"""Explorateur des mouvements et exemples vérifiables (docs/METHODE.md § 4.64)."""
import json

import numpy as np
import pandas as pd
import pytest

from labo import patterns as pa


def _marche(n_titres=25, graine=4):
    dates = pd.bdate_range("2004-01-01", "2021-12-31")
    rng = np.random.default_rng(graine)
    rm = rng.normal(0.0003, 0.01, len(dates))
    r = np.linspace(0.6, 1.6, n_titres)[None, :] * rm[:, None] + rng.normal(0, 0.02, (len(dates), n_titres))
    cols = [f"T{i}" for i in range(n_titres)]
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=cols)
    px["SPY"] = 100 * np.cumprod(1 + rm)
    compo = pd.DataFrame({"symbol": cols, "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    return px, compo


def test_explorateur_reglages_et_exemples():
    px, compo = _marche()
    prep = pa.preparer(px, compo)
    lignes, exemples = pa.explorateur(prep)
    cles = {x["cle"] for x in lignes}
    assert "hausse_5_1_propre_2006-2026_toutes" in cles and "chute_10_5_toutes_depuis_2016_calme" in cles or len(cles) > 100
    x = next(l for l in lignes if l["cle"] == "chute_5_1_toutes_2006-2026_toutes")
    assert x["n"] > 100 and set(x["stats"]) >= {"5", "21", "63", "delai_median"}
    s = x["stats"]["21"]
    assert s["p10"] <= s["mediane"] <= s["p90"] and 0 <= s["part_hausse"] <= 1
    assert s["moyenne"] == pytest.approx(s["marche"] + s["propre"], abs=1e-9)
    # « toutes » = « propre » + « marche » ; la période complète = avant + depuis 2016
    n = {l["cle"]: l["n"] for l in lignes}
    assert n["chute_5_1_toutes_2006-2026_toutes"] == n["chute_5_1_propre_2006-2026_toutes"] + n.get("chute_5_1_marche_2006-2026_toutes", 0)
    assert n["chute_5_1_toutes_2006-2026_toutes"] == n["chute_5_1_toutes_avant_2016_toutes"] + n["chute_5_1_toutes_depuis_2016_toutes"]
    # au plus 12 exemples par réglage, mouvement du bon signe et au moins du seuil, dates vérifiables
    par = pd.DataFrame(exemples).groupby(["famille", "cle"]).size()
    assert par.max() <= 12
    e = [x for x in exemples if x["cle"] == "hausse_10_5_propre"]
    assert e and all(x["mouvement"] >= 0.10 - 1e-9 for x in e)
    c = [x for x in exemples if x["cle"] == "chute_5_1_toutes"]
    assert c and all(x["mouvement"] <= -0.05 + 1e-9 for x in c)
    ex = c[0]
    t = px.index.get_loc(pd.Timestamp(ex["date"]))
    assert ex["r5"] == pytest.approx(px[ex["symbol"]].iloc[t + 5] / px[ex["symbol"]].iloc[t] - 1)
    json.dumps(lignes)
    json.dumps(exemples)


def test_exemples_signaux_mesures_depuis_le_bon_jour():
    px, compo = _marche()
    prep = pa.preparer(px, compo)
    ev, _ = pa.evenements_signaux(prep, pa.signaux_graphique(prep))
    ex = pa.exemples_signaux(prep, ev, "figures", 0)
    assert ex and {x["cle"] for x in ex} <= set(pa.SIGNAUX_GRAPHIQUE)
    x = ex[0]
    t = px.index.get_loc(pd.Timestamp(x["date"]))
    assert x["r21"] == pytest.approx(px[x["symbol"]].iloc[t + 21] / px[x["symbol"]].iloc[t] - 1)
    ex1 = pa.exemples_signaux(prep, ev, "resultats", 1)         # décalé d'un jour : la date affichée est celle de la mesure
    assert {e["date"] for e in ex1}.isdisjoint({e["date"] for e in ex}) or len(ex1) == len(ex)


def test_examen_explorateur_remplace_les_tables(monkeypatch):
    from labo import experiences as ex
    from thesee import modele_horizon as mh

    px, compo = _marche()
    monkeypatch.setattr(mh, "cours_ajustes", lambda raw: px)
    monkeypatch.setattr(ex, "_rf_quotidien_us", lambda: (pd.Series(0.0001, index=px.index), "test"))
    dates = px.index
    ann = pd.DataFrame([(f"T{j}", dates[d]) for j in range(25) for d in range(300, len(dates) - 80, 63)], columns=["symbol", "date"])
    monkeypatch.setattr(ex.fsec, "annonces_resultats", lambda symboles: ann)
    ecrit, inseres = {}, {}
    monkeypatch.setattr(ex, "_remplacer", lambda cli, table, lignes, cle: ecrit.update({table: lignes}))
    monkeypatch.setattr(ex, "_inserer", lambda cli, lot, n, verdict, diag, **k: inseres.update(verdict=verdict, diag=diag, **k))
    ctx = ex.Contexte(cli=None, lot="l", snap=pd.DataFrame(), secteurs={}, raw=pd.DataFrame(), compo=compo,
                      data=pd.DataFrame(), ret=pd.DataFrame(), symboles=list(px.columns))
    ex._examen_explorateur(ctx, "examen_explorateur")
    assert len(ecrit["explorateur_mouvements"]) > 100
    familles = {x["famille"] for x in ecrit["explorateur_exemples"]}
    assert familles == {"chute", "hausse", "figures", "resultats"}
    assert inseres["n_essais"] == 0 and "explorateur mis à jour" in inseres["verdict"]
