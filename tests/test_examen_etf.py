"""La méthode contre un ETF (METHODE § 4.80), CAPM seul (§ 4.79), empreinte des données (§ 4.76)."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt
from labo import experiences as ex


def _dividende():
    """A : cours de clôture plat à 100, cours ajusté qui gagne 1 % au 1er juillet 2020 (un dividende de 1 %)."""
    dates = pd.bdate_range("2020-01-01", "2021-06-30")
    ajuste = pd.Series(100.0, index=dates)
    ajuste[dates >= pd.Timestamp("2020-07-01")] = 101.0
    return pd.DataFrame({"A": ajuste}), pd.DataFrame({"A": 100.0}, index=dates)


def test_dividendes_quotidiens():
    px, prix = _dividende()
    d = bt.dividendes_quotidiens(px, prix)["A"]
    assert d.sum() == pytest.approx(0.01) and (d >= 0).all()


def test_impot_sur_les_dividendes_du_compte_titres():
    px, prix = _dividende()
    res = pd.DataFrame([{"date": pd.Timestamp("2020-01-01"), "variante": "hist_3a", "base": "sp500", "portefeuille": "sharpe_max",
                         "poids": {"A": 1.0}},
                        {"date": pd.Timestamp("2021-06-01"), "variante": "hist_3a", "base": "sp500", "portefeuille": "sharpe_max",
                         "poids": {"A": 1.0}}])
    sans = bt.backtest_reel(res, px, "sharpe_max", "hist_3a", revision_mois=6, impot=0.314)
    avec = bt.backtest_reel(res, px, "sharpe_max", "hist_3a", revision_mois=6, impot=0.314, impot_dividendes=0.336, px_prix=prix)
    # Dividende de 1 % d'environ 4 995 € : 33,6 % prélevés
    assert avec["impot_dividendes_par_an"] * avec["annees"] * bt.CAPITAL == pytest.approx(0.336 * 0.01 * 4995, rel=0.01)
    assert avec["rendement_net"] < sans["rendement_net"]
    # Le dividende net réinvesti augmente le prix de revient : pas d'impôt de plus-value sur lui à la fin
    assert avec["impot_final"] == pytest.approx(0.0, abs=1e-6)
    assert sans["impot_final"] > 0                                     # sans l'impôt du dividende, le gain de 1 % est latent


def test_etf_frais_retenue_et_impot_final():
    dates = pd.bdate_range("2010-01-01", periods=252 * 5 + 1)
    prix = pd.DataFrame({"SPY": 100.0 * 1.0003 ** np.arange(len(dates))}, index=dates)
    px = prix.copy()
    b = bt.etf_reel(px, prix, "SPY", "2009-12-31", str(dates[-1].date()), impot_final=0.186)
    c = bt.etf_reel(px, prix, "SPY", "2009-12-31", str(dates[-1].date()), impot_final=0.314)
    brut = 1.0003 ** 252 - 1
    assert b["rendement_net"] == pytest.approx(brut - 0.0015, abs=0.002)        # frais de gestion et ordre de départ
    assert b["ordres_par_an"] == pytest.approx(1 / b["annees"])
    assert c["rendement_apres_impot"] < b["rendement_apres_impot"] < b["rendement_net"]
    sans_retenue = bt.etf_reel(px, prix, "SPY", "2009-12-31", str(dates[-1].date()), impot_final=0.186, retenue=0.0)
    assert sans_retenue["rendement_net"] == pytest.approx(b["rendement_net"])  # pas de dividende : retenue sans effet
    assert bt.etf_reel(px, prix, "QQQ", "2010-01-01", "2011-01-01", 0.186) == {}


def test_decision_etf_asymetrique():
    def cas(a, b):
        return {"sharpe_max": {"A": {"rendement_apres_impot": a}, "B": {"rendement_apres_impot": b}}}
    assert ex.decision_etf(cas(0.080, 0.085))["verdict"] == "etf_au_moins_aussi_bien"
    assert ex.decision_etf(cas(0.090, 0.085))["verdict"] == "etf_au_moins_aussi_bien"      # +0,5 pt : sous le seuil d'effet
    d = ex.decision_etf(cas(0.095, 0.085))
    assert d["verdict"] == "avantage_non_prouve" and d["ecart"] == pytest.approx(0.01)
    assert ex.decision_etf({})["verdict"] == "non calculé"


def test_decision_capm_seul_non_inferiorite():
    ref = {"rendement_net": 0.10, "volatilite": 0.20, "perte_max": -0.30}
    ok = {"rendement_net": 0.097, "volatilite": 0.203, "perte_max": -0.31}
    pire = {"rendement_net": 0.09, "volatilite": 0.20, "perte_max": -0.30}
    assert ex.decision_capm_seul({"sharpe_max": {"H10": ref, "H0": ok}, "risque_15": {"H10": ref, "H0": ok}})["choix"] == "H0"
    d = ex.decision_capm_seul({"sharpe_max": {"H10": ref, "H0": ok}, "risque_15": {"H10": ref, "H0": pire}})
    assert d["choix"] == "H10" and not d["regles"]["R3_rendement_risque_15"]


def test_suivi_indice():
    dates = pd.bdate_range("2020-01-01", periods=300)
    rng = np.random.default_rng(0)
    m = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, 300)), index=dates)
    px = pd.DataFrame({"SPY": m})
    s = ex.suivi_indice(m * 50, px, "SPY")                              # même valeur à l'échelle près : suivi parfait
    assert s["erreur_suivi"] == pytest.approx(0.0, abs=1e-12) and s["correlation_indice"] == pytest.approx(1.0)
    assert ex.suivi_indice(m, px, "QQQ")["erreur_suivi"] is None


def test_empreinte_des_donnees():
    raw = pd.DataFrame({"symbol": ["A", "A", "B"], "date": pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-02"]),
                        "close": [10.0, 11.0, 20.0], "adj_close": [9.0, 10.0, 20.0]})
    e = ex.empreinte_donnees(raw)
    assert e["n_titres"] == 2 and e["n_lignes"] == 3 and e["derniere_date"] == "2020-01-03" and len(e["empreinte"]) == 16
    assert ex.empreinte_donnees(raw.iloc[::-1])["empreinte"] == e["empreinte"]          # l'ordre des lignes ne compte pas
    autre = raw.assign(adj_close=[9.0, 10.01, 20.0])                                      # un dividende corrigé chez Yahoo
    assert ex.empreinte_donnees(autre)["empreinte"] != e["empreinte"]


def test_examens_enregistres():
    for nom in ("examen_capm_seul", "examen_etf"):
        assert nom in ex.EXAMENS and nom in ex.EXPERIENCES_EXAMEN


def test_base_capm_seul_dans_le_backtest():
    """§ 4.79 : la base « sp500_capm_seul » voit les mêmes titres, sans part historique ; dispersions publiées."""
    from test_examen_risque import _donnees_examen
    raw, syms = _donnees_examen()
    res = bt.backtest(raw, syms, None, debut="2012-01-01", pas_semaines=26, base=["sp500", "sp500_capm_seul"],
                      variantes=["hist_3a"], portefeuilles={"sharpe_max": None})
    g = res[res["portefeuille"] != "indice"]
    assert set(g["base"]) == {"sp500", "sp500_capm_seul"}
    assert (g.loc[g["base"] == "sp500_capm_seul", "disp_hist"] == 0).all()
    assert (g.loc[g["base"] == "sp500", "disp_hist"] > 0).all() and (g["disp_capm"] >= 0).all()
    n = g.groupby("base")["n_candidats"].apply(list)
    assert n["sp500"] == n["sp500_capm_seul"]
