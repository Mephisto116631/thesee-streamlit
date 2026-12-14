"""Portefeuille « Europe · PEA » (docs/METHODE.md § 4.40) : réglages par marché, univers, portefeuille sur l'indice
européen, publication limitée aux tables _eu et à l'id 2, US inchangé."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from thesee import cron_sync
from thesee import data_pipeline as dp
from thesee import fred
from thesee import marches
from thesee import portefeuille as pf
from thesee import passage
from thesee import publish
from thesee import publish_europe
from thesee.marches import EU, US


# ------------------------------------------------------------------------------
# Réglages par marché
# ------------------------------------------------------------------------------
def test_reglages_us_identiques_aux_constantes_d_avant():
    assert US.indice == pf.INDICE_MARCHE == "SPY"
    assert US.indice_crises == "SPY"
    assert US.serie_taux == fred.SERIE_TAUX_3M
    assert US.taux_repli == pf.RF
    assert US.reco_id == 1 and US.suffixe == ""
    assert US.table("titres_snapshot") == "titres_snapshot" and US.kind("examen_marge") == "examen_marge"


def test_reglages_europe():
    assert EU.reco_id == 2
    assert EU.table("titres_snapshot") == "titres_snapshot_eu"
    assert EU.kind("examen_marge") == "examen_marge_eu"
    assert EU.taux_repli == 0.02 and EU.serie_taux == "ECBESTRVOLWGTTRMDMNRT"
    assert EU.filtre_indice is None


def test_univers_zone_euro_ajoute_l_indice_une_seule_fois(tmp_path):
    f = tmp_path / "zone_euro.csv"
    pd.DataFrame({"symbol": ["MC.PA", "SAP.DE", EU.indice], "nom": ["LVMH", "SAP", "doublon"],
                  "secteur": ["Consumer Discretionary", "Information Technology", None],
                  "pays": ["France", "Germany", None], "indice": ["CAC 40", "DAX", "x"],
                  "place": ["PA", "DE", "DE"]}).to_csv(f, index=False)
    u = marches.univers_zone_euro(f)
    assert u["symbol"].tolist().count(EU.indice) == 1
    assert set(u.columns) >= {"symbol", "nom", "secteur", "indice", "pays", "is_etf"}
    assert u.set_index("symbol").loc["MC.PA", "is_etf"] == False  # noqa: E712


# ------------------------------------------------------------------------------
# Données synthétiques : titres de la zone euro, indice EXSI.DE et EURO STOXX 50
# ------------------------------------------------------------------------------
def _zone_euro(n_titres=30, jours=1000, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2019-01-01", periods=jours)
    m = rng.normal(0.0003, 0.01, jours)
    m[(dates >= "2020-02-20") & (dates <= "2020-03-20")] -= 0.03       # krach de 2020 : sommet puis creux
    rows = []
    for nom, r in [(EU.indice, m), (EU.indice_crises, m * 1.1)]:
        rows += [{"symbol": nom, "date": d, "close": p} for d, p in zip(dates, 100 * np.cumprod(1 + r))]
    syms = [f"E{i:02d}.PA" for i in range(n_titres)]
    for i, s in enumerate(syms):
        r = (0.5 + 0.05 * i) * m + rng.normal(0.0001 + 0.00003 * i, 0.006 + 0.0005 * i, jours)
        rows += [{"symbol": s, "date": d, "close": p} for d, p in zip(dates, 100 * np.cumprod(1 + r))]
    raw = pd.DataFrame(rows)
    raw["date"] = pd.to_datetime(raw["date"])
    univers = pd.DataFrame({"symbol": syms + [EU.indice], "nom": syms + ["indice"],
                            "secteur": (["Financials", "Industrials", "Utilities"] * n_titres)[:n_titres] + [None],
                            "indice": (["CAC 40", "DAX", "FTSE MIB"] * n_titres)[:n_titres] + ["ETF"],
                            "pays": "France", "is_etf": [False] * n_titres + [True]})
    return raw, univers


def test_portefeuille_europe_tous_les_titres_hors_etf_et_indice_europeen():
    raw, univers = _zone_euro()
    snap = publish_europe.construire_snapshot(raw[raw["symbol"] != EU.indice_crises], univers)
    reco = pf.portefeuille_recommande(raw, snap, rf=0.02, indice=EU.indice, filtre_indice=None, libelle="zone euro")
    u = reco["univers_facteurs"]
    assert EU.indice not in u["symbols"]                    # l'ETF indice n'est pas candidat
    assert len(u["symbols"]) == 30                          # tous les indices sources, sans filtre « S&P 500 »
    assert "hors_sp500" not in u                            # pas de bloc à part en Europe
    assert "titres de la zone euro" in reco["methode"]
    assert u["taux_sans_risque"] == 0.02
    # bêta mesuré face à l'indice européen : les titres les plus liés à l'indice ont le plus gros bêta
    assert u["beta"][-1] > u["beta"][0]


def test_portefeuille_us_par_defaut_inchange():
    """Sans paramètre de marché, le texte et le filtre restent ceux du S&P 500."""
    from tests.test_portefeuille import _marche
    raw, snap = _marche()
    snap["indice"] = "S&P 500"
    reco = pf.portefeuille_recommande(raw, snap)
    assert "titres du S&P 500" in reco["methode"]


def test_crises_rejouees_sur_l_indice_des_crises():
    raw, univers = _zone_euro()
    ch = pf.chocs_historiques(raw, ["E00.PA", "E29.PA"], indice=EU.indice_crises)
    noms = [c["nom"] for c in ch["crises"]]
    assert "2020 (Covid)" in noms
    covid = ch["crises"][noms.index("2020 (Covid)")]
    assert covid["marche"] < -0.2
    assert len(ch["rendements"]) == 2


# ------------------------------------------------------------------------------
# Taux sans risque : €STR, repli 2 %
# ------------------------------------------------------------------------------
def test_taux_europe_lit_l_estr(monkeypatch):
    vu = []
    monkeypatch.setattr(fred, "taux_sans_risque", lambda serie=fred.SERIE_TAUX_3M: vu.append(serie) or (0.0193, "2026-12-03"))
    assert publish.taux_du_jour(EU.serie_taux, EU.taux_repli) == (0.0193, "2026-12-03")
    assert vu == ["ECBESTRVOLWGTTRMDMNRT"]


def test_taux_europe_repli(monkeypatch):
    publish.avertissements().clear()
    monkeypatch.setattr(fred, "taux_sans_risque", lambda *serie: None)
    assert publish.taux_du_jour(EU.serie_taux, EU.taux_repli) == (0.02, None)
    assert any("ECBESTRVOLWGTTRMDMNRT" in a for a in publish.avertissements())


# ------------------------------------------------------------------------------
# Publication : seulement les tables _eu et l'id 2
# ------------------------------------------------------------------------------
class _Requete:
    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=[])


class _Client:
    def __init__(self, journal):
        self.journal = journal

    def table(self, nom):
        self.journal.append(("lecture", nom, None))
        return _Requete()


@pytest.fixture
def base_simulee(monkeypatch):
    journal = []
    monkeypatch.setattr(publish.db, "get_client", lambda: _Client(journal))
    monkeypatch.setattr(publish.db, "upsert_rows",
                        lambda table, records, on_conflict, chunk_size=500: journal.append(("ecriture", table, records)))
    monkeypatch.setattr(publish.db, "delete_in", lambda table, col, vals: journal.append(("suppression", table, vals)))
    monkeypatch.setattr(fred, "taux_sans_risque", lambda *serie: None)
    # § 4.71 : jamais de réseau dans les tests (fichier STOXX, Euro Stoxx 50 sur Yahoo)
    monkeypatch.setattr(publish_europe, "mesure_vol_zone", lambda: None)
    return journal


def test_publier_europe_n_ecrit_que_les_tables_europeennes(monkeypatch, base_simulee):
    raw, univers = _zone_euro()
    demandes = []

    def sync(tickers, table, cle_long=None, progression=True):
        demandes.append((tuple(tickers), table, cle_long, progression))
        passage.courant().historique_long[cle_long or table] = raw
        return raw

    monkeypatch.setattr(dp, "_sync_incremental", sync)
    macro = pd.DataFrame({"symbol": ["^VIX", "^VIX"], "date": pd.to_datetime(["2022-10-03", "2022-10-04"]), "close": [30.0, 25.0]})
    publish.avertissements().clear()
    res = publish_europe.publier_europe(macro, univers)

    # cours : table partagée market_data, historique long rangé à part, sans toucher à la barre de progression
    (tickers, table, cle, prog), = demandes
    assert table == "market_data" and cle == "market_data_eu" and prog is False
    assert EU.indice in tickers and EU.indice_crises in tickers
    # écritures : jamais une table américaine, ni l'id 1
    ecrites = {t for k, t, _ in base_simulee if k in ("ecriture", "suppression")}
    assert ecrites == {"titres_snapshot_eu", "sector_medians_eu", "market_overview", "revisions_portefeuille_eu",
                       "portefeuille_recommande"}
    lues = {t for k, t, _ in base_simulee if k == "lecture"}
    # market_overview : garde-fou § 4.41 ; experiences et suivi_volatilite_eu : volatilité prévue en Europe (§ 4.49)
    assert lues <= {"titres_snapshot_eu", "revisions_portefeuille_eu", "market_overview", "experiences", "suivi_volatilite_eu"}
    for k, t, recs in base_simulee:
        if k == "ecriture" and t in ("market_overview", "portefeuille_recommande"):
            assert [r["id"] for r in recs] == [2]
    snap = next(r for k, t, r in base_simulee if k == "ecriture" and t == "titres_snapshot_eu")
    assert EU.indice_crises not in {r["symbol"] for r in snap}
    assert {r["pays"] for r in snap if not r["is_etf"]} == {"France"}
    ov = next(r for k, t, r in base_simulee if k == "ecriture" and t == "market_overview")[0]
    assert ov["vix"] == 25.0 and ov["eurusd"] == 1.0 and ov.get("hy_spread_bp") is None   # cours en euros : aucun change
    reco = next(r for k, t, r in base_simulee if k == "ecriture" and t == "portefeuille_recommande")[0]
    u = reco["univers_facteurs"]
    assert u["taux_sans_risque"] == 0.02 and u["taux_sans_risque_date"] is None      # repli €STR
    assert u["marche"]["code"] == "eu" and u["marche"]["survivants_seulement"] is True
    assert u["chocs"] and "2020 (Covid)" in [c["nom"] for c in u["chocs"]["crises"]]
    assert res["portefeuille"] == len(reco["lignes"]) >= 5
    assert any("ECBESTRVOLWGTTRMDMNRT" in a for a in publish.avertissements())


def test_tables_de_base_us_inchangees(base_simulee):
    snap = pd.DataFrame({"symbol": ["AAPL"], "secteur": ["IT"]})
    publish.publier_tables_de_base(snap, pd.DataFrame({"secteur": ["IT"]}), {"id": 1})
    ecrites = [t for k, t, _ in base_simulee if k == "ecriture"]
    assert ecrites == ["titres_snapshot", "sector_medians", "market_overview"]


# ------------------------------------------------------------------------------
# Synchronisation : une panne européenne ne fait jamais échouer le passage américain
# ------------------------------------------------------------------------------
def test_panne_europe_donne_un_passage_partiel(monkeypatch):
    fins = []
    monkeypatch.setattr(cron_sync.db, "progression", lambda *a: None)
    monkeypatch.setattr(cron_sync.db, "sync_log_end", lambda log_id, statut, msg, n_tickers=None: fins.append((statut, msg)))
    monkeypatch.setattr(cron_sync.universe, "get_univers_complet", lambda: pd.DataFrame({"symbol": ["AAPL"]}))
    monkeypatch.setattr(cron_sync.dp, "get_all_data", lambda univers_etendu=None: {
        "market_data_raw": pd.DataFrame({"symbol": ["AAPL"]}), "macro_data_raw": pd.DataFrame(),
        "fonda_data_clean": [], "zscore_df": []})
    monkeypatch.setattr(cron_sync.fred, "get_spreads_hy_ig", lambda: {"hy_actuel": None})

    def publier_us(data, univers_df, spreads):
        publish.avertissements().clear()
        return {"portefeuille": 12, "avertissements": []}

    def panne(macro_raw):
        raise RuntimeError("Yahoo indisponible")

    monkeypatch.setattr(cron_sync.publish, "publier", publier_us)
    monkeypatch.setattr(cron_sync.publish_europe, "publier_europe", panne)
    cron_sync.main(log_id=1)
    (statut, msg), = fins
    assert statut == "partiel"
    assert "12 lignes de portefeuille" in msg and "Europe non publiée" in msg
