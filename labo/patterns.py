# patterns.py
# ==============================================================================
# PATTERNS À COURT TERME (docs/METHODE.md § 4.60 : après une chute ; §§ 4.61 à 4.63 : après une hausse, après l'annonce des
# résultats, après une figure de graphique)
# Famille fixée à l'avance : chute d'au moins X % (5, 10, 15) en N séances (1, 5, 10), « de marché » ou « propre à l'action » ;
# rendement anormal (action − β × S&P 500) sur 5, 10 et 21 séances, achat à la clôture du lendemain.
# Découverte avant 2016 (bilatéral, Holm sur les 54 patterns), confirmation après (unilatéral dans le sens découvert, Holm sur
# les candidats), puis frais (au moins 0,5 point sur l'horizon).
# ==============================================================================
import numpy as np
import pandas as pd
from scipy import stats

from labo import backtest_risque as bt
from thesee import inference as inf
from thesee import modele_horizon as mh

CHUTES = (0.05, 0.10, 0.15)
DUREES = (1, 5, 10)
HORIZONS = (5, 10, 21)
NATURES = ("propre", "marche")
FENETRE = max(HORIZONS) + 1          # 22 séances : achat au lendemain, puis 21 séances au plus
SEUIL_ECONOMIQUE = 0.005             # 0,5 point sur l'horizon (aller-retour : écart 0,2 % + 2 ordres de 1 € sur ~1 000 €)
FIN_DECOUVERTE = "2016-01-01"
JOUR_MIN, JOUR_MAX = -0.45, 0.80     # filtre de qualité : mouvement d'un jour suspect (erreur de cours possible)
BETA_MIN, BETA_MAX = 0.0, 3.0
ALPHA = 0.05


def cle(x: float, n: int, nature: str, h: int, prefixe: str = "chute") -> str:
    """« chute10_5j_propre_21j » : chute d'au moins 10 % en 5 séances, propre à l'action, mesurée sur 21 séances."""
    return f"{prefixe}{round(x * 100)}_{n}j_{nature}_{h}j"


def cellules_mouvement(prefixe: str, seuils=CHUTES, durees=DUREES, natures=NATURES, horizons=HORIZONS) -> dict:
    return {cle(x, n, nat, h, prefixe): (x, n, nat, h) for x in seuils for n in durees for nat in natures for h in horizons}


CELLULES = cellules_mouvement("chute")                       # § 4.60
CELLULES_HAUSSES = cellules_mouvement("hausse")              # § 4.61
HORIZONS_LONGS = (5, 21, 63)                                 # §§ 4.62 et 4.63 : jusqu'à un trimestre
SIGNAUX_GRAPHIQUE = ("cassure_resistance", "cassure_support", "croisement_haussier", "croisement_baissier")
PAUSE_SIGNAL = 21                                            # § 4.63 : pas de nouveau plus haut (bas) sur les 21 séances d'avant
CLASSES_REACTION = {"reaction_plus5": (1, 0.05), "reaction_plus10": (1, 0.10),
                    "reaction_moins5": (-1, 0.05), "reaction_moins10": (-1, 0.10)}
ECART_ANNONCES = 20                                          # § 4.62 : un 8-K 2.02 par société sur 20 séances
CELLULES_FIGURES = {f"{s}_{h}j": (s, h) for s in SIGNAUX_GRAPHIQUE for h in HORIZONS_LONGS}
CELLULES_RESULTATS = {f"{c}_{h}j": (c, h) for c in CLASSES_REACTION for h in HORIZONS_LONGS}


def preparer(px: pd.DataFrame, composition: pd.DataFrame | None, rf_jour: pd.Series | None = None) -> dict:
    """Matrices partagées : celles des achats au hasard (cours, membres du jour, volatilité 1 an, liquidités cumulées), plus
    l'indice, les rendements d'un jour et le bêta sur l'année précédente (au moins 120 séances, borné entre 0 et 3), décalé
    d'un jour."""
    if mh.indice() not in px.columns:
        raise ValueError(f"indice {mh.indice()} absent des cours")
    px = px.sort_index()
    base = bt.preparer_achats(px, composition, rf_jour=rf_jour)
    ret = px[base["cols"]].pct_change(fill_method=None)
    rm = px[mh.indice()].pct_change(fill_method=None)
    y = pd.DataFrame(np.broadcast_to(rm.to_numpy(float)[:, None], ret.shape), index=ret.index, columns=ret.columns)
    x = ret + 0 * y                       # jours où le titre ET l'indice ont un rendement
    y = y + 0 * ret

    def moy(z):
        return z.rolling(252, min_periods=120).mean()

    var = moy(y * y) - moy(y) ** 2
    beta = ((moy(x * y) - moy(x) * moy(y)) / var.where(var > 0)).shift(1).clip(BETA_MIN, BETA_MAX)
    return {**base, "indice": px[mh.indice()].to_numpy(float), "r1": ret.to_numpy(float), "beta": beta.to_numpy(float)}


def evenements(prep: dict, chutes=CHUTES, durees=DUREES, horizons=HORIZONS, debut: str = "2006-01-01",
               n_controles: int = 3, graine: int = 0, sens: int = -1) -> tuple[pd.DataFrame, int]:
    """Toutes les chutes (sens = −1, § 4.60) ou hausses (sens = +1, § 4.61) de la famille, avec leur mesure. Retourne
    (événements, nombre écartés par le filtre de qualité). Pour une hausse, « retour » veut dire que la hausse est rendue
    (cours revenu sous son niveau d'avant) et la chance normale porte sur la même baisse.
    Un événement = premier jour où l'action a perdu au moins x en n séances ; la même action ne compte de nouveau pour le même
    type qu'après la fin de la fenêtre de mesure (FENETRE séances).
    Mesures du test (achat au lendemain) : brut_h, anormal_h. Constats de l'amendement (depuis la clôture de la chute) :
    brut_t_h, marche_t_h (β × S&P 500), anormal_t_h, part_reprise_h, retour_h (niveau d'avant la chute retrouvé en h séances),
    delai_retour, chance_h (même hausse atteinte en h séances par la même action, jours tirés au hasard)."""
    A = prep["cours"]
    T, J = A.shape
    idx, cols = prep["index"], prep["cols"]
    fen = max(horizons) + 1
    Af = pd.DataFrame(A).ffill().to_numpy(float)                  # sortie de cote pendant la mesure : dernier cours
    m = prep["indice"]
    mf = pd.Series(m).ffill().to_numpy(float)
    r1 = prep["r1"]
    with np.errstate(invalid="ignore"):
        mauvais = (r1 <= JOUR_MIN) | (r1 >= JOUR_MAX)
    cs = np.vstack([np.zeros((1, J)), np.cumsum(mauvais, axis=0)])   # cs[k] : jours suspects avant la ligne k
    achat_ok = np.vstack([np.isfinite(A[1:]) & (A[1:] > 0), np.zeros((1, J), bool)])
    base_ok = prep["membre"] & np.isfinite(prep["sigma"]) & np.isfinite(prep["beta"]) & achat_ok
    base_ok[max(T - fen, 0):] = False                             # fenêtre de mesure complète
    base_ok[:int(idx.searchsorted(pd.Timestamp(debut)))] = False
    lignes, exclus = [], 0
    for n in durees:
        Rn = np.full((T, J), np.nan)
        Mn = np.full(T, np.nan)
        if T > n:
            with np.errstate(invalid="ignore", divide="ignore"):
                Rn[n:] = A[n:] / A[:-n] - 1
                Mn[n:] = m[n:] / m[:-n] - 1
        for x in chutes:
            with np.errstate(invalid="ignore"):
                C = ((Rn <= -x) if sens < 0 else (Rn >= x)) & base_ok
            for j in np.flatnonzero(C.any(axis=0)):
                suivant = -1
                for t in np.flatnonzero(C[:, j]):
                    if t < suivant:
                        continue
                    suivant = t + fen + 1
                    if cs[t + fen + 1, j] - cs[max(t - n + 1, 0), j] > 0:   # mouvement suspect dans la chute ou la mesure
                        exclus += 1
                        continue
                    lignes.append((t, j, n, x, Mn[t]))
    if not lignes:
        return pd.DataFrame(), exclus
    ev = np.array(lignes, dtype=float)
    t, j = ev[:, 0].astype(int), ev[:, 1].astype(int)
    e = t + 1
    beta = prep["beta"][t, j]
    out = pd.DataFrame({
        "date": idx[t], "symbol": np.asarray(cols, dtype=object)[j], "duree": ev[:, 2].astype(int), "seuil": ev[:, 3],
        "nature": np.where(sens * ev[:, 4] >= ev[:, 3] / 2, "marche", "propre"), "beta": beta,
        "classe": [bt.classe_risque(s) for s in prep["sigma"][t, j]], "fin_fenetre": idx[t + fen],
    })
    out["chute" if sens < 0 else "hausse"] = out["seuil"]
    for h in horizons:
        ri = Af[e + h, j] / A[e, j] - 1
        rm = mf[e + h] / mf[e] - 1
        out[f"brut_{h}"] = ri
        out[f"anormal_{h}"] = ri - beta * rm
    # Constats de l'amendement, depuis la clôture du jour de la chute (ou de la hausse)
    n_ev = ev[:, 2].astype(int)
    avant, bas = A[t - n_ev, j], A[t, j]
    hausse = avant / bas - 1                    # mouvement qu'il faudrait pour effacer la chute (> 0) ou la hausse (< 0)
    s_ = -sens                                  # chute : on attend une remontée ; hausse : une baisse
    for h in horizons:
        rt = Af[t + h, j] / bas - 1
        mt = beta * (mf[t + h] / mf[t] - 1)
        out[f"brut_t_{h}"] = rt
        out[f"marche_t_{h}"] = mt
        out[f"anormal_t_{h}"] = rt - mt
        out[f"part_reprise_{h}"] = (Af[t + h, j] - bas) / (avant - bas)
    k = np.arange(1, fen)
    chemin = Af[t[:, None] + k[None, :], j[:, None]]
    revenu = s_ * (chemin - avant[:, None]) >= 0
    deja = revenu.any(axis=1)
    delai = np.where(deja, revenu.argmax(axis=1) + 1, np.nan)
    out["delai_retour"] = delai
    for h in horizons:
        out[f"retour_{h}"] = deja & (delai <= h)
    # Chance normale : même action, n_controles jours tirés au hasard parmi ses jours valides
    rng = np.random.default_rng(graine)
    valide = prep["membre"] & np.isfinite(A) & (A > 0)
    valide[max(T - fen, 0):] = False
    valide[:int(idx.searchsorted(pd.Timestamp(debut)))] = False
    tirages = np.full((len(t), n_controles), -1)
    for col in np.unique(j):
        jours = np.flatnonzero(valide[:, col])
        ou = np.flatnonzero(j == col)
        if len(jours):
            tirages[ou] = rng.choice(jours, (len(ou), n_controles))
    atteint = {h: np.zeros(len(t)) for h in horizons}
    compte = np.zeros(len(t))
    for c in range(n_controles):
        sc = tirages[:, c]
        ok = sc >= 0
        s0 = np.where(ok, sc, 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            mont = np.maximum.accumulate(s_ * (Af[s0[:, None] + k[None, :], j[:, None]] / A[s0, j][:, None] - 1), axis=1)
            for h in horizons:
                atteint[h] += np.where(ok, mont[:, h - 1] >= s_ * hausse, False)
        compte += ok
    for h in horizons:
        out[f"chance_{h}"] = np.where(compte > 0, atteint[h] / np.maximum(compte, 1), np.nan)
    return out, exclus


def _filtre(ev: pd.DataFrame, k: str, cellules: dict = CELLULES) -> tuple[pd.DataFrame, int]:
    c = cellules[k]
    if len(c) == 2:                                           # familles à types (§§ 4.62, 4.63)
        typ, h = c
        return (ev if ev.empty else ev[ev["type"] == typ]), h
    x, n, nat, h = c
    if ev.empty:
        return ev, h
    return ev[(ev["seuil"] == x) & (ev["duree"] == n) & (ev["nature"] == nat)], h


def resumer(g: pd.DataFrame, h: int) -> dict:
    """Un pattern sur une période : moyenne par mois civil des rendements anormaux, t EWC sur cette série (au moins 30 mois)."""
    a = g[f"anormal_{h}"].dropna() if not g.empty else pd.Series(dtype=float)
    if a.empty:
        return {"n_evenements": 0, "n_mois": 0}
    mois = pd.to_datetime(g.loc[a.index, "date"]).dt.to_period("M")
    m = a.groupby(mois).mean()
    rap = inf.rapport_dm(m.to_numpy(), h_dates=1.0)
    return {"n_evenements": int(len(a)), "n_mois": int(len(m)), "ecart_mensuel": float(m.mean()),
            "ecart_evenements": float(a.mean()), "t": rap.get("t"), "nu": rap.get("nu"), "p_bilatere": rap.get("p_bilatere"),
            "part_bat": float((a > 0).mean()), "brut_moyen": float(g.loc[a.index, f"brut_{h}"].mean())}


def tester_cellules(ev: pd.DataFrame, cellules: dict = CELLULES) -> dict:
    """Tous les patterns d'une famille sur un ensemble d'événements."""
    out = {}
    for k in cellules:
        g, h = _filtre(ev, k, cellules)
        out[k] = resumer(g, h)
    return out


def par_classe(ev: pd.DataFrame, cles, cellules: dict = CELLULES) -> dict:
    """Pour chaque pattern : écart anormal moyen et nombre d'événements par classe de risque (constat)."""
    out = {}
    for k in cles:
        g, h = _filtre(ev, k, cellules)
        out[k] = {c: {"n": int(len(x)), "ecart": float(x[f"anormal_{h}"].mean())}
                  for c, x in g.groupby("classe") if len(x)} if not g.empty else {}
    return out


def libelle_chute(k: str, s: float) -> str:
    return "rebond" if s > 0 else "poursuite"


def libelle_hausse(k: str, s: float) -> str:
    return "poursuite" if s > 0 else "repli"


def libelle_marche(k: str, s: float) -> str:
    return "au-dessus du marché" if s > 0 else "en dessous du marché"


def libelle_resultats(k: str, s: float) -> str:
    """Réaction positive suivie d'un écart positif (ou négative suivie d'un écart négatif) : la réaction se prolonge."""
    sens_reaction = CLASSES_REACTION.get(k.rsplit("_", 1)[0], (1, 0))[0]
    return "poursuite" if s * sens_reaction > 0 else "retour"


def decision_patterns(dec: dict, conf: dict, alpha: float = ALPHA, seuil: float = SEUIL_ECONOMIQUE,
                      cellules: dict = CELLULES, libelle=libelle_chute) -> dict:
    """§ 4.60 : candidats = significatifs en découverte (bilatéral, Holm sur toute la famille) ; confirmés = même sens en
    confirmation (unilatéral, Holm sur les candidats) et écart d'au moins `seuil`."""
    p1 = {k: (dec.get(k) or {}).get("p_bilatere") for k in cellules}
    p1 = {k: (1.0 if p is None else float(p)) for k, p in p1.items()}            # non testable : jamais retenu
    h1 = inf.holm(p1, alpha)
    candidats = {k: float(np.sign(dec[k]["ecart_mensuel"])) for k, r in h1.items() if r["rejete"]}
    p2 = {}
    for k, sens in candidats.items():
        c = conf.get(k) or {}
        p2[k] = 1.0 if c.get("t") is None or c.get("nu") is None else float(1 - stats.t.cdf(sens * c["t"], c["nu"]))
    h2 = inf.holm(p2, alpha) if p2 else {}
    confirmes = [k for k, sens in candidats.items()
                 if h2.get(k, {}).get("rejete") and np.sign((conf.get(k) or {}).get("ecart_mensuel", 0.0)) == sens
                 and abs(conf[k]["ecart_mensuel"]) >= seuil]
    sens_txt = {k: libelle(k, s) for k, s in candidats.items()}
    if confirmes:
        texte = f"{len(confirmes)} pattern(s) confirmé(s) : " + ", ".join(f"{k} ({sens_txt[k]})" for k in confirmes)
    elif candidats:
        texte = f"aucun pattern confirmé ({len(candidats)} candidat(s) avant 2016, non reproduit(s) ou trop petit(s) après)"
    else:
        texte = "aucun pattern exploitable : rien de net avant 2016"
    return {"candidats": sens_txt, "confirmes": confirmes, "holm_decouverte": {k: v for k, v in h1.items() if v["p"] < 1.0},
            "p_confirmation": p2, "holm_confirmation": h2, "n_patterns": len(cellules),
            "n_testables_decouverte": int(sum(1 for k in cellules if (dec.get(k) or {}).get("t") is not None)),
            "texte": texte}


def _reprise(g: pd.DataFrame, horizons=HORIZONS) -> dict:
    """Reprise moyenne et rebond en y jours d'un groupe de chutes (constats de l'amendement du § 4.60)."""
    if g.empty:
        return {"n": 0}
    d = g["delai_retour"]
    out = {"n": int(len(g)), "delai_median": float(d.median()) if d.notna().any() else None,
           "jamais_en_21": float(d.isna().mean())}
    for h in horizons:
        out[str(h)] = {
            "brut_moyen": float(g[f"brut_t_{h}"].mean()), "brut_median": float(g[f"brut_t_{h}"].median()),
            "marche_moyen": float(g[f"marche_t_{h}"].mean()), "propre_moyen": float(g[f"anormal_t_{h}"].mean()),
            "retour": float(g[f"retour_{h}"].mean()), "chance_normale": float(g[f"chance_{h}"].mean()),
            "part_reprise_mediane": float(g[f"part_reprise_{h}"].median()),
        }
    return out


def reprises(ev: pd.DataFrame, fin_decouverte: str = FIN_DECOUVERTE, prefixe: str = "chute") -> dict:
    """Par type de chute (ou de hausse) et nature : sur 2006-2026, sur chaque moitié, et par classe de risque."""
    out = {}
    if ev.empty:
        return out
    coupe = pd.Timestamp(fin_decouverte)
    for (x, n, nat), g in ev.groupby(["seuil", "duree", "nature"]):
        out[f"{prefixe}{round(x * 100)}_{n}j_{nat}"] = {
            "toutes": _reprise(g),
            "avant_2016": _reprise(g[g["date"] < coupe]), "depuis_2016": _reprise(g[g["date"] >= coupe]),
            "classes": {c: _reprise(gc) for c, gc in g.groupby("classe")},
        }
    return out


def reprise_indice(prep: dict, chutes=CHUTES, durees=DUREES, horizons=HORIZONS, debut: str = "2006-01-01") -> dict:
    """Constat : le S&P 500 après ses propres chutes (mêmes seuils et même règle de non-recouvrement), comparé aux liquidités."""
    m = prep["indice"]
    mf = pd.Series(m).ffill().to_numpy(float)
    cum, idx = prep["cum_rf"], prep["index"]
    T, fen = len(m), max(horizons) + 1
    i0 = int(idx.searchsorted(pd.Timestamp(debut)))
    out = {}
    for n in durees:
        Mn = np.full(T, np.nan)
        if T > n:
            with np.errstate(invalid="ignore", divide="ignore"):
                Mn[n:] = m[n:] / m[:-n] - 1
        for x in chutes:
            ts, suivant = [], -1
            with np.errstate(invalid="ignore"):
                cand = np.flatnonzero(Mn <= -x)
            for t in cand:
                if t < i0 or t > T - fen - 1 or t < suivant:
                    continue
                ts.append(t)
                suivant = t + fen + 1
            ts = np.array(ts, dtype=int)
            d = {"n_episodes": int(len(ts)), "dates": [idx[t].strftime("%Y-%m-%d") for t in ts[:12]]}
            for h in horizons:
                if len(ts):
                    r = mf[ts + h] / m[ts] - 1
                    rf = cum[ts + h] / cum[ts] - 1
                    d[str(h)] = {"moyen": float(r.mean()), "moins_liquidites": float((r - rf).mean()),
                                 "part_hausse": float((r > 0).mean())}
            out[f"chute{round(x * 100)}_{n}j"] = d
    return out


# ------------------------------------------------------------------------------------------------------------------------------
# Familles à signaux (§ 4.62 résultats trimestriels, § 4.63 figures de graphique)
# ------------------------------------------------------------------------------------------------------------------------------
def _qualite(prep: dict) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        mauvais = (prep["r1"] <= JOUR_MIN) | (prep["r1"] >= JOUR_MAX)
    return np.vstack([np.zeros((1, mauvais.shape[1])), np.cumsum(mauvais, axis=0)])


def _mesurer(prep: dict, t: np.ndarray, j: np.ndarray, e: np.ndarray, horizons) -> dict:
    """Rendements brut et anormal (action − β × S&P 500, β du jour t) de l'achat à la clôture e jusqu'à e + h."""
    A = prep["cours"]
    Af = pd.DataFrame(A).ffill().to_numpy(float)
    mf = pd.Series(prep["indice"]).ffill().to_numpy(float)
    beta = prep["beta"][t, j]
    out = {}
    for h in horizons:
        ri = Af[e + h, j] / A[e, j] - 1
        rm = mf[e + h] / mf[e] - 1
        out[f"brut_{h}"] = ri
        out[f"anormal_{h}"] = ri - beta * rm
    return out


def evenements_signaux(prep: dict, signaux: dict, horizons=HORIZONS_LONGS, debut: str = "2006-01-01",
                       decalage: int = 1, avant: int = 0, bloquer: bool = True) -> tuple[pd.DataFrame, int]:
    """Événements de familles à signaux : `signaux` = {type: matrice booléenne séances × titres}. Achat à la clôture
    t + `decalage` ; mesure jusqu'à t + decalage + h ; un événement par titre et par type tant que la fenêtre précédente n'est
    pas finie (`bloquer`) ; filtre de qualité de t − `avant` à la fin de la mesure."""
    A = prep["cours"]
    T, J = A.shape
    idx, cols = prep["index"], prep["cols"]
    fin = decalage + max(horizons)
    cs = _qualite(prep)
    ok = prep["membre"] & np.isfinite(prep["sigma"]) & np.isfinite(prep["beta"])
    achat = np.zeros((T, J), bool)
    if T > decalage:
        achat[:T - decalage] = np.isfinite(A[decalage:]) & (A[decalage:] > 0)
    ok &= achat
    ok[max(T - fin, 0):] = False
    ok[:int(idx.searchsorted(pd.Timestamp(debut)))] = False
    lignes, exclus = [], 0
    for typ, M in signaux.items():
        C = M & ok
        for jj in np.flatnonzero(C.any(axis=0)):
            suivant = -1
            for t in np.flatnonzero(C[:, jj]):
                if t < suivant:
                    continue
                if bloquer:
                    suivant = t + fin + 1
                if cs[t + fin + 1, jj] - cs[max(t - avant, 0), jj] > 0:
                    exclus += 1
                    continue
                lignes.append((t, jj, typ))
    if not lignes:
        return pd.DataFrame(), exclus
    t = np.array([x[0] for x in lignes], dtype=int)
    j = np.array([x[1] for x in lignes], dtype=int)
    out = pd.DataFrame({"date": idx[t], "symbol": np.asarray(cols, dtype=object)[j], "type": [x[2] for x in lignes],
                        "beta": prep["beta"][t, j], "classe": [bt.classe_risque(s) for s in prep["sigma"][t, j]],
                        "fin_fenetre": idx[t + fin]})
    for k, v in _mesurer(prep, t, j, t + decalage, horizons).items():
        out[k] = v
    return out, exclus


def signaux_graphique(prep: dict, pause: int = PAUSE_SIGNAL) -> dict:
    """§ 4.63 : cassure du plus haut (bas) des 252 séances précédentes après `pause` séances sans nouveau plus haut (bas),
    croisements de la moyenne 50 séances et de la moyenne 200 séances."""
    px = pd.DataFrame(prep["cours"])
    haut = px.rolling(252, min_periods=252).max().shift(1)
    bas = px.rolling(252, min_periods=252).min().shift(1)
    nh = (px > haut).to_numpy()
    nb = (px < bas).to_numpy()
    recent_h = pd.DataFrame(nh).rolling(pause, min_periods=1).max().shift(1).fillna(0).to_numpy().astype(bool)
    recent_b = pd.DataFrame(nb).rolling(pause, min_periods=1).max().shift(1).fillna(0).to_numpy().astype(bool)
    m50 = px.rolling(50, min_periods=50).mean()
    m200 = px.rolling(200, min_periods=200).mean()
    dessus = (m50 > m200).to_numpy()
    dessous = (m50 < m200).to_numpy()
    connu = (m50.notna() & m200.notna()).to_numpy()

    def veille(x):
        return np.vstack([np.zeros((1, px.shape[1]), bool), x[:-1]])

    ok = connu & veille(connu)
    return {
        "cassure_resistance": nh & ~recent_h,
        "cassure_support": nb & ~recent_b,
        "croisement_haussier": dessus & ~veille(dessus) & ok,      # passe strictement au-dessus (égalité : pas un croisement)
        "croisement_baissier": dessous & ~veille(dessous) & ok,
    }


def evenements_resultats(prep: dict, annonces: pd.DataFrame, horizons=HORIZONS_LONGS, debut: str = "2006-01-01",
                         ecart: int = ECART_ANNONCES) -> tuple[pd.DataFrame, dict]:
    """§ 4.62 : `annonces` = (symbol, date) des 8-K 2.02. Jour 0 = première séance à partir de la date de dépôt ; réaction
    anormale de la clôture du jour −2 à celle du jour +1 ; achat à la clôture du jour +2 ; une annonce par titre sur `ecart`
    séances. Une annonce peut compter dans deux classes (au moins +5 % et au moins +10 %)."""
    A = prep["cours"]
    T, J = A.shape
    idx = prep["index"]
    pos = {c: i for i, c in enumerate(prep["cols"])}
    a = annonces[annonces["symbol"].isin(pos)].copy() if not annonces.empty else annonces
    infos = {"annonces": int(len(annonces)), "titres_avec_annonces": int(annonces["symbol"].nunique()) if len(annonces) else 0}
    if a is None or a.empty:
        return pd.DataFrame(), {**infos, "retenues": 0}
    a["j0"] = idx.searchsorted(pd.to_datetime(a["date"]).values)
    a = a[(a["j0"] >= 2) & (a["j0"] < T)].sort_values(["symbol", "j0"])
    garde = []
    for s, g in a.groupby("symbol"):
        dernier = -10 ** 9
        for j0 in g["j0"]:
            if j0 - dernier >= ecart:
                garde.append((pos[s], int(j0)))
                dernier = j0
    if not garde:
        return pd.DataFrame(), {**infos, "retenues": 0}
    j = np.array([x[0] for x in garde], dtype=int)
    j0 = np.array([x[1] for x in garde], dtype=int)
    m = prep["indice"]
    with np.errstate(invalid="ignore", divide="ignore"):
        ri = A[np.minimum(j0 + 1, T - 1), j] / A[j0 - 2, j] - 1
        rm = m[np.minimum(j0 + 1, T - 1)] / m[j0 - 2] - 1
    beta = prep["beta"][j0 - 2, j]
    reaction = ri - beta * rm
    signaux = {c: np.zeros((T, J), bool) for c in CLASSES_REACTION}
    for c, (sgn, x) in CLASSES_REACTION.items():
        with np.errstate(invalid="ignore"):
            sel = np.isfinite(reaction) & (sgn * reaction >= x) & (j0 + 1 < T)
        signaux[c][j0[sel], j[sel]] = True
    tout = pd.DataFrame({"j0": j0, "j": j, "reaction": reaction})
    ev, exclus = evenements_signaux(prep, signaux, horizons, debut, decalage=2, avant=2, bloquer=False)
    if not ev.empty:
        cle_r = {(int(r.j0), int(r.j)): float(r.reaction) for r in tout.itertuples()}
        ev["reaction"] = [cle_r.get((int(idx.get_loc(d)), int(pos[s])), np.nan) for d, s in zip(ev["date"], ev["symbol"])]
    dates_j0 = idx[np.minimum(tout["j0"].to_numpy(), T - 1)]
    finies = tout[np.isfinite(tout["reaction"].to_numpy()) & (dates_j0 >= pd.Timestamp(debut))]
    annees = pd.Series(idx[finies["j0"].to_numpy()].year)
    infos.update({
        "retenues": int(len(finies)), "exclus_qualite": int(exclus),
        "par_an": {int(k): int(v) for k, v in annees.value_counts().sort_index().items()},
        "part_reaction_5pc": float((finies["reaction"].abs() >= 0.05).mean()) if len(finies) else None,
        "reaction_moyenne": {c: float(ev.loc[ev["type"] == c, "reaction"].mean()) for c in CLASSES_REACTION
                             if not ev.empty and (ev["type"] == c).any()},
    })
    return ev, infos


# ------------------------------------------------------------------------------------------------------------------------------
# Explorateur des mouvements et exemples vérifiables (§ 4.64) : constats, aucune décision
# ------------------------------------------------------------------------------------------------------------------------------
SEUILS_EXPLORATEUR = (0.05, 0.10, 0.15, 0.20, 0.30)
DUREES_EXPLORATEUR = (1, 5, 10)
HORIZONS_EXPLORATEUR = (5, 21, 63)
PERIODES_EXPLORATEUR = {"2006-2026": (None, None), "avant_2016": (None, "2016-01-01"), "depuis_2016": ("2016-01-01", None)}
CLASSES_EXPLORATEUR = ("toutes", "calme", "moyenne", "agitee")
N_EXEMPLES = 12


def _f(x) -> float | None:
    return None if x is None or not np.isfinite(x) else float(x)


def stats_explorateur(g: pd.DataFrame, horizons=HORIZONS_EXPLORATEUR) -> dict:
    """Mesures d'un réglage, depuis la clôture du jour du mouvement."""
    d = g["delai_retour"]
    out = {"delai_median": _f(d.median()) if d.notna().any() else None}
    for h in horizons:
        b = g[f"brut_t_{h}"].dropna()
        if b.empty:
            continue
        out[str(h)] = {
            "moyenne": _f(b.mean()), "mediane": _f(b.median()), "p10": _f(b.quantile(0.10)), "p90": _f(b.quantile(0.90)),
            "part_hausse": _f((b > 0).mean()), "marche": _f(g[f"marche_t_{h}"].mean()), "propre": _f(g[f"anormal_t_{h}"].mean()),
            "retour": _f(g[f"retour_{h}"].mean()), "chance_normale": _f(g[f"chance_{h}"].mean()),
        }
    return out


def _periode(g: pd.DataFrame, a, b) -> pd.DataFrame:
    if a is not None:
        g = g[g["date"] >= pd.Timestamp(a)]
    if b is not None:
        g = g[g["date"] < pd.Timestamp(b)]
    return g


def _jour(d) -> str:
    return pd.Timestamp(d).strftime("%Y-%m-%d")


def explorateur(prep: dict, seuils=SEUILS_EXPLORATEUR, durees=DUREES_EXPLORATEUR, horizons=HORIZONS_EXPLORATEUR,
                n_exemples: int = N_EXEMPLES, graine: int = 0) -> tuple[list[dict], list[dict]]:
    """Lignes de `explorateur_mouvements` (une par réglage) et de `explorateur_exemples` (chutes et hausses)."""
    A = prep["cours"]
    idx = prep["index"]
    pos = {c: i for i, c in enumerate(prep["cols"])}
    lignes, exemples = [], []
    for sens, nom in ((-1, "chute"), (1, "hausse")):
        ev, _ = evenements(prep, chutes=seuils, durees=durees, horizons=horizons, sens=sens, graine=graine)
        if ev.empty:
            continue
        t = idx.get_indexer(ev["date"])
        j = ev["symbol"].map(pos).to_numpy(int)
        ev["mouvement"] = A[t, j] / A[t - ev["duree"].to_numpy(int), j] - 1
        for (x, n), g in ev.groupby(["seuil", "duree"]):
            for nat in ("propre", "marche", "toutes"):
                gn = g if nat == "toutes" else g[g["nature"] == nat]
                if gn.empty:
                    continue
                base = f"{nom}_{round(x * 100)}_{int(n)}_{nat}"
                for per, (a, b) in PERIODES_EXPLORATEUR.items():
                    gp = _periode(gn, a, b)
                    for cl in CLASSES_EXPLORATEUR:
                        gc = gp if cl == "toutes" else gp[gp["classe"] == cl]
                        if gc.empty:
                            continue
                        lignes.append({"cle": f"{base}_{per}_{cl}", "sens": nom, "seuil": float(x), "duree": int(n),
                                       "nature": nat, "periode": per, "classe": cl, "n": int(len(gc)),
                                       "stats": stats_explorateur(gc, horizons)})
                for r in gn.sample(min(n_exemples, len(gn)), random_state=graine).sort_values("date").itertuples():
                    exemples.append({"famille": nom, "cle": base, "date": _jour(r.date), "symbol": r.symbol,
                                     "mouvement": _f(r.mouvement), "r5": _f(getattr(r, "brut_t_5")),
                                     "r21": _f(getattr(r, "brut_t_21")), "r63": _f(getattr(r, "brut_t_63")),
                                     "a63": _f(getattr(r, "anormal_t_63"))})
    return lignes, exemples


def exemples_signaux(prep: dict, ev: pd.DataFrame, famille: str, decalage: int = 0, par_type: int = N_EXEMPLES,
                     graine: int = 0) -> list[dict]:
    """Exemples des §§ 4.62 et 4.63 : rendements depuis la clôture du jour de l'événement + `decalage` (résultats : jour +1,
    après la réaction), après 5, 21 et 63 séances, et écart au-delà de β × S&P 500 sur 63 séances."""
    if ev is None or ev.empty:
        return []
    A = prep["cours"]
    T = A.shape[0]
    Af = pd.DataFrame(A).ffill().to_numpy(float)
    mf = pd.Series(prep["indice"]).ffill().to_numpy(float)
    idx = prep["index"]
    pos = {c: i for i, c in enumerate(prep["cols"])}
    out = []
    for typ, g in ev.groupby("type"):
        for r in g.sample(min(par_type, len(g)), random_state=graine).sort_values("date").itertuples():
            t = int(idx.get_loc(r.date)) + decalage
            j = pos[r.symbol]
            if t + 63 >= T or not np.isfinite(A[t, j]):
                continue
            rh = {h: Af[t + h, j] / A[t, j] - 1 for h in (5, 21, 63)}
            a63 = rh[63] - r.beta * (mf[t + 63] / mf[t] - 1)
            out.append({"famille": famille, "cle": typ, "date": _jour(idx[t]), "symbol": r.symbol,
                        "mouvement": _f(getattr(r, "reaction", np.nan)), "r5": _f(rh[5]), "r21": _f(rh[21]),
                        "r63": _f(rh[63]), "a63": _f(a63)})
    return out
