"""Contrôle des cours avant Markowitz (METHODE § 4.77), bêta sans jours à 0 (§ 4.78), part historique réglable (§ 4.79)."""
import numpy as np
import pandas as pd

from thesee import portefeuille as pf
from test_portefeuille import _marche


def _cours(n=300, seed=0, vol=0.01):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-01", periods=n)
    return pd.DataFrame({s: 100 * np.cumprod(1 + rng.normal(0.0003, vol, n)) for s in ["A", "B", "C"]}, index=dates)


def test_controle_garde_des_cours_normaux():
    assert pf.controler_rendements(_cours()) == {}


def test_controle_ecarte_un_saut_isole():
    px = _cours()
    px.iloc[150:, 0] *= 3                                       # A triple en un jour (division mal ajustée)
    ecartes = pf.controler_rendements(px)
    assert set(ecartes) == {"A"} and ecartes["A"].startswith("saut de +")


def test_controle_garde_un_saut_porte_par_le_marche():
    px = _cours()
    px.iloc[150:, 0] *= 0.45                                    # A perd 55 %…
    marche = pd.Series(0.0, index=px.index)
    marche.iloc[150] = -0.20                                    # … un jour de krach du marché
    assert "A" not in pf.controler_rendements(px, marche)


def test_controle_cours_nul_et_volatilite_implausible():
    px = _cours()
    px.iloc[10, 1] = 0.0
    px["C"] = 50.0                                              # cours figé : volatilité nulle
    ecartes = pf.controler_rendements(px)
    assert ecartes["B"] == "cours nul ou négatif"
    assert ecartes["C"].startswith("volatilité de 0 %")


def test_alerte_seulement_si_beaucoup_d_ecartes():
    assert not pf.alerte_ecartes(4, 100)           # moins de 5 titres
    assert not pf.alerte_ecartes(5, 500)           # 1 % des candidats
    assert pf.alerte_ecartes(12, 500)              # 2,4 %


def test_conseil_ecarte_le_titre_aberrant_et_le_publie():
    raw, snap = _marche()
    i = raw.index[(raw["symbol"] == "T05") & (raw["date"] >= raw["date"].iloc[150])]
    raw.loc[i, "close"] *= 100                                  # T05 x100 un jour
    reco = pf.portefeuille_recommande(raw, snap)
    tous = {l["symbol"] for p in reco["frontiere"] for l in p["lignes"]} | set(reco["univers_facteurs"]["symbols"])
    assert "T05" not in tous
    assert "T05" in reco["stats"]["titres_ecartes"]
    assert reco["stats"]["n_candidats_controles"] == 30


def test_beta_ignore_les_jours_sans_indice():
    """§ 4.78 : un jour sans cours de l'indice est retiré, jamais compté à 0 (qui tirerait le bêta vers 0)."""
    rng = np.random.default_rng(3)
    dates = pd.bdate_range("2024-01-01", periods=600)
    m = pd.Series(rng.normal(0, 0.01, 600), index=dates)
    R = pd.DataFrame({"X": 1.5 * m + rng.normal(0, 0.002, 600)}, index=dates)
    trous = m.copy()
    trous.iloc[::4] = np.nan                                    # l'indice manque un jour sur 4
    b_complet = pf.betas(R, pf.rendements_marche(R, m))[0]
    b_trous = pf.betas(R, pf.rendements_marche(R, trous))[0]
    assert abs(b_complet - 1.5) < 0.05
    assert abs(b_trous - b_complet) < 0.05                      # avant la correction : environ 1,5 x 3/4
    mu, _ = pf.estimations(R, trous, rf=0.0, poids_historique=0.0)
    assert abs(mu[0] - b_trous * pf.PRIME_RISQUE) < 1e-12


def test_part_historique_reglable():
    rng = np.random.default_rng(4)
    R = pd.DataFrame(rng.normal(0.001, 0.01, (500, 4)), columns=list("ABCD"))
    m = R.mean(axis=1)
    mu0, cov0 = pf.estimations(R, m, rf=0.03, poids_historique=0.0)
    mu10, cov10 = pf.estimations(R, m, rf=0.03)
    b = pf.betas(R, m)
    assert np.allclose(mu0, 0.03 + b * pf.PRIME_RISQUE)
    assert np.allclose(mu10, 0.9 * mu0 + 0.1 * R.mean().values * pf.JOURS)
    assert np.allclose(cov0, cov10)
