"""Le portefeuille américain vu d'euros (docs/METHODE.md § 4.43) : change, risque, crises."""
import numpy as np
import pandas as pd

from thesee import fred
from thesee import portefeuille as pf
from thesee import publish


def _donnees(n=6, jours=900, seed=1):
    """Titres dont l'exposition au dollar est connue : r_i = a_i · f + bruit, f = rendement du dollar en euros."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=jours)
    f = rng.normal(0, 0.005, jours)
    v = 0.9 * np.cumprod(1 + f)                                 # valeur d'un dollar en euros
    eurusd = pd.Series(1 / v, index=dates)
    expo = np.linspace(-0.8, 0.8, n)
    rows = []
    for i, a in enumerate(expo):
        r = a * f + rng.normal(0.0003, 0.01, jours)
        rows += [{"symbol": f"T{i}", "date": d, "close": p} for d, p in zip(dates, 100 * np.cumprod(1 + r))]
    return pd.DataFrame(rows), eurusd, expo, 0.005


def test_dollar_en_euros_inverse_et_nettoie():
    s = pd.Series([1.25, 1.25, 0.0, None, 1.0], index=pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]))
    v = pf.dollar_en_euros(s)
    assert list(v.values) == [0.8, 1.0] and v.index.is_unique


def test_change_comble_au_plus_cinq_jours():
    v = pd.Series([1.0, 2.0], index=pd.to_datetime(["2024-01-01", "2024-01-20"]))
    jours = pd.bdate_range("2024-01-02", periods=6).append(pd.DatetimeIndex(["2024-01-22"]))   # 6 séances sans change
    a = pf.aligner_change(v, jours)
    assert list(a.values[:5]) == [1.0] * 5 and np.isnan(a.values[5]) and a.values[6] == 2.0


def test_covariances_avec_le_dollar_et_risque_vu_d_euros():
    raw, eurusd, expo, sf = _donnees()
    v = pf.dollar_en_euros(eurusd)
    syms = [f"T{i}" for i in range(len(expo))]
    m = pf.mesures_change(raw, syms, v)
    assert abs(m["vol"] - sf * np.sqrt(252)) < 0.01
    # c_i ≈ a_i · σ_f² (annualisé) : de signe et d'ordre attendus
    attendu = expo * (sf ** 2) * 252
    assert np.all(np.sign(m["cov"][:2]) == -1) and np.all(np.sign(m["cov"][-2:]) == 1)
    assert np.allclose(m["cov"], attendu, atol=0.003)
    # Risque vu d'euros d'un portefeuille équipondéré : formule (§ 4.43) contre la mesure directe en euros
    R = pf._matrice_rendements(raw, syms, pf.JOURS_ESTIMATION)
    w = np.full(len(syms), 1 / len(syms))
    var_usd = float(np.var(R.values @ w, ddof=1) * 252)
    formule = var_usd + 2 * float(w @ np.array(m["cov"])) + m["vol"] ** 2
    f = pf.aligner_change(v, R.index).pct_change()
    r_eur = (1 + R.values @ w) * (1 + f.values) - 1
    direct = float(np.nanvar(r_eur[1:], ddof=1) * 252)
    assert abs(np.sqrt(formule) - np.sqrt(direct)) < 0.005


def test_crises_en_euros():
    v = pd.Series([1.0, 1.1, 0.9], index=pd.to_datetime(["2020-02-19", "2020-03-23", "2022-10-12"]))
    chocs = {"crises": [{"nom": "2020", "debut": "2020-02-19", "fin": "2020-03-23"},
                        {"nom": "avant", "debut": "1990-01-02", "fin": "1990-02-02"}]}
    ch = pf.change_crises(chocs, v)
    assert abs(ch[0] - 0.1) < 1e-12 and ch[1] is None


def test_ajouter_change_publie_les_mesures(monkeypatch):
    raw, eurusd, expo, sf = _donnees()
    syms = [f"T{i}" for i in range(len(expo))]
    monkeypatch.setattr(fred, "taux_sans_risque", lambda serie=None: (0.0193, "2026-12-03"))
    publish.avertissements().clear()
    reco = {"univers_facteurs": {"symbols": syms[:4], "hors_sp500": {"symbols": syms[4:]},
                                 "chocs": {"crises": [{"nom": "x", "debut": "2023-03-01", "fin": "2023-06-01"}]}}}
    publish.ajouter_change(reco, raw, eurusd)
    c = reco["univers_facteurs"]["change"]
    assert len(c["cov"]) == 4 and len(c["cov_hors"]) == 2
    assert c["taux_eur"] == 0.0193 and c["taux_eur_date"] == "2026-12-03"
    assert c["symbole"] == "EURUSD=X" and c["eurusd"] > 0
    assert len(reco["univers_facteurs"]["chocs"]["change"]) == 1
    assert publish.avertissements() == []


def test_ajouter_change_repli_taux_euro_et_echec_sans_blocage(monkeypatch):
    raw, eurusd, expo, sf = _donnees()
    monkeypatch.setattr(fred, "taux_sans_risque", lambda serie=None: None)
    reco = {"univers_facteurs": {"symbols": ["T0", "T1"]}}
    publish.ajouter_change(reco, raw, eurusd)
    assert reco["univers_facteurs"]["change"]["taux_eur"] == 0.02 and reco["univers_facteurs"]["change"]["taux_eur_date"] is None
    publish.avertissements().clear()
    reco = {"univers_facteurs": {"symbols": ["T0"]}}
    publish.ajouter_change(reco, raw, pd.Series(dtype=float))      # pas de change : avertissement, rien de publié
    assert "change" not in reco["univers_facteurs"] and len(publish.avertissements()) == 1
