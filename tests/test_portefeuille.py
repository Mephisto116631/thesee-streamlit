"""Tests du portefeuille recommandé sur données synthétiques."""
import numpy as np
import pandas as pd

from thesee import portefeuille as pf


def _marche(n_titres=30, jours=300, seed=0):
    """Titres dont le risque et le rendement augmentent ensemble (vraie frontière)."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-01", periods=jours)
    rows = []
    for i in range(n_titres):
        drift = 0.0001 + 0.00003 * i
        vol = 0.006 + 0.0007 * i
        px = 100 * np.cumprod(1 + rng.normal(drift, vol, jours))
        rows += [{"symbol": f"T{i:02d}", "date": d, "close": p} for d, p in zip(dates, px)]
    raw = pd.DataFrame(rows)
    snap = pd.DataFrame({"symbol": [f"T{i:02d}" for i in range(n_titres)],
                         "nom": "x", "secteur": ["A", "B", "C"] * (n_titres // 3), "z_score": 3.0})
    return raw, snap


def test_poids_valides():
    raw, snap = _marche()
    reco = pf.portefeuille_recommande(raw, snap)
    w = np.array([l["poids"] for l in reco["lignes"]])
    assert abs(w.sum() - 1) < 1e-6
    assert w.min() >= pf.POIDS_MIN - 1e-6
    assert len(w) <= pf.N_MAX_LIGNES
    assert w.max() <= pf.POIDS_MAX + 1e-6
    assert len(w) >= 5


def test_exclut_detresse(monkeypatch):
    monkeypatch.setattr(pf, "FILTRE_DETRESSE", True)     # filtre suspendu jusqu'au verdict (§ 4.52) : on teste sa mécanique
    raw, snap = _marche()
    snap.loc[snap["symbol"] == "T29", "z_score"] = 1.0   # titre en détresse
    reco = pf.portefeuille_recommande(raw, snap)
    tous = {l["symbol"] for p in reco["frontiere"] for l in p["lignes"]} | {l["symbol"] for l in reco["lignes"]}
    assert "T29" not in tous


def test_donnees_insuffisantes():
    raw, snap = _marche(n_titres=3)
    assert pf.portefeuille_recommande(raw, snap) is None


def test_frontiere_croissante():
    raw, snap = _marche(n_titres=30, jours=800)
    reco = pf.portefeuille_recommande(raw, snap)
    f = reco["frontiere"]
    assert len(f) >= 4
    rend = [p["rendement"] for p in f]
    vol = [p["volatilite"] for p in f]
    assert rend == sorted(rend)               # plus de rentabilité visée...
    assert vol[-1] > vol[0]                   # ...coûte plus de risque
    for p in f:
        w = sum(l["poids"] for l in p["lignes"])
        assert abs(w - 1) < 1e-6
        assert max(l["poids"] for l in p["lignes"]) <= pf.POIDS_MAX + 1e-6
    assert set(reco["titres"]) >= {l["symbol"] for p in f for l in p["lignes"]}


def test_rendement_attendu_prudent():
    """Un titre qui a fait +60 %/an ne doit pas promettre plus de ~20 %/an (biais de sélection)."""
    rng = np.random.default_rng(1)
    jours = 756
    marche = pd.Series(rng.normal(0.0004, 0.01, jours))
    gagnant = marche * 1.2 + rng.normal(0.0, 0.01, jours)      # bêta 1,2
    gagnant = gagnant - gagnant.mean() + 0.60 / 252               # moyenne exacte : +60 %/an
    R = pd.DataFrame({"G": gagnant, "M": marche})
    mu, _ = pf.estimations(R, marche)
    assert R["G"].mean() * 252 > 0.45
    assert mu[0] < 0.20
    assert 0.06 < mu[1] < 0.12   # le marché lui-même : ~ taux sans risque + prime


def test_ingredients_coherents():
    """Les ingrédients publiés redonnent exactement les rendements attendus du serveur."""
    raw, snap = _marche(n_titres=21, jours=800)
    reco = pf.portefeuille_recommande(raw, snap)
    u = reco["univers_facteurs"]
    assert reco["univers"] is None          # anciennes versions de l'appli : frontière du serveur
    n = len(u["symbols"])
    assert len(u["mu_hist"]) == n and len(u["beta"]) == n
    assert len(u["facteurs"]) == n and len(u["idio"]) == n
    mu = [(1 - pf.POIDS_HISTORIQUE) * (pf.RF + b * pf.PRIME_RISQUE) + pf.POIDS_HISTORIQUE * h
          for b, h in zip(u["beta"], u["mu_hist"])]
    R = pf._matrice_rendements(raw, u["symbols"], pf.JOURS_ESTIMATION)
    mu_srv, _ = pf.estimations(R, None)
    assert np.allclose(mu, mu_srv, atol=1e-9)


def test_facteurs_conservent_les_variances():
    """Σ ≈ B·Bᵀ + D : variance de chaque titre exacte, covariances proches."""
    rng = np.random.default_rng(3)
    f = rng.normal(0, 0.01, (800, 3))
    R = f @ rng.normal(1, 0.5, (3, 60)) + rng.normal(0, 0.01, (800, 60))
    cov = np.cov(R.T) * 252
    B, D = pf.facteurs(cov, k=10)
    approx = B @ B.T + np.diag(D)
    assert np.allclose(np.diag(approx), np.diag(cov), rtol=1e-9)
    assert np.abs(approx - cov).max() / np.abs(cov).max() < 0.05


def test_fista_retrouve_la_variance_minimale():
    """2 titres non corrélés : poids de variance minimale ∝ 1 / variance (comme l'appli)."""
    B = np.zeros((2, 1))
    D = np.array([0.04, 0.01])
    w = pf.resoudre(B, D, np.zeros(2), 0.0, 1.0, iters=2000)
    assert abs(w[0] - 0.2) < 1e-3 and abs(w[1] - 0.8) < 1e-3


def test_candidats_tout_le_sp500_sans_etf_ni_detresse(monkeypatch):
    monkeypatch.setattr(pf, "FILTRE_DETRESSE", True)
    raw, snap = _marche(n_titres=30, jours=800)
    snap["indice"] = ["S&P 500"] * 27 + ["ETF", "Nasdaq-100", "S&P 500"]
    snap["is_etf"] = [False] * 27 + [True, False, False]
    snap.loc[snap["symbol"] == "T29", "z_score"] = 1.0
    c = pf.candidats(raw, snap)
    assert c == [f"T{i:02d}" for i in range(27)]     # ni ETF, ni Nasdaq seul, ni détresse ; pas de limite à 40


def test_z_score_ignore_pour_le_secteur_financier(monkeypatch):
    """§ 4.42 : une banque saine a mécaniquement un Z-Score bas (JPMorgan : 0,62) ; le filtre ne s'applique qu'hors finance."""
    monkeypatch.setattr(pf, "FILTRE_DETRESSE", True)
    raw, snap = _marche(n_titres=12, jours=800)
    snap["indice"], snap["is_etf"] = "S&P 500", False
    snap["secteur"] = ["Financials", "Industrials"] + ["Utilities"] * 10
    snap["z_score"] = [0.62, 0.62] + [None] * 10
    c = pf.candidats(raw, snap)
    assert "T00" in c and "T01" not in c and len(c) == 11


def test_chocs_historiques_trouve_sommet_creux_et_retour():
    from thesee import portefeuille as pf
    jours = pd.bdate_range("2019-06-03", "2021-06-30")
    spy = pd.Series(100.0, index=jours)
    spy[(jours >= "2020-01-02") & (jours <= "2020-02-19")] = np.linspace(100, 110, ((jours >= "2020-01-02") & (jours <= "2020-02-19")).sum())
    i_s, i_c = jours.get_loc(pd.Timestamp("2020-02-19")), jours.get_loc(pd.Timestamp("2020-03-23"))
    spy.iloc[i_s:i_c + 1] = np.linspace(110, 72, i_c - i_s + 1)
    spy.iloc[i_c + 1:] = np.minimum(72 + np.arange(1, len(jours) - i_c) * 0.5, 120)
    lignes = []
    for d, p in spy.items():
        lignes += [{"symbol": "SPY", "date": d, "close": p}, {"symbol": "AAA", "date": d, "close": 2 * p}]
        if d >= pd.Timestamp("2020-06-01"):
            lignes.append({"symbol": "NEW", "date": d, "close": 10.0})   # introduit après la crise
    c = pf.chocs_historiques(pd.DataFrame(lignes), ["AAA", "NEW"])
    covid = [x for x in c["crises"] if x["nom"].startswith("2020")][0]
    assert covid["debut"] == "2020-02-19" and covid["fin"] == "2020-03-23"
    assert abs(covid["marche"] - (72 / 110 - 1)) < 1e-9
    assert covid["retour_jours"] == int(np.ceil((110 - 72) / 0.5))
    k = c["crises"].index(covid)
    assert abs(c["rendements"][0][k] - (72 / 110 - 1)) < 1e-9 and c["rendements"][1][k] is None


def test_chocs_historiques_sans_indice():
    from thesee import portefeuille as pf
    raw = pd.DataFrame({"symbol": ["AAA"], "date": [pd.Timestamp("2020-01-02")], "close": [1.0]})
    assert pf.chocs_historiques(raw, ["AAA"]) is None


def test_univers_publie_tous_les_titres_suivis():
    """L'appli peut chercher et imposer un titre hors S&P 500 ; l'univers du S&P 500 et le conseil ne changent pas (§ 4.39)."""
    raw, snap = _marche(n_titres=24, jours=800)
    snap["indice"] = ["S&P 500"] * 21 + ["ETF", "Nasdaq-100", "S&P 500"]
    snap["is_etf"] = [False] * 21 + [True, False, False]
    assert pf.candidats(raw, snap, tous=True) == [f"T{i:02d}" for i in range(24)]
    reco = pf.portefeuille_recommande(raw, snap)
    u = reco["univers_facteurs"]
    assert "T21" not in u["symbols"] and "T22" not in u["symbols"]            # anciennes versions de l'appli : inchangé
    h = u["hors_sp500"]
    assert h["symbols"] == ["T21", "T22"]
    assert len(h["beta"]) == len(h["mu_hist"]) == len(h["facteurs"]) == len(h["idio"]) == 2
    assert len(h["facteurs"][0]) == len(u["facteurs"][0])                      # mêmes facteurs
    assert all(l["symbol"] not in h["symbols"] for l in reco["lignes"])         # conseil : S&P 500 seulement
    assert "T21" in reco["titres"]                                             # infos publiées pour la recherche


def test_projection_hors_indice_conserve_variance_et_covariances():
    """Un titre projeté sur les facteurs garde sa variance exacte et des covariances proches avec le S&P 500."""
    rng = np.random.default_rng(5)
    f = rng.normal(0, 0.01, (900, 3))
    R = pd.DataFrame(f @ rng.normal(1, 0.5, (3, 60)) + rng.normal(0, 0.008, (900, 60)),
                     index=pd.bdate_range("2023-01-02", periods=900), columns=[f"S{i}" for i in range(60)])
    sp, hors = R.iloc[:, :50], R.iloc[:, 50:]
    cov = np.cov(sp.values.T) * pf.JOURS
    B, _ = pf.facteurs(cov)
    m = sp.mean(axis=1)
    h = pf.projeter_hors_indice(sp, B, m, hors)
    Bh, Dh = np.array(h["facteurs"]), np.array(h["idio"])
    vraie = np.cov(R.values.T)[50:, :50] * pf.JOURS
    assert np.allclose((Bh ** 2).sum(axis=1) + Dh, hors.var().values * pf.JOURS, rtol=1e-4)
    assert np.abs(Bh @ B.T - vraie).max() / np.abs(vraie).max() < 0.05


def test_une_ligne_par_societe():
    """§ 4.56 : la catégorie secondaire sort quand la principale est là ; seule, ou incluse par l'utilisateur, elle reste."""
    assert pf.une_ligne_par_societe(["AAPL", "GOOG", "GOOGL", "FOX", "NWS", "NWSA"]) == ["AAPL", "GOOGL", "FOX", "NWSA"]
    assert pf.une_ligne_par_societe(["GOOG", "MSFT"]) == ["GOOG", "MSFT"]
    assert pf.une_ligne_par_societe(["GOOG", "GOOGL"], imposes=["GOOG"]) == ["GOOG", "GOOGL"]


def test_candidats_une_categorie_par_societe():
    """§ 4.56 : GOOG hors du conseil mais dans la liste complète (autres titres, que l'utilisateur peut inclure)."""
    raw, snap = _marche(n_titres=9, jours=800)
    noms = {"T00": "GOOGL", "T01": "GOOG"}
    raw["symbol"], snap["symbol"] = raw["symbol"].replace(noms), snap["symbol"].replace(noms)
    snap["indice"], snap["is_etf"] = "S&P 500", False
    c = pf.candidats(raw, snap)
    assert "GOOGL" in c and "GOOG" not in c and len(c) == 8
    assert "GOOG" in pf.candidats(raw, snap, tous=True)
