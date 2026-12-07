"""METHODE § 4.53 : plafond de 30 % par secteur dans l'optimiseur, et essai examen_plafond_secteur (règles écrites avant)."""
import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize

import backtest_risque as bt
import experiences as xp
import portefeuille as pf


def _reference(v, cap, groupes, plafond, mn=None):
    """Projection de référence par un solveur générique (SLSQP)."""
    n = len(v)
    bas = mn if mn is not None else np.zeros(n)
    cons = [{"type": "eq", "fun": lambda x: x.sum() - 1}]
    for k in range(groupes.max() + 1):
        pk = max(plafond, bas[groupes == k].sum())
        cons.append({"type": "ineq", "fun": lambda x, k=k, pk=pk: pk - x[groupes == k].sum()})
    r = minimize(lambda x: ((x - v) ** 2).sum(), np.clip(np.full(n, 1 / n), bas, cap), jac=lambda x: 2 * (x - v),
                 bounds=list(zip(bas, np.full(n, cap))), constraints=cons, method="SLSQP",
                 options={"ftol": 1e-15, "maxiter": 1000})
    return r.x


@pytest.mark.parametrize("graine", range(12))
def test_projection_exacte_avec_plafond_par_groupe(graine):
    rng = np.random.default_rng(graine)
    n = int(rng.integers(8, 30))
    v = rng.normal(0.05, 0.15, n)
    g = np.unique(rng.integers(0, int(rng.integers(4, 8)), n), return_inverse=True)[1]
    if pf.capacite_groupes(g, 0.2, 0.3) < 1:
        pytest.skip("plafonds impossibles à tenir pour ce tirage")
    w = pf.projeter(v, 0.2, None, g, 0.3)
    assert w.sum() == pytest.approx(1, abs=1e-10)
    assert w.min() >= -1e-12 and w.max() <= 0.2 + 1e-12
    assert (np.bincount(g, weights=w) <= 0.3 + 1e-10).all()
    ref = _reference(v, 0.2, g, 0.3)
    assert ((w - v) ** 2).sum() <= ((ref - v) ** 2).sum() + 1e-9


def test_sans_effet_quand_le_plafond_ne_mord_pas():
    v = np.array([0.30, 0.25, 0.20, 0.15, 0.10, 0.05])
    g = np.array([0, 1, 2, 3, 4, 5])
    np.testing.assert_allclose(pf.projeter(v, 0.2, None, g, 0.3), pf.projeter(v, 0.2))


def test_un_secteur_qui_domine_est_ramene_a_30_pct():
    v = np.array([0.5, 0.5, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0])
    g = np.array([0, 0, 0, 1, 2, 3, 4, 5])
    w = pf.projeter(v, 0.2, None, g, 0.3)
    assert np.bincount(g, weights=w)[0] == pytest.approx(0.3)
    assert w.sum() == pytest.approx(1)


def test_minimums_imposes_au_dela_du_plafond_le_relevent():
    """§ 4.53 : si des titres imposés dépassent à eux seuls 30 % dans un secteur, le plafond de ce secteur monte à leur total."""
    v = np.array([0.4, 0.4, 0.0, 0.0, 0.0, 0.0, 0.0])
    g = np.array([0, 0, 1, 2, 3, 4, 5])
    mn = np.array([0.2, 0.15, 0, 0, 0, 0, 0])
    w = pf.projeter(v, 0.2, mn, g, 0.3)
    assert np.bincount(g, weights=w)[0] == pytest.approx(0.35)
    assert (w >= mn - 1e-12).all() and w.sum() == pytest.approx(1)


def test_plafonds_impossibles_ignores():
    v = np.array([0.3, 0.2, 0.1, 0.0, 0.0, 0.0])
    g = np.array([0, 0, 0, 1, 1, 1])            # 2 secteurs : au plus 60 %, impossible d'atteindre 100 %
    np.testing.assert_allclose(pf.projeter(v, 0.2, None, g, 0.3), pf.projeter(v, 0.2))


def test_codes_secteurs_inconnus_a_part():
    c = pf.codes_secteurs(["A", "B", "C", "D", "E"], {"A": "Tech", "B": "Tech", "C": None, "E": "Santé"})
    assert c[0] == c[1]
    assert len({c[2], c[3], c[0], c[4]}) == 4


def test_completer_groupes_donne_assez_de_place():
    """12 lignes dans 3 secteurs ne peuvent pas faire 100 % sous 30 % : on remplace les plus petites lignes d'un secteur plein
    par les meilleures d'autres secteurs."""
    groupes = np.array([0] * 4 + [1] * 4 + [2] * 4 + [3, 4, 5])
    w = np.linspace(0.2, 0.05, 15)
    ordre = np.argsort(-w)
    garder = list(ordre[:12])
    out = pf._completer_groupes(garder, ordre, w, groupes, 0.2, 0.3, 12)
    assert len(out) <= 12
    assert pf.capacite_groupes(groupes[np.asarray(out)], 0.2, 0.3) >= 1 - 1e-9


def _facteurs(n, graine=0):
    rng = np.random.default_rng(graine)
    B = rng.normal(0, 0.05, (n, 3))
    B[:, 0] = np.abs(B[:, 0]) + 0.1
    D = rng.uniform(0.01, 0.06, n)
    mu = 0.04 + 0.6 * B[:, 0] + rng.normal(0, 0.01, n)
    return B, D, mu


def test_frontiere_tient_le_plafond_a_chaque_point():
    n = 60
    B, D, mu = _facteurs(n)
    groupes = np.where(np.arange(n) < 25, 0, 1 + np.arange(n) % 7)
    mu[:25] += 0.05                                  # le secteur 0 promet plus : sans plafond, il prend tout
    libre = pf.frontiere_lambdas(B, D, mu)
    assert max(np.bincount(groupes[p["idx"]], weights=p["w"]).max() for p in libre) > 0.3 + 1e-6
    pts = pf.frontiere_lambdas(B, D, mu, groupes=groupes, plafond_groupe=0.3)
    assert pts
    for p in pts:
        sect = np.bincount(groupes[p["idx"]], weights=p["w"] / p["w"].sum())
        assert sect.max() <= 0.3 + 1e-6
        assert len(p["idx"]) <= pf.N_MAX_LIGNES and p["w"].max() <= pf.POIDS_MAX + 1e-6


def _donnees():
    """Marché simulé (comme tests/test_zscore_sec.py) ; les titres à fort bêta, qui promettent le plus, sont tous dans
    le même secteur."""
    rng = np.random.default_rng(5)
    n, jours = 52, 2300
    dates = pd.bdate_range("2008-01-02", periods=jours)
    marche = rng.normal(0.0003, 0.01, jours)
    rows = []
    for i in range(n):
        niveau = np.repeat(rng.uniform(0.005, 0.03, jours // 250 + 1), 250)[:jours]
        px = 100 * np.cumprod(1 + (0.6 + i / n) * marche + rng.normal(0, 1, jours) * niveau)
        rows += [{"symbol": f"T{i:02d}", "date": d, "close": p, "volume": 1e6 * (1 + i)} for d, p in zip(dates, px)]
    rows += [{"symbol": "SPY", "date": d, "close": p, "volume": 1e7} for d, p in zip(dates, 100 * np.cumprod(1 + marche))]
    syms = [f"T{i:02d}" for i in range(n)]
    secteurs = {s: ("Tech" if i >= 26 else f"S{i % 6}") for i, s in enumerate(syms)}
    return pd.DataFrame(rows), syms, secteurs


def test_backtest_base_plafonnee_tient_30_pct(monkeypatch):
    origine = pf.frontiere_lambdas          # grille de 6 points au lieu de 18 : même calcul, test plus court
    monkeypatch.setattr(pf, "frontiere_lambdas", lambda *a, **k: origine(*a, n_points=6, **k))
    raw, syms, secteurs = _donnees()
    res = bt.backtest(raw, syms, None, debut="2012-01-01", pas_semaines=26, base=["sp500", "sp500_plafond_secteur"],
                      variantes=["hist_3a"], secteurs=secteurs, portefeuilles={"sharpe_max": None}, garder_poids=True)
    r = res[res["portefeuille"] == "sharpe_max"]
    assert set(r["base"]) == {"sp500", "sp500_plafond_secteur"}
    plaf = r[r["base"] == "sp500_plafond_secteur"]
    assert (plaf["poids_secteur_max"] <= 0.3 + 1e-6).all()
    assert all(sum(p.values()) == pytest.approx(1) for p in plaf["poids"])
    c = xp.constats_plafond(res, secteurs, variante="hist_3a")
    assert c["sharpe_max"]["sp500_plafond_secteur"]["part_au_dessus"] == 0
    assert c["sharpe_max"]["sp500"]["secteur_max_maximum"] >= c["sharpe_max"]["sp500_plafond_secteur"]["secteur_max_maximum"]


def test_poids_par_secteur_inconnus_a_part():
    s = xp.poids_par_secteur({"A": 0.2, "B": 0.2, "C": 0.3, "D": 0.3}, {"A": "Tech", "B": "Tech"})
    assert s.iloc[0] == pytest.approx(0.4) and s.index[0] == "Tech"
    assert len(s) == 3


def _cas(dv=0.0, dp=0.0, dr=0.0):
    ref = {"volatilite": 0.15, "perte_max": -0.30, "rendement_net": 0.10}
    essai = {"volatilite": 0.15 + dv, "perte_max": -0.30 + dp, "rendement_net": 0.10 + dr}
    return {p: {"sans_plafond": ref, "avec_plafond": essai} for p in ("sharpe_max", "risque_15")}


@pytest.mark.parametrize("cas, part, adopte", [
    (_cas(), 0.5, True),
    (_cas(), 0.19, False),                       # R0 : le plafond n'agit pas assez souvent
    (_cas(), None, False),
    (_cas(dv=0.004, dp=-0.019, dr=-0.004), 0.2, True),   # dans les tolérances
    (_cas(dv=0.006), 0.5, False),                # R1
    (_cas(dp=-0.021), 0.5, False),               # R2 : perte maximale plus lourde de plus de 2 points
    (_cas(dr=-0.006), 0.5, False),               # R3
    (_cas(dv=-0.02, dp=0.05, dr=0.02), 0.5, True),
])
def test_regles_de_decision_du_plafond(cas, part, adopte):
    d = xp.decision_plafond(cas, part)
    assert d["plafond_adopte"] is adopte
    assert ("adopté" in d["texte"]) and (("non adopté" in d["texte"]) is not adopte)


def test_valeur_manquante_fait_echouer():
    cas = _cas()
    cas["risque_15"]["avec_plafond"] = {"volatilite": None, "perte_max": -0.3, "rendement_net": 0.1}
    assert xp.decision_plafond(cas, 0.5)["plafond_adopte"] is False


def test_examens_enregistres_us_et_europe():
    assert "examen_plafond_secteur" in xp.EXAMENS and "examen_plafond_secteur_eu" in xp.EXAMENS_EUROPE
    assert xp.choisir_experiences("examen_plafond_secteur,examen_plafond_secteur_eu") == [
        "examen_plafond_secteur", "examen_plafond_secteur_eu"]
    assert xp.EXPERIENCES_EUROPE["examen_plafond_secteur_eu"].startswith("Europe")


def test_plafond_pas_applique_au_conseil():
    """Avant le verdict, le conseil publié ne change pas : portefeuille_recommande n'utilise pas le plafond."""
    import inspect
    assert "plafond_groupe" not in inspect.getsource(pf.portefeuille_recommande)
