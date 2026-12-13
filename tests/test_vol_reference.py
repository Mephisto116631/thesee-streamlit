"""Repère de risque du marché européen (docs/METHODE.md § 4.48)."""
import numpy as np
import pandas as pd

from thesee import portefeuille as pf


def _raw(vol_jour, jours=600, symbole="EXSI.DE", graine=0):
    rng = np.random.default_rng(graine)
    dates = pd.bdate_range("2008-01-02", periods=jours)
    px = 100 * np.cumprod(1 + rng.normal(0, vol_jour, jours))
    return pd.DataFrame({"symbol": symbole, "date": dates, "close": px, "adj_close": px})


def test_volatilite_annuelle_de_tout_l_historique():
    r = pf.vol_reference(_raw(0.0125, jours=3000), "EXSI.DE")
    assert abs(r["vol"] - 0.0125 * np.sqrt(252)) < 0.01
    assert r["depuis"] == "2008-01-02" and r["jours"] == 2999


def test_dividendes_compris():
    raw = _raw(0.01)
    raw["close"] = raw["adj_close"] * np.linspace(1.0, 0.8, len(raw))   # cours sans dividendes : glisse sous l'ajusté
    attendu = raw["adj_close"].pct_change().std() * np.sqrt(252)
    assert abs(pf.vol_reference(raw, "EXSI.DE")["vol"] - attendu) < 1e-12


def test_rien_si_historique_court_absent_ou_aberrant():
    assert pf.vol_reference(_raw(0.01, jours=100), "EXSI.DE") is None
    assert pf.vol_reference(_raw(0.01), "SPY") is None
    assert pf.vol_reference(_raw(0.0001), "EXSI.DE") is None                # 0,2 %/an : hors des bornes
    assert pf.vol_reference(_raw(0.08), "EXSI.DE") is None                  # 127 %/an
    assert pf.vol_reference(None, "EXSI.DE") is None
