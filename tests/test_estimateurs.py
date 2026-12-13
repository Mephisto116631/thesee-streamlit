"""Bêtas de Blume et Ledoit-Wolf vers la corrélation constante (METHODE § 4.81)."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt
from labo import experiences as ex
from thesee import portefeuille as pf


def _rendements_correles(n=40, t=300, rho=0.3, graine=0):
    rng = np.random.default_rng(graine)
    sd = rng.uniform(0.01, 0.03, n)
    C = np.full((n, n), rho)
    np.fill_diagonal(C, 1.0)
    vraie = C * np.outer(sd, sd)
    return rng.multivariate_normal(np.zeros(n), vraie, size=t), vraie


def test_retrecir_beta_vers_un():
    assert pf.retrecir_beta([0.0, 1.0, 2.0]) == pytest.approx([0.33, 1.0, 1.67])


def test_correlation_constante_garde_les_variances_et_reste_definie_positive():
    X, _ = _rendements_correles()
    cc = pf.covariance_ledoit_wolf(X, "correlation_constante")
    S = np.cov(X.T, bias=True)
    assert np.allclose(cc, cc.T) and np.linalg.eigvalsh(cc).min() > 0
    assert np.allclose(np.diag(cc), np.diag(S))


def test_correlation_constante_plus_proche_de_la_vraie_matrice():
    """Quand les corrélations sont vraiment égales, la bonne cible fait mieux que l'échantillon et que la cible identité."""
    X, vraie = _rendements_correles()
    err = lambda A: np.linalg.norm(A - vraie, "fro")
    cc, ident = pf.covariance_ledoit_wolf(X, "correlation_constante"), pf.covariance_ledoit_wolf(X)
    assert err(cc) < err(ident) and err(cc) < err(np.cov(X.T, bias=True))


def test_cible_inconnue_refusee():
    with pytest.raises(ValueError):
        pf.covariance_ledoit_wolf(np.zeros((10, 3)), "autre")


def test_estimations_par_defaut_inchangees():
    from sklearn.covariance import LedoitWolf
    X, _ = _rendements_correles(n=15, t=400)
    R = pd.DataFrame(X, columns=[f"T{i}" for i in range(15)], index=pd.bdate_range("2020-01-01", periods=400))
    mu, cov = pf.estimations(R)
    assert np.allclose(cov, LedoitWolf().fit(R.values).covariance_ * pf.JOURS)
    mu_b, _ = pf.estimations(R, beta_blume=True, poids_historique=0.0)
    b = pf.betas(R, pf.rendements_marche(R, None))
    assert mu_b == pytest.approx(pf.RF + pf.retrecir_beta(b) * pf.PRIME_RISQUE)


def test_precision_betas_blume_aide_quand_les_betas_bruts_sont_bruites():
    """Vrais bêtas autour de 1 qui changent d'une période à l'autre : le bêta passé est un estimateur bruité, Blume le corrige."""
    rng = np.random.default_rng(3)
    jours, n = 1500, 60
    idx = pd.bdate_range("2010-01-01", periods=jours)
    m = pd.Series(rng.normal(0.0003, 0.01, jours), index=idx, name="SPY")
    beta = 1 + rng.normal(0, 0.3, n)
    cols = {}
    for k in range(n):
        b = beta[k] + rng.normal(0, 0.4, jours // 126 + 1).repeat(126)[:jours]   # bêta qui change chaque semestre
        cols[f"T{k}"] = b * m.values + rng.normal(0, 0.02, jours)
    ret = pd.DataFrame(cols, index=idx)
    p = ex.precision_betas(ret, m, idx[800::126])
    assert p["n_dates"] >= 3 and p["n"] == p["n_dates"] * n
    assert p["eqm_blume"] < p["eqm_brut"] and p["reduction"] > 0


def test_erreur_risque_par_portefeuille():
    res = pd.DataFrame({"base": ["sp500", "sp500", "sp500_lw_cc", "sp500_lw_cc"], "portefeuille": ["sharpe_max"] * 4,
                        "variante": ["hybride"] * 4, "vol_prevue": [0.15, 0.20, 0.16, 0.19], "vol_reelle": [0.18, 0.16, 0.17, 0.18]})
    e = ex.erreur_risque(res, {"sp500": "S", "sp500_lw_cc": "C"}, ["sharpe_max"])
    assert e["sharpe_max"]["S"] == pytest.approx(0.035) and e["sharpe_max"]["C"] == pytest.approx(0.01)


def _cas(**variantes):
    base = {"rendement_net": 0.10, "volatilite": 0.18, "perte_max": -0.30}
    return {nom_pf: {"S": base, **{k: base | v for k, v in variantes.items()}} for nom_pf in ("sharpe_max", "risque_15")}


def test_decision_les_deux_adoptees():
    d = ex.decision_estimateurs(_cas(B={}, C={}), {"reduction": 0.10},
                                {"sharpe_max": {"S": 0.04, "C": 0.03}, "risque_15": {"S": 0.03, "C": 0.02}})
    assert d["adopte_blume"] and d["adopte_correlation_constante"] and d["choix"] == ["B", "C"]


def test_decision_estimer_mieux_ne_suffit_pas():
    """B estime mieux le bêta mais coûte 1 point de rentabilité : refusé. C n'estime pas mieux sur un portefeuille : refusé."""
    d = ex.decision_estimateurs(_cas(B={"rendement_net": 0.09}, C={}), {"reduction": 0.20},
                                {"sharpe_max": {"S": 0.04, "C": 0.03}, "risque_15": {"S": 0.03, "C": 0.028}})
    assert not d["adopte_blume"] and not d["adopte_correlation_constante"] and d["choix"] == ["S"]
    assert "R3_rendement" in d["texte"] and "n'estime pas mieux" in d["texte"]


def test_decision_sans_mesure_rien_ne_change():
    d = ex.decision_estimateurs(_cas(B={}, C={}), {"reduction": None}, {})
    assert d["choix"] == ["S"]


def test_examen_enregistre():
    assert "examen_estimateurs" in ex.EXAMENS and "examen_estimateurs" in ex.EXPERIENCES_EXAMEN


def test_bases_blume_et_correlation_constante_dans_le_backtest():
    from test_examen_risque import _donnees_examen
    raw, syms = _donnees_examen()
    res = bt.backtest(raw, syms, None, debut="2012-01-01", pas_semaines=26, base=["sp500", "sp500_blume", "sp500_lw_cc"],
                      variantes=["hist_3a"], portefeuilles={"sharpe_max": None})
    g = res[res["portefeuille"] != "indice"]
    assert set(g["base"]) == {"sp500", "sp500_blume", "sp500_lw_cc"}
    n = g.groupby("base")["n_candidats"].apply(list)
    assert n["sp500"] == n["sp500_blume"] == n["sp500_lw_cc"]
    # Blume rapproche les rendements attendus les uns des autres ; la cible ne change pas les volatilités prévues des titres,
    # seulement les corrélations : les portefeuilles diffèrent, mais restent comparables.
    ra = g.groupby("base")["rendement_attendu"].mean()
    assert ra.notna().all()
