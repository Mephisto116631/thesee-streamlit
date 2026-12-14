"""METHODE § 4.52 : Z-Score d'Altman depuis les comptes SEC, filtre de détresse suspendu, essai examen_detresse."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt
from labo import experiences as xp
from thesee import fondamentaux_sec as fsec
from thesee import portefeuille as pf


def test_formule_d_altman():
    # A = 0,1 ; B = 0,25 ; C = 0,12 ; D = 0,5 ; E = 0,8 (mêmes valeurs que le test Alpha Vantage)
    z = fsec.z_altman(1000.0, 300.0, 200.0, 250.0, 120.0, 800.0, 300.0, 600.0)
    assert z == pytest.approx(0.12 + 0.35 + 0.396 + 0.3 + 0.8)


@pytest.mark.parametrize("args", [
    (1000.0, np.nan, 200.0, 250.0, 120.0, 800.0, 300.0, 600.0),    # composante manquante : pas imputée
    (0.0, 300.0, 200.0, 250.0, 120.0, 800.0, 300.0, 600.0),        # actif nul
    (1000.0, 300.0, 200.0, 250.0, 120.0, 800.0, 300.0, 0.0),       # pas de dettes
    (1000.0, 300.0, 200.0, 250.0, 120.0, 800.0, 1e9, 600.0),       # hors [−20 ; 150] : erreur d'unité
])
def test_pas_de_score(args):
    assert np.isnan(fsec.z_altman(*args))


def _f(end, val, filed, start=None, form="10-K"):
    e = {"end": end, "val": val, "filed": filed, "form": form}
    if start:
        e["start"] = start
    return e


def _faits(sans_exploitation=False, sans_passifs=False, fin="2026-06-30", publie="2026-08-01"):
    debut = str((pd.Timestamp(fin) - pd.Timedelta(days=364)).date())
    inst = lambda v: {"units": {"USD": [_f(fin, v, publie, form="10-Q")]}}
    ann = lambda v: {"units": {"USD": [_f(fin, v, publie, start=debut)]}}
    g = {"Assets": inst(1000.0), "AssetsCurrent": inst(300.0), "LiabilitiesCurrent": inst(200.0),
         "RetainedEarningsAccumulatedDeficit": inst(250.0), "StockholdersEquity": inst(400.0),
         "Revenues": ann(800.0), "NetIncomeLoss": ann(80.0),
         "EarningsPerShareDiluted": {"units": {"USD/shares": [_f(fin, 8.0, publie, start=debut)]}}}
    if not sans_passifs:
        g["Liabilities"] = inst(600.0)
    if sans_exploitation:
        g["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"] = ann(100.0)
        g["InterestExpense"] = ann(20.0)
    else:
        g["OperatingIncomeLoss"] = ann(120.0)
    return {"facts": {"us-gaap": g}}


def _extraire(**k):
    return pd.concat([fsec.extraire(_faits(**k), "AAA"), fsec.extraire(_faits(**k), "BNK")], ignore_index=True)


def test_score_du_jour_et_secteur_financier():
    faits = _extraire()
    # 10 actions implicites (80 / 8) × 30 $ = 300 de capitalisation
    z = fsec.zscore_actuel(faits, pd.Series({"AAA": 30.0, "BNK": 30.0}), {"AAA": "Industrials", "BNK": "Financials"},
                           aujourd_hui="2026-12-07").set_index("symbol")["z_score"]
    assert list(z.index) == ["AAA"]                                   # pas de score pour une banque
    assert z["AAA"] == pytest.approx(1.966)


def test_replis_resultat_avant_impot_et_dettes():
    faits = _extraire(sans_exploitation=True, sans_passifs=True)
    z = fsec.zscore_actuel(faits, pd.Series({"AAA": 30.0}), {"AAA": "Utilities"}, aujourd_hui="2026-12-07")
    # EBIT = 100 + 20 = 120 ; dettes = 1000 − 400 = 600 : même score
    assert z["z_score"].iloc[0] == pytest.approx(1.966)


def test_comptes_trop_vieux():
    faits = _extraire(fin="2025-06-30", publie="2025-08-01")
    z = fsec.zscore_actuel(faits, pd.Series({"AAA": 30.0}), {"AAA": "Industrials"}, aujourd_hui="2026-12-07")
    assert z.empty                                                    # bilan de plus de 15 mois


def test_score_historique_sans_information_future():
    faits = _extraire()
    dates = pd.DatetimeIndex(["2026-07-15", "2026-08-15"])
    px = pd.DataFrame({"AAA": [30.0, 30.0], "BNK": [30.0, 30.0]}, index=dates)
    faits = pd.concat([faits, pd.DataFrame({"symbol": ["AAA"], "variable": ["actions"], "end": [pd.Timestamp("2026-06-30")],
                                            "filed": [pd.Timestamp("2026-08-01")], "val": [10.0]})], ignore_index=True)
    z = fsec.zscore_historique(faits, px, None, dates, {"AAA": "Industrials", "BNK": "Financials"})
    assert set(z["symbol"]) == {"AAA"}
    z = z.set_index("date")["z_score"]
    assert np.isnan(z.loc["2026-07-15"])                              # comptes publiés le 1er août
    assert z.loc["2026-08-15"] == pytest.approx(1.966)


def test_filtre_suspendu_puis_actif(monkeypatch):
    snap = pd.DataFrame({"symbol": ["A", "B", "C"], "secteur": ["Utilities", "Financials", "Industrials"],
                         "z_score": [1.0, 0.6, 3.0]})
    assert list(pf.hors_detresse(snap)["symbol"]) == ["A", "B", "C"]  # § 4.52 : rien n'est écarté avant le verdict
    monkeypatch.setattr(pf, "FILTRE_DETRESSE", True)
    assert list(pf.hors_detresse(snap)["symbol"]) == ["B", "C"]


def test_exclus_a_la_derniere_date_connue():
    z = pd.DataFrame({"date": pd.to_datetime(["2020-01-03", "2020-01-03", "2020-01-10"]), "symbol": ["A", "B", "A"],
                      "z_score": [1.0, 2.5, 3.0]})
    ex = xp.exclus_detresse(z)
    cles = sorted(ex)
    assert bt.exclus_a_date(ex, cles, "2020-01-02") == set()          # rien avant la première date
    assert bt.exclus_a_date(ex, cles, "2020-01-08") == {"A"}
    assert bt.exclus_a_date(ex, cles, "2020-01-31") == {"A"}          # le 10 : A n'est plus sous 1,81, aucune clé


def _cas(vol=0.15, perte=-0.30, rend=0.10):
    base = {"volatilite": 0.15, "perte_max": -0.30, "rendement_net": 0.10}
    return {"sans_filtre": base, "avec_filtre": {"volatilite": vol, "perte_max": perte, "rendement_net": rend}}


@pytest.mark.parametrize("cas, n, garde, echec", [
    ({"sharpe_max": _cas(), "risque_15": _cas()}, 5, True, None),
    ({"sharpe_max": _cas(vol=0.154, perte=-0.315, rend=0.096), "risque_15": _cas()}, 5, True, None),   # dans les tolérances
    ({"sharpe_max": _cas(), "risque_15": _cas()}, 0.5, False, "R0_ecarte_des_titres"),
    ({"sharpe_max": _cas(vol=0.156), "risque_15": _cas()}, 5, False, "R1_volatilite_sharpe_max"),
    ({"sharpe_max": _cas(), "risque_15": _cas(perte=-0.33)}, 5, False, "R2_perte_max_risque_15"),
    ({"sharpe_max": _cas(rend=0.094), "risque_15": _cas()}, 5, False, "R3_rendement_sharpe_max"),
])
def test_regles_de_decision(cas, n, garde, echec):
    d = xp.decision_detresse(cas, n)
    assert d["filtre_garde"] is garde
    if echec:
        assert d["regles"][echec] is False and echec in d["texte"]


def _donnees():
    """Marché simulé (comme tests/test_examen_risque.py)."""
    rng = np.random.default_rng(5)
    n, jours = 52, 2300                # au moins 50 membres par date (backtest)
    dates = pd.bdate_range("2008-01-02", periods=jours)
    marche = rng.normal(0.0003, 0.01, jours)
    rows = []
    for i in range(n):
        niveau = np.repeat(rng.uniform(0.005, 0.03, jours // 250 + 1), 250)[:jours]
        px = 100 * np.cumprod(1 + (0.6 + i / n) * marche + rng.normal(0, 1, jours) * niveau)
        rows += [{"symbol": f"T{i:02d}", "date": d, "close": p, "volume": 1e6 * (1 + i)} for d, p in zip(dates, px)]
    rows += [{"symbol": "SPY", "date": d, "close": p, "volume": 1e7} for d, p in zip(dates, 100 * np.cumprod(1 + marche))]
    return pd.DataFrame(rows), [f"T{i:02d}" for i in range(n)]


def test_backtest_ecarte_les_titres_de_la_base_sans_detresse():
    raw, syms = _donnees()
    exclus = {pd.Timestamp("2008-01-01"): {"T00", "T01", "T02"}}
    res = bt.backtest(raw, syms, None, debut="2012-01-01", pas_semaines=26, base=["sp500", "sp500_sans_detresse"],
                      variantes=["hist_3a"], portefeuilles={"sharpe_max": None}, garder_poids=True, exclus=exclus)
    r = res[res["portefeuille"] == "sharpe_max"]
    n = r.groupby("base")["n_candidats"].first()
    assert n["sp500"] - n["sp500_sans_detresse"] == 3
    poids = r[r["base"] == "sp500_sans_detresse"]["poids"]
    assert all(not ({"T00", "T01", "T02"} & set(p)) for p in poids)
