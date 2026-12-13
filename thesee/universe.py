# universe.py
# ==============================================================================
# UNIVERS DE TICKERS — S&P 500 + Nasdaq 100 + ETFs sectoriels/indiciels
# Récupération dynamique depuis Wikipedia (source ouverte, toujours à jour),
# avec repli sur une liste statique si le scraping échoue (résilience réseau).
# ==============================================================================
import pandas as pd
import requests
from io import StringIO
from thesee.journal import log

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def _read_html_with_ua(url: str):
    """pd.read_html sans en-tête User-Agent se fait bloquer (403) par Wikipedia.
    On récupère le HTML nous-mêmes avec un User-Agent réaliste, puis on parse."""
    resp = requests.get(url, headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    return pd.read_html(StringIO(resp.text))


# --- ETFs sectoriels/indiciels (statiques — univers stable, peu de changements) ---
ETFS_SECTORIELS = {
    "SPY": "SPDR S&P 500 ETF",
    "QQQ": "Invesco QQQ (Nasdaq-100)",
    "DIA": "SPDR Dow Jones Industrial Average",
    "IWM": "iShares Russell 2000",
    "XLK": "Technology Select Sector SPDR",
    "XLF": "Financial Select Sector SPDR",
    "XLV": "Health Care Select Sector SPDR",
    "XLE": "Energy Select Sector SPDR",
    "XLY": "Consumer Discretionary Select SPDR",
    "XLP": "Consumer Staples Select SPDR",
    "XLI": "Industrial Select Sector SPDR",
    "XLB": "Materials Select Sector SPDR",
    "XLU": "Utilities Select Sector SPDR",
    "XLRE": "Real Estate Select Sector SPDR",
    "XLC": "Communication Services Select SPDR",
}

# --- Indice de référence pour chaque ETF (calcul du tracking / performance relative) ---
# SPY et QQQ eux-mêmes sont comparés l'un à l'autre (large marché vs tech) faute de
# référence plus large déjà présente dans l'univers ; DIA/IWM comparés à SPY (large marché).
# Les XL* sectoriels sont comparés à SPY (S&P 500 complet), leur univers parent naturel.
ETF_INDICE_REFERENCE = {
    "SPY": "QQQ",
    "QQQ": "SPY",
    "DIA": "SPY",
    "IWM": "SPY",
    "XLK": "SPY",
    "XLF": "SPY",
    "XLV": "SPY",
    "XLE": "SPY",
    "XLY": "SPY",
    "XLP": "SPY",
    "XLI": "SPY",
    "XLB": "SPY",
    "XLU": "SPY",
    "XLRE": "SPY",
    "XLC": "SPY",
}

# --- Repli statique (utilisé seulement si le scraping Wikipedia échoue) ---
FALLBACK_SP500 = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "GOOG", "META", "TSLA", "BRK.B", "JPM",
    "V", "LLY", "AVGO", "UNH", "XOM", "MA", "PG", "HD", "COST", "MRK",
]
# Composition Nasdaq-100 (fin 2025) — repli complet si Wikipedia est inaccessible.
FALLBACK_NASDAQ100 = [
    "AAPL", "ABNB", "ADBE", "ADI", "ADP", "ADSK", "AEP", "AMAT", "AMD", "AMGN",
    "AMZN", "APP", "ARM", "ASML", "AVGO", "AXON", "AZN", "BIIB", "BKNG", "BKR",
    "CCEP", "CDNS", "CDW", "CEG", "CHTR", "CMCSA", "COST", "CPRT", "CRWD", "CSCO",
    "CSGP", "CSX", "CTAS", "CTSH", "DASH", "DDOG", "DXCM", "EA", "EXC", "FANG",
    "FAST", "FTNT", "GEHC", "GFS", "GILD", "GOOG", "GOOGL", "HON", "IDXX", "INTC",
    "INTU", "ISRG", "KDP", "KHC", "KLAC", "LIN", "LRCX", "LULU", "MAR", "MCHP",
    "MDLZ", "MELI", "META", "MNST", "MRVL", "MSFT", "MSTR", "MU", "NFLX", "NVDA",
    "NXPI", "ODFL", "ON", "ORLY", "PANW", "PAYX", "PCAR", "PDD", "PEP", "PLTR",
    "PYPL", "QCOM", "REGN", "ROP", "ROST", "SBUX", "SHOP", "SNPS", "TEAM", "TMUS",
    "TRI", "TSLA", "TTD", "TTWO", "TXN", "VRSK", "VRTX", "WBD", "WDAY", "XEL", "ZS",
]


def get_sp500_tickers() -> pd.DataFrame:
    """
    Retourne un DataFrame [symbol, nom, secteur] depuis un CSV maintenu sur GitHub
    (datasets/s-and-p-500-companies), avec repli Wikipedia puis liste statique.
    Le CSV GitHub est privilégié : contrairement à Wikipedia, il n'est pas
    protégé par un anti-bot qui bloque les requêtes serveur (403 Forbidden).
    """
    try:
        url_csv = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
        df = pd.read_csv(url_csv)
        df = df[["Symbol", "Security", "GICS Sector"]].copy()
        df.columns = ["symbol", "nom", "secteur"]
        df["symbol"] = df["symbol"].str.replace(".", "-", regex=False)
        df["indice"] = "S&P 500"
        return df
    except Exception as e_csv:
        try:
            tables = _read_html_with_ua("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
            df = tables[0][["Symbol", "Security", "GICS Sector"]].copy()
            df.columns = ["symbol", "nom", "secteur"]
            df["symbol"] = df["symbol"].str.replace(".", "-", regex=False)
            df["indice"] = "S&P 500"
            return df
        except Exception as e_wiki:
            log.warning(
                "[UNIVERS][WARN] "
                f"Impossible de charger la liste S&P 500 (CSV: {e_csv} / Wikipedia: {e_wiki}) "
                "— repli sur liste statique réduite."
            )
            return pd.DataFrame({
                "symbol": FALLBACK_SP500,
                "nom": FALLBACK_SP500,
                "secteur": "Inconnu",
                "indice": "S&P 500",
            })


def get_nasdaq100_tickers() -> pd.DataFrame:
    """Retourne un DataFrame [symbol, nom, secteur] depuis Wikipedia. TTL 24h."""
    try:
        tables = _read_html_with_ua("https://en.wikipedia.org/wiki/Nasdaq-100")
        # La table des composants n'est pas toujours au même index selon les éditions Wikipedia
        df = None
        for t in tables:
            if isinstance(t.columns, pd.MultiIndex):
                t.columns = [" ".join(str(x) for x in c) for c in t.columns]
            cols = [str(c).lower() for c in t.columns]
            # La table des composants a ~100 lignes et une colonne Ticker/Symbol
            if any("ticker" in c or "symbol" in c for c in cols) and 80 <= len(t) <= 120:
                df = t
                break
        if df is None:
            raise ValueError("table des composants introuvable")

        col_symbol = next(c for c in df.columns if "ticker" in str(c).lower() or "symbol" in str(c).lower())
        col_nom = next((c for c in df.columns if "company" in str(c).lower()), df.columns[0])
        col_secteur = next((c for c in df.columns if "sector" in str(c).lower()), None)

        out = pd.DataFrame({
            "symbol": df[col_symbol].astype(str).str.replace(".", "-", regex=False),
            "nom": df[col_nom].astype(str),
            "secteur": df[col_secteur].astype(str) if col_secteur else "Inconnu",
        })
        out["indice"] = "Nasdaq-100"
        return out
    except Exception as e:
        log.warning(f"[UNIVERS] Liste Nasdaq-100 Wikipedia indisponible ({e}) — repli sur la liste statique (101 titres).")
        return pd.DataFrame({
            "symbol": FALLBACK_NASDAQ100,
            "nom": FALLBACK_NASDAQ100,
            "secteur": "Inconnu",
            "indice": "Nasdaq-100",
        })


def get_sp400_tickers() -> pd.DataFrame:
    """Membres ACTUELS du S&P MidCap 400 (Wikipedia) : sert seulement au laboratoire, pour tester
    l'IA de volatilité sur un autre marché que celui où elle a appris. [symbol, nom, secteur]"""
    tables = _read_html_with_ua("https://en.wikipedia.org/wiki/List_of_S%26P_400_companies")
    for t in tables:
        if isinstance(t.columns, pd.MultiIndex):
            t.columns = [" ".join(str(x) for x in c) for c in t.columns]
        cols = {str(c).lower(): c for c in t.columns}
        col_s = next((c for k, c in cols.items() if "symbol" in k or "ticker" in k), None)
        if col_s is not None and len(t) >= 300:
            col_n = next((c for k, c in cols.items() if "security" in k or "company" in k), col_s)
            col_sec = next((c for k, c in cols.items() if "sector" in k), None)
            return pd.DataFrame({"symbol": t[col_s].astype(str).str.replace(".", "-", regex=False),
                                 "nom": t[col_n].astype(str),
                                 "secteur": t[col_sec].astype(str) if col_sec is not None else "Inconnu"})
    raise ValueError("table des composants du S&P 400 introuvable")


def get_etf_tickers() -> pd.DataFrame:
    return pd.DataFrame({
        "symbol": list(ETFS_SECTORIELS.keys()),
        "nom": list(ETFS_SECTORIELS.values()),
        "secteur": "ETF",
        "indice": "ETF",
    })


def get_univers_complet() -> pd.DataFrame:
    """
    Univers dédoublonné : S&P 500 + Nasdaq 100 + ETFs.
    Colonnes : symbol, nom, secteur, indice (peut être multi-indice, on garde la 1ère occurrence).
    """
    sp500 = get_sp500_tickers()
    nasdaq = get_nasdaq100_tickers()
    etfs = get_etf_tickers()

    combined = pd.concat([sp500, nasdaq, etfs], ignore_index=True)
    combined = combined.drop_duplicates(subset="symbol", keep="first").reset_index(drop=True)
    combined = combined.sort_values("symbol").reset_index(drop=True)
    return completer_yahoo(combined)


def completer_yahoo(df: pd.DataFrame, infos=None) -> pd.DataFrame:
    """METHODE § 4.67 : nom et secteur Yahoo (ramené au GICS) pour les titres au secteur « Inconnu » ou dont le nom est le symbole,
    par exemple les titres du Nasdaq-100 hors S&P 500 quand la liste Wikipédia est illisible. Sans réponse : titre inchangé."""
    from outils.univers_zone_euro import SECTEURS_GICS, _infos_yahoo
    infos = infos or (lambda s: _infos_yahoo(s, essais=2))
    a_faire = df.index[(df["secteur"] == "Inconnu") | (df["nom"] == df["symbol"])]
    if len(a_faire) == 0:
        return df
    df = df.copy()
    n_nom = n_sect = 0
    for i in a_faire:
        s = df.at[i, "symbol"]
        try:
            d = infos(s) or {}
        except Exception:
            d = {}
        if d.get("nom") and df.at[i, "nom"] == s:
            df.at[i, "nom"] = str(d["nom"])
            n_nom += 1
        if SECTEURS_GICS.get(d.get("secteur_yahoo") or "") and df.at[i, "secteur"] == "Inconnu":
            df.at[i, "secteur"] = SECTEURS_GICS[d["secteur_yahoo"]]
            n_sect += 1
    log.info(f"[UNIVERS] § 4.67 : {len(a_faire)} titres sans nom ou sans secteur ; Yahoo a donné {n_nom} noms et {n_sect} secteurs.")
    return df


def search_tickers(query: str, univers_df: pd.DataFrame, limit: int = 25) -> pd.DataFrame:
    """Recherche insensible à la casse sur symbol OU nom. Utilisé par le Screener."""
    if not query:
        return univers_df.head(limit)
    q = query.strip().upper()
    mask = univers_df["symbol"].str.upper().str.contains(q, na=False) | \
           univers_df["nom"].str.upper().str.contains(q, na=False)
    return univers_df[mask].head(limit)
