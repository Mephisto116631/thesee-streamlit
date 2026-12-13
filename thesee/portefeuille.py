# portefeuille.py
# ==============================================================================
# PORTEFEUILLE RECOMMANDÉ — calculé par le cron, affiché par l'appli
# ==============================================================================
# Méthode (journal des choix et des hypothèses : docs/METHODE.md) :
#   1. Candidats : TOUS les membres actuels du S&P 500 (hors ETF) ayant 3 ans
#      d'historique, hors titres en détresse (Z-Score < 1,81). Pas de présélection
#      par momentum : ce pari n'a pas été probant au laboratoire.
#   2. Risque : covariance Ledoit-Wolf sur 3 ans, mise sous forme factorielle
#      Σ ≈ B·Bᵀ + D (20 composantes principales + risque propre de chaque titre,
#      variance de chaque titre conservée exactement). Assez légère pour l'appli.
#   3. Rendements attendus = 90 % CAPM (taux sans risque + bêta x prime de risque
#      de 5 %) + 10 % historique. Hypothèse de long terme, pas une prévision.
#   4. Optimisation de Markowitz par gradient projeté accéléré (FISTA), MÊME
#      algorithme que l'appli (mobile/src/optim.ts) : pour une grille de compromis
#      λ, min wᵀΣw − λ·wᵀμ sous 0 ≤ w ≤ 20 %, Σw = 1. Chaque λ donne un point de
#      la frontière efficiente ; le portefeuille conseillé est celui au meilleur
#      ratio de Sharpe.
#   5. Épuration : au plus 12 lignes d'au moins 3 %, en ré-optimisant sur les
#      titres retenus.
# Les statistiques (rendement, volatilité, perte max) sont mesurées sur l'année
# passée : elles décrivent ce qu'aurait fait CE portefeuille, pas une promesse.
# ==============================================================================
import numpy as np
import pandas as pd

from thesee import modele_horizon as mh

RF = 0.0435             # taux sans risque de repli et du laboratoire (le cron lit le taux du jour : METHODE § 2.1)
N_CANDIDATS = 40        # ancienne présélection par momentum (gardée pour le backtest comparatif)
N_FACTEURS = 20         # composantes principales de la covariance publiée
ITERATIONS = 400        # itérations FISTA (comme l'appli)
N_LAMBDAS = 18          # points de la grille de compromis (comme l'appli)
POIDS_MAX = 0.20
POIDS_MIN = 0.03
N_MAX_LIGNES = 12       # au-delà, trop de petits ordres pour un petit capital
PLAFOND_SECTEUR = 0.30  # plafond par secteur à l'essai au laboratoire (METHODE § 4.53) ; pas appliqué au conseil
POIDS_HISTORIQUE = 0.1  # part du rendement historique dans le rendement attendu
PRIME_RISQUE = 0.05     # prime de risque actions de long terme (au-dessus du taux sans risque)
INDICE_MARCHE = "SPY"
JOURS = 252
JOURS_ESTIMATION = 3 * 252  # 3 ans pour estimer rendements et covariance (plus stable qu'1 an)
N_FRONTIERE = 12
BLUME = (0.67, 0.33)    # β' = 0,67 β + 0,33 (Blume, 1971) : à l'essai au laboratoire (METHODE § 4.81), pas appliqué au conseil
CIBLES_COVARIANCE = ("identite", "correlation_constante")   # cible de Ledoit-Wolf ; « identite » en service (§ 4.81)


def _matrice_rendements(market_raw: pd.DataFrame, symboles: list[str], jours: int = JOURS) -> pd.DataFrame:
    px = mh.cours_ajustes(market_raw, symboles)          # rentabilités dividendes compris (METHODE § 4.28)
    px = px.iloc[-(jours + 1):]
    px = px.dropna(axis=1, thresh=int(len(px) * 0.95)).ffill().dropna()
    return px.pct_change().dropna()


def rendements_marche(R: pd.DataFrame, marche: pd.Series | None) -> pd.Series:
    """Rentabilités de l'indice aux jours de R où elles existent (METHODE § 4.78 : un jour sans cours de l'indice est retiré, jamais
    compté à 0). Sans indice : moyenne des titres, chaque jour."""
    if marche is None:
        return R.mean(axis=1)
    return marche.reindex(R.index).dropna()


def betas(R: pd.DataFrame, m: pd.Series) -> np.ndarray:
    """Bêta de chaque titre face à `m` (rendements_marche), sur les seuls jours communs. 1 si l'indice ne bouge pas."""
    Rm = R.loc[R.index.intersection(m.index)]
    m = m.reindex(Rm.index)
    var_m = float(m.var())
    return np.array([float(Rm[c].cov(m)) / var_m if var_m > 0 else 1.0 for c in R.columns])


def retrecir_beta(b) -> np.ndarray:
    """Bêta de Blume (METHODE § 4.81) : les bêtas reviennent vers 1, β' = 0,67 β + 0,33."""
    return BLUME[0] * np.asarray(b, float) + BLUME[1]


def covariance_ledoit_wolf(X, cible: str = "identite") -> np.ndarray:
    """Covariance (quotidienne) rétrécie de Ledoit et Wolf, vers la cible demandée (METHODE § 4.81).
    « identite » : variance moyenne × identité (Ledoit et Wolf, 2004, JMVA ; scikit-learn, en service).
    « correlation_constante » : mêmes variances que l'échantillon, corrélation moyenne partout ailleurs (Ledoit et Wolf, 2004,
    « Honey, I shrunk the sample covariance matrix », JPM) ; intensité optimale estimée comme dans leur code de référence."""
    X = np.asarray(X, float)
    if cible == "identite":
        from sklearn.covariance import LedoitWolf
        return LedoitWolf().fit(X).covariance_
    if cible != "correlation_constante":
        raise ValueError(f"cible de covariance inconnue : {cible}")
    t, n = X.shape
    X = X - X.mean(axis=0)
    S = X.T @ X / t
    var = np.diag(S).copy()
    sd = np.sqrt(var)
    r_bar = (np.sum(S / np.outer(sd, sd)) - n) / (n * (n - 1))
    F = r_bar * np.outer(sd, sd)
    np.fill_diagonal(F, var)
    Y = X ** 2
    phi_mat = Y.T @ Y / t - 2 * (X.T @ X) * S / t + S ** 2
    phi = phi_mat.sum()
    aide = X.T @ X / t
    theta = (X ** 3).T @ X / t - np.diag(aide)[:, None] * S - aide * var[:, None] + var[:, None] * S
    np.fill_diagonal(theta, 0.0)
    rho = np.trace(phi_mat) + r_bar * np.sum(np.outer(1 / sd, sd) * theta)
    gamma = np.linalg.norm(S - F, "fro") ** 2
    delta = max(0.0, min(1.0, (phi - rho) / gamma / t)) if gamma > 0 else 1.0
    return delta * F + (1 - delta) * S


def estimations(R: pd.DataFrame, marche: pd.Series | None = None, rf: float = RF,
                poids_historique: float = POIDS_HISTORIQUE, beta_blume: bool = False,
                cible_cov: str = "identite") -> tuple[np.ndarray, np.ndarray]:
    """(rendements attendus annuels, covariance annuelle Ledoit-Wolf).

    Rendement attendu = 90 % modèle CAPM (taux sans risque + bêta x prime de risque
    de 5 %) + 10 % historique. Les titres sont présélectionnés parce qu'ils ont
    monté : leur rendement historique surestime fortement le futur (biais de
    sélection). Le CAPM ne récompense que le risque de marché (bêta).
    poids_historique : part du rendement historique (essai du § 4.79 : 0 = CAPM seul).
    beta_blume, cible_cov : estimateurs à l'essai au § 4.81 (par défaut : ceux en service).
    """
    cov = covariance_ledoit_wolf(R.values, cible_cov) * JOURS
    mu_hist = R.mean().values * JOURS
    b = betas(R, rendements_marche(R, marche))
    mu_capm = rf + (retrecir_beta(b) if beta_blume else b) * PRIME_RISQUE
    mu = (1 - poids_historique) * mu_capm + poids_historique * mu_hist
    return mu, cov


def ingredients(R: pd.DataFrame, marche: pd.Series | None = None, hors: pd.DataFrame | None = None) -> dict:
    """Données brutes pour que l'appli recalcule la frontière avec SES hypothèses
    (taux sans risque, prime de risque, part d'historique, plafonds...).

    {symbols, mu_hist (annuel), beta, facteurs (n x k), idio (n), jours} :
    covariance annuelle Ledoit-Wolf = facteurs·facteursᵀ + diag(idio).
    """
    from sklearn.covariance import LedoitWolf
    cov = LedoitWolf().fit(R.values).covariance_ * JOURS
    B, D = facteurs(cov)
    m = rendements_marche(R, marche)
    return {
        "symbols": list(R.columns),
        "mu_hist": [float(x) for x in R.mean().values * JOURS],
        "beta": [float(b) for b in betas(R, m)],
        "facteurs": [[float(f"{x:.6g}") for x in row] for row in B],
        "idio": [float(f"{x:.6g}") for x in D],
        "jours": int(len(R)),
    } | ({"hors_sp500": projeter_hors_indice(R, B, m, hors)} if hors is not None and hors.shape[1] else {})


def projeter_hors_indice(R: pd.DataFrame, B: np.ndarray, m: pd.Series, hors: pd.DataFrame) -> dict:
    """Titres suivis hors S&P 500 (Nasdaq-100, ETF) exprimés sur les facteurs du S&P 500 (docs/METHODE.md § 4.39).
    L'univers du S&P 500 publié reste identique ; chaque autre titre reçoit des expositions b_j aux mêmes facteurs :
    b_jk = 252 · cov(r_j, R·B_k) / λ_k (λ_k = |B_k|²), d'où cov(j, i) ≈ b_j·B_i, et un risque propre qui conserve
    exactement sa variance. L'appli ne s'en sert que si l'utilisateur impose le titre."""
    H = hors.reindex(R.index)
    H = H.loc[:, H.notna().mean() >= 0.95].fillna(0.0)
    if not H.shape[1]:
        return {}
    lam = np.clip((B ** 2).sum(axis=0), 1e-12, None)
    X = R.values - R.values.mean(axis=0)
    Y = H.values - H.values.mean(axis=0)
    F = X @ B                                              # portefeuilles des facteurs, jour par jour
    Bh = JOURS * (Y.T @ F) / max(len(R) - 1, 1) / lam
    var = JOURS * Y.var(axis=0, ddof=1)
    Dh = np.clip(var - (Bh ** 2).sum(axis=1), 1e-10, None)
    return {
        "symbols": list(H.columns),
        "mu_hist": [float(x) for x in H.mean().values * JOURS],
        "beta": [float(b) for b in betas(H, m)],
        "facteurs": [[float(f"{x:.6g}") for x in row] for row in Bh],
        "idio": [float(f"{x:.6g}") for x in Dh],
    }


# ------------------------------------------------------------------------------
# Covariance factorielle et optimiseur (identique à mobile/src/optim.ts)
# ------------------------------------------------------------------------------
def facteurs(cov: np.ndarray, k: int = N_FACTEURS) -> tuple[np.ndarray, np.ndarray]:
    """Σ ≈ B·Bᵀ + diag(D) : k premières composantes principales + risque propre.
    D est choisi pour que la variance de chaque titre soit EXACTEMENT conservée."""
    n = cov.shape[0]
    k = max(1, min(k, n - 1)) if n > 1 else 1
    val, vec = np.linalg.eigh(cov)
    ordre = np.argsort(val)[::-1][:k]
    B = vec[:, ordre] * np.sqrt(np.clip(val[ordre], 0, None))
    D = np.clip(np.diag(cov) - (B ** 2).sum(axis=1), 1e-10, None)
    return B, D


def _mul(B: np.ndarray, D: np.ndarray, w: np.ndarray) -> np.ndarray:
    return B @ (B.T @ w) + D * w


def variance(B: np.ndarray, D: np.ndarray, w: np.ndarray) -> float:
    return float(w @ _mul(B, D, w))


def _projeter_simplexe(v: np.ndarray, cap: float, mn: np.ndarray | None = None) -> np.ndarray:
    """Projection euclidienne sur {mn ≤ w ≤ cap, Σw = 1} : w = clip(v − τ, mn, cap), où τ annule
    Σw − 1. Cette somme est affine par morceaux en τ : la méthode de Newton tombe sur la valeur
    exacte en quelques pas (repli : dichotomie, comme l'appli)."""
    bas = mn if mn is not None else np.zeros_like(v)
    tau = float(np.mean(v) - 1 / len(v))
    for _ in range(30):
        w = np.clip(v - tau, bas, cap)
        ecart = w.sum() - 1
        if abs(ecart) < 1e-13:
            return w
        actifs = int(((v - tau > bas) & (v - tau < cap)).sum())
        if actifs == 0:
            break
        tau += ecart / actifs
    lo, hi = v.min() - cap - 1, v.max() + 1
    for _ in range(60):
        mid = (lo + hi) / 2
        if np.clip(v - mid, bas, cap).sum() > 1:
            lo = mid
        else:
            hi = mid
    return np.clip(v - (lo + hi) / 2, bas, cap)


def _decalage(somme, lo: np.ndarray, hi: np.ndarray, cible: np.ndarray, iters: int = 100,
              ignorer: np.ndarray | None = None) -> np.ndarray:
    """Résout somme(s) = cible pour chaque composante, somme décroissante et affine par morceaux en s, avec s dans [lo, hi].
    Newton (exact dès qu'on est sur le bon morceau), gardé dans l'intervalle ; sinon, milieu de l'intervalle.
    `ignorer` : composantes sans racine à chercher (comptées comme résolues)."""
    s = (lo + hi) / 2
    for _ in range(iters):
        val, pente = somme(s)
        ecart = val - cible
        fini = np.abs(ecart) < 1e-13
        if ignorer is not None:
            fini |= ignorer
        if fini.all():
            break
        lo = np.where(ecart > 0, s, lo)
        hi = np.where(ecart < 0, s, hi)
        with np.errstate(divide="ignore", invalid="ignore"):
            newton = s + ecart / pente
        ok = (pente > 0) & (newton > lo) & (newton < hi)
        s = np.where(fini, s, np.where(ok, newton, (lo + hi) / 2))
    return s


def capacite_groupes(groupes: np.ndarray, cap: float, plafond_groupe: float, mn: np.ndarray | None = None) -> float:
    """Somme maximale atteignable : Σ_k min(plafond du groupe k, n_k × cap). Le problème n'a de solution que si elle vaut au moins 1."""
    n_g = np.bincount(groupes)
    bas = np.bincount(groupes, weights=mn, minlength=len(n_g)) if mn is not None else np.zeros(len(n_g))
    return float(np.minimum(np.maximum(plafond_groupe, bas), n_g * cap).sum())


def codes_secteurs(symboles, secteurs: dict | None) -> np.ndarray:
    """Un code entier par titre pour le plafond par secteur (§ 4.53). Secteur inconnu : un groupe à lui seul (pas de plafond
    commun à des titres sans secteur, qui ne se ressemblent pas forcément)."""
    noms, codes = {}, []
    for k, s in enumerate(symboles):
        sec = (secteurs or {}).get(s)
        cle = sec if sec else f"?{k}"
        codes.append(noms.setdefault(cle, len(noms)))
    return np.asarray(codes, dtype=int)


def projeter(v: np.ndarray, cap: float, mn: np.ndarray | None = None, groupes: np.ndarray | None = None,
             plafond_groupe: float | None = None) -> np.ndarray:
    """Projection euclidienne sur {mn ≤ w ≤ cap, Σw = 1} et, si `groupes` est donné, Σ des poids de chaque groupe ≤ plafond
    (METHODE § 4.53). Les groupes (secteurs) ne se recouvrent pas : la solution exacte est w_i = clip(v_i − max(τ, s_k), mn, cap),
    où s_k ramène le groupe k à son plafond et τ ramène la somme à 1. Un groupe dont les minimums imposés dépassent le plafond
    garde leur total pour plafond. Si les plafonds rendent Σw = 1 impossible, ils sont ignorés."""
    w = _projeter_simplexe(v, cap, mn)
    if groupes is None or plafond_groupe is None:
        return w
    bas = mn if mn is not None else np.zeros_like(v)
    ng = int(groupes.max()) + 1
    n_g = np.bincount(groupes, minlength=ng)
    plafonds = np.maximum(plafond_groupe, np.bincount(groupes, weights=bas, minlength=ng))
    if (np.bincount(groupes, weights=w, minlength=ng) <= plafonds + 1e-12).all():
        return w                                   # le plafond ne mord pas : même solution
    if np.minimum(plafonds, n_g * cap).sum() < 1 - 1e-9:
        return w                                   # plafonds impossibles à tenir : ignorés
    actifs = n_g * cap > plafonds + 1e-12
    lo0, hi0 = float(v.min() - cap - 1.0), float(v.max() + 1.0)

    def somme_groupes(s):
        x = v - s[groupes]
        return (np.bincount(groupes, weights=np.clip(x, bas, cap), minlength=ng),
                np.bincount(groupes, weights=((x > bas) & (x < cap)).astype(float), minlength=ng))

    s_k = _decalage(somme_groupes, np.full(ng, lo0), np.full(ng, hi0), plafonds, ignorer=~actifs)
    s_k = np.where(actifs, s_k, -np.inf)

    def somme_totale(t):
        x = v - np.maximum(t[0], s_k)[groupes]
        libres = (t[0] > s_k)[groupes]
        return (np.array([np.clip(x, bas, cap).sum()]),
                np.array([float(((x > bas) & (x < cap) & libres).sum())]))

    tau = _decalage(somme_totale, np.array([lo0]), np.array([hi0]), np.array([1.0]))[0]
    return np.clip(v - np.maximum(tau, s_k)[groupes], bas, cap)


def resoudre(B: np.ndarray, D: np.ndarray, mu: np.ndarray, lam: float, cap: float,
             iters: int = ITERATIONS, mn: np.ndarray | None = None, groupes: np.ndarray | None = None,
             plafond_groupe: float | None = None) -> np.ndarray:
    """min wᵀΣw − λ·wᵀμ sur le simplexe plafonné (et, si demandé, plafonné par groupe : § 4.53), par FISTA."""
    n = len(mu)
    # Pas : 1 / constante de Lipschitz du gradient 2Σw ; ‖Σ‖ ≤ ‖B·Bᵀ‖ + max D, et ‖B·Bᵀ‖ est la
    # plus grande valeur propre de Bᵀ·B (petite matrice k x k : calcul exact et rapide)
    L = 2 * (float(np.linalg.eigvalsh(B.T @ B).max()) if B.size else 0.0) + 2 * float(D.max())
    pas = 1 / (L + 1e-12)
    w = projeter(np.full(n, 1 / n), cap, mn, groupes, plafond_groupe)
    y, t = w, 1.0
    for _ in range(iters):
        w_suiv = projeter(y - pas * (2 * _mul(B, D, y) - lam * mu), cap, mn, groupes, plafond_groupe)
        t_suiv = (1 + np.sqrt(1 + 4 * t * t)) / 2
        y = w_suiv + ((t - 1) / t_suiv) * (w_suiv - w)
        w, t = w_suiv, t_suiv
    return w


def _completer_groupes(garder: list, ordre, w: np.ndarray, groupes: np.ndarray, cap: float, plafond: float,
                       n_max: int) -> list:
    """Les lignes gardées doivent pouvoir faire 100 % sous le plafond par groupe (§ 4.53) : tant que ce n'est pas le cas, on
    ajoute la meilleure ligne suivante d'un groupe qui donne de la place, en retirant si besoin la plus petite ligne d'un
    groupe déjà plein (son retrait ne retire pas de place)."""
    garder = list(garder)

    def place(sel):
        return capacite_groupes(groupes[np.asarray(sel, dtype=int)], cap, plafond)

    for k in ordre:
        if place(garder) >= 1 - 1e-9:
            break
        if k in garder or place(garder + [k]) <= place(garder) + 1e-12:
            continue
        if len(garder) >= n_max:
            retirables = [j for j in garder if place([i for i in garder if i != j]) >= place(garder) - 1e-12]
            if not retirables:
                break
            garder.remove(min(retirables, key=lambda j: w[j]))
        garder.append(k)
    return garder


def resoudre_epure(B: np.ndarray, D: np.ndarray, mu: np.ndarray, lam: float, poids_max: float = POIDS_MAX,
                   n_max: int = N_MAX_LIGNES, poids_min: float = POIDS_MIN, groupes: np.ndarray | None = None,
                   plafond_groupe: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Résout puis garde au plus n_max lignes ≥ poids_min en ré-optimisant sur elles. -> (indices, poids)
    `groupes`, `plafond_groupe` : plafond par secteur (§ 4.53), tenu aussi après l'épuration."""
    idx = np.arange(len(mu))
    n_min = int(np.ceil(1 / poids_max - 1e-9))
    par_groupe = groupes is not None and plafond_groupe is not None
    w = resoudre(B, D, mu, lam, poids_max, groupes=groupes, plafond_groupe=plafond_groupe)
    for _ in range(4):
        ordre = np.argsort(-w)
        garder = [k for k in ordre if w[k] >= poids_min][:n_max]
        if len(garder) < n_min:
            garder = list(ordre[:max(n_min, min(n_max, len(ordre)))])
        if par_groupe and groupes is not None and plafond_groupe is not None:
            garder = _completer_groupes(garder, ordre, w, groupes[idx], poids_max, plafond_groupe, n_max)
        if len(garder) == len(idx):
            break
        idx = idx[np.sort(garder)]
        w = resoudre(B[idx], D[idx], mu[idx], lam, poids_max,
                     groupes=np.unique(groupes[idx], return_inverse=True)[1] if par_groupe and groupes is not None else None,
                     plafond_groupe=plafond_groupe)
    return idx, w


def frontiere_lambdas(B: np.ndarray, D: np.ndarray, mu: np.ndarray, n_points: int = N_LAMBDAS,
                      poids_max: float = POIDS_MAX, rf: float = RF, groupes: np.ndarray | None = None,
                      plafond_groupe: float | None = None, n_max: int = N_MAX_LIGNES) -> list[dict]:
    """Points de la frontière efficiente pour une grille de λ (même grille que l'appli).
    Chaque point : {rendement, volatilite, sharpe, idx, w}, triés, sans points dominés.
    `groupes` (codes 0..k-1, un par titre) et `plafond_groupe` : plafond par secteur (METHODE § 4.53).
    `n_max` : nombre maximal de lignes (essai du § 4.72 ; par défaut celui de l'appli)."""
    n = len(mu)
    if n == 0 or poids_max * min(n, n_max) < 1 - 1e-9:
        return []
    if groupes is not None and plafond_groupe is not None and capacite_groupes(groupes, poids_max, plafond_groupe) < 1 - 1e-9:
        groupes = plafond_groupe = None        # trop peu de secteurs pour faire 100 % sous le plafond : plafond ignoré
    diag = (B ** 2).sum(axis=1) + D
    echelle = diag.mean() / (np.abs(mu).max() or 1)
    lambdas = [0.0] + [echelle * 10 ** (-2 + 3.5 * k / (n_points - 2)) for k in range(n_points - 1)]
    pts = []
    for lam in lambdas:
        idx, w = resoudre_epure(B, D, mu, lam, poids_max, n_max=n_max, groupes=groupes, plafond_groupe=plafond_groupe)
        w = w / w.sum()
        r = float(w @ mu[idx])
        vol = float(np.sqrt(max(variance(B[idx], D[idx], w), 0)))
        pts.append({"rendement": r, "volatilite": vol, "sharpe": (r - rf) / vol if vol > 0 else 0.0,
                    "idx": idx, "w": w})
    pts.sort(key=lambda p: p["rendement"])
    garde = [a for a in pts if not any(b is not a and b["rendement"] > a["rendement"] + 1e-6
                                        and b["volatilite"] <= a["volatilite"] * 1.02 for b in pts)]
    out = []
    for p in garde:
        if not out or p["rendement"] - out[-1]["rendement"] > 1e-5:
            out.append(p)
    return out


def optimiser(mu: np.ndarray, B: np.ndarray, D: np.ndarray, colonnes, cible, rf: float = RF,
              groupes: np.ndarray | None = None, plafond_groupe: float | None = None) -> pd.Series | None:
    """Portefeuille épuré : cible=None -> meilleur ratio de Sharpe de la frontière ;
    cible non finie (nan, -inf) -> variance minimale. `groupes`, `plafond_groupe` : plafond par secteur (§ 4.53)."""
    pts = frontiere_lambdas(B, D, mu, rf=rf, groupes=groupes, plafond_groupe=plafond_groupe)
    if not pts:
        return None
    if cible is None:
        p = max(pts, key=lambda q: q["sharpe"])
    else:
        p = min(pts, key=lambda q: q["volatilite"])
    return _nettoyer(pd.Series(p["w"], index=[colonnes[i] for i in p["idx"]]))


SEUIL_Z_SCORE = 1.81                      # Altman : en dessous, zone de détresse
SECTEURS_SANS_Z_SCORE = {"Financials"}    # Z-Score non adapté aux banques et assureurs (METHODE § 4.42)
# METHODE § 4.52 : filtre retiré après l'essai « examen_detresse » du 07/12/2026 (2012-2026) : il coûtait 0,8 point par an
# à « Je limite le risque » sans réduire ni la volatilité ni la perte maximale. Le Z-Score reste affiché, sans rien décider.
FILTRE_DETRESSE = False


def hors_detresse(ok: pd.DataFrame) -> pd.DataFrame:
    """Retire les titres dont le Z-Score est sous 1,81, sauf ceux du secteur financier, où ce score n'a pas de sens
    (un bilan fait de dettes par nature, § 4.42). Titres sans Z-Score : gardés. Sans effet tant que FILTRE_DETRESSE
    est faux (§ 4.52)."""
    if not FILTRE_DETRESSE or "z_score" not in ok:
        return ok
    z = pd.to_numeric(ok["z_score"], errors="coerce")
    financier = ok["secteur"].isin(SECTEURS_SANS_Z_SCORE) if "secteur" in ok else pd.Series(False, index=ok.index)
    return ok[~((z < SEUIL_Z_SCORE) & ~financier)]


# § 4.56 : une société, une seule ligne. Catégorie d'actions secondaire -> principale (la plus ancienne dans l'indice,
# d'après data/sp500_historique.csv) ; les trois dernières paires ne servent qu'au backtest (sociétés sorties ou fusionnées).
MEME_SOCIETE = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA", "UA": "UAA", "DISCK": "DISCA", "CMCSK": "CMCSA"}


def une_ligne_par_societe(symboles, imposes=()) -> list:
    """Retire la catégorie secondaire d'une société quand sa catégorie principale est aussi présente (§ 4.56).
    Un titre de `imposes` (inclus par l'utilisateur) est toujours gardé. L'ordre est conservé."""
    liste = list(symboles)
    presents, garder = set(liste), set(imposes)
    return [x for x in liste if not (MEME_SOCIETE.get(x) in presents and x not in garder)]


def candidats(market_raw: pd.DataFrame, snapshot: pd.DataFrame, tous: bool = False,
              filtre_indice: str | None = "S&P 500") -> list[str]:
    """Tous les membres actuels du S&P 500 (hors ETF) avec 3 ans d'historique, hors détresse, une seule catégorie
    d'actions par société (§ 4.56).
    tous=True : tous les titres suivis (Nasdaq-100 et ETF compris), pour que l'utilisateur puisse en imposer un
    dans l'appli ; le conseil par défaut reste calculé sur le S&P 500 seul (docs/UX_2026-12.md § 11).
    filtre_indice=None (Europe, § 4.40) : tous les titres de l'univers hors ETF."""
    ok = snapshot.copy()
    if "indice" in ok and not tous and filtre_indice is not None:
        ok = ok[ok["indice"] == filtre_indice]
    if "is_etf" in ok and not tous:
        ok = ok[~ok["is_etf"].fillna(False).astype(bool)]
    ok = hors_detresse(ok)
    px = (market_raw[market_raw["symbol"].isin(ok["symbol"])]
          .pivot_table(index="date", columns="symbol", values="close").sort_index())
    px = px.iloc[-(JOURS_ESTIMATION + 1):]
    if len(px) < JOURS // 2:
        return []
    retenus = sorted(px.dropna(axis=1, thresh=int(len(px) * 0.95)).columns)
    # § 4.56 : le conseil ne voit qu'une catégorie d'actions par société ; la liste complète (tous=True) les garde toutes,
    # pour que la catégorie secondaire reste dans les autres titres, que l'utilisateur peut inclure
    return retenus if tous else une_ligne_par_societe(retenus)


def score_momentum(px: pd.DataFrame) -> pd.Series:
    """Ancien critère de présélection : momentum 12-1 mois / volatilité 1 an (non probant)."""
    mom_12_1 = px.iloc[-22] / px.iloc[0] - 1
    vol = px.pct_change().std() * np.sqrt(JOURS)
    return (mom_12_1 / vol.replace(0, np.nan)).dropna().sort_values(ascending=False)


def preselection(market_raw: pd.DataFrame, snapshot: pd.DataFrame, n: int = N_CANDIDATS) -> list[str]:
    """ANCIENNE méthode (jusqu'à la PR #24) : top n par momentum 12-1 / volatilité.
    Plus utilisée pour le portefeuille ; gardée pour le backtest comparatif."""
    ok = hors_detresse(snapshot.copy())
    px = (market_raw[market_raw["symbol"].isin(ok["symbol"])]
          .pivot_table(index="date", columns="symbol", values="close").sort_index())
    px = px.iloc[-(JOURS + 1):].dropna(axis=1, thresh=int(JOURS * 0.95)).ffill()
    if len(px) < JOURS // 2:
        return []
    return score_momentum(px).index[:n].tolist()


def markowitz_tangent(R: pd.DataFrame, poids_max: float = POIDS_MAX, marche: pd.Series | None = None) -> pd.Series:
    """Poids long-only au meilleur ratio de Sharpe, plafonnés, au plus N_MAX_LIGNES lignes."""
    mu, cov = estimations(R, marche)
    B, D = facteurs(cov)
    w = optimiser(mu, B, D, list(R.columns), None)
    return w if w is not None else pd.Series(1 / R.shape[1], index=R.columns)


def frontiere_efficiente(R: pd.DataFrame, marche: pd.Series | None = None, rf: float = RF,
                         groupes: np.ndarray | None = None, plafond_groupe: float | None = None) -> list[dict]:
    """Frontière publiée : {cible, rendement, volatilite, sharpe, lignes: [{symbol, poids}]}."""
    mu, cov = estimations(R, marche, rf)
    B, D = facteurs(cov)
    cols = list(R.columns)
    out = []
    for p in frontiere_lambdas(B, D, mu, rf=rf, groupes=groupes, plafond_groupe=plafond_groupe):
        w = _nettoyer(pd.Series(p["w"], index=[cols[i] for i in p["idx"]]))
        out.append({"cible": p["rendement"], "rendement": p["rendement"], "volatilite": p["volatilite"],
                    "sharpe": p["sharpe"], "lignes": [{"symbol": k, "poids": float(v)} for k, v in w.items()]})
    return out


def _nettoyer(w: pd.Series) -> pd.Series:
    """Renormalise, re-plafonne (arrondis de l'optimiseur) et trie."""
    w = w[w > 1e-6]
    w = w / w.sum()
    for _ in range(200):
        trop = w > POIDS_MAX + 1e-9
        if not trop.any():
            break
        surplus = (w[trop] - POIDS_MAX).sum()
        w[trop] = POIDS_MAX
        w[~trop] += surplus * w[~trop] / w[~trop].sum()
    return w.sort_values(ascending=False)


def stats_portefeuille(R: pd.DataFrame, w: pd.Series, rf: float = RF) -> dict:
    pr = R[w.index].values @ w.values
    ann_ret = float((1 + pr).prod() ** (JOURS / len(pr)) - 1)
    ann_vol = float(pr.std() * np.sqrt(JOURS))
    courbe = np.cumprod(1 + pr)
    mdd = float((courbe / np.maximum.accumulate(courbe) - 1).min())
    return {
        "rendement_1y": ann_ret,
        "volatilite": ann_vol,
        "sharpe": (ann_ret - rf) / ann_vol if ann_vol > 0 else None,
        "perte_max": mdd,
        "n_jours": int(len(pr)),
    }


# ------------------------------------------------------------------------------
# Contrôle des cours avant Markowitz, en production (docs/METHODE.md § 4.77)
# ------------------------------------------------------------------------------
SAUT_MAX = 0.50                 # rentabilité quotidienne au-delà de laquelle un titre est écarté…
SAUT_MARCHE_MAX = 0.10          # … si l'indice a bougé de moins de 10 % ce jour-là
VOL_PLAUSIBLE = (0.05, 1.50)    # volatilité annuelle plausible sur 3 ans
PART_ECARTES_ALERTE = 0.02      # au-delà de 2 % des candidats écartés (et au moins 5) : panne de données probable
N_ECARTES_ALERTE = 5


def controler_rendements(px: pd.DataFrame, marche: pd.Series | None = None) -> dict[str, str]:
    """Titres à écarter du conseil (§ 4.77) et la raison : cours nul ou négatif, saut quotidien de plus de 50 % quand l'indice a
    bougé de moins de 10 %, volatilité annuelle hors de 5 % à 150 %. `px` : cours (dates × titres) de la période d'estimation ;
    `marche` : rentabilités quotidiennes de l'indice (jour sans indice : compté comme un marché calme)."""
    ecartes: dict[str, str] = {}
    if px is None or px.empty:
        return ecartes
    r = px.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    m = (marche.reindex(r.index) if marche is not None else pd.Series(np.nan, index=r.index)).abs().fillna(0.0)
    sauts = (r.abs() > SAUT_MAX) & (m < SAUT_MARCHE_MAX).values[:, None]
    vol = r.std() * np.sqrt(JOURS)
    for s in px.columns:
        if (px[s] <= 0).any():
            ecartes[s] = "cours nul ou négatif"
        elif sauts[s].any():
            j = sauts[s].idxmax()
            ecartes[s] = f"saut de {100 * float(r.at[j, s]):+.0f} % le {pd.Timestamp(j).date().isoformat()}"
        elif pd.notna(vol[s]) and not VOL_PLAUSIBLE[0] <= vol[s] <= VOL_PLAUSIBLE[1]:
            ecartes[s] = f"volatilité de {100 * float(vol[s]):.0f} % sur 3 ans"
    return ecartes


def alerte_ecartes(n_ecartes: int, n_candidats: int) -> bool:
    """Vrai si tant de titres sont écartés que les données sont sans doute en panne (§ 4.77 : plus de 2 %, au moins 5)."""
    return n_ecartes >= N_ECARTES_ALERTE and n_ecartes > PART_ECARTES_ALERTE * max(n_candidats, 1)


def portefeuille_recommande(market_raw: pd.DataFrame, snapshot: pd.DataFrame, rf: float = RF,
                            date_rf: str | None = None, indice: str = INDICE_MARCHE,
                            filtre_indice: str | None = "S&P 500", libelle: str = "S&P 500",
                            plafond_secteur: float | None = None) -> dict | None:
    """Retourne {lignes: [...], stats: {...}, methode: str} ou None si données insuffisantes.
    rf : taux sans risque du jour (docs/METHODE.md § 2.1), date_rf : sa date (None = valeur de repli).
    indice, filtre_indice, libelle : marché (valeurs par défaut : États-Unis ; Europe : § 4.40).
    plafond_secteur : poids maximal d'un secteur dans le conseil (§ 4.53 ; None : pas de plafond)."""
    if market_raw.empty or snapshot.empty:
        return None
    cands = candidats(market_raw, snapshot, filtre_indice=filtre_indice)
    if len(cands) < 5:
        return None
    marche_tout = None
    if indice in set(market_raw["symbol"]):
        marche_tout = mh.cours_ajustes(market_raw, [indice])[indice].pct_change()
    # § 4.77 : cours aberrants écartés avant toute estimation
    ecartes = controler_rendements(mh.cours_ajustes(market_raw, cands).iloc[-(JOURS_ESTIMATION + 1):], marche_tout)
    n_candidats = len(cands)
    cands = [c for c in cands if c not in ecartes]
    if len(cands) < 5:
        return None
    R = _matrice_rendements(market_raw, cands, JOURS_ESTIMATION)
    marche = marche_tout.reindex(R.index) if marche_tout is not None else None
    if R.shape[1] < 5 or len(R) < JOURS // 2:
        return None

    mu, cov = estimations(R, marche, rf)
    B, D = facteurs(cov)
    infos = snapshot.set_index("symbol")
    secteurs_titres = {s: (infos.at[s, "secteur"] if s in infos.index and "secteur" in infos else None) for s in R.columns}
    plafond = ({"groupes": codes_secteurs(list(R.columns), secteurs_titres), "plafond_groupe": plafond_secteur}
               if plafond_secteur else {})
    w = optimiser(mu, B, D, list(R.columns), None, rf=rf, **plafond)
    if w is None:
        return None
    wv = w.reindex(R.columns).fillna(0).values
    # Autres titres suivis (Nasdaq-100, ETF) : publiés à part, sur les facteurs du S&P 500, pour que l'utilisateur
    # puisse en imposer un dans l'appli ; l'univers du S&P 500 et le conseil du serveur ne changent pas (§ 4.39)
    # (Europe : tout l'univers est déjà candidat, pas de bloc à part)
    autres = sorted(set(candidats(market_raw, snapshot, tous=True)) - set(cands) - set(ecartes)) if filtre_indice is not None else []
    if autres:                                   # § 4.77 : même contrôle pour les titres que l'utilisateur peut imposer
        ecartes_hors = controler_rendements(mh.cours_ajustes(market_raw, autres).iloc[-(JOURS_ESTIMATION + 1):], marche_tout)
        ecartes.update(ecartes_hors)
        autres = [a for a in autres if a not in ecartes_hors]
    R_hors = _matrice_rendements(market_raw, autres, JOURS_ESTIMATION) if autres else None
    lignes = []
    for sym, poids in w.items():
        r = R[sym].iloc[-JOURS:]
        lignes.append({
            "symbol": sym,
            "nom": infos.at[sym, "nom"] if sym in infos.index else sym,
            "secteur": infos.at[sym, "secteur"] if sym in infos.index else None,
            "poids": float(poids),
            "rendement_1y": float((1 + r).prod() - 1),
            "volatilite": float(r.std() * np.sqrt(JOURS)),
        })
    # Infos de tous les titres présents sur la frontière (pour l'appli)
    titres = {}
    R_infos = R if R_hors is None else R.join(R_hors, how="left")
    for sym in R_infos.columns:
        r1 = R_infos[sym].dropna().iloc[-JOURS:]
        titres[sym] = {
            "nom": infos.at[sym, "nom"] if sym in infos.index else sym,
            "secteur": infos.at[sym, "secteur"] if sym in infos.index else None,
            "prix": float(infos.at[sym, "close"]) if sym in infos.index and "close" in infos else None,
            "rendement_1y": float((1 + r1).prod() - 1),
            "volatilite": float(r1.std() * np.sqrt(JOURS)),
        }
    secteurs = pd.Series({l["secteur"] or "Autre": 0.0 for l in lignes})
    for l in lignes:
        secteurs[l["secteur"] or "Autre"] += l["poids"]
    return {
        "lignes": lignes,
        "stats": stats_portefeuille(R.iloc[-JOURS:], w, rf) | {
            "poids_secteur_max": float(secteurs.max()),
            "secteur_principal": str(secteurs.idxmax()),
            "rendement_attendu": float(wv @ mu),
            "volatilite_attendue": float(np.sqrt(variance(B, D, wv))),
            "titres_ecartes": ecartes,                       # § 4.77
            "n_candidats_controles": n_candidats,
        },
        "frontiere": frontiere_efficiente(R, marche=marche, rf=rf, **plafond),
        "titres": titres,
        # Nouveau format (forme factorielle) sous une nouvelle clé : les anciennes versions de l'appli,
        # qui attendent `univers.cov`, voient `univers` vide et affichent la frontière du serveur.
        "univers": None,
        "univers_facteurs": ingredients(R, marche, R_hors) | {"taux_sans_risque": float(rf), "taux_sans_risque_date": date_rf},
        "methode": (f"Markowitz (meilleur ratio de Sharpe) parmi les {R.shape[1]} titres {'du ' + libelle if libelle == 'S&P 500' else 'de la ' + libelle} "
                    f"ayant 3 ans d'historique, plafond {int(POIDS_MAX * 100)} % par ligne, "
                    + (f"{int(round(plafond_secteur * 100))} % par secteur, " if plafond_secteur else "")
                    + f"au plus {N_MAX_LIGNES} lignes d'au moins {int(POIDS_MIN * 100)} %, "
                    f"covariance Ledoit-Wolf sur 3 ans ({N_FACTEURS} facteurs), rendements attendus = 90 % CAPM "
                    f"(taux sans risque de {rf:.2%}" + (f" au {date_rf}" if date_rf else ", valeur de repli")
                    + f" + bêta x prime de risque de {int(PRIME_RISQUE * 100)} %) + 10 % historique."),
    }


# ------------------------------------------------------------------------------
# Stress test historique (docs/METHODE.md § 14, méthode écrite avant le code)
# ------------------------------------------------------------------------------
PLAGES_CRISES = {
    "2008 (crise financière)": ("2007-10-01", "2009-06-30"),
    "2011 (dette européenne)": ("2011-04-01", "2011-12-31"),
    "2015-2016 (Chine, pétrole)": ("2015-05-01", "2016-02-29"),
    "fin 2018 (taux)": ("2018-09-01", "2018-12-31"),
    "2020 (Covid)": ("2020-02-01", "2020-06-30"),
    "2022 (inflation)": ("2022-01-01", "2022-10-31"),
}


def chocs_historiques(market_raw: pd.DataFrame, symboles: list[str], indice: str = INDICE_MARCHE) -> dict | None:
    """Pour chaque crise : sommet et creux du SPY trouvés dans la plage de recherche, chute du marché, temps de retour
    au sommet ; pour chaque titre, cours au creux / cours au sommet − 1 (None si pas de cours à l'époque).
    Ce n'est pas une prévision : c'est ce qui s'est passé, rejoué sur les titres d'aujourd'hui."""
    if market_raw is None or market_raw.empty or indice not in set(market_raw["symbol"]):
        return None
    px = market_raw.pivot_table(index="date", columns="symbol", values="close").sort_index()
    px.index = pd.to_datetime(px.index)
    px = px.ffill(limit=5)
    m = px[indice].dropna()
    crises, colonnes = [], []
    for nom, (a, b) in PLAGES_CRISES.items():
        seg = m[(m.index >= pd.Timestamp(a)) & (m.index <= pd.Timestamp(b))]
        if len(seg) < 5:
            continue
        creux = seg.idxmin()
        sommet = seg[:creux].idxmax()
        if sommet >= creux:
            continue
        apres = m[m.index > creux]
        revenu = apres[apres >= m[sommet]]
        retour = int(m.index.get_loc(revenu.index[0]) - m.index.get_loc(creux)) if len(revenu) else None
        r = px.loc[creux].reindex(symboles) / px.loc[sommet].reindex(symboles) - 1
        crises.append({"nom": nom, "debut": sommet.date().isoformat(), "fin": creux.date().isoformat(),
                       "marche": float(m[creux] / m[sommet] - 1), "retour_jours": retour})
        colonnes.append([float(x) if np.isfinite(x) else None for x in r.values])
    if not crises:
        return None
    return {"crises": crises, "rendements": [list(ligne) for ligne in zip(*colonnes)]}


# ------------------------------------------------------------------------------
# Le portefeuille américain vu d'euros (docs/METHODE.md § 4.43, protocole écrit avant le code)
# ------------------------------------------------------------------------------
SYMBOLE_CHANGE = "EURUSD=X"
JOURS_CHANGE_MAX = 5          # jours sans cotation du change comblés par le dernier cours, au plus


def dollar_en_euros(eurusd: pd.Series) -> pd.Series:
    """Valeur d'un dollar en euros (1 / EURUSD), par date, sans doublon ni valeur nulle."""
    s = pd.to_numeric(pd.Series(eurusd), errors="coerce").dropna()
    s = s[s > 0]
    s.index = pd.to_datetime(s.index)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return 1.0 / s


def aligner_change(v: pd.Series, index) -> pd.Series:
    """Change aux dates des cours : dernier cours connu, sur JOURS_CHANGE_MAX jours au plus."""
    index = pd.DatetimeIndex(index)
    return v.reindex(v.index.union(index)).sort_index().ffill(limit=JOURS_CHANGE_MAX).reindex(index)


def _cov_change(R: pd.DataFrame, v: pd.Series) -> tuple[list, float, int] | None:
    """(c_i = cov(r_i, f) annualisée par titre, σ_f annuelle, nombre de jours) sur les jours de R."""
    f = aligner_change(v, R.index).pct_change()
    ok = f.notna()
    if len(R) < 2 or ok.mean() < 0.9:
        return None
    X, ff = R[ok], f[ok]
    Xc = X - X.mean()
    fc = (ff - ff.mean()).values
    cov = (Xc.mul(fc, axis=0).sum() / max(len(ff) - 1, 1) * JOURS)
    return [float(x) if np.isfinite(x) else 0.0 for x in cov.values], float(ff.std() * np.sqrt(JOURS)), int(ok.sum())


def mesures_change(market_raw: pd.DataFrame, symboles: list[str], v: pd.Series, hors: list[str] | None = None,
                   jours: int = JOURS_ESTIMATION) -> dict | None:
    """Ce qu'ajoute le change pour un investisseur en euros (§ 4.43) : σ_f et c_i sur les 3 ans du calcul.
    Risque vu d'euros d'un portefeuille w : σ²_$ + 2 Σ w_i c_i + σ_f² (calculé par l'appli)."""
    R = _matrice_rendements(market_raw, symboles, jours).reindex(columns=symboles)
    if R.empty:
        return None
    res = _cov_change(R, v)
    if res is None:
        return None
    cov, vol, n = res
    out = {"symbole": SYMBOLE_CHANGE, "vol": vol, "cov": cov, "jours": n,
           "eurusd": float(1.0 / v.iloc[-1]), "date": v.index[-1].date().isoformat()}
    if hors:
        Rh = _matrice_rendements(market_raw, hors, jours).reindex(columns=hors)
        rh = _cov_change(Rh, v) if not Rh.empty else None
        out["cov_hors"] = rh[0] if rh else [0.0] * len(hors)
    return out


def change_crises(chocs: dict | None, v: pd.Series) -> list:
    """Variation de la valeur du dollar en euros entre le sommet et le creux de chaque crise rejouée (None si inconnue).
    Perte en euros = (1 + perte en dollars)(1 + f) − 1 (calculée par l'appli)."""
    out = []
    for c in (chocs or {}).get("crises", []):
        a, b = v.asof(pd.Timestamp(c["debut"])), v.asof(pd.Timestamp(c["fin"]))
        out.append(float(b / a - 1) if pd.notna(a) and pd.notna(b) and a > 0 else None)
    return out



# ------------------------------------------------------------------------------
# Suivi réel depuis la révision (docs/METHODE.md § 4.44)
# ------------------------------------------------------------------------------
def suivi_depuis(market_raw: pd.DataFrame, date_revision, indice: str, v: pd.Series | None = None,
                 jours: int = JOURS_ESTIMATION) -> dict | None:
    """Rentabilité de chaque titre suivi et de l'indice entre la clôture de la révision et la dernière séance, cours ajustés
    des dividendes et des divisions (§ 4.28) ; volatilité de l'indice sur les 3 ans précédant la révision ; variation du dollar
    en euros (v : valeur du dollar en euros) sur la même période. None si aucune séance n'a suivi la révision.
    L'appli applique ses poids : Σ w_i r_i, attendu rf·t + β (r_indice − rf·t), zone ± 1,645 σ_propre √t."""
    px = mh.cours_ajustes(market_raw)
    if px.empty or indice not in px:
        return None
    px = px.sort_index()
    d = pd.Timestamp(date_revision)
    avant = px.index[px.index <= d]
    if not len(avant) or avant[-1] >= px.index[-1]:
        return None
    d0, d1 = avant[-1], px.index[-1]
    p0 = px.loc[:d0].ffill(limit=5).iloc[-1]
    apres = px.loc[d0:]
    p1 = apres.ffill().iloc[-1]                # dernier cours connu depuis la révision (un titre retiré garde son dernier cours)
    vivants = apres.iloc[1:].notna().any()     # au moins une séance cotée après la révision
    r = (p1 / p0 - 1).where(vivants & (p0 > 0))
    if pd.isna(r.get(indice)):
        return None
    rm = px[indice].loc[:d0].pct_change().iloc[-jours:].dropna()
    out = {
        "date": d0.date().isoformat(), "date_fin": d1.date().isoformat(), "seances": int((px.index > d0).sum()),
        "indice": float(r[indice]),
        "vol_indice": float(rm.std() * np.sqrt(JOURS)) if len(rm) >= jours * 0.9 else None,
        "rendements": {s: float(f"{x:.6g}") for s, x in r.drop(indice).items() if pd.notna(x)},
    }
    if v is not None and len(v):
        a, b = v.asof(d0), v.asof(d1)
        out["change"] = float(b / a - 1) if pd.notna(a) and pd.notna(b) and a > 0 else None
    return out


# ------------------------------------------------------------------------------
# Vue d'ensemble des deux portefeuilles (docs/METHODE.md § 4.46)
# ------------------------------------------------------------------------------
SEMAINES_LIEN = 156          # 3 ans de rentabilités hebdomadaires


def correlation_marches(indice_us: pd.Series, indice_eu: pd.Series, v: pd.Series, semaines: int = SEMAINES_LIEN) -> dict | None:
    """Corrélation des rentabilités hebdomadaires (vendredi à vendredi) entre l'indice américain vu d'euros (cours × valeur du
    dollar en euros) et l'indice européen, sur les `semaines` dernières semaines. Hebdomadaire : les deux bourses ferment à
    5 h 30 d'écart. Constat : la corrélation quotidienne. None s'il y a moins de 80 % des semaines."""
    us = indice_us.dropna().sort_index()
    us_eur = us * aligner_change(v, us.index).reindex(us.index)
    eu = indice_eu.dropna().sort_index()
    sem = pd.concat({"us": us_eur.resample("W-FRI").last(), "eu": eu.resample("W-FRI").last()}, axis=1)
    r = sem.pct_change(fill_method=None).dropna().iloc[-semaines:]
    if len(r) < 0.8 * semaines:
        return None
    jour = pd.concat({"us": us_eur, "eu": eu}, axis=1).pct_change(fill_method=None).dropna()
    jour = jour[jour.index > r.index[0] - pd.Timedelta(days=7)]
    return {"correlation": float(r["us"].corr(r["eu"])), "semaines": int(len(r)),
            "correlation_quotidienne": float(jour["us"].corr(jour["eu"])) if len(jour) > 100 else None,
            "date": r.index[-1].date().isoformat()}


# ------------------------------------------------------------------------------
# Repère de risque du marché européen (docs/METHODE.md § 4.48)
# ------------------------------------------------------------------------------
VOL_REFERENCE_BORNES = (0.05, 0.60)


def vol_reference(market_raw: pd.DataFrame, indice: str) -> dict | None:
    """Volatilité annuelle de l'indice sur tout son historique (rendements quotidiens, dividendes compris, √252).
    None si l'historique manque (moins d'un an) ou si la valeur sort de 5 %-60 %."""
    if market_raw is None or market_raw.empty or indice not in set(market_raw["symbol"]):
        return None
    s = mh.cours_ajustes(market_raw, [indice])[indice].dropna()
    r = s.pct_change().dropna()
    if len(r) < JOURS:
        return None
    v = float(r.std() * np.sqrt(JOURS))
    if not VOL_REFERENCE_BORNES[0] <= v <= VOL_REFERENCE_BORNES[1]:
        return None
    return {"vol": v, "depuis": str(pd.Timestamp(s.index[0]).date()), "jours": int(len(r))}
