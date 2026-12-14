"""Suivi réel du portefeuille conseillé depuis la révision (docs/METHODE.md § 4.44)."""
import numpy as np
import pandas as pd
import pytest

from thesee import db
from thesee import portefeuille as pf
from thesee import publish


def _raw(jours=900, seed=3):
    """Deux titres et un indice, cours quotidiens ; T1 verse un dividende (cours ajusté ≠ cours de clôture)."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=jours)
    rows = []
    for s, mu in (("SPY", 0.0003), ("T0", 0.0005), ("T1", 0.0002)):
        p = 100 * np.cumprod(1 + rng.normal(mu, 0.01, jours))
        adj = p * (0.98 if s == "T1" else 1.0)            # T1 : avant le dernier jour, cours ajusté plus bas (dividende)
        adj[-1] = p[-1]
        rows += [{"symbol": s, "date": d, "close": c, "adj_close": a} for d, c, a in zip(dates, p, adj)]
    return pd.DataFrame(rows), dates


def test_rentabilites_depuis_la_revision_cours_ajustes():
    raw, dates = _raw()
    d0 = dates[-11]
    s = pf.suivi_depuis(raw, d0, "SPY")
    adj = raw.pivot_table(index="date", columns="symbol", values="adj_close")
    assert s["date"] == d0.date().isoformat() and s["date_fin"] == dates[-1].date().isoformat()
    assert s["seances"] == 10
    assert s["indice"] == pytest.approx(adj["SPY"].iloc[-1] / adj["SPY"].loc[d0] - 1)
    assert s["rendements"]["T1"] == pytest.approx(adj["T1"].iloc[-1] / adj["T1"].loc[d0] - 1, rel=1e-5)   # dividende compris
    assert "SPY" not in s["rendements"]
    assert 0.1 < s["vol_indice"] < 0.2                     # 1 % par jour ≈ 16 % par an
    assert "change" not in s


def test_revision_un_jour_ferie_et_variation_du_dollar():
    raw, dates = _raw()
    ferie = dates[-6] + pd.Timedelta(days=1) if dates[-6].weekday() < 4 else dates[-6]
    raw = raw[raw["date"] != ferie]
    v = pd.Series(np.linspace(0.90, 0.99, len(dates)), index=dates)
    s = pf.suivi_depuis(raw, ferie, "SPY", v)
    d0 = pd.Timestamp(s["date"])
    assert d0 < ferie                                       # la clôture d'avant
    assert s["change"] == pytest.approx(v.iloc[-1] / v.asof(d0) - 1)


def test_aucune_seance_depuis_la_revision():
    raw, dates = _raw()
    assert pf.suivi_depuis(raw, dates[-1], "SPY") is None
    assert pf.suivi_depuis(raw, dates[0] - pd.Timedelta(days=3), "SPY") is None   # avant tout cours
    assert pf.suivi_depuis(raw, dates[-5], "INCONNU") is None


def test_titre_sans_cours_depuis_la_revision_absent():
    raw, dates = _raw()
    d0 = dates[-11]
    raw = raw[~((raw["symbol"] == "T0") & (raw["date"] > d0))]
    s = pf.suivi_depuis(raw, d0, "SPY")
    assert "T0" not in s["rendements"] and "T1" in s["rendements"]   # l'appli le compte à 0 et le signale


class _Client:
    def __init__(self, donnees, erreur=False):
        self.donnees, self.erreur = donnees, erreur

    def table(self, nom):
        if self.erreur:
            raise RuntimeError("base injoignable")
        client = self

        class Q:
            def __getattr__(self, _):
                return lambda *a, **k: self

            def execute(self):
                return type("R", (), {"data": client.donnees.get(nom, [])})()
        return Q()


def test_ajouter_suivi_deux_revisions_et_couverture_du_labo(monkeypatch):
    raw, dates = _raw()
    revs = [{"date": dates[-4].date().isoformat()}, {"date": dates[-130].date().isoformat()}]
    labo = [{"lot": "2026-12-06", "moyennes": {"21": 0.89, "63": 0.88, "126": 0.86}, "debut": "2006-02-01"}]
    monkeypatch.setattr(db, "get_client", lambda: _Client({"revisions_portefeuille": revs, "experiences": labo}))
    publish.avertissements().clear()
    reco = {"univers_facteurs": {"symbols": ["T0", "T1"]}}
    eurusd = pd.Series(np.linspace(1.10, 1.05, len(dates)), index=dates)
    publish.ajouter_suivi(reco, raw, "revisions_portefeuille", "SPY", eurusd)
    s = reco["univers_facteurs"]["suivi"]
    assert s["indice"] == "SPY" and [r["seances"] for r in s["revisions"]] == [3, 129]
    assert s["revisions"][0]["change"] > 0                  # EUR/USD baisse : le dollar vaut plus d'euros
    assert s["couverture"]["parts"]["63"] == 0.88
    assert publish.avertissements() == []


def test_ajouter_suivi_sans_seance_sans_labo_et_en_panne(monkeypatch):
    raw, dates = _raw()
    monkeypatch.setattr(db, "get_client", lambda: _Client({"revisions_portefeuille": [{"date": dates[-1].date().isoformat()}]}))
    reco = {"univers_facteurs": {"symbols": ["T0"]}}
    publish.ajouter_suivi(reco, raw, "revisions_portefeuille", "SPY")
    assert "suivi" not in reco["univers_facteurs"]          # révision du jour : rien à suivre encore
    monkeypatch.setattr(db, "get_client", lambda: _Client({"revisions_portefeuille": [{"date": dates[-3].date().isoformat()}]}))
    publish.ajouter_suivi(reco, raw, "revisions_portefeuille", "SPY")
    assert reco["univers_facteurs"]["suivi"]["couverture"] is None   # examen pas encore lancé
    publish.avertissements().clear()
    monkeypatch.setattr(db, "get_client", lambda: _Client({}, erreur=True))
    reco = {"univers_facteurs": {"symbols": ["T0"]}}
    publish.ajouter_suivi(reco, raw, "revisions_portefeuille", "SPY")
    assert "suivi" not in reco["univers_facteurs"] and len(publish.avertissements()) == 1
