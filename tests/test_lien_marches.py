"""Vue d'ensemble des deux portefeuilles : corrélation des marchés (docs/METHODE.md § 4.46)."""
import numpy as np
import pandas as pd
import pytest

from thesee import data_pipeline as dp
from thesee import portefeuille as pf
from thesee import passage
from thesee import publish


def _series(rho=0.6, jours=1000, seed=5):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-03", periods=jours)
    a = rng.normal(0, 0.01, jours)
    b = rho * a + np.sqrt(1 - rho ** 2) * rng.normal(0, 0.01, jours)
    us = pd.Series(100 * np.cumprod(1 + a), index=dates)
    eu = pd.Series(50 * np.cumprod(1 + b), index=dates)
    v = pd.Series(0.9, index=dates)                          # dollar stable : SPY en euros = SPY
    return us, eu, v


def test_correlation_hebdomadaire_sur_3_ans():
    us, eu, v = _series(rho=0.6)
    r = pf.correlation_marches(us, eu, v)
    assert r["semaines"] == 156
    assert r["correlation"] == pytest.approx(0.6, abs=0.12)
    assert r["correlation_quotidienne"] == pytest.approx(0.6, abs=0.08)
    assert r["date"] <= us.index[-1].date().isoformat()


def test_le_change_entre_dans_la_correlation():
    us, eu, v = _series(rho=0.0, seed=8)
    # Dollar qui suit l'indice européen : SPY vu d'euros devient lié à l'Europe
    v2 = pd.Series(0.9 * (eu / eu.iloc[0]).values, index=eu.index)
    assert pf.correlation_marches(us, eu, v2)["correlation"] > pf.correlation_marches(us, eu, v)["correlation"] + 0.3


def test_trop_peu_de_semaines():
    us, eu, v = _series(jours=300)
    assert pf.correlation_marches(us, eu, v) is None


def test_ajouter_lien_us_avec_et_sans_historique_americain(monkeypatch):
    us, eu, v = _series()
    raw_us = pd.DataFrame({"symbol": "SPY", "date": us.index, "close": us.values})
    raw_eu = pd.DataFrame({"symbol": "EXSI.DE", "date": eu.index, "close": eu.values})
    passage.courant().change_eurusd = 1 / v        # EURUSD
    monkeypatch.setattr(dp, "historique_long", lambda table="market_data": raw_us if table == "market_data" else None)
    publish.avertissements().clear()
    reco = {"univers_facteurs": {"symbols": ["X"]}}
    publish.ajouter_lien_us(reco, raw_eu)
    assert reco["univers_facteurs"]["lien_us"]["semaines"] == 156 and publish.avertissements() == []
    monkeypatch.setattr(dp, "historique_long", lambda table="market_data": None)
    reco = {"univers_facteurs": {"symbols": ["X"]}}
    publish.ajouter_lien_us(reco, raw_eu)
    assert "lien_us" not in reco["univers_facteurs"] and publish.avertissements() == []
