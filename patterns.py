# patterns.py
# ==============================================================================
# PATTERNS À COURT TERME APRÈS UNE CHUTE (docs/METHODE.md § 4.60)
# Famille fixée à l'avance : chute d'au moins X % (5, 10, 15) en N séances (1, 5, 10), « de marché » ou « propre à l'action » ;
# rendement anormal (action − β × S&P 500) sur 5, 10 et 21 séances, achat à la clôture du lendemain.
# Découverte avant 2016 (bilatéral, Holm sur les 54 patterns), confirmation après (unilatéral dans le sens découvert, Holm sur
# les candidats), puis frais (au moins 0,5 point sur l'horizon).
# ==============================================================================
import numpy as np
import pandas as pd
from scipy import stats

import backtest_risque as bt
import inference as inf
import modele_horizon as mh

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


def cle(x: float, n: int, nature: str, h: int) -> str:
    """« chute10_5j_propre_21j » : chute d'au moins 10 % en 5 séances, propre à l'action, mesurée sur 21 séances."""
    return f"chute{round(x * 100)}_{n}j_{nature}_{h}j"


CELLULES = {cle(x, n, nat, h): (x, n, nat, h) for x in CHUTES for n in DUREES for nat in NATURES for h in HORIZONS}


def preparer(px: pd.DataFrame, composition: pd.DataFrame | None, rf_jour: pd.Series | None = None) -> dict:
    """Matrices partagées : celles des achats au hasard (cours, membres du jour, volatilité 1 an, liquidités cumulées), plus
    l'indice, les rendements d'un jour et le bêta sur l'année précédente (au moins 120 séances, borné entre 0 et 3), décalé
    d'un jour."""
    if mh.INDICE not in px.columns:
        raise ValueError(f"indice {mh.INDICE} absent des cours")
    px = px.sort_index()
    base = bt.preparer_achats(px, composition, rf_jour=rf_jour)
    ret = px[base["cols"]].pct_change(fill_method=None)
    rm = px[mh.INDICE].pct_change(fill_method=None)
    y = pd.DataFrame(np.broadcast_to(rm.to_numpy(float)[:, None], ret.shape), index=ret.index, columns=ret.columns)
    x = ret + 0 * y                       # jours où le titre ET l'indice ont un rendement
    y = y + 0 * ret

    def moy(z):
        return z.rolling(252, min_periods=120).mean()

    var = moy(y * y) - moy(y) ** 2
    beta = ((moy(x * y) - moy(x) * moy(y)) / var.where(var > 0)).shift(1).clip(BETA_MIN, BETA_MAX)
    return {**base, "indice": px[mh.INDICE].to_numpy(float), "r1": ret.to_numpy(float), "beta": beta.to_numpy(float)}


def evenements(prep: dict, chutes=CHUTES, durees=DUREES, horizons=HORIZONS, debut: str = "2006-01-01",
               n_controles: int = 3, graine: int = 0) -> tuple[pd.DataFrame, int]:
    """Toutes les chutes de la famille, avec leur mesure. Retourne (événements, nombre écartés par le filtre de qualité).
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
                C = (Rn <= -x) & base_ok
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
        "date": idx[t], "symbol": np.asarray(cols, dtype=object)[j], "duree": ev[:, 2].astype(int), "chute": ev[:, 3],
        "nature": np.where(ev[:, 4] <= -ev[:, 3] / 2, "marche", "propre"), "beta": beta,
        "classe": [bt.classe_risque(s) for s in prep["sigma"][t, j]], "fin_fenetre": idx[t + fen],
    })
    for h in horizons:
        ri = Af[e + h, j] / A[e, j] - 1
        rm = mf[e + h] / mf[e] - 1
        out[f"brut_{h}"] = ri
        out[f"anormal_{h}"] = ri - beta * rm
    # Constats de l'amendement, depuis la clôture du jour de la chute
    n_ev = ev[:, 2].astype(int)
    avant, bas = A[t - n_ev, j], A[t, j]
    hausse = avant / bas - 1                                      # hausse qu'il faudrait pour effacer la chute
    for h in horizons:
        rt = Af[t + h, j] / bas - 1
        mt = beta * (mf[t + h] / mf[t] - 1)
        out[f"brut_t_{h}"] = rt
        out[f"marche_t_{h}"] = mt
        out[f"anormal_t_{h}"] = rt - mt
        out[f"part_reprise_{h}"] = (Af[t + h, j] - bas) / (avant - bas)
    k = np.arange(1, fen)
    chemin = Af[t[:, None] + k[None, :], j[:, None]]
    revenu = chemin >= avant[:, None]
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
            mont = np.maximum.accumulate(Af[s0[:, None] + k[None, :], j[:, None]] / A[s0, j][:, None] - 1, axis=1)
            for h in horizons:
                atteint[h] += np.where(ok, mont[:, h - 1] >= hausse, False)
        compte += ok
    for h in horizons:
        out[f"chance_{h}"] = np.where(compte > 0, atteint[h] / np.maximum(compte, 1), np.nan)
    return out, exclus


def _filtre(ev: pd.DataFrame, k: str) -> tuple[pd.DataFrame, int]:
    x, n, nat, h = CELLULES[k]
    if ev.empty:
        return ev, h
    return ev[(ev["chute"] == x) & (ev["duree"] == n) & (ev["nature"] == nat)], h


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


def tester_cellules(ev: pd.DataFrame) -> dict:
    """Les 54 patterns sur un ensemble d'événements."""
    out = {}
    for k in CELLULES:
        g, h = _filtre(ev, k)
        out[k] = resumer(g, h)
    return out


def par_classe(ev: pd.DataFrame, cles) -> dict:
    """Pour chaque pattern : écart anormal moyen et nombre d'événements par classe de risque (constat)."""
    out = {}
    for k in cles:
        g, h = _filtre(ev, k)
        out[k] = {c: {"n": int(len(x)), "ecart": float(x[f"anormal_{h}"].mean())}
                  for c, x in g.groupby("classe") if len(x)} if not g.empty else {}
    return out


def decision_patterns(dec: dict, conf: dict, alpha: float = ALPHA, seuil: float = SEUIL_ECONOMIQUE) -> dict:
    """§ 4.60 : candidats = significatifs en découverte (bilatéral, Holm sur les 54) ; confirmés = même sens en confirmation
    (unilatéral, Holm sur les candidats) et écart d'au moins `seuil`."""
    p1 = {k: (dec.get(k) or {}).get("p_bilatere") for k in CELLULES}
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
    sens_txt = {k: ("rebond" if s > 0 else "poursuite") for k, s in candidats.items()}
    if confirmes:
        texte = f"{len(confirmes)} pattern(s) confirmé(s) : " + ", ".join(f"{k} ({sens_txt[k]})" for k in confirmes)
    elif candidats:
        texte = f"aucun pattern confirmé ({len(candidats)} candidat(s) avant 2016, non reproduit(s) ou trop petit(s) après)"
    else:
        texte = "aucun pattern exploitable : rien de net avant 2016"
    return {"candidats": sens_txt, "confirmes": confirmes, "holm_decouverte": {k: v for k, v in h1.items() if v["p"] < 1.0},
            "p_confirmation": p2, "holm_confirmation": h2, "n_patterns": len(CELLULES),
            "n_testables_decouverte": int(sum(1 for k in CELLULES if (dec.get(k) or {}).get("t") is not None)),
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


def reprises(ev: pd.DataFrame, fin_decouverte: str = FIN_DECOUVERTE) -> dict:
    """Par type de chute et nature : sur 2006-2026, sur chaque moitié, et par classe de risque."""
    out = {}
    if ev.empty:
        return out
    coupe = pd.Timestamp(fin_decouverte)
    for (x, n, nat), g in ev.groupby(["chute", "duree", "nature"]):
        out[f"chute{round(x * 100)}_{n}j_{nat}"] = {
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
