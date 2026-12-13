"""Crédit (docs/METHODE.md § 4.50) : rang et fourchette sur tout l'historique gardé (≤ 10 ans), avec sa vraie première date ;
High Yield de la zone euro dans la vue d'ensemble européenne ; avertissement s'il manque."""
from types import SimpleNamespace

import numpy as np
import pandas as pd

from thesee import db
from thesee import fred
from thesee import publish
from thesee import publish_europe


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
    publish.avertissements().clear()
    monkeypatch.setattr(fred, "spread_europe", lambda: pd.DataFrame())
    assert publish_europe.credit_europe() is None
    monkeypatch.setattr(fred, "spread_europe", lambda: (_ for _ in ()).throw(RuntimeError("400 Bad Request")))
    assert publish_europe.credit_europe() is None
    assert sum("BAMLHE00EHYIOAS" in a for a in publish.avertissements()) == 2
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


def test_centiles_credit_par_cran():
    """§ 4.69 : crans courts et « serie » sur le High Yield, 5/10/20 ans sur l'écart Baa ; « serie » = l'ancien hy_pct_10y."""
    hy, baa = _serie("2023-07-24"), _serie("2005-01-03", seed=2)
    c = publish.centiles_credit(hy, baa)
    assert list(c) == ["6m", "1a", "serie", "5a", "10a", "20a"]
    assert c["serie"]["pct"] == publish._stats_spread(hy)["pct"] and c["serie"]["depuis"] == "2023-07-24"
    assert c["6m"]["serie"] == "hy" and "2026-06" in c["6m"]["depuis"]
    assert c["5a"]["serie"] == "baa" and c["5a"]["depuis"].startswith("2021-12")
    assert c["20a"]["depuis"].startswith("2006-12") and c["20a"]["bp"] == baa["valeur"].iloc[-1] * 100
    s = baa["valeur"] * 100
    dix = s[baa["date"] >= baa["date"].max() - pd.Timedelta(days=3652)]
    assert c["10a"]["pct"] == float((dix <= s.iloc[-1]).mean() * 100)
    assert publish.centiles_credit(hy, None).keys() == {"6m", "1a", "serie"}        # sans Baa : crans courts seulement
    assert publish.centiles_credit(None, None) == {}


def test_vues_avec_les_crans_du_credit(monkeypatch):
    monkeypatch.setattr(publish, "taux_eurusd", lambda: None)               # pas de réseau dans les tests
    snap = pd.DataFrame({"date": ["2026-12-04"], "is_etf": [False], "pct_vs_ma50": [1.0], "pct_vs_ma200": [1.0], "chg_1d": [0.5]})
    ov = publish.ligne_overview(pd.DataFrame(), snap, {"hy": _serie(), "ig": _serie(seed=1), "baa": _serie("2005-01-03", seed=2)})
    assert set(ov["credit_horizons"]) == {"6m", "1a", "serie", "5a", "10a", "20a"}
    assert ov["credit_horizons"]["serie"]["pct"] == ov["hy_pct_10y"]
    eu = publish_europe.ligne_overview(snap, 15.0, _serie("2023-12-06"), _serie("2005-01-03", seed=2))
    assert eu["credit_horizons"]["serie"]["depuis"] == "2023-12-06" and eu["credit_horizons"]["20a"]["serie"] == "baa"
    assert publish_europe.ligne_overview(snap, 15.0, None, None)["credit_horizons"] is None
