"""Examen de la zone habituelle du suivi réel (docs/METHODE.md § 4.44)."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt
from thesee import portefeuille as pf


def _px(jours=3 * 252 + 900, n=8, seed=7, propre=0.01):
    """Indice + titres r_i = β_i r_m + ε_i (risque propre quotidien `propre`) : le modèle de l'appli est vrai par construction."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2010-01-04", periods=jours)
    rm = rng.normal(0.0003, 0.011, jours)
    betas = np.linspace(0.5, 1.4, n)
    cols = {"SPY": 100 * np.cumprod(1 + rm)}
    for i, b in enumerate(betas):
        cols[f"T{i}"] = 50 * np.cumprod(1 + b * rm + rng.normal(0, propre, jours))
    return pd.DataFrame(cols, index=dates), betas


def _res(px, pas=21, noms=("sharpe_max", "risque_12", "risque_15")):
    poids = {f"T{i}": 1 / 4 for i in range(4)}
    lignes = [{"date": d, "variante": "hybride", "base": "sp500", "portefeuille": nom, "poids": poids}
              for d in px.index[pf.JOURS_ESTIMATION::pas] for nom in noms]
    return pd.DataFrame(lignes)


def test_ecart_suivi_beta_attendu_et_zone():
    px, betas = _px()
    d = px.index[pf.JOURS_ESTIMATION + 10]
    e = bt.ecart_suivi(px, {"T0": 0.5, "T3": 0.5}, d, 63)
    assert e["beta"] == pytest.approx((betas[0] + betas[3]) / 2, abs=0.08)
    assert e["attendu"] == pytest.approx(e["beta"] * e["r_m"])
    # risque propre du portefeuille : 1 % / jour sur deux titres indépendants à 50 % -> σ ≈ 0,707 % / jour
    assert e["demi_zone"] == pytest.approx(1.645 * 0.01 / np.sqrt(2) * np.sqrt(252) * np.sqrt(63 / 252), rel=0.1)
    assert e["position"] in (-1, 0, 1)


def test_ecart_suivi_sans_assez_de_passe_ou_de_futur():
    px, _ = _px()
    assert bt.ecart_suivi(px, {"T0": 1.0}, px.index[100], 21) is None          # moins de 3 ans avant
    assert bt.ecart_suivi(px, {"T0": 1.0}, px.index[-10], 21) is None          # pas encore 21 séances après
    assert bt.ecart_suivi(px, {"XXX": 1.0}, px.index[pf.JOURS_ESTIMATION + 5], 21) is None
    assert bt.ecart_suivi(px, {"T0": 1.0}, px.index[pf.JOURS_ESTIMATION + 5], 21, indice="QQQ") is None


def test_couverture_proche_de_90_pourcent_quand_le_modele_est_vrai():
    px, _ = _px()
    c = bt.couverture_suivi(_res(px), px)
    for h in ("21", "63", "126"):
        assert 0.75 <= c["moyennes"][h] <= 1.0
        p = c["parts"]["sharpe_max"][h]
        assert p + c["au_dessus"]["sharpe_max"][h] + c["en_dessous"]["sharpe_max"][h] == pytest.approx(1.0)
    assert c["n"]["sharpe_max"]["21"] > c["n"]["sharpe_max"]["126"] > 0      # moins de dates complètes à 6 mois


def test_couverture_basse_quand_le_risque_propre_change_de_niveau():
    px, _ = _px(propre=0.002)
    # Juste après les dates jugées, le risque propre est multiplié par plus de 10 : la zone (mesurée sur le passé) est trop étroite
    rng = np.random.default_rng(1)
    x = len(px) - 300
    for i in range(4):
        r = px[f"T{i}"].pct_change().fillna(0.0)
        r.iloc[x + 1:] += rng.normal(0, 0.025, len(px) - x - 1)
        px[f"T{i}"] = 50 * np.cumprod(1 + r)
    res = _res(px, pas=1)
    res = res[res["date"].isin(px.index[x - 5:x + 1])]      # passé calme, futur agité
    c = bt.couverture_suivi(res, px, horizons=(21,))
    assert c["moyennes"]["21"] < 0.5


def test_indice_par_defaut_lu_a_l_appel():
    """Revue § D2 : l'indice par défaut suit le marché du calcul (passage européen), il n'est pas figé à « SPY » à l'import."""
    from thesee import marches
    from thesee.marches import EU
    px, _ = _px()
    d = px.index[pf.JOURS_ESTIMATION + 10]
    assert bt.ecart_suivi(px, {"T0": 1.0}, d, 21) is not None              # SPY, indice par défaut des États-Unis
    with marches.sur_le_marche(EU):
        assert bt.ecart_suivi(px, {"T0": 1.0}, d, 21) is None              # indice du passage absent des cours : rien
    px_eu = px.rename(columns={"SPY": "EXSI.DE"})
    with marches.sur_le_marche(EU):
        assert bt.ecart_suivi(px_eu, {"T0": 1.0}, d, 21) == bt.ecart_suivi(px, {"T0": 1.0}, d, 21, indice="SPY")
