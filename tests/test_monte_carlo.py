"""Vérification du Monte Carlo de l'appli (docs/METHODE.md § 4.33)."""
import numpy as np
import pandas as pd
import pytest

from labo import monte_carlo_verif as mcv


def _couverture_simulee(vol_reelle, version="A_actuelle", n_dates=150, jours=252, vol_visee=0.15, seed=0):
    """Résultats « réels » tirés d'une loi normale de volatilité `vol_reelle` ; Monte Carlo réglé sur `vol_visee`."""
    rng = np.random.default_rng(seed)
    rangs = []
    for k in range(n_dates):
        an = rng.normal(0, vol_visee / np.sqrt(252), 252)
        reel = np.prod(1 + rng.normal(0, vol_reelle / np.sqrt(252), jours))
        sim = mcv.simuler(version, an, an, vol_visee, 0.0, jours, graine=k)
        rangs.append(mcv.rang(sim[:, -1], reel))
    return mcv.couverture(rangs)


def test_monte_carlo_juste_quand_le_risque_est_bien_prevu():
    c = _couverture_simulee(0.15, n_dates=800)              # 800 dates : écart-type de la couverture ≈ 1 point
    assert c["couverture_90"] == pytest.approx(0.90, abs=0.035)
    assert c["couverture_50"] == pytest.approx(0.50, abs=0.06)


def test_bande_trop_etroite_quand_le_risque_reel_est_double():
    c = _couverture_simulee(0.30)
    assert c["couverture_90"] < 0.75 and c["sous_bande"] > 0.10


@pytest.mark.parametrize("version", mcv.VERSIONS)
def test_chaque_version_vise_le_risque_et_la_tendance(version):
    rng = np.random.default_rng(1)
    an = rng.normal(0.002, 0.02, 252)                       # année passée agitée et en hausse : ni l'un ni l'autre n'est gardé
    long = np.concatenate([rng.normal(0, 0.01, 2000), rng.normal(0, 0.04, 100)])   # long historique avec une crise
    sim = mcv.simuler(version, an, long, 0.15, 0.06, 252, graine=3)
    r = np.diff(np.log(sim), axis=1)
    assert r.std() * np.sqrt(252) == pytest.approx(0.15, rel=0.12)
    assert np.median(sim[:, -1]) == pytest.approx(1.06 * np.exp(-0.15 ** 2 / 2), rel=0.05)


def test_blocs_gardent_les_enchainements():
    long = np.repeat([0.01, -0.01], 21 * 50)               # longues séries de hausses puis de baisses
    sim = mcv.simuler("B_long_blocs", long, long, 0.15, 0.0, 21, graine=0)
    r = np.diff(np.concatenate([np.ones((sim.shape[0], 1)), sim], axis=1), axis=1) / np.concatenate(
        [np.ones((sim.shape[0], 1)), sim[:, :-1]], axis=1)
    signes = np.sign(r)
    # Un bloc de 21 jours couvre au plus une bascule : bien moins de changements de signe qu'un tirage au hasard (≈ 10)
    assert np.mean(np.sum(np.diff(signes, axis=1) != 0, axis=1)) <= 1.0


def test_vol_variable_epaissit_les_queues():
    rng = np.random.default_rng(2)
    an = rng.normal(0, 0.15 / np.sqrt(252), 252)
    a = mcv.simuler("A_actuelle", an, an, 0.15, 0.0, 756, graine=5)[:, -1]
    c = mcv.simuler("C_vol_variable", an, an, 0.15, 0.0, 756, graine=5)[:, -1]
    ecart = lambda x: np.quantile(x, 0.95) - np.quantile(x, 0.05)  # noqa: E731
    assert ecart(c) > ecart(a) * 0.95                        # au moins aussi large ; asymétrie vers le bas (levier)
    assert np.quantile(c, 0.05) <= np.quantile(a, 0.05) * 1.02


def test_regle_de_decision():
    assert mcv.decision({"A_actuelle": 0.88, "B_long_blocs": 0.90, "C_vol_variable": 0.90})["adoptee"] == "A_actuelle"
    d = mcv.decision({"A_actuelle": 0.78, "B_long_blocs": 0.86, "C_vol_variable": 0.80})
    assert d["adoptee"] == "B_long_blocs"
    assert mcv.decision({"A_actuelle": 0.78, "B_long_blocs": 0.81, "C_vol_variable": 0.80})["adoptee"] == "A_actuelle"
    assert mcv.decision({"A_actuelle": 0.78, "B_long_blocs": 0.81, "C_vol_variable": 0.80})["signal"] == "trop étroite"
    assert mcv.decision({"A_actuelle": 0.70, "B_long_blocs": 0.86, "C_vol_variable": 0.94})["adoptee"] == "B_long_blocs"   # égalité : B


def test_verifier_sur_un_petit_backtest():
    rng = np.random.default_rng(4)
    dates = pd.bdate_range("2010-01-01", periods=1600)
    px = pd.DataFrame(np.cumprod(1 + rng.normal(0.0003, 0.01, (1600, 3)), axis=0), index=dates, columns=list("abc"))
    res = pd.DataFrame([{"date": dates[i], "portefeuille": "sharpe_max", "variante": "hybride", "base": "sp500",
                         "poids": {"a": 0.5, "b": 0.3, "c": 0.2}, "vol_prevue": 0.11, "rendement_attendu": 0.07}
                        for i in range(300, 1300, 20)])
    out = mcv.verifier(res, px, "sharpe_max", horizons={"6m": 126, "1a": 252})
    for v in mcv.VERSIONS:
        c = out["versions"][v]["1a"]
        assert c["n"] == 50 and 0 <= c["couverture_90"] <= 1
    assert out["versions"]["A_actuelle"]["6m"]["periodes_independantes"] == pytest.approx(50 * 20 / 126, abs=0.1)
