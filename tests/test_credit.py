"""Crédit (docs/METHODE.md § 4.50) : rang et fourchette sur tout l'historique gardé (≤ 10 ans), avec sa vraie première date ;
High Yield de la zone euro dans la vue d'ensemble européenne ; avertissement s'il manque."""
from types import SimpleNamespace

import numpy as np
import pandas as pd

import db
import fred
import publish
import publish_europe


def _serie(debut="2023-07-24", fin="2026-12-04", seed=0):
    dates = pd.bdate_range(debut, fin)
    v = 3.0 + np.cumsum(np.random.default_rng(seed).normal(0, 0.02, len(dates)))
    return pd.DataFrame({"date": dates, "valeur": v})


def test_stats_sur_toute_la_fenetre_avec_sa_date():
    df = _serie()
    st = publish._stats_spread(df)
    s = df["valeur"] * 100
    assert st["depuis"] == "2023-07-24"
    assert st["pct"] == float((s <= s.iloc[-1]).mean() * 100)          # rang parmi TOUS les jours, pas la dernière année
    assert st["min"] == s.min() and st["max"] == s.max()
    un_an = publish._stats_spread(df.tail(260))
    assert un_an["depuis"] > "2025-01-01" and un_an["depuis"] != st["depuis"]


def test_stats_coupees_a_dix_ans_et_ordre_indifferent():
    df = _serie("2012-01-02", "2026-12-04")
    st = publish._stats_spread(df.sample(frac=1, random_state=1))     # ordre quelconque : la base peut renvoyer en vrac
    assert "2016-12-0" in st["depuis"] and st["bp"] == df["valeur"].iloc[-1] * 100


def test_lecture_de_tout_l_historique(monkeypatch):
    lignes = [{"serie_id": "X", "date": f"2024-01-{j:02d}", "valeur": float(j)} for j in range(28, 0, -1)]
    vu = {}

    def tout(fabrique):
        vu["paginee"] = True
        return lignes
    monkeypatch.setattr(db, "_select_all", tout)
    monkeypatch.setattr(db, "get_client", lambda: SimpleNamespace(table=lambda nom: None))
    df = db.fetch_credit_spreads("X")
    assert vu.get("paginee") and len(df) == 28 and df["date"].is_monotonic_increasing


def test_vue_europeenne_avec_le_credit_de_la_zone_euro():
    snap = pd.DataFrame({"symbol": ["AI.PA", "EXSI.DE"], "is_etf": [False, True], "date": pd.Timestamp("2026-12-04"),
                         "pct_vs_ma50": [1.0, 1.0], "pct_vs_ma200": [1.0, 1.0], "chg_1d": [0.01, 0.0]})
    ov = publish_europe.ligne_overview(snap, 15.0, _serie("2023-12-06"))
    assert ov["id"] == 2 and ov["hy_spread_bp"] > 0 and 0 <= ov["hy_pct_10y"] <= 100 and ov["credit_depuis"] == "2023-12-06"
    assert ov.get("ig_spread_bp") is None                                # pas d'Investment Grade européen
    vide = publish_europe.ligne_overview(snap, 15.0, None)
    assert vide["hy_spread_bp"] is None and vide["credit_depuis"] is None


def test_credit_europe_absent_avertit(monkeypatch):
    publish.AVERTISSEMENTS.clear()
    monkeypatch.setattr(fred, "spread_europe", lambda: pd.DataFrame())
    assert publish_europe.credit_europe() is None
    monkeypatch.setattr(fred, "spread_europe", lambda: (_ for _ in ()).throw(RuntimeError("400 Bad Request")))
    assert publish_europe.credit_europe() is None
    assert sum("BAMLHE00EHYIOAS" in a for a in publish.AVERTISSEMENTS) == 2
    monkeypatch.setattr(fred, "spread_europe", lambda: _serie())
    assert len(publish_europe.credit_europe()) > 800


def test_sans_cle_fred_rien_n_est_demande(monkeypatch):
    monkeypatch.setattr(fred, "FRED_API_KEY", "")
    monkeypatch.setattr(fred, "sync_credit_spread", lambda s: (_ for _ in ()).throw(AssertionError("appel inattendu")))
    assert fred.spread_europe().empty


def test_vue_us_porte_la_date_de_la_fenetre(monkeypatch):
    monkeypatch.setattr(publish, "taux_eurusd", lambda: 1.08)          # pas de réseau
    snap = pd.DataFrame({"symbol": ["AAPL"], "is_etf": [False], "date": pd.Timestamp("2026-12-04"),
                         "pct_vs_ma50": [1.0], "pct_vs_ma200": [1.0], "chg_1d": [0.01]})
    ov = publish.ligne_overview(pd.DataFrame(), snap, {"hy": _serie(), "ig": _serie(seed=1)})
    assert ov["id"] == 1 and ov["credit_depuis"] == "2023-07-24" and ov["hy_spread_bp"] > 0 and ov["ig_spread_bp"] > 0
