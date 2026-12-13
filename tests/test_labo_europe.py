"""Laboratoire européen (docs/METHODE.md § 4.47) : indice remis, routage, contexte européen, faisceau des signaux de cours,
taux sans risque du backtest."""
import numpy as np
import pandas as pd
import pytest

from labo import backtest_risque as bt
from labo import experiences as xp
from labo import faisceau as fa
from thesee import modele_horizon as mh
from thesee import portefeuille as pf
from thesee.marches import EU


class _Requete:
    def __init__(self, data):
        self.data = data

    def select(self, *a, **k):
        return self

    def execute(self):
        return self


class _Cli:
    def __init__(self, tables):
        self.tables = tables

    def table(self, nom):
        return _Requete(self.tables.get(nom, []))


def test_indice_remis_meme_en_cas_d_erreur():
    assert mh.indice() == "SPY"
    with pytest.raises(RuntimeError):
        with xp.sur_le_marche(EU):
            assert mh.indice() == "EXSI.DE"
            raise RuntimeError("échec au milieu du passage")
    assert mh.indice() == "SPY"


def test_noms_europeens_connus_et_dans_toutes():
    assert xp.choisir_experiences("examen_marge_eu,risque_volatilite_eu") == ["examen_marge_eu", "risque_volatilite_eu"]
    toutes = xp.choisir_experiences("toutes")
    assert set(xp.EXPERIENCES_EUROPE) <= set(toutes)
    assert set(xp.EXAMENS_EUROPE) | set(xp.EXPERIENCES_RISQUE_EU) == set(xp.EXPERIENCES_EUROPE)
    assert not set(xp.EXPERIENCES_EUROPE) & set(xp.EXPERIENCES_EXAMEN)   # jamais lancés avec les données américaines


def test_resultat_europeen_marque_survivants(monkeypatch):
    ecrits = []
    monkeypatch.setattr(xp, "_ecrire", lambda cli, ligne: ecrits.append(ligne))
    xp._inserer(None, "lot", "examen_hybride_eu", "publié", {"a": 1})
    xp._inserer(None, "lot", "examen_hybride", "publié", {"a": 1})
    assert ecrits[0]["diagnostics"]["survivants_seulement"] is True
    assert ecrits[0]["description"].startswith("Europe")
    assert "survivants_seulement" not in ecrits[1]["diagnostics"]


def test_faisceau_signaux_de_cours_seulement():
    auj = pd.DataFrame({"symbol": ["A", "B"], "mom_12_1": [0.9, 0.1], "ecart_mm200": [0.5, 0.95],
                        "fd_rendement_benef": [0.9, 0.9], "fd_rentabilite": [0.9, 0.9], "vol_3m": [0.1, 0.9]})
    e = fa.etats_du_jour(auj, fa.SIGNAUX_COURS)
    assert e == {"A": "FNF", "B": "DFD"}                       # momentum, tendance, calme (volatilité basse = favorable)
    assert len(fa.etats_du_jour(auj)["A"]) == len(fa.SIGNAUX)  # États-Unis : inchangé
    rng = np.random.default_rng(0)
    data = pd.DataFrame({"date": np.repeat(pd.bdate_range("2010-01-04", periods=40, freq="W-FRI"), 30),
                         "mom_12_1": rng.uniform(size=1200), "ecart_mm200": rng.uniform(size=1200),
                         "vol_3m": rng.uniform(size=1200), "rel": rng.normal(size=1200)})
    assert list(fa.mesurer(data, fa.SIGNAUX_COURS)) == ["momentum", "tendance", "calme"]


def test_lancer_europe_contexte_europeen(monkeypatch):
    vus = {}
    snap = [{"symbol": "MC.PA", "secteur": "Conso"}, {"symbol": "SAP.DE", "secteur": "Tech"}]
    cli = _Cli({"titres_snapshot_eu": snap})

    def charger(symboles, debut=None):
        vus["charger"] = (sorted(symboles), debut, mh.indice())
        return pd.DataFrame(), pd.DataFrame()

    monkeypatch.setattr(xp, "charger_cours", charger)
    monkeypatch.setattr(xp.ex, "preparer", lambda raw, titres, compo, secteurs, couverture_min=None: (
        vus.setdefault("preparer", (titres, compo, secteurs)) and pd.DataFrame({"date": [pd.Timestamp("2012-01-06")], "symbol": ["MC.PA"]}),
        pd.DataFrame()))
    monkeypatch.setattr(xp.ex, "walk_forward", lambda data, ret: pd.DataFrame({"date": [pd.Timestamp("2015-01-02")]}))

    def examen(ctx, nom):
        vus[nom] = (ctx.suffixe, ctx.rf, ctx.debut_backtest, ctx.compo, mh.indice(), ctx.t is not None)

    monkeypatch.setattr(xp, "EXAMENS_EUROPE", {k: (examen, besoin) for k, (_, besoin) in xp.EXAMENS_EUROPE.items()})
    monkeypatch.setattr(xp.mr, "entrainer_risque", lambda raw, titres, h, genre, compo, couverture_min=None: {
        "t_stat": 1.0, "n_effectif": 20.0, "ic_moyen": 0.3, "ic_base": 0.25, "gain": 0.05, "indice": mh.indice(), "compo": compo})
    jugement = {}
    monkeypatch.setattr(xp, "juger_famille", lambda cli, attente, famille, n: jugement.update(attente=attente, famille=famille, n=n))

    echecs = xp.lancer_europe(cli, "lot", list(xp.EXPERIENCES_EUROPE), deja=[])
    assert echecs == []
    assert vus["charger"] == (["EXSI.DE", "MC.PA", "SAP.DE"], xp.DEBUT_EUROPE, "EXSI.DE")
    assert vus["preparer"][1] is None                           # aucune composition : survivants seulement
    for nom in xp.EXAMENS_EUROPE:
        assert vus[nom] == ("_eu", 0.02, "2011-01-03", None, "EXSI.DE", True)
    assert set(jugement["famille"]) == {"risque_volatilite_eu"} and jugement["n"] == 2    # Holm entre ses 2 essais
    assert all(a["ligne"]["diagnostics"]["survivants_seulement"] and a["ligne"]["diagnostics"]["indice"] == "EXSI.DE"
               for a in jugement["attente"])
    assert mh.indice() == "SPY"


def test_main_envoie_les_noms_europeens_au_laboratoire_europeen(monkeypatch):
    appels = []
    monkeypatch.setattr(xp.db, "get_client", lambda: _Cli({"experiences": []}))
    monkeypatch.setattr(xp, "lancer_europe", lambda cli, lot, noms, deja: appels.append(noms) or [])
    monkeypatch.setattr(xp, "lancer_examen", lambda *a: pytest.fail("examen américain lancé"))
    xp.main(["examen_marge_eu", "examen_faisceau_eu"])
    assert appels == [["examen_marge_eu", "examen_faisceau_eu"]]


def test_backtest_taux_sans_risque(monkeypatch):
    rng = np.random.default_rng(5)
    n, jours = 50, 1300
    dates = pd.bdate_range("2008-01-02", periods=jours)
    marche = rng.normal(0.0003, 0.01, jours)
    rows = []
    for i in range(n):
        px = 100 * np.cumprod(1 + (0.6 + i / n) * marche + rng.normal(0, 0.015, jours))
        rows += [{"symbol": f"T{i:02d}", "date": d, "close": p, "volume": 1e6} for d, p in zip(dates, px)]
    rows += [{"symbol": "SPY", "date": d, "close": p, "volume": 1e7} for d, p in zip(dates, 100 * np.cumprod(1 + marche))]
    raw, syms = pd.DataFrame(rows), [f"T{i:02d}" for i in range(n)]
    taux = []
    vrai = pf.estimations
    monkeypatch.setattr(pf, "estimations", lambda R, m=None, rf=pf.RF, **k: taux.append(rf) or vrai(R, m, rf, **k))
    bt.backtest(raw, syms, None, debut="2011-01-03", pas_semaines=26, base="sp500", variantes=["hist_3a"])
    bt.backtest(raw, syms, None, debut="2011-01-03", pas_semaines=26, base="sp500", variantes=["hist_3a"], rf=0.02)
    assert taux and set(taux[:len(taux) // 2]) == {pf.RF} and set(taux[len(taux) // 2:]) == {0.02}
