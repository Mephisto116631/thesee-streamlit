"""Apports réguliers (docs/METHODE.md § 4.70) : cible figée (A) ou recalculée (B), sans réseau."""
import numpy as np
import pandas as pd

import backtest_risque as bt


def test_achats_argent_neuf_comme_l_appli():
    # Manques 60 et 40 pour un apport de 100 : tout comble les manques ; titre hors cible ignoré
    a = bt.achats_argent_neuf({"A": 40.0, "B": 60.0, "Z": 500.0}, {"A": 0.5, "B": 0.5}, 100.0)
    assert a == {"A": 60.0, "B": 40.0}
    # Apport trop petit : manques réduits dans la même proportion
    b = bt.achats_argent_neuf({"A": 0.0, "B": 100.0}, {"A": 0.5, "B": 0.5}, 50.0)
    assert b == {"A": 50.0}
    # Rien à combler : réparti selon les poids
    c = bt.achats_argent_neuf({"A": 50.0, "B": 50.0}, {"A": 0.5, "B": 0.5}, 20.0)
    assert abs(c["A"] - 10.0) < 1e-9 and abs(c["B"] - 10.0) < 1e-9


def _donnees():
    jours = pd.bdate_range("2014-01-01", "2017-12-31")
    rng = np.random.default_rng(0)
    px = pd.DataFrame({s: 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, len(jours))) for s in ["A", "B", "C"]}, index=jours)
    # Recommandations chaque mois : la cible change chaque mois (A+B, puis B+C, puis A+C…)
    mois = pd.date_range("2014-01-01", "2017-12-01", freq="MS")
    combos = [{"A": 0.5, "B": 0.5}, {"B": 0.5, "C": 0.5}, {"A": 0.5, "C": 0.5}]
    res = pd.DataFrame({"date": mois, "portefeuille": "risque_15", "variante": "hybride", "base": "sp500",
                        "poids": [combos[i % 3] for i in range(len(mois))]})
    return res, px


def test_apports_versés_et_modes_differents():
    res, px = _donnees()
    a = bt.apports_reel(res, px, "risque_15", mode="figee", frais_ordre=0.0, ecart=0.0, seuil_ligne=0.99)
    b = bt.apports_reel(res, px, "risque_15", mode="recalculee", frais_ordre=0.0, ecart=0.0, seuil_ligne=0.99)
    # 6 apports par an de 200 € (le premier arrive avec la première révision)
    assert 3.5 * 6 * 200 <= a["verse"] <= 4 * 6 * 200 and a["verse"] == b["verse"]
    assert a["valeur_finale"] != b["valeur_finale"]                       # B suit d'autres cibles entre deux révisions
    assert set(a) >= {"total", "moitie_1", "moitie_2", "ordres_par_an", "frais_par_an", "lignes_moyenne"}


def test_rendement_pondere_par_le_temps_sans_marche():
    res, px = _donnees()
    plat = pd.DataFrame(100.0, index=px.index, columns=px.columns)        # cours constants : seuls les frais comptent
    r0 = bt.apports_reel(res, plat, "risque_15", frais_ordre=0.0, ecart=0.0, seuil_ligne=0.99)
    assert abs(r0["_indice"].iloc[-1] - 1.0) < 1e-9                       # les apports ne font pas de rendement
    r1 = bt.apports_reel(res, plat, "risque_15", frais_ordre=1.0, ecart=0.0, seuil_ligne=0.99)
    assert r1["_indice"].iloc[-1] < 1.0 and r1["frais_total"] > 0          # les frais en font perdre


def test_seuil_par_ligne_controle_aux_dates_de_recommandation():
    res, px = _donnees()
    # Deux lignes à 50 % dépassent toujours 25 % : remise à la cible de la révision à chaque recommandation (A et B pareils)
    a = bt.apports_reel(res, px, "risque_15", mode="figee", frais_ordre=0.0, ecart=0.0)
    b = bt.apports_reel(res, px, "risque_15", mode="recalculee", frais_ordre=0.0, ecart=0.0)
    assert a["ordres_par_an"] > 0 and b["verse"] == a["verse"]


def test_decision_apports_regle_ecrite_avant():
    import experiences as e
    a = {"total": {"volatilite": 0.12, "perte_max": -0.30, "rendement_net": 0.08},
         "moitie_1": {"volatilite": 0.13, "perte_max": -0.30, "rendement_net": 0.06},
         "moitie_2": {"volatilite": 0.11, "perte_max": -0.25, "rendement_net": 0.10}}
    assert e.decision_apports(a, a)["adopte"]
    pire = {**a, "moitie_1": {**a["moitie_1"], "perte_max": -0.33}}      # 3 points de perte en plus sur une moitié : refusé
    d = e.decision_apports(a, pire)
    assert not d["adopte"] and d["texte"] == "cible figée gardée pour les apports"
    assert not e.decision_apports(a, {"total": a["total"]})["adopte"]       # une moitié manquante fait échouer la règle


def test_decision_lignes_le_plus_petit_qui_passe():
    import experiences as e
    base = {"total": {"volatilite": 0.27, "perte_max": -0.45, "rendement_net": 0.12},
            "moitie_1": {"volatilite": 0.35, "perte_max": -0.45, "rendement_net": 0.15},
            "moitie_2": {"volatilite": 0.19, "perte_max": -0.34, "rendement_net": 0.10}}
    pire = {**base, "total": {**base["total"], "rendement_net": 0.11}}              # −1 point : refusé
    assert e.decision_lignes({6: pire, 8: base, 10: base, 12: base})["choix"] == 8
    assert e.decision_lignes({6: pire, 8: pire, 10: pire, 12: base})["choix"] == 12


def test_frontiere_au_plus_n_lignes():
    import portefeuille as pf
    rng = np.random.default_rng(0)
    n = 40
    B, D, mu = rng.normal(0, 0.1, (n, 3)), rng.uniform(0.01, 0.04, n), rng.uniform(0.02, 0.12, n)
    for k in (6, 12):
        assert max(int((p["w"] > 1e-6).sum()) for p in pf.frontiere_lambdas(B, D, mu, n_max=k)) <= k
