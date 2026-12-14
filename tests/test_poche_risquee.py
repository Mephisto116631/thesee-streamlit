"""Poche risquée à côté de la base (docs/METHODE.md §§ 4.65, 4.66)."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt


def test_part_actions_constante():
    # sans corrélation, la diversification suffit : pas besoin d'abaisser la base (x borné à 1)
    assert bt.part_actions_constante(0.15, 0.40, 0.0, 0.10, 0.15) == 1.0
    # corrélation 0,5 : x tel que le risque total reste à 15 %
    cov = 0.5 * 0.15 * 0.40
    x = bt.part_actions_constante(0.15, 0.40, cov, 0.10, 0.15)
    sigma = np.sqrt((0.9 * x * 0.15) ** 2 + (0.1 * 0.40) ** 2 + 2 * 0.9 * x * 0.1 * cov)
    assert x < 1 and sigma == pytest.approx(0.15)
    # corrélation 1 : risques additifs → 0,9 x 0,15 + 0,1 × 0,40 = 0,15
    x1 = bt.part_actions_constante(0.15, 0.40, 0.15 * 0.40, 0.10, 0.15)
    assert 0.9 * x1 * 0.15 + 0.04 == pytest.approx(0.15)
    assert bt.part_actions_constante(0.15, 2.0, 0.0, 0.10, 0.15) == 0.0   # la poche seule dépasse la cible
    assert bt.part_actions_constante(0.15, 0.0, 0.0, 0.10, 0.15) == 1.0   # poche sans risque : borné à la part d'origine


def _series(n=2000, graine=0, rho=0.5):
    rng = np.random.default_rng(graine)
    dates = pd.bdate_range("2010-01-01", periods=n)
    z1, z2 = rng.normal(size=n), rng.normal(size=n)
    rb = 0.0004 + 0.15 / np.sqrt(252) * z1
    rs = 0.0006 + 0.40 / np.sqrt(252) * (rho * z1 + np.sqrt(1 - rho ** 2) * z2)
    return pd.Series(100 * np.cumprod(1 + rb), index=dates), pd.Series(rs, index=dates)


def test_poche_risquee_b_ajoute_du_risque_c_le_tient():
    v_base, rs = _series()
    vol = lambda v: v.pct_change().std() * np.sqrt(252)
    b = bt.poche_risquee(v_base, rs, None, constant=False, ecart=0.0)
    c = bt.poche_risquee(v_base, rs, None, constant=True, ecart=0.0)
    assert vol(b["valeurs"]) > vol(v_base) + 0.005
    assert abs(vol(c["valeurs"]) - vol(v_base)) < 0.01
    assert 0 < c["part_actions_base_moyenne"] < 1
    # 10 % de l'argent, mais une part du risque bien plus grande (poche 2,7 fois plus risquée, corrélée à 0,5)
    assert 0.15 < b["part_risque"] < 0.4


def test_serie_volatiles_choisit_les_plus_agitees():
    dates = pd.bdate_range("2004-01-01", "2008-12-31")
    rng = np.random.default_rng(1)
    vols = np.linspace(0.005, 0.04, 20)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 1, (len(dates), 20)) * vols, axis=0), index=dates,
                      columns=[f"T{i}" for i in range(20)])
    px["SPY"] = px.mean(axis=1)
    compo = pd.DataFrame({"symbol": [f"T{i}" for i in range(20)], "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    r = bt.serie_volatiles(px, compo, px.index, n=10)
    attendu = px[[f"T{i}" for i in range(10, 20)]].pct_change().loc["2006-03-01":"2006-06-01"].mean(axis=1).std()
    assert r.loc["2006-03-01":"2006-06-01"].std() == pytest.approx(attendu, rel=0.25)
