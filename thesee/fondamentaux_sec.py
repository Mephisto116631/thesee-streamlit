# fondamentaux_sec.py
# ==============================================================================
# FONDAMENTAUX « POINT IN TIME » DEPUIS LA SEC (Securities and Exchange
# Commission, le gendarme de la Bourse américaine) — données XBRL gratuites.
#
# Chaque chiffre est daté de sa PUBLICATION (champ « filed ») : à une date donnée,
# le modèle ne voit que les comptes déjà publiés ce jour-là (pas de fuite du futur).
#
# La SEC exige un User-Agent avec un contact : secret GitHub SEC_USER_AGENT
# (« Nom adresse@exemple.com »). Il n'est envoyé qu'aux serveurs sec.gov.
#
# Facteurs calculés (documentés dans la littérature académique) :
#   fd_rentabilite     marge brute / actifs (Novy-Marx 2013)            ↑ mieux
#   fd_rendement_benef bénéfice net / capitalisation (valeur)            ↑ mieux
#   fd_valeur_comptable fonds propres / capitalisation (Fama-French)     ↑ mieux
#   fd_croissance_actifs croissance des actifs sur 1 an (Cooper et al.)  ↓ mieux
#   fd_emissions       variation du nombre d'actions sur 1 an            ↓ mieux
#   fd_accruals        (bénéfice − trésorerie d'exploitation) / actifs   ↓ mieux (Sloan 1996)
#   fd_levier          1 − fonds propres / actifs (endettement)          risque de chute
# ==============================================================================
import os
import time

import numpy as np
import pandas as pd
import requests
from thesee.journal import log

URL_TICKERS = "https://www.sec.gov/files/company_tickers.json"
URL_FAITS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
PAUSE = 0.12                      # la SEC limite à 10 requêtes par seconde
FORMULAIRES = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "40-F", "10-KT"}

# variable -> (balises par ordre de préférence, unité, type)
CONCEPTS = {
    "actifs": (["Assets"], "USD", "instant"),
    "fonds_propres": (["StockholdersEquity",
                       "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], "USD", "instant"),
    "resultat_net": (["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
                      "IncomeLossFromContinuingOperations"], "USD", "annuel"),
    "marge_brute": (["GrossProfit"], "USD", "annuel"),
    "chiffre_affaires": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                          "SalesRevenueNet"], "USD", "annuel"),
    "cout_ventes": (["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"], "USD", "annuel"),
    "flux_exploitation": (["NetCashProvidedByUsedInOperatingActivities"], "USD", "annuel"),
    "actions": (["dei:EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"], "shares", "instant"),
    # Bénéfice par action dilué (même valeur pour toutes les catégories d'actions, ex. Alphabet A/C)
    "bpa": (["EarningsPerShareDiluted", "EarningsPerShareBasic"], "USD/shares", "annuel"),
    # Z-Score d'Altman (METHODE § 4.52)
    "actifs_courants": (["AssetsCurrent"], "USD", "instant"),
    "passifs_courants": (["LiabilitiesCurrent"], "USD", "instant"),
    "passifs": (["Liabilities"], "USD", "instant"),
    "benefices_reportes": (["RetainedEarningsAccumulatedDeficit"], "USD", "instant"),
    "resultat_exploitation": (["OperatingIncomeLoss"], "USD", "annuel"),
    "resultat_avant_impot": (["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                              "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
                             "USD", "annuel"),
    "charges_interets": (["InterestExpense", "InterestExpenseNonoperating"], "USD", "annuel"),
}
FEATURES_FD = ["fd_rentabilite", "fd_rendement_benef", "fd_valeur_comptable", "fd_levier",
               "fd_croissance_actifs", "fd_emissions", "fd_accruals"]
LABELS_FD = {
    "fd_levier": "Endettement (part des actifs financée par la dette)",
    "fd_rentabilite": "Rentabilité brute (marge brute / actifs)",
    "fd_rendement_benef": "Rendement bénéficiaire (bénéfice / capitalisation)",
    "fd_valeur_comptable": "Valeur comptable / capitalisation",
    "fd_croissance_actifs": "Croissance des actifs sur 1 an",
    "fd_emissions": "Émissions d'actions sur 1 an",
    "fd_accruals": "Accruals (bénéfice non encaissé / actifs)",
}


def _ns(x):
    """Dates à la même précision (nanoseconde) : pandas refuse de joindre s et µs."""
    return pd.to_datetime(x).astype("datetime64[ns]")


def _get(url: str, ua: str):
    for essai in range(4):
        try:
            r = requests.get(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}, timeout=30)
            time.sleep(PAUSE)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            time.sleep(2 ** essai)
        except requests.RequestException:
            time.sleep(2 ** essai)
    return None


def ciks(ua: str) -> dict[str, int]:
    """Ticker (format Yahoo, BRK-B) -> CIK (identifiant SEC de l'entreprise)."""
    data = _get(URL_TICKERS, ua) or {}
    return {str(v["ticker"]).upper().replace(".", "-"): int(v["cik_str"]) for v in data.values()}


URL_SOUMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
URL_SOUMISSIONS_FICHIER = "https://data.sec.gov/submissions/{nom}"
ITEM_RESULTATS = "2.02"                   # 8-K : « Results of Operations and Financial Condition » (METHODE § 4.62)


def _annonces_bloc(bloc: dict) -> list[str]:
    """Dates de dépôt des 8-K portant l'item 2.02 dans un bloc de la liste des dépôts (colonnes parallèles)."""
    formes, dates, items = (bloc or {}).get("form", []), (bloc or {}).get("filingDate", []), (bloc or {}).get("items", [])
    out = []
    for f, d, it in zip(formes, dates, items):
        if f == "8-K" and d and ITEM_RESULTATS in [x.strip() for x in str(it or "").split(",")]:
            out.append(d)
    return out


def annonces_resultats(symboles: list[str], ua: str | None = None, depuis: str = "2005-06-01") -> pd.DataFrame:
    """§ 4.62 : dates des communiqués de résultats (8-K item 2.02) depuis `depuis`, lues dans la liste des dépôts EDGAR
    (récents, puis fichiers plus anciens s'ils couvrent la période). Sociétés avec un CIK actuel seulement."""
    ua = ua or os.environ.get("SEC_USER_AGENT", "")
    if not ua.strip():
        raise RuntimeError("Secret SEC_USER_AGENT absent : la SEC refuse les requêtes anonymes.")
    table = ciks(ua)
    lignes, manquants = [], 0
    for s in symboles:
        cik = table.get(s.upper())
        if cik is None:
            manquants += 1
            continue
        j = _get(URL_SOUMISSIONS.format(cik=cik), ua) or {}
        depots = j.get("filings", {})
        dates = _annonces_bloc(depots.get("recent", {}))
        for f in depots.get("files", []):
            if str(f.get("filingTo", "9999")) >= depuis:
                dates += _annonces_bloc(_get(URL_SOUMISSIONS_FICHIER.format(nom=f.get("name", "")), ua) or {})
        lignes += [(s, d) for d in dates if d >= depuis]
    log.info(f"[SEC] annonces de résultats : {len(lignes)} pour {len(symboles) - manquants} titres ({manquants} sans CIK)")
    out = pd.DataFrame(lignes, columns=["symbol", "date"]).drop_duplicates()
    out["date"] = _ns(out["date"])
    return out.sort_values(["symbol", "date"]).reset_index(drop=True)


def extraire(faits: dict | None, symbol: str) -> pd.DataFrame:
    """companyfacts JSON -> lignes (symbol, variable, end, filed, val), dédoublonnées :
    pour chaque période, la PREMIÈRE publication (pas les corrections ultérieures)."""
    lignes = []
    tout = (faits or {}).get("facts", {})
    for var, (balises, unite, genre) in CONCEPTS.items():
        for prio, balise in enumerate(balises):
            tax, nom = balise.split(":") if ":" in balise else ("us-gaap", balise)
            for e in tout.get(tax, {}).get(nom, {}).get("units", {}).get(unite, []):
                if e.get("form") not in FORMULAIRES or e.get("val") is None or not e.get("filed"):
                    continue
                if genre == "annuel":
                    if not e.get("start"):
                        continue
                    duree = (pd.Timestamp(e["end"]) - pd.Timestamp(e["start"])).days
                    if not 330 <= duree <= 400:
                        continue
                lignes.append((symbol, var, e["end"], e["filed"], float(e["val"]), prio))
    if not lignes:
        return pd.DataFrame(columns=["symbol", "variable", "end", "filed", "val"])
    df = pd.DataFrame(lignes, columns=["symbol", "variable", "end", "filed", "val", "prio"])
    df["end"] = pd.to_datetime(df["end"])
    df["filed"] = pd.to_datetime(df["filed"])
    df = df.sort_values(["variable", "end", "prio", "filed"]).drop_duplicates(["variable", "end"])
    return df.drop(columns="prio").reset_index(drop=True)


def telecharger(symboles: list[str], ua: str | None = None) -> pd.DataFrame:
    ua = ua or os.environ.get("SEC_USER_AGENT", "")
    if not ua.strip():
        raise RuntimeError("Secret SEC_USER_AGENT absent : la SEC refuse les requêtes anonymes.")
    table = ciks(ua)
    frames, manquants = [], []
    for s in symboles:
        cik = table.get(s.upper())
        if cik is None:
            manquants.append(s)
            continue
        frames.append(extraire(_get(URL_FAITS.format(cik=cik), ua), s))
    log.info(f"[SEC] {len(frames)} entreprises, {len(manquants)} sans CIK (ETF, titres étrangers…)")
    frames = [f for f in frames if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["symbol", "variable", "end", "filed", "val"])
    # Types explicites : une concaténation avec des tables vides laisse des colonnes « object »
    out["end"] = _ns(out["end"])
    out["filed"] = _ns(out["filed"])
    out["val"] = pd.to_numeric(out["val"], errors="coerce")
    return out


def facteur_splits(splits: pd.DataFrame, dates: pd.DatetimeIndex, symboles: list[str]) -> pd.DataFrame:
    """Produit des divisions d'actions survenues APRÈS chaque date (dates × symboles).
    Les cours Yahoo sont ajustés des divisions : cours réel à la date = cours ajusté × ce facteur."""
    out = pd.DataFrame(1.0, index=dates, columns=symboles)
    if splits is None or splits.empty:
        return out
    for s, g in splits[splits["ratio"] > 0].groupby("symbol"):
        if s not in out.columns:
            continue
        for d, r in zip(g["date"], g["ratio"]):
            out.loc[out.index < d, s] *= r
    return out


def _dernier_connu(faits: pd.DataFrame, var: str) -> pd.DataFrame:
    """Valeurs publiées d'une variable, en ne gardant que les publications qui font avancer
    la période la plus récente (une correction d'un vieux bilan ne remplace pas le dernier)."""
    f = faits[faits["variable"] == var].sort_values(["symbol", "filed", "end"])
    f = f[f["end"] == f.groupby("symbol")["end"].cummax()]
    return f[["symbol", "end", "filed", "val"]]


def _croissance(faits: pd.DataFrame, var: str) -> pd.DataFrame:
    """Variation sur ~1 an : valeur / valeur de la période close ~12 mois plus tôt − 1."""
    f = _dernier_connu(faits, var).rename(columns={"val": "v"})
    tout = faits[faits["variable"] == var][["symbol", "end", "val"]].rename(columns={"end": "end_prec", "val": "v_prec"})
    f["symbol"] = f["symbol"].astype(str)
    tout["symbol"] = tout["symbol"].astype(str)
    f = f.assign(cle=f["end"] - pd.Timedelta(days=365)).sort_values("cle")
    tout = tout.sort_values("end_prec")
    m = pd.merge_asof(f, tout, left_on="cle", right_on="end_prec", by="symbol",
                      direction="nearest", tolerance=pd.Timedelta(days=45))
    m["croissance"] = m["v"] / m["v_prec"] - 1
    return m[["symbol", "end", "end_prec", "filed", "croissance"]]


def _asof(echantillon: pd.DataFrame, valeurs: pd.DataFrame, col: str, nom: str) -> pd.DataFrame:
    """Rattache à chaque (date, titre) la dernière valeur PUBLIÉE avant cette date."""
    v = valeurs.dropna(subset=[col]).sort_values("filed")[["symbol", "filed", col]].rename(columns={col: nom})
    v["symbol"] = v["symbol"].astype(str)
    e = echantillon.assign(symbol=echantillon["symbol"].astype(str)).sort_values("date")
    return pd.merge_asof(e, v, left_on="date", right_on="filed", by="symbol", direction="backward").drop(columns="filed")


def caracteristiques_fondamentales(faits: pd.DataFrame, px_ajuste: pd.DataFrame,
                                   splits: pd.DataFrame | None, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Facteurs fondamentaux BRUTS (non classés) par (date, symbol), sans information future."""
    symboles = list(px_ajuste.columns)
    dates = pd.DatetimeIndex(_ns(dates))
    px_ajuste = px_ajuste.copy()
    px_ajuste.index = pd.DatetimeIndex(_ns(px_ajuste.index))
    if splits is not None and not splits.empty:
        splits = splits.assign(date=_ns(splits["date"]), symbol=splits["symbol"].astype(str))
    ech = pd.MultiIndex.from_product([dates, symboles], names=["date", "symbol"]).to_frame(index=False)
    ech["symbol"] = ech["symbol"].astype(str)
    if faits is None or faits.empty:
        return ech.assign(**{f: np.nan for f in FEATURES_FD})
    faits = faits.assign(symbol=faits["symbol"].astype(str), variable=faits["variable"].astype(str),
                         end=_ns(faits["end"]), filed=_ns(faits["filed"]),
                         val=pd.to_numeric(faits["val"], errors="coerce"))

    for var in ["actifs", "fonds_propres", "resultat_net", "marge_brute", "chiffre_affaires",
                "cout_ventes", "flux_exploitation", "actions"]:
        ech = _asof(ech, _dernier_connu(faits, var).rename(columns={"val": var}), var, var)
    ech = _asof(ech, _croissance(faits, "actifs"), "croissance", "croissance_actifs")

    # Actions : croissance corrigée des divisions survenues entre les deux bilans
    ca = _croissance(faits, "actions")
    if splits is not None and not splits.empty and not ca.empty:
        fs = splits[splits["ratio"] > 0]
        def corr(row):
            g = fs[(fs["symbol"] == row["symbol"]) & (fs["date"] > row["end_prec"]) & (fs["date"] <= row["end"])]
            return float(np.prod(g["ratio"])) if len(g) else 1.0
        ca["croissance"] = (1 + ca["croissance"]) / ca.apply(corr, axis=1) - 1
    ech = _asof(ech, ca, "croissance", "croissance_actions")

    # Capitalisation = cours RÉEL (ajusté × divisions postérieures) × nombre d'actions publié
    fact = facteur_splits(splits, pd.DatetimeIndex(dates), symboles)
    px_reel = (px_ajuste.reindex(dates) * fact).stack(future_stack=True).rename("px_reel").reset_index()
    px_reel.columns = ["date", "symbol", "px_reel"]
    px_reel["symbol"] = px_reel["symbol"].astype(str)
    ech = ech.merge(px_reel, on=["date", "symbol"], how="left")
    capi = ech["px_reel"] * ech["actions"]
    capi = capi.where(capi > 0)

    marge = ech["marge_brute"].fillna(ech["chiffre_affaires"] - ech["cout_ventes"])
    actifs = ech["actifs"].where(ech["actifs"] > 0)
    ech["fd_rentabilite"] = marge / actifs
    ech["fd_rendement_benef"] = ech["resultat_net"] / capi
    ech["fd_valeur_comptable"] = ech["fonds_propres"] / capi
    ech["fd_croissance_actifs"] = ech["croissance_actifs"]
    ech["fd_emissions"] = ech["croissance_actions"].clip(-0.5, 2.0)   # écarte les erreurs d'unité
    ech["fd_accruals"] = (ech["resultat_net"] - ech["flux_exploitation"]) / actifs
    ech["fd_levier"] = 1 - ech["fonds_propres"] / actifs                 # 0,8 = 80 % des actifs financés par des dettes
    return ech[["date", "symbol"] + FEATURES_FD].replace([np.inf, -np.inf], np.nan)


# ------------------------------------------------------------------------------
# VALORISATION ACTUELLE (affichée dans l'appli) : comptes annuels officiels les plus
# récents, rapportés au cours du jour. Ce sont des FAITS publiés, pas des prévisions.
# ------------------------------------------------------------------------------
PER_MIN, PER_MAX = 2.0, 1000.0      # bornes de plausibilité du PER
PB_MIN, PB_MAX = 0.1, 500.0         # et du cours / valeur comptable
COLONNES_VALO = ["bpa_sec", "vc_action_sec", "roe_sec", "rentabilite_brute", "endettement",
                 "part_encaissee", "comptes_date"]


def _divisions_apres(splits: pd.DataFrame | None, symbol: str, depuis) -> float:
    """Produit des divisions d'actions survenues après `depuis` (1 si aucune)."""
    if splits is None or splits.empty or pd.isna(depuis):
        return 1.0
    g = splits[(splits["symbol"] == symbol) & (_ns(splits["date"]) > pd.Timestamp(depuis)) & (splits["ratio"] > 0)]
    return float(np.prod(g["ratio"])) if len(g) else 1.0


def valorisation_actuelle(faits: pd.DataFrame, prix: pd.Series, splits: pd.DataFrame | None = None) -> pd.DataFrame:
    """Une ligne par titre :
      bpa_sec          bénéfice par action annuel (corrigé des divisions d'actions postérieures)
      vc_action_sec    valeur comptable (fonds propres) par action
      roe_sec          ROE (Return on Equity) = bénéfice / fonds propres
      rentabilite_brute marge brute / actifs
      endettement      1 − fonds propres / actifs (part des actifs financée par la dette)
      part_encaissee   trésorerie d'exploitation / bénéfice (1 = bénéfice entièrement encaissé)
      comptes_date     date de publication des comptes utilisés
    Le PER (Price Earnings Ratio) = cours / bpa_sec et le cours / valeur comptable =
    cours / vc_action_sec se recalculent à chaque cours (l'appli le fait)."""
    if faits is None or faits.empty:
        return pd.DataFrame(columns=["symbol"] + COLONNES_VALO)
    faits = faits.assign(symbol=faits["symbol"].astype(str), end=_ns(faits["end"]), filed=_ns(faits["filed"]),
                         val=pd.to_numeric(faits["val"], errors="coerce"))
    if splits is not None and not splits.empty:
        splits = splits.assign(symbol=splits["symbol"].astype(str), date=_ns(splits["date"]))
    dern = {}
    for var in ["actifs", "fonds_propres", "resultat_net", "marge_brute", "chiffre_affaires", "cout_ventes",
                "flux_exploitation", "actions", "bpa"]:
        d = _dernier_connu(faits, var).sort_values("filed").groupby("symbol").tail(1).set_index("symbol")
        dern[var] = d
    lignes = []
    for s in sorted(set(faits["symbol"])):
        def v(var):
            d = dern[var]
            return float(d.at[s, "val"]) if s in d.index and pd.notna(d.at[s, "val"]) else np.nan

        def fin(var):
            d = dern[var]
            return d.at[s, "end"] if s in d.index else pd.NaT
        actifs, fp, rn = v("actifs"), v("fonds_propres"), v("resultat_net")
        marge = v("marge_brute")
        if np.isnan(marge):
            marge = v("chiffre_affaires") - v("cout_ventes")
        bpa = v("bpa") / _divisions_apres(splits, s, fin("bpa"))
        # Nombre d'actions : SEULEMENT celui implicite du bénéfice (bénéfice / BPA, toutes catégories
        # d'actions confondues, bénéfice ou perte). Le nombre publié en couverture ne compte souvent
        # qu'une catégorie d'actions (Visa : PER de 8 au lieu de 30) : pas fiable, donc pas utilisé.
        n_actions = rn / bpa if rn * bpa > 0 else np.nan
        filed = [dern[k].at[s, "filed"] for k in ("resultat_net", "fonds_propres", "actifs") if s in dern[k].index]
        lignes.append({
            "symbol": s,
            "bpa_sec": bpa,
            "vc_action_sec": fp / n_actions if fp > 0 and n_actions > 0 else np.nan,
            "roe_sec": rn / fp if fp > 0 else np.nan,
            "rentabilite_brute": marge / actifs if actifs > 0 else np.nan,
            "endettement": 1 - fp / actifs if actifs > 0 and not np.isnan(fp) else np.nan,
            "part_encaissee": v("flux_exploitation") / rn if rn > 0 else np.nan,
            "comptes_date": max(filed) if filed else pd.NaT,
        })
    out = pd.DataFrame(lignes)
    # Garde-fous contre les erreurs d'unité ou de balise : valeurs absurdes -> non disponible
    px = prix.reindex(out["symbol"]).values
    # BPA négatif conservé (entreprise en perte : « PER non significatif »). Hors bornes = erreur
    # d'unité ou de catégorie d'actions (ex. BPA d'une action A valant 1 500 actions B) -> non disponible
    per = px / out["bpa_sec"].values
    out.loc[(out["bpa_sec"] > 0) & ~((per >= PER_MIN) & (per <= PER_MAX)), "bpa_sec"] = np.nan
    pb = px / out["vc_action_sec"].values
    out.loc[~((pb >= PB_MIN) & (pb <= PB_MAX)), "vc_action_sec"] = np.nan
    out.loc[out["roe_sec"].abs() > 5, "roe_sec"] = np.nan
    out.loc[~out["endettement"].between(-0.5, 1.5), "endettement"] = np.nan
    out.loc[out["part_encaissee"].abs() > 20, "part_encaissee"] = np.nan
    return out.replace([np.inf, -np.inf], np.nan)


# ------------------------------------------------------------------------------
# Z-Score d'Altman (formule d'origine, 1968) depuis les comptes SEC — METHODE § 4.52
# ------------------------------------------------------------------------------
SECTEURS_SANS_Z = {"Financials"}      # banques, assurances : le score n'a pas de sens pour ces bilans (§ 4.42)
Z_BILAN_MAX_JOURS = 457               # dernier bilan de plus de 15 mois : pas de score
Z_ANNUEL_MAX_JOURS = 548              # dernier exercice annuel de plus de 18 mois : pas de score
Z_MIN, Z_MAX = -20.0, 150.0           # au-delà : erreur d'unité ou de balise
VARIABLES_Z = ["actifs", "fonds_propres", "actifs_courants", "passifs_courants", "passifs", "benefices_reportes",
               "resultat_exploitation", "resultat_avant_impot", "charges_interets", "chiffre_affaires"]
FLUX_Z = {"resultat_exploitation", "resultat_avant_impot", "charges_interets", "chiffre_affaires"}


def z_altman(actifs, actifs_courants, passifs_courants, benefices_reportes, ebit, chiffre_affaires, capitalisation, passifs):
    """Z = 1,2 A + 1,4 B + 3,3 C + 0,6 D + 1,0 E (scalaires ou séries alignées). NaN si une composante manque,
    si l'actif ou les dettes ne sont pas positifs, ou si le score sort de [Z_MIN ; Z_MAX]."""
    if np.isscalar(actifs):   # scalaires numpy : une division par zéro donne inf ou nan, pas une exception
        actifs, passifs, capitalisation = np.float64(actifs), np.float64(passifs), np.float64(capitalisation)  # pyright: ignore[reportArgumentType]
    ok_a = actifs > 0
    with np.errstate(divide="ignore", invalid="ignore"):
        a = (actifs_courants - passifs_courants) / actifs
        b = benefices_reportes / actifs
        c = ebit / actifs
        d = capitalisation / passifs
        e = chiffre_affaires / actifs
        z = 1.2 * a + 1.4 * b + 3.3 * c + 0.6 * d + 1.0 * e
        valide = ok_a & (passifs > 0) & (capitalisation > 0) & (z >= Z_MIN) & (z <= Z_MAX)
    if np.isscalar(z):
        return float(z) if bool(valide) and np.isfinite(z) else np.nan  # pyright: ignore[reportArgumentType]
    return pd.Series(np.where(valide, z, np.nan), index=getattr(z, "index", None)).replace([np.inf, -np.inf], np.nan)


def _ebit(resultat_exploitation, resultat_avant_impot, charges_interets):
    """Résultat d'exploitation ; à défaut, résultat avant impôt + charges d'intérêts (0 si non publiées)."""
    repli = resultat_avant_impot + (charges_interets.fillna(0.0) if hasattr(charges_interets, "fillna")
                                    else (0.0 if pd.isna(charges_interets) else charges_interets))
    if hasattr(resultat_exploitation, "fillna"):
        return resultat_exploitation.fillna(repli)
    return repli if pd.isna(resultat_exploitation) else resultat_exploitation


def _passifs(passifs, actifs, fonds_propres):
    """Dettes totales ; à défaut, actif − fonds propres."""
    repli = actifs - fonds_propres
    if hasattr(passifs, "fillna"):
        return passifs.fillna(repli)
    return repli if pd.isna(passifs) else passifs


def nombre_actions(faits: pd.DataFrame, splits: pd.DataFrame | None = None) -> pd.Series:
    """Nombre d'actions par titre : celui implicite du bénéfice (bénéfice / BPA, toutes catégories confondues, comme
    pour le PER), à défaut le nombre publié ; corrigés des divisions survenues depuis les comptes."""
    if splits is not None and not splits.empty:
        splits = splits.assign(symbol=splits["symbol"].astype(str), date=_ns(splits["date"]))
    dern = {var: _dernier_connu(faits, var).sort_values("filed").groupby("symbol").tail(1).set_index("symbol")
            for var in ("resultat_net", "bpa", "actions")}
    out = {}
    for s in sorted(set(faits["symbol"])):
        def v(var):
            d = dern[var]
            return (float(d.at[s, "val"]), d.at[s, "end"]) if s in d.index and pd.notna(d.at[s, "val"]) else (np.nan, pd.NaT)
        rn, _ = v("resultat_net")
        bpa, fin_bpa = v("bpa")
        bpa = bpa / _divisions_apres(splits, s, fin_bpa)
        n = rn / bpa if rn * bpa > 0 else np.nan
        if not n > 0:
            pub, fin_pub = v("actions")
            n = pub * _divisions_apres(splits, s, fin_pub) if pub > 0 else np.nan
        out[s] = n
    return pd.Series(out, dtype=float)


def zscore_actuel(faits: pd.DataFrame, prix: pd.Series, secteurs: dict, splits: pd.DataFrame | None = None,
                  aujourd_hui=None) -> pd.DataFrame:
    """Z-Score du jour par titre (colonnes symbol, z_score), capitalisation = cours du jour × nombre_actions. Pas de score
    pour le secteur financier, des comptes trop vieux ou une composante manquante (§ 4.52)."""
    if faits is None or faits.empty:
        return pd.DataFrame(columns=["symbol", "z_score"])
    jour = pd.Timestamp(aujourd_hui or pd.Timestamp.now()).tz_localize(None).normalize()
    faits = faits.assign(symbol=faits["symbol"].astype(str), end=_ns(faits["end"]), filed=_ns(faits["filed"]),
                         val=pd.to_numeric(faits["val"], errors="coerce"))
    dern = {}
    for var in VARIABLES_Z:
        d = _dernier_connu(faits, var).sort_values("filed").groupby("symbol").tail(1).set_index("symbol")
        limite = Z_ANNUEL_MAX_JOURS if var in FLUX_Z else Z_BILAN_MAX_JOURS
        d = d[(jour - d["end"]).dt.days <= limite]
        dern[var] = d["val"]
    df = pd.DataFrame(dern)
    df = df[[secteurs.get(s) not in SECTEURS_SANS_Z for s in df.index]]
    if df.empty:
        return pd.DataFrame(columns=["symbol", "z_score"])
    capi = prix.reindex(df.index).astype(float) * nombre_actions(faits, splits).reindex(df.index)
    z = z_altman(df["actifs"], df["actifs_courants"], df["passifs_courants"], df["benefices_reportes"],
                 _ebit(df["resultat_exploitation"], df["resultat_avant_impot"], df["charges_interets"]),
                 df["chiffre_affaires"], capi, _passifs(df["passifs"], df["actifs"], df["fonds_propres"]))
    return pd.DataFrame({"symbol": df.index, "z_score": np.asarray(z)}).dropna().reset_index(drop=True)


def zscore_historique(faits: pd.DataFrame, px_ajuste: pd.DataFrame, splits: pd.DataFrame | None,
                      dates: pd.DatetimeIndex, secteurs: dict) -> pd.DataFrame:
    """Z-Score par (date, symbol) avec les seuls comptes publiés avant chaque date (laboratoire, § 4.52).
    Capitalisation : cours réel (ajusté × divisions postérieures) × nombre d'actions publié, comme les facteurs fondamentaux."""
    symboles = [s for s in px_ajuste.columns if secteurs.get(s) not in SECTEURS_SANS_Z]
    dates = pd.DatetimeIndex(_ns(dates))
    ech = pd.MultiIndex.from_product([dates, symboles], names=["date", "symbol"]).to_frame(index=False)
    ech["symbol"] = ech["symbol"].astype(str)
    if faits is None or faits.empty or not symboles:
        return ech.assign(z_score=np.nan)
    faits = faits.assign(symbol=faits["symbol"].astype(str), variable=faits["variable"].astype(str),
                         end=_ns(faits["end"]), filed=_ns(faits["filed"]), val=pd.to_numeric(faits["val"], errors="coerce"))
    for var in VARIABLES_Z + ["actions"]:
        v = _dernier_connu(faits, var).rename(columns={"val": var, "end": f"fin_{var}"})
        e = ech.sort_values("date")
        vv = v.sort_values("filed")[["symbol", "filed", var, f"fin_{var}"]]
        ech = pd.merge_asof(e, vv, left_on="date", right_on="filed", by="symbol", direction="backward").drop(columns="filed")
        limite = Z_ANNUEL_MAX_JOURS if var in FLUX_Z else Z_BILAN_MAX_JOURS
        trop_vieux = (ech["date"] - ech[f"fin_{var}"]).dt.days > limite
        ech.loc[trop_vieux, var] = np.nan
        ech = ech.drop(columns=f"fin_{var}")
    px = px_ajuste.copy()
    px.index = pd.DatetimeIndex(_ns(px.index))
    if splits is not None and not splits.empty:
        splits = splits.assign(date=_ns(splits["date"]), symbol=splits["symbol"].astype(str))
    fact = facteur_splits(splits, dates, list(px.columns))
    px_reel = (px.reindex(dates) * fact).stack(future_stack=True).rename("px_reel").reset_index()
    px_reel.columns = ["date", "symbol", "px_reel"]
    px_reel["symbol"] = px_reel["symbol"].astype(str)
    ech = ech.merge(px_reel, on=["date", "symbol"], how="left")
    ech["z_score"] = np.asarray(z_altman(ech["actifs"], ech["actifs_courants"], ech["passifs_courants"], ech["benefices_reportes"],
                              _ebit(ech["resultat_exploitation"], ech["resultat_avant_impot"], ech["charges_interets"]),
                              ech["chiffre_affaires"], ech["px_reel"] * ech["actions"],
                              _passifs(ech["passifs"], ech["actifs"], ech["fonds_propres"])))
    return ech[["date", "symbol", "z_score"]]


def divisions_recentes(symboles: list[str], depuis: str) -> pd.DataFrame:
    """Divisions d'actions depuis `depuis` (Yahoo) : pour corriger le BPA publié avant une division."""
    import yfinance as yf
    frames = []
    for i in range(0, len(symboles), 100):
        lot = symboles[i:i + 100]
        try:
            d = yf.download(lot, start=depuis, progress=False, auto_adjust=False, actions=True, threads=True)
            if d is None or d.empty or "Stock Splits" not in d.columns.get_level_values(0):
                continue
            sp = d["Stock Splits"]
            if isinstance(sp, pd.Series):
                sp = sp.to_frame(lot[0])
            sp = sp.stack().rename("ratio").reset_index()
            sp.columns = ["date", "symbol", "ratio"]
            frames.append(sp[sp["ratio"] > 0])
        except Exception as e:
            log.warning(f"[SEC][WARN] divisions Yahoo, lot {lot[:3]}... : {e}")
    if not frames:
        return pd.DataFrame(columns=["symbol", "date", "ratio"])
    out = pd.concat(frames, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.tz_localize(None)
    return out
