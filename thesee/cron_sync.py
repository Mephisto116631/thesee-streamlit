# cron_sync.py
# ==============================================================================
# SCRIPT DE SYNCHRONISATION AUTOMATIQUE — exécuté par GitHub Actions (CRON)
#
# Rôle : faire TOUS les calculs (prix, fondamentaux, Z-Score, modèles IA,
# indicateurs, portefeuille) et écrire dans Supabase des tables prêtes à afficher.
# L'appli mobile (APK / PWA) ne fait que LIRE.
# ==============================================================================
import sys
import time

from thesee import data_pipeline as dp
from thesee import db
from thesee import fred
from thesee import passage
from thesee import publish
from thesee import publish_europe
from thesee import universe
from thesee.journal import log


def main(log_id):
    t0 = time.time()
    log.info("[CRON] Démarrage de la synchronisation Thésée...")

    # --- 1. Univers élargi ---
    db.progression(2, "Liste des titres")
    univers_df = universe.get_univers_complet()
    tickers_univers = univers_df["symbol"].tolist()
    log.info(f"[CRON] {len(tickers_univers)} tickers dans l'univers élargi.")

    # --- 2. Collecte : prix incrémentaux, macro, fondamentaux, Z-Score ---
    db.progression(5, "Cours de bourse")
    data = dp.get_all_data(univers_etendu=tickers_univers)
    n_prix = data["market_data_raw"]["symbol"].nunique() if not data["market_data_raw"].empty else 0
    log.info(
        f"[CRON] Pipeline terminé — {n_prix} tickers (prix), "
        f"{len(data['fonda_data_clean'])} fondamentaux, {len(data['zscore_df'])} Z-Scores"
    )

    # --- 3. Spreads de crédit FRED ---
    db.progression(55, "Spreads de crédit")
    spreads = fred.get_spreads_hy_ig()
    if spreads["hy_actuel"] is not None:
        log.info(f"[CRON] Spread HY : {spreads['hy_actuel']:.0f} pb, IG : {spreads['ig_actuel']:.0f} pb")
    else:
        log.warning("[CRON] Spreads FRED indisponibles (clé manquante ou erreur réseau).")

    # --- 4. Tables prêtes à afficher (APK / PWA) ---
    db.progression(60, "Publication des indicateurs")
    resume = publish.publier(data, univers_df, spreads)
    log.info(f"[CRON] Publication : {resume}")

    # --- 5. Portefeuille « Europe · PEA » (docs/METHODE.md § 4.40) : après tout l'US, sans jamais le bloquer ---
    try:
        db.progression(98, "Portefeuille Europe")
        resume["europe"] = publish_europe.publier_europe(data["macro_data_raw"])
    except Exception as e:
        publish.avertir(f"Europe non publiée : {e}")
    resume["avertissements"] = list(publish.avertissements())

    duree = time.time() - t0
    statut, msg = statut_passage(n_prix, resume, duree)
    db.sync_log_end(log_id, statut, msg, n_tickers=n_prix)
    log.info(f"[CRON] Synchronisation terminée ({statut}) : {msg}")


def statut_passage(n_prix: int, resume: dict, duree: float) -> tuple[str, str]:
    """« success » si tout est publié ; « partiel » si une étape non bloquante a échoué
    (volatilité, portefeuille, comptes SEC…) : l'appli le signale au lieu d'afficher « à jour »."""
    avert = resume.get("avertissements") or []
    msg = f"{n_prix} tickers, {resume.get('portefeuille', 0)} lignes de portefeuille, {duree:.0f}s"
    if not avert:
        return "success", msg
    return "partiel", f"{msg} — {len(avert)} avertissement(s) : " + " | ".join(avert)


def lancer() -> None:
    with passage.nouveau():   # avertissements, caches et ligne de sync_log de ce passage seulement (revue § D2)
        log_id = db.sync_log_start()
        try:
            main(log_id)
        except Exception as e:
            import traceback
            traceback.print_exc()
            db.sync_log_end(log_id, "error", f"{type(e).__name__}: {e}")
            log.error(f"[CRON] ERREUR FATALE : {e}")
            sys.exit(1)


if __name__ == "__main__":
    lancer()
