"""Inférence des essais : EWC, Holm, maximum attendu, puissance."""
import numpy as np
from thesee import inference as inf


def test_ewc_dimensionne_sous_chevauchement():
    """Sous la nulle avec chevauchement de 25 dates, le rejet à 5 % doit rester proche de 5 % (et bien moins sur-rejeter que l'iid)."""
    from scipy import stats
    rng = np.random.default_rng(0)
    T, h, n, rej_ewc, rej_iid = 600, 25, 300, 0, 0
    nu = inf.nu_ewc(T, h)
    for _ in range(n):
        d = np.convolve(rng.normal(size=T + h), np.ones(h) / np.sqrt(h), "valid")[:T]
        om = inf.variance_long_terme_ewc(d, nu)
        rej_ewc += abs(d.mean() / np.sqrt(om / T)) > stats.t.ppf(0.975, nu)
        rej_iid += abs(d.mean() / (d.std(ddof=1) / np.sqrt(T))) > 1.96
    assert rej_ewc / n < 0.10 and rej_iid / n > 0.40


def test_rapport_detecte_un_vrai_ecart_et_donne_un_mde():
    rng = np.random.default_rng(1)
    d = rng.normal(-0.5, 1.0, 400)
    r = inf.rapport_dm(d, 5)
    assert r["t"] < -3 and r["p_unilateral_A_meilleur"] < 0.01 and r["mde_80"] > 0 and r["ic95"][1] < 0


def test_holm_au_moins_aussi_puissant_que_bonferroni():
    p = {"a": 0.004, "b": 0.011, "c": 0.02, "d": 0.4}
    h = inf.holm(p)
    bonf = {k for k, v in p.items() if v <= 0.05 / len(p)}
    assert bonf <= {k for k, v in h.items() if v["rejete"]}


def test_t_max_attendu_croit_avec_le_nombre_d_essais():
    assert inf.t_max_attendu(1) == 0 < inf.t_max_attendu(5) < inf.t_max_attendu(50)


def test_blocs_bootstrap_circulaires():
    """Chaque date est dans exactement `bloc` blocs : la moyenne des blocs possibles est la moyenne de la série."""
    x = np.arange(10.0)
    moy_bloc, tires = inf.blocs_bootstrap(x, 3, n_tirages=50)
    assert np.isclose(moy_bloc.mean(), x.mean()) and np.isclose(moy_bloc[9, 0], (9 + 0 + 1) / 3)
    assert tires.shape == (50, 4, 1)


def test_stepm_et_mcs_taille_et_puissance():
    """Vérification réduite de l'outil (§ 4.57 ; la version complète : simuler_taille, 1 000 tirages)."""
    r = inf.simuler_taille(n_sims=120, T=600, bloc=100, n_tirages=299)
    assert r["stepm_rejet_a_tort"] <= 0.12 and r["mcs_garde_toutes"] >= 0.78
    assert r["mcs_elimine_la_pire"] >= 0.5


def test_mcs_garde_la_meilleure_et_ecarte_une_nettement_pire():
    rng = np.random.default_rng(3)
    T = 800
    commun = rng.normal(size=T)
    p = {"a": 1 + commun + rng.normal(0, 0.3, T), "b": 1.02 + commun + rng.normal(0, 0.3, T),
         "c": 1.5 + commun + rng.normal(0, 0.3, T)}
    m = inf.mcs(p, bloc=20, n_tirages=499)
    assert "a" in m["ensemble"] and "c" not in m["ensemble"] and max(m["p"]["a"], m["p"]["b"]) == 1.0
    s = inf.stepm({"c": p["c"] - p["a"], "b": p["b"] - p["a"]}, bloc=20, n_tirages=499)
    assert "c" in s["battues"]


# ------------------------------------------------------------------------------
# § 4.82 : t d'une moyenne de série qui se chevauche, partout le même
# ------------------------------------------------------------------------------
def test_t_moyenne_degres_de_liberte_et_n_effectif():
    rng = np.random.default_rng(0)
    x = rng.normal(0.1, 1.0, 919)
    r = inf.t_moyenne(x, 25.2)
    assert r["nu"] == inf.nu_ewc(919, 25.2) == 18 and r["n_effectif"] == 19.0
    assert r["n_dates"] == 919 and r["erreur_type"] > 0


def test_t_moyenne_serie_constante_ou_courte():
    assert inf.t_moyenne(np.ones(50), 5)["t"] == 0.0
    assert inf.t_moyenne([0.1, 0.2], 5)["t"] == 0.0


def test_t_moyenne_taille_du_test_avec_persistance():
    """§ 4.82 : moyennes mobiles sur 25 dates d'un processus persistant (AR(1), φ = 0,9), nulle vraie. Le t EWC garde une taille
    proche de 5 % ; l'ancienne règle « n effectif = N / h » rejette à tort nettement plus souvent."""
    from scipy import stats
    rng = np.random.default_rng(1)
    h, T, n, rejets, rejets_naifs = 25, 900, 150, 0, 0
    for _ in range(n):
        e = rng.normal(size=T + h + 300)
        u = np.empty_like(e)
        u[0] = e[0]
        for k in range(1, len(e)):
            u[k] = 0.9 * u[k - 1] + e[k]
        x = np.convolve(u[300:], np.ones(h) / h, mode="valid")[:T]
        r = inf.t_moyenne(x, h)
        rejets += abs(r["t"]) > stats.t.ppf(0.975, r["nu"])
        n_eff = T / h
        rejets_naifs += abs(x.mean() / x.std() * np.sqrt(n_eff)) > stats.t.ppf(0.975, n_eff - 1)
    assert rejets / n < 0.10 and rejets < rejets_naifs


def test_intervalle_moyenne_contient_la_moyenne():
    rng = np.random.default_rng(2)
    bas, haut, r = inf.intervalle_moyenne(rng.normal(0.55, 0.1, 300), 25)
    assert bas < r["ecart"] < haut
