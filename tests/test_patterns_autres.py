"""Hausses (§ 4.61), résultats trimestriels (§ 4.62) et figures de graphique (§ 4.63) : docs/METHODE.md."""
import numpy as np
import pandas as pd
import pytest

from thesee import fondamentaux_sec as fsec
from labo import patterns as pa


def _marche(n_titres=50, graine=11, debut="2004-01-01", fin="2021-12-31"):
    dates = pd.bdate_range(debut, fin)
    rng = np.random.default_rng(graine)
    rm = rng.normal(0.0003, 0.01, len(dates))
    betas = np.linspace(0.6, 1.6, n_titres)
    r = betas[None, :] * rm[:, None] + rng.normal(0.0, 0.012, (len(dates), n_titres))
    return dates, rm, betas, r


def _px(dates, rm, r):
    cols = [f"T{i}" for i in range(r.shape[1])]
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=cols)
    px["SPY"] = 100 * np.cumprod(1 + rm)
    compo = pd.DataFrame({"symbol": cols, "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    return px, compo


def _juger(ev, cellules, libelle):
    coupe = pd.Timestamp(pa.FIN_DECOUVERTE)
    dec = pa.tester_cellules(ev[ev["fin_fenetre"] < coupe], cellules)
    conf = pa.tester_cellules(ev[ev["date"] >= coupe], cellules)
    return pa.decision_patterns(dec, conf, cellules=cellules, libelle=libelle), conf


# ---------------------------------------------------------------------------------------------------------- § 4.61 hausses
def test_famille_hausses():
    assert len(pa.CELLULES_HAUSSES) == 54 and "hausse10_1j_propre_5j" in pa.CELLULES_HAUSSES


def test_hausse_plantee_poursuite_retrouvee():
    dates, rm, betas, r = _marche()
    rng = np.random.default_rng(5)
    for j in range(r.shape[1]):
        d = 300 + int(rng.integers(0, 120))
        while d + 30 < len(dates):
            r[d, j] = 0.12
            r[d + 2:d + 7, j] += 0.006                          # +3 % de plus que β × marché après l'achat
            d += 120 + int(rng.integers(0, 40))
    px, compo = _px(dates, rm, r)
    prep = pa.preparer(px, compo)
    ev, _ = pa.evenements(prep, sens=1)
    assert "hausse" in ev.columns and (ev["seuil"] > 0).all()
    d, conf = _juger(ev, pa.CELLULES_HAUSSES, pa.libelle_hausse)
    assert "hausse10_1j_propre_5j" in d["confirmes"] and d["candidats"]["hausse10_1j_propre_5j"] == "poursuite"
    assert conf["hausse10_1j_propre_5j"]["ecart_mensuel"] == pytest.approx(0.03, abs=0.006)


def test_hausse_rendue_et_chance_normale():
    # titre immobile qui gagne 12 % un jour puis perd 7 % deux jours de suite : 1,12 × 0,93² ≈ 0,969, hausse rendue au 2e jour
    dates = pd.bdate_range("2004-01-01", "2008-12-31")
    rng = np.random.default_rng(3)
    ra = np.zeros(len(dates))
    ra[600], ra[601], ra[602] = 0.12, -0.07, -0.07
    px = pd.DataFrame({"A": 100 * np.cumprod(1 + ra), "SPY": 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, len(dates)))},
                      index=dates)
    ev, _ = pa.evenements(pa.preparer(px, None), sens=1)
    e = ev[(ev["seuil"] == 0.10) & (ev["duree"] == 1)].iloc[0]
    assert e["date"] == dates[600] and e["delai_retour"] == 2 and bool(e["retour_5"])
    assert e["chance_5"] == 0.0                                 # un titre immobile ne perd jamais 11 % en 5 séances
    r = pa.reprises(ev, prefixe="hausse")
    assert "hausse10_1j_propre" in r


def test_hausses_marche_au_hasard_aucun_pattern():
    dates, rm, betas, r = _marche()
    px, compo = _px(dates, rm, r)
    ev, _ = pa.evenements(pa.preparer(px, compo), sens=1)
    d, _ = _juger(ev, pa.CELLULES_HAUSSES, pa.libelle_hausse)
    assert d["confirmes"] == []


# ---------------------------------------------------------------------------------------------------------- § 4.63 figures
def test_signaux_graphique():
    dates = pd.bdate_range("2004-01-01", "2007-12-31")
    n = len(dates)
    # cours en baisse régulière (un seul nouveau plus bas compté : les suivants tombent dans la pause de 21 séances), puis saut
    # au-dessus du plus haut de l'année au jour 400 et nouveau plus haut le lendemain (pas un 2e signal, pause de 21 séances)
    a = 100 - 0.01 * np.arange(n)
    a[400:] = 110.0
    a[401:] = 111.0
    px = pd.DataFrame({"A": a, "SPY": 100.0 + np.arange(n) * 0.01}, index=dates)
    prep = pa.preparer(px, None)
    s = pa.signaux_graphique(prep)
    assert list(np.flatnonzero(s["cassure_resistance"][:, 0])) == [400]
    assert list(np.flatnonzero(s["cassure_support"][:, 0])) == [252]
    croise = np.flatnonzero(s["croisement_haussier"][:, 0])
    assert len(croise) == 1 and 400 <= croise[0] <= 410      # la moyenne 50 rattrape la moyenne 200 quelques séances après
    assert not s["croisement_baissier"][:, 0].any()


def test_figures_bout_en_bout_sans_faux_pattern():
    dates, rm, betas, r = _marche(n_titres=40)
    px, compo = _px(dates, rm, r)
    prep = pa.preparer(px, compo)
    ev, exclus = pa.evenements_signaux(prep, pa.signaux_graphique(prep))
    assert set(ev["type"]) <= set(pa.SIGNAUX_GRAPHIQUE) and {"brut_63", "anormal_63"} <= set(ev.columns)
    # un signal par titre et par type tant que la fenêtre (64 séances) n'est pas finie
    for (_, _), g in ev.groupby(["symbol", "type"]):
        ecarts = np.diff(prep["index"].get_indexer(g["date"]))
        assert (ecarts > 64).all()
    d, _ = _juger(ev, pa.CELLULES_FIGURES, pa.libelle_marche)
    assert d["confirmes"] == [] and d["n_patterns"] == 12


# ---------------------------------------------------------------------------------------------------------- § 4.62 résultats
def _annonces(dates, n_titres, graine=2):
    rng = np.random.default_rng(graine)
    lignes = []
    for j in range(n_titres):
        d = 270 + int(rng.integers(0, 60))
        while d + 70 < len(dates):
            lignes.append((f"T{j}", dates[d]))
            d += 63
    return pd.DataFrame(lignes, columns=["symbol", "date"])


def test_resultats_reaction_et_derive_plantee():
    dates, rm, betas, r = _marche(n_titres=60)
    ann = _annonces(dates, 60)
    rng = np.random.default_rng(9)
    pos = dates.get_indexer(ann["date"])
    for (s, _), d0 in zip(ann.itertuples(index=False), pos):
        j = int(s[1:])
        choc = 0.08 if rng.random() < 0.5 else -0.08
        r[d0, j] += choc                                        # réaction le jour 0
        if choc > 0:
            r[d0 + 3:d0 + 24, j] += 0.001                       # +2,1 % de dérive après l'achat (jour +2)
    px, compo = _px(dates, rm, r)
    prep = pa.preparer(px, compo)
    ev, infos = pa.evenements_resultats(prep, ann)
    assert infos["retenues"] > 1000 and 0.3 < infos["part_reaction_5pc"] <= 1.0
    assert infos["reaction_moyenne"]["reaction_plus5"] > 0.05
    d, conf = _juger(ev, pa.CELLULES_RESULTATS, pa.libelle_resultats)
    assert "reaction_plus5_21j" in d["confirmes"] and d["candidats"]["reaction_plus5_21j"] == "poursuite"
    assert conf["reaction_plus5_21j"]["ecart_mensuel"] == pytest.approx(0.021, abs=0.006)
    assert not any(k.startswith("reaction_moins") for k in d["confirmes"])


def test_resultats_une_annonce_sur_20_seances():
    dates = pd.bdate_range("2004-01-01", "2008-12-31")
    rng = np.random.default_rng(1)
    rm = rng.normal(0.0003, 0.01, len(dates))
    r = rm.copy()
    r[600] += 0.09
    px = pd.DataFrame({"A": 100 * np.cumprod(1 + r), "SPY": 100 * np.cumprod(1 + rm)}, index=dates)
    ann = pd.DataFrame({"symbol": ["A", "A", "A"], "date": [dates[600], dates[610], dates[700]]})
    ev, infos = pa.evenements_resultats(pa.preparer(px, None), ann)
    assert infos["retenues"] == 2                               # l'annonce du jour 610 est à moins de 20 séances
    e = ev[ev["type"] == "reaction_plus5"]
    assert list(e["date"]) == [dates[600]] and e.iloc[0]["reaction"] == pytest.approx(0.09, abs=0.01)
    assert pa.libelle_resultats("reaction_moins5_63j", -1.0) == "poursuite"
    assert pa.libelle_resultats("reaction_plus10_5j", -1.0) == "retour"


def test_annonces_resultats_lit_les_8k_202(monkeypatch):
    recent = {"form": ["8-K", "4", "8-K", "8-K"], "filingDate": ["2024-02-01", "2024-02-02", "2024-03-01", "2004-01-01"],
              "items": ["2.02,9.01", "", "5.02", "2.02"]}
    ancien = {"form": ["8-K", "10-Q"], "filingDate": ["2010-04-20", "2010-05-01"], "items": ["2.02", ""]}
    fichiers = [{"name": "CIK0000000001-submissions-001.json", "filingTo": "2015-12-31"},
                {"name": "CIK0000000001-submissions-002.json", "filingTo": "2001-12-31"}]
    appels = []

    def faux_get(url, ua):
        appels.append(url)
        if url.endswith("CIK0000000001.json"):
            return {"filings": {"recent": recent, "files": fichiers}}
        return ancien if "001" in url else {"form": ["8-K"], "filingDate": ["2000-01-01"], "items": ["2.02"]}

    monkeypatch.setattr(fsec, "ciks", lambda ua: {"AAA": 1})
    monkeypatch.setattr(fsec, "_get", faux_get)
    a = fsec.annonces_resultats(["AAA", "ZZZ"], ua="essai")
    assert [str(d.date()) for d in a["date"]] == ["2010-04-20", "2024-02-01"]  # avant `depuis` et items ≠ 2.02 écartés
    assert not any("002" in u for u in appels)                  # fichier entièrement antérieur : pas téléchargé


# ---------------------------------------------------------------------------------------------------------- examens
@pytest.mark.parametrize("nom", ["examen_patterns_hausses", "examen_patterns_resultats", "examen_patterns_figures"])
def test_examens_bout_en_bout(monkeypatch, nom):
    import json
    from labo import experiences as ex
    from thesee import modele_horizon as mh
    from thesee.publish import _clean

    dates, rm, betas, r = _marche(n_titres=30)
    px, compo = _px(dates, rm, r)
    monkeypatch.setattr(mh, "cours_ajustes", lambda raw: px)
    monkeypatch.setattr(ex, "_rf_quotidien_us", lambda: (pd.Series(0.0001, index=px.index), "test"))
    monkeypatch.setattr(ex.fsec, "annonces_resultats", lambda symboles: _annonces(dates, 30))
    ecrit = {}
    monkeypatch.setattr(ex, "_inserer", lambda cli, lot, n, verdict, diag, **k: ecrit.update(verdict=verdict, diag=diag, **k))
    ctx = ex.Contexte(cli=None, lot="l", snap=pd.DataFrame(), secteurs={}, raw=pd.DataFrame(), compo=compo,
                      data=pd.DataFrame(), ret=pd.DataFrame(), symboles=list(px.columns))
    ex.EXAMENS[nom][0](ctx, nom)
    d = ecrit["diag"]
    attendu = {"examen_patterns_hausses": 54, "examen_patterns_resultats": 12, "examen_patterns_figures": 12}[nom]
    assert ecrit["n_essais"] == attendu and len(d["decouverte"]) == attendu
    assert d["n_evenements"]["total"] > 0
    json.dumps(_clean(d))
