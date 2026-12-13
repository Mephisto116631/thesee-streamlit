"""Apports réguliers (docs/METHODE.md § 4.70) : cible figée (A) ou recalculée (B), sans réseau."""
import numpy as np
import pandas as pd

from labo import backtest_risque as bt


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
    from labo import experiences as e
    a = {"total": {"volatilite": 0.12, "perte_max": -0.30, "rendement_net": 0.08},
         "moitie_1": {"volatilite": 0.13, "perte_max": -0.30, "rendement_net": 0.06},
         "moitie_2": {"volatilite": 0.11, "perte_max": -0.25, "rendement_net": 0.10}}
    assert e.decision_apports(a, a)["adopte"]
    pire = {**a, "moitie_1": {**a["moitie_1"], "perte_max": -0.33}}      # 3 points de perte en plus sur une moitié : refusé
    d = e.decision_apports(a, pire)
    assert not d["adopte"] and d["texte"] == "cible figée gardée pour les apports"
    assert not e.decision_apports(a, {"total": a["total"]})["adopte"]       # une moitié manquante fait échouer la règle


def test_decision_lignes_le_plus_petit_qui_passe():
    from labo import experiences as e
    base = {"total": {"volatilite": 0.27, "perte_max": -0.45, "rendement_net": 0.12},
            "moitie_1": {"volatilite": 0.35, "perte_max": -0.45, "rendement_net": 0.15},
            "moitie_2": {"volatilite": 0.19, "perte_max": -0.34, "rendement_net": 0.10}}
    pire = {**base, "total": {**base["total"], "rendement_net": 0.11}}              # −1 point : refusé
    assert e.decision_lignes({6: pire, 8: base, 10: base, 12: base})["choix"] == 8
    assert e.decision_lignes({6: pire, 8: pire, 10: pire, 12: base})["choix"] == 12


def test_frontiere_au_plus_n_lignes():
    from thesee import portefeuille as pf
    rng = np.random.default_rng(0)
    n = 40
    B, D, mu = rng.normal(0, 0.1, (n, 3)), rng.uniform(0.01, 0.04, n), rng.uniform(0.02, 0.12, n)
    for k in (6, 12):
        assert max(int((p["w"] > 1e-6).sum()) for p in pf.frontiere_lambdas(B, D, mu, n_max=k)) <= k


# --- § 4.73 : apports sur k lignes, actions entières -------------------------------------------------------------------------

def test_achats_argent_neuf_sur_k_lignes():
    cible = {"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}
    detenu = {"A": 0.0, "B": 30.0, "C": 50.0}                    # manques 60, 30, 10 pour un apport de 100
    tout = bt.achats_argent_neuf(detenu, cible, 100.0)
    assert set(tout) == {"A", "B", "C"}
    deux = bt.achats_argent_neuf(detenu, cible, 100.0, n_lignes=2)  # 60 + 30 < 100 : le reste aux mêmes 2 lignes, selon les poids
    assert set(deux) == {"A", "B"} and abs(deux["A"] - 65.0) < 1e-9 and abs(deux["B"] - 35.0) < 1e-9
    un = bt.achats_argent_neuf(detenu, cible, 100.0, n_lignes=1)
    assert set(un) == {"A"} and abs(un["A"] - 100.0) < 1e-9
    petit = bt.achats_argent_neuf(detenu, cible, 50.0, n_lignes=2)  # manques plus grands que l'apport : au prorata
    assert set(petit) == {"A", "B"} and abs(sum(petit.values()) - 50.0) < 1e-9 and petit["A"] > petit["B"]


def test_prix_nominaux_corrige_les_divisions():
    jours = pd.bdate_range("2020-01-01", periods=6)
    raw = pd.DataFrame({"date": list(jours) * 2, "symbol": ["X"] * 6 + ["Y"] * 6, "close": [50.0] * 6 + [10.0] * 6})
    splits = pd.DataFrame({"symbol": ["X", "Y"], "date": [jours[3], jours[4]], "ratio": [2.0, 0.1]})
    p = bt.prix_nominaux(raw, splits)
    assert list(p["X"]) == [100.0] * 3 + [50.0] * 3                # une action devient deux le 4e jour : avant, elle valait 100
    assert np.allclose(p["Y"], [1.0] * 4 + [10.0] * 2)             # regroupement de 10 actions en 1 le 5e jour
    assert bt.prix_nominaux(raw, None).equals(raw.pivot_table(index="date", columns="symbol", values="close"))


def test_en_actions_entieres_comme_l_appli():
    inv, reste = bt.en_actions_entieres({"A": 250.0, "B": 100.0}, {"A": 100.0, "B": 30.0}, 350.0)
    # 2 A (200 €) et 3 B (90 €) ; reliquat 60 € : A n'est plus abordable, B est encore en retard de 10 € : une B de plus
    assert inv == {"A": 200.0, "B": 120.0} and abs(reste - 30.0) < 1e-9
    inv, reste = bt.en_actions_entieres({"A": 50.0, "C": 50.0}, {"A": 100.0, "C": float("nan")}, 99.0)
    assert inv == {} and reste == 99.0                              # trop cher pour le budget, ou sans prix : rien n'est acheté
    inv, reste = bt.en_actions_entieres({"A": 50.0}, {"A": 100.0}, 100.0)
    assert inv == {"A": 100.0} and reste == 0.0                     # comme l'appli : une action au-delà du montant prévu, si le budget suffit


def _donnees_6():
    jours = pd.bdate_range("2014-01-01", "2017-12-31")
    rng = np.random.default_rng(1)
    noms = ["A", "B", "C", "D", "E", "F"]
    px = pd.DataFrame({s: 40 * np.cumprod(1 + rng.normal(0.0003, 0.012, len(jours))) for s in noms}, index=jours)
    mois = pd.date_range("2014-01-01", "2017-12-01", freq="MS")
    res = pd.DataFrame({"date": mois, "portefeuille": "risque_15", "variante": "hybride", "base": "sp500",
                        "poids": [{s: 1 / 6 for s in noms}] * len(mois)})
    return res, px


def test_apports_sur_k_lignes_moins_d_ordres():
    res, px = _donnees_6()
    tout = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99)
    deux = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, n_lignes=2)
    assert deux["n_lignes"] == 2 and deux["verse"] == tout["verse"]
    assert deux["ordres_par_an"] < tout["ordres_par_an"] and deux["frais_total"] < tout["frais_total"]
    assert deux["ecart_cible_moyen"] >= tout["ecart_cible_moyen"] - 1e-9


def test_apports_en_actions_entieres():
    res, px = _donnees_6()
    frac = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99)
    ent = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, prix_entiers=px)
    assert ent["entieres"] and not frac["entieres"] and ent["verse"] == frac["verse"]
    assert frac["liquide_moyen"] == 0.0 and 0.0 < ent["liquide_moyen"] < 0.5
    assert ent["ecart_cible_moyen"] > frac["ecart_cible_moyen"]


def test_actions_entieres_cours_constants_et_actions_trop_cheres():
    res, px = _donnees_6()
    # Cours constants, sans frais : les espèces ne rapportent rien, les actions ne bougent pas : rendement nul
    plat = pd.DataFrame(40.0, index=px.index, columns=px.columns)
    r = bt.apports_reel(res, plat, "risque_15", frais_ordre=0.0, ecart=0.0, seuil_ligne=0.99, prix_entiers=plat)
    assert abs(r["_indice"].iloc[-1] - 1.0) < 1e-9
    # Actions à 1 000 € : rien d'achetable au premier apport ; l'argent attend, sans apport supplémentaire chaque jour
    cher = pd.DataFrame(1000.0, index=px.index, columns=px.columns)
    r2 = bt.apports_reel(res, cher, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, prix_entiers=cher)
    assert r2["verse"] == r["verse"]
    assert r2["liquide_moyen"] > r["liquide_moyen"]


def test_coupure_des_moities():
    res, px = _donnees_6()
    a = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99)
    b = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, coupure="2016-06-30")
    assert a["coupure"] == "2015-12-31" and b["coupure"] == "2016-06-30"
    assert a["total"] == b["total"] and a["moitie_1"] != b["moitie_1"]


def test_decision_k_lignes_le_plus_petit_qui_passe():
    from labo import experiences as e
    base = {"total": {"volatilite": 0.27, "perte_max": -0.45, "rendement_net": 0.12},
            "moitie_1": {"volatilite": 0.35, "perte_max": -0.45, "rendement_net": 0.15},
            "moitie_2": {"volatilite": 0.19, "perte_max": -0.34, "rendement_net": 0.10}}
    pire = {**base, "moitie_2": {**base["moitie_2"], "rendement_net": 0.09}}     # −1 point sur une moitié : refusé
    assert e.decision_k_lignes({"toutes": base, 2: base, 3: base}, "toutes")["choix"] == 2
    assert e.decision_k_lignes({"toutes": base, 2: pire, 3: base}, "toutes")["choix"] == 3
    d = e.decision_k_lignes({"toutes": base, 2: pire, 3: pire}, "toutes")
    assert d["choix"] is None and "aucun k" in d["texte"]
    per = (("2011-2026", "total"), ("2011-2018", "moitie_1"), ("2019-2026", "moitie_2"))
    assert e.decision_k_lignes({"E": base, 2: base, 3: pire}, "E", periodes=per)["choix"] == 2


def test_comparer_backtests_et_ia():
    from labo import experiences as e
    d = pd.to_datetime(["2020-01-01", "2020-02-01"])
    ra = pd.DataFrame({"date": d, "portefeuille": "p", "variante": "hybride", "poids": [{"A": 0.5, "B": 0.5}, {"A": 1.0}]})
    rb = ra.assign(poids=[{"A": 0.5, "B": 0.5}, {"A": 0.6, "B": 0.4}])
    assert e.comparer_backtests(ra, ra, "p", "p")["dates_differentes"] == 0
    c = e.comparer_backtests(ra, rb, "p", "p")
    assert c["dates_differentes"] == 1 and c["premiere"] == "2020-02-01" and abs(c["ecart_max"] - 0.4) < 1e-12
    pa = pd.DataFrame({"date": d, "symbol": "A", "rang_ia": [0.2, 0.8]})
    assert e.comparer_ia(pa, pa)["dates_differentes"] == 0
    assert e.comparer_ia(pa, pa.assign(rang_ia=[0.2, 0.7]))["premiere"] == "2020-02-01"


def test_decision_rythme_le_moins_d_ordres_qui_passe():
    from labo import experiences as e
    base = {"total": {"volatilite": 0.21, "perte_max": -0.38, "rendement_net": 0.22},
            "moitie_1": {"volatilite": 0.20, "perte_max": -0.27, "rendement_net": 0.10},
            "moitie_2": {"volatilite": 0.22, "perte_max": -0.38, "rendement_net": 0.36}}
    per = (("2011-2026", "total"), ("2011-2018", "moitie_1"), ("2019-2026", "moitie_2"))
    pire = {**base, "moitie_1": {**base["moitie_1"], "rendement_net": 0.08}}
    m = {"G2": {**base, "ordres_par_an": 40}, "G4": {**base, "ordres_par_an": 30}, "G6": {**base, "ordres_par_an": 25}}
    assert e.decision_rythme(m, per)["choix"] == "G6"
    assert e.decision_rythme({**m, "G6": {**pire, "ordres_par_an": 25}}, per)["choix"] == "G4"
    assert e.decision_rythme({**m, "G4": pire, "G6": pire}, per)["choix"] is None


def test_apports_groupes_meme_total():
    res, px = _donnees_6()
    a = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, prix_entiers=px, n_lignes=2)
    b = bt.apports_reel(res, px, "risque_15", frais_ordre=1.0, seuil_ligne=0.99, prix_entiers=px, n_lignes=2,
                        apport=400.0, mois_apports=(1, 5, 9))
    assert abs(a["verse"] - b["verse"]) <= 400 and b["ordres_par_an"] < a["ordres_par_an"]
