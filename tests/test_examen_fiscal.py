"""Impôt des révisions sur le compte-titres (docs/METHODE.md § 4.45)."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt


def _cas():
    """A double au premier semestre 2020 puis reste stable ; B reste à 100. Cible : A, puis B à partir de juillet 2020."""
    dates = pd.bdate_range("2020-01-01", "2021-06-30")
    n1 = int((dates <= pd.Timestamp("2020-07-01")).sum())
    a = np.concatenate([np.linspace(100, 200, n1), np.full(len(dates) - n1, 200.0)])
    px = pd.DataFrame({"A": a, "B": 100.0}, index=dates)
    res = pd.DataFrame([
        {"date": pd.Timestamp("2020-01-01"), "variante": "hist_3a", "base": "sp500", "portefeuille": "sharpe_max", "poids": {"A": 1.0}},
        {"date": pd.Timestamp("2020-07-01"), "variante": "hist_3a", "base": "sp500", "portefeuille": "sharpe_max", "poids": {"B": 1.0}},
        {"date": pd.Timestamp("2021-06-01"), "variante": "hist_3a", "base": "sp500", "portefeuille": "sharpe_max", "poids": {"B": 1.0}},
    ])
    return px, res


def test_sans_impot_inchange():
    px, res = _cas()
    r0 = bt.backtest_reel(res, px, "sharpe_max", "hist_3a")
    assert "rendement_apres_impot" not in r0


def test_vente_en_plus_value_imposee_au_31_decembre():
    px, res = _cas()
    r = bt.backtest_reel(res, px, "sharpe_max", "hist_3a", impot=0.314)
    # A acheté ~5000 € (frais déduits), revendu ~ le double en juillet : plus-value ≈ 5000 €, impôt ≈ 31,4 % payé début 2021
    assert r["impot_en_route_par_an"] * r["annees"] * bt.CAPITAL == pytest.approx(0.314 * 5000, rel=0.03)
    assert r["impot_final"] == pytest.approx(0.0, abs=1e-6)            # B n'a pas bougé : rien de latent
    sans = bt.backtest_reel(res, px, "sharpe_max", "hist_3a")
    assert r["rendement_apres_impot"] < sans["rendement_net"]


def test_fisc_pmp_report_des_moins_values_et_liquidation():
    f = bt.Fisc(0.3)
    f.reequilibrer({}, {"A": 1.0}, 0.0, 1000.0)                        # achat de 1000 €
    assert f.base == {"A": 1000.0}
    f.reequilibrer({"A": 1.0}, {"A": 0.5, "B": 0.5}, 2000.0, 2000.0)    # A vaut 2000 € : vente de 1000 €, moitié plus-value
    assert f.realise == pytest.approx(500.0) and f.base["A"] == pytest.approx(500.0) and f.base["B"] == pytest.approx(1000.0)
    v, _ = f.fin_d_annee("2020-06-01", 2000.0, {})
    v, _ = f.fin_d_annee("2021-01-04", v, {})                          # nouvelle année : 30 % de 500 €
    assert v == pytest.approx(1850.0) and f.paye == pytest.approx(150.0)
    assert f.base["A"] == pytest.approx(500.0 * 1850 / 2000)
    # Une moins-value se reporte sur l'année suivante
    g = bt.Fisc(0.3)
    g.reequilibrer({}, {"A": 1.0}, 0.0, 1000.0)
    g.reequilibrer({"A": 1.0}, {"B": 1.0}, 800.0, 800.0)               # moins-value de 200 €
    g.fin_d_annee("2020-06-01", 800.0, {})
    g.fin_d_annee("2021-01-04", 800.0, {})
    assert g.report == pytest.approx(200.0) and g.paye == 0.0
    # Liquidation : B passé de 800 à 1100 € : latente 300 €, moins le report de 200 € -> 30 € d'impôt
    assert g.liquider(1100.0, {"B": 1.0}) == pytest.approx(30.0)


def test_regle_de_decision_fiscale():
    from labo import experiences as ex
    def cas(e):
        return {"6": {"rendement_apres_impot": 0.08}, "12": {"rendement_apres_impot": 0.08 + e}}
    d = ex.decision_fiscale({f"k{i}": cas(0.003) for i in range(4)})
    assert d["annuel_conseille"] and d["ecart_moyen"] == pytest.approx(0.003)
    d = ex.decision_fiscale({**{f"k{i}": cas(0.003) for i in range(3)}, "k3": cas(0.001)})
    assert not d["annuel_conseille"]                                     # un cas sous 0,25 point
    d = ex.decision_fiscale({**{f"k{i}": cas(0.003) for i in range(3)}, "k3": {"6": {}, "12": {}}})
    assert not d["annuel_conseille"]                                     # un cas inconnu
