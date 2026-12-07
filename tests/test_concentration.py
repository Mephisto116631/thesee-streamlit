"""§ 4.55 : poids estimé de chaque secteur dans le S&P 500, repère de la ligne « Concentration » du portefeuille."""

import pandas as pd
import pytest

import publish


def _snap():
    return pd.DataFrame([
        {"symbol": "AAA", "secteur": "Tech", "indice": "S&P 500", "is_etf": False, "close": 100.0},
        {"symbol": "GOOGL", "secteur": "Comm", "indice": "S&P 500", "is_etf": False, "close": 50.0},
        {"symbol": "GOOG", "secteur": "Comm", "indice": "S&P 500", "is_etf": False, "close": 52.0},
        {"symbol": "CCC", "secteur": "Santé", "indice": "S&P 500", "is_etf": False, "close": 20.0},
        {"symbol": "MID", "secteur": "Tech", "indice": "S&P MidCap 400", "is_etf": False, "close": 10.0},   # hors indice
        {"symbol": "XLK", "secteur": "Tech", "indice": "S&P 500", "is_etf": True, "close": 200.0},          # ETF : exclu
    ])


def test_poids_par_secteur_societe_a_deux_symboles_comptee_une_fois():
    snap = _snap()
    n = pd.Series({"AAA": 10.0, "GOOGL": 10.0, "GOOG": 10.0, "CCC": 25.0, "MID": 1000.0, "XLK": 1000.0})
    poids, couv = publish.poids_secteurs_indice(snap.set_index("symbol")["close"], n, snap)
    assert couv == 1.0
    # AAA 1000, Alphabet une fois au cours moyen 51 × 10 = 510, CCC 500 ; total 2010
    assert poids["Tech"] == pytest.approx(1000 / 2010)
    assert poids["Comm"] == pytest.approx(510 / 2010)
    assert poids["Santé"] == pytest.approx(500 / 2010)
    assert sum(poids.values()) == pytest.approx(1.0)


def test_pas_de_repere_si_trop_peu_de_capitalisations():
    snap = _snap()
    n = pd.Series({"AAA": 10.0, "GOOGL": 10.0})            # 2 membres sur 4 : 50 % < 90 %
    poids, couv = publish.poids_secteurs_indice(snap.set_index("symbol")["close"], n, snap)
    assert poids == {} and couv == pytest.approx(0.5)
    assert publish.poids_secteurs_indice(snap.set_index("symbol")["close"], n, snap.iloc[0:0]) == ({}, 0.0)
