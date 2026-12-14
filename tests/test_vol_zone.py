"""Nervosité du marché européen (docs/METHODE.md § 4.71) : VSTOXX, sinon volatilité réelle de l'Euro Stoxx 50, sans réseau."""
import numpy as np
import pandas as pd

from thesee import publish_europe as pe


def test_lire_fichier_stoxx():
    texte = "Date;Symbol;Indexvalue\n04.01.2007;V2TX;15.2\n05.01.2007;V2TX;16.0\nligne illisible\n08.01.2007;V2TX;14,5\n"
    s = pe.lire_fichier_stoxx(texte)
    assert list(s.index.strftime("%Y-%m-%d")) == ["2007-01-04", "2007-01-05", "2007-01-08"]
    assert s.iloc[0] == 15.2 and s.iloc[1] == 16.0
    assert pe.lire_fichier_stoxx("").empty


def test_vol_zone_realisee_rang_depuis_2007():
    jours = pd.bdate_range("2006-01-02", "2026-12-09")
    rng = np.random.default_rng(0)
    sig = np.where(jours < pd.Timestamp("2026-11-01"), 0.012, 0.004)      # fin calme : rang bas
    cours = pd.Series(100 * np.cumprod(1 + rng.normal(0, sig)), index=jours)
    v = pe.vol_zone("stoxx50_realisee", cours)
    assert v["source"] == "stoxx50_realisee" and v["depuis"].startswith("2007-01")
    assert 3 < v["valeur"] < 12 and v["pct"] < 10                          # ~6 % annualisé, plus bas que presque tous les jours
    r = cours.pct_change().rolling(21).std() * np.sqrt(252) * 100
    r = r.dropna()[r.dropna().index >= "2007-01-01"]
    assert abs(v["pct"] - float((r <= r.iloc[-1]).mean() * 100)) < 1e-9


def test_vstoxx_frais_sinon_rien():
    jours = pd.bdate_range("2007-01-02", "2026-12-08")
    s = pd.Series(np.linspace(15, 30, len(jours)), index=jours)          # dernière valeur = plus haute : rang 100
    v = pe.vol_zone("vstoxx", s, pd.Timestamp("2026-12-10"))
    assert v["valeur"] == 30 and v["pct"] == 100.0 and v["source"] == "vstoxx"
    assert pe.vol_zone("vstoxx", s, pd.Timestamp("2026-12-31")) is None    # plus de 5 jours : trop ancien
    assert pe.vol_zone("vstoxx", s.tail(100)) is None                       # historique trop court
    assert pe.vol_zone("vstoxx", None) is None


def test_vue_europeenne_avec_la_nervosite():
    snap = pd.DataFrame({"date": ["2026-12-04"], "is_etf": [False], "pct_vs_ma50": [1.0], "pct_vs_ma200": [1.0], "chg_1d": [0.5]})
    vz = {"valeur": 14.2, "pct": 30.0, "source": "stoxx50_realisee", "depuis": "2007-02-01", "date": "2026-12-04"}
    ov = pe.ligne_overview(snap, 20.5, None, None, vz)
    assert ov["vol_zone"] == vz and ov["vix"] == 20.5                       # le VIX américain reste pour les anciennes versions
    assert pe.ligne_overview(snap, 20.5)["vol_zone"] is None
