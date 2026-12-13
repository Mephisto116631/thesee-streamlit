# inference.py
# ==============================================================================
# INFÉRENCE POUR LES ESSAIS DE LABORATOIRE (règles v2 : docs/METHODE.md § 4.12)
# Écart de perte d_t entre deux méthodes, une valeur par date (déjà moyennée sur les titres :
# c'est l'estimateur de type Driscoll-Kraay, la dépendance transversale est absorbée).
#   - variance de long terme par EWC (Lazarus, Lewis, Stock & Watson 2018), loi t à ν degrés de liberté
#   - n effectif, écart minimal détectable (MDE), intervalle de confiance
#   - Holm (1979) ; maximum attendu de t sous la nulle pour N essais (Bailey & López de Prado 2014)
#   - StepM (Romano & Wolf 2005) et MCS (Hansen, Lunde & Nason 2011), bootstrap par blocs circulaires (§ 4.57)
# ==============================================================================
import numpy as np
from scipy import stats

PUISSANCE = 0.80
ALPHA = 0.05


def nu_ewc(T: int, h_dates: float) -> int:
    """Degrés de liberté EWC : 0,4·T^(2/3) (Lazarus et al.), plafonné à T/(2h) (chevauchement, règle heuristique § 3.1)."""
    return int(max(2, min(np.floor(0.4 * T ** (2 / 3)), np.floor(T / (2 * max(h_dates, 1.0))))))


def variance_long_terme_ewc(d: np.ndarray, nu: int) -> float:
    """Ω̂ = (1/ν) Σ_j Λ_j², Λ_j = T^(-1/2) Σ_t √2 cos(π j (t−½)/T) (d_t − d̄)."""
    d = np.asarray(d, float)
    T = len(d)
    e = d - d.mean()
    t = np.arange(1, T + 1)
    lam = np.array([np.sqrt(2.0) * np.sum(np.cos(np.pi * j * (t - 0.5) / T) * e) / np.sqrt(T) for j in range(1, nu + 1)])
    return float(np.mean(lam ** 2))


def t_moyenne(x, h_dates: float) -> dict:
    """Moyenne d'une série datée dont les termes se chevauchent sur `h_dates` dates (METHODE § 4.82) : t tiré de la variance de long
    terme EWC, à comparer à une loi de Student à ν degrés de liberté. « n_effectif » = ν + 1, pour que les seuils existants
    (`modele_horizon.seuil_t`, ddl = n_effectif − 1) s'appliquent à ν degrés. Série trop courte ou constante : t = 0."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    T = len(x)
    m = float(x.mean()) if T else 0.0
    if T < 3 or float(np.var(x)) == 0.0:
        return {"t": 0.0, "ecart": m, "erreur_type": None, "nu": 1, "n_effectif": 2.0, "n_dates": T}
    nu = nu_ewc(T, h_dates)
    se = float(np.sqrt(max(variance_long_terme_ewc(x, nu), 1e-18) / T))
    return {"t": float(m / se), "ecart": m, "erreur_type": se, "nu": nu, "n_effectif": float(nu + 1), "n_dates": T}


def intervalle_moyenne(x, h_dates: float, niveau: float = 0.95) -> tuple[float, float, dict]:
    """Intervalle de confiance de la moyenne (Student à ν degrés, erreur-type EWC ; § 4.82)."""
    r = t_moyenne(x, h_dates)
    if r["erreur_type"] is None:
        return r["ecart"], r["ecart"], r
    demi = float(stats.t.ppf(0.5 + niveau / 2, r["nu"])) * r["erreur_type"]
    return r["ecart"] - demi, r["ecart"] + demi, r


def rapport_dm(d, h_dates: float, alpha: float = ALPHA) -> dict:
    """Rapport complet d'un écart de perte moyen (d < 0 : la méthode A est meilleure que B si d = perte_A − perte_B)."""
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    T = len(d)
    if T < 30:
        return {"n_dates": T}
    nu = nu_ewc(T, h_dates)
    om = variance_long_terme_ewc(d, nu)
    se = float(np.sqrt(max(om, 1e-18) / T))
    m = float(d.mean())
    t_obs = m / se
    tcrit = float(stats.t.ppf(1 - alpha / 2, nu))
    mde = float((tcrit + stats.t.ppf(PUISSANCE, nu)) * se)
    return {
        "n_dates": T, "ecart": m, "erreur_type": se, "t": float(t_obs), "nu": nu,
        "p_bilatere": float(2 * (1 - stats.t.cdf(abs(t_obs), nu))), "p_unilateral_A_meilleur": float(stats.t.cdf(t_obs, nu)),
        "ic95": [m - tcrit * se, m + tcrit * se],
        "n_effectif": float(T * d.var(ddof=1) / max(om, 1e-18)),
        "mde_80": mde, "ecart_sur_mde": float(abs(m) / mde) if mde > 0 else None,
    }


def holm(p: dict[str, float], alpha: float = ALPHA) -> dict[str, dict]:
    """Holm (1979) : rejets pas-à-pas, même contrôle du FWER que Bonferroni, jamais moins puissant."""
    ordre = sorted(p, key=lambda k: p[k])
    m, rejet, bloque = len(ordre), {}, False
    for i, k in enumerate(ordre):
        seuil = alpha / (m - i)
        ok = (not bloque) and p[k] <= seuil
        bloque = bloque or not ok
        rejet[k] = {"p": p[k], "seuil_holm": seuil, "rejete": bool(ok)}
    return rejet


def t_max_attendu(n_essais: int) -> float:
    """E[max] de N statistiques normales indépendantes sous la nulle (Bailey & López de Prado 2014)."""
    if n_essais <= 1:
        return 0.0
    g = 0.5772156649
    return float((1 - g) * stats.norm.ppf(1 - 1 / n_essais) + g * stats.norm.ppf(1 - 1 / (n_essais * np.e)))


# ------------------------------------------------------------------------------
# Toutes les méthodes jugées ensemble (docs/METHODE.md § 4.57)
# ------------------------------------------------------------------------------
ALPHA_MCS = 0.10
N_TIRAGES = 2000


def blocs_bootstrap(pertes, bloc: int, n_tirages: int = N_TIRAGES, graine: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Bootstrap par blocs circulaires de `bloc` dates (Politis & Romano 1992). Retourne (moyennes des T blocs possibles,
    forme (T, m) ; moyennes des k blocs tirés à chaque tirage, forme (n_tirages, k, m)), k = ⌈T / bloc⌉."""
    L = np.asarray(pertes, float)
    L = L[:, None] if L.ndim == 1 else L
    T = len(L)
    b = int(max(1, min(bloc, T)))
    k = int(np.ceil(T / b))
    ext = np.vstack([L, L[: b - 1]])                                   # la série « tourne » : blocs circulaires
    cs = np.vstack([np.zeros((1, L.shape[1])), np.cumsum(ext, axis=0)])
    moy_bloc = (cs[b:b + T] - cs[:T]) / b                              # moyenne des b dates à partir de chaque début
    debuts = np.random.default_rng(graine).integers(0, T, size=(n_tirages, k))
    return moy_bloc, moy_bloc[debuts]


def moyennes_bootstrap(pertes, bloc: int, n_tirages: int = N_TIRAGES, graine: int = 0) -> np.ndarray:
    """Moyenne de chaque colonne à chaque tirage, forme (n_tirages, m)."""
    return blocs_bootstrap(pertes, bloc, n_tirages, graine)[1].mean(axis=1)


def _studentiser(moy_bloc: np.ndarray, tires: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """t observés et t bootstrap recentrés. Chaque tirage a SA propre erreur-type (écart-type de ses k blocs / √k) :
    l'incertitude sur l'erreur-type est ainsi prise en compte, comme la loi de Student du § 4.12 (règle 3).
    L'erreur-type observée est celle du même estimateur sous le bootstrap (blocs circulaires possibles)."""
    k = tires.shape[1]
    ecart = moy_bloc.mean(axis=0)                                      # = moyenne des pertes (chaque date est dans b blocs)
    se_obs = moy_bloc.std(axis=0) / np.sqrt(k)
    se_tir = tires.std(axis=1, ddof=1) / np.sqrt(k)
    t = np.divide(ecart, se_obs, out=np.zeros_like(ecart), where=se_obs > 1e-15)
    z = np.divide(tires.mean(axis=1) - ecart, se_tir, out=np.zeros_like(se_tir), where=se_tir > 1e-15)
    return t, z


def stepm(ecarts: dict, bloc: int, alpha: float = ALPHA, n_tirages: int = N_TIRAGES, graine: int = 0) -> dict:
    """StepM studentisé, unilatéral (Romano & Wolf 2005). `ecarts[k]` : série par date, > 0 quand la méthode jugée bat
    la référence k (perte de k − perte de la méthode). Rejette pas à pas les références battues, taux d'erreur de la
    famille contrôlé à `alpha`. La 1re étape est le « reality check » studentisé de White (2000)."""
    noms = list(ecarts)
    D = np.column_stack([np.asarray(ecarts[n], float) for n in noms])
    moy_bloc, tires = blocs_bootstrap(D, bloc, n_tirages, graine)
    t, z = _studentiser(moy_bloc, tires)
    m = D.mean(axis=0)
    actifs, etapes = list(range(len(noms))), []
    while actifs:
        seuil = float(np.quantile(z[:, actifs].max(axis=1), 1 - alpha))
        nouveaux = [i for i in actifs if t[i] > seuil]
        etapes.append({"seuil": seuil, "battues": [noms[i] for i in nouveaux]})
        if not nouveaux:
            break
        actifs = [i for i in actifs if i not in nouveaux]
    return {"ecart": {n: float(m[i]) for i, n in enumerate(noms)}, "t": {n: float(t[i]) for i, n in enumerate(noms)},
            "p_reality_check": float((z.max(axis=1) >= t.max()).mean()),
            "battues": [n for e in etapes for n in e["battues"]], "etapes": etapes, "n_dates": int(len(D)), "bloc": int(bloc)}


def mcs(pertes: dict, bloc: int, alpha: float = ALPHA_MCS, n_tirages: int = N_TIRAGES, graine: int = 0) -> dict:
    """Ensemble des meilleures méthodes (Hansen, Lunde & Nason 2011), statistique T_max. `pertes[k]` : perte par date
    (plus bas = mieux). Élimine la méthode au plus grand écart studentisé à la moyenne des restantes ; la p-value MCS
    d'une méthode est le maximum des p-values jusqu'à son élimination (1 pour la dernière). Ensemble : p-value ≥ alpha."""
    noms = list(pertes)
    L = np.column_stack([np.asarray(pertes[n], float) for n in noms])
    moy_bloc, tires = blocs_bootstrap(L, bloc, n_tirages, graine)
    restants, p_mcs, p_max, elimination = list(range(len(noms))), {}, 0.0, []
    while len(restants) > 1:
        ob = moy_bloc[:, restants] - moy_bloc[:, restants].mean(axis=1, keepdims=True)   # écart à la moyenne des restantes
        tb = tires[:, :, restants] - tires[:, :, restants].mean(axis=2, keepdims=True)
        t, z = _studentiser(ob, tb)
        p = float((z.max(axis=1) >= t.max()).mean())
        p_max = max(p_max, p)
        pire = restants[int(np.argmax(t))]
        p_mcs[noms[pire]] = p_max
        elimination.append({"methode": noms[pire], "t_max": float(t.max()), "p": p})
        restants.remove(pire)
    p_mcs[noms[restants[0]]] = 1.0
    return {"perte_moyenne": {n: float(L[:, i].mean()) for i, n in enumerate(noms)}, "p": p_mcs,
            "ensemble": [n for n in noms if p_mcs[n] >= alpha], "elimination": elimination, "alpha": alpha,
            "n_dates": int(len(L)), "bloc": int(bloc)}


def simuler_taille(n_sims: int = 1000, T: int = 920, m: int = 5, bloc: int = 100, n_tirages: int = 999,
                   ecart_pire: float = 3.0, graine: int = 0, chevauchement: int = 25, persistance: float = 0.0) -> dict:
    """Vérification de l'outil (§ 4.57) : pertes égales en moyenne, bruit en moyenne mobile sur `bloc` dates plus un facteur
    commun (`chevauchement` dates, indépendant de la longueur `bloc` du bootstrap ; `persistance` : AR(1) en plus). Taux de rejet à tort de StepM (méthode 0 contre les autres), part des tirages où le MCS garde toutes les méthodes,
    et part des tirages où une méthode pire de `ecart_pire` erreurs-types est éliminée (StepM la bat, le MCS l'exclut)."""
    rng = np.random.default_rng(graine)
    rejet, garde, elim_mcs, battue = 0, 0, 0, 0

    def bruit(n):
        h = chevauchement
        if n > 1:
            return np.column_stack([bruit(1) for _ in range(n)])
        e = np.convolve(rng.normal(size=T + h - 1), np.ones(h) / np.sqrt(h), "valid")[:T]
        for i in range(1, T * (persistance > 0)):          # mémoire plus longue que le chevauchement (AR(1) en plus)
            e[i] += persistance * e[i - 1]
        return e * np.sqrt(1 - persistance ** 2)

    for i in range(n_sims):
        L = 1.0 + 0.6 * bruit(1)[:, None] + bruit(m)
        sm = stepm({f"r{k}": L[:, k] - L[:, 0] for k in range(1, m)}, bloc, n_tirages=n_tirages, graine=i)
        rejet += bool(sm["battues"])
        garde += len(mcs({f"m{k}": L[:, k] for k in range(m)}, bloc, n_tirages=n_tirages, graine=i)["ensemble"]) == m
        # alternative : la dernière méthode est pire de `ecart_pire` erreurs-types de son écart à la méthode 0
        d = L[:, m - 1] - L[:, 0]
        se = moyennes_bootstrap(d, bloc, 200, graine=i)[:, 0].std(ddof=1)
        L2 = L.copy()
        L2[:, m - 1] += ecart_pire * se
        elim_mcs += "m%d" % (m - 1) not in mcs({f"m{k}": L2[:, k] for k in range(m)}, bloc, n_tirages=n_tirages, graine=i)["ensemble"]
        battue += f"r{m - 1}" in stepm({f"r{k}": L2[:, k] - L2[:, 0] for k in range(1, m)}, bloc, n_tirages=n_tirages,
                                       graine=i)["battues"]
    return {"n_sims": n_sims, "T": T, "m": m, "bloc": bloc, "chevauchement": chevauchement, "persistance": persistance, "stepm_rejet_a_tort": rejet / n_sims,
            "mcs_garde_toutes": garde / n_sims, "mcs_elimine_la_pire": elim_mcs / n_sims, "stepm_bat_la_pire": battue / n_sims}
