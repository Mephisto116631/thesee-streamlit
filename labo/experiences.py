# experiences.py
# ==============================================================================
# LABORATOIRE — essais de variantes du modèle « horizon », sans toucher aux
# scores publiés. Lancé à la demande par .github/workflows/experiences.yml.
#
# Garde-fou : plus on essaie de variantes, plus le hasard finit par en faire
# gagner une. Chaque essai (variante × horizon) est enregistré dans la table
# `experiences`, et une variante n'est jugée « probante » que si son t dépasse
# un seuil corrigé du NOMBRE TOTAL d'essais faits depuis le début (Bonferroni).
# ==============================================================================
import os
import sys
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
import yfinance as yf

from thesee import data_pipeline as dp
from thesee import db
from thesee import fondamentaux_sec as fsec
from thesee import modele_horizon as mh
from thesee import modele_risque as mr
from labo import backtest_risque as bt
from labo import modele_regime as mreg
from thesee import modele_cnn as mcnn
from labo import examen_risque as ex
from labo import audit_modeles as am
from labo import monte_carlo_verif as mcv
from labo import faisceau as fa
from thesee import portefeuille as pf
from thesee import universe
from thesee import marches
from thesee.marches import EU
from thesee.publish import _clean

# nom -> (mode de cible, facteurs retirés, description[, fondamentaux SEC])
EXPERIENCES = {
    "reference": ("relatif", [], "Modèle publié : rendement futur comparé à la médiane"),
    "alpha": ("alpha", [], "Cible ajustée du bêta (alpha de Jensen)"),
    "alpha_secteur": ("alpha_secteur", [], "Alpha de Jensen comparé au secteur"),
    # Lot 2 : le signal d'alpha_secteur vient-il seulement d'un pari sur les petites valeurs ?
    "alpha_secteur_sans_taille": ("alpha_secteur", ["liquidite"],
                                  "Alpha sectoriel, sans le facteur taille (montants échangés)"),
    # Lot 3 : fondamentaux SEC publiés à chaque date (valeur, rentabilité, investissement, émissions)
    "fondamentaux": ("alpha_secteur", [], "Alpha sectoriel, cours + fondamentaux SEC", True),
    "fondamentaux_seuls": ("alpha_secteur", list(mh.FEATURES),
                           "Alpha sectoriel, fondamentaux SEC uniquement (aucun facteur de cours)", True),
    # Algorithme 3 : ensemble XGBoost prudent + linéaire, cours + comptes, alpha sectoriel
    "ensemble": ("alpha_secteur", [], "Ensemble XGBoost + linéaire, cours + comptes, alpha sectoriel", True, "ensemble"),
}
# Famille distincte : prédire le RISQUE (et non le rendement), jugé sur son gain par
# rapport à la référence naïve (volatilité des 3 derniers mois). C'est une autre question
# de recherche : son seuil est corrigé du nombre d'essais de CETTE famille.
EXPERIENCES_RISQUE = {
    "risque_volatilite": ("volatilite", "IA de risque : volatilité future, comparée à la volatilité passée"),
    "risque_perte_max": ("perte_max", "IA de risque : perte maximale future, comparée à la volatilité passée"),
    # Algorithme 1 : le risque de chute vient souvent des bilans fragiles -> comptes SEC publiés à chaque date
    "risque_perte_max_comptes": ("perte_max", "IA de risque : perte maximale future, avec les comptes des entreprises (SEC)", True),
    "risque_volatilite_comptes": ("volatilite", "IA de risque : volatilité future, avec les comptes des entreprises (SEC)", True),
}
# Famille « portefeuille » : backtest mensuel du portefeuille construit avec la volatilité IA
EXPERIENCES_PORTEFEUILLE = {
    "backtest_volatilite": "Portefeuille rééquilibré chaque mois avec la volatilité IA, comparé à l'historique 3 ans et aux 3 derniers mois",
    # PR #25 : Markowitz sur tout le S&P 500 au lieu des 40 meilleurs au momentum (pari non prouvé)
    "backtest_base_large": "Markowitz sur tout le S&P 500, comparé à l'ancienne base (40 meilleurs au momentum) et à l'indice",
}
# Famille « régime de marché » : probabilité d'une baisse du S&P 500 de plus de 10 % en 6 mois
EXPERIENCES_REGIME = {
    "regime_logistique": ("logistique", "Régime de marché : régression logistique (coefficients lisibles)"),
    "regime_xgboost": ("xgboost", "Régime de marché : XGBoost prudent"),
}
# Algorithme 4 : CNN 1D sur les courbes (famille « rendement », même seuil corrigé)
EXPERIENCES_CNN = {"cnn": "CNN sur les courbes de cours (forme de la dernière année), alpha sectoriel"}
HORIZONS_TEST = ["6m", "1a"]
# Essai de confirmation (METHODE § 4.31) : famille « rendement », un seul passage, jamais dans la liste par défaut
EXPERIENCES_CONFIRMATION = {
    "confirmation_ensemble_midcap": "Ensemble XGBoost + linéaire appliqué tel quel au S&P MidCap 400 (titres jamais membres du S&P 500), 6 mois",
}
HORIZON_CONFIRMATION = "6m"
# § 4.32 : essais comptés dans leur famille mais jamais significatifs pour Holm (résultat contaminé, § 26)
CONTAMINES = {("confirmation_ensemble_midcap", "6m")}
FAMILLE_RENDEMENT = set(EXPERIENCES) | set(EXPERIENCES_CNN) | set(EXPERIENCES_CONFIRMATION)
# Audit des quatre autres modèles (docs/METHODE.md § 4.27) : constats, aucun nouvel essai compté
EXPERIENCES_AUDIT = {
    "audit_rendement": "Modèle de rendement publié (1 mois, 6 mois, 1 an) : anciens membres, placebo, biais par groupe (§ 4.27)",
    "audit_ensemble": "Ensemble XGBoost + linéaire (6 mois, 1 an) : anciens membres, placebo, biais par groupe (§ 4.27)",
    "audit_cnn": "CNN sur les courbes (6 mois) : anciens membres, placebo, biais par groupe (§ 4.27)",
    "audit_regime": "Régime de marché (logistique, XGBoost) : placebo à 12 mois, calibration, AUC sans 2008 (§ 4.27)",
}
# Examen approfondi de l'IA de volatilité (docs/METHODE.md § 4.8), historique depuis 1998 pour inclure 2008.
# Les règles de décision ont été fixées AVANT de lancer ces essais.
EXPERIENCES_EXAMEN = {
    "examen_references": "IA de volatilité contre EWMA, GARCH(1,1) et HAR, perte QLIKE et test de Diebold-Mariano",
    "examen_mcs": "Toutes les méthodes de volatilité jugées ensemble : ensemble des meilleures (MCS à 90 %) et StepM, "
                  "niveau (QLIKE) et ordre des titres (IC) ; constat, alerte si l'hybride en sort deux mois de suite (§ 4.57)",
    "examen_calibration": "Niveau de volatilité prévu contre niveau réel (biais), IA et références",
    "examen_crises": "Gain de l'IA par crise (2008, 2011, 2015, 2018, 2020, 2022), VIX, secteur, taille",
    "examen_placebo": "Cible mélangée, facteur aléatoire, fuite volontaire (le test sait-il voir une fuite ?)",
    "examen_sensibilite": "Gain de l'IA avec chacun des 4 réglages du modèle",
    "examen_midcap": "IA entraînée sur le S&P 500, appliquée telle quelle au S&P MidCap 400",
    "examen_backtest_reel": "Portefeuille avec frais réels, promesse « Je limite le risque », fourchette à 1 an, PBO",
    # PR #27 (docs/METHODE.md § 4.9) : décisions de l'utilisateur après l'examen
    "examen_hybride": "Hybride : ordre des titres par l'IA, niveau par HAR ; publié s'il vaut HAR en niveau et bat la volatilité 3 mois en ordre",
    "examen_ia_contre_har": "L'IA bat-elle HAR sur l'ordre des titres ? Sinon : HAR seul. Backtest hybride contre HAR seul (frais, révision 6 mois)",
    # Essai du 20/11/2026 (docs/METHODE.md § 4.10) : protocole écrit avant l'essai
    "examen_xgb_niveau": "XGBoost sur le NIVEAU de volatilité (cible ln σ − ln σ HAR) contre HAR, QLIKE, placebo, crises",
    # Essai du 20/11/2026 (docs/METHODE.md § 4.11) : protocole écrit avant l'essai
    "examen_echelle_har": "HAR remis à l'échelle (un facteur k appris sur le passé) contre HAR, QLIKE, crises, stabilité",
    # Essai du 20/11/2026 (docs/METHODE.md § 4.13) : protocole écrit avant l'essai
    "examen_multi_horizon": "IA de niveau contre HAR aux horizons 5, 22, 63 et 126 jours (aSPA simplifié, Holm, placebo, équivalence)",
    # Essai du 21/11/2026 (docs/METHODE.md § 4.14) : protocole écrit avant tout code
    "examen_harx": "HAR-X (HAR + VIX × bêta²) contre HAR à 126, 22 et 5 jours ; placebo VIX décalé d'un an ; réplication midcaps",
    # Essai du 22/11/2026 (docs/METHODE.md § 4.15) : protocole écrit avant tout code
    "examen_har_etendu": "HAR étendu : M1 (retards longs, baisses, bêta, secteurs) et M2 (+ VIX, crédit, pente) contre HAR à 126 jours, placebo",
    # Essai du 22/11/2026 (docs/METHODE.md § 4.16) : protocole écrit avant tout code ; re-test mensuel
    "examen_harx_1m": "Confirmation de HAR-X à 1 mois sur le S&P MidCap 400 (titres jamais utilisés), placebo, couverture du mauvais cas",
    # Essai du 22/11/2026 (docs/METHODE.md § 4.17) : données nettoyées, protocole écrit avant tout code ; re-test mensuel
    "examen_harx_1m_v2": "Confirmation de HAR-X à 1 mois sur les midcaps, données nettoyées (cours < 5 $, sauts > 50 %), winsorisation si non informatif",
    # Essai du 23/11/2026 (docs/METHODE.md § 4.19) : protocole écrit avant tout code
    "examen_asymetrie": "Part baissière du risque : persiste-t-elle (22 et 126 j) et prévoit-elle le sens du rendement ? Holm, placebo",
    "examen_marge": "Marge de sécurité apprise sur le passé ; rythmes de révision mensuel, semestriel, annuel avec frais ; fourchette avec l'hybride",
    "examen_audit_biais": "Audit des biais (§ 4.21) : calibration et classement par secteur, taille, bêta, volatilité, année ; alertes fixées à l'avance ; biais du survivant",
    "examen_marge_verif": "Vérification de la marge (§ 4.30) : actuelle, sur les seuls survivants, sans les pics aberrants",
    # Examen du 06/12/2026 (docs/METHODE.md § 4.43) : protocole écrit avant le code
    "examen_change": "Portefeuille américain vu d'euros : la limite de risque en dollars tient-elle en euros ? (A, B, C ; "
                     "règles R1 à R4) ; S&P 500 et crises en dollars et en euros",
    # Examen du 06/12/2026 (docs/METHODE.md § 4.44) : protocole écrit avant le code ; mesure, aucune décision
    "examen_suivi": "Suivi réel depuis la révision : l'écart du portefeuille gardé tel quel à l'attendu vu l'indice tombe-t-il "
                    "dans la zone à 90 % ? (1, 3, 6 mois ; sharpe_max, risque_12, risque_15)",
    # Examen du 06/12/2026 (docs/METHODE.md § 4.45) : protocole écrit avant le code
    # Examen du 07/12/2026 (docs/METHODE.md § 4.52) : protocole et règles écrits avant le code et avant tout résultat
    "examen_detresse": "Filtre de détresse : le portefeuille sans les titres de Z-Score SEC < 1,81 (hors finance) fait-il "
                       "aussi bien que sans filtre ? (R0 à R3, conseil et risque 15 %, depuis 2012)",
    # Examen du 07/12/2026 (docs/METHODE.md § 4.53) : protocole et règles écrits avant le code et avant tout résultat
    "examen_plafond_secteur": "Plafond de 30 % par secteur : le portefeuille plafonné fait-il aussi bien que sans plafond ? "
                              "(R0 à R3, conseil et risque 15 %, depuis 2006 avec les anciens membres)",
    "examen_capm_seul": "Rendement attendu sans la part historique (§ 4.79) : CAPM seul contre 90 % CAPM + 10 % historique, "
                        "frais, révision 6 mois, erreur de suivi face à l'indice ; non-infériorité",
    "examen_etf": "La méthode contre un ETF S&P 500 (§ 4.80) : portefeuille conseillé sur compte-titres (impôts, dividendes) contre "
                  "un ETF dans un PEA et sur un compte-titres, depuis 2006 ; règle d'affichage asymétrique",
    "examen_estimateurs": "Bêtas de Blume et Ledoit-Wolf vers la corrélation constante (§ 4.81) : chacun doit mieux estimer ce qu'il "
                          "remplace (bêta futur, risque réalisé) sans coûter au portefeuille ; non-infériorité",
    "examen_fiscal": "Compte-titres : rentabilité après flat tax (31,4 %) des révisions tous les mois, 6 mois et 12 mois ; "
                     "la révision annuelle fait-elle 0,25 point par an de mieux dans les 4 cas ?",
    "examen_stop_loss": "Stop-loss (§ 4.58) : 6 règles (titre −20/−30 %, 1 et 1,5 σ, portefeuille −15/−20 %) contre le mélange "
                        "référence + liquidités de même perte maximale, sur les deux portefeuilles et les deux moitiés ; "
                        "seuil appris par action vérifié après 2016",
    "examen_seuils_horizon": "Seuils par horizon (§ 4.59) : achats au hasard, temps passé sous le prix d'achat (1, 3, 6 mois, "
                             "1 an ; 3 classes de risque) ; vendre quand le cours tient 10 séances sous le seuil aide-t-il ?",
    "examen_patterns_court_terme": "Patterns à court terme (§ 4.60) : après une chute de 5, 10 ou 15 % en 1, 5 ou 10 séances "
                                   "(propre à l'action ou de marché), rebond ou poursuite sur 5, 10 et 21 séances ? 54 patterns, "
                                   "découverte avant 2016, confirmation après, frais ; reprise moyenne et chance normale",
    "examen_patterns_hausses": "Après une forte hausse (§ 4.61) : poursuite ou repli sur 5, 10 et 21 séances ? 54 patterns "
                               "(hausse de 5, 10 ou 15 % en 1, 5 ou 10 séances), découverte avant 2016, confirmation après, frais",
    "examen_patterns_resultats": "Résultats trimestriels (§ 4.62) : après une réaction d'au moins ±5 ou ±10 % à l'annonce (8-K 2.02 "
                                 "de la SEC), la réaction se prolonge-t-elle sur 5, 21 et 63 séances ? 12 patterns",
    "examen_patterns_figures": "Figures de graphique (§ 4.63) : cassure du plus haut ou du plus bas sur 52 semaines, croisements des "
                               "moyennes 50 et 200 séances ; écart au-delà du marché sur 5, 21 et 63 séances ? 12 patterns",
    "examen_explorateur": "Explorateur des mouvements (§ 4.64) : constats après une chute ou une hausse de 5 à 30 % en 1 jour à "
                          "2 semaines, et exemples vérifiables ; remplit les tables de l'appli, aucun essai",
    "examen_poche_risquee": "Poche risquée (§ 4.66) : base « risque 15 % » + 10 % de Nasdaq-100, de petites capitalisations ou des "
                            "10 actions les plus volatiles, avec et sans risque total constant, depuis 2006 ; constat",
    "examen_apports": "Apports réguliers (§ 4.70) : 200 € tous les 2 mois depuis 2006, sans rien vendre, vers la cible de la "
                      "révision (A) ou une cible recalculée à chaque apport (B) ; B adopté s'il n'est pas pire que A",
    "examen_lignes": "Nombre de lignes (§ 4.72) : au plus 6, 8, 10 ou 12 lignes, 1 € par ordre, apports de 200 € tous les 2 mois "
                     "depuis 2006 ; le plus petit nombre pas pire que 12 devient le réglage par défaut",
    "examen_reproduction": "Contrôle (§ 4.74) : le même backtest lancé deux fois, puis par le chemin n_max_lignes=(12,), dans un "
                           "seul passage ; répartitions, ordre de l'IA et apports comparés",
    "examen_apports_lignes": "Apports sur 2 ou 3 lignes (§ 4.73) : chaque apport de 200 € ne va qu'aux lignes les plus en retard, "
                             "contre toutes les lignes en retard, 1 € par ordre, depuis 2006 ; le plus petit k pas pire est retenu",
    "examen_har_relatif": "HAR relatif au titre (variance rapportée au risque habituel du titre) contre HAR : QLIKE, crises, stabilité, biais, placebo (§ 4.23)",
    "examen_ia_informee": "IA plus informée (+ volatilités 1 jour, 1 semaine, 1 mois, part baissière) contre l'IA actuelle sur l'ordre des titres, placebo (§ 4.24)",
    "examen_har_protege": "HAR relatif protégé en crise (le plus élevé du relatif et de HAR quand v22 > 2 × risque habituel) contre HAR (§ 4.25)",
    "examen_ia_climat": "IA + climat de marché (log VIX, VIX / sa moyenne 1 an) contre l'IA actuelle sur l'ordre des titres, placebo VIX décalé d'un an (§ 4.26)",
    "examen_monte_carlo": "Le Monte Carlo de l'appli dit-il vrai ? Couverture des bandes 5-95 % et 25-75 % à 6 mois, 1 an, 3 ans ; "
                          "versions A (actuelle), B (long historique par blocs), C (volatilité variable) (§ 4.33)",
    "examen_faisceau": "Faisceau de signaux par titre (momentum, tendance, valorisation, rentabilité, calme) : taux de réussite à 6 mois "
                       "et intervalle, état du jour de chaque titre ; constat affiché, jamais utilisé pour choisir (§ 4.38)",
}
DEBUT_EXAMEN = "1998-01-01"

# Laboratoire européen (docs/METHODE.md §§ 4.40, 4.47) : mêmes examens, même code, survivants seulement, indice EXSI.DE, rf 2 %
EXPERIENCES_RISQUE_EU = {
    "risque_volatilite_eu": ("volatilite", "Europe : IA de risque, volatilité future comparée à la volatilité passée (survivants seulement)"),
}
EXPERIENCES_EUROPE = {
    "examen_marge_eu": "Europe : marge de « Je limite le risque » apprise sur le backtest de la zone euro depuis 2011 "
                       "(survivants seulement ; l'appli prend la plus prudente des marges européenne et américaine)",
    "examen_hybride_eu": "Europe : hybride (ordre de l'IA, niveau HAR) contre HAR et la volatilité 3 mois, mêmes règles (survivants seulement)",
    "examen_mcs_eu": "Europe : toutes les méthodes de volatilité jugées ensemble, MCS à 90 % et StepM, mêmes règles (§ 4.57, survivants seulement)",
    "examen_ia_contre_har_eu": "Europe : l'IA bat-elle HAR sur l'ordre des titres ? Backtest hybride contre HAR seul depuis 2011 (survivants seulement)",
    "examen_faisceau_eu": "Europe : faisceau des 3 signaux de cours (momentum, tendance, calme), constat affiché, jamais utilisé pour choisir",
    "examen_plafond_secteur_eu": "Europe : plafond de 30 % par secteur, mêmes règles que les États-Unis, décision propre à "
                                 "l'Europe (depuis 2011, survivants seulement)",
    "examen_pea_rythme_eu": "Europe, PEA (§ 4.75) : 200 € tous les 2 mois, 400 € tous les 4 mois ou 600 € tous les 6 mois, en "
                            "actions entières sur 2 lignes ; depuis 2011, survivants seulement",
    "examen_pea_entieres_eu": "Europe, PEA (§ 4.73) : apports de 200 € en actions entières (règle de l'appli) contre fractions, et "
                           "sur 2 ou 3 lignes seulement ; depuis 2011, survivants seulement",
    **{k: v[1] for k, v in EXPERIENCES_RISQUE_EU.items()},
}
DEBUT_EUROPE = "2005-01-01"              # cours chargés ; l'indice EXSI.DE commence le 2 janvier 2008
DEBUT_BACKTEST_EUROPE = "2011-01-03"     # 3 ans d'estimation complets avec l'indice (§ 4.47)


sur_le_marche = marches.sur_le_marche   # partagé avec publish_europe (§ 4.49, revue § D2)


def _eurusd(debut: str) -> pd.Series:
    """Clôture quotidienne EUR/USD (`EURUSD=X`, Yahoo ; premier cours fin 2003), METHODE § 4.43."""
    v = yf.download(pf.SYMBOLE_CHANGE, start=debut, progress=False, auto_adjust=False)["Close"]
    v = v.iloc[:, 0] if isinstance(v, pd.DataFrame) else v
    v.index = pd.to_datetime(v.index).tz_localize(None)
    return v.dropna()


def _vix(debut: str) -> pd.Series:
    """Clôture quotidienne du VIX (`^VIX`, Yahoo)."""
    v = yf.download("^VIX", start=debut, progress=False, auto_adjust=False)["Close"]
    v = v.iloc[:, 0] if isinstance(v, pd.DataFrame) else v
    v.index = pd.to_datetime(v.index).tz_localize(None)
    return v.dropna()


EMPREINTES_CHARGEES: dict[str, dict] = {}   # § 4.76, règle 4 : jeux de cours chargés pendant ce passage, dans l'ordre


def empreinte_donnees(raw: pd.DataFrame) -> dict:
    """§ 4.76, règle 4 : nombre de titres et de lignes, première et dernière date, empreinte SHA-256 (16 caractères) des cours
    (symbole, date, clôture, clôture ajustée, arrondies à 4 décimales). Deux passages aux empreintes égales ont vu les mêmes cours."""
    import hashlib
    if raw is None or raw.empty:
        return {"n_titres": 0, "n_lignes": 0, "empreinte": None}
    cols = [c for c in ("symbol", "date", "close", "adj_close") if c in raw]
    t = raw[cols].copy()
    t["date"] = pd.to_datetime(t["date"]).dt.strftime("%Y-%m-%d")
    for c in ("close", "adj_close"):
        if c in t:
            t[c] = pd.to_numeric(t[c], errors="coerce").round(4)
    t = t.sort_values(["symbol", "date"]).reset_index(drop=True)
    h = hashlib.sha256(pd.util.hash_pandas_object(t, index=False).values.tobytes()).hexdigest()[:16]
    return {"n_titres": int(t["symbol"].nunique()), "n_lignes": int(len(t)), "premiere_date": t["date"].min(),
            "derniere_date": t["date"].max(), "empreinte": h}


def charger_cours(symboles: list[str], debut: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cours (ajustés des divisions, comme toujours chez Yahoo) + historique des divisions d'actions."""
    frames, divisions = [], []
    for i in range(0, len(symboles), 100):
        lot = symboles[i:i + 100]
        try:
            d = yf.download(lot, start=debut or dp.HISTORIQUE_LONG_DEBUT, progress=False, auto_adjust=False,
                            actions=True, threads=True)
            if d is None or d.empty:
                continue
            if isinstance(d.columns, pd.MultiIndex):
                d = d.stack(level=1, future_stack=True).rename_axis(["date", "symbol"]).reset_index()
            else:
                d = d.reset_index().assign(symbol=lot[0])
            d.columns = [str(c).lower() for c in d.columns]
            d = d.rename(columns={"index": "date"})
            if "stock splits" in d:
                sp = d[d["stock splits"].fillna(0) > 0][["symbol", "date", "stock splits"]]
                divisions.append(sp.rename(columns={"stock splits": "ratio"}))
            d["adj_close"] = d["adj close"] if "adj close" in d else d["close"]   # dividendes compris (§ 4.28)
            frames.append(d.dropna(subset=["close"])[["symbol", "date", "open", "high", "low", "close", "adj_close", "volume"]])
        except Exception as e:
            print(f"[LABO][WARN] Yahoo, lot {lot[:3]}... : {e}")
    raw = pd.concat(frames, ignore_index=True)
    raw["date"] = pd.to_datetime(raw["date"]).dt.tz_localize(None)
    splits = pd.concat(divisions, ignore_index=True) if divisions else pd.DataFrame(columns=["symbol", "date", "ratio"])
    splits["date"] = pd.to_datetime(splits["date"]).dt.tz_localize(None)
    print(f"[LABO] {raw['symbol'].nunique()} titres, {len(splits)} divisions d'actions")
    e = empreinte_donnees(raw)
    EMPREINTES_CHARGEES[f"{e['n_titres']} titres depuis {debut or dp.HISTORIQUE_LONG_DEBUT}"] = e
    return raw, splits


def verdict_labo(ic, t, n_eff, seuil) -> str:
    if ic is not None and ic > 0.03 and (n_eff or 0) >= mh.MIN_PERIODES_SIGNAL and (t or 0) > seuil:
        return "probant"
    return "non probant"


def verdict_risque(gain, n_eff, significatif: bool) -> str:
    """Famille « risque » : gain d'IC > GAIN_MIN, assez de périodes, significatif selon Holm (§ 4.32)."""
    ok = gain is not None and gain > mr.GAIN_MIN and (n_eff or 0) >= mh.MIN_PERIODES_SIGNAL and significatif
    return "probant" if ok else "non probant"


def _attente_rendement(lot, nom, h, description, d, importance=None) -> dict:
    """Essai de la famille « rendement » en attente du jugement de Holm (§ 4.32)."""
    return {
        "cle": (nom, h), "t": d.get("t_stat"), "n_eff": d.get("n_effectif"),
        "ligne": {"lot": lot, "nom": nom, "horizon": h, "description": description, "ic": d.get("ic_moyen"),
                  "t_stat": d.get("t_stat"), "diagnostics": {**d, "importance": importance}},
        # Significatif selon Holm => t > seuil de Holm ; verdict_labo vérifie aussi l'IC et le nombre de périodes
        "juger": lambda hm: verdict_labo(d.get("ic_moyen"), d.get("t_stat"), d.get("n_effectif"), hm["seuil"])
        if hm["significatif"] else "non probant",
    }


BIBLIOTHEQUES = ["numpy", "pandas", "scipy", "scikit-learn", "xgboost", "shap", "yfinance", "torch"]


def versions_bibliotheques() -> dict:
    """Versions de Python et des bibliothèques de calcul : enregistrées avec chaque essai, pour qu'un
    changement de verdict au re-test mensuel puisse être rapproché d'un changement de bibliothèque."""
    from importlib.metadata import PackageNotFoundError, version
    out = {"python": sys.version.split()[0]}
    for b in BIBLIOTHEQUES:
        try:
            out[b] = version(b)
        except PackageNotFoundError:
            out[b] = None
    return out


def _ecrire(cli, ligne: dict):
    """Enregistre un essai dans `experiences`, avec les versions des bibliothèques dans ses diagnostics."""
    diag = ligne.get("diagnostics")
    diag = dict(diag) if isinstance(diag, dict) else ({"valeur": diag} if diag is not None else {})
    diag["versions"] = versions_bibliotheques()
    if EMPREINTES_CHARGEES and "donnees" not in diag:          # § 4.76, règle 4 : les cours chargés pendant ce passage
        diag["donnees"] = dict(EMPREINTES_CHARGEES)
    ligne = _clean({**ligne, "diagnostics": diag})
    return db.avec_relances(lambda: cli.table("experiences").insert(ligne).execute())   # un résultat calculé ne se perd pas


def _inserer(cli, lot: str, nom: str, verdict: str, diag: dict, ic=None, t=None, seuil=None, n_essais=1):
    if nom in EXPERIENCES_EUROPE:
        diag = {**diag, "survivants_seulement": True}        # § 4.40 : chaque résultat européen le dit
    _ecrire(cli, {
        "lot": lot, "nom": nom, "horizon": "6m", "description": EXPERIENCES_EXAMEN.get(nom) or EXPERIENCES_EUROPE[nom],
        "ic": ic, "t_stat": t, "seuil_t_global": seuil, "n_essais": n_essais, "verdict": verdict, "diagnostics": diag,
    })
    print(f"[LABO] {nom} -> {verdict} : {diag if len(str(diag)) < 1500 else str(diag)[:1500] + '…'}")


@dataclass
class Contexte:
    """Données communes aux examens d'un même lot : chargées une fois, partagées par tous les examens."""
    cli: object
    lot: str
    snap: pd.DataFrame
    secteurs: dict
    raw: pd.DataFrame
    compo: pd.DataFrame | None
    data: pd.DataFrame
    ret: pd.DataFrame
    t: pd.DataFrame | None = None      # walk-forward commun (IA et références), calculé si un examen en a besoin
    symboles: list[str] | None = None  # titres actuels + anciens membres du S&P 500 (METHODE § 4.22)
    splits: pd.DataFrame | None = None # divisions d'actions (comptes SEC)
    suffixe: str = ""                  # "_eu" pour le laboratoire européen (kinds de model_runs)
    debut_backtest: str = "2006-01-01"
    rf: float | None = None            # taux sans risque du backtest (None : celui des États-Unis)


def _examen_references(ctx: Contexte, nom: str):
    cli, lot, t = ctx.cli, ctx.lot, ctx.t
    c = ex.comparer_references(t)
    b = c["meilleure_reference"]
    # Le verdict ne commande rien : le niveau publié vient de HAR par la règle de l'hybride (§ 4.9) ; GARCH et HAR ne se
    # distinguent pas (MCS, METHODE § 58.3). Ancien libellé « bascule sur … » (UX § 55).
    v = "l'IA reste" if c["ia_reste"] else f"l'IA ne bat pas {b.upper()} (meilleure référence en moyenne)"
    c["debut_test"] = str(pd.Timestamp(t["date"].min()).date())
    c["garch_ab"] = sorted(t["garch_ab"].unique().tolist())
    _inserer(cli, lot, nom, v, c, ic=c["ic"]["ia"], t=-c["dm"][b]["t"], seuil=c["seuil"], n_essais=3)


def _examen_calibration(ctx: Contexte, nom: str):
    cli, lot, t = ctx.cli, ctx.lot, ctx.t
    c = {k: ex.calibration(t, col) for k, col in
         [("ia", "lvl_ia"), ("vol_3m", "lvl_vol_3m"), ("ewma", "lvl_ewma"), ("garch", "lvl_garch"), ("har", "lvl_har")]
         if t[col].notna().any()}
    b = c["ia"]["biais_median"]
    v = "calibrée" if abs(b) <= 0.10 else ("surestime" if b > 0 else "sous-estime") + f" de {abs(b):.0%}"
    _inserer(cli, lot, nom, v, c, ic=b)


def _examen_crises(ctx: Contexte, nom: str):
    cli, lot, t = ctx.cli, ctx.lot, ctx.t
    vix = None
    try:
        vix = mreg.telecharger(DEBUT_EXAMEN)["vix"]
    except Exception as e:
        print(f"[LABO][WARN] VIX indisponible : {e}")
    c = ex.par_periode(t, vix)
    gagnees = sum(1 for r in c["crises"].values() if r["gain_qlike"] > 0)
    v = f"IA meilleure dans {gagnees}/{len(c['crises'])} crises"
    _inserer(cli, lot, nom, v, c, ic=gagnees / max(1, len(c["crises"])))


def _examen_placebo(ctx: Contexte, nom: str):
    cli, lot, data, ret = ctx.cli, ctx.lot, ctx.data, ctx.ret
    c = ex.placebo(data, ret)        # 10 tirages : règle 4 de la PR #27, |moyenne| < 2 %
    ok = abs(c["ic_cible_melangee"] or 0) < 0.02 and (c["ic_fuite_volontaire"] or 0) > 0.5
    _inserer(cli, lot, nom, "réussi" if ok else "ÉCHEC : chercher une fuite", c, ic=c["ic_cible_melangee"])


def _examen_sensibilite(ctx: Contexte, nom: str):
    cli, lot, data, ret = ctx.cli, ctx.lot, ctx.data, ctx.ret
    c = ex.sensibilite(data, ret)
    ok = all(r["gain"] > 0 for r in c.values())
    _inserer(cli, lot, nom, "réussi (gain positif partout)" if ok else "fragile", c,
             ic=min(r["gain"] for r in c.values()) if c else None)


def _examen_midcap(ctx: Contexte, nom: str):
    cli, lot, data = ctx.cli, ctx.lot, ctx.data
    m = universe.get_sp400_tickers()
    raw_m, _ = charger_cours(sorted(set(m["symbol"]) | {mh.indice()}), debut=DEBUT_EXAMEN)
    data_m, _ = ex.preparer(raw_m, m["symbol"].tolist(), None)
    c = ex.autre_marche(data, data_m)
    _inserer(cli, lot, nom, "même résultat" if c["gain"] > 0 else "ne se généralise pas", c,
             ic=c["gain"], t=c["t"])


def _examen_hybride(ctx: Contexte, nom: str):
    cli, lot, t = ctx.cli, ctx.lot, ctx.t
    c = ex.comparer_hybride(t)
    c["debut_test"] = str(pd.Timestamp(t["date"].min()).date())
    v = "publié" if c["publie"] else "HAR seul"
    _inserer(cli, lot, nom, v, c, ic=c["ic"]["hybride"], t=c["t_ic"], seuil=c["seuil"], n_essais=4)


def _examen_ia_contre_har(ctx: Contexte, nom: str):
    cli, lot, raw, compo, secteurs, t = ctx.cli, ctx.lot, ctx.raw, ctx.compo, ctx.secteurs, ctx.t
    c = ex.ia_contre_har(t)
    tous = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(raw, ctx.symboles, compo, debut=ctx.debut_backtest, base="sp500",
                      variantes=["hybride", "har"], secteurs=secteurs, portefeuilles=tous, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(raw)   # rentabilités réalisées, dividendes compris (§ 4.28)
    c["backtest"] = {f"{pf_}_{v}": bt.backtest_reel(res, px, pf_, v, revision_mois=6)
                     for pf_ in tous for v in ["hybride", "har"]}
    v = "l'IA reste (hybride)" if c["ia_reste"] else "HAR seul"
    _inserer(cli, lot, nom, v, c, ic=c["gain"], t=c["t"], seuil=c["seuil"], n_essais=5)


def _examen_mcs(ctx: Contexte, nom: str):
    """§ 4.57 : MCS et StepM sur le walk-forward du mois ; l'alerte compare au re-test précédent du même marché."""
    c = ex.controle_ensemble(ctx.t)
    c["debut_test"] = str(pd.Timestamp(ctx.t["date"].min()).date())
    precedent = _dernier(ctx.cli, nom)
    v = ex.verdict_ensemble(c, precedent["verdict"] if precedent else None)
    o = c.get("ordre", {})
    _inserer(ctx.cli, ctx.lot, nom, v, c, ic=o.get("mcs", {}).get("p", {}).get("hybride"),
             t=o.get("stepm", {}).get("t", {}).get("har"))


def _examen_xgb_niveau(ctx: Contexte, nom: str):
    cli, lot, data = ctx.cli, ctx.lot, ctx.data
    tb = ex.walk_forward_niveau(data, "B")
    ta = ex.walk_forward_niveau(data, "A")
    tp = ex.walk_forward_niveau(data, "B", melange=True)
    c = ex.comparer_niveau(tb, ta, tp)
    c["debut_test"] = str(pd.Timestamp(tb["date"].min()).date())
    v = ("candidate (règles 1, 2 et 3 réunies)" if c["candidate"]
         else "non candidate : " + ", ".join(k for k, ok in c["regles"].items() if not ok))
    _inserer(cli, lot, nom, v, c, ic=c["ic"]["xgb"], t=c["B"]["t"], seuil=c["B"]["seuil"], n_essais=7)


def _examen_echelle_har(ctx: Contexte, nom: str):
    cli, lot, data = ctx.cli, ctx.lot, ctx.data
    te = ex.walk_forward_echelle(data)
    c = ex.comparer_echelle(te)
    c["debut_test"] = str(pd.Timestamp(te["date"].min()).date())
    v = ("candidat (règles 1, 2 et 3 réunies)" if c["candidate"]
         else "non candidat : " + ", ".join(k for k, ok in c["regles"].items() if not ok))
    _inserer(cli, lot, nom, v, c, ic=c["ecart"], t=c["t"], seuil=c["seuil"], n_essais=8)


def _examen_multi_horizon(ctx: Contexte, nom: str):
    cli, lot, data, raw, compo, secteurs = ctx.cli, ctx.lot, ctx.data, ctx.raw, ctx.compo, ctx.secteurs
    par_h, plc = {}, {}
    for hh in ex.HORIZONS_MULTI:
        d_h = data if hh == ex.H else ex.preparer(raw, ctx.symboles, compo, secteurs, h=hh, couverture_min=ex.COUVERTURE_MIN)[0]
        par_h[hh] = ex.walk_forward_niveau(d_h, "B", h=hh)
        plc[hh] = ex.walk_forward_niveau(d_h, "B", h=hh, melange=True)
        print(f"[LABO] multi-horizon : h = {hh} j terminé")
    c = ex.comparer_multi(par_h, plc)
    r = c["regles"]
    v = ("piste" if r["1_piste"] else "fuite probable" if r["2_fuite_probable"] else "B pire que HAR" if r["3_B_pire"]
         else "équivalence démontrée" if (r["4_equivalence"] and c["peut_conclure_equivalence"]) else "sans pouvoir de conclure")
    _inserer(cli, lot, nom, v, c, ic=c["aspa"]["ecart"], t=c["aspa"]["t"], seuil=2.0, n_essais=1)


def _examen_harx(ctx: Contexte, nom: str):
    cli, lot, data, raw, compo, secteurs = ctx.cli, ctx.lot, ctx.data, ctx.raw, ctx.compo, ctx.secteurs
    vix = _vix(DEBUT_EXAMEN)
    beta = ex.beta_depuis_cours(raw, ctx.symboles)
    par_h, plc = {}, {}
    for hh in ex.HORIZONS_HARX:
        d_h = data if hh == ex.H else ex.preparer(raw, ctx.symboles, compo, secteurs, h=hh, couverture_min=ex.COUVERTURE_MIN)[0]
        par_h[hh] = ex.walk_forward_harx(ex.ajouter_x_vix(d_h, beta, vix), h=hh)
        plc[hh] = ex.walk_forward_harx(ex.ajouter_x_vix(d_h, beta, vix, decalage=ex.DECALAGE_PLACEBO_VIX), h=hh)
        print(f"[LABO] HAR-X : h = {hh} j terminé")
    c = ex.comparer_harx(par_h, plc)
    c["debut_test"] = str(pd.Timestamp(par_h[ex.H]["date"].min()).date())
    rep = None
    if c["regles"].get(ex.H, {}).get("2abc"):      # règle 2 (d), calculée seulement si (a) à (c) tiennent
        m = universe.get_sp400_tickers()
        raw_m, _ = charger_cours(sorted(set(m["symbol"]) | {mh.indice()}), debut=DEBUT_EXAMEN)
        data_m, _ = ex.preparer(raw_m, m["symbol"].tolist(), None)
        beta_m = ex.beta_depuis_cours(raw_m, m["symbol"].tolist())
        rep = ex.replication_harx(ex.walk_forward_harx(ex.ajouter_x_vix(data_m, beta_m, vix)))
        c["replication_midcap"] = rep
    r = c["horizons"][ex.H]["dm"]
    _inserer(cli, lot, nom, ex.verdict_harx(c, rep), c, ic=r.get("ecart"), t=r.get("t"), seuil=2.0,
             n_essais=ex.N_ESSAIS_HARX)


def _examen_har_etendu(ctx: Contexte, nom: str):
    cli, lot, data, raw = ctx.cli, ctx.lot, ctx.data, ctx.raw
    from thesee import fred
    vix = _vix(DEBUT_EXAMEN)
    macro = pd.DataFrame({k: fred._fetch_fred_serie(sid, start_date=DEBUT_EXAMEN).set_index("date")["valeur"]
                          for k, sid in mreg.SERIES_FRED.items()})
    macro.index = pd.to_datetime(macro.index)
    tables = ex.variables_cours(raw, ctx.symboles)
    d, modeles = ex.modeles_etendus(ex.ajouter_etendu(data, tables, vix, macro))
    d_plc, _ = ex.modeles_etendus(ex.ajouter_etendu(data, tables, vix, macro, decalage=ex.DECALAGE_PLACEBO_VIX))
    te, tp = ex.walk_forward_lineaire(d, modeles), ex.walk_forward_lineaire(d_plc, modeles)
    c = ex.comparer_etendu(te, tp)
    c["debut_test"] = str(pd.Timestamp(te["date"].min()).date())
    c["variables"] = modeles
    rep = None
    if c["regles"]["2abcd"] and c["regles"]["3_placebo_ne_bat_pas_m1"]:     # règle 2 (e), conditionnelle
        m = universe.get_sp400_tickers()
        raw_m, _ = charger_cours(sorted(set(m["symbol"]) | {mh.indice()}), debut=DEBUT_EXAMEN)
        data_m, _ = ex.preparer(raw_m, m["symbol"].tolist(), None)
        dm_, mod_m = ex.modeles_etendus(ex.ajouter_etendu(data_m, ex.variables_cours(raw_m, m["symbol"].tolist()), vix, macro))
        rep = ex.replication_etendu(ex.walk_forward_lineaire(dm_, mod_m))
        c["replication_midcap"] = rep
    r = c["m2_contre_har"]
    _inserer(cli, lot, nom, ex.verdict_etendu(c, rep), c, ic=r.get("ecart"), t=r.get("t"), seuil=2.0,
             n_essais=ex.N_ESSAIS_ETENDU)


def _examen_harx_1m(ctx: Contexte, nom: str):
    cli, lot, raw, compo, secteurs = ctx.cli, ctx.lot, ctx.raw, ctx.compo, ctx.secteurs
    vix = _vix(DEBUT_EXAMEN)
    m = universe.get_sp400_tickers()
    raw_m, _ = charger_cours(sorted(set(m["symbol"]) | {mh.indice()}), debut=DEBUT_EXAMEN)
    c_mid = ex.essai_harx_1m(raw_m, m["symbol"].tolist(), vix)
    c_sp = ex.essai_harx_1m(raw, ctx.symboles, vix, compo, secteurs)
    v, cond = ex.verdict_harx_1m(c_mid)
    diag = {"midcaps": c_mid, "sp500_reproduction": c_sp, "conditions": cond,
            "decision": "confirme" if v == "confirmé" else "non_confirme",
            "avertissement_couverture": c_mid["couverture"]["harx"]["avertissement"]}
    r = c_mid["horizons"][ex.H_MOIS]["dm"]
    _inserer(cli, lot, nom, v, diag, ic=r.get("ecart"), t=r.get("t"), seuil=2.0, n_essais=ex.N_ESSAIS_HARX_1M)


def _examen_harx_1m_v2(ctx: Contexte, nom: str):
    cli, lot, raw, compo, secteurs = ctx.cli, ctx.lot, ctx.raw, ctx.compo, ctx.secteurs
    vix = _vix(DEBUT_EXAMEN)
    m = universe.get_sp400_tickers()
    raw_m, _ = charger_cours(sorted(set(m["symbol"]) | {mh.indice()}), debut=DEBUT_EXAMEN)
    c_mid = ex.essai_harx_1m(raw_m, m["symbol"].tolist(), vix, nettoyage=True)
    c_sp = ex.essai_harx_1m(raw, ctx.symboles, vix, compo, secteurs, nettoyage=True,
                            winsor=c_mid["etape"] == 2)      # même étape que les midcaps (§ 4.17)
    v, cond = ex.verdict_harx_1m(c_mid)
    diag = {"midcaps": c_mid, "sp500_reproduction": c_sp, "conditions": cond, "etape": c_mid["etape"],
            "decision": "confirme" if v == "confirmé" else "non_confirme",
            "avertissement_couverture": c_mid["couverture"]["harx"]["avertissement"]}
    r = c_mid["horizons"][ex.H_MOIS]["dm"]
    _inserer(cli, lot, nom, v, diag, ic=r.get("ecart"), t=r.get("t"), seuil=2.0, n_essais=ex.N_ESSAIS_HARX_1M_V2)


def _examen_asymetrie(ctx: Contexte, nom: str):
    cli, lot, data, raw = ctx.cli, ctx.lot, ctx.data, ctx.raw
    c = ex.essai_asymetrie(data, raw)
    pl = ex.essai_asymetrie(data, raw, melange=True)
    v, propre = ex.verdict_asymetrie(c, pl)
    c["placebo"] = {k: {"ic": x.get("ecart"), "t": x.get("t")} for k, x in pl["tests"].items()}
    c["placebo_propre"] = propre
    a = c["tests"]["A_persistance_126"]
    _inserer(cli, lot, nom, v, c, ic=a.get("ecart"), t=a.get("t"), seuil=2.0, n_essais=ex.N_ESSAIS_ASYM)


def _examen_monte_carlo(ctx: Contexte, nom: str):
    """§ 4.33 : couverture des bandes du Monte Carlo sur le backtest (source hybride), et règle d'adoption."""
    portefeuilles = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles=portefeuilles, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)   # rentabilités réalisées, dividendes compris (§ 4.28)
    c = {"portefeuilles": {p: mcv.verifier(res, px, p) for p in portefeuilles}}
    cov = {}
    for v in mcv.VERSIONS:
        vals = [c["portefeuilles"][p]["versions"][v]["1a"].get("couverture_90") for p in portefeuilles]
        vals = [x for x in vals if x is not None]
        cov[v] = sum(vals) / len(vals) if vals else None
    c["couverture_90_1a"] = cov
    c["decision"] = mcv.decision(cov)
    d = c["decision"]
    _inserer(ctx.cli, ctx.lot, nom, f"{d['adoptee']} : {d['raison']}", c, ic=cov.get("A_actuelle"), n_essais=0)
    print(f"[LABO] examen_monte_carlo : couverture 90 % à 1 an {cov} -> {d}")


def _examen_faisceau(ctx: Contexte, nom: str):
    """§ 4.38 : faisceau de signaux mesuré depuis 2006 et état du jour de chaque titre actuel, publiés pour la fiche titre.
    Europe (§ 4.47) : les 3 signaux de cours seulement (pas de comptes SEC), kind « faisceau_signaux_eu »."""
    actuels = ctx.snap["symbol"].tolist()
    europe = bool(ctx.suffixe)
    faits = None
    if not europe:
        try:
            faits = fsec.telecharger([s for s in ctx.symboles if s != mh.indice()])
        except Exception as e:
            print(f"[LABO][WARN] SEC indisponible pour le faisceau (valorisation et rentabilité neutres) : {e}")
    noms = fa.SIGNAUX_COURS if europe else None
    data, auj = fa.preparer(ctx.raw, ctx.symboles, ctx.compo, ctx.secteurs, faits, ctx.splits, actuels, ex.COUVERTURE_MIN)
    data = data[data["date"] >= pd.Timestamp("2006-01-01")]
    stats = fa.mesurer(data, noms)
    etats = fa.etats_du_jour(auj, noms)
    n_dif = sum(1 for v in stats.values() if (v.get("favorable") or {}).get("different_du_hasard"))
    diag = {"signaux": stats, "ordre": list(noms or fa.SIGNAUX), "depuis": str(pd.Timestamp(data["date"].min()).date()),
            "date": str(pd.Timestamp(auj["date"].max()).date()) if len(auj) else None, "sec": faits is not None, "n_titres": len(etats),
            "survivants_seulement": europe}
    ctx.cli.table("model_runs").upsert(_clean({
        "kind": "faisceau_signaux" + ctx.suffixe, "trained_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "verdict": f"{n_dif} signal(aux) sur {len(stats)} différent(s) du hasard", "diagnostics": {**diag, "etats": etats},
    }), on_conflict="kind").execute()
    _inserer(ctx.cli, ctx.lot, nom, f"{n_dif} signal(aux) sur {len(stats)} différent(s) du hasard", diag, n_essais=0)
    for k, v in stats.items():
        f = v.get("favorable") or {}
        print(f"[LABO] faisceau {k} : favorable {f.get('taux', float('nan')):.3f} [{f.get('ic_bas', float('nan')):.3f}-"
              f"{f.get('ic_haut', float('nan')):.3f}] sur {f.get('n_eff')} périodes indépendantes")


def calculer_marges(raw: pd.DataFrame, symboles, compo, secteurs, debut: str = "2006-01-01",
                    rf: float | None = None) -> tuple[dict, bool]:
    """Marges de « Je limite le risque » apprises sur le backtest (§ 7.4) : (diagnostics, règle 3 tenue)."""
    tous = {**bt.PORTEFEUILLES, **bt.PORTEFEUILLES_RISQUE}
    res = bt.backtest(raw, symboles, compo, debut=debut, base="sp500",
                      variantes=["hist_3a", "hybride"], secteurs=secteurs, portefeuilles=tous,
                      garder_poids=True, garder_frontieres=True, rf=rf)
    px = mh.cours_ajustes(raw)   # rentabilités réalisées, dividendes compris (§ 4.28)
    c = {"marges": {}, "rythmes": {}, "couverture": {}, "marges_par_source": {}}
    for lim in [0.10, 0.12, 0.15, 0.18]:
        c["marges"][f"{int(lim * 100)}"] = bt.marge_walk_forward(res, px, lim, "hybride", revision_mois=6)
    # Correction du 23/11/2026 (METHODE § 7.4) : chaque source et une grille de limites de 8 à 35 %
    for var in ["hist_3a", "hybride"]:
        c["marges_par_source"][var] = {f"{int(round(lim * 100))}": bt.marge_walk_forward(res, px, lim, var, revision_mois=6)
                                       for lim in bt.LIMITES_MARGE}
    for rythme in [1, 6, 12]:
        for nom_pf in ["sharpe_max", "risque_15"]:
            c["rythmes"][f"{nom_pf}_{rythme}m"] = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=rythme)
    c["couverture"] = {var: bt.couverture_fourchette(res, px, "sharpe_max", var) for var in ["hist_3a", "hybride"]}
    # Courbes publiées dans l'appli (METHODE § 4.36) : portefeuilles révisés tous les 6 mois, frais compris, et l'indice sur la même période
    c["courbes"] = {}
    for nom_pf in ["risque_15", "sharpe_max"]:
        r = c["rythmes"].get(f"{nom_pf}_6m") or {}
        if r.get("courbe"):
            c["courbes"][nom_pf] = {k: r.get(k) for k in ("courbe", "perte_max", "rendement_net", "volatilite", "debut", "fin")}
    ref = c["courbes"].get("sharpe_max") or c["courbes"].get("risque_15")
    if ref:
        c["courbes"]["indice"] = bt.courbe_indice(px, ref["debut"], ref["fin"], mh.indice())
    # Règle 5 : loi de Student à 5 degrés (90 % des scénarios dans ±2,015 σ), revérifiée
    c["couverture"]["hybride_student5"] = bt.couverture_fourchette(res, px, "sharpe_max", "hybride", z=2.015)
    c["debut"] = str(pd.Timestamp(res["date"].min()).date())
    parts = [m["part_respectee_avec_marge"] for m in c["marges"].values() if m["part_respectee_avec_marge"] is not None]
    c["_parts"] = parts
    return c, bool(parts) and min(parts) >= 0.70                 # règle 3 : au moins 70 % des semestres


def _examen_marge(ctx: Contexte, nom: str):
    cli, lot = ctx.cli, ctx.lot
    c, ok = calculer_marges(ctx.raw, ctx.symboles, ctx.compo, ctx.secteurs, ctx.debut_backtest, ctx.rf)
    parts = c.pop("_parts")
    m15 = c["marges"]["15"]
    # Publication de la marge pour l'appli (lue dans model_runs, kind « marge_risque », « marge_risque_eu » en Europe)
    cli.table("model_runs").upsert(_clean({
        "kind": "marge_risque" + ctx.suffixe, "trained_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "verdict": "respectée" if ok else "insuffisante",
        "diagnostics": {"marge": m15["marge_actuelle"], "marges": c["marges"], "marges_par_source": c["marges_par_source"],
                        "part_respectee": m15["part_respectee_avec_marge"], "depuis": c["debut"],
                        "courbes": c.get("courbes"),    # « Ce qu'aurait donné la méthode » (METHODE § 4.36)
                        "survivants_seulement": bool(ctx.suffixe)},
    }), on_conflict="kind").execute()
    v = (f"limite tenue {min(parts):.0%} des semestres au moins" if parts else "non calculable")
    _inserer(cli, lot, nom, v, c, ic=m15["marge_actuelle"])


ECART_MARGE_NETTOYEE = 0.05     # § 4.30 : au-delà, les erreurs de cours pèsent sur la marge


def resume_marge(c: dict) -> dict:
    """Résumé d'un calcul de marge pour la comparaison du § 4.30."""
    mps = c.get("marges_par_source", {})
    out = {src: {lim: {"marge": (mps.get(src, {}).get(lim) or {}).get("marge_actuelle"),
                       "part": (mps.get(src, {}).get(lim) or {}).get("part_respectee_avec_marge")} for lim in ("10", "15", "20")}
           for src in ("hist_3a", "hybride")}
    for nom_pf in ("risque_15", "sharpe_max"):
        r = c.get("rythmes", {}).get(f"{nom_pf}_6m") or {}
        out[nom_pf] = {"volatilite": r.get("volatilite"), "rendement_net": r.get("rendement_net")}
    return out


def decision_marge(actuel: dict, nettoye: dict) -> dict:
    """Règle du § 4.30 sur la marge IA + HAR à 15 %."""
    a, n = actuel["hybride"]["15"]["marge"], nettoye["hybride"]["15"]["marge"]
    ecart = (n - a) if a is not None and n is not None else None
    return {"marge_actuelle": a, "marge_nettoyee": n, "ecart": ecart,
            "nettoyage_adopte": bool(ecart is not None and ecart > ECART_MARGE_NETTOYEE)}


def _examen_marge_verif(ctx: Contexte, nom: str):
    """Vérification du § 4.30 : marge actuelle, sur les seuls survivants, et sans les pics aberrants. N'écrit pas la marge publiée."""
    actuels = sorted(set(ctx.snap["symbol"]) | {mh.indice()})
    calculs = {}
    calculs["actuel"] = resume_marge(calculer_marges(ctx.raw, ctx.symboles, ctx.compo, ctx.secteurs)[0])
    raw_s = ctx.raw[ctx.raw["symbol"].isin(actuels)]
    calculs["survivants"] = resume_marge(calculer_marges(raw_s, [s for s in actuels if s != mh.indice()], ctx.compo, ctx.secteurs)[0])
    raw_n, pics = ex.nettoyer_pics(ctx.raw)
    calculs["nettoye"] = resume_marge(calculer_marges(raw_n, ctx.symboles, ctx.compo, ctx.secteurs)[0])
    d = decision_marge(calculs["actuel"], calculs["nettoye"])
    anciens = set(ctx.symboles) - set(actuels)
    c = {**calculs, "decision": d, "n_pics": len(pics), "n_titres_pics": len({p["symbol"] for p in pics}),
         "pics_anciens_membres": sum(p["symbol"] in anciens for p in pics), "pics": pics[:60]}
    v = ("nettoyage adopté : les erreurs de cours pesaient" if d["nettoyage_adopte"]
         else "baisse réelle : la marge publiée reste")
    _inserer(ctx.cli, ctx.lot, nom, v, c, ic=d["ecart"], n_essais=0)


VARIANTES_CHANGE = {          # (prévision, apprentissage de la marge, évaluation) — METHODE § 4.43
    "reference": ("usd", "usd", "usd"),
    "A": ("usd", "usd", "eur"),
    "B": ("usd", "eur", "eur"),
    "C": ("eur", "eur", "eur"),
}
SEUIL_CHANGE = 0.70           # règle 3 de la marge (§ 7.4) : au moins 70 % des semestres


def decision_change(parts: dict, seuil: float = SEUIL_CHANGE) -> dict:
    """Règles R1 à R4 du § 4.43. parts[source][limite][variante] = part des semestres où le risque réel en euros
    reste sous la limite. « C au moins aussi bien que B » : moyenne des parts sur les 6 cas (3 limites × 2 sources)."""
    cas = [(src, lim) for src in parts for lim in parts[src]]

    def tient(k):
        return bool(cas) and all((parts[src][lim].get(k) or 0.0) >= seuil for src, lim in cas)

    def moyenne(k):
        return float(np.mean([parts[src][lim].get(k) or 0.0 for src, lim in cas])) if cas else 0.0
    moy = {k: moyenne(k) for k in ("A", "B", "C")}
    if tient("A"):
        return {"regle": "R1", "texte": "la limite en dollars protège aussi en euros : le calcul ne change pas", "moyennes": moy}
    if tient("C") and moy["C"] >= moy["B"]:
        return {"regle": "R2", "texte": "la limite passe en euros (prévision et marge en euros)", "moyennes": moy}
    if tient("B"):
        return {"regle": "R3", "texte": "marge apprise en euros, sur la prévision en dollars", "moyennes": moy}
    return {"regle": "R4", "texte": "aucune variante ne tient : rien ne change, constat écrit", "moyennes": moy}


def constats_change(raw: pd.DataFrame, v: pd.Series, debut: str = "2006-01-01") -> dict:
    """Constats du § 4.43 (ne décident de rien) : S&P 500 en dollars et en euros, corrélation avec le dollar, crises."""
    px = mh.cours_ajustes(raw, [mh.indice()])[mh.indice()].dropna()
    px = px[px.index >= pd.Timestamp(debut)]
    vv = pf.aligner_change(v, px.index)
    r_usd, f = px.pct_change(), vv.pct_change()
    r_eur = (px * vv).pct_change()
    hebdo = pd.DataFrame({"r": px, "v": vv}).resample("W-FRI").last().pct_change()
    ch = pf.chocs_historiques(raw[raw["symbol"] == mh.indice()], [mh.indice()], indice=mh.indice()) or {"crises": []}
    fx = pf.change_crises(ch, v)
    crises = [{"nom": c["nom"], "debut": c["debut"], "fin": c["fin"], "usd": c["marche"],
               "dollar_en_euros": x, "eur": (1 + c["marche"]) * (1 + x) - 1 if x is not None else None}
              for c, x in zip(ch["crises"], fx)]
    return {"depuis": str(px.index[0].date()),
            "vol_usd": float(r_usd.std() * np.sqrt(252)), "vol_eur": float(r_eur.std() * np.sqrt(252)),
            "vol_change": float(f.std() * np.sqrt(252)),
            "correlation_quotidienne": float(r_usd.corr(f)), "correlation_hebdomadaire": float(hebdo["r"].corr(hebdo["v"])),
            "crises": crises}


def _examen_change(ctx: Contexte, nom: str):
    """METHODE § 4.43 : la limite de « Je limite le risque » (prévue et apprise en dollars) tient-elle quand le risque réel
    est mesuré en euros ? Même backtest que la marge (§ 7.4). N'écrit aucune marge publiée."""
    tous = {**bt.PORTEFEUILLES, **bt.PORTEFEUILLES_RISQUE}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500",
                      variantes=["hist_3a", "hybride"], secteurs=ctx.secteurs, portefeuilles=tous,
                      garder_poids=True, garder_frontieres=True)
    px = mh.cours_ajustes(ctx.raw)
    v = pf.dollar_en_euros(_eurusd("2003-01-01"))
    va = pf.aligner_change(v, px.index)
    detail, parts = {}, {}
    for src in ("hist_3a", "hybride"):
        detail[src], parts[src] = {}, {}
        for lim in (10, 15, 20):
            detail[src][str(lim)] = {k: bt.marge_change(res, px, va, lim / 100, src, prevision=p, apprentissage=a, evaluation=e)
                                     for k, (p, a, e) in VARIANTES_CHANGE.items()}
            parts[src][str(lim)] = {k: r["part_respectee_avec_marge"] for k, r in detail[src][str(lim)].items()}
    d = decision_change(parts)
    c = {"decision": d, "parts": parts, "detail": detail, "constats": constats_change(ctx.raw, v),
         "debut": str(pd.Timestamp(res["date"].min()).date())}
    print(f"[LABO] {nom} : {d['regle']} — {d['texte']} ; moyennes {d['moyennes']}")
    _inserer(ctx.cli, ctx.lot, nom, f"{d['regle']} : {d['texte']}", c, ic=d["moyennes"].get("A"), n_essais=0)


def _examen_suivi(ctx: Contexte, nom: str):
    """METHODE § 4.44 : la zone habituelle du suivi réel (attendu ± 1,645 σ_propre √t) contient-elle 90 % des écarts réels ?
    Mesure seulement : l'appli affiche la part obtenue. Aucun essai compté."""
    pfs = {k: v for k, v in {**bt.PORTEFEUILLES, **bt.PORTEFEUILLES_RISQUE}.items() if k in bt.PORTEFEUILLES_SUIVI}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True)
    c = bt.couverture_suivi(res, mh.cours_ajustes(ctx.raw))
    c["debut"] = str(pd.Timestamp(res["date"].min()).date())
    m = c["moyennes"]
    texte = " / ".join("—" if m.get(str(h)) is None else f"{m[str(h)]:.0%}" for h in bt.HORIZONS_SUIVI)
    _inserer(ctx.cli, ctx.lot, nom, f"zone tenue {texte} à 1, 3 et 6 mois (attendu 90 %)", c, ic=m.get("63"), n_essais=0)


TAUX_FLAT_TAX = 0.314          # 12,8 % d'impôt + 18,6 % de prélèvements sociaux (2026), METHODE § 4.45
GAIN_ANNUEL_FISCAL = 0.0025    # 0,25 point par an


def decision_fiscale(cas: dict) -> dict:
    """Règle du § 4.45 : la révision annuelle fait-elle au moins 0,25 point par an de mieux après impôt que la semestrielle
    dans les 4 cas (2 sources × 2 portefeuilles) ?"""
    ecarts = {}
    for k, v in cas.items():
        a, b = (v.get("12") or {}).get("rendement_apres_impot"), (v.get("6") or {}).get("rendement_apres_impot")
        ecarts[k] = a - b if a is not None and b is not None else None
    connus = [e for e in ecarts.values() if e is not None]
    annuel = len(connus) == len(cas) == 4 and all(e >= GAIN_ANNUEL_FISCAL for e in connus)
    return {"annuel_conseille": annuel, "ecarts_12_moins_6": ecarts,
            "ecart_moyen": float(np.mean(connus)) if connus else None,
            "texte": ("révision annuelle conseillée pour le compte-titres" if annuel
                      else "pas d'écart suffisant dans les 4 cas : seul le coût mesuré est donné")}


def _examen_fiscal(ctx: Contexte, nom: str):
    """METHODE § 4.45 : le compte-titres rejoué avec la flat tax, révision tous les mois, 6 mois, 12 mois. Aucun essai compté."""
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hist_3a", "hybride"],
                      secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)
    cas = {}
    for src in ("hist_3a", "hybride"):
        for nom_pf in pfs:
            cas[f"{src}_{nom_pf}"] = {}
            for m in (1, 6, 12):
                avant = bt.backtest_reel(res, px, nom_pf, src, revision_mois=m)
                apres = bt.backtest_reel(res, px, nom_pf, src, revision_mois=m, impot=TAUX_FLAT_TAX)
                net, ai = avant.get("rendement_net"), apres.get("rendement_apres_impot")
                cas[f"{src}_{nom_pf}"][str(m)] = {
                    "rendement_net": net, "rendement_apres_impot": ai,
                    "frein_fiscal": net - ai if net is not None and ai is not None else None,
                    "impot_en_route_par_an": apres.get("impot_en_route_par_an"), "impot_final": apres.get("impot_final"),
                    "ordres_par_an": avant.get("ordres_par_an"), "annees": avant.get("annees")}
    d = decision_fiscale(cas)
    c = {"decision": d, "cas": cas, "taux": TAUX_FLAT_TAX, "debut": str(pd.Timestamp(res["date"].min()).date())}
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, ic=d["ecart_moyen"], n_essais=0)


# ------------------------------------------------------------------------------
# § 4.79 : rendement attendu sans la part historique (CAPM seul)
# ------------------------------------------------------------------------------
def suivi_indice(v: pd.Series, px: pd.DataFrame, indice: str) -> dict:
    """Erreur de suivi annualisée (écart-type des écarts quotidiens de rentabilité) et corrélation quotidienne d'une valeur de
    portefeuille `v` avec l'indice (cours ajustés `px`), sur les jours communs."""
    if v is None or not len(v) or indice not in px:
        return {"erreur_suivi": None, "correlation_indice": None}
    r = pd.concat({"p": v.pct_change(), "m": px[indice].pct_change()}, axis=1, join="inner").dropna()
    if len(r) < 20:
        return {"erreur_suivi": None, "correlation_indice": None}
    return {"erreur_suivi": float((r["p"] - r["m"]).std() * np.sqrt(252)), "correlation_indice": float(r["p"].corr(r["m"]))}


def decision_capm_seul(cas: dict, tol: dict | None = None) -> dict:
    """Règle du § 4.79, fixée avant le résultat : H0 (CAPM seul) adopté s'il n'est pas pire que H10 au-delà des tolérances du
    § 4.52 (celles du § 4.53, identiques), pour chaque portefeuille. cas = {portefeuille: {"H10": {...}, "H0": {...}}}."""
    regles = regles_non_inferiorite(cas, "H10", "H0", tol or TOLERANCES_PLAFOND)
    adopte = bool(regles) and all(regles.values())
    echecs = [k for k, v in regles.items() if not v]
    return {"adopte": adopte, "choix": "H0" if adopte else "H10", "regles": regles,
            "texte": ("CAPM seul adopté : la part historique ne rapporte rien de net" if adopte
                      else "part historique gardée (" + ", ".join(echecs) + ")")}


def _examen_capm_seul(ctx: Contexte, nom: str):
    """METHODE § 4.79 : H0 (CAPM seul) contre H10 (en service), banc d'essai du § 4.53. Aucun essai compté."""
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=ctx.debut_backtest, base=["sp500", "sp500_capm_seul"],
                      variantes=["hybride"], secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    indice = mh.indice()
    cas = {}
    for nom_pf in pfs:
        cas[nom_pf] = {}
        for base, cle in (("sp500", "H10"), ("sp500_capm_seul", "H0")):
            r = bt.backtest_reel(res, px, nom_pf, "hybride", base=base, revision_mois=6, garder_serie=True)
            v = r.pop("_valeurs", None)
            cas[nom_pf][cle] = {k: r.get(k) for k in ("rendement_net", "volatilite", "perte_max", "ordres_par_an", "annees",
                                                      "debut", "fin")} | suivi_indice(v, px, indice)
    g = res[(res["base"] == "sp500") & (res["portefeuille"] != "indice")]
    disp = ({"capm": float(g["disp_capm"].mean()), "historique": float(g["disp_hist"].mean())}
            if {"disp_capm", "disp_hist"} <= set(g.columns) and len(g) else {})
    d = decision_capm_seul(cas)
    c = {"decision": d, "cas": cas, "tolerances": TOLERANCES_PLAFOND, "dispersion_rendement_attendu": disp,
         "debut": str(pd.Timestamp(res["date"].min()).date()) if len(res) else None}
    for nom_pf, v in cas.items():
        print(f"[LABO] {nom} {nom_pf} : H10 {v['H10']} ; H0 {v['H0']}")
    print(f"[LABO] {nom} : {d['texte']} ; dispersion {disp}")
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, ic=disp.get("historique"), n_essais=0)


# ------------------------------------------------------------------------------
# § 4.80 : la méthode contre un ETF S&P 500
# ------------------------------------------------------------------------------
ECART_ETF_MIN = 0.006          # seuil d'effet minimal du § 4.76 (3 fois le bruit du § 53)


def decision_etf(cas: dict, seuil: float = ECART_ETF_MIN) -> dict:
    """Règle d'affichage du § 4.80, fixée avant le résultat, sur `sharpe_max` : si A (conseil, compte-titres) ne dépasse pas B
    (ETF dans un PEA) de plus de `seuil` par an après impôts, « l'ETF a fait au moins aussi bien » ; sinon « avantage non prouvé »
    (le biais du survivant flatte A)."""
    c = cas.get("sharpe_max") or {}
    a, b = (c.get("A") or {}).get("rendement_apres_impot"), (c.get("B") or {}).get("rendement_apres_impot")
    if a is None or b is None:
        return {"verdict": "non calculé", "etf_au_moins_aussi_bien": None, "ecart": None, "texte": "non calculé"}
    ecart = a - b
    etf = bool(ecart <= seuil)
    return {"verdict": "etf_au_moins_aussi_bien" if etf else "avantage_non_prouve", "etf_au_moins_aussi_bien": etf,
            "ecart": float(ecart), "seuil": seuil,
            "texte": (f"l'ETF dans un PEA a fait au moins aussi bien (écart {ecart:+.1%}/an)" if etf
                      else f"avantage du portefeuille conseillé non prouvé (écart {ecart:+.1%}/an, biais du survivant)")}


def _examen_etf(ctx: Contexte, nom: str):
    """METHODE § 4.80 : A (conseil sur compte-titres) contre B (ETF dans un PEA) et C (ETF sur compte-titres). Aucun essai compté."""
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hist_3a"],
                      secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    px_prix = ctx.raw.pivot_table(index="date", columns="symbol", values="close").sort_index().reindex(px.index)
    cas = {}
    for nom_pf in pfs:
        a = bt.backtest_reel(res, px, nom_pf, "hist_3a", revision_mois=6, impot=TAUX_FLAT_TAX,
                             impot_dividendes=bt.IMPOT_DIVIDENDES_CTO, px_prix=px_prix)
        a.pop("courbe", None)
        debut, fin = a.get("debut"), a.get("fin")
        if not debut or not fin:
            continue
        b = bt.etf_reel(px, px_prix, mh.indice(), debut, fin, impot_final=bt.PRELEVEMENTS_SOCIAUX)
        c = bt.etf_reel(px, px_prix, mh.indice(), debut, fin, impot_final=TAUX_FLAT_TAX)
        garde = ("rendement_net", "rendement_apres_impot", "volatilite", "perte_max", "ordres_par_an", "annees", "debut", "fin",
                 "impot_en_route_par_an", "impot_dividendes_par_an", "impot_final")
        cas[nom_pf] = {k: {x: v.get(x) for x in garde if x in v} for k, v in (("A", a), ("B", b), ("C", c))}
    d = decision_etf(cas)
    out = {"decision": d, "cas": cas, "hypotheses": {
        "flat_tax": TAUX_FLAT_TAX, "impot_dividendes_compte_titres": bt.IMPOT_DIVIDENDES_CTO,
        "prelevements_sociaux_pea": bt.PRELEVEMENTS_SOCIAUX, "frais_etf": bt.FRAIS_ETF,
        "retenue_dividendes_etf": bt.RETENUE_DIVIDENDES_ETF, "capital": bt.CAPITAL, "revision_mois": 6, "source": "hist_3a"},
        "survivants": "il manque au laboratoire une partie des membres passés (faillis, rachetés) : biais en faveur de A (§ 19.1)",
        "debut": str(pd.Timestamp(res["date"].min()).date()) if len(res) else None}
    for nom_pf, v in cas.items():
        print(f"[LABO] {nom} {nom_pf} : {v}")
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], out, ic=d.get("ecart"), n_essais=0)


# ------------------------------------------------------------------------------
# § 4.81 : bêtas de Blume et covariance à corrélation constante
# ------------------------------------------------------------------------------
GAIN_BETA_MIN = 0.05           # B : erreur quadratique du bêta réduite d'au moins 5 %
GAIN_RISQUE_MIN = 0.005        # C : écart moyen entre risque prévu et réalisé réduit d'au moins 0,5 point
HORIZON_BETA = 126             # bêta réalisé sur les 126 séances qui suivent la révision


def precision_betas(ret: pd.DataFrame, marche: pd.Series, dates, fenetre: int = pf.JOURS_ESTIMATION,
                    h: int = HORIZON_BETA) -> dict:
    """Bêta prévu (brut, ou de Blume) contre bêta réalisé sur les `h` séances suivantes, à chaque date de `dates`, pour chaque titre
    coté au moins 95 % des jours dans les deux fenêtres. Erreurs quadratiques moyennes, et réduction due à Blume."""
    e_brut, e_blume, n_dates = [], [], 0
    for d in sorted(pd.DatetimeIndex(dates).unique()):
        i = int(ret.index.searchsorted(d, side="right")) - 1
        if i < fenetre or i + h >= len(ret):
            continue
        passe, futur = ret.iloc[i - fenetre + 1:i + 1], ret.iloc[i + 1:i + h + 1]
        cols = [c for c in passe.columns if c != marche.name and passe[c].notna().mean() >= 0.95 and futur[c].notna().mean() >= 0.95]
        if len(cols) < 10:
            continue
        rp, rf_ = passe[cols].fillna(0.0), futur[cols].fillna(0.0)
        b = pf.betas(rp, pf.rendements_marche(rp, marche))
        bf = pf.betas(rf_, pf.rendements_marche(rf_, marche))
        e_brut.append((b - bf) ** 2)
        e_blume.append((pf.retrecir_beta(b) - bf) ** 2)
        n_dates += 1
    if not e_brut:
        return {"eqm_brut": None, "eqm_blume": None, "reduction": None, "n": 0, "n_dates": 0}
    eb, el = float(np.mean(np.concatenate(e_brut))), float(np.mean(np.concatenate(e_blume)))
    return {"eqm_brut": eb, "eqm_blume": el, "reduction": float(1 - el / eb) if eb > 0 else None,
            "n": int(sum(len(x) for x in e_brut)), "n_dates": n_dates}


def erreur_risque(res: pd.DataFrame, bases: dict, portefeuilles, variante: str = "hybride") -> dict:
    """Écart absolu moyen entre volatilité prévue et réalisée du portefeuille, par portefeuille et par variante.
    bases = {nom de base du backtest: clé de la variante}."""
    out = {}
    for nom_pf in portefeuilles:
        out[nom_pf] = {}
        for base, cle in bases.items():
            g = res[(res["base"] == base) & (res["portefeuille"] == nom_pf) & (res["variante"] == variante)]
            g = g.dropna(subset=["vol_prevue", "vol_reelle"])
            out[nom_pf][cle] = float((g["vol_reelle"] - g["vol_prevue"]).abs().mean()) if len(g) else None
    return out


def decision_estimateurs(cas: dict, precision_beta: dict, ecarts_risque: dict, tol: dict | None = None) -> dict:
    """Règle du § 4.81, fixée avant le résultat. Une variante est adoptée si elle estime mieux ce qu'elle remplace (B : erreur
    quadratique du bêta −5 % ; C : écart risque prévu / réalisé −0,5 point pour chaque portefeuille) ET n'est pas pire que S au-delà
    des tolérances du § 4.52. cas = {portefeuille: {"S": {...}, "B": {...}, "C": {...}}}."""
    tol = tol or TOLERANCES_PLAFOND
    red = precision_beta.get("reduction")
    mieux_b = red is not None and red >= GAIN_BETA_MIN
    mieux_c = bool(ecarts_risque) and all(
        v.get("S") is not None and v.get("C") is not None and v["S"] - v["C"] >= GAIN_RISQUE_MIN for v in ecarts_risque.values())
    rb, rc = regles_non_inferiorite(cas, "S", "B", tol), regles_non_inferiorite(cas, "S", "C", tol)
    adopte_b = mieux_b and bool(rb) and all(rb.values())
    adopte_c = mieux_c and bool(rc) and all(rc.values())
    choix = [k for k, ok in (("B", adopte_b), ("C", adopte_c)) if ok] or ["S"]
    def motif(mieux, regles, quoi):
        if not mieux:
            return f"{quoi} n'estime pas mieux"
        return ", ".join(k for k, v in regles.items() if not v)
    morceaux = [("bêtas de Blume adoptés" if adopte_b else f"bêtas bruts gardés ({motif(mieux_b, rb, 'Blume')})"),
                ("corrélation constante adoptée" if adopte_c else f"cible identité gardée ({motif(mieux_c, rc, 'la corrélation constante')})")]
    return {"adopte_blume": adopte_b, "adopte_correlation_constante": adopte_c, "choix": choix,
            "estime_mieux": {"B": mieux_b, "C": mieux_c}, "regles": {"B": rb, "C": rc}, "texte": " ; ".join(morceaux)}


def _examen_estimateurs(ctx: Contexte, nom: str):
    """METHODE § 4.81 : S (en service) contre B (bêtas de Blume) et C (Ledoit-Wolf vers la corrélation constante), banc d'essai
    du § 4.79. Aucun essai compté."""
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    bases = {"sp500": "S", "sp500_blume": "B", "sp500_lw_cc": "C"}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=ctx.debut_backtest, base=list(bases),
                      variantes=["hybride"], secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    cas = {}
    for nom_pf in pfs:
        cas[nom_pf] = {}
        for base, cle in bases.items():
            r = bt.backtest_reel(res, px, nom_pf, "hybride", base=base, revision_mois=6)
            cas[nom_pf][cle] = {k: r.get(k) for k in ("rendement_net", "volatilite", "perte_max", "ordres_par_an", "annees",
                                                      "debut", "fin")}
    ret = px.pct_change()
    marche = ret[mh.indice()] if mh.indice() in ret else ret.mean(axis=1).rename(mh.indice())
    prec = precision_betas(ret.drop(columns=[mh.indice()], errors="ignore"), marche, res["date"].unique())
    ecarts = erreur_risque(res, {"sp500": "S", "sp500_lw_cc": "C"}, pfs)
    d = decision_estimateurs(cas, prec, ecarts)
    c = {"decision": d, "cas": cas, "precision_beta": prec, "erreur_risque": ecarts, "tolerances": TOLERANCES_PLAFOND,
         "seuils": {"gain_beta_min": GAIN_BETA_MIN, "gain_risque_min": GAIN_RISQUE_MIN, "horizon_beta": HORIZON_BETA},
         "blume": list(pf.BLUME), "debut": str(pd.Timestamp(res["date"].min()).date()) if len(res) else None}
    for nom_pf, v in cas.items():
        print(f"[LABO] {nom} {nom_pf} : {v}")
    print(f"[LABO] {nom} : bêta {prec} ; risque {ecarts} ; {d['texte']}")
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, ic=prec.get("reduction"), n_essais=0)


def _rf_quotidien_us() -> tuple[pd.Series | None, str]:
    """Taux des bons du Trésor à 3 mois, jour par jour (FRED DGS3MO) ; sans la série, liquidités à 0 % (écrit dans le résultat)."""
    try:
        from thesee import fred
        f = fred._fetch_fred_serie(fred.SERIE_TAUX_3M, start_date="2005-01-01")
        if f.empty:
            raise ValueError("série vide")
        return bt.taux_quotidien(f.set_index("date")["valeur"].sort_index()), "FRED DGS3MO"
    except Exception as e:
        return None, f"taux indisponible ({type(e).__name__}) : liquidités à 0 %"


def _mensuel(v: pd.Series) -> pd.Series:
    return v.resample("ME").last().pct_change().dropna()


def _examen_stop_loss(ctx: Contexte, nom: str):
    """METHODE § 4.58 : 6 règles de stop rejouées sur la méthode en service (hybride, révision 6 mois), comparées au mélange
    de même perte ; constats (ventes, liquidités, compte-titres, crises, t EWC + Holm) ; seuil appris par action."""
    from thesee import inference as inf
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    indice = px[mh.indice()] if mh.indice() in px else None
    refs, cas, constats = {}, {}, {}
    for nom_pf in pfs:
        r = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, rf_jour=rc, garder_serie=True)
        r_ct = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, rf_jour=rc, impot=TAUX_FLAT_TAX)
        v = r.pop("_valeurs")
        refs[nom_pf] = {"v": v, "mesures": bt.mesures_valeurs(v), "frais_par_an": r.get("frais_par_an"),
                        "ordres_par_an": r.get("ordres_par_an"), "apres_impot": r_ct.get("rendement_apres_impot"),
                        "crises": bt.crises_valeur(v, indice) if indice is not None else {}}
    for regle, st in bt.REGLES_STOP.items():
        cas[regle], constats[regle] = {}, {}
        for nom_pf in pfs:
            r = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, stop=st, rf_jour=rc, garder_serie=True)
            r_ct = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, stop=st, rf_jour=rc, impot=TAUX_FLAT_TAX)
            v, ref = r.pop("_valeurs"), refs[nom_pf]
            cas[regle][nom_pf] = bt.comparer_stop(v, ref["v"], rc)
            mel = cas[regle][nom_pf]["complet"]["melange"]
            d = (_mensuel(v) - _mensuel(ref["v"])).dropna()
            constats[regle][nom_pf] = {
                "ventes_stop_par_an": r.get("ventes_stop_par_an"), "part_liquidites": r.get("part_liquidites"),
                "frais_par_an": r.get("frais_par_an"), "ordres_par_an": r.get("ordres_par_an"),
                "frais_par_an_reference": ref["frais_par_an"],
                "compte_titres": {"apres_impot": r_ct.get("rendement_apres_impot"), "reference": ref["apres_impot"],
                                  "impot_en_route_par_an": r_ct.get("impot_en_route_par_an")},
                "crises": bt.crises_valeur(v, indice) if indice is not None else {},
                "crises_melange": (bt.crises_valeur(bt.melange(ref["v"], rc, mel["part_actions"]), indice)
                                   if indice is not None and mel else {}),
                "ecart_mensuel": inf.rapport_dm(d.to_numpy(), h_dates=1.0),
            }
    holm = {}
    for nom_pf in pfs:
        p = {k: constats[k][nom_pf]["ecart_mensuel"].get("p_bilatere") for k in bt.REGLES_STOP}
        holm[nom_pf] = inf.holm({k: x for k, x in p.items() if x is not None}) if all(x is not None for x in p.values()) else {}
    dec = bt.decision_stop(cas)
    try:
        fen = bt.fenetres_stop(px, ctx.compo, rf_jour=rc)
        appris = bt.seuils_par_titre(fen)
    except Exception as e:                       # le constat sur les seuils appris ne doit pas faire perdre le reste
        appris = {"erreur": f"{type(e).__name__}: {e}"}
    c = {"decision": dec, "cas": cas, "constats": constats, "holm": holm,
         "references": {k: {kk: vv for kk, vv in x.items() if kk != "v"} for k, x in refs.items()},
         "seuils_appris": appris, "taux_liquidites": source_rf, "taux_impot": TAUX_FLAT_TAX,
         "debut": str(pd.Timestamp(res["date"].min()).date())}
    _inserer(ctx.cli, ctx.lot, nom, dec["texte"], c, n_essais=len(bt.REGLES_STOP))


def _examen_seuils_horizon(ctx: Contexte, nom: str):
    """METHODE § 4.59 : carte du temps sous le prix d'achat (partie A), seuils tenus appris avant 2016, règle jugée après
    sur les achats au hasard (B1) puis sur le vrai portefeuille (B2)."""
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    prep = bt.preparer_achats(px, ctx.compo, rf_jour=rc)
    fin_app = pd.Timestamp(bt.FIN_APPRENTISSAGE)
    i_fin = int(prep["index"].searchsorted(fin_app))
    carte, seuils, b1 = {}, {}, {}
    for nom_h, h in bt.HORIZONS_SEUILS.items():
        tir = bt.tirages_achats(prep, h)
        r = bt.resumer_achats(prep, tir, h)
        app = r[r["jour"] + h < i_fin]
        ver = r[r["date"] >= fin_app]
        carte[nom_h] = {"complete": bt.carte_temps_sous(r, h), "2006-2015": bt.carte_temps_sous(app, h),
                        "2016-2026": bt.carte_temps_sous(ver, h)}
        appris = bt.seuils_tenus(app)
        seuils[nom_h] = {"appris_2006_2015": appris, "complet": bt.seuils_tenus(r), "2016-2026": bt.seuils_tenus(ver),
                         "a_5pc": bt.seuils_tenus(r, 0.05)}
        b1[nom_h] = bt.juger_regle_tenue(bt.regle_tenue(prep, tir.loc[ver.index], h, appris), h)
        del r, tir
    # B2 : le vrai portefeuille, seuils de 6 mois appris avant 2016, jugé sur 2016-2026
    b2, b2_detail = {}, {}
    s6 = {k: v for k, v in seuils["6m"]["appris_2006_2015"].items() if k != "toutes"}
    if len(s6) == 3:
        pfs = {"sharpe_max": None, "risque_15": 0.15}
        res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                          secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True)
        regle = {"type": "titre_tenu", "jours": bt.JOURS_TENUS, "seuils": s6}
        for nom_pf in pfs:
            ref = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, rf_jour=rc, garder_serie=True)
            st = bt.backtest_reel(res, px, nom_pf, "hybride", revision_mois=6, stop=regle, rf_jour=rc, garder_serie=True)
            c = bt.comparer_stop(st.pop("_valeurs"), ref.pop("_valeurs"), rc, moities=(("2016-01-01", "2099-12-31"),))
            b = c["moities"][0]
            s, rr, m = b.get("stop") or {}, b.get("reference") or {}, b.get("melange") or {}
            ok = None not in (s.get("perte_max"), rr.get("perte_max"), s.get("rendement_net"), m.get("rendement_net"))
            b2[nom_pf] = {"S1": bool(ok and s["perte_max"] - rr["perte_max"] >= bt.REDUCTION_PERTE_MIN),
                          "S2": bool(ok and s["rendement_net"] > m["rendement_net"])}
            b2_detail[nom_pf] = {"2016_2026": b, "ventes_stop_par_an": st.get("ventes_stop_par_an"),
                                 "part_liquidites": st.get("part_liquidites"), "frais_par_an": st.get("frais_par_an"),
                                 "frais_par_an_reference": ref.get("frais_par_an")}
    dec = bt.decision_seuils_horizon(b1, b2)
    c = {"decision": dec, "seuils_tenus": seuils, "carte": carte, "b1": b1, "b2": b2, "b2_detail": b2_detail,
         "jours_tenus": bt.JOURS_TENUS, "centile": bt.CENTILE_TENU, "taux_liquidites": source_rf,
         "classes": {n: [a, None if not np.isfinite(b) else b] for n, a, b in bt.CLASSES_RISQUE}}
    _inserer(ctx.cli, ctx.lot, nom, dec["texte"], c, n_essais=5)


def _examen_patterns_court_terme(ctx: Contexte, nom: str):
    """METHODE § 4.60 : 54 patterns après une chute (découverte avant 2016, confirmation après, frais), et constats de
    l'amendement (reprise moyenne, rebond en y jours, chance normale, reprise de l'indice)."""
    from labo import patterns as pa
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    prep = pa.preparer(px, ctx.compo, rf_jour=rc)
    ev, exclus = pa.evenements(prep)
    coupe = pd.Timestamp(pa.FIN_DECOUVERTE)
    dec_ev = ev[ev["fin_fenetre"] < coupe] if not ev.empty else ev
    conf_ev = ev[ev["date"] >= coupe] if not ev.empty else ev
    dec, conf = pa.tester_cellules(dec_ev), pa.tester_cellules(conf_ev)
    d = pa.decision_patterns(dec, conf)
    c = {"decision": d, "decouverte": dec, "confirmation": conf,
         "classes_candidats": pa.par_classe(conf_ev, list(d["candidats"])),
         "reprises": pa.reprises(ev), "indice": pa.reprise_indice(prep),
         "n_evenements": {"total": int(len(ev)), "decouverte": int(len(dec_ev)), "confirmation": int(len(conf_ev))},
         "exclus_qualite": int(exclus), "taux_liquidites": source_rf, "seuil_economique": pa.SEUIL_ECONOMIQUE,
         "debut": str(pd.Timestamp(ev["date"].min()).date()) if not ev.empty else None}
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, n_essais=len(pa.CELLULES))


def _juger_famille(ctx: Contexte, nom: str, ev: pd.DataFrame, exclus: int, cellules: dict, libelle, extra: dict,
                   source_rf: str):
    """Règles communes des §§ 4.60 à 4.63 : découverte avant 2016 (Holm sur la famille), confirmation après (unilatérale,
    Holm sur les candidats), 0,5 point de frais ; enregistre le résultat."""
    from labo import patterns as pa
    coupe = pd.Timestamp(pa.FIN_DECOUVERTE)
    dec_ev = ev[ev["fin_fenetre"] < coupe] if not ev.empty else ev
    conf_ev = ev[ev["date"] >= coupe] if not ev.empty else ev
    dec, conf = pa.tester_cellules(dec_ev, cellules), pa.tester_cellules(conf_ev, cellules)
    d = pa.decision_patterns(dec, conf, cellules=cellules, libelle=libelle)
    c = {"decision": d, "decouverte": dec, "confirmation": conf,
         "classes_candidats": pa.par_classe(conf_ev, list(d["candidats"]), cellules),
         "n_evenements": {"total": int(len(ev)), "decouverte": int(len(dec_ev)), "confirmation": int(len(conf_ev))},
         "exclus_qualite": int(exclus), "taux_liquidites": source_rf, "seuil_economique": pa.SEUIL_ECONOMIQUE,
         "debut": str(pd.Timestamp(ev["date"].min()).date()) if not ev.empty else None, **extra}
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, n_essais=len(cellules))


def _preparer_patterns(ctx: Contexte):
    from labo import patterns as pa
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    return pa.preparer(px, ctx.compo, rf_jour=rc), source_rf


def _examen_patterns_hausses(ctx: Contexte, nom: str):
    """METHODE § 4.61 : 54 patterns après une hausse (mêmes règles que le § 4.60), reprises et hausses rendues."""
    from labo import patterns as pa
    prep, source_rf = _preparer_patterns(ctx)
    ev, exclus = pa.evenements(prep, sens=1)
    _juger_famille(ctx, nom, ev, exclus, pa.CELLULES_HAUSSES, pa.libelle_hausse,
                   {"reprises": pa.reprises(ev, prefixe="hausse")}, source_rf)


def _examen_patterns_resultats(ctx: Contexte, nom: str):
    """METHODE § 4.62 : réaction aux résultats (8-K 2.02) puis dérive sur 5, 21 et 63 séances, 12 patterns."""
    from labo import patterns as pa
    prep, source_rf = _preparer_patterns(ctx)
    annonces = fsec.annonces_resultats([s for s in (ctx.symboles or []) if s != mh.indice()])
    ev, infos = pa.evenements_resultats(prep, annonces)
    _juger_famille(ctx, nom, ev, infos.get("exclus_qualite", 0), pa.CELLULES_RESULTATS, pa.libelle_resultats,
                   {"annonces": infos}, source_rf)


def _examen_patterns_figures(ctx: Contexte, nom: str):
    """METHODE § 4.63 : cassures du plus haut ou du plus bas sur 52 semaines, croisements des moyennes 50 et 200 séances."""
    from labo import patterns as pa
    prep, source_rf = _preparer_patterns(ctx)
    ev, exclus = pa.evenements_signaux(prep, pa.signaux_graphique(prep))
    par_signal = {s: int((ev["type"] == s).sum()) for s in pa.SIGNAUX_GRAPHIQUE} if not ev.empty else {}
    _juger_famille(ctx, nom, ev, exclus, pa.CELLULES_FIGURES, pa.libelle_marche, {"par_signal": par_signal}, source_rf)


def _remplacer(cli, table: str, lignes: list[dict], cle: str):
    """Remplace tout le contenu d'une table de l'explorateur (§ 4.64)."""
    db.avec_relances(lambda: cli.table(table).delete().neq(cle, "__aucun__" if cle == "cle" else -1).execute())
    lignes = [_clean(x) for x in lignes]
    for i in range(0, len(lignes), 500):
        lot = lignes[i:i + 500]
        db.avec_relances(lambda: cli.table(table).insert(lot).execute())


def _examen_explorateur(ctx: Contexte, nom: str):
    """METHODE § 4.64 : statistiques par réglage et exemples (chutes, hausses, figures, résultats) pour l'appli."""
    from labo import patterns as pa
    prep, source_rf = _preparer_patterns(ctx)
    lignes, exemples = pa.explorateur(prep)
    evf, _ = pa.evenements_signaux(prep, pa.signaux_graphique(prep))
    exemples += pa.exemples_signaux(prep, evf, "figures", 0)
    try:
        annonces = fsec.annonces_resultats([s for s in (ctx.symboles or []) if s != mh.indice()])
        evr, _ = pa.evenements_resultats(prep, annonces)
        exemples += pa.exemples_signaux(prep, evr, "resultats", 1)
    except Exception as e:                      # sans la SEC, le reste de l'explorateur reste utile
        print(f"[LABO][AVERTISSEMENT] exemples des résultats trimestriels : {type(e).__name__} : {e}")
    _remplacer(ctx.cli, "explorateur_mouvements", lignes, "cle")
    _remplacer(ctx.cli, "explorateur_exemples", exemples, "id")
    familles = pd.Series([x["famille"] for x in exemples]).value_counts().to_dict() if exemples else {}
    _inserer(ctx.cli, ctx.lot, nom, f"explorateur mis à jour : {len(lignes)} réglages, {len(exemples)} exemples",
             {"reglages": len(lignes), "exemples": familles, "taux_liquidites": source_rf}, n_essais=0)


def _examen_poche_risquee(ctx: Contexte, nom: str):
    """METHODE § 4.66 : base + 10 % de poche risquée (A seule, B sans ajustement, C risque constant), constat."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    base = bt.backtest_reel(res, px, "risque_15", "hybride", revision_mois=6, rf_jour=rc, garder_serie=True)
    v_base = base.pop("_valeurs")
    raw2, _ = charger_cours(["QQQ", "IWM"], debut=DEBUT_EXAMEN)
    px2 = mh.cours_ajustes(raw2) if raw2 is not None and not raw2.empty else pd.DataFrame()
    poches = {"dix_volatiles": bt.serie_volatiles(px, ctx.compo, v_base.index)}
    for nom_p, sym in (("nasdaq100", "QQQ"), ("petites_capi", "IWM")):
        if sym in px2:
            poches[nom_p] = px2[sym].pct_change()
    indice = px[mh.indice()] if mh.indice() in px else None
    rf_an = float(((1 + rc.reindex(v_base.index).fillna(0)).prod()) ** (252 / len(v_base)) - 1) if rc is not None else 0.0

    def mesurer(v):
        m = bt.mesures_valeurs(v)
        r = v.pct_change().dropna()
        vol = float(r.std() * np.sqrt(252))
        m.update({"volatilite": vol, "sharpe": (m["rendement_net"] - rf_an) / vol if vol else None,
                  "crises": bt.crises_valeur(v, indice) if indice is not None else {}})
        return m

    out = {"A_base": mesurer(v_base), "poches": {}}
    for nom_p, rs in poches.items():
        b = bt.poche_risquee(v_base, rs, rc, constant=False)
        c = bt.poche_risquee(v_base, rs, rc, constant=True)
        rb = v_base.pct_change()
        rs_ = rs.reindex(v_base.index)
        out["poches"][nom_p] = {
            "poche_seule": mesurer((1 + rs_.fillna(0)).cumprod()),
            "B": {**mesurer(b["valeurs"]), "part_risque": b["part_risque"]},
            "C": {**mesurer(c["valeurs"]), "part_risque": c["part_risque"], "part_actions_base": c["part_actions_base_moyenne"]},
            "correlation": float(rb.corr(rs_)),
        }
    a_vol = out["A_base"]["volatilite"]
    ecarts = {k: v["C"]["volatilite"] - a_vol for k, v in out["poches"].items()}
    ajouts = {k: v["B"]["volatilite"] - a_vol for k, v in out["poches"].items()}
    verdict = ("risque constant : volatilité réalisée C − A de " + ", ".join(f"{k} {e * 100:+.1f} pt" for k, e in ecarts.items())
               + " ; sans ajustement (B) : " + ", ".join(f"{k} {e * 100:+.1f} pt" for k, e in ajouts.items()))
    out.update({"taux_liquidites": source_rf, "part_poche": bt.PART_POCHE})
    _inserer(ctx.cli, ctx.lot, nom, verdict, out, n_essais=0)


def decision_apports(a: dict, b: dict, tol: dict | None = None) -> dict:
    """§ 4.70, règle fixée avant le résultat : B (cible recalculée) adopté s'il n'est pas pire que A (cible figée) au-delà des
    tolérances du § 4.52, sur 2006-2026 et sur chaque moitié, avec 1 € par ordre."""
    tol = tol or TOLERANCES_DETRESSE
    cas = {p: {"A": a.get(cle) or {}, "B": b.get(cle) or {}}
           for p, cle in (("2006-2026", "total"), ("2006-2015", "moitie_1"), ("2016-2026", "moitie_2"))}
    regles = regles_non_inferiorite(cas, "A", "B", tol)
    adopte = bool(regles) and all(regles.values())
    return {"regles": regles, "adopte": adopte,
            "texte": "cible recalculée adoptée pour les apports" if adopte else "cible figée gardée pour les apports"}


def _examen_apports(ctx: Contexte, nom: str):
    """METHODE § 4.70 : apports de 200 € tous les 2 mois vers la cible figée (A) ou recalculée (B), sans rien vendre."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    out = {}
    for frais in (bt.FRAIS_ORDRE, 0.0):
        for mode in ("figee", "recalculee"):
            r = bt.apports_reel(res, px, "risque_15", "hybride", mode=mode, frais_ordre=frais, rf_jour=rc)
            r.pop("_indice", None)
            out[f"{mode}_{frais:g}"] = r
    d = decision_apports(out[f"figee_{bt.FRAIS_ORDRE:g}"], out[f"recalculee_{bt.FRAIS_ORDRE:g}"])
    a, b = out[f"figee_{bt.FRAIS_ORDRE:g}"].get("total", {}), out[f"recalculee_{bt.FRAIS_ORDRE:g}"].get("total", {})
    def pt(x):
        return f"{x * 100:+.1f} pt" if x is not None else "n.d."
    ecarts = {k: (b.get(k) - a.get(k)) if a.get(k) is not None and b.get(k) is not None else None
              for k in ("rendement_net", "volatilite", "perte_max")}
    verdict = (f"{d['texte']} (B − A sur 2006-2026 : rendement {pt(ecarts['rendement_net'])}, volatilité "
               f"{pt(ecarts['volatilite'])}, perte maximale {pt(ecarts['perte_max'])})")
    out.update({"decision": d, "taux_liquidites": source_rf, "apport": bt.APPORT, "mois_apports": list(bt.MOIS_APPORTS),
                "tolerances": TOLERANCES_DETRESSE})
    _inserer(ctx.cli, ctx.lot, nom, verdict, out, n_essais=0)


NOMBRES_LIGNES = (6, 8, 10, 12)


def decision_lignes(mesures: dict, tol: dict | None = None) -> dict:
    """§ 4.72, règle fixée avant le résultat : le plus petit nombre de lignes parmi 6, 8 et 10 qui n'est pas pire que 12 au-delà
    des tolérances du § 4.52, sur 2006-2026 et sur chaque moitié (apports, 1 € par ordre). mesures = {n: résultat d'apports_reel}."""
    tol = tol or TOLERANCES_DETRESSE
    ref = mesures.get(12) or {}
    detail = {}
    for n in sorted(k for k in mesures if k != 12):
        cas = {p: {"ref": ref.get(cle) or {}, "essai": (mesures[n] or {}).get(cle) or {}}
               for p, cle in (("2006-2026", "total"), ("2006-2015", "moitie_1"), ("2016-2026", "moitie_2"))}
        regles = regles_non_inferiorite(cas, "ref", "essai", tol)
        detail[n] = {"regles": regles, "passe": bool(regles) and all(regles.values())}
    retenus = [n for n in sorted(detail) if detail[n]["passe"]]
    choix = retenus[0] if retenus else 12
    return {"detail": detail, "choix": choix,
            "texte": f"{choix} lignes au plus par défaut" + ("" if retenus else " (aucun nombre plus petit ne passe la règle)")}


def _examen_lignes(ctx: Contexte, nom: str):
    """METHODE § 4.72 : au plus 6, 8, 10 ou 12 lignes ; base en service, apports de 200 € tous les 2 mois, 1 € par ordre."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True, n_max_lignes=NOMBRES_LIGNES)
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    avec_apports, sans_apports = {}, {}
    for n in NOMBRES_LIGNES:
        nom_pf = f"risque_15_n{n}"
        r = bt.apports_reel(res, px, nom_pf, "hybride", mode="figee", frais_ordre=bt.FRAIS_ORDRE, rf_jour=rc)
        r.pop("_indice", None)
        g = res[res["portefeuille"] == nom_pf]
        r["lignes_conseillees_moyenne"] = float(g["n_lignes"].mean()) if len(g) else None
        avec_apports[n] = r
        b = bt.backtest_reel(res, px, nom_pf, "hybride", capital=10000.0, revision_mois=6, rf_jour=rc)
        sans_apports[n] = {k: b.get(k) for k in ("rendement_net", "volatilite", "ordres_par_an", "frais_par_an")}
    d = decision_lignes(avec_apports)
    ref = (avec_apports.get(12) or {}).get("total", {})
    def resume(n):
        t = (avec_apports.get(n) or {}).get("total", {})
        if not t or not ref:
            return f"{n} : n.d."
        return (f"{n} lignes : rendement {(t['rendement_net'] - ref['rendement_net']) * 100:+.1f} pt, volatilité "
                f"{(t['volatilite'] - ref['volatilite']) * 100:+.1f} pt, frais {avec_apports[n].get('frais_par_an', 0):.0f} €/an")
    verdict = f"{d['texte']} ({'; '.join(resume(n) for n in NOMBRES_LIGNES if n != 12)}, par rapport à 12)"
    _inserer(ctx.cli, ctx.lot, nom, verdict,
             {"avec_apports": {str(k): v for k, v in avec_apports.items()}, "sans_apports": {str(k): v for k, v in sans_apports.items()},
              "decision": {**d, "detail": {str(k): v for k, v in d["detail"].items()}}, "taux_liquidites": source_rf,
              "tolerances": TOLERANCES_DETRESSE, "apport": bt.APPORT}, n_essais=0)



LIGNES_PAR_APPORT = (2, 3)
COUPURE_EUROPE = "2018-12-31"     # moitiés 2011-2018 et 2019-2026 (§ 4.73)


def decision_k_lignes(mesures: dict, ref, candidats=LIGNES_PAR_APPORT, periodes=None, tol: dict | None = None) -> dict:
    """§ 4.73, règle fixée avant le résultat : le plus petit k (2 puis 3) dont les apports sur k lignes ne font pas pire que la
    référence au-delà des tolérances du § 4.52, sur toute la période et sur chaque moitié (1 € par ordre). Aucun : choix None."""
    tol = tol or TOLERANCES_DETRESSE
    periodes = periodes or (("2006-2026", "total"), ("2006-2015", "moitie_1"), ("2016-2026", "moitie_2"))
    r = mesures.get(ref) or {}
    detail = {}
    for k in candidats:
        cas = {p: {"ref": r.get(cle) or {}, "essai": (mesures.get(k) or {}).get(cle) or {}} for p, cle in periodes}
        regles = regles_non_inferiorite(cas, "ref", "essai", tol)
        detail[k] = {"regles": regles, "passe": bool(regles) and all(regles.values())}
    retenus = [k for k in candidats if detail[k]["passe"]]
    choix = retenus[0] if retenus else None
    return {"detail": detail, "choix": choix,
            "texte": (f"apports sur les {choix} lignes les plus en retard" if choix
                      else "apports sur toutes les lignes en retard (aucun k ne passe la règle)")}


def _ecarts_resume(mesures: dict, ref, cles) -> str:
    """Résumé lisible : écarts de rendement et de volatilité sur toute la période, ordres par an."""
    r = (mesures.get(ref) or {}).get("total") or {}
    out = []
    for k in cles:
        m = mesures.get(k) or {}
        t = m.get("total") or {}
        if not t or not r:
            out.append(f"{k} : n.d.")
            continue
        out.append(f"{k} : rendement {(t['rendement_net'] - r['rendement_net']) * 100:+.1f} pt, volatilité "
                   f"{(t['volatilite'] - r['volatilite']) * 100:+.1f} pt, {m.get('ordres_par_an') or 0:.0f} ordres/an")
    return "; ".join(out) + f" ; référence {ref} : {(mesures.get(ref) or {}).get('ordres_par_an') or 0:.0f} ordres/an"


def _examen_apports_lignes(ctx: Contexte, nom: str):
    """METHODE § 4.73, États-Unis (compte-titres, fractions) : chaque apport sur les 2 ou 3 lignes les plus en retard, contre
    toutes les lignes en retard ; base en service, 1 € par ordre."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut="2006-01-01", base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True)
    px = mh.cours_ajustes(ctx.raw)
    rc, source_rf = _rf_quotidien_us()
    mesures = {}
    for k in (None, *LIGNES_PAR_APPORT):
        r = bt.apports_reel(res, px, "risque_15", "hybride", mode="figee", frais_ordre=bt.FRAIS_ORDRE, rf_jour=rc, n_lignes=k)
        r.pop("_indice", None)
        mesures[k or "toutes"] = r
    d = decision_k_lignes(mesures, "toutes")
    verdict = f"{d['texte']} ({_ecarts_resume(mesures, 'toutes', LIGNES_PAR_APPORT)})"
    _inserer(ctx.cli, ctx.lot, nom, verdict,
             {"mesures": {str(k): v for k, v in mesures.items()},
              "decision": {**d, "detail": {str(k): v for k, v in d["detail"].items()}},
              "taux_liquidites": source_rf, "tolerances": TOLERANCES_DETRESSE, "apport": bt.APPORT}, n_essais=0)


def _examen_pea_entieres_eu(ctx: Contexte, nom: str):
    """METHODE § 4.73, Europe (PEA) : F fractions, E actions entières (règle de l'appli), E2 et E3 actions entières sur 2 ou 3
    lignes ; depuis 2011, moitiés 2011-2018 et 2019-2026, taux sans risque du contexte européen."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=ctx.debut_backtest, base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    pn = bt.prix_nominaux(ctx.raw, ctx.splits)
    rc = pd.Series((1 + (ctx.rf or 0.0)) ** (1 / 252) - 1, index=px.index)
    variantes = {"F": {}, "E": {"prix_entiers": pn}, "E2": {"prix_entiers": pn, "n_lignes": 2},
                 "E3": {"prix_entiers": pn, "n_lignes": 3}}
    mesures = {}
    for v, opts in variantes.items():
        r = bt.apports_reel(res, px, "risque_15", "hybride", mode="figee", frais_ordre=bt.FRAIS_ORDRE, rf_jour=rc,
                            coupure=COUPURE_EUROPE, **opts)
        r.pop("_indice", None)
        mesures[v] = r
    periodes = (("2011-2026", "total"), ("2011-2018", "moitie_1"), ("2019-2026", "moitie_2"))
    d = decision_k_lignes({"E": mesures["E"], 2: mesures["E2"], 3: mesures["E3"]}, "E", periodes=periodes)
    f, e = (mesures["F"].get("total") or {}), (mesures["E"].get("total") or {})
    cout = {k: (e[k] - f[k]) if e.get(k) is not None and f.get(k) is not None else None
            for k in ("rendement_net", "volatilite", "perte_max")}
    def pt(x):
        return f"{x * 100:+.1f} pt" if x is not None else "n.d."
    verdict = (f"PEA : {d['texte']} ({_ecarts_resume(mesures, 'E', ('E2', 'E3'))}) ; actions entières contre fractions : "
               f"rendement {pt(cout['rendement_net'])}, volatilité {pt(cout['volatilite'])}, perte maximale "
               f"{pt(cout['perte_max'])}, espèces {(mesures['E'].get('liquide_moyen') or 0) * 100:.1f} % en moyenne")
    _inserer(ctx.cli, ctx.lot, nom, verdict,
             {"mesures": mesures, "decision": {**d, "detail": {str(k): v for k, v in d["detail"].items()}},
              "cout_entieres": cout, "coupure": COUPURE_EUROPE, "rf": ctx.rf, "tolerances": TOLERANCES_DETRESSE,
              "apport": bt.APPORT, "divisions": int(len(ctx.splits)) if ctx.splits is not None else 0}, n_essais=0)



def comparer_backtests(ra: pd.DataFrame, rb: pd.DataFrame, pf_a: str, pf_b: str, variante: str = "hybride") -> dict:
    """§ 4.74 : dates où la répartition conseillée diffère entre deux backtests (écart de poids > 1e-9)."""
    def poids(res, nom):
        g = res[(res["portefeuille"] == nom) & (res["variante"] == variante)].dropna(subset=["poids"])
        return {pd.Timestamp(d): dict(p) for d, p in zip(g["date"], g["poids"])}
    a, b = poids(ra, pf_a), poids(rb, pf_b)
    dates = sorted(set(a) | set(b))
    ecarts = {}
    for d in dates:
        pa, pb = a.get(d, {}), b.get(d, {})
        e = max((abs(pa.get(k, 0.0) - pb.get(k, 0.0)) for k in set(pa) | set(pb)), default=0.0)
        if d not in a or d not in b or e > 1e-9:
            ecarts[d] = e if d in a and d in b else 1.0
    return {"dates": len(dates), "dates_differentes": len(ecarts),
            "premiere": str(min(ecarts).date()) if ecarts else None,
            "ecart_max": float(max(ecarts.values())) if ecarts else 0.0}


def comparer_ia(pa: pd.DataFrame, pb: pd.DataFrame) -> dict:
    """§ 4.74 : dates où l'ordre prédit par l'IA diffère (rang > 1e-12)."""
    m = pa.merge(pb, on=["date", "symbol"], how="outer", suffixes=("_a", "_b"))
    diff = m[(m["rang_ia_a"] - m["rang_ia_b"]).abs().fillna(1.0) > 1e-12]
    return {"lignes": int(len(m)), "dates_differentes": int(diff["date"].nunique()),
            "premiere": str(pd.Timestamp(diff["date"].min()).date()) if len(diff) else None,
            "ecart_max": float((m["rang_ia_a"] - m["rang_ia_b"]).abs().max()) if len(m) else 0.0}


def _examen_reproduction(ctx: Contexte, nom: str):
    """METHODE § 4.74 : A, A bis (même appel) et C (n_max_lignes=(12,)), dans le même passage."""
    vus = []
    originale = bt._predictions_ia
    def espion(*args, **kw):
        out = originale(*args, **kw)
        vus.append(out.copy())
        return out
    bt._predictions_ia = espion
    try:
        appel = dict(debut="2006-01-01", base="sp500", variantes=["hybride"], secteurs=ctx.secteurs,
                     portefeuilles={"risque_15": 0.15}, garder_poids=True)
        ra = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, **appel)
        rb = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, **appel)
        rc_ = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, n_max_lignes=(12,), **appel)
    finally:
        bt._predictions_ia = originale
    px = mh.cours_ajustes(ctx.raw)
    rf, source_rf = _rf_quotidien_us()
    apports = {}
    for cle, res, nom_pf in (("A", ra, "risque_15"), ("B", rb, "risque_15"), ("C", rc_, "risque_15_n12")):
        r = bt.apports_reel(res, px, nom_pf, "hybride", mode="figee", frais_ordre=bt.FRAIS_ORDRE, rf_jour=rf)
        apports[cle] = {"rendement_net": (r.get("total") or {}).get("rendement_net"), "valeur_finale": r.get("valeur_finale"),
                        "ordres_par_an": r.get("ordres_par_an")}
    out = {"repartition": {"A_B": comparer_backtests(ra, rb, "risque_15", "risque_15"),
                           "A_C": comparer_backtests(ra, rc_, "risque_15", "risque_15_n12")},
           "ia": ({"A_B": comparer_ia(vus[0], vus[1]), "A_C": comparer_ia(vus[0], vus[2])} if len(vus) == 3 else None),
           "apports": apports, "taux_liquidites": source_rf}
    ab, ac = out["repartition"]["A_B"]["dates_differentes"], out["repartition"]["A_C"]["dates_differentes"]
    if ab == 0 and ac == 0:
        v = "reproductible dans un passage : A = A bis = chemin n_max_lignes"
    elif ab > 0:
        v = f"non reproductible dans un passage : A et A bis diffèrent sur {ab} dates"
    else:
        v = f"le chemin n_max_lignes change le résultat sur {ac} dates (A = A bis)"
    _inserer(ctx.cli, ctx.lot, nom, v, out, n_essais=0)



RYTHMES_PEA = {"G2": (200.0, (1, 3, 5, 7, 9, 11)), "G4": (400.0, (1, 5, 9)), "G6": (600.0, (1, 7))}


def decision_rythme(mesures: dict, periodes, tol: dict | None = None) -> dict:
    """§ 4.75, règle fixée avant le résultat : parmi G4 et G6, celle qui n'est pas pire que G2 (toute la période et chaque moitié)
    avec le moins d'ordres par an ; aucune : choix None."""
    tol = tol or TOLERANCES_DETRESSE
    r = mesures.get("G2") or {}
    detail = {}
    for k in ("G4", "G6"):
        cas = {p: {"ref": r.get(cle) or {}, "essai": (mesures.get(k) or {}).get(cle) or {}} for p, cle in periodes}
        regles = regles_non_inferiorite(cas, "ref", "essai", tol)
        detail[k] = {"regles": regles, "passe": bool(regles) and all(regles.values())}
    retenus = sorted((k for k in detail if detail[k]["passe"]), key=lambda k: (mesures[k].get("ordres_par_an") or 1e9, k))
    choix = retenus[0] if retenus else None
    libelle = {"G4": "400 € tous les 4 mois", "G6": "600 € tous les 6 mois"}
    return {"detail": detail, "choix": choix,
            "texte": f"rythme conseillé dans le PEA : {libelle[choix]}" if choix else "200 € tous les 2 mois gardé (aucun rythme ne passe)"}


def _examen_pea_rythme_eu(ctx: Contexte, nom: str):
    """METHODE § 4.75 : apports regroupés dans le PEA, actions entières, 2 lignes par apport, même total versé par an."""
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=ctx.debut_backtest, base="sp500", variantes=["hybride"],
                      secteurs=ctx.secteurs, portefeuilles={"risque_15": 0.15}, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    pn = bt.prix_nominaux(ctx.raw, ctx.splits)
    rc = pd.Series((1 + (ctx.rf or 0.0)) ** (1 / 252) - 1, index=px.index)
    mesures = {}
    for k, (montant, mois) in RYTHMES_PEA.items():
        r = bt.apports_reel(res, px, "risque_15", "hybride", mode="figee", apport=montant, mois_apports=mois,
                            frais_ordre=bt.FRAIS_ORDRE, rf_jour=rc, coupure=COUPURE_EUROPE, prix_entiers=pn, n_lignes=2)
        r.pop("_indice", None)
        mesures[k] = r
    periodes = (("2011-2026", "total"), ("2011-2018", "moitie_1"), ("2019-2026", "moitie_2"))
    d = decision_rythme(mesures, periodes)
    verdict = f"{d['texte']} ({_ecarts_resume(mesures, 'G2', ('G4', 'G6'))})"
    _inserer(ctx.cli, ctx.lot, nom, verdict,
             {"mesures": mesures, "decision": d, "rythmes": {k: [v[0], list(v[1])] for k, v in RYTHMES_PEA.items()},
              "coupure": COUPURE_EUROPE, "rf": ctx.rf, "tolerances": TOLERANCES_DETRESSE}, n_essais=0)


DEBUT_DETRESSE = "2012-01-01"     # comptes XBRL de toutes les grandes entreprises (§ 4.52)
TOLERANCES_DETRESSE = {"volatilite": 0.005, "perte_max": 0.02, "rendement_net": 0.005}


def exclus_detresse(z: pd.DataFrame, seuil: float = pf.SEUIL_Z_SCORE) -> dict:
    """{date: titres de Z-Score < seuil} ; `z` est déjà sans le secteur financier (fsec.zscore_historique)."""
    b = z[z["z_score"] < seuil]
    return {pd.Timestamp(d): set(g["symbol"]) for d, g in b.groupby("date")}


def regles_non_inferiorite(cas: dict, ref: str, essai: str, tol: dict) -> dict:
    """R1 à R3 pour chaque portefeuille de `cas` = {portefeuille: {ref: {...}, essai: {...}}} : l'essai ne fait pas pire que la
    référence au-delà des tolérances (volatilité, perte maximale, rentabilité nette). Une valeur manquante fait échouer la règle."""
    regles = {}
    for nom_pf, c in cas.items():
        a, f = c.get(ref) or {}, c.get(essai) or {}
        def ok(cle, sens):
            va, vf = a.get(cle), f.get(cle)
            if va is None or vf is None:
                return False
            return (vf - va <= tol[cle]) if sens == "pas_plus" else (vf >= va - tol[cle])
        regles[f"R1_volatilite_{nom_pf}"] = ok("volatilite", "pas_plus")
        regles[f"R2_perte_max_{nom_pf}"] = ok("perte_max", "pas_moins")    # perte_max négative : -0,30 plus lourde que -0,25
        regles[f"R3_rendement_{nom_pf}"] = ok("rendement_net", "pas_moins")
    return regles


def decision_detresse(cas: dict, n_exclus_median: float | None, tol: dict = TOLERANCES_DETRESSE) -> dict:
    """Règles du § 4.52, fixées avant le résultat. cas = {portefeuille: {"sans_filtre": {...}, "avec_filtre": {...}}}."""
    regles = {"R0_ecarte_des_titres": bool(n_exclus_median is not None and n_exclus_median >= 1)}
    regles.update(regles_non_inferiorite(cas, "sans_filtre", "avec_filtre", tol))
    garde = all(regles.values())
    echecs = [k for k, v in regles.items() if not v]
    return {"filtre_garde": garde, "regles": regles,
            "texte": "filtre gardé : appliqué avec le Z-Score SEC" if garde else "filtre retiré (" + ", ".join(echecs) + ")"}


def _constats_detresse(z: pd.DataFrame, exclus: dict, res: pd.DataFrame, compo: pd.DataFrame | None, secteurs: dict) -> dict:
    """Part des membres (hors finance) avec un score, par année ; titres écartés par date et par secteur."""
    out = {}
    if compo is not None and not z.empty:
        m = z.merge(compo, on="symbol", how="inner")
        m = m[(m["date"] >= m["debut"]) & (m["fin"].isna() | (m["date"] < m["fin"]))]
        out["couverture_par_annee"] = {str(a): float(g["z_score"].notna().mean())
                                       for a, g in m.groupby(m["date"].dt.year)}
    cand = (res[res["portefeuille"] != "indice"].groupby(["date", "base"])["n_candidats"].first().unstack())
    if {"sp500", "sp500_sans_detresse"} <= set(cand.columns):
        n = (cand["sp500"] - cand["sp500_sans_detresse"]).dropna()
        out["n_exclus"] = {"mediane": float(n.median()) if len(n) else None, "min": float(n.min()) if len(n) else None,
                           "max": float(n.max()) if len(n) else None, "dernier": float(n.iloc[-1]) if len(n) else None}
    cles = sorted(exclus)
    par_secteur: dict = {}
    dates = sorted(pd.to_datetime(res["date"].unique()))
    for d in dates:
        for s in bt.exclus_a_date(exclus, cles, d):
            sec = secteurs.get(s, "?")
            par_secteur[sec] = par_secteur.get(sec, 0) + 1
    out["exclusions_par_secteur_moyenne_par_date"] = {k: v / max(len(dates), 1) for k, v in
                                                      sorted(par_secteur.items(), key=lambda x: -x[1])}
    return out


def _examen_detresse(ctx: Contexte, nom: str):
    """METHODE § 4.52 : filtre de détresse (Z-Score SEC < 1,81 hors finance) contre aucun filtre. Aucun essai compté."""
    titres = [s for s in ctx.symboles if s != mh.indice()]
    faits = fsec.telecharger(titres)
    px_close = ctx.raw.pivot_table(index="date", columns="symbol", values="close").sort_index()
    grille = px_close.index[px_close.index >= pd.Timestamp(DEBUT_DETRESSE) - pd.Timedelta(days=40)][::5]   # chaque semaine
    z = fsec.zscore_historique(faits, px_close, ctx.splits, grille, ctx.secteurs)
    exclus = exclus_detresse(z)
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=DEBUT_DETRESSE, base=["sp500", "sp500_sans_detresse"],
                      variantes=["hybride"], secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True, exclus=exclus)
    px = mh.cours_ajustes(ctx.raw)
    cas = {}
    for nom_pf in pfs:
        cas[nom_pf] = {}
        for base, cle in (("sp500", "sans_filtre"), ("sp500_sans_detresse", "avec_filtre")):
            r = bt.backtest_reel(res, px, nom_pf, "hybride", base=base, revision_mois=6)
            cas[nom_pf][cle] = {k: r.get(k) for k in ("rendement_net", "volatilite", "perte_max", "ordres_par_an",
                                                      "part_semestres_au_dessus", "annees", "debut", "fin")}
    c = _constats_detresse(z, exclus, res, ctx.compo, ctx.secteurs)
    d = decision_detresse(cas, (c.get("n_exclus") or {}).get("mediane"))
    c.update({"decision": d, "cas": cas, "debut": str(pd.Timestamp(res["date"].min()).date()) if len(res) else None,
              "tolerances": TOLERANCES_DETRESSE, "seuil": pf.SEUIL_Z_SCORE})
    for nom_pf, v in cas.items():
        print(f"[LABO] détresse {nom_pf} : sans filtre {v['sans_filtre']} ; avec filtre {v['avec_filtre']}")
    print(f"[LABO] détresse : {d['texte']} ; écartés par date {c.get('n_exclus')}")
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, n_essais=0)


PART_REVISIONS_PLAFOND = 0.20     # R0 : sans plafond, un secteur dépasse 30 % dans au moins 20 % des révisions (§ 4.53)
TOLERANCES_PLAFOND = {"volatilite": 0.005, "perte_max": 0.02, "rendement_net": 0.005}


def poids_par_secteur(poids: dict, secteurs: dict) -> pd.Series:
    """Poids de chaque secteur ; un titre sans secteur compte à part (comme pour le plafond, pf.codes_secteurs)."""
    s = pd.Series(poids, dtype=float)
    return s.groupby([secteurs.get(k) or f"?{k}" for k in s.index]).sum().sort_values(ascending=False)


def constats_plafond(res: pd.DataFrame, secteurs: dict, plafond: float = pf.PLAFOND_SECTEUR, revision_mois: int = 6,
                     variante: str = "hybride") -> dict:
    """Aux dates de révision (tous les `revision_mois` mois), pour chaque portefeuille et chaque base : part des révisions où le
    plus gros secteur dépasse le plafond, secteurs en cause, poids du plus gros secteur (médiane, maximum)."""
    out = {}
    g = res[(res["variante"] == variante) & (res["portefeuille"] != "indice")]
    if "poids" not in g:
        return out
    g = g.dropna(subset=["poids"])
    for (nom_pf, base), gg in g.groupby(["portefeuille", "base"]):
        revs = set(bt.dates_revision(gg["date"], revision_mois))
        gg = gg[gg["date"].isin(revs)]
        if gg.empty:
            continue
        par_sect = [poids_par_secteur(p, secteurs) for p in gg["poids"]]
        tete = pd.Series([float(s.iloc[0]) for s in par_sect])
        en_cause: dict = {}
        for s in par_sect:
            for sec, w in s.items():
                if w > plafond + 1e-6:
                    en_cause[sec] = en_cause.get(sec, 0) + 1
        out.setdefault(nom_pf, {})[base] = {
            "n_revisions": int(len(gg)),
            "part_au_dessus": float((tete > plafond + 1e-6).mean()),
            "secteurs_en_cause": dict(sorted(en_cause.items(), key=lambda x: -x[1])),
            "secteur_max_mediane": float(tete.median()), "secteur_max_maximum": float(tete.max()),
        }
    return out


def decision_plafond(cas: dict, part_au_dessus: float | None, tol: dict = TOLERANCES_PLAFOND,
                     part_min: float = PART_REVISIONS_PLAFOND) -> dict:
    """Règles du § 4.53, fixées avant le résultat, pour un marché. cas = {portefeuille: {"sans_plafond": {...},
    "avec_plafond": {...}}} ; part_au_dessus : part des révisions du conseil sans plafond où un secteur dépasse 30 %."""
    regles = {"R0_le_plafond_agit": bool(part_au_dessus is not None and part_au_dessus >= part_min)}
    regles.update(regles_non_inferiorite(cas, "sans_plafond", "avec_plafond", tol))
    adopte = all(regles.values())
    echecs = [k for k, v in regles.items() if not v]
    return {"plafond_adopte": adopte, "regles": regles,
            "texte": (f"plafond de {pf.PLAFOND_SECTEUR:.0%} par secteur adopté" if adopte
                      else "plafond non adopté (" + ", ".join(echecs) + ")")}


def _examen_plafond_secteur(ctx: Contexte, nom: str):
    """METHODE § 4.53 : au plus 30 % par secteur contre aucun plafond, même optimiseur, révision tous les 6 mois.
    États-Unis (avec les anciens membres) ou Europe (contexte européen, suffixe _eu). Aucun essai compté."""
    pfs = {"sharpe_max": None, "risque_15": 0.15}
    res = bt.backtest(ctx.raw, ctx.symboles, ctx.compo, debut=ctx.debut_backtest, base=["sp500", "sp500_plafond_secteur"],
                      variantes=["hybride"], secteurs=ctx.secteurs, portefeuilles=pfs, garder_poids=True, rf=ctx.rf)
    px = mh.cours_ajustes(ctx.raw)
    cas = {}
    for nom_pf in pfs:
        cas[nom_pf] = {}
        for base, cle in (("sp500", "sans_plafond"), ("sp500_plafond_secteur", "avec_plafond")):
            r = bt.backtest_reel(res, px, nom_pf, "hybride", base=base, revision_mois=6)
            cas[nom_pf][cle] = {k: r.get(k) for k in ("rendement_net", "volatilite", "perte_max", "ordres_par_an",
                                                      "part_semestres_au_dessus", "annees", "debut", "fin")}
    c = {"secteurs": constats_plafond(res, ctx.secteurs)}
    part = ((c["secteurs"].get("sharpe_max") or {}).get("sp500") or {}).get("part_au_dessus")
    d = decision_plafond(cas, part)
    c.update({"decision": d, "cas": cas, "plafond": pf.PLAFOND_SECTEUR, "tolerances": TOLERANCES_PLAFOND,
              "part_min": PART_REVISIONS_PLAFOND, "debut": str(pd.Timestamp(res["date"].min()).date()) if len(res) else None})
    for nom_pf, v in cas.items():
        print(f"[LABO] {nom} {nom_pf} : sans plafond {v['sans_plafond']} ; avec plafond {v['avec_plafond']}")
    print(f"[LABO] {nom} : {d['texte']} ; secteurs {c['secteurs']}")
    _inserer(ctx.cli, ctx.lot, nom, d["texte"], c, ic=part, n_essais=0)


def _examen_backtest_reel(ctx: Contexte, nom: str):
    cli, lot, raw, compo, secteurs = ctx.cli, ctx.lot, ctx.raw, ctx.compo, ctx.secteurs
    tous = {**bt.PORTEFEUILLES, **bt.PORTEFEUILLES_RISQUE}
    res = bt.backtest(raw, ctx.symboles, compo, debut="2006-01-01", base=bt.BASES,
                      variantes=["hist_3a", "ia"], secteurs=secteurs, portefeuilles=tous, garder_poids=True)
    px = mh.cours_ajustes(raw)   # rentabilités réalisées, dividendes compris (§ 4.28)
    c = {"reel": {}, "couverture": {}}
    for nom_pf in tous:
        for var in ["hist_3a", "ia"]:
            c["reel"][f"{nom_pf}_{var}"] = bt.backtest_reel(res, px, nom_pf, var)
    c["couverture"] = {var: bt.couverture_fourchette(res, px, "sharpe_max", var) for var in ["hist_3a", "ia"]}
    mat = (res[res["portefeuille"] != "indice"]
           .assign(col=lambda x: x["base"] + "_" + x["variante"] + "_" + x["portefeuille"])
           .pivot_table(index="date", columns="col", values="rendement"))
    c["pbo"] = ex.pbo(mat)
    c["debut"] = str(pd.Timestamp(res["date"].min()).date())
    p = c["pbo"]["pbo"]
    _inserer(cli, lot, nom, f"PBO {p:.0%}" if p is not None else "PBO non calculable", c, ic=p)


def _examen_audit_biais(ctx: Contexte, nom: str):
    """Constats du § 4.21 (aucun essai compté : n_essais = 0)."""
    a = ex.audit_biais(ctx.t, ctx.ret, ctx.compo)
    a["debut_test"] = str(pd.Timestamp(ctx.t["date"].min()).date())
    g = a["global"]
    _inserer(ctx.cli, ctx.lot, nom, ex.verdict_audit(a), a, ic=g.get("rapport_variance"), n_essais=0)


def _examen_har_relatif(ctx: Contexte, nom: str):
    """Essai du § 4.23 (16e de la famille « références »)."""
    d = ex.ajouter_risque_habituel(ctx.data, ctx.ret)
    tr = ex.walk_forward_har_relatif(d)
    tp = ex.walk_forward_har_relatif(d, placebo=True)
    c = ex.comparer_har_relatif(tr, tp)
    c["debut_test"] = str(pd.Timestamp(tr["date"].min()).date())
    # Constat : l'hybride construit sur le relatif (ordre de l'IA, niveaux HAR relatif)
    t = ctx.t.merge(tr[["date", "symbol", "lvl_rel"]], on=["date", "symbol"], how="inner")
    t["lvl_hyb_rel"] = ex._rang_vers_niveau(t, "pred", "lvl_rel")
    c["hybride_relatif"] = {"qlike": float(ex._pertes_par_date(t, "lvl_hyb_rel").mean()),
                            "qlike_hybride": float(ex._pertes_par_date(t, "lvl_hybride").mean()),
                            "rapport_variance": ex._rapport_variance(t, "lvl_hyb_rel"),
                            "rapport_variance_hybride": ex._rapport_variance(t, "lvl_hybride")}
    c["decision"] = "har_relatif" if c["adopte"] else "har"
    _inserer(ctx.cli, ctx.lot, nom, ex.verdict_har_relatif(c), c, ic=c["dm"].get("ecart"), t=c["dm"].get("t"),
             n_essais=ex.N_ESSAIS_HAR_RELATIF)


def _examen_ia_informee(ctx: Contexte, nom: str):
    """Essai du § 4.24 (6e de la famille « classement »)."""
    dplus = ex.ajouter_variables_ia(ctx.data, ctx.ret)
    feats = mh.FEATURES + ex.FEATURES_INFORMEE
    t_plus = ex.walk_forward(dplus, ctx.ret, feats=feats, references=False)
    t_plc = ex.walk_forward(dplus, ctx.ret, feats=feats, references=False, transformer=ex._melanger_informee())
    c = ex.comparer_informee(ctx.t, t_plus, t_plc)
    c["debut_test"] = str(pd.Timestamp(t_plus["date"].min()).date())
    config = t_plus["config"].mode().iloc[0]
    m = mh._modele(config).fit(dplus[feats], dplus["y"])
    c["importance"] = sorted([{"feature": f, "importance": float(v)} for f, v in zip(feats, mh._importances(m, config))],
                             key=lambda x: -x["importance"])
    c["decision"] = "informee" if c["adopte"] else "actuelle"
    _inserer(ctx.cli, ctx.lot, nom, ex.verdict_informee(c), c, ic=c["gain"], t=c["t"], seuil=c["seuil"],
             n_essais=ex.N_CANDIDATS_INFORMEE)


def _examen_har_protege(ctx: Contexte, nom: str):
    """Essai du § 4.25 (17e de la famille « références »)."""
    d = ex.ajouter_risque_habituel(ctx.data, ctx.ret)
    tr = ex.proteger(ex.walk_forward_har_relatif(d))
    tp = ex.proteger(ex.walk_forward_har_relatif(d, placebo=True))
    c = ex.comparer_har_relatif(tr, tp, col="lvl_prot", n_essais=ex.N_ESSAIS_HAR_PROTEGE)
    c["debut_test"] = str(pd.Timestamp(tr["date"].min()).date())
    c["part_choc"] = float(tr["choc"].mean())
    t = ctx.t.merge(tr[["date", "symbol", "lvl_prot"]], on=["date", "symbol"], how="inner")
    t["lvl_hyb_prot"] = ex._rang_vers_niveau(t, "pred", "lvl_prot")
    c["hybride_protege"] = {"qlike": float(ex._pertes_par_date(t, "lvl_hyb_prot").mean()),
                            "qlike_hybride": float(ex._pertes_par_date(t, "lvl_hybride").mean()),
                            "rapport_variance": ex._rapport_variance(t, "lvl_hyb_prot")}
    c["decision"] = "har_protege" if c["adopte"] else "har"
    _inserer(ctx.cli, ctx.lot, nom, ex.verdict_har_protege(c), c, ic=c["dm"].get("ecart"), t=c["dm"].get("t"),
             n_essais=ex.N_ESSAIS_HAR_PROTEGE)


def _examen_ia_climat(ctx: Contexte, nom: str):
    """Essai du § 4.26 (7e de la famille « classement »)."""
    vix = _vix(DEBUT_EXAMEN)
    feats = mh.FEATURES + ex.FEATURES_CLIMAT
    dplus = ex.ajouter_climat(ctx.data, vix)
    dplc = ex.ajouter_climat(ctx.data, vix, decalage=ex.DECALAGE_PLACEBO_VIX)
    t_plus = ex.walk_forward(dplus, ctx.ret, feats=feats, references=False)
    t_plc = ex.walk_forward(dplc, ctx.ret, feats=feats, references=False)
    c = ex.comparer_informee(ctx.t, t_plus, t_plc, n_candidats=ex.N_CANDIDATS_CLIMAT)
    c["debut_test"] = str(pd.Timestamp(t_plus["date"].min()).date())
    config = t_plus["config"].mode().iloc[0]
    m = mh._modele(config).fit(dplus[feats], dplus["y"])
    c["importance"] = sorted([{"feature": f, "importance": float(v)} for f, v in zip(feats, mh._importances(m, config))],
                             key=lambda x: -x["importance"])
    c["decision"] = "climat" if c["adopte"] else "actuelle"
    _inserer(ctx.cli, ctx.lot, nom, ex.verdict_informee(c), c, ic=c["gain"], t=c["t"], seuil=c["seuil"],
             n_essais=ex.N_CANDIDATS_CLIMAT)


EXAMENS = {   # nom -> (fonction, besoin du walk-forward commun `t`)
    "examen_references": (_examen_references, True),
    "examen_calibration": (_examen_calibration, True),
    "examen_crises": (_examen_crises, True),
    "examen_placebo": (_examen_placebo, False),
    "examen_sensibilite": (_examen_sensibilite, False),
    "examen_midcap": (_examen_midcap, False),
    "examen_monte_carlo": (_examen_monte_carlo, False),
    "examen_faisceau": (_examen_faisceau, False),
    "examen_hybride": (_examen_hybride, True),
    "examen_ia_contre_har": (_examen_ia_contre_har, True),
    "examen_mcs": (_examen_mcs, True),
    "examen_xgb_niveau": (_examen_xgb_niveau, False),
    "examen_echelle_har": (_examen_echelle_har, False),
    "examen_multi_horizon": (_examen_multi_horizon, False),
    "examen_harx": (_examen_harx, False),
    "examen_har_etendu": (_examen_har_etendu, False),
    "examen_harx_1m": (_examen_harx_1m, False),
    "examen_harx_1m_v2": (_examen_harx_1m_v2, False),
    "examen_asymetrie": (_examen_asymetrie, False),
    "examen_marge": (_examen_marge, False),
    "examen_marge_verif": (_examen_marge_verif, False),
    "examen_change": (_examen_change, False),
    "examen_suivi": (_examen_suivi, False),
    "examen_fiscal": (_examen_fiscal, False),
    "examen_capm_seul": (_examen_capm_seul, False),
    "examen_etf": (_examen_etf, False),
    "examen_estimateurs": (_examen_estimateurs, False),
    "examen_stop_loss": (_examen_stop_loss, False),
    "examen_seuils_horizon": (_examen_seuils_horizon, False),
    "examen_patterns_court_terme": (_examen_patterns_court_terme, False),
    "examen_patterns_hausses": (_examen_patterns_hausses, False),
    "examen_patterns_resultats": (_examen_patterns_resultats, False),
    "examen_patterns_figures": (_examen_patterns_figures, False),
    "examen_explorateur": (_examen_explorateur, False),
    "examen_poche_risquee": (_examen_poche_risquee, False),
    "examen_apports": (_examen_apports, False),
    "examen_lignes": (_examen_lignes, False),
    "examen_apports_lignes": (_examen_apports_lignes, False),
    "examen_reproduction": (_examen_reproduction, False),
    "examen_detresse": (_examen_detresse, False),
    "examen_plafond_secteur": (_examen_plafond_secteur, False),
    "examen_audit_biais": (_examen_audit_biais, True),
    "examen_har_relatif": (_examen_har_relatif, True),
    "examen_ia_informee": (_examen_ia_informee, True),
    "examen_har_protege": (_examen_har_protege, True),
    "examen_ia_climat": (_examen_ia_climat, True),
    "examen_backtest_reel": (_examen_backtest_reel, False),
}

# Laboratoire européen (§ 4.47) : les mêmes fonctions, avec le contexte européen (suffixe, début du backtest, rf)
EXAMENS_EUROPE = {
    "examen_marge_eu": (_examen_marge, False),
    "examen_hybride_eu": (_examen_hybride, True),
    "examen_ia_contre_har_eu": (_examen_ia_contre_har, True),
    "examen_mcs_eu": (_examen_mcs, True),
    "examen_faisceau_eu": (_examen_faisceau, False),
    "examen_plafond_secteur_eu": (_examen_plafond_secteur, False),
    "examen_pea_entieres_eu": (_examen_pea_entieres_eu, False),
    "examen_pea_rythme_eu": (_examen_pea_rythme_eu, False),
}


def symboles_examen(actuels, composition: pd.DataFrame | None) -> list[str]:
    """Titres de l'univers actuel et tous ceux ayant appartenu au S&P 500 (METHODE § 4.22)."""
    hist = set(composition["symbol"]) if composition is not None else set()
    return sorted(set(actuels) | hist)


def lancer_examen(cli, lot: str, noms: list[str]) -> list[str]:
    """Examen approfondi de l'IA de volatilité. Règles de décision : docs/METHODE.md § 4.8.
    Chaque examen est une fonction `_examen_…(ctx, nom)` du registre EXAMENS. Retourne les examens en échec."""
    echecs = []
    snap = pd.DataFrame(cli.table("titres_snapshot").select("symbol,secteur").execute().data)
    secteurs = dict(zip(snap["symbol"], snap["secteur"]))
    compo = mh.charger_composition()
    # § 4.22 : titres actuels ET tous les anciens membres du S&P 500 (moins de biais du survivant)
    titres = symboles_examen(snap["symbol"], compo)
    raw, splits = charger_cours(sorted(set(titres) | {mh.indice()}), debut=DEBUT_EXAMEN)
    data, ret = ex.preparer(raw, titres, compo, secteurs, couverture_min=ex.COUVERTURE_MIN)
    print(f"[LABO] Examen : {data['symbol'].nunique()} titres ({len(titres)} demandés dont {len(titres) - snap['symbol'].nunique()} "
          f"anciens membres), {data['date'].nunique()} dates depuis {pd.Timestamp(data['date'].min()).date()}")
    ctx = Contexte(cli=cli, lot=lot, snap=snap, secteurs=secteurs, raw=raw, compo=compo, data=data, ret=ret, symboles=titres,
                   splits=splits)
    besoin_t = [n for n in noms if n in EXAMENS and EXAMENS[n][1]]
    if besoin_t:
        try:
            ctx.t = ex.walk_forward(data, ret)
            print(f"[LABO] Examen : test de {pd.Timestamp(ctx.t['date'].min()).date()} à {pd.Timestamp(ctx.t['date'].max()).date()}")
        except Exception as e:
            print(f"[LABO][ERREUR] walk-forward de l'examen : {type(e).__name__} : {e}")
            echecs += besoin_t
    for nom in noms:
        fonction, besoin = EXAMENS.get(nom, (None, False))
        if fonction is None or (besoin and ctx.t is None):
            continue
        try:
            fonction(ctx, nom)
        except Exception as e:
            print(f"[LABO][ERREUR] {nom} : {type(e).__name__} : {e}")
            echecs.append(nom)
    return echecs


def lancer_europe(cli, lot: str, noms: list[str], deja: list[dict]) -> list[str]:
    """Laboratoire européen (docs/METHODE.md §§ 4.40, 4.47) : mêmes examens et mêmes règles, sur les titres de la zone euro
    (survivants seulement : aucune composition historique), indice EXSI.DE, taux sans risque 2 %. Retourne les essais en échec."""
    echecs = []
    snap = pd.DataFrame(cli.table(EU.table("titres_snapshot")).select("symbol,secteur").execute().data)
    secteurs = dict(zip(snap["symbol"], snap["secteur"]))
    titres = sorted(set(snap["symbol"]) - {EU.indice})
    with sur_le_marche(EU):
        raw, splits = charger_cours(sorted(set(titres) | {EU.indice}), debut=DEBUT_EUROPE)
        data, ret = ex.preparer(raw, titres, None, secteurs, couverture_min=ex.COUVERTURE_MIN)
        print(f"[LABO][EUROPE] {data['symbol'].nunique()} titres (survivants seulement), {data['date'].nunique()} dates "
              f"depuis {pd.Timestamp(data['date'].min()).date()}, indice {mh.indice()}")
        ctx = Contexte(cli=cli, lot=lot, snap=snap, secteurs=secteurs, raw=raw, compo=None, data=data, ret=ret, symboles=titres,
                       splits=splits, suffixe=EU.suffixe, debut_backtest=DEBUT_BACKTEST_EUROPE, rf=EU.taux_repli)
        besoin_t = [n for n in noms if n in EXAMENS_EUROPE and EXAMENS_EUROPE[n][1]]
        if besoin_t:
            try:
                ctx.t = ex.walk_forward(data, ret)
                print(f"[LABO][EUROPE] test de {pd.Timestamp(ctx.t['date'].min()).date()} à {pd.Timestamp(ctx.t['date'].max()).date()}")
            except Exception as e:
                print(f"[LABO][ERREUR] walk-forward européen : {type(e).__name__} : {e}")
                echecs += besoin_t
        for nom in noms:
            fonction, besoin = EXAMENS_EUROPE.get(nom, (None, False))
            if fonction is None or (besoin and ctx.t is None):
                continue
            try:
                fonction(ctx, nom)
            except Exception as e:
                print(f"[LABO][ERREUR] {nom} : {type(e).__name__} : {e}")
                echecs.append(nom)
        # Famille « risque Europe » : ses seuls essais, jugés par Holm entre eux (§§ 4.32, 4.47)
        risque = [n for n in noms if n in EXPERIENCES_RISQUE_EU]
        attente = []
        for nom in risque:
            genre, description = EXPERIENCES_RISQUE_EU[nom]
            for h in HORIZONS_TEST:
                try:
                    d = mr.entrainer_risque(raw, titres, h, genre, None, couverture_min=ex.COUVERTURE_MIN)
                except Exception as e:
                    print(f"[LABO][ERREUR] {nom} {h} : {type(e).__name__} : {e}")
                    echecs.append(f"{nom} {h}")
                    continue
                if not d:
                    continue
                d["survivants_seulement"] = True
                attente.append({
                    "cle": (nom, h), "t": d["t_stat"], "n_eff": d["n_effectif"],
                    "ligne": {"lot": lot, "nom": nom, "horizon": h, "description": description,
                              "ic": d["ic_moyen"], "t_stat": d["t_stat"], "diagnostics": d},
                    "juger": lambda hm, d=d: verdict_risque(d.get("gain"), d.get("n_effectif"), hm["significatif"]),
                })
                print(f"[LABO][EUROPE] {nom} {h} IC {d['ic_moyen']:.3f} vs référence {d['ic_base']:.3f} "
                      f"(gain {d['gain']:+.3f}, t {d['t_stat']:.2f})")
        if attente:
            tous = ({(r["nom"], r["horizon"]) for r in deja if r["nom"] in EXPERIENCES_RISQUE_EU}
                    | {(n, h) for n in risque for h in HORIZONS_TEST})
            juger_famille(cli, attente, EXPERIENCES_RISQUE_EU, len(tous))
    return echecs


def n_essais_rendement(tous) -> int:
    """Essais de la famille « rendement » : variantes de EXPERIENCES et CNN × horizons (règle B du § 4.27)."""
    return len({e for e in tous if e[0] in EXPERIENCES or e[0] in EXPERIENCES_CNN or e[0] in EXPERIENCES_CONFIRMATION})


def n_essais_rendement_ancien(tous) -> int:
    """Ancien comptage (avant le § 4.27) : tout sauf risque, régime et backtests, donc examens et audits compris."""
    return len({e for e in tous if e[0] not in EXPERIENCES_RISQUE and e[0] not in EXPERIENCES_REGIME
                and not e[0].startswith(("backtest", "audit_"))})


def _dernier(cli, nom: str, horizon: str | None = None) -> dict | None:
    q = cli.table("experiences").select("verdict,ic,t_stat,seuil_t_global,cree_le").eq("nom", nom)
    if horizon:
        q = q.eq("horizon", horizon)
    r = q.order("id", desc=True).limit(1).execute().data
    return r[0] if r else None


def lancer_audit(cli, lot: str, noms: list[str], deja: list[dict]) -> list[str]:
    """Audit du § 4.27 : rendement publié, ensemble, CNN (anciens membres, placebo, groupes) et régime (placebo, calibration)."""
    echecs = []
    tous = {(r["nom"], r["horizon"]) for r in deja}
    n_nouveau, n_ancien = n_essais_rendement(tous), n_essais_rendement_ancien(tous)
    print(f"[LABO] Audit : famille rendement {n_nouveau} essais (ancien comptage : {n_ancien})")

    if "audit_regime" in noms:
        n_regime = len({r["nom"] for r in deja if r["nom"] in EXPERIENCES_REGIME})
        try:
            d = mreg.telecharger()
            m = mreg.mensuel(mreg.caracteristiques(d), mreg.cible(d))
            for modele in ("logistique", "xgboost"):
                ev = mreg.evaluer(m, modele, garder_tests=True)
                evp = mreg.evaluer(am.decaler_regime(m), modele)
                b = am.bilan_regime(ev, evp, _dernier(cli, f"regime_{modele}"), n_regime)
                b["modele"] = modele
                _ecrire(cli, {"lot": lot, "nom": f"audit_regime_{modele}", "horizon": "6m",
                              "description": EXPERIENCES_AUDIT["audit_regime"], "ic": b["auc"], "t_stat": b["t"],
                              "seuil_t_global": b["seuil"], "n_essais": 0, "verdict": am.verdict_audit_regime(b),
                              "diagnostics": b})
                print(f"[LABO] audit régime {modele} : AUC {b['auc']:.3f}, t {b['t']:.2f} -> {am.verdict_audit_regime(b)}")
        except Exception as e:
            print(f"[LABO][ERREUR] audit_regime : {type(e).__name__} : {e}")
            echecs.append("audit_regime")

    rendement = [n for n in noms if n in ("audit_rendement", "audit_ensemble", "audit_cnn")]
    if not rendement:
        return echecs
    snap = pd.DataFrame(cli.table("titres_snapshot").select("symbol,secteur").execute().data)
    secteurs = dict(zip(snap["symbol"], snap["secteur"]))
    compo = mh.charger_composition()
    titres = symboles_examen(snap["symbol"], compo)              # § 4.22 : anciens membres compris
    raw, splits = charger_cours(sorted(set(titres) | {mh.indice()}))
    cov = ex.COUVERTURE_MIN

    def ecrire(nom, h, b, verdict):
        _ecrire(cli, {"lot": lot, "nom": nom, "horizon": h, "description": EXPERIENCES_AUDIT[nom], "ic": b.get("ic"),
                      "t_stat": b.get("t"), "seuil_t_global": b.get("seuil"), "n_essais": 0, "verdict": verdict,
                      "diagnostics": b})
        print(f"[LABO] {nom} {h} : IC {b.get('ic') or 0:+.3f} t {b.get('t') or 0:.2f} (seuil {b.get('seuil') or 0:.2f}) -> {verdict}")

    if "audit_rendement" in rendement:
        for h in ("court", "6m", "1a"):
            try:
                ligne, _ = mh.entrainer_horizon(raw, titres, h, compo, secteurs, "relatif", garder_tests=True, couverture_min=cov)
                evp = None
                if h == "6m":
                    evp = mh.entrainer_horizon(raw, titres, h, compo, secteurs, "relatif", placebo=True, couverture_min=cov)[0]["diagnostics"]
                avant = _dernier(cli, "reference", h) if h != "court" else None
                b = am.bilan_rendement(ligne["diagnostics"], evp, avant, n_ancien, n_nouveau)
                b["source_publiee"] = ligne["diagnostics"].get("source")
                ecrire("audit_rendement", h, b, am.verdict_audit_rendement(b))
            except Exception as e:
                print(f"[LABO][ERREUR] audit_rendement {h} : {type(e).__name__} : {e}")
                echecs.append(f"audit_rendement {h}")

    if "audit_ensemble" in rendement:
        faits = None
        try:
            faits = fsec.telecharger([s for s in titres if s != mh.indice()])
        except Exception as e:
            print(f"[LABO][WARN] SEC indisponible pour l'ensemble : {e}")
        for h in HORIZONS_TEST:
            try:
                args = dict(composition=compo, secteurs=secteurs, cible_mode="alpha_secteur", faits_sec=faits, splits=splits,
                            forcer_config="ensemble", couverture_min=cov)
                ligne, _ = mh.entrainer_horizon(raw, titres, h, garder_tests=True, **args)
                evp = mh.entrainer_horizon(raw, titres, h, placebo=True, **args)[0]["diagnostics"] if h == "6m" else None
                b = am.bilan_rendement(ligne["diagnostics"], evp, _dernier(cli, "ensemble", h), n_ancien, n_nouveau)
                ecrire("audit_ensemble", h, b, am.verdict_audit_rendement(b))
            except Exception as e:
                print(f"[LABO][ERREUR] audit_ensemble {h} : {type(e).__name__} : {e}")
                echecs.append(f"audit_ensemble {h}")

    if "audit_cnn" in rendement:
        try:
            ligne = mcnn.entrainer_cnn(raw, titres, "6m", compo, secteurs, garder_tests=True, couverture_min=cov)
            evp = mcnn.entrainer_cnn(raw, titres, "6m", compo, secteurs, placebo=True, couverture_min=cov)["diagnostics"]
            b = am.bilan_rendement(ligne["diagnostics"], evp, _dernier(cli, "cnn", "6m"), n_ancien, n_nouveau)
            ecrire("audit_cnn", "6m", b, am.verdict_audit_rendement(b))
        except Exception as e:
            print(f"[LABO][ERREUR] audit_cnn : {type(e).__name__} : {e}")
            echecs.append("audit_cnn")
    return echecs


def derniers_resultats(cli, noms) -> dict:
    """{(nom, horizon): (t, n_effectif)} : dernier résultat enregistré de chaque essai des familles `noms`."""
    lignes = (cli.table("experiences").select("id,nom,horizon,t_stat,diagnostics->n_effectif")
              .in_("nom", sorted(noms)).order("id", desc=True).limit(10000).execute().data or [])
    out = {}
    for r in lignes:
        out.setdefault((r["nom"], r["horizon"]), (r.get("t_stat"), r.get("n_effectif")))
    return out


def juger_famille(cli, attente: list[dict], noms_famille, n_total: int, exclus=frozenset()) -> None:
    """Holm (§ 4.32) : rejuge les essais du passage avec les derniers résultats des autres essais de la famille, puis les écrit.
    Chaque élément de `attente` : {cle, t, n_eff, ligne (sans verdict ni seuil), juger(holm) -> verdict}."""
    if not attente:
        return
    essais = derniers_resultats(cli, noms_famille)
    for a in attente:
        essais[a["cle"]] = (a["t"], a["n_eff"])
    holm = mh.seuils_holm(essais, n_total, exclus)
    for a in attente:
        h = holm[a["cle"]]
        v = a["juger"](h)
        ligne = {**a["ligne"], "seuil_t_global": h["seuil"], "n_essais": h["n_essais"], "verdict": v,
                 "diagnostics": {**(a["ligne"].get("diagnostics") or {}), "holm": h}}
        _ecrire(cli, ligne)
        print(f"[LABO] {a['cle'][0]} {a['cle'][1]} : t {a['t'] or 0:.2f}, seuil de Holm {h['seuil']:.2f} (rang {h['rang']}/{h['n_essais']}, "
              f"Bonferroni {h['seuil_bonferroni']:.2f}) -> {v}")


def lancer_confirmation(cli, lot: str, deja: list[dict]) -> list[str]:
    """Confirmation de l'ensemble sur le S&P MidCap 400 (METHODE § 4.31). Un seul passage : refusé si l'essai existe déjà.
    Si une donnée manque (liste du S&P 400, comptes SEC), rien n'est écrit : l'essai n'a pas eu lieu."""
    nom, h = "confirmation_ensemble_midcap", HORIZON_CONFIRMATION
    if any(r["nom"] == nom for r in deja):
        print(f"[LABO] {nom} : déjà lancé une fois, relance refusée (§ 4.31)")
        return []
    try:
        compo = mh.charger_composition()
        m = universe.get_sp400_tickers()
        titres = am.titres_inedits(m["symbol"], compo)
        secteurs = dict(zip(m["symbol"], m["secteur"]))
        raw, splits = charger_cours(sorted(set(titres) | {mh.indice()}))
        titres = sorted(set(titres) & set(raw["symbol"]))
        faits = fsec.telecharger(titres)
        print(f"[LABO] {nom} : {len(m)} midcaps, {len(titres)} jamais membres du S&P 500, "
              f"comptes SEC de {faits['symbol'].nunique()} entreprises")
        args = dict(composition=None, secteurs=secteurs, cible_mode="alpha_secteur", faits_sec=faits, splits=splits,
                    forcer_config="ensemble", couverture_min=ex.COUVERTURE_MIN)
        ligne, _ = mh.entrainer_horizon(raw, titres, h, garder_tests=True, **args)
        evp = mh.entrainer_horizon(raw, titres, h, placebo=True, **args)[0]["diagnostics"]
    except Exception as e:
        print(f"[LABO][ERREUR] {nom} : {type(e).__name__} : {e} (rien n'est écrit, l'essai n'a pas eu lieu)")
        return [nom]
    n = n_essais_rendement({(r["nom"], r["horizon"]) for r in deja} | {(nom, h)})
    diag = ligne["diagnostics"]
    b = am.bilan_rendement(diag, evp, None, n, n)
    v, cond = am.verdict_confirmation(b)
    b.update({"conditions": cond, "decision": v, "n_midcaps": int(len(m)), "n_titres_inedits": len(titres),
              "couverture_fondamentaux": diag.get("couverture_fondamentaux"),
              "reference_sp500": _dernier(cli, "audit_ensemble", h),
              "limite": "membres actuels du S&P 400 seulement (pas d'historique de composition) : biais du survivant"})
    _ecrire(cli, {"lot": lot, "nom": nom, "horizon": h, "description": EXPERIENCES_CONFIRMATION[nom], "ic": b["ic"],
                  "t_stat": b["t"], "seuil_t_global": b["seuil"], "n_essais": n, "verdict": v, "diagnostics": b})
    print(f"[LABO] {nom} : IC {b['ic'] or 0:+.3f}, t {b['t'] or 0:.2f} (seuil {b['seuil']:.2f}, {n} essais), "
          f"placebo t {(b.get('placebo') or {}).get('t')} -> {v} ; conditions {cond}")
    return []


def main(noms: list[str]):
    t0 = time.time()
    cli = db.get_client()
    lot = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M")
    deja = db.avec_relances(lambda: cli.table("experiences").select("nom,horizon").execute()).data or []   # § 43
    echecs = []

    # Laboratoire européen (§ 4.47) : son propre chargement (titres de la zone euro, EXSI.DE), puis le reste comme avant
    europe = [n for n in noms if n in EXPERIENCES_EUROPE]
    if europe:
        echecs += lancer_europe(cli, lot, europe, deja)
        noms = [n for n in noms if n not in EXPERIENCES_EUROPE]

    # Régime de marché : séries de marché seules (S&P 500, VIX, FRED), pas besoin des 500 titres
    regime = [n for n in noms if n in EXPERIENCES_REGIME]
    if regime:
        n_regime = len({r["nom"] for r in deja if r["nom"] in EXPERIENCES_REGIME} | set(regime))
        try:
            d = mreg.telecharger()
            m = mreg.mensuel(mreg.caracteristiques(d), mreg.cible(d))
            print(f"[LABO] Régime : {len(m)} mois depuis {m.index.min().date()}, baisses > 10 % : {int(m['y'].sum())}")
        except Exception as e:
            print(f"[LABO][ERREUR] données régime : {type(e).__name__} : {e}")
            echecs += regime
            regime = []
        for nom in regime:
            modele, description = EXPERIENCES_REGIME[nom]
            try:
                ev = mreg.evaluer(m, modele)
                ev["explication"] = mreg.explication(m, modele)
                ev["aujourdhui"] = mreg.probabilite_du_jour(d, modele)
            except Exception as e:
                print(f"[LABO][ERREUR] {nom} : {type(e).__name__} : {e}")
                echecs.append(nom)
                continue
            seuil = mh.seuil_t(ev.get("n_effectif"), n_candidats=n_regime)
            v = ("probant" if ev.get("auc", 0) > 0.6 and ev.get("gain_logloss", 0) > 0
                 and ev.get("n_effectif", 0) >= mh.MIN_PERIODES_SIGNAL and ev.get("t_stat", 0) > seuil else "non probant")
            _ecrire(cli, {
                "lot": lot, "nom": nom, "horizon": "6m", "description": description,
                "ic": ev.get("auc"), "t_stat": ev.get("t_stat"), "seuil_t_global": seuil,
                "n_essais": n_regime, "verdict": v, "diagnostics": ev,
            })
            print(f"[LABO] {nom} : AUC {ev.get('auc', 0):.3f}, gain log-loss {ev.get('gain_logloss', 0):+.4f}, "
                  f"t {ev.get('t_stat', 0):.2f} (seuil {seuil:.2f}) -> {v} ; aujourd'hui {ev['aujourdhui']['proba']:.1%}")
    noms = [n for n in noms if n not in EXPERIENCES_REGIME]
    if any(n in EXPERIENCES_CONFIRMATION for n in noms):
        echecs += lancer_confirmation(cli, lot, deja)
        noms = [n for n in noms if n not in EXPERIENCES_CONFIRMATION]
    audits = [n for n in noms if n in EXPERIENCES_AUDIT]
    if audits:
        echecs += lancer_audit(cli, lot, audits, deja)
        noms = [n for n in noms if n not in EXPERIENCES_AUDIT]
    examen = [n for n in noms if n in EXPERIENCES_EXAMEN]
    if examen:
        echecs += lancer_examen(cli, lot, examen)
        noms = [n for n in noms if n not in EXPERIENCES_EXAMEN]
    if not noms:
        print(f"[LABO] Terminé en {time.time() - t0:.0f} s")
        if echecs:
            sys.exit(f"Variantes en échec : {', '.join(echecs)}")
        return

    snap = pd.DataFrame(cli.table("titres_snapshot").select("symbol,secteur").execute().data)
    symboles = sorted(set(snap["symbol"]) | {mh.indice()})
    compo = mh.charger_composition()
    # § 4.29 : la famille « risque » (dont le re-test mensuel) inclut aussi les anciens membres, comme l'examen (§ 4.22)
    titres_risque = symboles_examen(snap["symbol"], compo) if any(n in EXPERIENCES_RISQUE for n in noms) else None
    a_charger = sorted(set(symboles) | set(titres_risque or []))
    print(f"[LABO] {len(a_charger)} titres, essais : {', '.join(noms)} × {', '.join(HORIZONS_TEST)}")
    raw, splits = charger_cours(a_charger)
    faits_sec = None
    if any((n in EXPERIENCES and len(EXPERIENCES[n]) > 3 and EXPERIENCES[n][3])
           or (n in EXPERIENCES_RISQUE and len(EXPERIENCES_RISQUE[n]) > 2 and EXPERIENCES_RISQUE[n][2]) for n in noms):
        t1 = time.time()
        faits_sec = fsec.telecharger([s for s in symboles if s != mh.indice()])
        print(f"[LABO] SEC : {len(faits_sec)} chiffres publiés, {faits_sec['symbol'].nunique()} entreprises, "
              f"{time.time() - t1:.0f} s")
    secteurs = dict(zip(snap["symbol"], snap["secteur"]))

    tous = {(r["nom"], r["horizon"]) for r in deja} | {(n, h) for n in noms for h in HORIZONS_TEST}
    # Famille « rendement » : seuls ses propres essais (METHODE § 4.27 B ; avant, les examens de l'IA de risque étaient comptés aussi)
    n_essais = n_essais_rendement(tous)
    n_essais_risque = len({e for e in tous if e[0] in EXPERIENCES_RISQUE})
    attente_rendement, attente_risque = [], []          # jugés ensemble par Holm en fin de passage (§ 4.32)
    for nom in [n for n in noms if n in EXPERIENCES_CNN]:
        for h in HORIZONS_TEST:
            try:
                ligne = mcnn.entrainer_cnn(raw, snap["symbol"].tolist(), h, compo, secteurs)
            except Exception as e:
                print(f"[LABO][ERREUR] {nom} {h} : {type(e).__name__} : {e}")
                echecs.append(f"{nom} {h}")
                continue
            if not ligne:
                continue
            d = ligne["diagnostics"]
            attente_rendement.append(_attente_rendement(lot, nom, h, EXPERIENCES_CNN[nom], d, ligne.get("importance")))
            print(f"[LABO] cnn {h} : IC {d.get('ic_moyen', 0):+.3f} t {d.get('t_stat', 0):.2f}")

    if "backtest_base_large" in noms:
        noms = [n for n in noms if n != "backtest_base_large"]
        try:
            res = bt.backtest(raw, snap["symbol"].tolist(), compo, base=bt.BASES, variantes=["hist_3a", "ia"],
                              secteurs=secteurs)
        except Exception as e:
            print(f"[LABO][ERREUR] backtest_base_large : {type(e).__name__} : {e}")
            echecs.append("backtest_base_large")
            res = None
        if res is not None:
            for nom_pf in ["sharpe_max", "variance_min"]:
                for variante in ["hist_3a", "ia"]:
                    c = bt.comparer_bases(res, nom_pf, variante)
                    ec = c["ecart"]
                    seuil = mh.seuil_t(c["sp500"]["n_mois"], n_candidats=4)   # 2 portefeuilles x 2 volatilités
                    # Règle de décision (docs/METHODE.md) : la base large est adoptée car elle retire un pari
                    # non prouvé, SAUF si elle est nettement moins bonne (t < −seuil).
                    v = ("probant" if ec["t"] > seuil else "moins bonne" if ec["t"] < -seuil else "équivalente")
                    _ecrire(cli, {
                        "lot": lot, "nom": f"backtest_base_large_{nom_pf}_{variante}", "horizon": "1m",
                        "description": EXPERIENCES_PORTEFEUILLE["backtest_base_large"],
                        "ic": ec["rendement_mensuel"], "t_stat": ec["t"], "seuil_t_global": seuil,
                        "n_essais": 4, "verdict": v, "diagnostics": c,
                    })
                    print(f"[LABO] base large {nom_pf} {variante} : S&P 500 {c['sp500']} | momentum {c['momentum40']} "
                          f"| indice {c.get('indice')} | écart {ec} -> {v}")

    for nom in [n for n in noms if n in EXPERIENCES_PORTEFEUILLE]:
        try:
            res = bt.backtest(raw, snap["symbol"].tolist(), compo)
            r = bt.resume(res)
        except Exception as e:
            print(f"[LABO][ERREUR] {nom} : {type(e).__name__} : {e}")
            echecs.append(nom)
            continue
        for nom_pf, bloc in r.items():
            comp = bloc.get("ia_vs_hist_3a", {})
            t_moins_risque = -comp.get("t", 0.0)          # > 0 : l'IA a donné un portefeuille moins risqué
            # 2 portefeuilles × 2 comparaisons : seuil corrigé de 4 essais
            seuil = mh.seuil_t(bloc["n_mois"], n_candidats=4)
            v = "probant" if comp.get("ecart_vol", 0) < 0 and t_moins_risque > seuil else "non probant"
            _ecrire(cli, {
                "lot": lot, "nom": f"{nom}_{nom_pf}", "horizon": "1m", "description": EXPERIENCES_PORTEFEUILLE[nom],
                "ic": comp.get("ecart_vol"), "t_stat": t_moins_risque, "seuil_t_global": seuil,
                "n_essais": 4, "verdict": v, "diagnostics": bloc,
            })
            vs = {k: round(x["vol_reelle"], 4) for k, x in bloc["variantes"].items()}
            print(f"[LABO] {nom}_{nom_pf} : vol réelle {vs} ; IA vs 3 ans {comp} -> {v}")

    for nom in [n for n in noms if n in EXPERIENCES_RISQUE]:
        genre, description, *opt_r = EXPERIENCES_RISQUE[nom]
        sec_r = bool(opt_r and opt_r[0])
        for h in HORIZONS_TEST:
            try:
                d = mr.entrainer_risque(raw, titres_risque, h, genre, compo,
                                        faits_sec if sec_r else None, splits if sec_r else None,
                                        couverture_min=ex.COUVERTURE_MIN)
                d["anciens_membres"] = True
            except Exception as e:
                print(f"[LABO][ERREUR] {nom} {h} : {type(e).__name__} : {e}")
                echecs.append(f"{nom} {h}")
                continue
            if not d:
                continue
            attente_risque.append({
                "cle": (nom, h), "t": d["t_stat"], "n_eff": d["n_effectif"],
                "ligne": {"lot": lot, "nom": nom, "horizon": h, "description": description,
                          "ic": d["ic_moyen"], "t_stat": d["t_stat"], "diagnostics": d},
                "juger": lambda hm, d=d: verdict_risque(d.get("gain"), d.get("n_effectif"), hm["significatif"]),
            })
            print(f"[LABO] {nom:18s} {h:3s} IC {d['ic_moyen']:.3f} vs référence {d['ic_base']:.3f} "
                  f"(gain {d['gain']:+.3f}, t {d['t_stat']:.2f})")

    for nom in [n for n in noms if n in EXPERIENCES]:
        mode, exclus, description, *opt = EXPERIENCES[nom]
        avec_sec = bool(opt and opt[0])
        forcer = opt[1] if len(opt) > 1 else None
        for h in HORIZONS_TEST:
            try:
                ligne, _ = mh.entrainer_horizon(raw, snap["symbol"].tolist(), h, compo, secteurs, mode, exclus,
                                                faits_sec if avec_sec else None, splits if avec_sec else None, forcer)
            except Exception as e:   # une variante en échec ne doit pas empêcher les autres
                print(f"[LABO][ERREUR] {nom} {h} : {type(e).__name__} : {e}")
                echecs.append(f"{nom} {h}")
                continue
            if not ligne:
                print(f"[LABO][WARN] {nom} {h} : pas assez de données")
                continue
            d = ligne["diagnostics"]
            attente_rendement.append(_attente_rendement(lot, nom, h, description, d, ligne.get("importance")))
            reg = d.get("regimes", {})
            print(f"[LABO] {nom:14s} {h:3s} IC {d.get('ic_moyen', 0):+.3f} t {d.get('t_stat', 0):.2f} "
                  f"hausse {reg.get('hausse', {}).get('ic')} baisse {reg.get('baisse', {}).get('ic')}")

    juger_famille(cli, attente_risque, EXPERIENCES_RISQUE, n_essais_risque)
    juger_famille(cli, attente_rendement, FAMILLE_RENDEMENT, n_essais, CONTAMINES)
    print(f"[LABO] Terminé en {time.time() - t0:.0f} s")
    if echecs:
        sys.exit(f"Variantes en échec : {', '.join(echecs)}")


EN_SOMMEIL = set(EXPERIENCES_CNN) | set(EXPERIENCES_REGIME) | {"audit_cnn", "audit_regime"}   # METHODE § 4.29


def choisir_experiences(choix: str) -> list[str]:
    """Essais à lancer : liste explicite, ou tous les essais connus hors modèles en sommeil (CNN, régime)."""
    connues = (list(EXPERIENCES) + list(EXPERIENCES_RISQUE) + list(EXPERIENCES_PORTEFEUILLE)
               + list(EXPERIENCES_REGIME) + list(EXPERIENCES_CNN) + list(EXPERIENCES_EXAMEN) + list(EXPERIENCES_AUDIT)
               + list(EXPERIENCES_CONFIRMATION) + list(EXPERIENCES_EUROPE))
    choix = (choix or "").strip()
    hors_defaut = EN_SOMMEIL | set(EXPERIENCES_CONFIRMATION)      # § 4.31 : la confirmation se lance en la nommant
    noms = [n for n in connues if n not in hors_defaut] if choix in ("", "toutes") else [n.strip() for n in choix.split(",")]
    inconnues = [n for n in noms if n not in connues]
    if inconnues:
        raise ValueError(f"Expériences inconnues : {inconnues} (connues : {connues})")
    return noms


if __name__ == "__main__":
    try:
        choisis = choisir_experiences(os.environ.get("EXPERIENCES", ""))
    except ValueError as e:
        sys.exit(str(e))
    main(choisis)
