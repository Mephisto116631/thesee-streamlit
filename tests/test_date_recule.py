"""Garde-fou § 4.41 : la date des données publiées ne recule jamais (Yahoo sert parfois une version plus ancienne)."""
from types import SimpleNamespace

import pandas as pd
import pytest

from thesee import fred
from thesee import passage
from thesee import publish
from thesee import publish_europe
from thesee.marches import EU
from tests.test_europe import _zone_euro


class _Requete:
    def __init__(self, client, nom):
        self.client, self.nom, self.id = client, nom, None

    def eq(self, col, val):
        if col == "id":
            self.id = val
        return self

    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        if self.client.erreur:
            raise ConnectionError("réseau")
        if self.nom == "market_overview" and self.id in self.client.dates:
            return SimpleNamespace(data=[{"date": self.client.dates[self.id]}])
        return SimpleNamespace(data=[])


class _Client:
    def __init__(self, dates, erreur=False):
        self.dates, self.erreur = dates, erreur

    def table(self, nom):
        return _Requete(self, nom)


@pytest.fixture
def base(monkeypatch):
    etat = {"dates": {}, "ecrit": [], "erreur": False}
    monkeypatch.setattr(publish.db, "get_client", lambda: _Client(etat["dates"], etat["erreur"]))
    monkeypatch.setattr(publish.db, "upsert_rows",
                        lambda table, records, on_conflict, chunk_size=500: etat["ecrit"].append(table))
    monkeypatch.setattr(publish.db, "delete_in", lambda table, col, vals: etat["ecrit"].append(table))
    monkeypatch.setattr(publish.db, "progression", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(fred, "taux_sans_risque", lambda *serie: None)
    monkeypatch.setattr(publish, "taux_eurusd", lambda: None)               # pas de réseau dans les tests (Yahoo, STOXX)
    monkeypatch.setattr(publish_europe, "mesure_vol_zone", lambda: None)
    publish.avertissements().clear()
    return etat


def test_date_plus_ancienne_que_la_publiee(base):
    base["dates"][1] = "2026-12-04"
    assert publish.date_recule("2026-12-03", 1) == "2026-12-04"


@pytest.mark.parametrize("recue", ["2026-12-04", "2026-12-05"])
def test_date_egale_ou_plus_recente(base, recue):
    base["dates"][1] = "2026-12-04"
    assert publish.date_recule(recue, 1) is None


def test_chaque_marche_juge_a_part(base):
    base["dates"].update({1: "2026-12-04", 2: "2026-12-02"})
    assert publish.date_recule("2026-12-03", 1) == "2026-12-04"
    assert publish.date_recule("2026-12-03", 2) is None


def test_date_publiee_illisible_ne_bloque_pas(base):
    assert publish.date_recule("2026-12-03", 1) is None          # table vide : première publication
    base["erreur"] = True
    assert publish.date_recule("2026-12-03", 1) is None          # erreur réseau


def test_publier_us_ne_remplace_rien_si_la_date_recule(base, monkeypatch):
    base["dates"][1] = "2026-12-04"
    snap = pd.DataFrame({"symbol": ["AAPL", "MSFT"], "date": ["2026-12-03", "2026-12-03"], "secteur": ["IT", "IT"]})
    monkeypatch.setattr(publish, "construire_snapshot", lambda data, univers: snap)
    res = publish.publier({"market_data_raw": pd.DataFrame(), "macro_data_raw": pd.DataFrame()}, pd.DataFrame(), {})
    assert base["ecrit"] == []
    assert res["date_reculee"] == "2026-12-04" and res["portefeuille"] == 0
    assert any("2026-12-03" in a and "2026-12-04" in a and "rien n'est remplacé" in a for a in publish.avertissements())


def test_publier_europe_ne_remplace_rien_si_la_date_recule(base, monkeypatch):
    raw, univers = _zone_euro()
    base["dates"][EU.reco_id] = "2026-12-04"                      # bien après la fin des données synthétiques (2022)

    def sync(tickers, table, cle_long=None, progression=True):
        passage.courant().historique_long[cle_long or table] = raw
        return raw

    monkeypatch.setattr(publish_europe.dp, "_sync_incremental", sync)
    res = publish_europe.publier_europe(pd.DataFrame(columns=["symbol", "date", "close"]), univers)
    assert base["ecrit"] == []
    assert res["date_reculee"] == "2026-12-04"
    assert any(a.startswith("Europe") and "rien n'est remplacé" in a for a in publish.avertissements())


def test_publier_europe_normal_quand_la_date_avance(base, monkeypatch):
    raw, univers = _zone_euro()
    base["dates"][EU.reco_id] = "2020-01-02"

    def sync(tickers, table, cle_long=None, progression=True):
        passage.courant().historique_long[cle_long or table] = raw
        return raw

    monkeypatch.setattr(publish_europe.dp, "_sync_incremental", sync)
    res = publish_europe.publier_europe(pd.DataFrame(columns=["symbol", "date", "close"]), univers)
    assert "titres_snapshot_eu" in base["ecrit"] and "portefeuille_recommande" in base["ecrit"]
    assert "date_reculee" not in res
