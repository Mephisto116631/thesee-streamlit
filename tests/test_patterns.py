"""Patterns à court terme après une chute (docs/METHODE.md § 4.60)."""
import numpy as np
import pandas as pd
import pytest

from labo import patterns as pa


def _marche(planter: bool, n_titres: int = 60, graine: int = 7):
    """Marché synthétique 2004-2021 : rendement = β × marché + bruit. planter=True : chaque titre chute de 12 % en un jour
    tous les ~120 jours, puis gagne 3 % de plus que son β × marché sur les 5 séances qui suivent le lendemain."""
    dates = pd.bdate_range("2004-01-01", "2021-12-31")
    T = len(dates)
    rng = np.random.default_rng(graine)
    rm = rng.normal(0.0003, 0.01, T)
    betas = np.linspace(0.6, 1.6, n_titres)
    r = betas[None, :] * rm[:, None] + rng.normal(0.0, 0.012, (T, n_titres))
    if planter:
        for j in range(n_titres):
            d = 300 + int(rng.integers(0, 120))
            while d + 30 < T:
                r[d, j] = -0.12
                r[d + 2:d + 7, j] += 0.006
                d += 120 + int(rng.integers(0, 40))
    cols = [f"T{i}" for i in range(n_titres)]
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=cols)
    px["SPY"] = 100 * np.cumprod(1 + rm)
    compo = pd.DataFrame({"symbol": cols, "debut": pd.Timestamp("2000-01-01"), "fin": pd.NaT})
    return px, compo


def test_famille_de_54_patterns():
    assert len(pa.CELLULES) == 54
    assert pa.cle(0.10, 5, "propre", 21) in pa.CELLULES


def _un_titre(chocs: dict, marche_choc: dict | None = None, apres: dict | None = None):
    """Un titre qui suit exactement le marché (β = 1), plus des chocs aux jours donnés (index → rendement du jour)."""
    dates = pd.bdate_range("2004-01-01", "2008-12-31")
    rng = np.random.default_rng(1)
    rm = rng.normal(0.0003, 0.01, len(dates))
    for i, v in (marche_choc or {}).items():
        rm[i] = v
    r = rm.copy()
    for i, v in chocs.items():
        r[i] = v
    for i, v in (apres or {}).items():
        r[i] += v
    px = pd.DataFrame({"A": 100 * np.cumprod(1 + r), "SPY": 100 * np.cumprod(1 + rm)}, index=dates)
    return px, dates


def test_evenement_achat_au_lendemain_et_rendement_anormal():
    px, dates = _un_titre({600: -0.12}, apres={602: 0.02})
    prep = pa.preparer(px, None)
    ev, exclus = pa.evenements(prep)
    assert exclus == 0
    e = ev[(ev["chute"] == 0.10) & (ev["duree"] == 1)]
    assert list(e["date"]) == [dates[600]]
    x = e.iloc[0]
    assert x["nature"] == "propre" and x["beta"] == pytest.approx(1.0, abs=0.05)
    # achat à la clôture du jour 601 : le +2 % du jour 602 est propre à l'action
    assert x["anormal_5"] == pytest.approx(0.02, abs=0.005)
    # depuis la clôture de la chute : la part du marché est β × marché
    assert x["brut_t_5"] == pytest.approx(x["marche_t_5"] + x["anormal_t_5"])
    # la même chute compte aussi pour « 5 % en 1 séance », pas pour « 15 % »
    assert ((ev["chute"] == 0.05) & (ev["duree"] == 1)).sum() == 1
    assert ((ev["chute"] == 0.15) & (ev["duree"] == 1)).sum() == 0


def test_une_seule_fois_par_fenetre_et_filtre_de_qualite():
    px, dates = _un_titre({600: -0.12, 610: -0.12, 700: -0.12, 900: -0.60})
    ev, exclus = pa.evenements(pa.preparer(px, None))
    e = ev[(ev["chute"] == 0.10) & (ev["duree"] == 1)]
    assert list(e["date"]) == [dates[600], dates[700]]      # la chute du jour 610 tombe dans la fenêtre de la première
    assert exclus >= 1                                        # le −60 % du jour 900 est écarté
    assert not (ev["date"] == dates[900]).any()


def test_chute_de_marche():
    px, dates = _un_titre({600: -0.12}, marche_choc={600: -0.07})
    ev, _ = pa.evenements(pa.preparer(px, None))
    e = ev[(ev["chute"] == 0.10) & (ev["duree"] == 1)]
    assert e.iloc[0]["nature"] == "marche"                    # le S&P 500 a perdu plus de la moitié de 10 %


def test_retour_au_niveau_d_avant_et_part_reprise():
    # titre immobile, sauf une chute de 10,1 % puis +5,6 % deux jours de suite : 0,899 × 1,056² ≈ 1,0025, niveau d'avant
    # retrouvé au 2e jour après la chute
    dates = pd.bdate_range("2004-01-01", "2008-12-31")
    rng = np.random.default_rng(3)
    ra = np.zeros(len(dates))
    ra[600], ra[601], ra[602] = -0.101, 0.056, 0.056
    px = pd.DataFrame({"A": 100 * np.cumprod(1 + ra), "SPY": 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, len(dates)))},
                      index=dates)
    ev, _ = pa.evenements(pa.preparer(px, None))
    e = ev[(ev["chute"] == 0.10) & (ev["duree"] == 1)].iloc[0]
    assert e["date"] == dates[600]
    assert e["delai_retour"] == 2 and bool(e["retour_5"])
    assert e["part_reprise_5"] > 1.0


def test_pattern_plante_retrouve():
    px, compo = _marche(planter=True)
    prep = pa.preparer(px, compo)
    ev, _ = pa.evenements(prep)
    coupe = pd.Timestamp(pa.FIN_DECOUVERTE)
    dec = pa.tester_cellules(ev[ev["fin_fenetre"] < coupe])
    conf = pa.tester_cellules(ev[ev["date"] >= coupe])
    d = pa.decision_patterns(dec, conf)
    assert "chute10_1j_propre_5j" in d["confirmes"]
    assert d["candidats"]["chute10_1j_propre_5j"] == "rebond"
    assert conf["chute10_1j_propre_5j"]["ecart_mensuel"] == pytest.approx(0.03, abs=0.006)
    r = pa.reprises(ev)["chute10_1j_propre"]["toutes"]
    assert r["5"]["propre_moyen"] > 0.02                      # la reprise propre à l'action est bien vue
    assert r["5"]["retour"] > r["5"]["chance_normale"]


def test_marche_au_hasard_aucun_pattern():
    """Contrôle de l'outil : sans pattern planté, aucun ne doit être « trouvé »."""
    px, compo = _marche(planter=False)
    prep = pa.preparer(px, compo)
    ev, _ = pa.evenements(prep)
    coupe = pd.Timestamp(pa.FIN_DECOUVERTE)
    d = pa.decision_patterns(pa.tester_cellules(ev[ev["fin_fenetre"] < coupe]), pa.tester_cellules(ev[ev["date"] >= coupe]))
    assert d["confirmes"] == []
    assert "aucun" in d["texte"]
    # chance normale et retour comparables quand rien n'est planté
    r = pa.reprises(ev)["chute5_1j_propre"]["toutes"]["21"]
    assert abs(r["retour"] - r["chance_normale"]) < 0.1


def test_decision_patterns():
    def s(e, t, p, nu=60):
        return {"ecart_mensuel": e, "t": t, "p_bilatere": p, "nu": nu}
    k1, k2, k3 = "chute10_1j_propre_5j", "chute5_5j_marche_21j", "chute15_10j_propre_10j"
    dec = {k1: s(0.02, 6.0, 1e-6), k2: s(-0.01, -5.5, 2e-6), k3: s(0.01, 1.0, 0.3)}
    conf = {k1: s(0.015, 4.0, 1e-4), k2: s(0.004, 1.5, 0.14), k3: s(0.02, 5.0, 1e-5)}
    d = pa.decision_patterns(dec, conf)
    assert d["candidats"] == {k1: "rebond", k2: "poursuite"}  # k3 n'était pas net avant 2016
    assert d["confirmes"] == [k1]                              # k2 change de sens après 2016
    petit = {**conf, k1: s(0.003, 4.0, 1e-4)}
    assert pa.decision_patterns(dec, petit)["confirmes"] == []  # sous 0,5 point : mangé par les frais
    assert "aucun pattern exploitable" in pa.decision_patterns({}, {})["texte"]


def test_reprise_indice():
    dates = pd.bdate_range("2005-01-03", "2008-12-31")
    rm = np.full(len(dates), 0.0004)
    rm[400] = -0.06
    rm[410] = -0.06
    px = pd.DataFrame({"A": 100 * np.cumprod(1 + rm), "SPY": 100 * np.cumprod(1 + rm)}, index=dates)
    r = pa.reprise_indice(pa.preparer(px, None))
    assert r["chute5_1j"]["n_episodes"] == 1                  # la 2e chute tombe dans la fenêtre de la 1re
    assert r["chute5_1j"]["5"]["moyen"] == pytest.approx(1.0004 ** 5 - 1, abs=1e-6)
    assert r["chute10_1j"]["n_episodes"] == 0


def test_examen_patterns_bout_en_bout(monkeypatch):
    import json
    from labo import experiences as ex
    from thesee import modele_horizon as mh
    from thesee.publish import _clean

    px, compo = _marche(planter=True, n_titres=30)
    monkeypatch.setattr(mh, "cours_ajustes", lambda raw: px)
    monkeypatch.setattr(ex, "_rf_quotidien_us", lambda: (pd.Series(0.0001, index=px.index), "test"))
    ecrit = {}
    monkeypatch.setattr(ex, "_inserer", lambda cli, lot, nom, verdict, diag, **k: ecrit.update(verdict=verdict, diag=diag, **k))
    ctx = ex.Contexte(cli=None, lot="l", snap=pd.DataFrame(), secteurs={}, raw=pd.DataFrame(), compo=compo,
                      data=pd.DataFrame(), ret=pd.DataFrame())
    ex._examen_patterns_court_terme(ctx, "examen_patterns_court_terme")
    d = ecrit["diag"]
    assert ecrit["n_essais"] == 54 and set(d["decouverte"]) == set(pa.CELLULES)
    assert "chute10_1j_propre_5j" in d["decision"]["confirmes"]
    assert d["reprises"]["chute10_1j_propre"]["toutes"]["n"] > 100
    assert set(d["indice"]) == {f"chute{x}_{n}j" for x in (5, 10, 15) for n in (1, 5, 10)}
    json.dumps(_clean(d))
