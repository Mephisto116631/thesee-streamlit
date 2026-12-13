# publish.py
# ==============================================================================
# PUBLICATION DES TABLES "PRÊTES À AFFICHER" — exécuté par le cron
# ==============================================================================
# L'appli mobile (APK / PWA) ne fait AUCUN calcul lourd : elle lit des tables
# Supabase déjà calculées ici, à chaque run du cron :
#   titres_snapshot, sector_medians, model_runs, scores_horizon, market_overview, portefeuille_recommande…
# Les fourchettes d'interprétation sont dans ranges.json (partagé avec l'appli).
# ==============================================================================
import json
import math
import traceback
from typing import Any

import numpy as np
import pandas as pd

from thesee import data_pipeline as dp
from thesee import db
from thesee import fondamentaux_sec as fsec
from thesee import fred
from thesee import modele_horizon
from thesee import modele_risque
from thesee import passage
from thesee import portefeuille
from thesee.marches import EU, US
from thesee import universe
from thesee.journal import log


# ------------------------------------------------------------------------------
# Utilitaires
# ------------------------------------------------------------------------------
# Étapes « bonus » qui ont échoué pendant ce passage : la publication continue, mais le passage est
# marqué « partiel » dans sync_log (au lieu de « success ») pour qu'une panne ne passe pas inaperçue.
# La liste appartient au passage en cours (thesee/passage.py, revue de décembre 2026, § D2).
def avertissements() -> list[str]:
    return passage.courant().avertissements


# Erreurs qui signalent un bug du code plutôt qu'une panne de données ou de réseau (revue de décembre 2026, § D3) : l'étape
# reste non bloquante, mais le message le dit et la trace complète est écrite dans le journal du cron.
ERREURS_DE_PROGRAMME = (AttributeError, KeyError, IndexError, NameError, TypeError, UnboundLocalError, ImportError)


def avertir(msg: str, e: BaseException | None = None) -> None:
    """Note un échec non bloquant : affiché dans le journal du cron ET remonté dans sync_log.
    `e` : l'exception attrapée ; si c'est un bug de programmation, le message le dit et la trace est imprimée."""
    if e is not None:
        if isinstance(e, ERREURS_DE_PROGRAMME):
            log.warning("".join(traceback.format_exception(e)).rstrip("\n"))
            msg = f"{msg} : erreur de programme {type(e).__name__} : {e}"
        else:
            msg = f"{msg} : {e}"
    log.warning(f"[PUBLISH][WARN] {msg}")
    avertissements().append(str(msg)[:300])


def date_recule(date_nouvelle, reco_id: int) -> str | None:
    """Garde-fou § 4.41 : date déjà publiée (market_overview, ligne du marché) si la dernière séance reçue est plus
    ancienne, sinon None. Date publiée illisible (table vide, réseau) : None, la publication n'est jamais bloquée."""
    if date_nouvelle is None or pd.isna(date_nouvelle):
        return None
    try:
        d = db.lignes(db.get_client().table("market_overview").select("date").eq("id", reco_id).limit(1).execute())
        publiee = d[0].get("date") if d else None
        if not publiee:
            return None
        publiee = pd.Timestamp(publiee).normalize()
    except Exception as e:
        log.warning(f"[PUBLISH] Date publiée illisible ({e}) : publication normale.")
        return None
    return str(publiee.date()) if pd.Timestamp(date_nouvelle).normalize() < publiee else None


def avertir_recul(date_nouvelle, publiee: str, marche: str) -> None:
    avertir(f"{marche} : données reçues au {pd.Timestamp(date_nouvelle).date()}, plus anciennes que celles publiées au "
            f"{publiee} : rien n'est remplacé (§ 4.41)")


def dernier_essai(nom: str, colonnes: str, horizon: str | None = None) -> list[dict]:
    """Dernier essai enregistré du laboratoire (table `experiences`) pour `nom` : [] s'il n'y en a pas.
    Tri par identifiant (ordre d'insertion), le même pour toutes les lectures du laboratoire."""
    q = db.get_client().table("experiences").select(colonnes).eq("nom", nom)
    if horizon is not None:
        q = q.eq("horizon", horizon)
    return db.lignes(q.order("id", desc=True).limit(1).execute())


# Au-delà de cette part de titres à retirer d'un coup, on suppose une panne (Yahoo, liste de l'indice
# tombée sur sa liste de secours…) plutôt qu'une vraie sortie de l'indice : on ne supprime rien.
PART_MAX_SUPPRESSION = 0.05


def titres_a_retirer(existants: list[str], a_garder: list[str], part_max: float = PART_MAX_SUPPRESSION) -> list[str]:
    """Titres présents en base mais absents de `a_garder`. Lève ValueError si la suppression
    toucherait plus de `part_max` des titres existants (au moins 10 titres) : signe d'une panne."""
    existants = sorted(set(existants))
    retirer = sorted(set(existants) - set(a_garder))
    if not a_garder:
        raise ValueError("liste des titres à garder vide")
    if len(retirer) > max(10, part_max * len(existants)):
        raise ValueError(f"{len(retirer)} titres sur {len(existants)} à retirer d'un coup")
    return retirer


def _clean(obj: Any) -> Any:
    """Convertit récursivement numpy/pandas/NaN en types JSON natifs (NaN -> None)."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if obj is None or obj is pd.NA or obj is pd.NaT:
        return None
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.date().isoformat()
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


def _records(df: pd.DataFrame) -> list[dict]:
    return [_clean(r) for r in df.to_dict(orient="records")]


def _rsi(close: pd.Series) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0).ewm(com=13, adjust=False).mean()
    down = delta.clip(upper=0).abs().ewm(com=13, adjust=False).mean()
    return 100 - (100 / (1 + (up / down.replace(0, np.inf))))


# ------------------------------------------------------------------------------
# 1. Indicateurs du dernier jour par ticker
# ------------------------------------------------------------------------------
def indicateurs_derniere_seance(market_raw: pd.DataFrame) -> pd.DataFrame:
    lignes = []
    for sym, g in market_raw.groupby("symbol"):
        g = g.sort_values("date")
        c = g["close"].astype(float)
        if len(c) < 2 or pd.isna(c.iloc[-1]):
            continue
        last = c.iloc[-1]

        def chg(n):
            return last / c.iloc[-1 - n] - 1 if len(c) > n and c.iloc[-1 - n] else None

        ret = c.pct_change()
        fen_1y = c.iloc[-252:]
        ma50 = c.rolling(50).mean().iloc[-1]
        ma200 = c.rolling(200).mean().iloc[-1]
        lignes.append({
            "symbol": sym,
            "date": pd.Timestamp(g["date"].iloc[-1]).date().isoformat(),
            "close": last,
            "chg_1d": chg(1),
            "chg_5d": chg(5),
            "chg_20d": chg(20),
            "chg_1y": chg(252),
            "rsi_14": _rsi(c).iloc[-1],
            "volatility": ret.iloc[-20:].std() * np.sqrt(252),
            "pct_vs_ma50": (last - ma50) / ma50 if ma50 and not pd.isna(ma50) else None,
            "pct_vs_ma200": (last - ma200) / ma200 if ma200 and not pd.isna(ma200) else None,
            "high_52w": fen_1y.max(),
            "low_52w": fen_1y.min(),
        })
    return pd.DataFrame(lignes)


# ------------------------------------------------------------------------------
# 2. Vue d'ensemble du marché
# ------------------------------------------------------------------------------
def _stats_spread(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {}
    s = df.set_index("date")["valeur"].astype(float) * 100  # % -> points de base
    s = s.sort_index()
    s = s[s.index >= s.index.max() - pd.Timedelta(days=3652)]      # 10 ans au plus ; FRED n'en sert que ~3 (§ 4.50)
    actuel = s.iloc[-1]
    return {
        "bp": actuel,
        "pct": float((s <= actuel).mean() * 100),
        "min": s.min(), "med": s.median(), "max": s.max(),
        "depuis": str(pd.Timestamp(s.index.min()).date()),         # début de la fenêtre réellement utilisée
    }


# METHODE § 4.69 : crans du curseur du crédit (nom, jours, série). « serie » = toute la série High Yield gardée (10 ans au plus),
# exactement comme hy_pct_10y ; au-delà, l'écart Baa américain (BAA10Y), seule série gratuite assez longue.
CRANS_CREDIT = (("6m", 183, "hy"), ("1a", 365, "hy"), ("serie", 3652, "hy"), ("5a", 1826, "baa"), ("10a", 3652, "baa"),
                ("20a", 7305, "baa"))


def centiles_credit(hy: pd.DataFrame | None, baa: pd.DataFrame | None) -> dict:
    """Pour chaque cran : part des jours de la période où l'écart était plus bas ou égal à celui du jour (même mesure que
    _stats_spread), niveau du jour (points de base), début réel de la période et série."""
    out = {}
    for cran, jours, serie in CRANS_CREDIT:
        df = hy if serie == "hy" else baa
        if df is None or df.empty:
            continue
        s = df.set_index("date")["valeur"].astype(float).sort_index() * 100
        s = s[s.index >= s.index.max() - pd.Timedelta(days=jours)]
        actuel = s.iloc[-1]
        out[cran] = {"pct": float((s <= actuel).mean() * 100), "bp": float(actuel), "depuis": str(pd.Timestamp(s.index.min()).date()),
                     "serie": serie}
    return out


def taux_eurusd() -> float | None:
    """Dernier cours EUR/USD (Yahoo). Sert à convertir le plan d'achat en euros."""
    try:
        fx = dp.yf.download("EURUSD=X", period="10d", progress=False, auto_adjust=False)
        close = fx["Close"].dropna()
        v = close.iloc[-1]
        return float(v.iloc[0] if hasattr(v, "iloc") else v)
    except Exception as e:
        avertir("EUR/USD indisponible", e)
        return None


def vix_long(debut: str = "1998-01-01") -> pd.Series:
    """Clôtures du VIX depuis `debut` (Yahoo), index de dates sans fuseau : entrée du risque du mois à venir."""
    v = dp.yf.download("^VIX", start=debut, progress=False, auto_adjust=False)["Close"]
    v = (v.iloc[:, 0] if isinstance(v, pd.DataFrame) else v).dropna()
    v.index = pd.to_datetime(v.index).tz_localize(None)
    return v


def change_long(debut: str = "2003-01-01") -> pd.Series:
    """Clôtures EUR/USD depuis `debut` (Yahoo `EURUSD=X`) : le portefeuille américain vu d'euros (METHODE § 4.43)."""
    v = dp.yf.download(portefeuille.SYMBOLE_CHANGE, start=debut, progress=False, auto_adjust=False)["Close"]
    v = (v.iloc[:, 0] if isinstance(v, pd.DataFrame) else v).dropna()
    v.index = pd.to_datetime(v.index).tz_localize(None)
    return v


def change_ou_rien() -> pd.Series | None:
    """change_long(), ou None si Yahoo ne répond pas (ajouter_change réessaie et avertit). Gardé pour le reste du passage
    (vue d'ensemble, § 4.46)."""
    try:
        passage.courant().change_eurusd = change_long()
        return passage.courant().change_eurusd
    except Exception as e:
        log.warning(f"[PUBLISH] Change EUR/USD illisible : {e}")
        return None


def ajouter_lien_us(reco: dict, raw_eu: pd.DataFrame) -> None:
    """Vue d'ensemble des deux portefeuilles (docs/METHODE.md § 4.46) : corrélation hebdomadaire, sur 3 ans, entre SPY vu
    d'euros et l'indice européen, publiée avec le portefeuille européen. Rien si l'historique américain n'est pas en mémoire."""
    try:
        u = reco.get("univers_facteurs")
        us = dp.historique_long("market_data")
        if not u or us is None or us.empty:
            log.info("[PUBLISH] Lien États-Unis / Europe : historique américain absent de ce passage")
            return
        eurusd = passage.courant().change_eurusd
        if eurusd is None:
            eurusd = change_long()
        spy = modele_horizon.cours_ajustes(us, [US.indice])
        eu = modele_horizon.cours_ajustes(raw_eu, [EU.indice])
        if US.indice not in spy or EU.indice not in eu:
            return
        lien = portefeuille.correlation_marches(spy[US.indice], eu[EU.indice], portefeuille.dollar_en_euros(eurusd))
        if lien:
            u["lien_us"] = lien
            log.info(f"[PUBLISH] Lien États-Unis / Europe : corrélation hebdomadaire {lien['correlation']:.2f} sur {lien['semaines']} semaines")
    except Exception as e:
        avertir("Lien États-Unis / Europe non calculé", e)


def ligne_overview(macro_raw: pd.DataFrame, snapshot: pd.DataFrame, spreads: dict) -> dict:
    vix = None
    if not macro_raw.empty and "^VIX" in set(macro_raw["symbol"]):
        vix = float(macro_raw[macro_raw["symbol"] == "^VIX"].sort_values("date")["close"].iloc[-1])
    actions = snapshot[~snapshot["is_etf"]] if not snapshot.empty else snapshot
    hy = _stats_spread(spreads.get("hy"))
    ig = _stats_spread(spreads.get("ig"))
    return _clean({
        "id": 1,
        "date": snapshot["date"].max() if not snapshot.empty else None,
        "vix": vix,
        "vix_regime": dp._calc_vix_regime(vix) if vix is not None else None,
        "hy_spread_bp": hy.get("bp"), "hy_pct_10y": hy.get("pct"),
        "hy_min_10y": hy.get("min"), "hy_med_10y": hy.get("med"), "hy_max_10y": hy.get("max"),
        "ig_spread_bp": ig.get("bp"), "ig_pct_10y": ig.get("pct"),
        "ig_min_10y": ig.get("min"), "ig_med_10y": ig.get("med"), "ig_max_10y": ig.get("max"),
        "credit_depuis": hy.get("depuis"),
        "credit_horizons": centiles_credit(spreads.get("hy"), spreads.get("baa")) or None,     # § 4.69
        "pct_above_ma50": float((actions["pct_vs_ma50"] > 0).mean() * 100) if not actions.empty else None,
        "pct_above_ma200": float((actions["pct_vs_ma200"] > 0).mean() * 100) if not actions.empty else None,
        "n_hausse_1d": int((actions["chg_1d"] > 0).sum()) if not actions.empty else 0,
        "n_baisse_1d": int((actions["chg_1d"] < 0).sum()) if not actions.empty else 0,
        "eurusd": taux_eurusd(),
        "updated_at": pd.Timestamp.now(tz="UTC").isoformat(),
    })


# ------------------------------------------------------------------------------
# 3. Instantané par titre et point d'entrée
# ------------------------------------------------------------------------------
# § 4.83 : depuis ce jour, une ligne de bilan absente donne un ratio inconnu (None), jamais 0. Avant, un 0 pouvait être une
# donnée manquante : ces lignes anciennes gardent le remplacement de 0 par « non disponible » jusqu'à leur rafraîchissement.
DATE_COMPTES_SANS_ZERO = "2026-12-12"


def zeros_anciens_inconnus(f: pd.DataFrame, maj: pd.Series | None) -> pd.DataFrame:
    """Ratios d'Alpha Vantage : 0 -> NaN seulement pour les lignes calculées avant le § 4.83 (un vrai 0 reste un 0 ensuite)."""
    cols = ["roe", "margin", "ev_ebitda", "debt_eq"]
    ancien = (pd.Series(True, index=f.index) if maj is None
              else ~(pd.to_datetime(maj, errors="coerce") >= pd.Timestamp(DATE_COMPTES_SANS_ZERO)))
    f = f.copy()
    f.loc[ancien, cols] = f.loc[ancien, cols].replace(0.0, np.nan)
    return f


def construire_snapshot(data: dict, univers_df: pd.DataFrame) -> pd.DataFrame:
    ind = indicateurs_derniere_seance(data["market_data_raw"])
    if ind.empty:
        return ind
    snap = univers_df[["symbol", "nom", "secteur", "indice"]].merge(ind, on="symbol", how="inner")
    snap["is_etf"] = snap["symbol"].isin(universe.ETFS_SECTORIELS.keys())

    fonda = data["fonda_data_clean"]
    if not fonda.empty:
        f = fonda[["symbol", "roe", "margin", "ev_ebitda", "debt_eq"]].copy()
        f = zeros_anciens_inconnus(f, fonda.get("last_updated"))
        snap = snap.merge(f, on="symbol", how="left")
    # Z-Score : plus celui d'Alpha Vantage (12 titres) ; calculé chaque semaine depuis les comptes SEC et écrit à part
    # (publier_valorisation_sec, METHODE § 4.52). L'instantané du jour n'y touche pas.
    r = data["ratings_df"]
    if not r.empty:
        snap = snap.merge(r[["symbol", "rating_sp"]], on="symbol", how="left")
    # proba_hausse : ancien modèle « hausse demain », retiré (non probant) ; la colonne est vidée
    for col in ["roe", "margin", "ev_ebitda", "debt_eq", "rating_sp", "proba_hausse"]:
        if col not in snap.columns:
            snap[col] = None
    snap["updated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    return snap


def construire_medianes(snapshot: pd.DataFrame) -> pd.DataFrame:
    actions = snapshot[~snapshot["is_etf"]]
    cols = ["chg_20d", "chg_1y", "rsi_14", "volatility", "roe", "margin", "ev_ebitda", "debt_eq"]
    med = actions.groupby("secteur")[cols].median(numeric_only=True)
    med["n"] = actions.groupby("secteur").size()
    med = med.reset_index()
    med["updated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    return med


# ------------------------------------------------------------------------------
# Volatilité prévue par l'IA : publiée SEULEMENT si sa preuve tient toujours
# ------------------------------------------------------------------------------
def filtrer_vol_ia(vol_ia: pd.Series, fiabilite: dict) -> pd.Series | None:
    """Garde-fou : la prévision n'est montrée dans l'appli que si le DERNIER test du
    laboratoire est probant. Sinon None : l'appli revient d'elle-même à l'historique."""
    if not fiabilite.get("probant") or vol_ia is None or vol_ia.dropna().empty:
        return None
    return vol_ia.dropna()


def _cours(raw: pd.DataFrame) -> pd.DataFrame:
    px = raw.pivot_table(index="date", columns="symbol", values="close")
    px.index = pd.to_datetime(px.index)
    return px.sort_index()


def suivre_volatilite(vol_ia: pd.Series, raw: pd.DataFrame, date_marche, fiabilite: dict, suffixe: str = "") -> dict:
    """Enregistre la prévision une fois par semaine (table suivi_volatilite, ou suivi_volatilite_eu en Europe, § 4.49),
    puis compare les prévisions vieilles de 6 mois à la volatilité réellement observée. Résultat -> model_runs
    (« risque_volatilite_reel » + suffixe)."""
    table = "suivi_volatilite" + suffixe
    cli = db.get_client()
    px = _cours(raw)
    date_marche = pd.Timestamp(date_marche)
    derniere = db.lignes(cli.table(table).select("date").order("date", desc=True).limit(1).execute())
    if vol_ia is not None and not vol_ia.dropna().empty and (
            not derniere or (date_marche - pd.Timestamp(derniere[0]["date"])).days >= 7):
        vol_3m = px.pct_change().iloc[-63:].std() * np.sqrt(252)
        lignes = [{"date": str(date_marche.date()), "symbol": s, "vol_prevue": float(v),
                   "vol_3m": float(vol_3m[s]) if s in vol_3m and pd.notna(vol_3m[s]) else None}
                  for s, v in vol_ia.dropna().items()]
        db.upsert_rows(table, lignes, on_conflict="date,symbol")
        log.info(f"[PUBLISH] Suivi réel : {len(lignes)} prévisions enregistrées au {date_marche.date()}")
    # Seules les prévisions de plus de ~6 mois peuvent être jugées : inutile de lire les autres
    premiere = db.lignes(cli.table(table).select("date").order("date").limit(1).execute())
    limite = str((date_marche - pd.Timedelta(days=170)).date())
    suivi = pd.DataFrame(db._select_all(lambda: cli.table(table).select("date,symbol,vol_prevue,vol_3m")
                                        .lte("date", limite).order("date").order("symbol")))
    bilan = modele_risque.bilan_reel(suivi, px, premiere[0]["date"] if premiere else None)
    appliquee = modele_risque.garde_fou_reel(fiabilite, bilan)      # § 4.54 : le réel peut retirer la prévision
    db.upsert_rows("model_runs", [_clean({
        "kind": "risque_volatilite_reel" + suffixe,
        "trained_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "verdict": bilan.get("verdict", "en attente"),
        "diagnostics": {"labo": fiabilite, "reel": bilan, "vol_ia_publiee": bool(appliquee.get("probant")),
                        "retire_par_reel": bool(appliquee.get("retire_par_reel"))},
    })], on_conflict="kind")
    return bilan


def bilan_puis_garde_fou(vol: pd.Series | None, raw: pd.DataFrame, date_marche, fiab: dict, suffixe: str = "",
                         prefixe: str = "[PUBLISH]") -> dict:
    """§ 4.54 : enregistre et juge AVANT de publier, puis applique le garde-fou du réel à la fiabilité du laboratoire.
    Une panne du suivi n'empêche pas la publication : elle est signalée et la fiabilité du laboratoire s'applique seule."""
    try:
        bilan = suivre_volatilite(vol, raw, date_marche, fiab, suffixe=suffixe)
    except Exception as e:
        avertir(f"Suivi réel de la volatilité non mis à jour{' (Europe)' if suffixe else ''}", e)
        return fiab
    log.info(f"{prefixe} Bilan réel : {bilan.get('verdict', 'en attente')} "
          f"({bilan.get('n_dates', 0)} dates jugées, premier bilan {bilan.get('premier_bilan')}, "
          f"première conclusion possible {bilan.get('conclusion_possible')})")
    return modele_risque.garde_fou_reel(fiab, bilan)


def suivre_risque_mois(vol_harx: pd.Series, vol_har: pd.Series, raw: pd.DataFrame, date_marche) -> dict:
    """§ 4.18 : enregistre une fois par semaine les prévisions à 22 séances (HAR-X et HAR seul) dans `suivi_risque_mois`,
    puis juge celles dont les 22 séances suivantes sont connues. Résultat -> model_runs (kind risque_mois_reel)."""
    cli = db.get_client()
    date_marche = pd.Timestamp(date_marche)
    derniere = db.lignes(cli.table("suivi_risque_mois").select("date").order("date", desc=True).limit(1).execute())
    if not derniere or (date_marche - pd.Timestamp(derniere[0]["date"])).days >= 7:
        lignes = [{"date": str(date_marche.date()), "symbol": s, "vol_harx": float(x), "vol_har": float(vol_har[s])}
                  for s, x in vol_harx.dropna().items() if s in vol_har.index and pd.notna(vol_har[s])]
        if lignes:
            db.upsert_rows("suivi_risque_mois", lignes, on_conflict="date,symbol")
            log.info(f"[PUBLISH] Suivi réel du mois : {len(lignes)} prévisions enregistrées au {date_marche.date()}")
    premiere = db.lignes(cli.table("suivi_risque_mois").select("date").order("date").limit(1).execute())
    limite = str((date_marche - pd.Timedelta(days=32)).date())          # 22 séances ≈ 31 jours
    suivi = pd.DataFrame(db._select_all(lambda: cli.table("suivi_risque_mois").select("date,symbol,vol_harx,vol_har")
                                        .lte("date", limite).order("date").order("symbol")))
    bilan = modele_risque.bilan_reel_mois(suivi, _cours(raw), premiere[0]["date"] if premiere else None)
    db.upsert_rows("model_runs", [_clean({
        "kind": "risque_mois_reel", "trained_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "verdict": bilan.get("verdict", "en attente"), "diagnostics": bilan,
    })], on_conflict="kind")
    return bilan


# ------------------------------------------------------------------------------
# Valorisation : comptes officiels déposés à la SEC (une fois par semaine)
# ------------------------------------------------------------------------------
COLONNES_MEDIANES_SEC = {"per": "per", "cours_vc": "cours_vc", "roe_sec": "roe_sec",
                         "rentabilite_brute": "rentabilite_brute", "endettement": "endettement",
                         "part_encaissee": "part_encaissee"}


MEMBRES_MIN_CAPI = 0.90      # § 4.55 : part minimale des membres du S&P 500 avec une capitalisation pour publier le repère


def publier_medianes_secteurs(med: pd.DataFrame) -> None:
    """Écrit `sector_medians`. Si la colonne poids_indice manque encore (migration V21 pas appliquée),
    les médianes sont publiées sans le repère de concentration, avec un avertissement (passage « partiel »)."""
    try:
        db.upsert_rows("sector_medians", _records(med), on_conflict="secteur")
    except Exception as e:
        if "poids_indice" not in med or "poids_indice" not in str(e):
            raise
        avertir("Poids des secteurs non publiés : colonne sector_medians.poids_indice absente (migration V21 à appliquer)")
        db.upsert_rows("sector_medians", _records(med.drop(columns=["poids_indice"])), on_conflict="secteur")


def poids_secteurs_indice(prix: pd.Series, n_actions: pd.Series, snap: pd.DataFrame) -> tuple[dict, float]:
    """§ 4.55 : poids estimé de chaque secteur dans le S&P 500 = somme des capitalisations (cours × nombre d'actions SEC)
    du secteur ÷ somme totale. Une société cotée sous deux symboles (même secteur, même nombre d'actions) compte une fois.
    Retourne ({secteur: poids}, part des membres avec une capitalisation) ; {} si cette part est sous MEMBRES_MIN_CAPI."""
    membres = snap[(snap["indice"].astype(str).str.contains("S&P 500", regex=False)) & ~snap["is_etf"].astype(bool)]
    if membres.empty:
        return {}, 0.0
    d = membres[["symbol", "secteur"]].assign(prix=membres["symbol"].map(prix).astype(float),
                                              n=membres["symbol"].map(n_actions).astype(float))
    d = d[(d["prix"] > 0) & (d["n"] > 0) & d["secteur"].notna()]
    couverture = len(d) / len(membres)
    if couverture < MEMBRES_MIN_CAPI:
        return {}, couverture
    d = d.assign(n=d["n"].round()).groupby(["secteur", "n"], as_index=False)["prix"].mean()   # GOOGL et GOOG : une fois
    capi = (d["prix"] * d["n"]).groupby(d["secteur"]).sum()
    return {str(k): float(v) for k, v in (capi / capi.sum()).items()}, couverture


def medianes_valorisation(valo: pd.DataFrame, snap: pd.DataFrame) -> pd.DataFrame:
    """Médiane par secteur des ratios SEC (PER et cours / valeur comptable au cours du jour)."""
    v = valo.merge(snap[~snap["is_etf"]][["symbol", "secteur", "close"]], on="symbol")
    v["per"] = (v["close"] / v["bpa_sec"]).where(v["bpa_sec"] > 0)
    v["cours_vc"] = (v["close"] / v["vc_action_sec"]).where(v["vc_action_sec"] > 0)
    med = v.groupby("secteur")[list(COLONNES_MEDIANES_SEC)].median(numeric_only=True).reset_index()
    return med


def comparer_z_alpha_vantage(cli, z: pd.DataFrame, ecart_max: float = 1.0) -> dict:
    """Vérification du § 4.52 : scores SEC contre les derniers scores d'Alpha Vantage encore en base (même formule).
    Affiche chaque écart de plus d'un point ; ne décide de rien."""
    try:
        av = pd.DataFrame(cli.table("zscore_data").select("symbol,z_score").execute().data)
    except Exception as e:
        log.warning(f"[PUBLISH][SEC] Comparaison Z-Score : scores Alpha Vantage illisibles ({type(e).__name__})")
        return {}
    if av.empty or z.empty:
        return {}
    m = av.merge(z, on="symbol", suffixes=("_av", "_sec"))
    m["ecart"] = m["z_score_sec"] - m["z_score_av"]
    for r in m.itertuples():
        marque = "  <-- écart > 1" if abs(r.ecart) > ecart_max else ""
        log.info(f"[PUBLISH][SEC] Z-Score {r.symbol} : SEC {r.z_score_sec:.2f}, Alpha Vantage {r.z_score_av:.2f}{marque}")
    sans = sorted(set(av["symbol"]) - set(z["symbol"]))
    if sans:
        log.info(f"[PUBLISH][SEC] Sans score SEC (secteur financier ou composante manquante) : {', '.join(sans)}")
    return {"n": len(m), "ecarts_sup_1": int((m["ecart"].abs() > ecart_max).sum())}


def publier_valorisation_sec(snap: pd.DataFrame, force: bool = False) -> int:
    """Télécharge les comptes SEC (≈ 5 min) si la dernière mise à jour date de plus de 6 jours."""
    import os
    if not os.environ.get("SEC_USER_AGENT", "").strip():
        avertir("SEC_USER_AGENT absent : valorisation SEC non mise à jour.")
        return 0
    cli = db.get_client()
    force = force or os.environ.get("SEC_FORCER") == "1"   # lancement manuel « forcer les comptes SEC »
    if not force:
        d = db.lignes(cli.table("titres_snapshot").select("sec_maj").not_.is_("sec_maj", "null")
                      .order("sec_maj", desc=True).limit(1).execute())
        if d and pd.Timestamp.now(tz="UTC") - pd.Timestamp(d[0]["sec_maj"]) < pd.Timedelta(days=6):
            return 0
    actions = snap[~snap["is_etf"]]["symbol"].tolist()
    faits = fsec.telecharger(actions)
    splits = fsec.divisions_recentes(actions, str((pd.Timestamp.now() - pd.Timedelta(days=730)).date()))
    valo = fsec.valorisation_actuelle(faits, snap.set_index("symbol")["close"], splits)
    if valo.empty:
        return 0
    # Diagnostic : comptes lus mais aucun bénéfice exploitable -> on montre ce que la SEC a fourni
    sans = valo[valo["bpa_sec"].isna() & valo["roe_sec"].isna()]["symbol"].tolist()
    if sans:
        log.info(f"[PUBLISH][SEC] Sans bénéfice exploitable : {', '.join(sans)}")
        rn = faits[(faits["variable"].isin(["resultat_net", "bpa", "actions"])) & faits["symbol"].isin(sans[:15])]
        for s, g in rn.sort_values("filed").groupby("symbol"):
            log.info(f"[PUBLISH][SEC]   {s} : " + " ; ".join(
                f"{r.variable} fin {pd.Timestamp(r.end).date()} publié {pd.Timestamp(r.filed).date()} = {r.val:.4g}"
                for r in g.groupby("variable").tail(2).itertuples()))
    maj = pd.Timestamp.now(tz="UTC").isoformat()
    lignes = valo.assign(comptes_date=valo["comptes_date"].dt.strftime("%Y-%m-%d"), sec_maj=maj)
    # Z-Score d'Altman (§ 4.52) : un score ou rien (None efface l'ancien score d'Alpha Vantage)
    z = fsec.zscore_actuel(faits, snap.set_index("symbol")["close"], dict(zip(snap["symbol"], snap["secteur"])), splits)
    comparer_z_alpha_vantage(cli, z)
    lignes = lignes.merge(z, on="symbol", how="left")
    db.upsert_rows("titres_snapshot", _records(lignes), on_conflict="symbol")
    med = medianes_valorisation(valo, snap)
    # § 4.55 : poids estimé de chaque secteur dans le S&P 500 (repère de concentration du portefeuille)
    poids, couv = poids_secteurs_indice(snap.set_index("symbol")["close"], fsec.nombre_actions(faits, splits), snap)
    med["poids_indice"] = med["secteur"].map(poids) if poids else None
    if poids:
        log.info(f"[PUBLISH][SEC] Poids des secteurs dans le S&P 500 (≈, {couv:.0%} des membres) : "
              + " ; ".join(f"{k} {v:.1%}" for k, v in sorted(poids.items(), key=lambda x: -x[1])))
    else:
        log.info(f"[PUBLISH][SEC] Poids des secteurs non publiés : {couv:.0%} des membres avec une capitalisation (< 90 %)")
    publier_medianes_secteurs(med)
    log.info(f"[PUBLISH] Valorisation SEC : {valo['bpa_sec'].notna().sum()} PER, "
          f"{valo['roe_sec'].notna().sum()} ROE, {lignes['z_score'].notna().sum()} Z-Scores sur {len(valo)} entreprises")
    return len(valo)


def semestre(d) -> tuple[int, int]:
    d = pd.Timestamp(d)
    return d.year, (d.month - 1) // 6


def semestre_couvert(d) -> tuple[int, int]:
    """METHODE § 4.51 : une liste figée dans les 3 mois avant un changement de semestre vaut aussi pour le suivant.
    Le semestre couvert par une liste datée d est celui de d + 3 mois."""
    return semestre(pd.Timestamp(d) + pd.DateOffset(months=3))


def revision_due(date_derniere, date_marche) -> bool:
    """Une nouvelle liste n'est figée qu'au premier passage d'un semestre postérieur à celui que couvre la dernière."""
    return date_derniere is None or semestre(date_marche) > semestre_couvert(date_derniere)


def enregistrer_revision(reco: dict, date_marche, table: str = "revisions_portefeuille") -> bool:
    """Fige l'univers du portefeuille une fois par semestre (janvier, juillet) : l'appli ne change le
    portefeuille conseillé qu'à ces révisions (docs/METHODE.md § 4.9). Une liste de moins de 3 mois au changement de
    semestre est gardée (§ 4.51). Retourne True si une révision est écrite."""
    u = reco.get("univers_facteurs")
    if not u:
        return False
    cli = db.get_client()
    der = db.lignes(cli.table(table).select("date").order("date", desc=True).limit(1).execute())
    if der and not revision_due(der[0]["date"], date_marche):
        if semestre(der[0]["date"]) != semestre(date_marche):
            log.info(f"[PUBLISH] Pas de révision ce semestre ({table}) : la liste du {der[0]['date']}, de moins de 3 mois "
                  f"au changement de semestre, le couvre aussi (§ 4.51)")
        return False
    db.upsert_rows(table, [_clean({
        "date": pd.Timestamp(date_marche).date().isoformat(), "univers_facteurs": u,
        "titres": reco.get("titres"), "methode": reco.get("methode")})], on_conflict="date")
    log.info(f"[PUBLISH] Révision du portefeuille enregistrée au {pd.Timestamp(date_marche).date()}")
    return True


def plafond_en_vigueur(table: str, date_marche, plafond: float | None) -> float | None:
    """§ 4.53 : le conseil du serveur suit la liste en vigueur. Le plafond par secteur s'applique si cette liste le porte,
    ou si une nouvelle liste est enregistrée ce jour-là (elle le portera). Le portefeuille en cours ne change pas avant."""
    if not plafond:
        return None
    der = db.lignes(db.get_client().table(table).select("date,plafond:univers_facteurs->plafond_secteur")
                    .order("date", desc=True).limit(1).execute())
    if not der or revision_due(der[0]["date"], date_marche):
        return plafond
    p = der[0].get("plafond")
    return float(p) if p else None


def completer_revision_vol(vol_publiee: pd.Series | None, date_marche, table: str = "revisions_portefeuille") -> bool:
    """§ 4.49, amendement du 06/12/2026 : la liste en vigueur (§ 4.51) qui n'a AUCUNE prévision reçoit une seule fois la
    prévision publiée (univers et titres) ; elle reste ensuite figée jusqu'à la révision suivante. Une révision qui a déjà
    une prévision n'est jamais modifiée. Retourne True si la révision a été complétée."""
    if vol_publiee is None or vol_publiee.dropna().empty:
        return False
    cli = db.get_client()
    der = db.lignes(cli.table(table).select("date,univers_facteurs,titres").order("date", desc=True).limit(1).execute())
    if not der or revision_due(der[0]["date"], date_marche):   # pas de liste en vigueur (§ 4.51)
        return False
    rev = der[0]
    u = rev.get("univers_facteurs") or {}
    if not u.get("symbols") or "vol_ia" in u:
        return False
    complete = {"univers_facteurs": u, "titres": rev.get("titres") or {}}
    ajouter_vol_publiee(complete, vol_publiee.dropna())
    n = sum(v is not None for v in u.get("vol_ia") or [])
    if not n:
        return False
    cli.table(table).update(_clean({"univers_facteurs": u, "titres": complete["titres"]})).eq("date", rev["date"]).execute()
    log.info(f"[PUBLISH] Révision du {rev['date']} complétée une fois : prévision de risque pour {n} titres sur {len(u['symbols'])}")
    return True


LIBELLES_HORIZON = {"court": "1 mois", "6m": "6 mois", "1a": "1 an"}


def publier(data: dict, univers_df: pd.DataFrame, spreads: dict) -> dict:
    """Calcule et écrit toutes les tables d'affichage, étape par étape. Seules les tables de base
    (instantané, médianes, vue d'ensemble) sont indispensables ; une étape suivante qui échoue est notée
    dans `avertissements` (passage « partiel ») sans arrêter les autres. Retourne un résumé (logs)."""
    avertissements().clear()
    raw = data["market_data_raw"]
    snap = construire_snapshot(data, univers_df)
    if not snap.empty and (publiee := date_recule(snap["date"].max(), 1)):
        avertir_recul(snap["date"].max(), publiee, "États-Unis")
        return {"snapshot": 0, "secteurs": 0, "portefeuille": 0, "scores_horizon": 0, "date_reculee": publiee,
                "avertissements": list(avertissements())}
    med = construire_medianes(snap) if not snap.empty else pd.DataFrame()
    publier_tables_de_base(snap, med, ligne_overview(data["macro_data_raw"], snap, spreads))

    # Valorisation (PER, ROE…) depuis les comptes officiels SEC : une fois par semaine
    try:
        db.progression(62, "Comptes officiels (SEC)")
        publier_valorisation_sec(snap)
    except Exception as e:
        avertir("Valorisation SEC non mise à jour", e)

    # Historique long (depuis 2005, non stocké) : bien plus de périodes de test indépendantes
    raw_long = dp.historique_long()
    raw_horizon = raw_long if raw_long is not None and not raw_long.empty else raw
    composition = modele_horizon.charger_composition()   # membres réels de l'indice à chaque date

    n_scores = publier_modeles_horizon(raw_horizon, snap, composition)
    vol_publiee = publier_volatilite(raw, raw_horizon, snap, composition)
    n_lignes = publier_portefeuille(raw, raw_horizon, snap, composition, vol_publiee)
    return {"snapshot": len(snap), "secteurs": len(med), "portefeuille": n_lignes,
            "scores_horizon": n_scores, "avertissements": list(avertissements())}


def publier_tables_de_base(snap: pd.DataFrame, med: pd.DataFrame, overview: dict, suffixe: str = "") -> None:
    """Instantané par titre, médianes par secteur, vue d'ensemble du marché.
    suffixe : "" (États-Unis) ou "_eu" (Europe, § 4.40) ; la suppression des titres sortis reste limitée à leur table."""
    t_snap, t_med = "titres_snapshot" + suffixe, "sector_medians" + suffixe
    db.upsert_rows(t_snap, _records(snap), on_conflict="symbol")
    # Ne retire que les titres sortis de l'indice, jamais une grosse part d'un coup (panne probable)
    try:
        existants = [r["symbol"] for r in db._select_all(
            lambda: db.get_client().table(t_snap).select("symbol").order("symbol"))]
        retirer = titres_a_retirer(existants, snap["symbol"].tolist() if not snap.empty else [])
        db.delete_in(t_snap, "symbol", retirer)
        if retirer:
            log.info(f"[PUBLISH] {len(retirer)} titres retirés de {t_snap} (sortis de l'univers) : {', '.join(retirer[:20])}")
    except ValueError as e:
        avertir(f"Aucun titre retiré de {t_snap} ({e}) : panne de téléchargement probable")
    db.upsert_rows(t_med, _records(med), on_conflict="secteur")
    db.upsert_rows("market_overview", [overview], on_conflict="id")


JOURS_ENTRE_MODELES_RENDEMENT = 6      # METHODE § 4.29 : une fois par semaine (hypothèse non probante, § 22)


def modeles_rendement_a_jour() -> bool:
    """Vrai si les modèles de rendement ont été entraînés il y a moins de 6 jours (et pas de lancement forcé)."""
    import os
    if os.environ.get("SEC_FORCER") == "1":
        return False
    d = db.lignes(db.get_client().table("model_runs").select("trained_at").eq("kind", "horizon_6m").limit(1).execute())
    return bool(d and d[0].get("trained_at") and pd.Timestamp.now(tz="UTC") - pd.Timestamp(d[0]["trained_at"])
                < pd.Timedelta(days=JOURS_ENTRE_MODELES_RENDEMENT))


def publier_modeles_horizon(raw_horizon: pd.DataFrame, snap: pd.DataFrame, composition) -> int:
    """Modèles « horizon » (1 mois, 6 mois, 1 an) : classement relatif des titres, réentraînés une fois par semaine.
    Retourne le nombre de scores (0 si les modèles sont encore à jour)."""
    try:
        if modeles_rendement_a_jour():
            log.info("[PUBLISH] Modèles de rendement à jour (moins de 6 jours) : pas de réentraînement")
            return 0
    except Exception as e:
        log.warning(f"[PUBLISH] Date des modèles de rendement illisible ({e}) : réentraînement")
    n_scores = 0
    for k, nom in enumerate(modele_horizon.HORIZONS):
        db.progression(65 + 10 * k, f"Modèle IA {LIBELLES_HORIZON.get(nom, nom)}")
        try:
            ligne, scores = modele_horizon.entrainer_horizon(
                raw_horizon, snap["symbol"].tolist(), nom, composition, dict(zip(snap["symbol"], snap["secteur"])))
            if ligne:
                db.upsert_rows("model_runs", [_clean(ligne)], on_conflict="kind")
                db.upsert_rows("scores_horizon", _records(scores), on_conflict="symbol,horizon")
                n_scores += len(scores)
                d = ligne["diagnostics"]
                log.info(f"[PUBLISH] Modèle {nom} : IC {d.get('ic_moyen', 0):.3f} (t={d.get('t_stat', 0):.1f}, "
                      f"momentum seul {d.get('ic_momentum') or 0:.3f}) -> {ligne['verdict']}")
        except Exception as e:
            avertir(f"Modèle horizon {nom} non calculé", e)
    return n_scores


def source_volatilite(suffixe: str = "") -> dict:
    """Fiabilité et source de la prévision de volatilité, d'après les derniers essais du laboratoire.
    Source (docs/METHODE.md § 4.9) : « examen_hybride » décide entre l'hybride (ordre de l'IA, niveaux HAR)
    et HAR seul ; sans examen, l'IA seule. Règle 6 : si l'IA ne bat pas HAR sur l'ordre des titres, HAR seul.
    Europe (`suffixe` "_eu", § 4.49) : « IA + HAR » seulement si les trois conditions du § 4.47 tiennent au dernier
    re-test (IA probante à 6 mois, hybride retenu, l'IA reste) ; sinon rien n'est publié (pas de HAR seul en Europe)."""
    nom = modele_risque.NOM_LABO + suffixe
    lab = dernier_essai(nom, "nom,horizon,verdict,t_stat,seuil_t_global,diagnostics,cree_le", "6m")
    fiab = modele_risque.verdict_labo(lab, nom)
    ex_h = dernier_essai("examen_hybride" + suffixe, "diagnostics->decision,cree_le")
    ex_r = dernier_essai("examen_ia_contre_har" + suffixe, "diagnostics->decision")
    if suffixe:
        return conditions_europe(fiab, ex_h[0].get("decision") if ex_h else None, ex_r[0].get("decision") if ex_r else None)
    decision = (ex_h[0].get("decision") if ex_h else None) or "ia"
    if ex_r and ex_r[0].get("decision") == "har":
        decision = "har"
    fiab["source"] = {"hybride": "hybride", "har": "har"}.get(decision, "ia")
    if fiab["source"] == "har":
        fiab["probant"] = True       # HAR : méthode de référence retenue par l'examen, sans dépendre de l'IA
    return fiab


def conditions_europe(fiab: dict, decision_hybride: str | None, decision_ia_har: str | None) -> dict:
    """§ 4.49 : source « hybride » en Europe ; publiée seulement si l'IA est probante, l'hybride retenu (« hybride ») et
    l'IA gardée par l'examen IA contre HAR (décision connue et différente de « har »). Un examen jamais lancé ne compte
    pas comme réussi."""
    fiab["source"] = "hybride"
    manque = [texte for ok, texte in (
        (fiab.get("probant"), "IA non probante à 6 mois"),
        (decision_hybride == "hybride", "hybride non retenu"),
        (decision_ia_har not in (None, "har"), "l'IA ne reste pas face à HAR"),
    ) if not ok]
    fiab["probant"] = not manque
    if manque:
        fiab["raison"] = " ; ".join(manque)
    return fiab


def publier_volatilite(raw: pd.DataFrame, raw_horizon: pd.DataFrame, snap: pd.DataFrame, composition) -> pd.Series | None:
    """Volatilité prévue à 6 mois : calculée et SUIVIE à chaque passage, mais montrée dans l'appli seulement
    si le dernier test du laboratoire est probant. Retourne la prévision publiée (None si non publiée)."""
    vol_publiee = None
    try:
        db.progression(93, "Volatilité prévue par l'IA")
        fiab = source_volatilite()
        niveaux = {"hybride": "har", "har": "har_seul"}.get(fiab["source"], "vol_3m")
        vol_ia = modele_risque.predire_volatilite(raw_horizon, snap["symbol"].tolist(), composition, niveaux=niveaux,
                                                  exclus=set(universe.ETFS_SECTORIELS))
        fiab = bilan_puis_garde_fou(vol_ia, raw, snap["date"].max(), fiab)
        vol_publiee = filtrer_vol_ia(vol_ia, fiab)
        if vol_publiee is None:
            # Preuve tombée : on efface les anciennes valeurs, l'appli revient à l'historique
            db.get_client().table("titres_snapshot").update({"vol_ia": None}).not_.is_("vol_ia", "null").execute()
            log.info(f"[PUBLISH] Volatilité IA NON publiée : {fiab.get('raison') or 'dernier test « ' + str(fiab.get('verdict')) + ' »'}")
        else:
            db.upsert_rows("titres_snapshot", [{"symbol": s, "vol_ia": float(v)} for s, v in vol_publiee.items()],
                           on_conflict="symbol")
            log.info(f"[PUBLISH] Volatilité prévue ({fiab['source']}) : {len(vol_publiee)} titres "
                  f"(test t {fiab.get('t_stat') or 0:.1f} > seuil {fiab.get('seuil') or 0:.1f})")
    except Exception as e:
        avertir("Volatilité IA non calculée", e)
    return vol_publiee


def ajouter_vol_publiee(reco: dict, vol_publiee: pd.Series | None) -> None:
    """Joint la volatilité prévue (si publiée) à l'univers et aux titres du portefeuille."""
    if vol_publiee is None:
        return
    syms = (reco.get("univers_facteurs") or {}).get("symbols", [])
    if syms:
        reco["univers_facteurs"]["vol_ia"] = [float(vol_publiee[s]) if s in vol_publiee else None for s in syms]
    hors = (reco.get("univers_facteurs") or {}).get("hors_sp500") or {}
    if hors.get("symbols"):
        hors["vol_ia"] = [float(vol_publiee[s]) if s in vol_publiee else None for s in hors["symbols"]]
    for s, t in (reco.get("titres") or {}).items():
        if s in vol_publiee:
            t["vol_ia"] = float(vol_publiee[s])


def ajouter_stress_test(reco: dict, raw_horizon: pd.DataFrame) -> None:
    """Stress test (docs/METHODE.md § 14) : crises passées rejouées sur les titres d'aujourd'hui."""
    try:
        u = reco.get("univers_facteurs") or {}
        if u.get("symbols"):
            hors = u.get("hors_sp500") or {}
            n = len(u["symbols"])
            ch = portefeuille.chocs_historiques(raw_horizon, u["symbols"] + hors.get("symbols", []))
            if ch and hors.get("symbols"):
                # Titres hors S&P 500 : leurs pertes à part, pour que les anciennes versions de l'appli lisent le même format
                hors["chocs_rendements"] = ch["rendements"][n:]
                ch["rendements"] = ch["rendements"][:n]
            u["chocs"] = ch
            log.info(f"[PUBLISH] Stress test : {len((u['chocs'] or {}).get('crises', []))} crises rejouées")
    except Exception as e:
        avertir("Stress test non calculé", e)


def ajouter_change(reco: dict, raw: pd.DataFrame, eurusd: pd.Series | None = None) -> None:
    """Le portefeuille américain vu d'euros (METHODE § 4.43) : volatilité du change, covariance de chaque titre avec le
    dollar, taux sans risque euro (€STR) et variation du dollar pendant chaque crise rejouée. Mesures seulement :
    le choix du portefeuille ne change pas."""
    try:
        u = reco.get("univers_facteurs") or {}
        if not u.get("symbols"):
            return
        v = portefeuille.dollar_en_euros(change_long() if eurusd is None else eurusd)
        hors = (u.get("hors_sp500") or {}).get("symbols") or []
        m = portefeuille.mesures_change(raw, u["symbols"], v, hors)
        if not m:
            avertir("Change EUR/USD : historique insuffisant, portefeuille non mesuré en euros")
            return
        try:
            lu = fred.taux_sans_risque(EU.serie_taux)
        except Exception:
            lu = None
        m["taux_eur"], m["taux_eur_date"] = lu if lu else (EU.taux_repli, None)
        if u.get("chocs"):
            u["chocs"]["change"] = portefeuille.change_crises(u["chocs"], v)
        u["change"] = m
        log.info(f"[PUBLISH] Change : volatilité EUR/USD {m['vol']:.1%}/an sur {m['jours']} jours, taux euro {m['taux_eur']:.2%}")
    except Exception as e:
        avertir("Change EUR/USD non mesuré", e)


NOM_EXAMEN_SUIVI = "examen_suivi"


def couverture_suivi_labo() -> dict | None:
    """Part des cas où l'écart réel est resté dans la zone habituelle au backtest (examen_suivi, § 4.44), par horizon."""
    try:
        ex = dernier_essai(NOM_EXAMEN_SUIVI, "lot,moyennes:diagnostics->moyennes,debut:diagnostics->debut")
    except Exception as e:
        log.warning(f"[PUBLISH] Examen du suivi illisible : {e}")
        return None
    if not ex or not ex[0].get("moyennes"):
        return None
    return {"parts": ex[0]["moyennes"], "debut": ex[0].get("debut"), "lot": ex[0].get("lot")}


def ajouter_suivi(reco: dict, raw: pd.DataFrame, table: str, indice: str, eurusd: pd.Series | None = None) -> None:
    """Suivi réel du portefeuille conseillé depuis les deux dernières révisions (docs/METHODE.md § 4.44) : rentabilité de
    chaque titre et de l'indice depuis la révision. L'appli y applique ses poids. À appeler APRÈS enregistrer_revision, pour
    que la révision enregistrée ne contienne pas ce suivi."""
    try:
        u = reco.get("univers_facteurs")
        if not u:
            return
        revs = db.lignes(db.get_client().table(table).select("date").order("date", desc=True).limit(2).execute())
        v = portefeuille.dollar_en_euros(eurusd) if eurusd is not None and len(eurusd) else None
        suivis = [x for r in revs if (x := portefeuille.suivi_depuis(raw, r["date"], indice, v))]
        if not suivis:
            log.info("[PUBLISH] Suivi réel : aucune séance depuis la révision")
            return
        u["suivi"] = {"indice": indice, "revisions": suivis, "couverture": couverture_suivi_labo()}
        s0 = suivis[0]
        log.info(f"[PUBLISH] Suivi réel depuis le {s0['date']} : {s0['seances']} séances, indice {s0['indice']:+.2%}, "
              f"{len(s0['rendements'])} titres")
    except Exception as e:
        avertir("Suivi réel depuis la révision non calculé", e)


def ajouter_risque_mois(reco: dict, raw: pd.DataFrame, raw_horizon: pd.DataFrame, snap: pd.DataFrame, composition) -> None:
    """Risque du mois à venir (docs/METHODE.md §§ 4.16-4.18) : publié seulement si la dernière confirmation
    du laboratoire est réussie et si HAR-X ne fait pas pire que HAR en conditions réelles."""
    try:
        u = reco.get("univers_facteurs") or {}
        ex_1m = dernier_essai(modele_risque.NOM_LABO_1M,
                              "decision:diagnostics->>decision,avert:diagnostics->avertissement_couverture,"
                              "part:diagnostics->midcaps->couverture->harx->part_depassements,"
                              "n:diagnostics->midcaps->couverture->harx->n,debut:diagnostics->midcaps->>debut_test")
        if not (u.get("symbols") and ex_1m and ex_1m[0].get("decision") == "confirme"):
            log.info("[PUBLISH] Risque du mois à venir NON publié : confirmation absente ou non réussie")
            return
        vol_1m, vol_har_1m, info = modele_risque.niveaux_harx_1m_du_jour(raw_horizon, u["symbols"], vix_long(), composition)
        bilan_1m = suivre_risque_mois(vol_1m, vol_har_1m, raw, snap["date"].max())
        if bilan_1m.get("garde_fou"):
            log.info("[PUBLISH] Risque du mois à venir NON publié : moins bon que HAR en conditions réelles (§ 4.18)")
            return
        u["vol_1m"] = [float(vol_1m[s]) if s in vol_1m.index else None for s in u["symbols"]]
        u["info_1m"] = {**info, "avertissement": bool(ex_1m[0].get("avert")), "part_depassements": ex_1m[0].get("part"),
                        # Bilan sur le passé, affiché pendant l'attente du bilan réel (UX § 22)
                        "couverture_n": ex_1m[0].get("n"), "debut_test": ex_1m[0].get("debut"),
                        "reel": {k: bilan_1m.get(k) for k in ("verdict", "n_dates", "premier_bilan", "couverture_mauvais_cas",
                                                                 "avertissement_couverture")}}
        log.info(f"[PUBLISH] Risque du mois à venir : {len(vol_1m)} titres (VIX {info['vix']:.1f}) ; "
              f"réel : {bilan_1m.get('verdict')} ({bilan_1m.get('n_dates', 0)} dates jugées)")
    except Exception as e:
        avertir("Risque du mois à venir non calculé", e)


def taux_du_jour(serie: str = fred.SERIE_TAUX_3M, repli: float = portefeuille.RF) -> tuple[float, str | None]:
    """Taux sans risque du jour (FRED, docs/METHODE.md § 2.1 ; €STR pour l'Europe, § 4.40), ou la valeur de repli
    avec un avertissement."""
    try:
        lu = fred.taux_sans_risque(serie)
    except Exception as e:
        lu = None
        log.warning(f"[PUBLISH] Taux FRED illisible : {e}")
    if lu is None:
        avertir(f"Taux sans risque FRED {serie} indisponible : repli sur {repli:.2%}")
        return repli, None
    log.info(f"[PUBLISH] Taux sans risque : {lu[0]:.2%} au {lu[1]} (FRED {serie})")
    return lu


def signaler_ecartes(reco: dict, marche: str = "États-Unis") -> None:
    """§ 4.77 : titres écartés pour cours aberrants, notés dans le journal ; avertissement (passage « partiel ») si tant de titres
    sont écartés que les données sont sans doute en panne."""
    st = reco.get("stats") or {}
    ecartes = st.get("titres_ecartes") or {}
    if ecartes:
        log.info(f"[PUBLISH] {marche} : {len(ecartes)} titre(s) écarté(s) pour cours aberrants (§ 4.77) : "
              + ", ".join(f"{k} ({v})" for k, v in list(ecartes.items())[:10]))
    if portefeuille.alerte_ecartes(len(ecartes), int(st.get("n_candidats_controles") or 0)):
        avertir(f"{marche} : {len(ecartes)} titres écartés pour cours aberrants sur {st.get('n_candidats_controles')} candidats "
                "(§ 4.77) : données de cours à vérifier")


def publier_portefeuille(raw: pd.DataFrame, raw_horizon: pd.DataFrame, snap: pd.DataFrame, composition,
                         vol_publiee: pd.Series | None) -> int:
    """Portefeuille recommandé, avec ses compléments (volatilité prévue, stress test, risque du mois).
    Ne fait jamais échouer la publication. Retourne le nombre de lignes du portefeuille."""
    try:
        db.progression(97, "Portefeuille recommandé")
        rf, date_rf = taux_du_jour()
        reco = portefeuille.portefeuille_recommande(raw, snap, rf=rf, date_rf=date_rf)
        if not reco:
            return 0
        signaler_ecartes(reco)
        ajouter_vol_publiee(reco, vol_publiee)
        ajouter_stress_test(reco, raw_horizon)
        eurusd = change_ou_rien()
        ajouter_change(reco, raw, eurusd)
        ajouter_risque_mois(reco, raw, raw_horizon, snap, composition)
        enregistrer_revision(reco, snap["date"].max())
        completer_revision_vol(vol_publiee, snap["date"].max())                       # § 4.49, amendement
        ajouter_suivi(reco, raw, "revisions_portefeuille", US.indice, eurusd)
        db.upsert_rows("portefeuille_recommande", [_clean({
            "id": 1, "date": snap["date"].max(), **reco,
            "updated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        })], on_conflict="id")
        return len(reco["lignes"])
    except Exception as e:
        avertir("Portefeuille recommandé non calculé", e)
        return 0


if __name__ == "__main__":
    print(json.dumps(_clean({"exemple": np.float64("nan")})))
