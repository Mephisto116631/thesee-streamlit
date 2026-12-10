# publish_europe.py
# ==============================================================================
# PORTEFEUILLE « EUROPE · PEA » (zone euro) — docs/METHODE.md § 4.40
# Même méthode que le portefeuille américain ; seuls changent l'univers (data/zone_euro.csv), l'indice de marché,
# le taux sans risque (€STR) et les tables (suffixe _eu, id 2). Appelé par cron_sync APRÈS toute la publication
# américaine : une erreur ici donne un avertissement et ne touche jamais les tables américaines.
# Tant que le laboratoire européen n'a pas tranché : covariance historique sur 3 ans (pas d'IA), pas de risque
# du mois, pas de faisceau ; la marge est celle des États-Unis (lue par l'appli).
# ==============================================================================
import numpy as np
import pandas as pd

import data_pipeline as dp
import db
import fred
import marches
import modele_horizon as mh
import modele_risque
import portefeuille
import publish
from marches import EU

COLONNES_SANS_DONNEES = ["roe", "margin", "ev_ebitda", "debt_eq", "z_score", "rating_sp", "proba_hausse"]


def construire_snapshot(market_raw: pd.DataFrame, univers: pd.DataFrame) -> pd.DataFrame:
    """Instantané par titre : mêmes indicateurs de cours que l'US, plus le pays ; pas de comptes (§ 4.40, Limites)."""
    ind = publish.indicateurs_derniere_seance(market_raw)
    if ind.empty:
        return ind
    snap = univers[["symbol", "nom", "secteur", "indice", "pays", "is_etf"]].merge(ind, on="symbol", how="inner")
    snap["is_etf"] = snap["is_etf"].fillna(False).astype(bool)
    for col in COLONNES_SANS_DONNEES:
        snap[col] = np.nan
    snap["updated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
    return snap


def dernier_vix(macro_raw: pd.DataFrame) -> float | None:
    """VIX du dernier jour (VSTOXX indisponible sur Yahoo, § 4.40) : l'appli l'affiche « VIX (États-Unis) »."""
    if macro_raw is None or macro_raw.empty or EU.vol_implicite not in set(macro_raw["symbol"]):
        return None
    return float(macro_raw[macro_raw["symbol"] == EU.vol_implicite].sort_values("date")["close"].iloc[-1])


def ligne_overview(snap: pd.DataFrame, vix: float | None, hy: pd.DataFrame | None = None, baa: pd.DataFrame | None = None) -> dict:
    """Vue d'ensemble de la zone euro (id 2) : ampleur du marché européen et High Yield de la zone euro (§ 4.50 ; pas
    d'Investment Grade européen). eurusd = 1 : les cours sont en euros, l'appli les convertit donc par 1 (aucun change)."""
    actions = snap[~snap["is_etf"]] if not snap.empty else snap
    credit = publish._stats_spread(hy)
    return publish._clean({
        "id": EU.reco_id,
        "date": snap["date"].max() if not snap.empty else None,
        "vix": vix,
        "vix_regime": dp._calc_vix_regime(vix) if vix is not None else None,
        "pct_above_ma50": float((actions["pct_vs_ma50"] > 0).mean() * 100) if not actions.empty else None,
        "pct_above_ma200": float((actions["pct_vs_ma200"] > 0).mean() * 100) if not actions.empty else None,
        "n_hausse_1d": int((actions["chg_1d"] > 0).sum()) if not actions.empty else 0,
        "n_baisse_1d": int((actions["chg_1d"] < 0).sum()) if not actions.empty else 0,
        "hy_spread_bp": credit.get("bp"), "hy_pct_10y": credit.get("pct"),
        "hy_min_10y": credit.get("min"), "hy_med_10y": credit.get("med"), "hy_max_10y": credit.get("max"),
        "credit_depuis": credit.get("depuis"),
        # § 4.69 : crans courts sur le High Yield de la zone euro ; 5, 10 et 20 ans sur l'écart Baa américain (repère mondial)
        "credit_horizons": publish.centiles_credit(hy, baa) or None,
        "eurusd": 1.0,
        "updated_at": pd.Timestamp.now(tz="UTC").isoformat(),
    })


def ajouter_plafond_secteur(u: dict, snap: pd.DataFrame, plafond: float | None) -> None:
    """§ 4.53 : l'univers publié porte le plafond par secteur et le secteur de chaque titre. Une révision enregistrée à partir
    de cet univers porte donc le plafond ; l'appli ne l'applique qu'aux révisions qui le portent."""
    if not plafond or not u.get("symbols"):
        return
    sect = dict(zip(snap["symbol"], snap["secteur"])) if "secteur" in snap else {}
    u["plafond_secteur"] = float(plafond)
    u["secteurs"] = [sect.get(s) if isinstance(sect.get(s), str) and sect.get(s) else None for s in u["symbols"]]


def calculer_portefeuille(raw: pd.DataFrame, raw_long: pd.DataFrame, snap: pd.DataFrame) -> dict | None:
    """Portefeuille recommandé de la zone euro : même optimisation, indice européen, €STR ; crises rejouées sur
    l'EURO STOXX 50 ; « survivants seulement » écrit dans les données publiées."""
    rf, date_rf = publish.taux_du_jour(EU.serie_taux, EU.taux_repli)
    # § 4.53 : plafond par secteur, seulement pour la liste qui le porte (à partir de la prochaine révision)
    plafond = publish.plafond_en_vigueur(EU.table("revisions_portefeuille"), snap["date"].max(), EU.plafond_secteur)
    reco = portefeuille.portefeuille_recommande(raw, snap, rf=rf, date_rf=date_rf, indice=EU.indice,
                                                filtre_indice=EU.filtre_indice, libelle=EU.libelle_indice,
                                                plafond_secteur=plafond)
    if not reco:
        return None
    u = reco.get("univers_facteurs") or {}
    ajouter_plafond_secteur(u, snap, EU.plafond_secteur)
    print(f"[EUROPE] Plafond par secteur : {EU.plafond_secteur:.0%} pour les listes à venir ; "
          f"{'appliqué' if plafond else 'pas encore appliqué'} au conseil du jour (§ 4.53)")
    u["marche"] = {"code": EU.code, "indice": EU.indice, "indice_crises": EU.indice_crises,
                   "vol_implicite": EU.vol_implicite, "survivants_seulement": True}
    ref = portefeuille.vol_reference(raw_long, EU.indice)           # repère de risque européen (§ 4.48)
    if ref:
        u["marche"].update({"vol_reference": ref["vol"], "vol_reference_depuis": ref["depuis"]})
        print(f"[EUROPE] Repère de risque : {EU.indice} {ref['vol']:.1%}/an depuis {ref['depuis']}")
    else:
        publish.avertir(f"Europe : repère de risque non mesuré ({EU.indice}), l'appli garde 18 %")
    try:
        if u.get("symbols"):
            u["chocs"] = portefeuille.chocs_historiques(raw_long, u["symbols"], indice=EU.indice_crises)
            print(f"[EUROPE] Stress test : {len((u['chocs'] or {}).get('crises', []))} crises rejouées")
    except Exception as e:
        publish.avertir(f"Europe : stress test non calculé : {e}")
    return reco


def credit_europe() -> pd.DataFrame | None:
    """High Yield de la zone euro (FRED, § 4.50) ; None avec un avertissement s'il manque : l'appli garde alors la note
    « données américaines »."""
    try:
        hy = fred.spread_europe()
    except Exception as e:
        hy = None
        print(f"[EUROPE] Crédit illisible : {e}")
    if hy is None or hy.empty:
        publish.avertir(f"Europe : spread de crédit de la zone euro indisponible (FRED {fred.SERIE_HY_EU})")
        return None
    print(f"[EUROPE] Crédit High Yield zone euro : {hy['valeur'].iloc[-1] * 100:.0f} pb, {len(hy)} jours depuis {hy['date'].min().date()}")
    return hy


def publier_volatilite_europe(raw: pd.DataFrame, raw_long: pd.DataFrame, snap: pd.DataFrame) -> pd.Series | None:
    """Volatilité prévue à 6 mois en Europe (docs/METHODE.md § 4.49) : calcul identique aux États-Unis (ordre de l'IA,
    niveaux HAR), cours européens depuis 2005, indice EXSI.DE pendant le calcul, sans composition (tous les titres du jour
    font foi), l'ETF jamais classé par l'IA. Calculée et suivie à chaque passage ; publiée dans `titres_snapshot_eu`
    seulement si les trois conditions tiennent au dernier re-test. Retourne la prévision publiée (None sinon)."""
    vol_publiee = None
    try:
        fiab = publish.source_volatilite(EU.suffixe)
        with mh.indice_marche(EU.indice):
            vol = modele_risque.predire_volatilite(raw_long, snap["symbol"].tolist(), None, niveaux="har",
                                                   exclus={EU.indice})
        fiab = publish.bilan_puis_garde_fou(vol, raw, snap["date"].max(), fiab, suffixe=EU.suffixe, prefixe="[EUROPE]")
        vol_publiee = publish.filtrer_vol_ia(vol, fiab)
        table = EU.table("titres_snapshot")
        if vol_publiee is None:
            db.get_client().table(table).update({"vol_ia": None}).not_.is_("vol_ia", "null").execute()
            print(f"[EUROPE] Volatilité prévue NON publiée : {fiab.get('raison') or fiab.get('verdict')}")
        else:
            db.upsert_rows(table, [{"symbol": s, "vol_ia": float(v)} for s, v in vol_publiee.items()], on_conflict="symbol")
            print(f"[EUROPE] Volatilité prévue (IA + HAR) : {len(vol_publiee)} titres "
                  f"(test t {fiab.get('t_stat') or 0:.1f} > seuil {fiab.get('seuil') or 0:.1f})")
    except Exception as e:
        publish.avertir(f"Europe : volatilité prévue non calculée : {e}")
    return vol_publiee


def publier_europe(macro_raw: pd.DataFrame, univers: pd.DataFrame | None = None) -> dict:
    """Cours, instantané, médianes, vue d'ensemble (id 2) et portefeuille (id 2) de la zone euro.
    Retourne un résumé ; lève une exception si les tables de base ne peuvent pas être écrites (l'appelant avertit)."""
    univers = marches.univers_zone_euro() if univers is None else univers
    tickers = univers["symbol"].tolist() + [EU.indice_crises]
    print(f"[EUROPE] {len(tickers)} tickers (zone euro, indice et EURO STOXX 50)")
    dp._sync_incremental(tickers, "market_data", cle_long="market_data_eu", progression=False)
    raw_long = dp.historique_long("market_data_eu")
    if raw_long is None or raw_long.empty:
        raise RuntimeError("aucun cours européen téléchargé")
    raw = raw_long[raw_long["date"] >= pd.Timestamp(dp.HISTORIQUE_DEBUT)].reset_index(drop=True)

    snap = construire_snapshot(raw[raw["symbol"] != EU.indice_crises], univers)
    if snap.empty:
        raise RuntimeError("instantané européen vide")
    if publiee := publish.date_recule(snap["date"].max(), EU.reco_id):
        publish.avertir_recul(snap["date"].max(), publiee, "Europe")
        return {"snapshot": 0, "secteurs": 0, "portefeuille": 0, "date_reculee": publiee}
    med = publish.construire_medianes(snap)
    publish.publier_tables_de_base(snap, med, ligne_overview(snap, dernier_vix(macro_raw), credit_europe(), fred.spread_baa()),
                                   suffixe=EU.suffixe)

    vol_publiee = publier_volatilite_europe(raw, raw_long, snap)                            # § 4.49
    n_lignes = 0
    try:
        reco = calculer_portefeuille(raw, raw_long, snap)
        if reco:
            date_marche = snap["date"].max()
            publish.ajouter_vol_publiee(reco, vol_publiee)
            publish.enregistrer_revision(reco, date_marche, table=EU.table("revisions_portefeuille"))
            publish.completer_revision_vol(vol_publiee, date_marche, EU.table("revisions_portefeuille"))   # § 4.49, amendement
            publish.ajouter_suivi(reco, raw, EU.table("revisions_portefeuille"), EU.indice)   # § 4.44
            publish.ajouter_lien_us(reco, raw)                                                # § 4.46
            db.upsert_rows("portefeuille_recommande", [publish._clean({
                "id": EU.reco_id, "date": date_marche, **reco,
                "updated_at": pd.Timestamp.now(tz="UTC").isoformat(),
            })], on_conflict="id")
            n_lignes = len(reco["lignes"])
    except Exception as e:
        publish.avertir(f"Europe : portefeuille non calculé : {e}")
    print(f"[EUROPE] {len(snap)} titres, {len(med)} secteurs, {n_lignes} lignes de portefeuille")
    return {"snapshot": len(snap), "secteurs": len(med), "portefeuille": n_lignes}
